"""Authoritative Windows DB/API/PROXMOX manager stack. Never seeds demo data."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import dev

ROOT, TOOLS, BACKEND, MANAGER, FRONTEND, PYTHON = dev.ROOT, dev.TOOLS, dev.BACKEND, dev.MANAGER, dev.FRONTEND, dev.PYTHON
LOCAL = ROOT / '.local/windows-main'
PGDATA = LOCAL / 'postgres/data'
CONFIG = LOCAL / 'manager/config.json'
CANONICAL = MANAGER / '.local/config.json'
DATABASE = 'capdi_main'
PROFILE = 'WINDOWS_MAIN'
PORTS = dev.PORTS
BASE = 'http://127.0.0.1:18082'
JAR = BACKEND / 'target/server-allday-backend-0.1.0.jar'
require, save, request, listening = dev.require, dev.save, dev.request, dev.listening


def private_directory():
    LOCAL.mkdir(parents=True, exist_ok=True)
    # Restrict before writing passwords; use SIDs independent of Windows language.
    sid = subprocess.check_output(['whoami', '/user', '/fo', 'csv', '/nh'], text=True).strip().split(',')[-1].strip('"')
    subprocess.run(['icacls', str(LOCAL), '/inheritance:r', '/grant:r', '*'+sid+':(OI)(CI)F', '*S-1-5-18:(OI)(CI)F'],
                   check=True, stdout=subprocess.DEVNULL)


def settings(create=False):
    path = LOCAL / 'private.json'
    if not path.exists():
        require(create, 'Run main.ps1 setup first')
        cfg = json.loads(CANONICAL.read_text(encoding='utf-8-sig'))
        require(cfg['mode'] == 'PROXMOX' and cfg['server_ids'] == [57], 'Expected the existing physical node 57 config')
        save(path, {'profile': PROFILE, **{k: secrets.token_hex(32) for k in
             ['admin_password', 'owner_password', 'app_password', 'worker_password']},
             'credential_key': base64.b64encode(secrets.token_bytes(32)).decode(),
             'jwt_key': base64.b64encode(secrets.token_bytes(32)).decode(),
             **{k: cfg[k] for k in ['worker_id', 'worker_token', 'agent_token']}})
    cfg = json.loads(path.read_text(encoding='utf-8'))
    require(cfg['profile'] == PROFILE, 'Wrong primary profile')
    return cfg


def environment():
    cfg = settings()
    member_ids=cfg.get('real_rental_member_ids',[10000,10001])
    require(isinstance(member_ids,list) and member_ids and all(type(n) is int and n>0 for n in member_ids),
            'Invalid configured real rental member IDs')
    minimum_switch=cfg.get('minimum_switch_seconds',3600);prepare_lead=cfg.get('prepare_lead_seconds',3600)
    require(all(type(n) is int and 0<=n<=86400 for n in [minimum_switch,prepare_lead]),'Invalid reservation timing policy')
    env = dict(os.environ)
    env.update(JAVA_HOME=str(TOOLS/'jdk'), PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
    env['PATH'] = os.pathsep.join(str(p) for p in [TOOLS/'jdk/bin', TOOLS/'maven/bin', TOOLS/'node', TOOLS/'postgres/bin'])+os.pathsep+env.get('PATH','')
    env.update(DB_URL=f'jdbc:postgresql://127.0.0.1:{PORTS["postgres"]}/{DATABASE}', DB_USER='capdi_app',
        DB_PASSWORD=cfg['app_password'], DB_MIGRATION_USER='capdi_owner', DB_MIGRATION_PASSWORD=cfg['owner_password'],
        WORKER_TOKEN=cfg['worker_token'], CREDENTIAL_KEY=cfg['credential_key'], DEMO_JWT_KEY=cfg['jwt_key'],
        API_BIND_ADDRESS='127.0.0.1', API_PORT=str(PORTS['backend']), PRIMARY_ENABLED='true', PRIMARY_DATABASE=DATABASE,
        CORS_ORIGIN='http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001',
        DEV_AUTH_ENABLED='false', DEV_SEED_ENABLED='false', REAL_TEST_ENABLED='false',
        DEMO_AUTH_ENABLED='true', DEMO_SEED_ENABLED='false', DEMO_WORKER_ENABLED='false', DEMO_RUNNER_ENABLED='false',
        TEST_AUTH_NO_EXPIRY='false', SCHEDULER_ENABLED='true', REAL_RENTAL_MEMBER_IDS=','.join(map(str,member_ids)),
        MINIMUM_SWITCH_SECONDS=str(minimum_switch),PREPARE_LEAD_SECONDS=str(prepare_lead),
        RESERVATION_OPEN_SERVER_IDS='', IMMEDIATE_RESERVATION_UNTIL='', IMMEDIATE_RESERVATION_NO_EXPIRY='false',
        IMMEDIATE_RESERVATION_MEMBER_ID='0', IMMEDIATE_RESERVATION_MEMBER_IDS='', IMMEDIATE_RESERVATION_SERVER_ID='0')
    return env


def pg(name):
    return TOOLS/'postgres/bin'/(name+'.exe')


def sql(statement, database=DATABASE):
    result = subprocess.run([str(pg('psql')), '-X', '-h', '127.0.0.1', '-p', str(PORTS['postgres']),
                            '-U', 'capdi_local_admin', '-d', database, '-v', 'ON_ERROR_STOP=1', '-At'],
        input=statement, capture_output=True, text=True, encoding='utf-8',
        env=dict(os.environ, PGPASSWORD=settings()['admin_password'], PGCLIENTENCODING='UTF8'))
    if result.returncode:
        (LOCAL/'db-error.log').write_text(result.stderr, encoding='utf-8')
        raise RuntimeError('Database command failed; see private windows-main/db-error.log')
    return result.stdout.strip()


def database_running():
    return (PGDATA/'PG_VERSION').exists() and subprocess.run([str(pg('pg_ctl')), '-D', str(PGDATA), 'status'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def start_database():
    cfg = settings()
    require(PGDATA.resolve().is_relative_to(LOCAL.resolve()), 'Invalid primary database path')
    if not (PGDATA/'PG_VERSION').exists():
        require(not listening(PORTS['postgres']), 'Stop the other stack before starting MAIN')
        PGDATA.parent.mkdir(parents=True, exist_ok=True)
        pw = LOCAL/'init-password.private'
        pw.write_text(cfg['admin_password'], encoding='utf-8')
        try:
            subprocess.run([str(pg('initdb')), '-D', str(PGDATA), '--username=capdi_local_admin',
                '--auth-local=scram-sha-256', '--auth-host=scram-sha-256', '--encoding=UTF8', '--locale=C', '--pwfile='+str(pw)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        finally:
            pw.unlink(missing_ok=True)
    if not database_running():
        require(not listening(PORTS['postgres']), 'Database port is occupied by another cluster')
        subprocess.run([str(pg('pg_ctl')), '-D', str(PGDATA), '-l', str(LOCAL/'postgres.log'),
            '-o', f'-h 127.0.0.1 -p {PORTS["postgres"]}', '-w', '-t', '60', 'start'], check=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    require(Path(sql('SHOW data_directory;', 'postgres')).resolve() == PGDATA.resolve(), 'Wrong PostgreSQL cluster')


def prepare_database():
    cfg = settings(); start_database()
    for role, key in [('capdi_owner','owner_password'), ('capdi_app','app_password'), ('capdi_worker','worker_password')]:
        if sql(f"SELECT count(*) FROM pg_roles WHERE rolname='{role}';", 'postgres') == '0':
            sql(f"CREATE ROLE {role} LOGIN PASSWORD '{cfg[key]}';", 'postgres')
    if sql(f"SELECT count(*) FROM pg_database WHERE datname='{DATABASE}';", 'postgres') == '0':
        sql(f'CREATE DATABASE {DATABASE} OWNER capdi_owner;', 'postgres')
    sql(f'REVOKE CONNECT ON DATABASE {DATABASE} FROM PUBLIC; GRANT CONNECT ON DATABASE {DATABASE} TO capdi_owner,capdi_app,capdi_worker;', 'postgres')
    sql('''CREATE EXTENSION IF NOT EXISTS btree_gist;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO capdi_app,capdi_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE capdi_owner IN SCHEMA public GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO capdi_app;
ALTER DEFAULT PRIVILEGES FOR ROLE capdi_owner IN SCHEMA public GRANT USAGE,SELECT ON SEQUENCES TO capdi_app;
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO capdi_app;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO capdi_app;''')
    if sql("SELECT to_regclass('public.server_node') IS NOT NULL;") == 't':
        require(sql("SELECT count(*) FROM server_node WHERE inventory_source='DEMO';") == '0', 'MAIN contains forbidden DEMO inventory')
        sql('REVOKE INSERT,UPDATE,DELETE ON flyway_schema_history FROM capdi_app;')


def prepare_manager():
    if CONFIG.exists():
        cfg = json.loads(CONFIG.read_text(encoding='utf-8'))
        require(cfg['mode']=='PROXMOX' and cfg['backend_url']==BASE and Path(cfg['state_path']).resolve()==(LOCAL/'manager/state.sqlite3').resolve(), 'Unexpected primary manager config')
        require(json.loads(CANONICAL.read_text(encoding='utf-8-sig')) == cfg, 'Canonical manager config differs; reconcile explicitly')
        return
    cfg = json.loads(CANONICAL.read_text(encoding='utf-8-sig'))
    source = Path(cfg['state_path']).resolve()
    require(source == (MANAGER/'.local/state.sqlite3').resolve(), 'Unexpected source manager history')
    backup = LOCAL/'backups/pre-main'
    backup.mkdir(parents=True, exist_ok=True)
    # Exclusive launcher lock plus stopped manager is required for a consistent cutover.
    require(not listening(PORTS['manager']), 'Stop the old manager before cutover')
    shutil.copy2(CANONICAL, backup/'manager-config.private.json')
    with sqlite3.connect('file:'+str(source)+'?mode=ro', uri=True) as old:
        require(old.execute("SELECT count(*) FROM operations WHERE status IN ('PENDING','RUNNING','UNKNOWN')").fetchone()[0]==0,
                'Unresolved physical operations require reconciliation before cutover')
        maximum = old.execute('SELECT coalesce(max(job_id),0) FROM jobs').fetchone()[0]
        require(maximum < 1_000_000, 'Choose a higher primary job namespace')
        vmids, ips = set(), set()
        for (raw,) in old.execute('SELECT payload FROM operations'):
            p=json.loads(raw)
            if p.get('vmid'): vmids.add(p['vmid'])
            if p.get('ip'): ips.add(p['ip'])
        require(vmids <= {10000} and ips <= {'10.10.0.101'}, 'Historical resource exclusions need review')
        with sqlite3.connect(backup/'state.sqlite3') as snap: old.backup(snap)
        target = LOCAL/'manager/state.sqlite3'; target.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(target) as new:
            old.backup(new)
            new.execute('CREATE TABLE primary_cutover_audit(job_id INTEGER PRIMARY KEY,previous_stage TEXT NOT NULL,archived_at TEXT NOT NULL,reason TEXT NOT NULL)')
            new.execute("INSERT INTO primary_cutover_audit SELECT job_id,stage,?,? FROM jobs WHERE stage<>'DONE'",
                        (datetime.now(timezone.utc).isoformat(), 'Previous backend retired; history preserved, no replay into fresh MAIN DB'))
            new.execute("UPDATE jobs SET stage='ARCHIVED_PRE_MAIN' WHERE stage<>'DONE'")
    save(backup/'cutover.json', {'oldMaxJobId':maximum,'newIdFloor':1_000_000,'excludedVmids':sorted(vmids),
        'originalStateSha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'excludedIps':sorted(ips),'originalStateUnchanged':True,'legacyRental21SnippetsRemain':True})
    cfg.update(backend_url=BASE, state_path=str(target), bind='127.0.0.1', port=PORTS['manager'])
    save(CONFIG,cfg); save(CANONICAL,cfg)


def records():
    path=LOCAL/'processes.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}


def owned(name):
    p=records().get(name)
    return bool(p and dev.process_time(p['pid'])==p['created'])


def launch(name, args, cwd, env):
    if owned(name): return
    require(not listening(PORTS[name]), name+' port belongs to another process')
    with (LOCAL/(name+'.log')).open('ab') as output:
        child=subprocess.Popen([str(x) for x in args],cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,
            **dev.background_options())
    created=dev.process_time(child.pid);require(created is not None,name+' exited immediately')
    state=records();state[name]={'pid':child.pid,'created':created};save(LOCAL/'processes.json',state)


def ready(name, check, seconds=90):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        require(owned(name),name+' stopped; see its private log')
        try:
            if check():return
        except (OSError,ValueError,urllib.error.URLError):pass
        time.sleep(.5)
    raise RuntimeError(name+' readiness timed out')


def login(account):
    data=urllib.parse.urlencode({'username':account['username'],'password':account['password'],'largeLogin':'false'}).encode()
    with urllib.request.urlopen(urllib.request.Request(BASE+'/formLogin',data=data,headers={'Content-Type':'application/x-www-form-urlencoded'}),timeout=10) as r:
        return json.load(r)


def api(path, token, body=None, method=None):
    return request(BASE+path,body=body,method=method,headers={'Authorization':'Bearer '+token,
        'Content-Type':'application/json','Idempotency-Key':'main-setup-'+secrets.token_hex(12)})


def prepare_accounts():
    path=LOCAL/'operator-accounts.json'
    if not path.exists():
        require(sql('SELECT count(*) FROM accounts;')=='0', 'Refusing to reset existing accounts')
        save(path, {'admin':{'username':'admin@allday.local','password':secrets.token_urlsafe(24),'memberId':10000},
                    'student':{'username':'student@allday.local','password':secrets.token_urlsafe(24),'memberId':10001}})
    accounts=json.loads(path.read_text(encoding='utf-8'))
    if sql('SELECT count(*) FROM accounts;')!='0':return accounts
    folder=LOCAL/'password-hasher';folder.mkdir(exist_ok=True)
    with zipfile.ZipFile(JAR) as jar:
        for entry in jar.namelist():
            if entry.startswith('BOOT-INF/lib/') and ('spring-security-crypto-' in entry or 'spring-jcl-' in entry):
                (folder/Path(entry).name).write_bytes(jar.read(entry))
    source=folder/'HashPassword.java'
    source.write_text('import java.io.*; import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder; class HashPassword { public static void main(String[] args) throws Exception { var r=new BufferedReader(new InputStreamReader(System.in)); var b=new BCryptPasswordEncoder(12); for(String s;(s=r.readLine())!=null;) System.out.println(b.encode(s)); }}',encoding='utf-8')
    hashed=subprocess.run([str(TOOLS/'jdk/bin/java.exe'),'--class-path',str(folder/'*'),str(source)],
        input='\n'.join(a['password'] for a in accounts.values())+'\n',capture_output=True,text=True,check=True).stdout.splitlines()
    require(len(hashed)==len(accounts) and all(h.startswith('$2a$12$') for h in hashed),'Password hash failed')
    statements=['BEGIN;',"INSERT INTO roles(name,description) VALUES ('ROLE_USER','사용자'),('ROLE_KUMOH','대여 승인'),('ROLE_ADMIN','관리자');"]
    for (kind,a),password_hash in zip(accounts.items(),hashed):
        is_admin=a.get('role','ADMIN' if kind=='admin' else 'STUDENT')=='ADMIN'
        username=a['username'];member=a['memberId'];name=a.get('name','운영 관리자' if is_admin else '대여 사용자')
        statements += [f"INSERT INTO accounts(login_id,name,password_hash) VALUES ('{username}','{name}','{password_hash}');",
            f"INSERT INTO external_subject_binding(member_id,issuer,subject,last_eligibility,last_checked_at) SELECT {member},'server-allday-demo',account_id::text,true,now() FROM accounts WHERE login_id='{username}';",
            f"INSERT INTO board_users(account_id,member_id,nickname) SELECT account_id,{member},'{name}' FROM accounts WHERE login_id='{username}';",
            f"INSERT INTO role_accounts SELECT account_id,role_id FROM accounts CROSS JOIN roles WHERE login_id='{username}'"+(";" if is_admin else " AND roles.name<>'ROLE_ADMIN';")]
    statements += ["SELECT setval('external_member_id_seq',(SELECT max(member_id) FROM external_subject_binding),true);",'COMMIT;']
    sql('\n'.join(statements));return accounts


def prepare_inventory(accounts):
    sys.path.insert(0,str(MANAGER))
    from manager.proxmox import PveClient
    from manager.helper_client import HelperTransport
    cfg=json.loads(CONFIG.read_text(encoding='utf-8'));pve=PveClient(cfg['proxmox'])
    vms=pve.call('GET','/nodes/pve01/qemu')
    require(all(v.get('template')==1 for v in vms), 'Existing student VMs need an explicit inventory reconciliation')
    template=pve.call('GET','/nodes/pve01/qemu/100/config')
    require(template.get('template')==1 and 'local-lvm:base-100-disk-0' in template.get('scsi0',''), 'Template differs from approved manifest')
    status=HelperTransport(cfg['nodes']['57']['helper'])({'schemaVersion':1,'commandId':'main-preflight-'+secrets.token_hex(12),
        'serverId':57,'operation':'READ_STATUS','payload':{}})
    require(status.get('ok') is True and status.get('result',{}).get('accessEnabled') is False
        and status['result'].get('blockingTaskCount',status['result'].get('activeTaskCount',0))==0 and not status['result'].get('needsRecovery'), 'C preflight requires reconciliation')
    pair=login(accounts['admin']);token=pair['accessToken']
    try:
        nodes=api('/api/v1/admin/servers',token)
        if not nodes:
            category=api('/api/v1/admin/categories',token,{'name':'실제 대여 서버','description':'C Proxmox의 Ubuntu VM. 현재 GPU 패스스루 미사용.'})
            sql("SELECT setval(pg_get_serial_sequence('server_node','id'),57,false);")
            node=api('/api/v1/admin/servers',token,{'categoryId':category['id'],'displayName':'C 대여 서버','nodeName':'pve01',
                'cpuModel':'1 vCPU (Intel i5-11500)','memoryGb':2,'gpuModel':'GPU 미사용'})
            require(node['id']==57,'Node identity mismatch')
        else:
            require(len(nodes)==1 and nodes[0]['id']==57 and nodes[0]['inventorySource']!='DEMO','Unexpected primary inventory')
        node=api('/api/v1/admin/servers',token)[0]
        if node.get('vmidStart') is None:
            api('/api/v1/admin/servers/57/configuration',token,{'expectedVersion':node['version'],'vmSubnet':'10.10.0.0/24',
                'ipPoolStart':'10.10.0.102','ipPoolEnd':'10.10.0.120','vmidStart':10001,'vmidEnd':10019,
                'gpuEnabled':False,'gpuMappingRef':None,'publicSshHost':'192.168.64.20','publicSshPort':2201,
                'reason':'Windows MAIN 신규 배정. 기존 VM10000/IP .101 및 과거 대여 파일은 보존·배정 제외'},method='PATCH')
        node=api('/api/v1/admin/servers',token)[0]
        if node.get('activeTemplateVersionId') is None:
            manifest=json.loads((ROOT/'tools/proxmox/local/allday-template100-manifest.json').read_text(encoding='utf-8-sig'))
            api('/api/v1/admin/servers/57/templates',token,{'expectedVersion':node['version'],'templateVmid':100,
                'imageHash':manifest['imageHash'],'driverVersion':manifest['driverVersion'],
                'reason':'2026-10-27 측정 manifest 재사용. 현재 원본 디스크·템플릿 확인. 이번 전환에서 디스크 재해시/대여 실증 미수행'})
        node=api('/api/v1/admin/servers',token)[0]
        if node['status']=='UNKNOWN':
            api('/api/v1/admin/servers/57/status',token,{'expectedVersion':node['version'],'status':'AVAILABLE',
                'reason':'Windows MAIN 연결 확인. C API/Helper 읽기 검증, 과거 자원 배정 제외'},method='PATCH')
    finally:
        api('/logoutProc',token,{'refreshToken':pair['refreshToken']})
    save(LOCAL/'hardware-preflight.json',{'checkedAt':datetime.now(timezone.utc).isoformat(),'serverId':57,
        'templateVmid':100,'readOnly':True,'vmMutationsPerformed':False,'legacyRental21SnippetsRemain':True})


def setup():
    settings(create=True);prepare_manager();prepare_database()
    require(JAR.exists(),'Build backend first')
    launch('backend',[TOOLS/'jdk/bin/java.exe','-jar',JAR],BACKEND,environment())
    ready('backend',lambda:request(BASE+'/health').get('database')=='UP')
    # Namespace disjoint from all previous backend jobs; never reset sequences on restart.
    if sql('SELECT count(*) FROM rental;')=='0':
        sql("SELECT setval('rental_id_seq',greatest(last_value,1000000),false) FROM rental_id_seq;")
    if sql('SELECT count(*) FROM job;')=='0':
        sql("SELECT setval('job_id_seq',greatest(last_value,1000000),false) FROM job_id_seq;")
    sql('REVOKE INSERT,UPDATE,DELETE ON flyway_schema_history FROM capdi_app;')
    accounts=prepare_accounts()
    if not (LOCAL/'initialized.json').exists():
        prepare_inventory(accounts)
        save(LOCAL/'initialized.json',{'profile':PROFILE,'database':DATABASE,'serverId':57,'createdAt':datetime.now(timezone.utc).isoformat()})
    desired='EXPO_PUBLIC_API_URL='+BASE+'\n'
    require((FRONTEND/'package.json').exists(),'Frontend checkout missing')
    path=FRONTEND/'.env.local'
    if path.exists():
        import re
        content=path.read_text(encoding='utf-8-sig')
        if 'EXPO_PUBLIC_API_URL=' in content: desired=re.sub(r'^EXPO_PUBLIC_API_URL=.*$',desired.strip(),content,flags=re.M)
        else: desired=content.rstrip()+'\n'+desired
    path.write_text(desired,encoding='utf-8')
    print('MAIN database and physical inventory ready; account passwords are in private operator-accounts.json.')


def start(component='all'):
    require(component in ('all','backend','manager','frontend'),'Unknown MAIN service')
    # DB and API are dependencies of both the worker and the web app.
    setup()
    if component in ('all','manager'):
        env=environment()
        minimal=dict(os.environ,PATH=env['PATH'],PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
        launch('manager',[PYTHON,'-m','manager.server','--config',CONFIG],MANAGER,minimal)
        ready('manager',lambda:request('http://127.0.0.1:19090/health').get('mode')=='PROXMOX')
    if component in ('all','frontend'):
        from frontend_runtime import start_frontend
        start_frontend(sys.modules[__name__])
    status()


def status():
    result={'profile':PROFILE,'database':DATABASE,'primaryDatabaseRunning':database_running(),'services':{}}
    for name,port in PORTS.items():
        result['services'][name]={'port':port,'listening':listening(port)}
        if name!='postgres':result['services'][name]['owned']=owned(name)
        if name=='frontend':result['services'][name]['mode']=records().get(name,{}).get('mode','DEVELOPMENT')
    for name,url in [('backend',BASE),('manager','http://127.0.0.1:19090')]:
        if owned(name):
            try:result['services'][name]['health']=request(url+'/health')
            except Exception:result['services'][name]['health']='UNAVAILABLE'
    print(json.dumps(result,ensure_ascii=False,indent=2));return result


def stop():
    state=records()
    for name in ['frontend','manager','backend']:
        if not owned(name):continue
        if name=='manager':
            request('http://127.0.0.1:19090/v1/shutdown',body={},method='POST',
                headers={'Authorization':'Bearer '+settings()['agent_token'],'Content-Type':'application/json'})
            deadline=time.monotonic()+15
            while owned(name) and time.monotonic()<deadline:time.sleep(.2)
        if owned(name):os.kill(state[name]['pid'],signal.SIGTERM)
        deadline=time.monotonic()+10
        while owned(name) and time.monotonic()<deadline:time.sleep(.2)
        require(not owned(name),name+' is still running; DB retained')
    save(LOCAL/'processes.json',{})
    if database_running():
        subprocess.run([str(pg('pg_ctl')),'-D',str(PGDATA),'-m','fast','-w','stop'],check=True,stdout=subprocess.DEVNULL)
    print('MAIN stopped. All database records, keys and manager history retained.')


def backup():
    require(database_running(),'Start MAIN database before backup')
    folder=LOCAL/'backups'/datetime.now().strftime('%Y%m%d-%H%M%S');folder.mkdir(parents=True)
    subprocess.run([str(pg('pg_dump')),'-h','127.0.0.1','-p',str(PORTS['postgres']),'-U','capdi_local_admin',
        '-Fc','-f',str(folder/'capdi_main.dump'),DATABASE],check=True,
        env=dict(os.environ,PGPASSWORD=settings()['admin_password']))
    for path in [LOCAL/'private.json',LOCAL/'operator-accounts.json',CONFIG,LOCAL/'initialized.json']:
        shutil.copy2(path,folder/path.name)
    with sqlite3.connect(LOCAL/'manager/state.sqlite3') as source,sqlite3.connect(folder/'manager-state.sqlite3') as target:source.backup(target)
    # Manifest includes hashes but no secrets. Dump and encryption keys travel together.
    import hashlib
    save(folder/'manifest.json',{'database':DATABASE,'profile':PROFILE,'createdAt':datetime.now(timezone.utc).isoformat(),
        'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()}})
    print('Private backup created: '+str(folder))


@contextmanager
def lock():
    import msvcrt
    with (ROOT/'.local/windows-stack.lock').open('a+b') as f:
        f.seek(0);f.write(b'0');f.flush();f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('Another primary stack command is running') from None
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['setup','start','start-backend','start-manager','start-frontend','status','stop','backup'])
    args=parser.parse_args();require(os.name=='nt','Windows only');private_directory()
    if args.command=='status':status()
    else:
        with lock():
            if args.command.startswith('start-'):start(args.command.removeprefix('start-'))
            else:{'setup':setup,'start':start,'stop':stop,'backup':backup}[args.command]()


if __name__=='__main__':main()
