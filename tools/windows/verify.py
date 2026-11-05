"""Exercise the isolated local stack. Refuses physical inventory and manager state."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import dev


def main():
    cfg=json.loads(dev.DEMO_CONFIG.read_text(encoding='utf-8'))
    dev.require(cfg['mode']=='DEMO' and cfg['allow_real_mutations'] is False,'DEMO manager is required')
    dev.require(Path(cfg['state_path']).resolve().is_relative_to(dev.LOCAL.resolve()),'Production state is forbidden')
    base=cfg['backend_url'];dev.require(base=='http://127.0.0.1:18082','Local development API only')
    token=None;checks=[];created=None
    def check(name,condition):
        dev.require(condition,name)
        checks.append({'name':name,'passed':True})
    def call(path,body=None,method=None,auth=None):
        headers={}
        if auth or token:headers['Authorization']='Bearer '+(auth or token)
        if body is not None:headers.update({'Content-Type':'application/json','Idempotency-Key':'win-dev-'+secrets.token_hex(12)})
        return dev.request(base+path,body=body,headers=headers,method=method)
    def login(user):
        data=urllib.parse.urlencode({'username':user,'password':'Demo1234!','largeLogin':'false'}).encode()
        request=urllib.request.Request(base+'/formLogin',data=data,headers={'Content-Type':'application/x-www-form-urlencoded'})
        with urllib.request.urlopen(request,timeout=10) as response:return json.load(response)
    inventory=call('/api/internal/inventory',auth=cfg['worker_token'])
    check('Only DEMO inventory is connected',bool(inventory) and all(s['inventorySource']=='DEMO' for s in inventory))
    check('PostgreSQL-backed API health',call('/health')['database']=='UP')
    preflight=urllib.request.Request(base+'/formLogin',method='OPTIONS',headers={
        'Origin':'http://localhost:3000','Access-Control-Request-Method':'POST',
        'Access-Control-Request-Headers':'content-type'})
    with urllib.request.urlopen(preflight,timeout=5) as response:
        check('Login CORS preflight',response.headers.get('Access-Control-Allow-Origin')=='http://localhost:3000')
    pair=login('junseok@demo.local');token=pair['accessToken']
    try:
        check('Student login and identity',call('/api/v1/me')['role']=='STUDENT')
        check('Categories available',bool(call('/api/v1/categories')))
        try:call('/api/v1/admin/events?limit=1');denied=False
        except urllib.error.HTTPError as error:denied=error.code==403
        check('Student cannot use admin API',denied)
        refreshed=dev.request(base+'/refresh',body={'refreshToken':pair['refreshToken']},headers={'Content-Type':'application/json'},method='POST')
        pair=refreshed;token=pair['accessToken']
        check('Session refresh',call('/api/v1/me')['role']=='STUDENT')
        at=datetime.now(timezone.utc)+timedelta(seconds=7)
        body={'purpose':'[Windows development integration check] isolated DEMO only',
              'slots':[{'startAt':at.isoformat(),'endAt':(at+timedelta(minutes=20)).isoformat()}]}
        selected=None
        for server in call('/api/v1/servers'):
            preview=call('/api/v1/rental-previews',body={**body,'serverId':server['id']})
            if preview['canReserve']:
                selected=server;body['serverId']=server['id'];break
        check('Reservation preview finds a free DEMO server',selected is not None)
        def instants(slots):
            return [(datetime.fromisoformat(s['startAt'].replace('Z','+00:00')),
                     datetime.fromisoformat(s['endAt'].replace('Z','+00:00'))) for s in slots]
        check('Preview preserves requested slot',instants(preview['slots'])==instants(body['slots']))
        created=call('/api/v1/rentals',body=body)['id']
        def wait(expected):
            deadline=time.monotonic()+75
            while time.monotonic()<deadline:
                detail=call(f'/api/v1/rentals/{created}')
                if detail['status']==expected:return detail
                time.sleep(.5)
            raise RuntimeError(f'Expected {expected}, last status: '+detail['status'])
        active=wait('ACTIVE')
        check('Worker and Agent prepare a VM and report ACTIVE',active['vm']['vmid'] is not None)
        check('Connection information appears after preparation',call(f'/api/v1/rentals/{created}/connection')['available'])
        credential=call(f'/api/v1/rentals/{created}/credential')
        check('Applied VM credential is readable by its owner',credential['username']=='student' and bool(credential['password']))
        call(f'/api/v1/rentals/{created}/return',body={'expectedVersion':active['version'],'reason':'Development integration cleanup'})
        returned=wait('RETURNED')
        results=call(f'/api/v1/rentals/{created}/return-verifications')
        check('RETURNED requires all five cleanup checks',results[0]['result']=='PASS' and len(results[0]['items'])==5
              and all(item['passed'] and item['evidence'].get('simulation') is True for item in results[0]['items']))
        check('Connection information is withdrawn after return',not call(f'/api/v1/rentals/{created}/connection')['available'])
        pair_admin=login('admin@demo.local')
        check('Administrator login',call('/api/v1/me',auth=pair_admin['accessToken'])['role']=='ADMIN')
        check('Administrator audit events',isinstance(call('/api/v1/admin/events?limit=5',auth=pair_admin['accessToken']),list))
        call('/logoutProc',body={'refreshToken':pair_admin['refreshToken']},auth=pair_admin['accessToken'])
    finally:
        if token:call('/logoutProc',body={'refreshToken':pair['refreshToken']})
    result={'checkedAt':datetime.now(timezone.utc).isoformat(),'profile':dev.PROFILE,
            'checks':checks,'rentalId':created,'realHardwareVerified':False}
    dev.save(dev.LOCAL/'connection-verification.json',result)
    print(json.dumps({'checksPassed':len(checks),'rentalId':created,'realHardwareVerified':False},indent=2))


if __name__=='__main__':main()
