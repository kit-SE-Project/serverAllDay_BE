#!/usr/bin/env python3
"""Run a visible local API demo. Does not contact Proxmox or disclose secrets."""
from pathlib import Path
import datetime, json, secrets, urllib.error, urllib.request
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
cfg=json.loads((ROOT/'.local/development.json').read_text())
BASE='http://127.0.0.1:18080'

def call(method,path,data=None,key=None,token=None):
    headers={'Authorization':'Bearer '+(token or cfg['student_one_token']),'Content-Type':'application/json'}
    if key:headers['Idempotency-Key']=key
    request=urllib.request.Request(BASE+path,data=None if data is None else json.dumps(data).encode(),headers=headers,method=method)
    try:
        with urllib.request.urlopen(request,timeout=10) as response:return response.status,json.load(response)
    except urllib.error.HTTPError as error:return error.code,json.load(error)

status,servers=call('GET','/api/v1/servers')
assert status==200
server=next(row for row in servers if row['nodeName']=='demo-node-1')
day=datetime.datetime.now(ZoneInfo('Asia/Seoul')).date()+datetime.timedelta(days=2)
start=datetime.datetime.combine(day,datetime.time(8),ZoneInfo('Asia/Seoul'))
end=datetime.datetime.combine(day,datetime.time(15),ZoneInfo('Asia/Seoul'))
input={'serverId':server['id'],'purpose':'로컬 API 동작 확인 — 실장비 사용 없음','slots':[{'startAt':start.isoformat(),'endAt':end.isoformat()}]}
status,preview=call('POST','/api/v1/rental-previews',input)
assert status==200 and preview['canReserve']
key='demo-'+secrets.token_hex(8)
status,created=call('POST','/api/v1/rentals',input,key)
assert status==201,created
status,replayed=call('POST','/api/v1/rentals',input,key)
assert status==201 and replayed['id']==created['id']
status,conflict=call('POST','/api/v1/rentals',input,'conflict-'+secrets.token_hex(8),cfg['student_two_token'])
assert status==409,conflict
status,denied=call('GET',f"/api/v1/rentals/{created['id']}",token=cfg['student_two_token'])
assert status==403
status,cancelled=call('POST',f"/api/v1/rentals/{created['id']}/cancel",{'expectedVersion':created['version'],'reason':'로컬 확인 종료'},'cancel-'+secrets.token_hex(8))
assert status==200 and cancelled['status']=='CANCELLED'
print('PASS: 목록 → 미리보기 → 신청 → 동일 요청 재전송 → 경쟁 예약 409 → 타인 조회 403 → 취소')
print('개발 DB의 확인용 계약 ID:',created['id'],'/ 상태:',cancelled['status'])
