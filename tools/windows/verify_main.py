"""Read-only MAIN integration check. Preview only; never creates a rental/VM."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import sqlite3
import secrets
import sys
import urllib.error
import main as stack


def main():
    checks=[]
    def check(name,condition):
        stack.require(condition,name);checks.append({'name':name,'passed':True})
    check('Dedicated MAIN PostgreSQL cluster',stack.database_running() and Path(stack.sql('SHOW data_directory;')).resolve()==stack.PGDATA.resolve())
    check('MAIN DB, migrations and no demo inventory',stack.sql("SELECT current_database()||':'||(SELECT max(version::int) FROM flyway_schema_history)||':'||(SELECT count(*) FROM server_node WHERE inventory_source='DEMO');")=='capdi_main:14:0')
    check('Worker DB role cannot read authentication data',stack.sql("SELECT has_table_privilege('capdi_worker','accounts','SELECT') OR has_table_privilege('capdi_worker','auth_session','SELECT');")=='f')
    check('Backend, manager and frontend belong to MAIN',all(stack.owned(n) for n in ['backend','manager','frontend']))
    cfg=json.loads(stack.CONFIG.read_text(encoding='utf-8'))
    check('Physical manager connects to local backend',cfg['mode']=='PROXMOX' and cfg['backend_url']==stack.BASE)
    sys.path.insert(0,str(stack.MANAGER))
    from manager.helper_client import HelperTransport
    request={'schemaVersion':1,'commandId':'verify-legacy-'+secrets.token_hex(12),'serverId':57,
             'operation':'VERIFY_CLEANUP','payload':{'rentalId':21}}
    legacy=HelperTransport(cfg['nodes']['57']['helper'])(request)
    legacy_clean=legacy.get('ok') is True and legacy.get('commandId')==request['commandId'] and legacy.get('result',{}).get('result')=='PASS'
    check('Retired rental 21 physical resources are fully cleaned',legacy_clean)
    health=stack.request('http://127.0.0.1:19090/health')
    check('PROXMOX Worker is connected',health['mode']=='PROXMOX' and health['backend']=='CONNECTED')
    check('PostgreSQL-backed API is healthy',stack.request(stack.BASE+'/health')['database']=='UP')
    accounts=json.loads((stack.LOCAL/'operator-accounts.json').read_text(encoding='utf-8'))
    pair=stack.login(accounts['admin']);token=pair['accessToken']
    try:
        check('Administrator login uses MAIN identity',stack.api('/mypage',token)['mode']=='MAIN' and stack.api('/api/v1/me',token)['role']=='ADMIN')
        nodes=stack.api('/api/v1/admin/servers',token)
        check('One real C server and approved template',len(nodes)==1 and nodes[0]['id']==57 and nodes[0]['activeTemplateVersionId'] is not None and nodes[0]['gpuEnabled'] is False)
        n=nodes[0]
        check('Old resources excluded from new assignments',n['vmidStart']==10001 and n['vmidEnd']==10019 and n['ipPoolStart']=='10.10.0.102' and n['publicSshHost']=='192.168.64.20')
    finally:stack.api('/logoutProc',token,{'refreshToken':pair['refreshToken']})
    pair=stack.login(accounts['student']);token=pair['accessToken']
    try:
        check('Rental user login and eligibility',stack.api('/api/v1/me',token)['role']=='STUDENT' and stack.api('/mypage',token)['rentalEligible'])
        try:stack.api('/api/v1/admin/events?limit=1',token);denied=False
        except urllib.error.HTTPError as e:denied=e.code==403
        check('Student cannot access admin operations',denied)
        nodes=stack.api('/api/v1/servers',token)
        check('Live C observation permits reservations',len(nodes)==1 and nodes[0]['reservationAllowed'] and nodes[0]['observedStatus']=='AVAILABLE')
        start=datetime.now(timezone.utc)+timedelta(days=2)
        slots=[{'startAt':start.isoformat(),'endAt':(start+timedelta(hours=1)).isoformat()}]
        before=stack.sql('SELECT (SELECT count(*) FROM rental)||\':\'||(SELECT count(*) FROM job);')
        preview=stack.api('/api/v1/rental-previews',token,{'serverId':57,'purpose':'MAIN 연결 확인 - 미리보기만 실행','slots':slots})
        check('Real rental preview preserves selected times',preview['canReserve'] and
              datetime.fromisoformat(preview['slots'][0]['startAt'].replace('Z','+00:00'))==start)
        check('Verification creates no reservation or job',before==stack.sql('SELECT (SELECT count(*) FROM rental)||\':\'||(SELECT count(*) FROM job);'))
        refreshed=stack.request(stack.BASE+'/refresh',body={'refreshToken':pair['refreshToken']},method='POST',headers={'Content-Type':'application/json'})
        pair=refreshed;token=pair['accessToken']
        check('Session refresh works',stack.api('/mypage',token)['mode']=='MAIN')
    finally:stack.api('/logoutProc',token,{'refreshToken':pair['refreshToken']})
    with sqlite3.connect(stack.LOCAL/'manager/state.sqlite3') as db:
        check('Prior physical operation history preserved',db.execute('SELECT count(*) FROM operations').fetchone()[0]>=11)
        check('Prior incomplete jobs archived without replay',db.execute('SELECT count(*) FROM primary_cutover_audit').fetchone()[0]==4 and
              db.execute("SELECT count(*) FROM jobs WHERE job_id<1000000 AND stage NOT IN ('DONE','ARCHIVED_PRE_MAIN')").fetchone()[0]==0)
    source=stack.MANAGER/'.local/state.sqlite3'
    archived=stack.LOCAL/'backups/pre-main/state.sqlite3'
    cutover=json.loads((archived.parent/'cutover.json').read_text(encoding='utf-8'))
    check('Original operation DB is unchanged',hashlib.sha256(source.read_bytes()).hexdigest()==cutover['originalStateSha256'])
    with sqlite3.connect('file:'+str(source)+'?mode=ro',uri=True) as original,sqlite3.connect(archived) as backup:
        check('Pre-cutover SQLite backup contains every original row',list(original.iterdump())==list(backup.iterdump()))
    check('New job/rental namespace avoids historical IDs',int(stack.sql('SELECT last_value FROM job_id_seq;'))>=1000000 and int(stack.sql('SELECT last_value FROM rental_id_seq;'))>=1000000)
    result={'checkedAt':datetime.now(timezone.utc).isoformat(),'profile':stack.PROFILE,'checks':checks,
            'physicalVmLifecycleVerified':False,'vmMutationsPerformed':False,'legacyRental21SnippetsRemain':not legacy_clean}
    stack.save(stack.LOCAL/'verification.json',result)
    evidence=stack.ROOT/'docs/evidence/windows-main-2026-11-03'
    stack.save(evidence/'verification.json',result)
    print(json.dumps({'checksPassed':len(checks),'profile':stack.PROFILE,'physicalVmLifecycleVerified':False}))


if __name__=='__main__':main()
