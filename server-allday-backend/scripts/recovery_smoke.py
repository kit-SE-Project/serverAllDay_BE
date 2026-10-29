#!/usr/bin/env python3
"""Recoverable, explicit interruption test for this project's local API/DB only."""
import argparse,json,subprocess,time,urllib.request,urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import local

def health():
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{local.APIPORT}/health',timeout=8) as r:return r.status,json.load(r)
    except urllib.error.HTTPError as e:return e.code,json.load(e)
    except (OSError,TimeoutError):return 0,{}

def wait_up():
    until=time.monotonic()+40
    while time.monotonic()<until:
        if health()[0]==200:return
        time.sleep(.25)
    raise RuntimeError('API 복구 시간 초과. .local/api.log를 확인하세요.')

def snapshot():
    return {t:local.sql(f'SELECT count(*) FROM {t};',database='capdi_dev') for t in ['rental','rental_slot','job','rental_event','vm_credential','idempotency_record','flyway_schema_history']}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--interrupt-local-services',action='store_true',required=True);parser.parse_args()
    pidfile=local.LOCAL/'api.pid'
    if not pidfile.exists() or not local.own_api(int(pidfile.read_text())):raise RuntimeError('이 프로젝트의 API 실행 상태를 먼저 확인하세요.')
    if health()[0]!=200:raise RuntimeError('정상 실행 상태에서만 시험합니다.')
    before=snapshot();started=time.monotonic();down_status=None
    try:
        subprocess.run([local.pg('pg_ctl'),'-D',str(local.PGDATA),'-m','fast','stop'],check=True,stdout=subprocess.DEVNULL)
        down_status,body=health()
        if down_status!=503 or body.get('code')!='DATABASE_UNAVAILABLE':raise RuntimeError('DB 단절 시 503 DATABASE_UNAVAILABLE을 확인하지 못했습니다.')
    finally:
        local.setup();wait_up()
    recovery=round(time.monotonic()-started,3)
    assert snapshot()==before,'DB 재기동 후 기록 수 불일치'
    restarted=time.monotonic();local.stop();local.start();wait_up()
    assert snapshot()==before,'API/DB 재기동 후 기록 수 불일치'
    evidence={'executedAt':datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),'scope':'LOCAL_API_DB_ONLY','databaseDownHttpStatus':down_status,'databaseDownErrorCode':'DATABASE_UNAVAILABLE','databaseInterruptionAndRecoverySeconds':recovery,'apiDatabaseRestartSeconds':round(time.monotonic()-restarted,3),'trackedTableCountsUnchanged':True,'trackedTables':list(before),'finalHealth':health()[1],'realHardwareE2E':False}
    destination=local.ROOT/'docs'/'evidence'/'local-recovery.json';destination.parent.mkdir(parents=True,exist_ok=True);destination.write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n')
    print('로컬 DB 단절 503·복구·API/DB 재기동·기록 보존 시험 통과')
if __name__=='__main__':main()
