#!/usr/bin/env python3
"""Private local PostgreSQL + API. Does not touch a pre-existing database service."""
from pathlib import Path
import argparse, base64, hashlib, json, os, secrets, shutil, signal, socket, subprocess, sys, time, urllib.request

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.local'
CONFIG = LOCAL / 'development.json'
RUNTIME_PROFILE = LOCAL / 'runtime-profile.json'
PGDATA = LOCAL / 'postgres' / 'data'
SOCKET = Path('/private/tmp') / ('allday-' + hashlib.sha256(str(ROOT).encode()).hexdigest()[:10])
PGPORT = 25433
APIPORT = 18080

def pg(name):
    found=shutil.which(name)
    if found:return found
    for folder in ['/opt/homebrew/opt/postgresql@16/bin','/usr/local/opt/postgresql@16/bin']:
        path=Path(folder)/name
        if path.exists():return str(path)
    raise RuntimeError('PostgreSQL 16 실행 도구를 찾지 못했습니다.')

def settings():
    LOCAL.mkdir(parents=True,exist_ok=True)
    if not CONFIG.exists():
        value={k:secrets.token_hex(32) for k in ['admin_password','owner_password','app_password','worker_password','student_one_token','student_two_token','admin_token','worker_token']}
        value['credential_key']=base64.b64encode(secrets.token_bytes(32)).decode()
        CONFIG.write_text(json.dumps(value,indent=2));CONFIG.chmod(0o600)
    value=json.loads(CONFIG.read_text())
    if 'demo_jwt_key' not in value:
        value['demo_jwt_key']=base64.b64encode(secrets.token_bytes(32)).decode()
        CONFIG.write_text(json.dumps(value,indent=2));CONFIG.chmod(0o600)
    return value

def sql(query,user='capdi_local_admin',database='postgres',password=None):
    cfg=settings()
    env=dict(os.environ,PGPASSWORD=password or cfg['admin_password'])
    result=subprocess.run([pg('psql'),'-X','-h','127.0.0.1','-p',str(PGPORT),'-U',user,'-d',database,'-v','ON_ERROR_STOP=1','-At'],input=query,text=True,capture_output=True,env=env)
    if result.returncode:raise RuntimeError(result.stderr.strip())
    return result.stdout.strip()

def setup():
    cfg=settings();SOCKET.mkdir(exist_ok=True,mode=0o700)
    if not (PGDATA/'PG_VERSION').exists():
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1',PGPORT))==0:raise RuntimeError('25433 포트가 이미 사용 중입니다. 기존 서버를 변경하지 않았습니다.')
        pw=LOCAL/'init-password';pw.write_text(cfg['admin_password']);pw.chmod(0o600)
        try:
            subprocess.run([pg('initdb'),'-D',str(PGDATA),'--username=capdi_local_admin','--auth-local=scram-sha-256','--auth-host=scram-sha-256','--encoding=UTF8','--no-locale','--pwfile='+str(pw)],check=True,stdout=subprocess.DEVNULL)
        finally:pw.unlink(missing_ok=True)
    running=subprocess.run([pg('pg_ctl'),'-D',str(PGDATA),'status'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
    if not running:
        subprocess.run([pg('pg_ctl'),'-D',str(PGDATA),'-l',str(LOCAL/'postgres.log'),'-o',f'-h 127.0.0.1 -p {PGPORT} -k {SOCKET}','-t','300','start'],check=True)
    for attempt in range(300):
        ready=subprocess.run([pg('pg_isready'),'-h','127.0.0.1','-p',str(PGPORT)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
        if ready:break
        if attempt==0:print('기존 DB의 시작·복구 완료를 기다립니다. 데이터는 유지합니다.',flush=True)
        time.sleep(1)
    else:raise RuntimeError('DB 시작·복구 시간이 초과됐습니다. .local/postgres.log를 확인하세요.')
    for role,key in [('capdi_owner','owner_password'),('capdi_app','app_password'),('capdi_worker','worker_password')]:
        if sql(f"SELECT count(*) FROM pg_roles WHERE rolname='{role}';")=='0':
            sql(f"CREATE ROLE {role} LOGIN PASSWORD '{cfg[key]}';")
    for database in ['capdi_dev','capdi_test','capdi_demo']:
        if sql(f"SELECT count(*) FROM pg_database WHERE datname='{database}';")=='0':sql(f'CREATE DATABASE {database} OWNER capdi_owner;')
        sql(f'REVOKE CONNECT ON DATABASE {database} FROM PUBLIC; GRANT CONNECT ON DATABASE {database} TO capdi_owner,capdi_app,capdi_worker;')
        sql('''REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO capdi_app,capdi_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE capdi_owner IN SCHEMA public GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO capdi_app,capdi_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE capdi_owner IN SCHEMA public GRANT USAGE,SELECT ON SEQUENCES TO capdi_app,capdi_worker;
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO capdi_app,capdi_worker;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO capdi_app,capdi_worker;''',database=database)
        sql('''DO $$ BEGIN IF to_regclass('public.accounts') IS NOT NULL THEN
REVOKE ALL ON accounts,roles,role_accounts,board_users,auth_session,auth_login_throttle FROM capdi_worker;
REVOKE ALL ON SEQUENCE accounts_account_id_seq,roles_role_id_seq,board_users_board_user_id_seq FROM capdi_worker;
END IF; END $$;''',database=database)
    print('분리된 DB 준비 완료: 127.0.0.1:25433 / capdi_dev, capdi_test, capdi_demo')

def environment(database='capdi_dev'):
    cfg=settings();env=dict(os.environ)
    env.update(DB_URL=f'jdbc:postgresql://127.0.0.1:{PGPORT}/{database}',DB_USER='capdi_app',DB_PASSWORD=cfg['app_password'],
        DB_MIGRATION_USER='capdi_owner',DB_MIGRATION_PASSWORD=cfg['owner_password'],DEV_AUTH_ENABLED='true',DEV_SEED_ENABLED='true',
        DEV_STUDENT_ONE_TOKEN=cfg['student_one_token'],DEV_STUDENT_TWO_TOKEN=cfg['student_two_token'],DEV_ADMIN_TOKEN=cfg['admin_token'],
        WORKER_TOKEN=cfg['worker_token'],CREDENTIAL_KEY=cfg['credential_key'],API_PORT=str(APIPORT),API_BIND_ADDRESS=os.environ.get('API_BIND_ADDRESS','127.0.0.1'))
    env.update(DEMO_JWT_KEY=cfg['demo_jwt_key'],DEMO_AUTH_ENABLED='false',DEMO_SEED_ENABLED='false',DEMO_WORKER_ENABLED='false')
    if sys.platform=='darwin':
        result=subprocess.run(['/usr/libexec/java_home','-v','21'],text=True,capture_output=True)
        if result.returncode==0:env['JAVA_HOME']=result.stdout.strip()
    return env

def build(test=False):
    args=['mvn','-B','-ntp','-Dmaven.repo.local=.local/maven']
    args+=['test'] if test else ['-DskipTests','clean','package']
    subprocess.run(args,cwd=ROOT,env=environment('capdi_test' if test else 'capdi_dev'),check=True)

def apply_runtime_profile(env,path=None):
    profile_path=Path(path) if path is not None else RUNTIME_PROFILE
    if not profile_path.exists():return env
    profile=json.loads(profile_path.read_text())
    if not {'mode','realRentalMemberIds'}<=set(profile) or set(profile)-{'mode','realRentalMemberIds','reservationOpenServerIds','immediateReservation','testAuthNoExpiry'} or profile['mode']!='REAL_TEST':raise RuntimeError('지원하지 않는 실행 프로필입니다.')
    ids=profile['realRentalMemberIds']
    if not isinstance(ids,list) or not ids or any(type(value) is not int or value<=0 for value in ids):raise RuntimeError('실장비 시험 회원 ID를 확인하세요.')
    env.update(REAL_TEST_ENABLED='true',DEMO_AUTH_ENABLED='true',DEMO_SEED_ENABLED='false',DEMO_WORKER_ENABLED='false',DEMO_RUNNER_ENABLED='false',DEV_AUTH_ENABLED='false',DEV_SEED_ENABLED='false',REAL_RENTAL_MEMBER_IDS=','.join(map(str,ids)))
    auth_no_expiry=profile.get('testAuthNoExpiry',False)
    if type(auth_no_expiry) is not bool:raise RuntimeError('testAuthNoExpiry는 true 또는 false여야 합니다.')
    env['TEST_AUTH_NO_EXPIRY']=str(auth_no_expiry).lower()
    open_ids=profile.get('reservationOpenServerIds',[])
    if not isinstance(open_ids,list) or any(type(value) is not int or value<=0 for value in open_ids):raise RuntimeError('예약 접수 허용 장비 ID를 확인하세요.')
    env['RESERVATION_OPEN_SERVER_IDS']=','.join(map(str,open_ids))
    filming=profile.get('immediateReservation')
    env.update(IMMEDIATE_RESERVATION_UNTIL='',IMMEDIATE_RESERVATION_MEMBER_ID='0',IMMEDIATE_RESERVATION_MEMBER_IDS='',IMMEDIATE_RESERVATION_SERVER_ID='0',IMMEDIATE_RESERVATION_NO_EXPIRY='false')
    if filming is not None:
        from datetime import datetime
        if not isinstance(filming,dict) or 'serverId' not in filming or set(filming)-{'memberId','memberIds','serverId','until','noExpiry'} or type(filming['serverId']) is not int or filming['serverId']<=0 or ('memberId' in filming)==('memberIds' in filming):raise RuntimeError('즉시 예약의 회원·장비 설정을 확인하세요.')
        members=filming.get('memberIds',[filming.get('memberId')])
        if not isinstance(members,list) or not members or any(type(value) is not int or value<=0 for value in members):raise RuntimeError('즉시 대여 회원 ID 목록을 확인하세요.')
        no_expiry=filming.get('noExpiry',False)
        if type(no_expiry) is not bool:raise RuntimeError('noExpiry는 true 또는 false여야 합니다.')
        if not no_expiry:
            if not isinstance(filming.get('until'),str):raise RuntimeError('즉시 예약 만료 시각 또는 noExpiry=true가 필요합니다.')
            until=datetime.fromisoformat(filming['until'].replace('Z','+00:00'))
            if until.tzinfo is None:raise RuntimeError('촬영용 즉시 예약 만료 시각에 시간대가 필요합니다.')
            env['IMMEDIATE_RESERVATION_UNTIL']=until.isoformat()
        env.update(IMMEDIATE_RESERVATION_NO_EXPIRY=str(no_expiry).lower(),IMMEDIATE_RESERVATION_MEMBER_ID=str(filming.get('memberId',0)),IMMEDIATE_RESERVATION_MEMBER_IDS=','.join(map(str,members)),IMMEDIATE_RESERVATION_SERVER_ID=str(filming['serverId']))
    return env

def start(demo=False):
    setup();pidfile=LOCAL/('demo-api.pid' if demo else 'api.pid');port=18082 if demo else APIPORT
    if pidfile.exists():
        pid=int(pidfile.read_text())
        if own_api(pid):print('API가 이미 실행 중입니다.');return
        pidfile.unlink()
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',port))==0:raise RuntimeError(f'{port} 포트가 이미 사용 중입니다. 기존 프로세스를 변경하지 않았습니다.')
    build();env=environment('capdi_demo' if demo else 'capdi_dev')
    if demo:env.update(API_PORT=str(port),DEV_AUTH_ENABLED='false',DEV_SEED_ENABLED='false',DEMO_AUTH_ENABLED='true',DEMO_SEED_ENABLED=os.environ.get('DEMO_SEED_ENABLED','true'),DEMO_WORKER_ENABLED=os.environ.get('DEMO_WORKER_ENABLED','true'))
    if demo:apply_runtime_profile(env)
    java=str(Path(env['JAVA_HOME'])/'bin/java') if env.get('JAVA_HOME') else shutil.which('java')
    with (LOCAL/('demo-api.log' if demo else 'api.log')).open('ab') as log:
        process=subprocess.Popen([java,'-jar',str(ROOT/'target/server-allday-backend-0.1.0.jar')],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    pidfile.write_text(str(process.pid))
    for _ in range(160):
        if process.poll() is not None:raise RuntimeError('API 실행 실패. .local/api.log를 확인하세요.')
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/health',timeout=1) as response:
                if response.status==200:
                    if demo and env.get('DEMO_SEED_ENABLED')=='true' and int(sql("SELECT count(*) FROM accounts a JOIN board_users b USING(account_id) JOIN external_subject_binding e USING(member_id) WHERE e.issuer='server-allday-demo'",database='capdi_demo'))<7:
                        time.sleep(.25);continue
                    # Flyway history is read-only to runtime identities.
                    sql('REVOKE INSERT,UPDATE,DELETE ON flyway_schema_history FROM capdi_app,capdi_worker;',database='capdi_demo' if demo else 'capdi_dev')
                    print(f'API 실행 완료: http://127.0.0.1:{port}');return
        except Exception:time.sleep(.25)
    raise RuntimeError('API 기동 시간 초과. .local/api.log를 확인하세요.')

def connect_start():
    # The Windows worker owns jobs; this command keeps copy/paste to one line.
    os.environ.update(REAL_TEST_ENABLED='true',DEMO_SEED_ENABLED='false',DEMO_WORKER_ENABLED='false',DEMO_RUNNER_ENABLED='false')
    os.environ.setdefault('CORS_ORIGIN',','.join(f'http://{host}:{port}' for port in [3000,3001,5173] for host in ['localhost','127.0.0.1']))
    from urllib.parse import urlsplit
    for value in os.environ['CORS_ORIGIN'].split(','):
        origin=urlsplit(value.strip())
        if origin.scheme not in ['http','https'] or not origin.netloc or origin.username or origin.password or origin.path or origin.query or origin.fragment or '\\' in value:
            raise RuntimeError('CORS_ORIGIN은 http://localhost:3000 같은 주소를 쉼표로 구분하세요. 역슬래시·Markdown 링크는 넣지 않습니다.')
    print('Windows 관리 서버 연결용 백엔드를 시작합니다. 내장 데모 worker는 사용하지 않습니다.',flush=True)
    start(demo=True)

def own_api(pid):
    try:os.kill(pid,0)
    except ProcessLookupError:return False
    command=subprocess.run(['ps','-p',str(pid),'-o','args='],text=True,capture_output=True)
    return str(ROOT/'target/server-allday-backend-0.1.0.jar') in command.stdout

def stop(demo=False):
    pidfile=LOCAL/('demo-api.pid' if demo else 'api.pid')
    if pidfile.exists():
        pid=int(pidfile.read_text())
        if own_api(pid):
            os.kill(pid,signal.SIGTERM)
            for _ in range(40):
                if not own_api(pid):break
                time.sleep(.1)
        pidfile.unlink()
    if not demo and (LOCAL/'demo-api.pid').exists():
        print('기존 개발 API만 중지했습니다. 데모 실행 중이므로 공용 로컬 DB는 유지합니다.');return
    if not demo and (PGDATA/'PG_VERSION').exists():
        subprocess.run([pg('pg_ctl'),'-D',str(PGDATA),'-m','fast','stop'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    print('데모 API를 중지했습니다. 데이터는 유지됩니다.' if demo else '이 프로젝트의 API·DB를 중지했습니다. 데이터는 유지됩니다.')

def backup():
    cfg=settings();destination=LOCAL/'backups';destination.mkdir(exist_ok=True)
    output=destination/(time.strftime('capdi-%Y%m%d-%H%M%S')+'.dump')
    subprocess.run([pg('pg_dump'),'-h','127.0.0.1','-p',str(PGPORT),'-U','capdi_owner','-d','capdi_dev','-Fc','-f',str(output)],env=dict(os.environ,PGPASSWORD=cfg['owner_password']),check=True)
    output.chmod(0o600);print('백업 생성:',output.relative_to(ROOT))

def restore_check():
    cfg=settings();destination=LOCAL/'backups';destination.mkdir(exist_ok=True)
    output=destination/'restore-check.dump'
    env=dict(os.environ,PGPASSWORD=cfg['owner_password'])
    subprocess.run([pg('pg_dump'),'-h','127.0.0.1','-p',str(PGPORT),'-U','capdi_owner','-d','capdi_dev','-Fc','-f',str(output)],env=env,check=True)
    output.chmod(0o600)
    name='capdi_restore_'+secrets.token_hex(4);sql(f'CREATE DATABASE {name} OWNER capdi_owner;')
    try:
        subprocess.run([pg('pg_restore'),'-h','127.0.0.1','-p',str(PGPORT),'-U','capdi_owner','-d',name,'--no-owner','--no-acl','--exit-on-error',str(output)],env=env,check=True)
        tables=sql("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename;",database='capdi_dev').splitlines()
        for table in tables:
            if not table.replace('_','').isalnum():raise RuntimeError('예상하지 못한 테이블 이름입니다.')
            query=f"SELECT count(*)::text || ':' || md5(coalesce(string_agg(to_jsonb(t)::text, E'\\n' ORDER BY to_jsonb(t)::text),'')) FROM \"{table}\" t;"
            expected=sql(query,database='capdi_dev');actual=sql(query,database=name)
            assert expected==actual,table
        assert sql("SELECT count(*) FROM pg_constraint WHERE conname='slot_no_overlap';",database=name)=='1'
        for query in [
            "SELECT jsonb_agg(to_jsonb(s) ORDER BY sequencename)::text FROM (SELECT sequencename,start_value,min_value,max_value,increment_by,cycle,cache_size,last_value FROM pg_sequences WHERE schemaname='public')s;",
            "SELECT md5(string_agg(conname||':'||contype::text||':'||conrelid::regclass::text||':'||pg_get_constraintdef(c.oid), E'\\n' ORDER BY conrelid::regclass::text,conname)) FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace WHERE n.nspname='public';",
            "SELECT md5(string_agg(indexdef,E'\\n' ORDER BY indexname)) FROM pg_indexes WHERE schemaname='public';"
        ]:
            assert sql(query,database='capdi_dev')==sql(query,database=name),'복원 구조·sequence 불일치'

        print(f'새 DB 복원 검증 통과: {len(tables)}개 표의 기록 수·내용 해시·Flyway·전체 제약·인덱스·sequence 일치')
    finally:sql(f'DROP DATABASE {name};')

def docker_env():
    cfg=settings()
    values={'POSTGRES_ADMIN_PASSWORD':cfg['admin_password'],'DB_MIGRATION_PASSWORD':cfg['owner_password'],
        'DB_PASSWORD':cfg['app_password'],'DB_WORKER_PASSWORD':cfg['worker_password'],
        'DEV_STUDENT_ONE_TOKEN':cfg['student_one_token'],'DEV_STUDENT_TWO_TOKEN':cfg['student_two_token'],
        'DEV_ADMIN_TOKEN':cfg['admin_token'],'WORKER_TOKEN':cfg['worker_token'],'CREDENTIAL_KEY':cfg['credential_key']}
    path=ROOT/'.env'
    if path.exists():raise RuntimeError('.env가 이미 존재하므로 덮어쓰지 않았습니다.')
    path.write_text(''.join(f'{key}={value}\n' for key,value in values.items()));path.chmod(0o600)
    print('Docker 개발 설정을 .env에 저장했습니다. 비밀값은 출력하지 않았습니다.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['setup','start','stop','demo-start','connect-start','demo-stop','status','test','backup','restore-check','docker-env'])
    command=parser.parse_args().command
    if command=='setup':setup()
    elif command=='start':start()
    elif command=='stop':stop()
    elif command=='demo-start':start(demo=True)
    elif command=='connect-start':connect_start()
    elif command=='demo-stop':stop(demo=True)
    elif command=='test':setup();build(test=True)
    elif command=='backup':backup()
    elif command=='restore-check':restore_check()
    elif command=='docker-env':docker_env()
    else:
        print('설정 파일:',CONFIG.exists());print('DB 저장소:',PGDATA.exists())
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{APIPORT}/health',timeout=2) as response:print('API:',response.status)
        except Exception:print('API: 중지 또는 접근 불가')
        try:
            with urllib.request.urlopen('http://127.0.0.1:18082/health',timeout=2) as response:print('데모 API:',response.status)
        except Exception:print('데모 API: 중지 또는 접근 불가')
if __name__=='__main__':
    try:main()
    except (RuntimeError,subprocess.CalledProcessError,AssertionError) as error:
        print(str(error),file=sys.stderr);sys.exit(1)
