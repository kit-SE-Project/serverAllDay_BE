import copy,json,unittest
from manager.common import Problem,RemoteProblem
from manager.collision_recovery import inspect_collision,return_collision,inspect_unstarted_superseded
import test_helper_integration as fixtures

class CollisionRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.HelperIntegrationTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        f=self.fixture;self.driver=f.driver;self.store=f.store
        self.driver.config.update(server_ids=[57],nodes=self.driver.nodes)
        self.driver.backend.query.side_effect=RemoteProblem('WORKER_LEASE_INVALID',409)
        self.foreign={'description':'Server Allday rental=999 server=58','net0':'virtio=00:11:22:33:44:55,bridge=vmbr1','scsi0':'local-lvm:vm-2000-disk-0'}
        self.driver.api.configs[2000]=copy.deepcopy(self.foreign);self.driver.api.status[2000]='stopped';self.driver.api.sync()
        call=self.driver.api.call
        self.driver.api.call=lambda method,path,body=None: [] if '/tasks?' in path else call(method,path,body)
        self.op=f.operation();self.payload=json.loads(self.op['payload'])
        with self.assertRaisesRegex(Problem,'PVE_VM_OWNER_MISMATCH'):
            self.driver.execute(self.op,f.context,f.credential,lambda:f.context)
        self.store.finish(self.op['id'],'UNKNOWN',reason='PVE_VM_OWNER_MISMATCH')
        self.store.job(self.payload['jobId'],self.payload['commandId'],'BLOCKED',{},self.op['id'])

    def inspect(self):return inspect_collision(self.store,self.driver.config,self.op['id'],self.driver.backend,self.driver.api,self.driver.helper)

    def recover(self):
        proof=self.inspect()
        return self.store.resolve_incomplete_operation(self.op['id'],self.op['payload_hash'],proof,'test-operator','Verified no provisioning, unrelated VM collision; retain all foreign resources.')

    def test_collision_resolves_as_failed_and_return_preserves_foreign_vm(self):
        self.recover();before=copy.deepcopy(self.driver.api.configs);writes=list(self.driver.api.writes)
        p={**self.payload,'type':'RETURN','desiredRevision':1}
        context={'resources':{'manifest':{'vmid':2000,'volumeIds':[],'snippetIds':[],'ingressRuleIds':[]}}}
        result=return_collision(self.driver,p,context,lambda:context)
        self.assertTrue(all(item['passed'] for item in result['verification']))
        self.assertEqual(2000,next(x for x in result['verification'] if x['kind']=='VM_ABSENT')['evidence']['vmid'])
        self.assertEqual(before,self.driver.api.configs);self.assertEqual(writes,self.driver.api.writes)
        self.assertEqual('FAILED',self.store.row('SELECT status FROM operations WHERE id=?',self.op['id'])['status'])
        self.assertIsNotNone(self.store.row('SELECT * FROM recovery_audits WHERE operation_id=?',self.op['id']))

    def test_any_physical_effect_blocks_recovery(self):
        self.store.execute('INSERT INTO effects VALUES (?,?,?,?)',self.op['id'],'clone','UPID:unexpected','SUCCEEDED')
        with self.assertRaises(Problem):self.inspect()

    def test_unknown_operation_makes_server_unavailable(self):
        self.assertEqual('UNKNOWN',self.driver.server_status({'id':57}))

    def test_registered_helper_step_blocks_recovery(self):
        self.store.execute('INSERT INTO helper_steps VALUES (?,?,?,?)',self.op['id'],'register-empty','{}','{}')
        with self.assertRaises(Problem):self.inspect()

    def test_matching_vm_owner_blocks_foreign_collision_recovery(self):
        self.driver.api.configs[2000]['description']='Server Allday rental=7 server=57'
        with self.assertRaisesRegex(Problem,'COLLISION_FOREIGN_OWNER_UNCONFIRMED'):self.inspect()

    def test_valid_old_execution_lease_blocks_recovery(self):
        self.driver.backend.query.side_effect=None;self.driver.backend.query.return_value={}
        with self.assertRaisesRegex(Problem,'COLLISION_OLD_LEASE_STILL_VALID'):self.inspect()

    def test_nonempty_manifest_blocks_return(self):
        self.recover()
        p={**self.payload,'type':'RETURN','desiredRevision':1}
        context={'resources':{'manifest':{'vmid':2000,'volumeIds':['local-lvm:vm-2000-disk-0'],'snippetIds':[],'ingressRuleIds':[]}}}
        with self.assertRaises(Problem):return_collision(self.driver,p,context,lambda:context)

    def test_changed_foreign_owner_is_rechecked_before_return(self):
        self.recover();self.driver.api.configs[2000]['description']='Server Allday rental=7 server=57'
        p={**self.payload,'type':'RETURN','desiredRevision':1}
        context={'resources':{'manifest':{'vmid':2000,'volumeIds':[],'snippetIds':[],'ingressRuleIds':[]}}}
        with self.assertRaises(Problem):return_collision(self.driver,p,context,lambda:context)

    def unstarted(self):
        self.recover();op=self.fixture.operation('START');p=json.loads(op['payload'])
        self.store.finish(op['id'],'UNKNOWN',reason='STALE_REVISION')
        self.store.job(p['jobId'],p['commandId'],'BLOCKED',{},op['id'])
        self.driver.backend.call.side_effect=None
        self.driver.backend.call.return_value=[{'id':99,'type':'RETURN','serverId':57,'rentalId':7,'desiredRevision':1}]
        return op

    def test_superseded_start_without_driver_execution_can_be_resolved(self):
        op=self.unstarted()
        evidence=inspect_unstarted_superseded(self.store,self.driver.config,op['id'],self.driver.backend,self.driver.helper)
        result=self.store.resolve_incomplete_operation(op['id'],op['payload_hash'],evidence,'test-operator','Newer return invalidated START before any driver execution; preserve prepared VM for return.')
        self.assertEqual('FAILED',result['status'])

    def test_superseded_start_with_workflow_is_not_assumed_unstarted(self):
        op=self.unstarted()
        self.store.execute('INSERT INTO helper_workflows VALUES (?,?,?,?,?,?)',op['id'],57,7,3,0,0)
        with self.assertRaises(Problem):inspect_unstarted_superseded(self.store,self.driver.config,op['id'],self.driver.backend,self.driver.helper)

    def test_superseded_start_needs_authoritative_return(self):
        op=self.unstarted();self.driver.backend.call.return_value=[]
        with self.assertRaises(Problem):inspect_unstarted_superseded(self.store,self.driver.config,op['id'],self.driver.backend,self.driver.helper)

    def test_superseded_start_after_only_confirmed_close_can_be_resolved(self):
        op=self.unstarted();p=json.loads(op['payload'])
        self.driver.helper.begin(op,p);self.driver.helper.close(op,'initial-close')
        proof=inspect_unstarted_superseded(self.store,self.driver.config,op['id'],self.driver.backend,self.driver.helper)
        self.assertFalse(proof['noHelperWorkflow'])
        result=self.store.resolve_incomplete_operation(op['id'],op['payload_hash'],proof,'test-operator','Only ingress close completed before return superseded START; no VM mutation was submitted.')
        self.assertEqual('FAILED',result['status'])
