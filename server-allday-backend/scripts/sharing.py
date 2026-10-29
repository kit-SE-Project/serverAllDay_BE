#!/usr/bin/env python3
"""Manage only this project's ngrok tunnel. Existing global account settings stay unchanged."""
import argparse,json,os,signal,ssl,subprocess,time,urllib.request
from pathlib import Path
import local
PID=local.LOCAL/'ngrok.pid'
def tls():
    ca=ssl.get_default_verify_paths().cafile
    if not ca:
        ca=next((p for p in ['/etc/ssl/cert.pem','/opt/homebrew/etc/openssl@3/cert.pem'] if Path(p).exists()),None)
    return ssl.create_default_context(cafile=ca)

def tunnel():
    for port in range(4040,4045):
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/tunnels',timeout=1) as r:data=json.load(r)
            for t in data.get('tunnels',[]):
                if t.get('public_url','').startswith('https://') and t.get('config',{}).get('addr') in ['http://127.0.0.1:18082','http://localhost:18082','localhost:18082','18082']:
                    return t['public_url']
        except Exception:pass
    return None

def own(pid):
    try:os.kill(pid,0)
    except ProcessLookupError:return False
    result=subprocess.run(['ps','-p',str(pid),'-o','args='],capture_output=True,text=True)
    return 'ngrok http http://127.0.0.1:18082' in result.stdout

def start():
    with urllib.request.urlopen('http://127.0.0.1:18082/health',timeout=3) as r:assert r.status==200,'데모 API를 먼저 실행하세요.'
    existing=tunnel()
    if existing:
        if not PID.exists() or not own(int(PID.read_text())):raise RuntimeError('다른 도구의 터널이 18082를 사용하고 있습니다. 검사 기록 설정을 확인한 뒤 별도로 정리하세요.')
        remember(existing);print('공개 API:',existing);return
    local.LOCAL.mkdir(exist_ok=True)
    log=local.LOCAL/'ngrok.log';log.touch(mode=0o600,exist_ok=True);log.chmod(0o600)
    with log.open('ab') as output:
        p=subprocess.Popen(['ngrok','http','http://127.0.0.1:18082','--inspect=false','--log=false'],stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
    PID.write_text(str(p.pid))
    for _ in range(120):
        if p.poll() is not None:raise RuntimeError('ngrok 연결 실패. .local/ngrok.log를 확인하세요. 토큰은 채팅에 붙여 넣지 마세요.')
        url=tunnel()
        if url:
            remember(url)
            print('공개 API:',url);return
        time.sleep(.5)
    raise RuntimeError('ngrok 연결 시간 초과. .local/ngrok.log를 확인하세요.')

def remember(url):
    with urllib.request.urlopen(urllib.request.Request(url+'/health',headers={'ngrok-skip-browser-warning':'true'}),timeout=15,context=tls()) as response:
        assert json.load(response)['status']=='UP'
    (local.ROOT/'docs/ngrok-current.json').write_text(json.dumps({'publicBaseUrl':url,'target':'http://127.0.0.1:18082','trafficInspection':False},indent=2)+'\n')

def stop():
    if PID.exists():
        pid=int(PID.read_text())
        if own(pid):os.kill(pid,signal.SIGTERM)
        PID.unlink()
    print('이 프로젝트에서 실행한 ngrok을 중지했습니다.')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['start','stop','status']);args=parser.parse_args()
    if args.command=='start':start()
    elif args.command=='stop':stop()
    else:print('공개 API:',tunnel() or '연결 안 됨')
