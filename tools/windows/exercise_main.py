"""One real rental on MAIN. Reuses its saved rental; never creates duplicates."""
from datetime import datetime, timedelta, timezone
import argparse
import json
import secrets
import time
import main as stack

CASE=stack.LOCAL/'physical-test/case.json'
EVIDENCE=stack.ROOT/'docs/evidence/windows-main-2026-11-03/physical-rental.json'


def run(action):
    stack.require(stack.owned('backend') and stack.owned('manager'),'MAIN services must be running')
    cfg=json.loads(stack.CONFIG.read_text(encoding='utf-8'))
    stack.require(cfg['mode']=='PROXMOX' and cfg['backend_url']==stack.BASE,'Physical MAIN only')
    accounts=json.loads((stack.LOCAL/'operator-accounts.json').read_text(encoding='utf-8'))
    pair=stack.login(accounts['student']);token=pair['accessToken']
    admin_pair=None
    try:
        if CASE.exists():case=json.loads(CASE.read_text(encoding='utf-8'))
        else:
            stack.require(action=='create','Create the test rental first')
            stack.require(stack.sql("SELECT count(*) FROM rental WHERE status NOT IN ('RETURNED','CANCELLED');")=='0','Existing rental; refusing a duplicate physical test')
            start=datetime.now(timezone.utc)+timedelta(minutes=20)
            case={'profile':stack.PROFILE,'memberId':10001,'serverId':57,'requestKey':'physical-main-'+secrets.token_hex(12),
                  'body':{'serverId':57,'purpose':'[Windows MAIN 실제 생성·접속 검증] 2026-11-03',
                          'slots':[{'startAt':start.isoformat(),'endAt':(start+timedelta(hours=1)).isoformat()}]},'timeline':[]}
            stack.save(CASE,case)
        stack.require(case['profile']==stack.PROFILE and case['serverId']==57 and case['memberId']==10001,'Unexpected saved test case')
        if 'rentalId' not in case:
            stack.require(action=='create','No saved rental ID')
            preview=stack.api('/api/v1/rental-previews',token,case['body'])
            stack.require(preview['canReserve'],'Physical reservation is not available')
            result=stack.request(stack.BASE+'/api/v1/rentals',body=case['body'],headers={'Authorization':'Bearer '+token,
                'Content-Type':'application/json','Idempotency-Key':case['requestKey']},method='POST')
            case['rentalId']=result['id'];stack.save(CASE,case)
            print('Created real MAIN reservation: '+str(case['rentalId']),flush=True)
        rental=case['rentalId']
        def detail():return stack.api(f'/api/v1/rentals/{rental}',token)
        if action=='return':
            current=detail()
            stack.api(f'/api/v1/rentals/{rental}/return',token,{'expectedVersion':current['version'],'reason':'MAIN 실제 대여·접속 시험 완료 후 반납'})
        deadline=time.monotonic()+420;previous=None
        while True:
            current=detail();jobs=[(j['type'],j['status'],j.get('reasonCode')) for j in current['jobs']]
            observed=(current['status'],str(jobs))
            if observed!=previous:
                item={'at':datetime.now(timezone.utc).isoformat(),'status':current['status'],'jobs':jobs}
                case['timeline'].append(item);stack.save(CASE,case)
                print(json.dumps(item,ensure_ascii=False),flush=True);previous=observed
            if action=='create' and current['status']=='READY' and not case.get('startRequested'):
                admin_pair=stack.login(accounts['admin'])
                stack.api(f'/api/v1/admin/rentals/{rental}/start-now',admin_pair['accessToken'],
                    {'expectedVersion':current['version'],'serverId':57,'memberId':10001,'reason':'사용자 요청에 따른 Windows MAIN 실제 VM 생성·SSH 접속 시험'})
                case['startRequested']=True;stack.save(CASE,case)
            if any(j['status']=='FAILED' for j in current['jobs']):
                case['lastStatus']=current['status'];case['lastJobs']=current['jobs'];stack.save(CASE,case)
                raise RuntimeError('A physical job failed. Inspect its recorded outcome before recovery/retry.')
            if action=='status' or current['status']==('RETURNED' if action=='return' else 'ACTIVE'):break
            stack.require(time.monotonic()<deadline,'Physical test timed out; rental retained for diagnosis, no blind retry')
            time.sleep(3)
        case['lastStatus']=current['status'];case['lastJobs']=current['jobs'];stack.save(CASE,case)
        previous_evidence=json.loads(EVIDENCE.read_text(encoding='utf-8')) if EVIDENCE.exists() else {}
        same_rental=previous_evidence.get('rentalId')==rental
        evidence={'checkedAt':datetime.now(timezone.utc).isoformat(),'profile':stack.PROFILE,'rentalId':rental,
            'serverId':57,'status':current['status'],'vm':current.get('vm'),'timeline':case['timeline'],
            'realVmCreated':current.get('vm') is not None,'returnVerified':same_rental and previous_evidence.get('returnVerified',False),
            'sshLoginVerified':same_rental and previous_evidence.get('sshLoginVerified',False),
            'accessRenewalVerified':same_rental and previous_evidence.get('accessRenewalVerified',False)}
        if current['status']=='ACTIVE':
            connection=stack.api(f'/api/v1/rentals/{rental}/connection',token)
            credential=stack.api(f'/api/v1/rentals/{rental}/credential',token)
            stack.require(connection['available'] and bool(credential['password']),'VM access not ready')
            stack.save(stack.LOCAL/'physical-test/connection.private.json',{'rentalId':rental,'connection':connection,'credential':credential})
            evidence['connectionAvailable']=True
        if current['status']=='RETURNED':
            verification=stack.api(f'/api/v1/rentals/{rental}/return-verifications',token)
            stack.require(verification[0]['result']=='PASS' and all(v['passed'] for v in verification[0]['items']),'Return verification incomplete')
            evidence['returnVerified']=True;evidence['returnVerification']=verification[0]
        stack.save(EVIDENCE,evidence)
        print(json.dumps({'rentalId':rental,'status':current['status'],'vm':current.get('vm')},ensure_ascii=False),flush=True)
    finally:
        stack.api('/logoutProc',token,{'refreshToken':pair['refreshToken']})
        if admin_pair:stack.api('/logoutProc',admin_pair['accessToken'],{'refreshToken':admin_pair['refreshToken']})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['create','status','return'])
    with stack.lock():run(parser.parse_args().action)
