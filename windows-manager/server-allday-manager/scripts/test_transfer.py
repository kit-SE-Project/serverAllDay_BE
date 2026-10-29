#!/usr/bin/env python3
"""Run the unpacked manager against an isolated fake backend; no physical equipment."""
import argparse,hashlib,json,os,secrets,signal,socket,subprocess,sys,tempfile,threading,time,urllib.request,urllib.error,zipfile
from datetime import datetime,timezone
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[1]

def main(archive_path):
    token=secrets.token_hex(32);checks=[]
    def check(name,condition):
        if not condition:raise AssertionError(name)
        checks.append({'name':name,'status':'PASSED'})
    class Backend(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            accepted=self.headers.get('Authorization')=='Bearer '+token
            known=self.path in ['/api/internal/inventory','/api/internal/jobs','/api/internal/health-targets']
            data=b'[]' if accepted and known else b'{"code":"UNAUTHENTICATED"}'
            self.send_response(200 if accepted and known else 401);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    backend=ThreadingHTTPServer(('127.0.0.1',0),Backend)
    threading.Thread(target=backend.serve_forever,daemon=True).start()
    process=None
    try:
        with tempfile.TemporaryDirectory(prefix='allday transfer ') as temporary:
            folder=Path(temporary)
            with zipfile.ZipFile(archive_path) as archive:archive.extractall(folder)
            project=folder/'server-allday-manager'
            check('관리 서버만 압축 해제, 인접 백엔드 코드 없음',project.exists() and not (folder/'server-allday-backend').exists())
            connection=folder/'private-connection.json';connection.write_text(json.dumps({'backend_url':f'http://127.0.0.1:{backend.server_port}','worker_token':token}));connection.chmod(0o600)
            def command(*args):return subprocess.run([sys.executable,'scripts/local.py',*args],cwd=project,capture_output=True,text=True,timeout=20)
            result=command('setup','--connection-file',str(connection));check('별도 연결 파일로 처음 설정',result.returncode==0)
            config=project/'.local/config.json';cfg=json.loads(config.read_text())
            with socket.socket() as probe:probe.bind(('127.0.0.1',0));cfg['port']=probe.getsockname()[1]
            config.write_text(json.dumps(cfg));result=command('check-config')
            check('check-config는 작업 DB를 만들거나 장비를 실행하지 않음',result.returncode==0 and not (project/'.local/state.sqlite3').exists())
            runtime_hashes={str(p.relative_to(project)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [*sorted((project/'manager').glob('*.py')),project/'scripts/local.py']}
            def start():
                with (folder/'console.log').open('ab') as log:
                    options={'start_new_session':True} if os.name!='nt' else {'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP}
                    return subprocess.Popen([sys.executable,'scripts/local.py','run'],cwd=project,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,**options)
            def wait_health():
                until=time.monotonic()+15
                while time.monotonic()<until:
                    if process.poll() is not None:raise AssertionError('foreground process exited')
                    try:
                        with urllib.request.urlopen(f'http://127.0.0.1:{cfg["port"]}/health',timeout=1) as response:health=json.load(response)
                        if health['backend']=='CONNECTED':return health
                    except (OSError,urllib.error.URLError):pass
                    time.sleep(.1)
                raise AssertionError('backend connection timeout')
            process=start();health=wait_health();check('run 터미널 프로세스와 모의 백엔드 연결',health['mode']=='DEMO')
            check('별도 터미널 status',command('status').returncode==0)
            check('별도 터미널 stop',command('stop').returncode==0);process.wait(timeout=10)
            check('run 정상 종료와 작업 기록 유지',process.returncode==0 and (project/'.local/state.sqlite3').exists())
            process=start();wait_health()
            check('옮긴 폴더에서 재실행',True)
            if os.name!='nt':
                os.killpg(process.pid,signal.SIGINT);process.wait(timeout=10)
                check('현재 터미널 Ctrl+C 종료',process.returncode==0)
            else:
                check('재실행 후 stop',command('stop').returncode==0);process.wait(timeout=10)
            process=None
            destination=ROOT/'docs/transfer-smoke.json'
            destination.write_text(json.dumps({'executedAt':datetime.now(timezone.utc).isoformat(),'environment':'macOS / temporary extracted ZIP / fake backend','privateDataIncluded':False,'windowsExecutionVerified':False,'realHardwareVerified':False,'runtimeHashes':runtime_hashes,'checks':checks},ensure_ascii=False,indent=2)+'\n')
            print('전달 ZIP 단독 실행 검사:',len(checks),'개 통과. 실제 Windows·Proxmox는 미검증.')
    finally:
        if process is not None and process.poll() is None:
            if os.name!='nt':os.killpg(process.pid,signal.SIGTERM)
            else:process.terminate()
            process.wait(timeout=10)
        backend.shutdown();backend.server_close()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('archive');main(parser.parse_args().archive)
