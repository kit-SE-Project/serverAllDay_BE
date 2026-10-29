import copy
import json
from pathlib import Path
import tempfile
import unittest
from local import apply_runtime_profile

class RuntimeProfileTests(unittest.TestCase):
    def test_saved_real_mode_overrides_presentation_defaults_on_every_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'profile.json'
            path.write_text(json.dumps({'mode':'REAL_TEST','realRentalMemberIds':[10000,10001,10002]}))
            env={'DEMO_SEED_ENABLED':'true','DEMO_WORKER_ENABLED':'true','DEV_SEED_ENABLED':'true'}
            result=apply_runtime_profile(copy.deepcopy(env),path)
            for flag in ['DEMO_SEED_ENABLED','DEMO_WORKER_ENABLED','DEV_SEED_ENABLED','DEV_AUTH_ENABLED']:
                self.assertEqual('false',result[flag])
            self.assertEqual('true',result['REAL_TEST_ENABLED'])
            self.assertEqual('true',result['DEMO_AUTH_ENABLED'])
            self.assertEqual('10000,10001,10002',result['REAL_RENTAL_MEMBER_IDS'])
    def test_missing_profile_preserves_old_test_environment_and_invalid_profile_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'profile.json';self.assertEqual({'test':'value'},apply_runtime_profile({'test':'value'},path))
            path.write_text(json.dumps({'mode':'REAL_TEST','realRentalMemberIds':[True]}))
            with self.assertRaises(RuntimeError):apply_runtime_profile({},path)
    def test_reservation_opening_survives_restart_without_enabling_mock_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'profile.json'
            path.write_text(json.dumps({'mode':'REAL_TEST','realRentalMemberIds':[10000,10001,10002],'reservationOpenServerIds':[57]}))
            result=apply_runtime_profile({},path)
            self.assertEqual('57',result['RESERVATION_OPEN_SERVER_IDS']);self.assertEqual('false',result['DEMO_WORKER_ENABLED'])

    def test_filming_mode_is_scoped_has_deadline_and_can_be_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'profile.json'
            profile={'mode':'REAL_TEST','realRentalMemberIds':[10000],'immediateReservation':{'memberId':10000,'serverId':57,'until':'2026-10-27T13:00:00Z'}}
            path.write_text(json.dumps(profile));env=apply_runtime_profile({},path)
            self.assertEqual('10000',env['IMMEDIATE_RESERVATION_MEMBER_ID']);self.assertEqual('57',env['IMMEDIATE_RESERVATION_SERVER_ID'])
            self.assertEqual('2026-10-27T13:00:00+00:00',env['IMMEDIATE_RESERVATION_UNTIL'])
            del profile['immediateReservation'];path.write_text(json.dumps(profile));env=apply_runtime_profile(env,path)
            self.assertEqual('',env['IMMEDIATE_RESERVATION_UNTIL'])

    def test_non_expiring_auth_survives_restart_without_changing_other_test_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'profile.json'
            profile={'mode':'REAL_TEST','realRentalMemberIds':[10000],'testAuthNoExpiry':True}
            path.write_text(json.dumps(profile))
            for _ in range(2):
                env=apply_runtime_profile({},path)
                self.assertEqual('true',env['TEST_AUTH_NO_EXPIRY'])
                self.assertEqual('false',env['DEMO_WORKER_ENABLED'])
            del profile['testAuthNoExpiry'];path.write_text(json.dumps(profile))
            self.assertEqual('false',apply_runtime_profile(env,path)['TEST_AUTH_NO_EXPIRY'])
            profile['testAuthNoExpiry']='true';path.write_text(json.dumps(profile))
            with self.assertRaises(RuntimeError):apply_runtime_profile({},path)

    def test_no_expiry_mode_survives_restart_and_explicit_removal_disables_it(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'profile.json'
            profile={'mode':'REAL_TEST','realRentalMemberIds':[10000],'immediateReservation':{'memberId':10000,'serverId':57,'noExpiry':True}}
            path.write_text(json.dumps(profile))
            for _ in range(2):
                env=apply_runtime_profile({},path)
                self.assertEqual('true',env['IMMEDIATE_RESERVATION_NO_EXPIRY']);self.assertEqual('',env['IMMEDIATE_RESERVATION_UNTIL'])
                self.assertEqual('10000',env['IMMEDIATE_RESERVATION_MEMBER_ID']);self.assertEqual('57',env['IMMEDIATE_RESERVATION_SERVER_ID'])
            del profile['immediateReservation'];path.write_text(json.dumps(profile));env=apply_runtime_profile(env,path)
            self.assertEqual('false',env['IMMEDIATE_RESERVATION_NO_EXPIRY'])

    def test_two_approved_accounts_share_immediate_test_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'profile.json'
            profile={'mode':'REAL_TEST','realRentalMemberIds':[10000,10001],'testAuthNoExpiry':True,'immediateReservation':{'memberIds':[10000,10001],'serverId':57,'noExpiry':True}}
            path.write_text(json.dumps(profile));env=apply_runtime_profile({},path)
            self.assertEqual('10000,10001',env['IMMEDIATE_RESERVATION_MEMBER_IDS']);self.assertEqual('0',env['IMMEDIATE_RESERVATION_MEMBER_ID'])
            profile['immediateReservation']['memberIds']=[True];path.write_text(json.dumps(profile))
            with self.assertRaises(RuntimeError):apply_runtime_profile({},path)

if __name__=='__main__':unittest.main()
