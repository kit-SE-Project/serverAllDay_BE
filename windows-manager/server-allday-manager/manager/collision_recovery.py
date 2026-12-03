"""Read-only proof for a reservation rejected before provisioning a foreign VMID."""
import json
import re
import uuid
from datetime import datetime
from .common import Problem, now
from .pve_tasks import blocking_tasks, blocking_task_count

KIND='PREPARE_FOREIGN_VMID_COLLISION'

def inspect_unstarted_superseded(store,config,identifier,backend,helper):
    op=store.row('SELECT * FROM operations WHERE id=?',identifier)
    require(op and op['status']=='UNKNOWN' and op['reason']=='STALE_REVISION')
    p=json.loads(op['payload']);require(p['type']=='START' and p['serverId'] in config['server_ids'])
    require(not store.rows('SELECT * FROM effects WHERE operation_id=?',identifier))
    wf=store.row('SELECT * FROM helper_workflows WHERE operation_id=?',identifier)
    steps=store.rows('SELECT step,response FROM helper_steps WHERE operation_id=?',identifier)
    if wf:
        require(wf['base_generation']==wf['current_generation'] and len(steps)==1 and steps[0]['step']=='initial-close')
        closed=json.loads(steps[0]['response'] or '{}')
        require(closed.get('enabled') is False and closed.get('oldConnectionsCleared') is True)
    else:require(not steps)
    due=backend.call('GET','/api/internal/jobs')
    pending=next((j for j in due if j['type']=='RETURN' and j['serverId']==p['serverId'] and j['rentalId']==p['rentalId'] and j['desiredRevision']>p['desiredRevision']),None)
    require(pending)
    try:backend.query(f'/api/internal/jobs/{p["jobId"]}/context',workerId=config['worker_id'],commandId=p['commandId'])
    except Problem as error:require(error.status==409 and error.code in {'STALE_REVISION','WORKER_LEASE_INVALID'})
    else:raise Problem('COLLISION_OLD_LEASE_STILL_VALID')
    status=helper.status(p['serverId']);ingress=status.get('ingress',{})
    require(status.get('accessEnabled') is False and status.get('needsRecovery') is False and not status.get('pendingCleanup'))
    require(ingress.get('target') is None and ingress.get('leaseValid') is False and ingress.get('mappingCount')==0)
    if wf:require(status.get('generation')==wf['base_generation'] and status.get('controlRevision')==wf['control_revision'])
    return {'recoveryKind':'SUPERSEDED_BEFORE_VM_EXECUTION','checkedAt':now(),'operationId':identifier,
            **{k:p[k] for k in ['jobId','serverId','rentalId','vmid']},'noPhysicalEffects':True,'noHelperWorkflow':wf is None,
            'onlyClosedIngress':True,'oldLeaseInvalid':True,'accessBlocked':True,'newerReturnPending':True,'returnJobId':pending['id']}

def require(value,code='COLLISION_RECOVERY_UNCONFIRMED'):
    if not value:raise Problem(code)

def inspect_collision(store,config,identifier,backend,api,helper):
    op=store.row('SELECT * FROM operations WHERE id=?',identifier)
    require(op is not None)
    p=json.loads(op['payload'])
    require(p['type']=='PREPARE' and op['status'] in {'UNKNOWN','FAILED'})
    require(op['reason'] in {'PVE_VM_OWNER_MISMATCH','RECOVERED_PREPARE_COLLISION'})
    require(p['serverId'] in config['server_ids'])
    require(not store.rows('SELECT * FROM effects WHERE operation_id=?',identifier))
    steps=store.rows('SELECT step,response FROM helper_steps WHERE operation_id=?',identifier)
    require(len(steps)==1 and steps[0]['step']=='initial-close')
    close=json.loads(steps[0]['response'] or '{}')
    require(close.get('enabled') is False and close.get('oldConnectionsCleared') is True)
    wf=store.row('SELECT * FROM helper_workflows WHERE operation_id=?',identifier)
    require(wf and wf['base_generation']==wf['current_generation'])
    job=store.row('SELECT * FROM jobs WHERE job_id=?',p['jobId'])
    require(job and job['stage']=='BLOCKED' and job['operation_id']==identifier and job['command_id']==p['commandId'])
    try:backend.query(f'/api/internal/jobs/{p["jobId"]}/context',workerId=config['worker_id'],commandId=p['commandId'])
    except Problem as error:require(error.code=='WORKER_LEASE_INVALID' and error.status==409)
    else:raise Problem('COLLISION_OLD_LEASE_STILL_VALID')
    node=config['nodes'][str(p['serverId'])]['node_name']
    vm=api.call('GET',f'/nodes/{node}/qemu/{p["vmid"]}/config')
    marker=vm.get('description','');match=re.fullmatch(r'Server Allday rental=(\d+) server=(\d+)',marker)
    require(match and int(match[1])!=p['rentalId'],'COLLISION_FOREIGN_OWNER_UNCONFIRMED')
    require(not blocking_tasks(api.call('GET',f'/nodes/{node}/tasks?source=active&limit=1000')))
    status=helper.status(p['serverId']);ingress=status.get('ingress',{})
    require(status.get('ownerRentalId')!=p['rentalId'] and status.get('accessEnabled') is False)
    require(status.get('needsRecovery') is False and not status.get('pendingCleanup') and blocking_task_count(status)==0)
    require(ingress.get('target') is None and ingress.get('mappingCount')==0 and ingress.get('leaseValid') is False)
    query={'schemaVersion':1,'commandId':'collision-read-'+str(uuid.uuid4()),'serverId':p['serverId'],'operation':'VERIFY_CLEANUP','payload':{'rentalId':p['rentalId']}}
    try:helper.send(query)
    except Problem as error:require(error.code=='HELPER_RESOURCE_NOT_FOUND','COLLISION_RESOURCE_REGISTERED')
    else:raise Problem('COLLISION_RESOURCE_REGISTERED')
    since=int(datetime.fromisoformat(op['created_at']).timestamp())-1
    tasks=api.call('GET',f'/nodes/{node}/tasks?source=all&since={since}&limit=1000')
    require(isinstance(tasks,list) and len(tasks)<1000)
    require(not any(t.get('type') in {'qmclone','qmcreate','qmrestore'} for t in tasks),'COLLISION_CREATION_TASK_FOUND')
    return {'recoveryKind':KIND,'checkedAt':now(),'operationId':identifier,'jobId':p['jobId'],
            'serverId':p['serverId'],'rentalId':p['rentalId'],'vmid':p['vmid'],
            'noPhysicalEffects':True,'noResourceRegistration':True,'oldLeaseInvalid':True,
            'accessBlocked':True,'foreignVmPreserved':True,'foreignDescription':marker,
            'foreignRentalId':int(match[1]),'foreignServerId':int(match[2])}

def return_collision(driver,p,context,guard):
    rows=driver.store.rows("SELECT o.id,o.payload,a.evidence FROM operations o JOIN recovery_audits a ON a.operation_id=o.id WHERE o.server_id=? AND o.status='FAILED' AND o.reason='RECOVERED_PREPARE_COLLISION'",p['serverId'])
    candidates=[r for r in rows if json.loads(r['payload']).get('rentalId')==p['rentalId']]
    if not candidates:return None
    require(len(candidates)==1)
    row=candidates[0];original=json.loads(row['payload'])
    require(p['desiredRevision']>original['desiredRevision'] and p['vmid']==original['vmid'])
    fresh=guard();resources=fresh['resources'];manifest=resources.get('manifest')
    require(isinstance(manifest,dict) and manifest.get('vmid')==p['vmid'])
    require(all(manifest.get(k)==[] for k in ['volumeIds','snippetIds','ingressRuleIds']))
    require(not fresh.get('vm') and not context.get('vm'))
    evidence=inspect_collision(driver.store,driver.config,row['id'],driver.backend,driver.api,driver.helper)
    guard()
    result=[]
    for kind in ['ACCESS_BLOCKED','VM_ABSENT','VOLUMES_ABSENT','SNIPPETS_ABSENT','INGRESS_ABSENT']:
        proof={**evidence,'allocatedButNeverProvisioned':True}
        if kind=='VM_ABSENT':proof.update(vmid=p['vmid'],scope='No VM belonging to this rental; existing foreign VM preserved')
        elif kind!='ACCESS_BLOCKED':proof['checkedIds']=[]
        else:proof['checked']=True
        result.append({'kind':kind,'passed':True,'evidence':proof})
    return {'simulation':False,'upid':None,'verification':result}
