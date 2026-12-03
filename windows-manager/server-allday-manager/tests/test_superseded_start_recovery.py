"""Reproduce expiry during START, including a VM manually removed afterward."""
import unittest

import test_start_recovery as fixtures
from manager.common import Problem, RemoteProblem
from manager.recovery import inspect_start_for_return


class SupersededStartRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.StartRecoveryTests('test_read_only_evidence_preserves_unknown_and_secrets')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        f = self.f
        f.store.finish(f.identifier, 'UNKNOWN', reason='STALE_REVISION')
        f.backend.call.return_value = [dict(f.return_claim, status='PENDING')]
        f.backend.query.side_effect = [RemoteProblem('STALE_REVISION', 409), RemoteProblem('WORKER_LEASE_INVALID', 409)]
        self.absent = False
        self.extra_disk = False
        f.api.call.side_effect = self.api_call

    def api_call(self, method, path):
        self.assertEqual('GET', method)
        if path.endswith('/qemu'):
            return [] if self.absent else [{'vmid': 10000}]
        if path.endswith('/storage'):
            return [{'storage': 'local', 'active': 1}, {'storage': 'local-lvm', 'active': 1}]
        if path.endswith('/content') and self.absent:
            return [{'volid': 'local-lvm:vm-10000-orphan', 'vmid': 10000}] if self.extra_disk else []
        return self.f.api_call(method, path)

    def inspect(self):
        f = self.f
        return inspect_start_for_return(f.store, f.cfg, f.identifier, f.p['commandId'], 759286,
                                        f.backend, api=f.api, transport=f.transport, superseded=True)

    def resolve(self, evidence):
        return self.f.store.resolve_incomplete_operation(self.f.identifier, self.f.operation['payload_hash'],
                    evidence, 'test-operator', 'Confirmed superseded START; existing RETURN must verify its own cleanup')

    def remove_vm(self):
        self.absent = True
        for check in self.f.checks:
            if check['kind'] == 'VM' or check['kind'].startswith('VOLUMES:'):
                check.update(status='PASS', remaining=[])

    def test_expiry_with_running_vm_preserves_resources_until_normal_return(self):
        proof = self.inspect()
        self.assertEqual('running', proof['vmState'])
        self.assertFalse(proof['vmAbsent'])
        self.assertEqual('SUPERSEDED_STARTED_RETURN_PENDING', proof['recoveryKind'])
        self.assertEqual('UNKNOWN', self.f.store.row('SELECT status FROM operations WHERE id=?', self.f.identifier)['status'])
        self.assertTrue(all(call.args[0] == 'GET' for call in self.f.api.call.call_args_list))
        self.assertNotIn('fixture-must-not-be-printed', str(proof))

    def test_manual_delete_is_not_mistaken_for_a_completed_return(self):
        self.remove_vm()
        proof = self.inspect()
        self.assertTrue(proof['vmAbsent'])
        self.assertEqual('absent', proof['vmState'])
        self.assertEqual(3, len(proof['snippetIds']))
        self.assertNotIn('verification', proof)
        with self.assertRaisesRegex(Problem, 'RECOVERY_EVIDENCE_INCOMPLETE'):
            self.resolve(proof)
        self.assertFalse(self.f.store.rows('SELECT * FROM recovery_audits'))

    def test_backend_reconciliation_is_required_before_local_unlock(self):
        proof = self.inspect()
        with self.assertRaisesRegex(Problem, 'RECOVERY_EVIDENCE_INCOMPLETE'):
            self.resolve(proof)
        proof['backendSuperseded'] = True
        first = self.resolve(proof)
        self.assertEqual('FAILED', first['status'])
        self.assertEqual('RECOVERED_SUPERSEDED_START', self.f.store.row('SELECT reason FROM operations WHERE id=?', self.f.identifier)['reason'])
        self.assertEqual(2, len(self.f.store.rows('SELECT * FROM effects WHERE operation_id=?', self.f.identifier)))
        self.assertEqual('BLOCKED', self.f.store.row('SELECT stage FROM jobs WHERE job_id=759286')['stage'])
        self.assertTrue(self.resolve(proof)['alreadyResolved'])

    def test_absent_vm_with_an_orphan_disk_cannot_unlock(self):
        self.remove_vm()
        self.extra_disk = True
        with self.assertRaisesRegex(Problem, 'RECOVERY_MANIFEST_MISMATCH'):
            self.inspect()

    def test_foreign_vm_owner_cannot_unlock(self):
        self.f.vm['description'] = 'Server Allday rental=21 server=57'
        with self.assertRaisesRegex(Problem, 'RECOVERY_VM_OWNER_MISMATCH'):
            self.inspect()

    def test_newer_return_must_be_authoritatively_pending(self):
        self.f.backend.call.return_value = []
        with self.assertRaisesRegex(Problem, 'RECOVERY_RETURN_INTENT_CHANGED'):
            self.inspect()

    def test_unknown_lease_and_live_physical_task_cannot_unlock(self):
        self.f.backend.query.side_effect = RemoteProblem('TRANSPORT_UNCERTAIN', 503)
        with self.assertRaisesRegex(Problem, 'RECOVERY_OLD_LEASE_UNCONFIRMED'):
            self.inspect()
        self.f.backend.query.side_effect = RemoteProblem('WORKER_LEASE_INVALID', 409)
        self.f.tasks = [{'type': 'qmclone'}]
        with self.assertRaisesRegex(Problem, 'RECOVERY_ACTIVE_TASKS'):
            self.inspect()

    def test_helper_generation_drift_after_inspection_cannot_unlock(self):
        proof = self.inspect()
        proof['backendSuperseded'] = True
        self.f.store.execute('UPDATE helper_workflows SET current_generation=current_generation+1 WHERE operation_id=?', self.f.identifier)
        with self.assertRaisesRegex(Problem, 'RECOVERY_HELPER_OWNER_CHANGED'):
            self.resolve(proof)
        self.assertFalse(self.f.store.rows('SELECT * FROM recovery_audits'))

    def test_open_access_and_incomplete_task_results_cannot_unlock(self):
        self.f.helper['accessEnabled'] = True
        with self.assertRaisesRegex(Problem, 'RECOVERY_ACCESS_BLOCK_UNCONFIRMED'):
            self.inspect()
        self.f.helper['accessEnabled'] = False
        self.f.backend.query.side_effect = RemoteProblem('WORKER_LEASE_INVALID', 409)
        self.f.task_ok = False
        with self.assertRaisesRegex(Problem, 'RECOVERY_TASKS_UNCONFIRMED'):
            self.inspect()


if __name__ == '__main__':
    unittest.main()
