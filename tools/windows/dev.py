"""Native Windows development stack with an isolated PostgreSQL and DEMO manager.

This never reads or rewrites the production manager config or operation store.
"""
from pathlib import Path
import argparse
import base64
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / 'server-allday-backend'
MANAGER = ROOT / 'windows-manager/server-allday-manager'
FRONTEND = ROOT.parent / 'serverAllDay_FE'
LOCAL = ROOT / '.local/windows-dev'
TOOLS = LOCAL / 'tools'
PGDATA = LOCAL / 'postgres/data'
SETTINGS = LOCAL / 'private.json'
PROCESSES = LOCAL / 'processes.json'
DEMO_CONFIG = LOCAL / 'manager-demo/config.json'
PORTS = {'postgres': 25433, 'backend': 18082, 'manager': 19090, 'frontend': 3000}
DATABASE = 'capdi_demo'
PROFILE = 'ISOLATED_WINDOWS_DEVELOPMENT'
PYTHON = LOCAL / 'python/Scripts/python.exe'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    os.replace(temp, path)


def settings(create=False):
    if not SETTINGS.exists():
        require(create, 'Run setup-demo first')
        save(SETTINGS, {'profile': PROFILE, **{k: secrets.token_hex(32) for k in
             ['admin_password','owner_password','app_password','worker_password','worker_token','agent_token']},
             'credential_key': base64.b64encode(secrets.token_bytes(32)).decode(),
             'jwt_key': base64.b64encode(secrets.token_bytes(32)).decode(),
             'worker_id': 'windows-dev-demo-'+secrets.token_hex(4)})
    result = json.loads(SETTINGS.read_text(encoding='utf-8'))
    require(result.get('profile') == PROFILE, 'Refusing an unknown or production profile')
    return result


def environment():
    cfg = settings()
    env = dict(os.environ)
    env.update(JAVA_HOME=str(TOOLS/'jdk'), PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
    env['PATH'] = os.pathsep.join(str(p) for p in
        [TOOLS/'jdk/bin', TOOLS/'maven/bin', TOOLS/'node', TOOLS/'postgres/bin'])+os.pathsep+env.get('PATH','')
    env.update(DB_URL=f'jdbc:postgresql://127.0.0.1:{PORTS["postgres"]}/{DATABASE}', DB_USER='capdi_app',
               DB_PASSWORD=cfg['app_password'], DB_MIGRATION_USER='capdi_owner', DB_MIGRATION_PASSWORD=cfg['owner_password'],
               WORKER_TOKEN=cfg['worker_token'], CREDENTIAL_KEY=cfg['credential_key'], DEMO_JWT_KEY=cfg['jwt_key'],
               API_BIND_ADDRESS='127.0.0.1', API_PORT=str(PORTS['backend']),
               CORS_ORIGIN='http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001',
               DEV_AUTH_ENABLED='false', DEV_SEED_ENABLED='false', REAL_TEST_ENABLED='false', PRIMARY_ENABLED='false',
               DEMO_AUTH_ENABLED='true', DEMO_SEED_ENABLED='true', DEMO_WORKER_ENABLED='false', DEMO_RUNNER_ENABLED='false',
               TEST_AUTH_NO_EXPIRY='false', SCHEDULER_ENABLED='true',
               REAL_RENTAL_MEMBER_IDS='', RESERVATION_OPEN_SERVER_IDS='',
               IMMEDIATE_RESERVATION_UNTIL='', IMMEDIATE_RESERVATION_NO_EXPIRY='false',
               IMMEDIATE_RESERVATION_MEMBER_ID='0', IMMEDIATE_RESERVATION_MEMBER_IDS='', IMMEDIATE_RESERVATION_SERVER_ID='0')
    return env


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(.5)
        return probe.connect_ex(('127.0.0.1', port)) == 0


def command(args, **kwargs):
    return subprocess.run([str(x) for x in args], check=True, **kwargs)


def pg(name):
    p = TOOLS/'postgres/bin'/(name+'.exe')
    require(p.exists(), 'Missing PostgreSQL runtime; run setup_tools.py')
    return p


def sql(statement, database='postgres', user='capdi_local_admin', password=None):
    cfg = settings()
    result = subprocess.run([str(pg('psql')),'-X','-h','127.0.0.1','-p',str(PORTS['postgres']),
                            '-U',user,'-d',database,'-v','ON_ERROR_STOP=1','-At'],
                           input=statement, capture_output=True, text=True, encoding='utf-8',
                           env=dict(os.environ,PGPASSWORD=password or cfg['admin_password'],PGCLIENTENCODING='UTF8'))
    if result.returncode:
        # Error SQL may contain a role password. Keep diagnostics private.
        (LOCAL/'db-error.log').write_text(result.stderr,encoding='utf-8')
        raise RuntimeError('Database command failed; see .local/windows-dev/db-error.log')
    return result.stdout.strip()


def start_database():
    cfg = settings()
    require(PGDATA.resolve().is_relative_to(LOCAL.resolve()), 'Invalid database directory')
    if not (PGDATA/'PG_VERSION').exists():
        require(not listening(PORTS['postgres']), 'Database port belongs to another instance')
        PGDATA.parent.mkdir(parents=True, exist_ok=True)
        password_file = LOCAL/'init-password.private'
        password_file.write_text(cfg['admin_password'],encoding='utf-8')
        try:
            command([pg('initdb'),'-D',PGDATA,'--username=capdi_local_admin','--auth-local=scram-sha-256',
                     '--auth-host=scram-sha-256','--encoding=UTF8','--locale=C','--pwfile='+str(password_file)],
                    stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        finally:
            password_file.unlink(missing_ok=True)
    status = subprocess.run([str(pg('pg_ctl')),'-D',str(PGDATA),'status'],capture_output=True)
    if status.returncode:
        require(not listening(PORTS['postgres']), 'Database port belongs to another instance')
        command([pg('pg_ctl'),'-D',PGDATA,'-l',LOCAL/'postgres.log',
                 '-o',f'-h 127.0.0.1 -p {PORTS["postgres"]}','-w','-t','60','start'],
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
    actual = Path(sql('SHOW data_directory;')).resolve()
    require(actual == PGDATA.resolve(), 'Refusing a different PostgreSQL instance')


def setup_demo():
    cfg = settings(create=True)
    start_database()
    for role,key in [('capdi_owner','owner_password'),('capdi_app','app_password'),('capdi_worker','worker_password')]:
        if sql(f"SELECT count(*) FROM pg_roles WHERE rolname='{role}';") == '0':
            sql(f"CREATE ROLE {role} LOGIN PASSWORD '{cfg[key]}';")
    if sql(f"SELECT count(*) FROM pg_database WHERE datname='{DATABASE}';") == '0':
        sql(f'CREATE DATABASE {DATABASE} OWNER capdi_owner;')
    sql(f'REVOKE CONNECT ON DATABASE {DATABASE} FROM PUBLIC; GRANT CONNECT ON DATABASE {DATABASE} TO capdi_owner,capdi_app,capdi_worker;')
    sql('''CREATE EXTENSION IF NOT EXISTS btree_gist;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO capdi_app,capdi_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE capdi_owner IN SCHEMA public GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO capdi_app,capdi_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE capdi_owner IN SCHEMA public GRANT USAGE,SELECT ON SEQUENCES TO capdi_app,capdi_worker;
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO capdi_app,capdi_worker;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO capdi_app,capdi_worker;''',database=DATABASE)
    if sql("SELECT to_regclass('public.accounts') IS NOT NULL;",database=DATABASE) == 't':
        sql('''REVOKE ALL ON accounts,roles,role_accounts,board_users,auth_session,auth_login_throttle FROM capdi_worker;
REVOKE ALL ON SEQUENCE accounts_account_id_seq,roles_role_id_seq,board_users_board_user_id_seq FROM capdi_worker;''',database=DATABASE)
    if sql("SELECT to_regclass('public.flyway_schema_history') IS NOT NULL;",database=DATABASE) == 't':
        sql('REVOKE INSERT,UPDATE,DELETE ON flyway_schema_history FROM capdi_app,capdi_worker;',database=DATABASE)
    if sql("SELECT to_regclass('public.server_node') IS NOT NULL;",database=DATABASE) == 't':
        require(sql("SELECT count(*) FROM server_node WHERE inventory_source <> 'DEMO';",database=DATABASE) == '0',
                'Development DB contains physical inventory; refusing startup')
    new_config = {'mode':'DEMO','backend_url':f'http://127.0.0.1:{PORTS["backend"]}',
                  'worker_id':cfg['worker_id'],'worker_token':cfg['worker_token'],'agent_token':cfg['agent_token'],
                  'bind':'127.0.0.1','port':PORTS['manager'],'state_path':str(LOCAL/'manager-demo/state.sqlite3'),
                  'server_ids':[],'allow_real_mutations':False,'network_isolation_confirmed':False}
    if DEMO_CONFIG.exists():
        require(json.loads(DEMO_CONFIG.read_text(encoding='utf-8')) == new_config, 'Unexpected development manager config change')
    else:
        save(DEMO_CONFIG,new_config)
    require((FRONTEND/'package.json').exists(),'Frontend checkout not found beside BE')
    frontend_env = FRONTEND/'.env.local'
    desired = f'EXPO_PUBLIC_API_URL=http://127.0.0.1:{PORTS["backend"]}'
    if frontend_env.exists():
        text=frontend_env.read_text(encoding='utf-8-sig')
        import re
        lines=[line for line in text.splitlines() if line.strip().startswith('EXPO_PUBLIC_API_URL=')]
        if lines and lines != [desired]:
            backup=LOCAL/'frontend-env-before-change.private'
            if not backup.exists(): backup.write_text(text,encoding='utf-8')
        text=re.sub(r'^EXPO_PUBLIC_API_URL=.*$',desired,text,flags=re.M) if lines else text.rstrip()+'\n'+desired+'\n'
    else:
        text=desired+'\n'
    frontend_env.write_text(text,encoding='utf-8')
    print('Isolated development DB and DEMO manager prepared. Production state is unchanged.')


def request(url, body=None, headers=None, method=None):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(url,data=data,headers=headers or {},method=method)
    with urllib.request.urlopen(req,timeout=3) as response:
        raw=response.read()
        return json.loads(raw) if response.headers.get_content_type()=='application/json' else raw


def process_time(pid):
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.GetProcessTimes.argtypes=[wintypes.HANDLE,*([ctypes.POINTER(wintypes.FILETIME)]*4)]
    kernel.GetProcessTimes.restype=wintypes.BOOL
    kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
    kernel.GetExitCodeProcess.restype=wintypes.BOOL
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=kernel.OpenProcess(0x1000,False,int(pid))
    if not handle:return None
    try:
        exit_code=wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle,ctypes.byref(exit_code)) or exit_code.value!=259:return None
        times=[wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle,*[ctypes.byref(t) for t in times]):return None
        return (times[0].dwHighDateTime<<32)|times[0].dwLowDateTime
    finally:
        kernel.CloseHandle(handle)


def processes():
    return json.loads(PROCESSES.read_text(encoding='utf-8')) if PROCESSES.exists() else {}


def owned(name):
    record=processes().get(name)
    return bool(record and process_time(record['pid']) == record['created'])


def background_options():
    # Keep one hidden console attached. DETACHED_PROCESS makes Node's forked
    # Metro workers allocate separate visible consoles on Windows.
    startup=subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow=subprocess.SW_HIDE
    return {'startupinfo':startup,'creationflags':subprocess.CREATE_NEW_CONSOLE|subprocess.CREATE_NEW_PROCESS_GROUP}


def launch(name,args,cwd,env):
    if owned(name):return
    require(not listening(PORTS[name]),f'{name} port is already in use by another process')
    with (LOCAL/(name+'.log')).open('ab') as output:
        child=subprocess.Popen([str(x) for x in args],cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                               stdout=output,stderr=subprocess.STDOUT,
                               **background_options())
    created=process_time(child.pid)
    require(created is not None, f'{name} failed immediately; see its private log')
    records=processes();records[name]={'pid':child.pid,'created':created,'port':PORTS[name]};save(PROCESSES,records)


def await_ready(name,fn,seconds=90):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        require(owned(name),f'{name} stopped; see .local/windows-dev/{name}.log')
        try:
            if fn():return
        except (OSError,ValueError,urllib.error.URLError):pass
        time.sleep(.5)
    raise RuntimeError(f'{name} readiness timed out; process retained for diagnosis')


def build():
    command([TOOLS/'maven/bin/mvn.cmd','-B','-ntp','-Dmaven.repo.local='+str(LOCAL/'m2'),'-DskipTests','package'],
            cwd=BACKEND,env=environment())


def start():
    setup_demo()
    env=environment()
    jar=BACKEND/'target/server-allday-backend-0.1.0.jar'
    require(jar.exists(),'Build backend first')
    launch('backend',[TOOLS/'jdk/bin/java.exe','-jar',jar],BACKEND,env)
    await_ready('backend',lambda:request(f'http://127.0.0.1:{PORTS["backend"]}/health').get('database')=='UP')
    deadline=time.monotonic()+30
    while int(sql('SELECT count(*) FROM accounts;',database=DATABASE)) < 7:
        require(time.monotonic()<deadline,'Demo account initialization did not finish')
        time.sleep(.5)
    manager_env=dict(os.environ,PATH=env['PATH'],PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
    launch('manager',[PYTHON,'-m','manager.server','--config',DEMO_CONFIG],MANAGER,manager_env)
    await_ready('manager',lambda:request(f'http://127.0.0.1:{PORTS["manager"]}/health').get('workerId')==settings()['worker_id'])
    expo=FRONTEND/'node_modules/expo/bin/cli'
    require(expo.exists(),'Install frontend dependencies first')
    frontend_env=dict(os.environ,PATH=env['PATH'],BROWSER='none',EXPO_PUBLIC_API_URL=f'http://127.0.0.1:{PORTS["backend"]}')
    frontend_env.pop('CI',None)
    for key in ['DB_PASSWORD','DB_MIGRATION_PASSWORD','WORKER_TOKEN','CREDENTIAL_KEY','DEMO_JWT_KEY']:
        frontend_env.pop(key,None)
    launch('frontend',[TOOLS/'node/node.exe',expo,'start','--web','--localhost','--port',str(PORTS['frontend'])],FRONTEND,frontend_env)
    await_ready('frontend',lambda:b'html' in request(f'http://127.0.0.1:{PORTS["frontend"]}/'),seconds=150)
    status()


def status():
    result={'profile':PROFILE,'physicalHardwareEnabled':False,'services':{}}
    for name,port in PORTS.items():
        result['services'][name]={'port':port,'listening':listening(port)}
    if listening(PORTS['backend']):
        try:result['services']['backend']['health']=request(f'http://127.0.0.1:{PORTS["backend"]}/health')
        except Exception:result['services']['backend']['health']='UNAVAILABLE'
    if listening(PORTS['manager']):
        try:result['services']['manager']['health']=request(f'http://127.0.0.1:{PORTS["manager"]}/health')
        except Exception:result['services']['manager']['health']='UNAVAILABLE'
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return result


def stop():
    records=processes()
    for name in ['frontend','manager','backend']:
        if not owned(name):continue
        if name=='manager':
            try:
                request(f'http://127.0.0.1:{PORTS[name]}/v1/shutdown',body={},
                        headers={'Authorization':'Bearer '+settings()['agent_token'],'Content-Type':'application/json'},method='POST')
                deadline=time.monotonic()+10
                while owned(name) and time.monotonic()<deadline:time.sleep(.2)
            except (OSError,urllib.error.URLError):pass
        if owned(name):os.kill(records[name]['pid'],signal.SIGTERM)
    records={k:v for k,v in records.items() if process_time(v['pid'])==v['created']}
    save(PROCESSES,records)
    if (PGDATA/'PG_VERSION').exists():
        running=subprocess.run([str(pg('pg_ctl')),'-D',str(PGDATA),'status'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if running.returncode==0:
            command([pg('pg_ctl'),'-D',PGDATA,'-m','fast','-w','stop'],stdout=subprocess.DEVNULL)
    print('Development stack stopped; database and operation history retained.')


@contextmanager
def launcher_lock():
    import msvcrt
    with (ROOT/'.local/windows-stack.lock').open('a+b') as handle:
        handle.seek(0);handle.write(b'0');handle.flush();handle.seek(0)
        try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('Another development start/stop/setup command is running') from None
        try:yield
        finally:handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)


def main():
    require(os.name=='nt','Windows development launcher only')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['setup-demo','build','start','status','stop'])
    args=parser.parse_args()
    LOCAL.mkdir(parents=True,exist_ok=True)
    if args.command=='status':status()
    else:
        with launcher_lock():
            {'setup-demo':setup_demo,'build':build,'start':start,'stop':stop}[args.command]()


if __name__=='__main__':
    main()
