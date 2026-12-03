import copy
from datetime import datetime, timezone
import unittest
from unittest.mock import Mock

import test_start_recovery as fixtures
from manager.common import Problem
from manager.manual_delete_recovery import block_deleted_rental_access, inspect_deleted_rental


class ManualDeleteRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.StartRecoveryTests('test_read_only_evidence_preserves_unknown_and_secrets')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        f = self.f
        f.store.finish(f.identifier, 'SUCCEEDED', {})
        self.target = {'serverId': 57, 'rentalId': 20, 'vmid': 10000, 'desiredRevision': 0,
                       'gpuGeneration': 0, 'status': 'ACTIVE'}
        self.rental = {'id': 20, 'serverId': 57, 'status': 'ACTIVE', 'desiredRevision': 0,
                       'contractEnd': '2099-01-01T00:00:00Z', 'vm': {'vmid': 10000, 'ip': f.p['ip']}}
        self.locks = {'rentalId': 20, 'serverId': 57,
            'gpuLease': {'ownerRentalId': 20, 'ownerVmid': 10000, 'generation': 0, 'state': 'HELD'},
            'allocations': [{'id': 1, 'serverId': 57, 'rentalId': 20, 'vmid': 10000}],
            'ipLeases': [{'id': 1, 'serverId': 57, 'rentalId': 20, 'address': f.p['ip']}]}
        self.vms = []
        self.tasks = []
        self.content = []
        self.task_ok = True
        self.history = [{'type': 'qmdestroy', 'id': '10000', 'status': 'OK',
                         'starttime': int(datetime.now(timezone.utc).timestamp()) + 1,
                         'upid': 'UPID:pve01:fixture:qmdestroy:10000:root@pam:'}]
        f.helper['vms'] = []
        for item in f.checks:
            if item['kind'] == 'VM' or item['kind'].startswith('VOLUMES:'):
                item.update(status='PASS', remaining=[])
        self.api = Mock()
        self.api.call.side_effect = self.api_call

    def api_call(self, method, path):
        self.assertEqual('GET', method)
        if 'source=active' in path:
            return copy.deepcopy(self.tasks)
        if 'source=all' in path:
            return copy.deepcopy(self.history)
        if '/tasks/' in path and path.endswith('/status'):
            return {'type': 'qmdestroy', 'id': '10000', 'status': 'stopped', 'exitstatus': 'OK' if self.task_ok else 'ERROR'}
        if path.endswith('/qemu'):
            return copy.deepcopy(self.vms)
        if path.endswith('/storage'):
            return [{'storage': 'local', 'active': 1}, {'storage': 'local-lvm', 'active': 1}]
        if path.endswith('/content'):
            return copy.deepcopy(self.content)
        self.fail(path)

    def inspect(self, **kwargs):
        return inspect_deleted_rental(self.f.store, self.f.cfg, self.target, self.rental, self.locks,
                                      api=self.api, transport=self.f.transport, **kwargs)

    def test_remaining_rental_period_does_not_hide_a_verified_deleted_vm(self):
        proof = self.inspect()
        self.assertTrue(proof['vmAbsent'] and proof['volumesAbsent'])
        self.assertEqual('ACTIVE', proof['rentalStatus'])
        self.assertFalse(proof['returnCompleted'])
        self.assertFalse(proof['resourcesReleased'])
        self.assertEqual(3, len(proof['snippetIds']))
        self.assertNotIn('fixture-must-not-be-printed', str(proof))
        self.assertTrue(all(call.args[0] == 'GET' for call in self.api.call.call_args_list))

    def test_stopped_vm_is_not_a_deleted_vm(self):
        self.vms = [{'vmid': 10000, 'status': 'stopped'}]
        with self.assertRaisesRegex(Problem, 'RECOVERY_VM_STILL_PRESENT'):
            self.inspect()

    def test_between_slots_free_gpu_does_not_hide_deleted_retained_vm(self):
        self.target['status'] = self.rental['status'] = 'RETAINED'
        self.locks['gpuLease'].update(state='FREE', ownerRentalId=None, ownerVmid=None)
        proof = self.inspect()
        self.assertTrue(proof['vmAbsent'])
        self.assertEqual('RETAINED', proof['rentalStatus'])

    def test_missing_vm_without_successful_delete_task_is_not_enough(self):
        self.history = []
        with self.assertRaisesRegex(Problem, 'RECOVERY_DELETE_UNCONFIRMED'):
            self.inspect()

    def test_failed_or_prior_allocation_delete_cannot_end_current_rental(self):
        self.task_ok = False
        with self.assertRaisesRegex(Problem, 'RECOVERY_DELETE_UNCONFIRMED'):
            self.inspect()
        self.task_ok = True
        self.history[0]['starttime'] = 0
        with self.assertRaisesRegex(Problem, 'RECOVERY_DELETE_UNCONFIRMED'):
            self.inspect()

    def test_orphan_disk_or_active_delete_prevents_reconciliation(self):
        self.content = [{'volid': 'local-lvm:vm-10000-disk-0', 'vmid': 10000}]
        with self.assertRaisesRegex(Problem, 'RECOVERY_VOLUMES_STILL_PRESENT'):
            self.inspect()
        self.content = []
        self.tasks = [{'type': 'qmdestroy', 'id': '10000'}]
        with self.assertRaisesRegex(Problem, 'RECOVERY_ACTIVE_TASKS'):
            self.inspect()

    def test_backend_and_helper_ownership_changes_are_refused(self):
        self.locks['gpuLease']['ownerRentalId'] = 21
        with self.assertRaisesRegex(Problem, 'RECOVERY_RESOURCE_OWNER_CHANGED'):
            self.inspect()
        self.locks['gpuLease']['ownerRentalId'] = 20
        self.f.helper['ownerRentalId'] = 21
        with self.assertRaisesRegex(Problem, 'RECOVERY_HELPER_OWNER_CHANGED'):
            self.inspect()

    def test_unresolved_other_operation_is_refused(self):
        self.f.store.finish(self.f.identifier, 'UNKNOWN', reason='PROCESS_INTERRUPTED')
        with self.assertRaisesRegex(Problem, 'RECOVERY_UNSUPPORTED_EXECUTION'):
            self.inspect()

    def test_open_ingress_is_only_accepted_for_read_only_preflight(self):
        self.f.helper['accessEnabled'] = True
        self.f.helper['ingress'].update(target=self.f.p['ip'], mappingCount=1, leaseValid=True)
        with self.assertRaisesRegex(Problem, 'RECOVERY_ACCESS_BLOCK_UNCONFIRMED'):
            self.inspect()
        proof = self.inspect(allow_open=True)
        self.assertFalse(proof['accessBlocked'])

    def test_access_closure_is_fenced_to_same_deleted_rental_and_generation(self):
        proof = self.inspect()
        operations = []
        def transport(request):
            operations.append(request)
            result = self.f.helper if request['operation'] == 'READ_STATUS' else {'enabled': False, 'oldConnectionsCleared': True}
            return dict(request, ok=True, mode='system', result=result)
        block_deleted_rental_access(self.f.cfg, proof, transport=transport)
        self.assertEqual(['READ_STATUS', 'DISABLE_INGRESS'], [q['operation'] for q in operations])
        self.assertEqual(4, operations[-1]['generation'])
        self.assertEqual(8, operations[-1]['controlRevision'])
        self.f.helper['ownerRentalId'] = 21
        operations.clear()
        with self.assertRaisesRegex(Problem, 'RECOVERY_HELPER_OWNER_CHANGED'):
            block_deleted_rental_access(self.f.cfg, proof, transport=transport)
        self.assertEqual(1, len(operations))


if __name__ == '__main__':
    unittest.main()
