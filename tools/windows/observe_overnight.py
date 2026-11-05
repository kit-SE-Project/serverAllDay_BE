"""Observe the November 4 rentals; never start, return, retry, or rewrite a rental."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import argparse
import ctypes
import json
import sqlite3
import subprocess
import sys
import time
import urllib.error
import uuid
import main as stack

OUT=stack.ROOT/'docs/evidence/overnight-reservations-2026-11-04'
LOCAL=stack.LOCAL/'overnight-2026-11-04'
STATE=OUT/'observation.json'
KST=timezone(timedelta(hours=9))
PAIRS={}


def now():return datetime.now(timezone.utc)
def instant(value):return datetime.fromisoformat(value.replace('Z','+00:00'))
def load(path,default):return json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else default


def get(key,route):
    for attempt in range(2):
        if key not in PAIRS:
            accounts=load(stack.LOCAL/'operator-accounts.json',{})
            PAIRS[key]=stack.login(accounts[key])
        try:return stack.api(route,PAIRS[key]['accessToken'])
        except urllib.error.HTTPError as error:
            if error.code!=401 or attempt:raise
            PAIRS.pop(key,None)


def audit(rental):
    identifier=int(rental)
    return json.loads(stack.sql(f"""SELECT jsonb_build_object(
      'events',(SELECT coalesce(jsonb_agg(jsonb_build_object('at',created_at,'reason',reason_code,
        'actorId',actor_id,'source',source) ORDER BY id),'[]'::jsonb) FROM rental_event
        WHERE rental_id={identifier} AND reason_code IN ('CONTRACT_EXPIRED','ADMIN_START_NOW',
        'ADMIN_PREPARE_NOW','ADMIN_FORCE_RETURN','USER_RETURN','USER_CANCEL')),
      'liveVmids',(SELECT count(*) FROM vmid_allocation WHERE rental_id={identifier} AND released_at IS NULL),
      'liveIps',(SELECT count(*) FROM ip_lease WHERE rental_id={identifier} AND released_at IS NULL),
      'liveCredentials',(SELECT count(*) FROM vm_credential WHERE rental_id={identifier} AND status IN ('ACTIVE','PENDING'))
    );"""))


def physical():
    sys.path.insert(0,str(stack.MANAGER))
    from manager.proxmox import PveClient
    from manager.helper_client import HelperTransport
    cfg=load(stack.CONFIG,{})
    vms=PveClient(cfg['proxmox']).call('GET','/nodes/pve01/qemu')
    request={'schemaVersion':1,'commandId':'overnight-observe-'+str(uuid.uuid4()),'serverId':57,'operation':'READ_STATUS','payload':{}}
    response=HelperTransport(cfg['nodes']['57']['helper'])(request)
    stack.require(response.get('ok') is True,'Helper read failed')
    helper=response['result']
    return {'at':now().isoformat(),'vmids':sorted(int(v['vmid']) for v in vms),
            **{k:helper.get(k) for k in ['ownerRentalId','accessEnabled','activeTaskCount','needsRecovery','pendingCleanup']}}


def sample(state):
    current=now();errors=[];state.setdefault('cases',{})
    for key in ['student','student2']:
        plan=load(OUT/(key+'-reservation.json'),{})
        if not plan.get('registered'):
            state.setdefault('awaitingReservation',[])
            continue
        case=state['cases'].setdefault(key,{'rentalId':plan['rentalId'],'timeline':[],'sshChecks':[]})
        try:
            identifier=plan['rentalId'];detail=get(key,f'/api/v1/rentals/{identifier}')
            connection=get(key,f'/api/v1/rentals/{identifier}/connection')
            stack.require(detail['memberId']==plan['memberId'] and detail['serverId']==57,'Wrong reservation owner')
            stack.require(instant(detail['contractStart'])==instant(plan['requestedStart']) and instant(detail['contractEnd'])==instant(plan['requestedEnd']),'Booked interval changed')
            point={'status':detail['status'],'connectionAvailable':connection.get('available',False),
                   'jobs':[{k:j.get(k) for k in ['id','type','status','reasonCode','nextRunAt']} for j in detail['jobs']]}
            fingerprint=json.dumps(point,sort_keys=True)
            if case.get('lastFingerprint')!=fingerprint:
                case['timeline'].append({'at':current.isoformat(),**point});case['lastFingerprint']=fingerprint
                print(f'{current.isoformat()} {key} rental={identifier} {detail["status"]} available={point["connectionAvailable"]}',flush=True)
            case['lastCheckedAt']=current.isoformat();case['status']=detail['status']
            failures=[j for j in point['jobs'] if j['status']=='FAILED']
            if failures:errors.append({'account':key,'kind':'JOB_FAILED','jobs':failures})
            if current<instant(plan['requestedStart']):
                stack.require(not connection.get('available') and detail['status']!='ACTIVE','Access opened early')
                case['accessBlockedBeforeStart']=True
                if detail['status']=='READY':case['readyBeforeStart']=True
            if detail['status']=='ACTIVE':
                stack.require(current>=instant(plan['requestedStart']) and current<instant(plan['requestedEnd']),'ACTIVE outside booked time')
                case.setdefault('activeObservedAt',current.isoformat())
                case['startDelaySeconds']=(instant(case['activeObservedAt'])-instant(plan['requestedStart'])).total_seconds()
                case['automaticStartVerified']=bool(case.get('readyBeforeStart') and case.get('accessBlockedBeforeStart'))
                stack.require(connection.get('available'),'ACTIVE rental has no connection')
                phase='initial' if not case['sshChecks'] else 'after-60s' if len(case['sshChecks'])==1 and (current-instant(case['activeObservedAt'])).total_seconds()>=60 else None
                if phase:
                    folder=OUT/('ssh-'+phase)
                    result=subprocess.run([str(stack.PYTHON),'-B',str(stack.ROOT/'tools/windows/check_rental_ssh.py'),
                        '--rental-id',str(identifier),'--account-key',key,'--output-directory',str(folder)],
                        capture_output=True,text=True,encoding='utf-8',timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
                    stack.require(result.returncode==0,'Real SSH check failed; inspect private observer log')
                    case['sshChecks'].append({'phase':phase,**load(folder/(str(identifier)+'-ssh.json'),{})})
            if current>=instant(plan['requestedEnd']):
                stack.require(not connection.get('available'),'Access remains open after expiry')
                case['accessBlockedAfterEnd']=True
                if current>instant(plan['requestedEnd'])+timedelta(minutes=5) and detail['status']!='RETURNED':
                    errors.append({'account':key,'kind':'AUTO_RETURN_OVERDUE','status':detail['status']})
            if detail['status']=='RETURNED':
                verification=get(key,f'/api/v1/rentals/{identifier}/return-verifications')
                stack.require(verification and verification[0]['result']=='PASS' and len(verification[0]['items'])==5
                              and all(i['passed'] is True for i in verification[0]['items']),'Physical return cleanup failed')
                case.setdefault('returnedObservedAt',current.isoformat());case['returnVerification']=verification[0]
                proof=audit(identifier);case['databaseAudit']=proof
                expiry=[e for e in proof['events'] if e['reason']=='CONTRACT_EXPIRED']
                stack.require(expiry and all(e['actorId'] is None and instant(e['at'])>=instant(plan['requestedEnd']) for e in expiry),'No authoritative automatic expiry event')
                stack.require(not any(e['reason']!='CONTRACT_EXPIRED' for e in proof['events']),'Manual intervention changed the scheduled test')
                stack.require(not any(proof[k] for k in ['liveVmids','liveIps','liveCredentials']),'Expired rental retains an allocation')
                case['automaticReturnVerified']=True
                history=load(OUT/(key+'-history.json'),{})
                if not case.get('activeObservedAt') and history.get('rental',{}).get('id')==identifier:
                    ready=[e for e in history['events'] if e.get('after')=='READY']
                    active=[e for e in history['events'] if e.get('after')=='ACTIVE']
                    case['observationMode']='HISTORICAL_AUDIT'
                    case['sshStatus']='NOT_OBSERVED_LIVE'
                    case['backendTimeline']=history['events']
                    case['automaticStartVerified']=bool(ready and active and instant(ready[0]['at'])<instant(plan['requestedStart'])
                        <=instant(active[0]['at'])<instant(plan['requestedEnd'])
                        and all(j['status']=='SUCCEEDED' for j in history['jobs']))
                    case['passed']=bool(case['automaticStartVerified'] and case.get('accessBlockedAfterEnd'))
                else:
                    case['observationMode']='LIVE_OBSERVER'
                    case['passed']=bool(case.get('automaticStartVerified') and len(case['sshChecks'])>=2 and case.get('accessBlockedAfterEnd'))
        except Exception as error:
            errors.append({'account':key,'kind':type(error).__name__,'message':str(error)[:200]})
    state['awaitingReservation']=[k for k in ['student','student2'] if k not in state['cases']]
    if state['cases'].get('student2',{}).get('status')=='ACTIVE' and state['cases'].get('student',{}).get('status')=='RETURNED':
        state['previousStudentAccessWithdrawnDuringNextRental']=not get('student',f'/api/v1/rentals/{state["cases"]["student"]["rentalId"]}/connection').get('available')
    state['currentErrors']=errors
    if errors and errors!=state.get('previousErrors'):
        state.setdefault('errorHistory',[]).append({'at':current.isoformat(),'errors':errors})
    state['previousErrors']=errors
    state['lastCheckedAt']=current.isoformat();state['businessControlMutationsPerformed']=False
    state['allPassed']=not errors and len(state['cases'])==2 and all(c.get('passed') for c in state['cases'].values())
    if state['allPassed']:
        state['allPassed']=False
        state['physicalFinal']=physical();p=state['physicalFinal']
        stack.require(p['vmids']==[100] and p['ownerRentalId'] is None and p['accessEnabled'] is False
                      and p['activeTaskCount']==0 and p['needsRecovery'] is False and p['pendingCleanup']==[],'C final cleanup is not clear')
        state['allPassed']=True;state['monitorStatus']='COMPLETED';state.setdefault('finishedAt',current.isoformat())
    stack.save(STATE,state)
    return state


def run(watch):
    state=load(STATE,{'startedAt':now().isoformat(),'monitorStatus':'WATCHING'})
    if not watch:
        # The running observer owns the evidence file. Status checks must not
        # overwrite its newer timeline or race its atomic file replacement.
        result=state if STATE.exists() else sample(state)
        summary={k:result.get(k) for k in ['monitorStatus','lastCheckedAt','awaitingReservation','currentErrors','allPassed']}
        summary['snapshotAgeSeconds']=(now()-instant(result['lastCheckedAt'])).total_seconds()
        print(json.dumps(summary,ensure_ascii=False,indent=2))
        return
    LOCAL.mkdir(parents=True,exist_ok=True)
    # Request wakefulness only while this observer runs; leave display and the
    # user's permanent power plan unchanged. The request is released in finally.
    stack.require(ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)!=0,'Could not keep test PC awake')
    stack.save(LOCAL/'observer.json',{'pid':__import__('os').getpid(),'startedAt':now().isoformat(),'script':str(Path(__file__).resolve())})
    try:
        while True:
            deadline=instant(load(LOCAL/'monitor-plan.json',{'until':'2026-11-04T12:00:00+09:00'})['until'])
            try:state=sample(state)
            except Exception as error:
                state['allPassed']=False;state['currentErrors']=[{'kind':type(error).__name__,'message':str(error)[:200]}];state['lastCheckedAt']=now().isoformat();stack.save(STATE,state)
            if state.get('allPassed'):break
            if now()>=deadline:
                state['monitorStatus']='DEADLINE_REACHED';stack.save(STATE,state);break
            time.sleep(10)
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        for pair in PAIRS.values():
            try:stack.api('/logoutProc',pair['accessToken'],{'refreshToken':pair['refreshToken']})
            except Exception:pass


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--watch',action='store_true')
    run(parser.parse_args().watch)
