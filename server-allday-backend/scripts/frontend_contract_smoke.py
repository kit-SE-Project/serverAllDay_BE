#!/usr/bin/env python3
"""Actual local HTTP checks for frontend contract 0.5; no VM or Proxmox execution."""
import json,secrets
from datetime import datetime,timedelta,timezone
import presentation,local

def main():
    checks=[];examples=[]
    def check(name,condition):
        if not condition:raise AssertionError(name)
        checks.append({'name':name,'status':'PASSED'})
    def call(method,path,token=None,body=None,key=None,origin=None):
        status,value,headers=presentation.call(method,path,token,body,key=key,origin=origin)
        examples.append({'request':{'method':method,'path':path,'body':body},'response':{'status':status,'body':None if status==204 else value,'headers':{k:headers[k] for k in ['Cache-Control','X-Request-Id'] if k in headers}}})
        return status,value,headers
    def login(username):
        status,pair,_=presentation.call('POST','/formLogin',body={'username':username,'password':'Demo1234!','largeLogin':'false'},form=True)
        check('로그인 '+username,status==200);return pair
    student=login('junseok@demo.local');admin=login('admin@demo.local');s=student['accessToken'];a=admin['accessToken']
    status,identity,_=call('GET','/api/v1/me',s);check('/me 기존 memberId/role 및 권한 유지',status==200 and identity['role']=='STUDENT' and identity['memberId']>0)
    nonce=secrets.token_hex(6)
    status,category,_=call('POST','/api/v1/admin/categories',a,{'name':'API 0.5 시험 '+nonce,'description':'자동 검사 전용 가상 분류'},nonce+'-category');check('분류 생성',status==201)
    input={'categoryId':category['id'],'displayName':'프론트 연동 검증 서버','nodeName':'contract-smoke-'+nonce,'cpuModel':'DEMO CPU','memoryGb':64,'gpuModel':'DEMO GPU'}
    status,created,_=call('POST','/api/v1/admin/servers',a,input,nonce+'-create');check('서버 등록',status==201);node=created['id']
    # Fixture only: this synthetic row has no physical node, template or external resources.
    local.sql(f"UPDATE server_node SET inventory_source='DEMO',status='AVAILABLE' WHERE id={int(node)}",database='capdi_demo')
    base=f'/api/v1/admin/servers/{node}'
    edit={'expectedVersion':0,**{k:input[k] for k in ['categoryId','displayName','cpuModel','memoryGb','gpuModel']},'reason':'표시 정보 수정 검증'}
    status,_,_=call('PATCH',base,s,edit);check('학생 수정 거절',status==403)
    status,_,_=call('DELETE',base,s,{'expectedVersion':0,'reason':'검증'},nonce+'-student-delete');check('학생 삭제 거절',status==403)
    edit['displayName']='수정된 표시명';edit['memoryGb']=128
    status,model,_=call('PATCH',base,a,edit);check('관리자 수정과 최신 version',status==200 and model['version']==1 and model['displayName']==edit['displayName'] and model['memoryGb']==128 and model['reservationAllowed'])
    status,_,_=call('PATCH',base,a,edit);check('이전 version 거절',status==409)
    edit.update(expectedVersion=1)
    status,error,_=call('PATCH',base,a,{**edit,'categoryId':999999});check('카테고리 오류 구분',status==422 and error['code']=='INVALID_CATEGORY')
    status,_,_=call('PATCH',base,a,{**edit,'gpuModel':None});check('null GPU 거절',status==422)
    status,_,_=call('PATCH',base,a,{**edit,'memoryGb':1.5});check('메모리 소수 입력 거절',status==422)
    now=datetime.now(timezone.utc);start=now+timedelta(minutes=1);end=start+timedelta(minutes=5)
    reservation={'serverId':node,'purpose':'프론트 수정 삭제 계약 실제 HTTP 검사','slots':[{'startAt':start.isoformat(),'endAt':end.isoformat()}]}
    status,created_rental,_=call('POST','/api/v1/rentals',s,reservation,nonce+'-book');check('진행 대여 fixture 생성',status==201);rental=created_rental['id']
    status,detail,_=call('GET',f'/api/v1/rentals/{rental}',s);snapshot=detail['serverSnapshot'];check('대여 당시 사양 snapshot',status==200 and snapshot['memoryGb']==128 and snapshot['origin']=='RESERVATION')
    status,error,_=call('DELETE',base,a,{'expectedVersion':1,'reason':'운영 종료'},nonce+'-in-use');check('진행 대여 삭제 거절',status==409 and error['code']=='SERVER_IN_USE')
    status,model,_=call('PATCH',base,a,{**edit,'displayName':'대여 중 이름 변경'});check('대여 중 표시명만 수정 허용',status==200 and model['version']==2)
    status,error,_=call('PATCH',base,a,{**edit,'expectedVersion':2,'cpuModel':'다른 CPU'});check('대여 중 사양 수정 거절',status==409 and error['code']=='SERVER_IN_USE')
    status,value,_=call('POST',f'/api/v1/rentals/{rental}/cancel',s,{'expectedVersion':0,'reason':'검사 완료'},nonce+'-cancel');check('자원 없는 시험 대여 취소',status==200 and value['status']=='CANCELLED')
    status,model,_=call('PATCH',base,a,{**edit,'expectedVersion':2,'cpuModel':'변경 후 CPU','gpuModel':'없음'});check('종료 후 사양 수정',status==200 and model['version']==3)
    deletion={'expectedVersion':3,'reason':'가상 시험 서버 운영 종료'}
    status,value,_=call('DELETE',base,a,deletion,nonce+'-delete');check('삭제 성공 204 빈 본문',status==204 and value=='')
    status,_,_=call('DELETE',base,a,deletion,nonce+'-delete');check('같은 삭제 요청 멱등 재시도',status==204)
    status,error,_=call('DELETE',base,a,{**deletion,'expectedVersion':4},nonce+'-delete');check('같은 키 다른 입력 거절',status==422 and error['code']=='IDEMPOTENCY_KEY_REUSED')
    for path in ['/api/v1/servers','/api/v1/admin/servers']:
        status,servers,_=call('GET',path,a if '/admin/' in path else s);check('삭제 후 목록 제외 '+path,status==200 and all(x['id']!=node for x in servers))
    query=f'/api/v1/servers/{node}/availability?from={start.isoformat().replace("+00:00","Z")}&to={end.isoformat().replace("+00:00","Z")}'
    status,_,_=call('GET',query,s);check('삭제 후 가용 시간 404',status==404)
    status,_,_=call('POST','/api/v1/rental-previews',s,reservation);check('삭제 후 신규 예약 대상 거절',status==404)
    status,detail,_=call('GET',f'/api/v1/rentals/{rental}',s);check('삭제·수정 이후 과거 사양 보존',status==200 and detail['serverSnapshot']==snapshot)
    status,rentals,_=call('GET','/api/v1/rentals',s);past=next(x for x in rentals if x['id']==rental);check('과거 대여 목록 표시명 보존',status==200 and past['serverName']==snapshot['displayName'])
    status,error,headers=call('GET','/api/v1/admin/servers',origin='http://127.0.0.1:3001');check('브라우저 401와 요청 ID 노출',status==401 and error['requestId']==headers.get('X-Request-Id') and headers.get('Access-Control-Allow-Origin')=='http://127.0.0.1:3001' and 'X-Request-Id' in headers.get('Access-Control-Expose-Headers',''))
    destination=local.ROOT/'docs/evidence/frontend-contract-http.json'
    destination.write_text(json.dumps({'executedAt':datetime.now(timezone.utc).isoformat(),'contractVersion':'0.5.0','backend':'http://127.0.0.1:18082','database':'real PostgreSQL / capdi_demo','equipment':'SIMULATED fixture; no worker mutation, SSH or Proxmox call','rawSecretsIncluded':False,'checks':checks,'examples':examples},ensure_ascii=False,indent=2)+'\n')
    for pair in [student,admin]:presentation.call('POST','/logoutProc',pair['accessToken'],{'refreshToken':pair['refreshToken']})
    print('프론트 수정·삭제·기록 보존 실제 HTTP:',len(checks),'개 통과. 실제 장비 호출 없음.')

if __name__=='__main__':main()
