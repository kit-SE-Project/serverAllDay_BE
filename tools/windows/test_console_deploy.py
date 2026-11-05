"""Deployment cannot interrupt a live rental or bypass uncleared ownership."""
import copy
import unittest

from deploy_console_policy import idle


class IdleTests(unittest.TestCase):
    def setUp(self):
        self.safe = {'database': {'ok': True, 'rentals': []}, 'local': {'operations': []},
                     'helper': {'ok': True, 'ownerRentalId': None, 'accessEnabled': False,
                                'needsRecovery': False, 'pendingCleanup': []}}

    def test_empty_node_can_be_deployed(self):
        idle(self.safe)

    def test_all_live_rental_phases_refuse_deployment(self):
        for state in ['ACTIVE', 'READY', 'PROVISIONING', 'RETURNING']:
            with self.subTest(state=state):
                snapshot = copy.deepcopy(self.safe)
                snapshot['database']['rentals'] = [{'status': state}]
                with self.assertRaises(RuntimeError): idle(snapshot)

    def test_uncleared_owner_access_and_running_agent_refuse_deployment(self):
        for change in [{'ownerRentalId': 1000010}, {'accessEnabled': True}, {'needsRecovery': True},
                       {'pendingCleanup': ['10.10.0.102']}, {'ok': False}]:
            with self.subTest(change=change):
                snapshot = copy.deepcopy(self.safe)
                snapshot['helper'].update(change)
                with self.assertRaises(RuntimeError): idle(snapshot)
        self.safe['local']['operations'] = [{'status': 'RUNNING'}]
        with self.assertRaises(RuntimeError): idle(self.safe)
