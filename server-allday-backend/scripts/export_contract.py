#!/usr/bin/env python3
"""Export the explicit HTTP contract without importing application secrets."""
from pathlib import Path
import json

ROOT=Path(__file__).resolve().parents[1]
DOCS=ROOT/'docs';DOCS.mkdir(exist_ok=True)
ref=lambda name:{'$ref':'#/components/schemas/'+name}
text=lambda **kw:{'type':'string',**kw}
integer=lambda **kw:{'type':'integer','format':'int64',**kw}
array=lambda schema,**kw:{'type':'array','items':schema,**kw}
obj=lambda props,required=[]:{'type':'object','additionalProperties':False,'properties':props,'required':required}
date=text(format='date');instant=text(format='date-time')
schemas={
 'Error':obj({'status':integer(),'code':text(),'message':text(),'requestId':text()},['status','code','message','requestId']),
 'Slot':obj({'startAt':instant,'endAt':instant},['startAt','endAt']),
 'Rule':obj({'from':date,'to':date,'weekdays':array(text(enum=['MONDAY','TUESDAY','WEDNESDAY','THURSDAY','FRIDAY','SATURDAY','SUNDAY']),minItems=1,maxItems=7,uniqueItems=True),
    'bands':array(text(enum=['MORNING','AFTERNOON','ALL_DAY']),minItems=1,maxItems=3,uniqueItems=True)},['from','to','weekdays','bands']),
 'Reservation':obj({'serverId':integer(minimum=1),'purpose':text(minLength=1,maxLength=2000),'slots':array(ref('Slot'),minItems=1,maxItems=256),'rule':ref('Rule')},['serverId','purpose']),
 'Change':obj({'expectedVersion':integer(minimum=0),'reason':text(maxLength=500)},['expectedVersion']),
 'CategoryInput':obj({'name':text(minLength=1,maxLength=100),'description':text(maxLength=2000)},['name']),
 'ServerInput':obj({'categoryId':integer(minimum=1),'displayName':text(minLength=1,maxLength=100),'nodeName':text(pattern='^[A-Za-z0-9_-]{1,100}$'),
    'cpuModel':text(minLength=1,maxLength=200),'memoryGb':{'type':'integer','format':'int32','minimum':1,'maximum':2147483647},'gpuModel':text(minLength=1,maxLength=200)},['categoryId','displayName','nodeName','cpuModel','memoryGb','gpuModel']),
 'ServerStatus':obj({'expectedVersion':integer(minimum=0),'status':text(enum=['AVAILABLE','MAINTENANCE','QUARANTINED','UNKNOWN']),'reason':text(minLength=1,maxLength=500)},['expectedVersion','status','reason']),
 'Claim':obj({'workerId':text(pattern='^[A-Za-z0-9_.-]{1,100}$')},['workerId']),
 'Heartbeat':obj({'workerId':text(),'commandId':text()},['workerId','commandId']),
 'VerificationItem':obj({'kind':text(enum=['ACCESS_BLOCKED','VM_ABSENT','VOLUMES_ABSENT','SNIPPETS_ABSENT','INGRESS_ABSENT']),
    'passed':{'type':'boolean','nullable':True},'evidence':{'type':'object','additionalProperties':True}},['kind','passed','evidence']),
 'Verification':obj({'workerId':text(),'desiredRevision':integer(minimum=0),'commandId':text(),'operationId':text(maxLength=200),'upid':text(maxLength=500),
    'observedAt':instant,'items':array(ref('VerificationItem'),minItems=5,maxItems=5)},['workerId','desiredRevision','commandId','operationId','observedAt','items']),
 'CredentialApplied':obj({'workerId':text(),'credentialVersion':integer(minimum=1),'commandId':text(),'desiredRevision':integer(minimum=0),'operationId':text(maxLength=200),
    'upid':text(maxLength=500),'passed':{'type':'boolean','nullable':True}},['workerId','credentialVersion','commandId','desiredRevision','operationId','passed']),
 'Observation':obj({'workerId':text(),'commandId':text(),'desiredRevision':integer(minimum=0),'vmid':integer(minimum=100),'ip':text(format='ipv4'),
    'gpuGeneration':integer(minimum=0),'observedAt':instant,'vmState':text(enum=['RUNNING','STOPPED','UNKNOWN']),'healthPassed':{'type':'boolean'},'accessEnabled':{'type':'boolean'},
    'hostKeyFingerprint':text(maxLength=200,nullable=True),'operationId':text(maxLength=200),'upid':text(maxLength=500,nullable=True)},
    ['workerId','commandId','desiredRevision','vmid','ip','gpuGeneration','observedAt','vmState','healthPassed','accessEnabled','operationId']),
 'GenericObject':{'type':'object','additionalProperties':True},
 'Credential':obj({'username':text(),'credentialVersion':integer(minimum=1),'password':text(minLength=13,maxLength=13)},['username','credentialVersion','password']),
}
schemas['Reservation']['description']='slots와 rule 중 정확히 하나. rule의 날짜는 양끝 포함. 시간대 Asia/Seoul, MORNING 08–15, AFTERNOON 16–23. 현재부터 달력 2개월 정책은 팀 확인이 필요한 구현 기준.'
schemas['CredentialApplied']['description']='passed=true: 적용 확인, false: 미적용 확인, null: 적용 여부 불명. null이면 사용자 암호 조회·접속 안내 보류.'
paths={}
def add(path,method,summary,body=None,status=200,list_response=False,idem=False,params=[],response='GenericObject',description=''):
    internal=path.startswith('/api/internal/')
    parameters=list(params)
    if '{id}' in path:parameters.insert(0,{'name':'id','in':'path','required':True,'schema':integer(minimum=1)})
    if idem:parameters.append({'name':'Idempotency-Key','in':'header','required':True,'schema':text(pattern='^[A-Za-z0-9._:-]{1,128}$')})
    out=array(ref(response)) if list_response else ref(response)
    responses={str(status):{'description':'성공','content':{'application/json':{'schema':out}}}}
    for code in [401,403,404,405,409,415,422,500,503]:responses[str(code)]={'description':'오류','content':{'application/json':{'schema':ref('Error')}}}
    if path.endswith('/return') or path.endswith('/cancel') or path.endswith('/force-return'):
        responses['200']={'description':'이미 종료 또는 자원 생성 전 취소','content':{'application/json':{'schema':ref('GenericObject')}}}
    operation={'summary':summary,'tags':['WORKER' if internal else 'ADMIN' if '/admin/' in path else 'USER'],'operationId':method+'_'+path.replace('/','_').replace('{','').replace('}','').replace('-','_'),
        'description':description,'security':[{'workerBearer' if internal else 'userBearer':[]}], 'parameters':parameters,'responses':responses}
    if body:operation['requestBody']={'required':True,'content':{'application/json':{'schema':ref(body)}}}
    if path=='/health':operation['security']=[]
    paths.setdefault(path,{})[method]=operation

query=lambda name,schema,required=False:{'name':name,'in':'query','required':required,'schema':schema}
add('/health','get','DB 실행 확인. 실제 VM 검증 완료를 뜻하지 않음')
add('/api/v1/me','get','개발 인증 주체 확인')
add('/api/v1/categories','get','카테고리 목록',list_response=True)
add('/api/v1/servers','get','서버 목록',list_response=True,params=[query('categoryId',integer(minimum=1))])
add('/api/v1/servers/{id}/availability','get','예약 차단 구간',params=[query('from',instant,True),query('to',instant,True)])
add('/api/v1/rental-previews','post','예약 미리보기 — 저장 없음','Reservation')
add('/api/v1/rentals','post','예약 확정 — VM 준비 완료와 구분','Reservation',201,idem=True)
add('/api/v1/rentals','get','내 계약 목록',list_response=True,params=[query('limit',integer(minimum=1,maximum=100,default=50)),query('offset',integer(minimum=0,default=0))])
add('/api/v1/rentals/{id}','get','계약·슬롯·작업·VM 상태')
for suffix,summary,status in [('cancel','예약 취소',202),('return','최종 반납 접수',202),('credential-resets','암호 재설정 접수',202)]:
    add('/api/v1/rentals/{id}/'+suffix,'post',summary,'Change',status,idem=True)
add('/api/v1/rentals/{id}/credential','get','본인 적용 완료 암호 재조회',response='Credential')
add('/api/v1/rentals/{id}/connection','get','시간·관측·접근 경로 검증 후 접속 안내')
add('/api/v1/rentals/{id}/events','get','감사 타임라인',list_response=True)
add('/api/v1/rentals/{id}/return-verifications','get','항목별 반납 검증',list_response=True)
add('/api/v1/admin/rentals','get','관리자 전체 계약 목록',list_response=True,params=[query('limit',integer(minimum=1,maximum=100,default=50)),query('offset',integer(minimum=0,default=0))])
add('/api/v1/admin/rentals/{id}/force-return','post','관리자 사유 필수 강제 반납','Change',202,idem=True)
add('/api/v1/admin/categories','post','카테고리 등록','CategoryInput',201,idem=True)
add('/api/v1/admin/servers','post','서버 등록 — 최초 UNKNOWN','ServerInput',201,idem=True)
add('/api/v1/admin/servers/{id}/status','patch','점검·격리·상태 변경','ServerStatus')
add('/api/v1/admin/jobs/{id}/retry','post','현재 의도의 실패 작업 재시도','Change',202,idem=True)
add('/api/v1/admin/events','get','관리자 감사 로그',list_response=True,params=[query('limit',integer(minimum=1,maximum=200,default=100))])
add('/api/v1/notifications','get','내 서비스 알림',list_response=True)
add('/api/v1/notifications/{id}/read','post','본인 알림 읽음')
add('/api/internal/jobs','get','실행 시각 도래 작업',list_response=True)
add('/api/internal/jobs/{id}/claim','post','작업 소유권 확보','Claim')
add('/api/internal/jobs/{id}/heartbeat','post','현재 명령 시도의 lease 갱신','Heartbeat')
add('/api/internal/jobs/{id}/pending-credential','get','작업 전용 암호 전달',params=[query('workerId',text(),True),query('commandId',text(),True)],response='Credential')
add('/api/internal/jobs/{id}/credential-applied','post','실제 암호 적용 결과','CredentialApplied')
add('/api/internal/jobs/{id}/observation','post','준비·VM 작업 관측 결과','Observation')
add('/api/internal/jobs/{id}/return-verification','post','소유 자원 반납 검증 결과','Verification')
from contract_models import enrich
enrich(schemas,paths,add,ref,text,integer,array,obj,instant,query)
schemas['PrepareNow']=obj({'expectedVersion':integer(minimum=0),'serverId':integer(minimum=1),'memberId':integer(minimum=1),'reason':text(minLength=1,maxLength=500)},['expectedVersion','serverId','memberId','reason'])
schemas['PrepareNowResult']=obj({'id':integer(),'memberId':integer(),'serverId':integer(),'status':text(enum=['RESERVED']),'version':integer(),'jobId':integer(),'jobStatus':text(enum=['PENDING']),'nextRunAt':instant,'startAt':instant,'preparationRequested':{'type':'boolean'}},['id','memberId','serverId','status','version','jobId','jobStatus','nextRunAt','startAt','preparationRequested'])
add('/api/v1/admin/rentals/{id}/prepare-now','post','관리자: 기존 예약의 준비 작업만 즉시 실행 대상으로 전환','PrepareNow',202,idem=True,response='PrepareNowResult',description='소유자·장비·version·예약 상태·기존 PREPARE 한 건·다른 자원 소유 및 전환 시간을 확인한다. 이용 시작 시각은 유지하고 준비 구간 blockedStart만 확장한다. 기존 작업을 재사용하며 worker claim 전에는 RESERVED를 유지한다.')
schemas['StartNowResult']=obj({'id':integer(),'memberId':integer(),'serverId':integer(),'status':text(enum=['READY']),'version':integer(),'jobId':integer(),'jobStatus':text(enum=['PENDING']),'startAt':instant},['id','memberId','serverId','status','version','jobId','jobStatus','startAt'])
add('/api/v1/admin/rentals/{id}/start-now','post','관리자: 준비 완료 예약의 첫 이용 시작을 현재로 앞당김','PrepareNow',202,idem=True,response='StartNowResult',description='소유자·장비·version·실제 준비 완료·시간 충돌을 확인하고 기존 첫 START 작업을 재사용한다. 실제 worker 관측 전에는 ACTIVE나 접속 가능을 가정하지 않는다.')
schemas['ResourceRecoveryEvidence']=obj({
 'observedAt':instant,'recoveryReference':text(minLength=1,maxLength=200),
 'vmState':text(enum=['ABSENT','STOPPED','RUNNING']),'ownershipConfirmed':{'type':'boolean'},
 'activeTaskCount':integer(minimum=0),'unknownExecutionCount':integer(minimum=0),'accessBlocked':{'type':'boolean'},
 'details':text(minLength=1,maxLength=2000)
},['observedAt','recoveryReference','vmState','ownershipConfirmed','activeTaskCount','unknownExecutionCount','accessBlocked','details'])
schemas['ResourceLockReconcile']=obj({
 'expectedVersion':integer(minimum=0),'serverId':integer(minimum=1),'jobId':integer(minimum=1),'commandId':text(minLength=1,maxLength=200),
 'allocationId':integer(minimum=1),'vmid':integer(minimum=100),'ipLeaseId':integer(minimum=1),'ip':text(format='ipv4'),
 'gpuGeneration':integer(minimum=0),'evidence':ref('ResourceRecoveryEvidence'),'reason':text(minLength=1,maxLength=500)
},['expectedVersion','serverId','jobId','commandId','allocationId','vmid','ipLeaseId','ip','gpuGeneration','evidence','reason'])
schemas['ResourceLockReconciled']=obj({
 'rentalId':integer(),'serverId':integer(),'status':text(enum=['PROVISIONING']),'version':integer(),'desiredRevision':integer(),
 'jobId':integer(),'jobStatus':text(enum=['FAILED']),'gpuState':text(enum=['HELD']),'gpuGeneration':integer(),
 'ownerRentalId':integer(),'vmid':integer(),'ip':text(format='ipv4'),'resourcesReleased':{'type':'boolean','enum':[False]},
 'vmMutationsPerformed':{'type':'boolean','enum':[False]},'retryRequired':{'type':'boolean','enum':[True]}
},['rentalId','serverId','status','version','desiredRevision','jobId','jobStatus','gpuState','gpuGeneration','ownerRentalId','vmid','ip','resourcesReleased','vmMutationsPerformed','retryRequired'])
add('/api/v1/admin/rentals/{id}/resource-lock','get','관리자: 소유 자원 잠금·VMID·IP·현재 PREPARE 시도 조회')
add('/api/v1/admin/rentals/{id}/resource-lock/reconcile','post','관리자: 동일 소유자의 논리 자원 잠금 UNKNOWN → HELD 복구','ResourceLockReconcile',idem=True,response='ResourceLockReconciled',description='gpuEnabled=false·PROVISIONING·현재 PREPARE FAILED·장비 RUNNING 작업 없음·기존 소유권/세대/VMID/IP/manifest 일치가 필수. 120초 이내 Windows 실제 확인 결과를 관리자가 증언하고 감사 기록에 보존한다. 물리 GPU 상태를 검증하거나 자원을 FREE로 해제하지 않으며 VM·실행 결과·배정·세대는 유지한다. 별도의 공식 retry 후 worker가 자동 claim한다.')
schemas['DispatchDeferred']=obj({'workerId':text(minLength=1),'commandId':text(minLength=1),'observedAt':instant,'dispatchNotStarted':{'type':'boolean','enum':[True]},'reasonCode':text(pattern='^[A-Z0-9_]{1,100}$')},['workerId','commandId','observedAt','dispatchNotStarted','reasonCode'])
add('/api/internal/jobs/{id}/dispatch-deferred','post','worker: Agent 전송 전 작업을 지연하거나 이전 의도를 종료','DispatchDeferred',response='JobView',description='해당 commandId의 Agent 작업이 로컬 영속 저장소에 없음을 worker가 확인한 경우에만 호출한다. 현재 시도는 PENDING으로 10초 지연하고 이전 revision은 SUPERSEDED로 종료한다. 자원 소유권과 세대·실제 VM은 변경하지 않는다.')
schemas.update({
 'LoginForm':obj({'username':text(minLength=1,maxLength=254),'password':text(minLength=1,maxLength=256),'largeLogin':{'type':'boolean','default':False}},['username','password']),
 'TokenPair':obj({'accessToken':text(),'refreshToken':text()},['accessToken','refreshToken']),
 'RefreshInput':obj({'refreshToken':text(minLength=1,maxLength=8192)},['refreshToken']),
 'LogoutResult':obj({'isOAuth':{'type':'boolean'},'loggedOut':{'type':'boolean'}},['isOAuth','loggedOut']),
 'DemoProfile':obj({'accountId':integer(),'userId':integer(),'memberId':integer(),'nickname':text(),'email':text(),'roles':array(text()),'rentalEligible':{'type':'boolean'},'mode':text(enum=['DEMO','REAL_TEST'])},['accountId','userId','memberId','nickname','email','roles','rentalEligible','mode']),
 'DemoScenarios':obj({'mode':text(enum=['DEMO','REAL_TEST']),'hardwareIntegration':text(enum=['SIMULATED','NOT_VERIFIED']),'now':instant,'timezone':text(),'servers':array(ref('Server')),'rentals':array(ref('RentalListItem'))},['mode','hardwareIntegration','now','timezone','servers','rentals'])
})
for route,method,summary,body,response in [('/formLogin','post','SEBoard 형태의 데모 폼 로그인','LoginForm','TokenPair'),('/refresh','post','갱신 토큰 회전·이전 토큰 재사용 거부','RefreshInput','TokenPair'),('/logoutProc','post','현재 로그인 세션 폐기','RefreshInput','LogoutResult'),('/mypage','get','현재 회원·복수 역할·내부 ID 조회',None,'DemoProfile'),('/api/v1/demo/scenarios','get','본인 발표 시나리오와 DEMO 서버 조회',None,'DemoScenarios')]:
    add(route,method,summary,body,response=response)
    op=paths[route][method];op['tags']=['DEMO_AUTH'];op['description']='DEMO_AUTH_ENABLED=true 전용. 실제 SEBoard 인증 연결은 별도. 데모 안내 참고.'
    if route in ['/formLogin','/refresh']:op['security']=[]
    if route=='/formLogin':
        op['requestBody']['content']={'application/x-www-form-urlencoded':{'schema':ref('LoginForm')}}
        op['responses']['429']={'description':'로그인 시도 제한','content':{'application/json':{'schema':ref('Error')}}}
spec={'openapi':'3.0.3','info':{'title':'Server Allday — 발표 데모·연결 API','version':'0.5.0','description':'2026-10-14 계약. SEBoard 형태의 폼 로그인·JWT·회원/권한 DB·갱신·로그아웃과 서버 표시 정보 수정·논리 삭제·대여 사양 snapshot·서버 시각/예약 한도, 별도 Windows 관리 worker/Agent 데모 연결 포함. 실제 SEBoard/Agent/PVE·프론트 공동 통합은 별도.'},
    'servers':[{'url':'http://127.0.0.1:18082','description':'발표 데모 — JWT 로그인'},{'url':'http://127.0.0.1:18080','description':'기존 개발 토큰 환경'},{'url':'http://127.0.0.1:18081','description':'선택형 Docker 개발 환경'}],
    'components':{'schemas':schemas,'securitySchemes':{'userBearer':{'type':'http','scheme':'bearer','bearerFormat':'JWT','description':'데모에서는 로그인한 access JWT. 기존 개발 환경에서는 개발 토큰.'},'workerBearer':{'type':'http','scheme':'bearer','description':'사용자 JWT와 다른 worker 토큰'}}},'paths':paths}
(DOCS/'openapi.json').write_text(json.dumps(spec,ensure_ascii=False,indent=2)+'\n')
print('OpenAPI 계약 생성:',sum(len(v) for v in paths.values()),'개 HTTP 동작')
