"""Recovery selection and refusal tests; no real service or VM mutations."""
import copy
from contextlib import nullcontext
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from operator_diagnostics import recovery_plan,retry_guard
import operator_monitor as monitor


class RecoverySelectionTests(unittest.TestCase):
    def setUp(self):
        self.op={'id':'op-fixture','command_id':'job:10:attempt:0:r0','status':'UNKNOWN','type':'START','reason':'HELPER_TASK_IN_PROGRESS','rentalId':1,'serverId':57,'desiredRevision':0}
        self.effects=[{'step':'quiesce','status':'SUCCEEDED'}]
        self.jobs=[{'job_id':11,'type':'RETURN','rentalId':1,'serverId':57,'desiredRevision':1,'stage':'DEFERRED','operation_id':None}]

    def test_generation_rejection_selects_only_existing_return_profile(self):
        plan,why=recovery_plan(self.op,self.effects,self.jobs)
        self.assertIsNone(why);self.assertEqual('recover_start.py',plan['script'])
        self.assertIn('--before-generation',plan['args']);self.assertIn('11',plan['args'])

    def test_no_unknown_means_no_recovery(self):
        for status in ['SUCCEEDED','FAILED','RUNNING']:
            with self.subTest(status=status):
                op=dict(self.op,status=status);self.assertIsNone(recovery_plan(op,self.effects,self.jobs)[0])

    def test_no_return_or_foreign_return_is_refused(self):
        for change in [None,{'rentalId':2},{'serverId':58},{'desiredRevision':0},{'operation_id':'op-other'},{'stage':'CLAIMED'}]:
            jobs=[] if change is None else [dict(self.jobs[0],**change)]
            with self.subTest(change=change):self.assertIsNone(recovery_plan(self.op,self.effects,jobs)[0])

    def test_generation_rejection_with_start_or_uncertain_effect_is_refused(self):
        for effects in [[],self.effects+[{'step':'start','status':'SUCCEEDED'}],[{'step':'quiesce','status':'RUNNING'}]]:
            self.assertIsNone(recovery_plan(self.op,effects,self.jobs)[0])

    def test_pve_power_off_is_not_misclassified_as_supported_recovery(self):
        self.op.update(type='PREPARE',reason='PVE_TRANSPORT_UNCERTAIN')
        self.assertIsNone(recovery_plan(self.op,[],[])[0])

    def test_deleted_return_selects_after_delete_only(self):
        self.op.update(type='RETURN',reason='HELPER_TASK_IN_PROGRESS')
        plan,_=recovery_plan(self.op,[{'step':'delete','status':'SUCCEEDED'}],[])
        self.assertEqual('recover_return.py',plan['script']);self.assertIn('--after-delete',plan['args'])
        self.assertIsNone(recovery_plan(self.op,[{'step':'delete','status':'RUNNING'}],[])[0])


class RetryGuardTests(unittest.TestCase):
    def setUp(self):
        self.job={'status':'FAILED','rentalStatus':'READY','desiredRevision':0,'rentalRevision':0,'serverId':57}
        self.physical={'pve':{'ok':True},'helper':{'ok':True,'activeTaskCount':0}}

    def test_eligible_retry(self):self.assertIsNone(retry_guard(self.job,[],self.physical))

    def test_new_helper_console_count_allows_retry_but_mutation_still_blocks(self):
        self.physical['helper'].update(activeTaskCount=2,blockingTaskCount=0,observationalTaskCount=2,taskPolicy='CONSOLE_ONLY_EXEMPT_V1')
        self.assertIsNone(retry_guard(self.job,[],self.physical))
        self.physical['helper']['blockingTaskCount']=1
        self.assertIsNotNone(retry_guard(self.job,[],self.physical))

    def test_stale_or_closed_or_not_failed_is_refused(self):
        for change in [{'status':'RUNNING'},{'rentalStatus':'RETURNED'},{'rentalRevision':1}]:
            self.assertIsNotNone(retry_guard(dict(self.job,**change),[],self.physical))

    def test_unresolved_operation_blocks_retry(self):
        for state in ['PENDING','RUNNING','UNKNOWN']:
            self.assertIsNotNone(retry_guard(self.job,[{'serverId':57,'status':state}],self.physical))

    def test_disconnected_node_or_open_console_blocks_retry(self):
        for change in [{'pve':{'ok':False}},{'helper':{'ok':False}},{'helper':{'ok':True,'activeTaskCount':1}}]:
            self.assertIsNotNone(retry_guard(self.job,[],dict(self.physical,**change)))


class SnapshotTests(unittest.TestCase):
    def test_node_unreachable_and_unknown_are_visible_without_changing_state(self):
        local={'operations':[{'status':'UNKNOWN','reason':'HELPER_TASK_IN_PROGRESS','jobId':10,'rentalId':1}],'jobs':[],'effects':[]}
        with patch.object(monitor,'services',return_value={n:{'ok':True} for n in ['backend','manager','postgres','frontend']}), \
             patch.object(monitor,'database',return_value={'ok':True,'rentals':[],'jobs':[],'events':[]}), \
             patch.object(monitor,'pve',side_effect=OSError()),patch.object(monitor,'helper',side_effect=OSError()),patch.object(monitor,'local_state',return_value=local):
            result=monitor.collect()
        codes={i['code'] for i in result['issues']}
        self.assertTrue({'PVE_TRANSPORT_UNCERTAIN','HELPER_TRANSPORT_UNCERTAIN','HELPER_TASK_IN_PROGRESS'}<=codes)
        self.assertEqual('UNKNOWN',local['operations'][0]['status'])

    def test_only_closed_historical_failures_do_not_become_current_errors(self):
        with patch.object(monitor,'services',return_value={n:{'ok':True} for n in ['backend','manager','postgres','frontend']}), \
             patch.object(monitor,'database',return_value={'ok':True,'rentals':[],'events':[],'jobs':[{'id':1,'status':'FAILED','rentalStatus':'RETURNED'}]}), \
             patch.object(monitor,'pve',return_value={'ok':True,'tasks':[]}),patch.object(monitor,'helper',return_value={'ok':True}),patch.object(monitor,'local_state',return_value={'operations':[]}):
            self.assertEqual([],monitor.collect()['issues'])


class RecoveryExecutionTests(unittest.TestCase):
    def test_failed_offline_preflight_restarts_the_original_manager(self):
        operation={'id':'op-fixture'};plan={'script':'recover_start.py','args':[],'kind':'fixture'}
        safe={'local':{'operations':[]},'database':{'rentals':[]},'pve':{'ok':True},'helper':{'ok':True,'activeTaskCount':0}}
        with tempfile.TemporaryDirectory() as folder,patch.object(monitor,'LOCAL',Path(folder)), \
             patch.object(monitor,'plan_for',return_value=(operation,plan,None)),patch.object(monitor,'collect',return_value=safe), \
             patch.object(monitor.stack,'lock',side_effect=nullcontext),patch.object(monitor.stack,'owned',side_effect=[True,False,False,False]), \
             patch.object(monitor.stack,'request') as request,patch.object(monitor.stack,'settings',return_value={'agent_token':'fixture-token-not-logged'}), \
             patch.object(monitor.subprocess,'run',return_value=SimpleNamespace(returncode=1,stdout='',stderr='STOP: RECOVERY_VM_OWNER_MISMATCH')), \
             patch.object(monitor,'restart_manager') as restart:
            with self.assertRaisesRegex(RuntimeError,'공식 안전 점검이 복구를 거부'):monitor.recover(10,True)
            restart.assert_called_once();self.assertEqual(1,request.call_count)
            self.assertTrue(request.call_args.args[0].endswith('/v1/shutdown'))

    def test_active_rental_blocks_manager_shutdown(self):
        operation={'id':'op-fixture'};plan={'script':'recover_start.py','args':[],'kind':'fixture'}
        unsafe={'local':{'operations':[]},'database':{'rentals':[{'status':'ACTIVE'}]},'pve':{'ok':True},'helper':{'ok':True,'activeTaskCount':0}}
        with patch.object(monitor,'plan_for',return_value=(operation,plan,None)),patch.object(monitor,'collect',return_value=unsafe), \
             patch.object(monitor.stack,'lock',side_effect=nullcontext),patch.object(monitor.stack,'request') as request:
            with self.assertRaisesRegex(RuntimeError,'사용 중인 대여'):monitor.recover(10,True)
            request.assert_not_called()


if __name__=='__main__':unittest.main()
