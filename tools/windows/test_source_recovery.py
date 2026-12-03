"""Source recovery must preserve SSH restrictions and never grant a shell or infer a public IP."""
import base64
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import source_recovery as client

spec = importlib.util.spec_from_file_location('helper_source_recovery', Path(__file__).resolve().parents[1] / 'proxmox/helper_source_recovery.py')
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)
KEY = base64.b64encode(b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20' + bytes(range(32))).decode()
OTHER = base64.b64encode(b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20' + bytes(reversed(range(32)))).decode()


def line(sources='192.168.63.31', key=KEY):
    return f'from="{sources}",restrict,command="{server.HELPER_COMMAND}" ssh-ed25519 {key} manager\n'


class RestrictedSourceRecoveryTests(unittest.TestCase):
    def test_adds_only_the_peer_address_and_preserves_all_other_lines_and_options(self):
        previous = '# preserve\n' + line(key=OTHER) + line() + '\n'
        result, changed = server.updated_keys(previous, KEY, '202.31.139.108')
        self.assertTrue(changed)
        self.assertEqual('# preserve\n' + line(key=OTHER) + line('192.168.63.31,202.31.139.108') + '\n', result)

    def test_repeated_recovery_is_idempotent(self):
        previous = line('192.168.63.31,202.31.139.108')
        self.assertEqual((previous, False), server.updated_keys(previous, KEY, '202.31.139.108'))

    def test_refuses_duplicate_or_unregistered_keys(self):
        for previous in (line() + line(), line(key=OTHER), ''):
            with self.subTest(previous=previous), self.assertRaises(ValueError):
                server.updated_keys(previous, KEY, '202.31.139.108')

    def test_never_repairs_a_key_with_changed_command_or_missing_restrictions(self):
        for previous in (line().replace(',restrict', ''), line().replace(server.HELPER_COMMAND, '/bin/sh'),
                         line().replace(',restrict', ',restrict,permitopen="*:22"'), line().replace('from="192.168.63.31",', '')):
            with self.subTest(previous=previous), self.assertRaises(ValueError):
                server.updated_keys(previous, KEY, '202.31.139.108')

    def test_refuses_broad_or_unreviewed_source_patterns(self):
        for source in ('*', '192.168.0.0/16', '*.kumoh.ac.kr', '!202.31.139.108', '192.168.63.31, *'):
            with self.subTest(source=source), self.assertRaises(ValueError):
                server.updated_keys(line(source), KEY, '202.31.139.108')

    def test_does_not_silently_remove_older_sources_at_the_limit(self):
        previous = line(','.join('192.168.1.' + str(i) for i in range(1, 9)))
        with self.assertRaisesRegex(ValueError, 'Source limit'):
            server.updated_keys(previous, KEY, '202.31.139.108')
        self.assertEqual((previous, False), server.updated_keys(previous, KEY, '192.168.1.1'))

    def test_uses_the_server_observed_connection_not_an_ip_lookup_service(self):
        self.assertEqual('202.31.139.108', server.peer_source('202.31.139.108 50000 192.168.68.103 22'))

    def test_rejects_missing_malformed_or_injected_connection_metadata(self):
        for value in ('', '202.31.139.108', '127.0.0.1 5000 192.168.68.103 22',
                      '202.31.139.108 0 192.168.68.103 22', '202.31.139.108 65536 192.168.68.103 22',
                      '202.31.139.108 5000 192.168.68.103 22 extra', '::1 5000 192.168.68.103 22'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                server.peer_source(value)

    def test_registration_accepts_only_a_plain_valid_ed25519_key(self):
        self.assertEqual(KEY, server.public_key('ssh-ed25519 ' + KEY))
        for value in ('ssh-rsa ' + KEY, 'restrict ssh-ed25519 ' + KEY, 'ssh-ed25519 !', 'ssh-ed25519 AAAA'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                server.public_key(value)


class RecoveryConsoleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.configs = {'pve01': {'server_ids': [1]}, 'pve06': {'server_ids': [2]}, 'pve07': {'server_ids': [3]}}

    def test_check_does_not_register_keys_change_sources_or_start_workers(self):
        with patch.object(client.workers, 'load_configs', return_value=self.configs), \
             patch.object(client, 'RECOVERY', self.root), patch.object(client, 'verify_helper'), \
             patch.object(client.workers, 'show_status'), patch.object(client.workers, 'ensure_started') as start, \
             patch.object(client, 'recovery_key') as key, patch.object(client, 'register') as register, \
             patch.object(client, 'use_recovery') as recover, patch.object(client, 'reconcile_rentals') as reconcile, \
             patch('sys.argv', ['recovery', '--check']):
            self.assertEqual(0, client.main())
            reconcile.assert_called_once_with(self.configs, check=True)
            for operation in (start, key, register, recover):
                operation.assert_not_called()

    def test_failed_registered_recovery_does_not_fall_back_to_a_root_password(self):
        for name in self.configs:
            directory = self.root / name
            directory.mkdir()
            (directory / 'registration.json').write_text('{}')
        with patch.object(client.workers, 'load_configs', return_value=self.configs), \
             patch.object(client, 'RECOVERY', self.root), patch.object(client.workers, 'ensure_started'), \
             patch.object(client, 'recovery_key'), patch.object(client, 'register') as register, \
             patch.object(client, 'use_recovery', side_effect=RuntimeError('denied')), \
             patch.object(client, 'wait_for_observations') as wait, patch('sys.argv', ['recovery']):
            self.assertEqual(1, client.main())
            register.assert_not_called()
            wait.assert_not_called()
            self.assertEqual('FAILED', json.loads((self.root / 'pve06.status.json').read_text())['stage'])

    def test_recovery_ssh_keeps_host_verification_and_disables_other_credentials(self):
        config = {'server_ids': [2], 'nodes': {'2': {'helper': {'host': '192.168.68.103', 'known_hosts_file': 'trusted-hosts'}}}}
        with patch.object(client.paramiko, 'SSHClient') as factory:
            key = Mock()
            client.connect(config, 'allday-recovery', key=key)
            factory.return_value.load_host_keys.assert_called_once_with('trusted-hosts')
            policy = factory.return_value.set_missing_host_key_policy.call_args.args[0]
            self.assertIsInstance(policy, client.paramiko.RejectPolicy)
            args = factory.return_value.connect.call_args.kwargs
            self.assertIs(key, args['pkey'])
            self.assertFalse(args['look_for_keys'])
            self.assertFalse(args['allow_agent'])

    def test_selecting_pve01_does_not_re_register_the_other_nodes(self):
        with patch.object(client.workers, 'load_configs', return_value=self.configs), \
             patch.object(client, 'RECOVERY', self.root), patch.object(client.workers, 'ensure_started'), \
             patch.object(client, 'recovery_key'), patch.object(client, 'verify_helper') as verify, \
             patch.object(client, 'register', return_value={'sourceIp': '202.31.139.108', 'changed': False}) as register, \
             patch.object(client, 'wait_for_observations', return_value=True) as wait, \
             patch.object(client, 'reconcile_rentals') as reconcile, \
             patch('sys.argv', ['recovery', '--setup', '--node', 'pve01']):
            self.assertEqual(0, client.main())
            self.assertEqual('pve01', register.call_args.args[0])
            self.assertEqual(1, register.call_count)
            verify.assert_called_once_with('pve01', self.configs['pve01'])
            self.assertEqual(['pve01'], list(wait.call_args.args[0]))
            self.assertEqual(['pve01'], list(reconcile.call_args.args[0]))

    def test_config_loader_uses_existing_pve01_profile_and_rejects_a_wrong_node(self):
        paths = {}
        for index, name in enumerate(self.configs, 1):
            paths[name] = self.root / (name + '.json')
            paths[name].write_text(json.dumps({'mode': 'PROXMOX', 'bind': '127.0.0.1',
                'backend_url': 'https://seboard.site', 'server_ids': [index],
                'nodes': {str(index): {'node_name': name}}}))
        with patch.object(client.workers, 'CONFIG_FILES', paths):
            self.assertEqual(['pve01', 'pve06', 'pve07'], list(client.workers.load_configs()))
            config = json.loads(paths['pve01'].read_text())
            config['nodes']['1']['node_name'] = 'pve06'
            paths['pve01'].write_text(json.dumps(config))
            with self.assertRaises(ValueError):
                client.workers.load_configs()

    def test_unreachable_node_does_not_prevent_other_nodes_from_reconciling(self):
        for name in self.configs:
            directory = self.root / name
            directory.mkdir()
            (directory / 'registration.json').write_text('{}')
        def recover(name, config, key):
            if name == 'pve01':
                raise RuntimeError('node unreachable')
            return {'sourceIp': '192.168.63.31', 'changed': False}
        with patch.object(client.workers, 'load_configs', return_value=self.configs), \
             patch.object(client, 'RECOVERY', self.root), patch.object(client.workers, 'ensure_started'), \
             patch.object(client, 'recovery_key'), patch.object(client, 'verify_helper'), \
             patch.object(client, 'use_recovery', side_effect=recover), \
             patch.object(client, 'reconcile_rentals') as reconcile, \
             patch.object(client, 'wait_for_observations', return_value=True) as wait, \
             patch('sys.argv', ['recovery']):
            self.assertEqual(1, client.main())
            self.assertEqual(['pve06', 'pve07'], list(reconcile.call_args.args[0]))
            self.assertEqual(['pve06', 'pve07'], list(wait.call_args.args[0]))


if __name__ == '__main__':
    unittest.main()
