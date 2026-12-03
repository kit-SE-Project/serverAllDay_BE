import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import production_reconcile as recovery
from manager.common import Problem, RemoteProblem


class ProductionReconcileTests(unittest.TestCase):
    def setUp(self):
        discovery = patch.object(recovery, 'missing_targets', return_value=[])
        discovery.start()
        self.addCleanup(discovery.stop)
        self.config = {'backend_url': 'https://seboard.site', 'worker_id': 'worker', 'state_path': 'state.sqlite3'}
        self.operation = {'id': 'op-fixture', 'payload_hash': 'fixture-hash'}
        self.payload = {'jobId': 10, 'commandId': 'job:10:attempt:0:r0', 'rentalId': 20}
        self.evidence = {'returnJobId': 11}
        self.backend = Mock()
        self.backend.query.side_effect = RemoteProblem('WORKER_LEASE_INVALID', 409)
        self.client = Mock()
        self.client.request.return_value = (200, {}, {'status': 'SUPERSEDED', 'resourcesReleased': False})

    def test_backend_reconciliation_precedes_audited_local_failure(self):
        events = []
        self.client.request.side_effect = lambda *a, **k: (events.append('backend') or (200, {}, {'status': 'SUPERSEDED', 'resourcesReleased': False}))
        store = Mock()
        store.resolve_incomplete_operation.side_effect = lambda *a: (events.append('local') or {'auditId': 'audit-1'})
        with patch.object(recovery, 'inspect', return_value=(self.payload, {'version': 4}, {'status': 'RUNNING'}, self.evidence, self.backend)), \
             patch.object(recovery, 'backup', side_effect=lambda p: events.append('backup') or Path('backup.sqlite3')), \
             patch.object(recovery, 'Store', return_value=store), patch.object(recovery.Path, 'mkdir'), \
             patch.object(recovery.Path, 'write_text'), patch.object(recovery.Path, 'chmod'):
            self.assertEqual((20, 11), recovery.reconcile_operation(self.config, Mock(), self.operation, self.client))
        self.assertEqual(['backup', 'backend', 'local'], events)
        self.assertTrue(store.resolve_incomplete_operation.call_args.args[2]['backendSuperseded'])
        body = self.client.request.call_args.args[2]
        self.assertEqual(4, body['expectedVersion'])
        self.assertTrue(body['terminalConfirmed'] and body['accessBlocked'])

    def test_backend_failure_never_unlocks_local_operation(self):
        self.client.request.side_effect = RuntimeError('network unavailable')
        with patch.object(recovery, 'inspect', return_value=(self.payload, {'version': 4}, {'status': 'RUNNING'}, self.evidence, self.backend)), \
             patch.object(recovery, 'backup'), patch.object(recovery, 'Store') as store:
            with self.assertRaisesRegex(RuntimeError, 'network'):
                recovery.reconcile_operation(self.config, Mock(), self.operation, self.client)
            store.assert_not_called()

    def test_active_old_lease_never_unlocks_local_operation(self):
        self.backend.query.side_effect = None
        with patch.object(recovery, 'inspect', return_value=(self.payload, {'version': 4}, {'status': 'RUNNING'}, self.evidence, self.backend)), \
             patch.object(recovery, 'backup'), patch.object(recovery, 'Store') as store:
            with self.assertRaisesRegex(Problem, 'RECOVERY_OLD_LEASE_STILL_VALID'):
                recovery.reconcile_operation(self.config, Mock(), self.operation, self.client)
            store.assert_not_called()

    def test_returning_is_not_reported_as_returned(self):
        self.client.request.return_value = (200, {}, {'status': 'RETURNING', 'jobs': []})
        with self.assertRaisesRegex(RuntimeError, '반납 완료'):
            recovery.wait_for_returns(self.client, {20}, timeout=0)

    def test_returned_requires_allocation_and_ip_release(self):
        self.client.request.side_effect = [(200, {}, {'status': 'RETURNED', 'jobs': []}),
            (200, {}, {'allocations': [{'vmid': 6001}], 'ipLeases': [], 'gpuLease': {'ownerRentalId': None}})]
        with self.assertRaisesRegex(Problem, 'RECOVERY_RELEASE_UNCONFIRMED'):
            recovery.wait_for_returns(self.client, {20})

    def test_clean_node_does_not_login_or_stop_a_worker(self):
        with patch.object(recovery, 'ReadOnlyStore') as view, patch.object(recovery, 'Client') as client, \
             patch.object(recovery, 'stopped_worker') as stopped:
            view.return_value.rows.return_value = []
            self.assertEqual(set(), recovery.reconcile_rentals({'pve06': self.config}))
            client.assert_not_called()
            stopped.assert_not_called()

    def test_paused_worker_is_restarted_even_if_reconciliation_fails(self):
        config = dict(self.config, port=19096, agent_token='test-only-agent-token')
        with patch.object(recovery.workers, 'health', return_value={'status': 'UP'}), \
             patch.object(recovery, 'HttpClient'), patch.object(recovery, 'process_lock') as lock, \
             patch.object(recovery.workers, 'ensure_started') as restart:
            with self.assertRaisesRegex(RuntimeError, 'inspection failed'):
                with recovery.stopped_worker('pve06', config):
                    raise RuntimeError('inspection failed')
            lock.return_value.__exit__.assert_called_once()
            restart.assert_called_once_with({'pve06': config})

    def test_check_inspects_without_stopping_backing_up_or_writing(self):
        operation = dict(self.operation, reason='STALE_REVISION', payload=json.dumps({'type': 'START'}), status='UNKNOWN')
        with patch.object(recovery, 'ReadOnlyStore') as view, patch.object(recovery, 'Client'), \
             patch.object(recovery, 'inspect', return_value=(dict(self.payload, vmid=6001), {}, {}, {'vmAbsent': True}, None)), \
             patch.object(recovery, 'stopped_worker') as stopped, patch.object(recovery, 'reconcile_operation') as reconcile:
            view.return_value.rows.return_value = [operation]
            self.assertEqual(set(), recovery.reconcile_rentals({'pve06': self.config}, check=True))
            stopped.assert_not_called()
            reconcile.assert_not_called()


class MissingVmReconcileTests(unittest.TestCase):
    def setUp(self):
        self.config = {'backend_url': 'https://seboard.site', 'worker_token': 'test-only-worker',
                       'state_path': 'state.sqlite3', 'server_ids': [2], 'proxmox': {},
                       'nodes': {'2': {'node_name': 'pve06'}}}
        self.target = {'serverId': 2, 'rentalId': 20, 'vmid': 6001, 'status': 'ACTIVE'}
        self.rental = {'id': 20, 'status': 'ACTIVE', 'version': 7, 'contractEnd': '2099-01-01T00:00:00Z'}
        self.proof = {'accessBlocked': True, 'manualDeleteUpid': 'UPID:verified-manual-delete'}
        self.client = Mock()
        self.client.request.side_effect = self.request
        self.writes = []

    def request(self, method, path, body=None, headers=None):
        if method == 'GET':
            return 200, {}, self.rental if path == '/api/v1/rentals/20' else {}
        self.writes.append((path, body, headers))
        return 202, {}, {'id': 20, 'status': 'RETURNING'}

    def test_running_or_stopped_vm_is_preserved_without_admin_login(self):
        with patch.object(recovery, 'HttpClient') as backend, patch.object(recovery, 'PveClient') as api:
            backend.return_value.call.return_value = [self.target]
            for status in ('running', 'stopped', 'paused'):
                api.return_value.call.return_value = [{'vmid': 6001, 'status': status}]
                self.assertEqual([], recovery.missing_targets(self.config))

    def test_missing_vm_listing_only_creates_a_candidate_not_a_return(self):
        with patch.object(recovery, 'HttpClient') as backend, patch.object(recovery, 'PveClient') as api:
            backend.return_value.call.return_value = [self.target]
            api.return_value.call.return_value = []
            self.assertEqual([self.target], recovery.missing_targets(self.config))
            self.assertTrue(all(call.args[0] == 'GET' for call in api.return_value.call.call_args_list))

    def test_confirmed_deletion_starts_return_even_with_time_remaining(self):
        with patch.object(recovery, 'inspect_deleted_rental', return_value=self.proof), \
             patch.object(recovery, 'backup', return_value=Path('backup.sqlite3')), \
             patch.object(recovery.Path, 'mkdir'), patch.object(recovery.Path, 'write_text'), \
             patch.object(recovery.Path, 'chmod'):
            self.assertEqual(20, recovery.reconcile_missing_vm(self.config, Mock(), self.target, self.client))
        self.assertEqual('/api/v1/admin/rentals/20/force-return', self.writes[0][0])
        self.assertEqual(7, self.writes[0][1]['expectedVersion'])
        self.assertIn('Idempotency-Key', self.writes[0][2])
        self.assertNotIn('return-verification', self.writes[0][0])

    def test_check_does_not_close_access_backup_or_start_return(self):
        with patch.object(recovery, 'inspect_deleted_rental', return_value=self.proof), \
             patch.object(recovery, 'backup') as backup, patch.object(recovery, 'block_deleted_rental_access') as close:
            self.assertIsNone(recovery.reconcile_missing_vm(self.config, Mock(), self.target, self.client, check=True))
            backup.assert_not_called()
            close.assert_not_called()
        self.assertEqual([], self.writes)

    def test_uncertain_deletion_never_starts_return(self):
        with patch.object(recovery, 'inspect_deleted_rental', side_effect=Problem('RECOVERY_DELETE_UNCONFIRMED')), \
             patch.object(recovery, 'backup') as backup:
            with self.assertRaisesRegex(Problem, 'RECOVERY_DELETE_UNCONFIRMED'):
                recovery.reconcile_missing_vm(self.config, Mock(), self.target, self.client)
            backup.assert_not_called()
        self.assertEqual([], self.writes)

    def test_open_old_ingress_is_closed_and_rechecked_before_return(self):
        events = []
        def inspect(*args, **kwargs):
            events.append('inspect')
            return dict(self.proof, accessBlocked=len(events) > 1)
        def close(*args):
            events.append('close')
            return {'enabled': False, 'oldConnectionsCleared': True}
        with patch.object(recovery, 'inspect_deleted_rental', side_effect=inspect), \
             patch.object(recovery, 'block_deleted_rental_access', side_effect=close), \
             patch.object(recovery, 'backup', return_value=Path('backup.sqlite3')), \
             patch.object(recovery.Path, 'mkdir'), patch.object(recovery.Path, 'write_text'), \
             patch.object(recovery.Path, 'chmod'):
            recovery.reconcile_missing_vm(self.config, Mock(), self.target, self.client)
        self.assertEqual(['inspect', 'close', 'inspect'], events)
        self.assertEqual(1, len(self.writes))

    def test_new_return_is_staged_without_claiming_or_running_it(self):
        job = {'id': 31, 'serverId': 2, 'rentalId': 20, 'type': 'RETURN', 'status': 'PENDING',
               'desiredRevision': 1, 'commandId': 'job:31:attempt:0:r1'}
        view = Mock()
        view.row.return_value = None
        with patch.object(recovery, 'HttpClient') as backend, patch.object(recovery, 'Store') as store:
            backend.return_value.call.return_value = [job]
            recovery.stage_pending_return(self.config, view, 20)
            store.return_value.job.assert_called_once_with(31, job['commandId'], 'DEFERRED', job)
            backend.return_value.call.assert_called_once_with('GET', '/api/internal/jobs')


if __name__ == '__main__':
    unittest.main()
