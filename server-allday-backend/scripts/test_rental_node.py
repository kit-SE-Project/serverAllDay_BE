import copy
import json
import tempfile
import unittest
from pathlib import Path

from rental_node import draft, prepare, validate, write_new


def example():
    return dict(categoryId=1, displayName='Test fixture', nodeName='test-pve', cpuModel='Fixture CPU', memoryGb=64,
                gpuModel='Fixture GPU', vmSubnet='10.77.0.0/24', vmGateway='10.77.0.1', ipPoolStart='10.77.0.10',
                ipPoolEnd='10.77.0.20', vmidStart=10000, vmidEnd=10010, templateVmid=9000,
                imageHash='sha256:test-fixture', driverVersion='fixture', gpuMappingRef='test-gpu',
                publicSshHost='ssh.example.test', publicSshPort=2201, nodeIp='192.0.2.20', nodeIngressPort=7540,
                uplinkBridge='vmbr0', vmBridge='vmbr1', vmInterface='ens18', nameservers=['1.1.1.1'],
                blockedNetworks=['192.0.2.0/24'], storageIds=['local', 'local-lvm'], snippetStorage='local',
                snippetDirectory='/var/lib/vz/snippets', conntrackZones=[0, 1])


class RentalNodePreparationTests(unittest.TestCase):
    def test_unknown_equipment_is_left_blank_and_cannot_generate_real_requests(self):
        config = draft()
        self.assertIsNone(config['nodeName'])
        self.assertIsNone(config['templateVmid'])
        with self.assertRaisesRegex(ValueError, '미입력'):
            prepare(config, 1, 0)

    def test_identity_can_be_checked_before_template_and_network_are_known(self):
        config = draft()
        for name in ('categoryId', 'displayName', 'nodeName', 'cpuModel', 'memoryGb', 'gpuModel'):
            config[name] = example()[name]
        validate(config, identity_only=True)
        with self.assertRaisesRegex(ValueError, '미입력'):
            validate(config)

    def test_invalid_ranges_and_management_paths_cannot_be_exported(self):
        cases = [dict(templateVmid=10001), dict(ipPoolStart='10.77.0.0'), dict(vmGateway='10.77.0.15'),
                 dict(ipPoolEnd='10.78.0.20'), dict(vmidEnd=9999), dict(nodeIngressPort=22),
                 dict(publicSshHost='https://example.test'), dict(vmBridge='vmbr0'),
                 dict(blockedNetworks=['198.51.100.0/24']), dict(blockedNetworks=['192.0.2.0/24', '10.77.0.0/24']),
                 dict(categoryId=True), dict(conntrackZones=[True]), dict(snippetStorage='absent'),
                 dict(nodeName='a'*33), dict(vmSubnet='198.51.100.0/24'), dict(nodeIngressPort=80),
                 dict(snippetDirectory='/var/lib/server-allday/node-helper/snippets')]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate(example() | changes)

    def test_one_set_of_values_produces_matching_backend_helper_and_manager_fields(self):
        config = example(); before = copy.deepcopy(config)
        files = prepare(config, 42, 7)
        self.assertEqual(before, config)
        self.assertEqual(6, len(files))
        self.assertEqual(7, files['02-configuration.body.json']['expectedVersion'])
        self.assertEqual(8, files['03-template.body.json']['expectedVersion'])
        self.assertEqual(42, files['helper.node.json']['serverId'])
        self.assertEqual(10000, files['helper.node.json']['vmIdMin'])
        self.assertEqual(config['vmGateway'], files['manager.node.fragment.json']['nodes']['42']['gateway'])
        self.assertNotIn('mode', files['manager.node.fragment.json'])
        self.assertNotIn('AVAILABLE', json.dumps(files))
        self.assertFalse(files['plan.json']['databaseWritesPerformed'])

    def test_no_tokens_or_unrecognized_settings_can_be_accidentally_packaged(self):
        with self.assertRaises(ValueError):
            validate(example() | {'worker_token': 'do-not-copy'})

    def test_no_gpu_exports_null_and_reserved_ip_cannot_enter_pool(self):
        config=example() | {'gpuEnabled':False,'gpuMappingRef':None,'excludedIps':['10.77.0.100']}
        files=prepare(config,57,1)
        self.assertFalse(files['02-configuration.body.json']['gpuEnabled'])
        self.assertIsNone(files['manager.node.fragment.json']['nodes']['57']['gpu_mapping'])
        with self.assertRaises(ValueError):validate(config | {'ipPoolEnd':'10.77.0.100'})
        with self.assertRaises(ValueError):validate(config | {'gpuMappingRef':'null'})

    def test_existing_output_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            write_new(path, {'first': True})
            with self.assertRaises(FileExistsError):
                write_new(path, {'overwrite': True})
            self.assertEqual({'first': True}, json.loads(path.read_text()))


if __name__ == '__main__':
    unittest.main()
