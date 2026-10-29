#!/usr/bin/env python3
"""Presentation DB reset and actual HTTP smoke. Never prints login tokens or secrets."""
import argparse, json, secrets, subprocess, time, urllib.request, urllib.error, urllib.parse
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import local

BASE='http://127.0.0.1:18082'

def call(method,path,token=None,body=None,form=False,key=None,origin=None):
    headers={}
    if token:headers['Authorization']='Bearer '+token
    if key:headers['Idempotency-Key']=key
    if origin:headers['Origin']=origin
    data=None
    if body is not None:
        headers['Content-Type']='application/x-www-form-urlencoded' if form else 'application/json'
        data=(urllib.parse.urlencode(body) if form else json.dumps(body)).encode()
    request=urllib.request.Request(BASE+path,data=data,headers=headers,method=method)
    try:response=urllib.request.urlopen(request,timeout=10)
    except urllib.error.HTTPError as error:response=error
    raw=response.read().decode();value=json.loads(raw) if raw.startswith(('{','[')) else raw
    return response.status,value,dict(response.headers)

def smoke():
    results=[]
    def check(name,condition):
        if not condition:raise AssertionError(name)
        results.append({'name':name,'status':'PASSED'})
    def login(user):
        status,pair,_=call('POST','/formLogin',body={'username':user,'password':'Demo1234!','largeLogin':'false'},form=True)
        check('폼 로그인 '+user,status==200);return pair
    student=login('junseok@demo.local');admin=login('admin@demo.local');other=login('student2@demo.local');guest=login('guest@demo.local')
    status,profile,_=call('GET','/mypage',student['accessToken']);check('복수 역할·별도 회원 매핑',status==200 and profile['memberId']!=profile['accountId'] and profile['rentalEligible'])
    status,_,headers=call('GET','/mypage',origin='http://localhost:3000');check('브라우저에서 읽을 수 있는 401',status==401 and headers.get('Access-Control-Allow-Origin')=='http://localhost:3000')
    status,_,_=call('GET','/api/v1/admin/servers',student['accessToken']);check('일반 회원 관리자 접근 차단',status==403)
    status,_,_=call('GET','/api/v1/admin/servers',admin['accessToken']);check('관리자 장비 조회',status==200)
    status,scenario,_=call('GET','/api/v1/demo/scenarios',student['accessToken']);check('발표 데이터 및 SIMULATED 표시',status==200 and scenario['hardwareIntegration']=='SIMULATED' and len(scenario['servers'])==8)
    # Retry only this script's previous unfinished smoke records; preserve presentation data.
    for previous in scenario['rentals']:
        if previous['purpose']=='발표 데모 실제 HTTP 검증' and previous['status'] not in ['RETURNED','CANCELLED']:
            for _ in range(80):
                _,detail,_=call('GET',f"/api/v1/rentals/{previous['id']}",student['accessToken'])
                if detail['status'] in ['RETURNED','CANCELLED']:break
                if detail['status']!='RETURNING':call('POST',f"/api/v1/rentals/{previous['id']}/return",student['accessToken'],{'expectedVersion':detail['version']},key=secrets.token_hex(16))
                time.sleep(.5)
    start=datetime.now(ZoneInfo('Asia/Seoul'))+timedelta(seconds=10);end=start+timedelta(minutes=10)
    body=None
    for candidate in scenario['servers']:
        proposed={'serverId':candidate['id'],'purpose':'발표 데모 실제 HTTP 검증','slots':[{'startAt':start.isoformat(),'endAt':end.isoformat()}]}
        preview_status,preview,_=call('POST','/api/v1/rental-previews',student['accessToken'],proposed)
        if preview_status==200 and preview['canReserve']:body=proposed;break
    if body is None:raise AssertionError('전환 준비 시간 정책을 만족하는 빈 데모 서버가 없습니다.')
    status,_,_=call('POST','/api/v1/rentals',guest['accessToken'],body,key=secrets.token_hex(16));check('미인증 회원 예약 차단',status==403)
    status,preview,_=call('POST','/api/v1/rental-previews',student['accessToken'],body);check('미리보기',status==200 and preview['canReserve'])
    idem=secrets.token_hex(16);status,created,_=call('POST','/api/v1/rentals',student['accessToken'],body,key=idem);check('실제 DB 예약 생성',status==201)
    rental=created['id'];status,replayed,_=call('POST','/api/v1/rentals',student['accessToken'],body,key=idem);check('동일 요청 재전송',status==201 and replayed['id']==rental)
    status,_,_=call('POST','/api/v1/rentals',other['accessToken'],body,key=secrets.token_hex(16));check('경쟁 예약 충돌',status==409)
    status,_,_=call('GET',f'/api/v1/rentals/{rental}',other['accessToken']);check('타인 예약 조회 차단',status==403)
    def wait_status(expected):
        for _ in range(80):
            status,detail,_=call('GET',f'/api/v1/rentals/{rental}',student['accessToken'])
            if status==200 and detail['status']==expected:return detail
            time.sleep(.5)
        raise AssertionError('상태 전환 '+expected)
    active=wait_status('ACTIVE');check('연결된 데모 worker를 통한 ACTIVE 전환',True)
    status,connection,_=call('GET',f'/api/v1/rentals/{rental}/connection',student['accessToken']);check('시뮬레이션 접속 정보',status==200 and connection['available'] and connection['host']=='demo-vm.invalid')
    status,credential,_=call('GET',f'/api/v1/rentals/{rental}/credential',student['accessToken']);check('적용된 VM 암호 조회',status==200 and len(credential['password'])==13)
    status,_,_=call('GET',f'/api/v1/rentals/{rental}/credential',admin['accessToken']);check('관리자도 타인 암호 조회 차단',status==403)
    status,_,_=call('POST',f'/api/v1/rentals/{rental}/credential-resets',student['accessToken'],{'expectedVersion':active['version']},key=secrets.token_hex(16));check('암호 재설정 접수',status==202)
    for _ in range(40):
        status,new,_=call('GET',f'/api/v1/rentals/{rental}/credential',student['accessToken'])
        if status==200 and new['credentialVersion']>credential['credentialVersion']:break
        time.sleep(.5)
    check('새 암호 적용·조회',status==200 and new['credentialVersion']>credential['credentialVersion'] and new['password']!=credential['password'])
    detail=wait_status('ACTIVE');status,_,_=call('POST',f'/api/v1/rentals/{rental}/return',student['accessToken'],{'expectedVersion':detail['version']},key=secrets.token_hex(16));check('반납 접수',status==202)
    wait_status('RETURNED');status,verify,_=call('GET',f'/api/v1/rentals/{rental}/return-verifications',student['accessToken']);check('5항목 시뮬레이션 반납 검증',status==200 and len(verify[0]['items'])==5 and all(i['passed'] and i['evidence']['simulation'] for i in verify[0]['items']))
    status,_,_=call('GET',f'/api/v1/rentals/{rental}/credential',student['accessToken']);check('반납 후 암호 조회 차단',status==403)
    status,_,_=call('GET','/api/internal/jobs',student['accessToken']);check('사용자 JWT로 worker 접근 차단',status==401)
    status,_,_=call('GET','/mypage',student['refreshToken']);check('refresh의 access 대용 사용 차단',status==401)
    status,next_pair,_=call('POST','/refresh',body={'refreshToken':student['refreshToken']});check('토큰 갱신',status==200)
    status,_,_=call('POST','/refresh',body={'refreshToken':student['refreshToken']});check('이전 refresh 재사용 차단',status==401)
    status,_,_=call('POST','/logoutProc',next_pair['accessToken'],{'refreshToken':next_pair['refreshToken']});check('로그아웃',status==200)
    status,_,_=call('GET','/mypage',next_pair['accessToken']);check('로그아웃 후 access 차단',status==401)
    destination=local.ROOT/'docs/evidence/presentation-demo.json'
    destination.write_text(json.dumps({'executedAt':datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),'database':'real PostgreSQL / capdi_demo','authentication':'real BCrypt / signed JWT / database roles and sessions','equipment':'SIMULATED; no SSH or Proxmox execution','rawSecretsIncluded':False,'checks':results},ensure_ascii=False,indent=2)+'\n')
    print('발표 데모 실제 HTTP 검증 통과:',len(results),'개. VM 결과는 SIMULATED.')

def schema():
    output=local.ROOT/'docs/demo-schema.sql';cfg=local.settings()
    import os
    subprocess.run([local.pg('pg_dump'),'-h','127.0.0.1','-p',str(local.PGPORT),'-U','capdi_owner','-d','capdi_demo','--schema-only','--no-owner','--no-acl','-f',str(output)],env=dict(os.environ,PGPASSWORD=cfg['owner_password']),check=True)
    print('발표 DB 구조 SQL 생성 완료. 회원 데이터·비밀값 제외.')

def reset():
    local.stop(demo=True);local.setup()
    if local.sql('SELECT current_database()',database='capdi_demo')!='capdi_demo':raise RuntimeError('분리된 데모 DB가 아닙니다.')
    local.sql('TRUNCATE category,external_subject_binding,accounts,roles,auth_login_throttle RESTART IDENTITY CASCADE',database='capdi_demo')
    print('capdi_demo의 발표 연습 데이터만 초기화했습니다. demo-start로 새 시간 기준 데이터를 생성하세요.')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['smoke','schema','reset']);parser.add_argument('--confirm-demo-data',action='store_true');args=parser.parse_args()
    if args.command=='reset':
        if not args.confirm_demo_data:parser.error('발표 연습 기록 삭제를 확인하려면 --confirm-demo-data를 지정하세요.')
        reset()
    elif args.command=='schema':schema()
    else:smoke()
