#!/usr/bin/env python3
"""Generate portable clients; credentials are excluded unless explicitly requested."""
import argparse,json,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DOCS=ROOT/'docs'/'clients'
SPEC=json.loads((ROOT/'docs/openapi.json').read_text())

def payload(name):
    values={
      'RefreshInput':{'refreshToken':'{{refreshToken}}'},
      'Reservation':{'serverId':'{{serverId}}','purpose':'API 연결 확인','rule':{'from':'{{bookingDate}}','to':'{{bookingDate}}','weekdays':['MONDAY','TUESDAY','WEDNESDAY','THURSDAY','FRIDAY','SATURDAY','SUNDAY'],'bands':['MORNING']}},
      'Change':{'expectedVersion':'{{expectedVersion}}','reason':'개발 환경 연결 확인'},
      'PrepareNow':{'expectedVersion':'{{expectedVersion}}','serverId':'{{serverId}}','memberId':'{{memberId}}','reason':'소유자·장비·시각 확인 후 요청'},
      'ResourceLockReconcile':{'expectedVersion':'{{expectedVersion}}','serverId':'{{serverId}}','jobId':'{{jobId}}','commandId':'{{commandId}}','allocationId':'{{allocationId}}','vmid':'{{vmid}}','ipLeaseId':'{{ipLeaseId}}','ip':'{{ip}}','gpuGeneration':'{{gpuGeneration}}','evidence':{'observedAt':'REPLACE_ACTUAL_OBSERVED_AT','recoveryReference':'REPLACE_WINDOWS_RECOVERY_REFERENCE','vmState':'STOPPED','ownershipConfirmed':False,'activeTaskCount':1,'unknownExecutionCount':1,'accessBlocked':False,'details':'실제 확인 결과로 교체. 증거 확인 전에는 보내지 마세요.'},'reason':'동일 소유자의 논리 자원 잠금을 증거에 따라 복구'},
      'CategoryInput':{'name':'새 분류 이름','description':'실제 분류 설명'},
      'ServerInput':{'categoryId':1,'displayName':'실제 장비 이름','nodeName':'REPLACE_NODE_NAME','cpuModel':'REPLACE_CPU','memoryGb':64,'gpuModel':'REPLACE_GPU'},
      'ServerEdit':{'expectedVersion':'{{serverVersion}}','categoryId':1,'displayName':'SE-Server-01','cpuModel':'Intel Xeon','memoryGb':128,'gpuModel':'RTX 3090 x2','reason':'장비 표시 정보 갱신'},
      'ServerDelete':{'expectedVersion':'{{serverVersion}}','reason':'대여 장비 운영 종료'},
      'ServerStatus':{'expectedVersion':'{{serverVersion}}','status':'MAINTENANCE','reason':'개발 환경 점검'},
      'Claim':{'workerId':'{{workerId}}'},
      'Heartbeat':{'workerId':'{{workerId}}','commandId':'{{commandId}}'},
      'DispatchDeferred':{'workerId':'{{workerId}}','commandId':'{{commandId}}','observedAt':'{{$isoTimestamp}}','dispatchNotStarted':False,'reasonCode':'PREFLIGHT_RECHECK'},
      'Inventory':{'expectedVersion':'{{serverVersion}}','vmSubnet':'192.168.101.0/24','ipPoolStart':'192.168.101.10','ipPoolEnd':'192.168.101.100','vmidStart':2000,'vmidEnd':2999,'gpuMappingRef':'REPLACE_REAL_GPU_MAPPING','publicSshHost':'192.0.2.10','publicSshPort':2201,'reason':'실제 정보로 바꾼 뒤 등록'},
      'TemplateInput':{'expectedVersion':'{{serverVersion}}','templateVmid':1000,'imageHash':'REPLACE_VERIFIED_IMAGE_HASH','driverVersion':'REPLACE_DRIVER_VERSION','reason':'실제 템플릿 검증 후 승인'},
      'ServerObservation':{'observedAt':'{{$isoTimestamp}}','status':'UNKNOWN'},
      'Allocate':{'workerId':'{{workerId}}','commandId':'{{commandId}}'},
      'ManifestInput':{'workerId':'{{workerId}}','commandId':'{{commandId}}','volumeIds':[],'snippetIds':[],'ingressRuleIds':[]},
      'CredentialApplied':{'workerId':'{{workerId}}','commandId':'{{commandId}}','desiredRevision':'{{desiredRevision}}','credentialVersion':'{{credentialVersion}}','operationId':'REPLACE_ACTUAL_OPERATION_ID','passed':None},
      'Observation':{'workerId':'{{workerId}}','commandId':'{{commandId}}','desiredRevision':'{{desiredRevision}}','vmid':'{{vmid}}','ip':'{{ip}}','gpuGeneration':'{{gpuGeneration}}','observedAt':'{{$isoTimestamp}}','vmState':'UNKNOWN','healthPassed':False,'accessEnabled':False,'hostKeyFingerprint':None,'operationId':'REPLACE_ACTUAL_OPERATION_ID','gpuDetached':None},
      'Verification':{'workerId':'{{workerId}}','commandId':'{{commandId}}','desiredRevision':'{{desiredRevision}}','operationId':'REPLACE_ACTUAL_OPERATION_ID','observedAt':'{{$isoTimestamp}}','items':[{'kind':k,'passed':None,'evidence':{'vmid':'{{vmid}}'} if k=='VM_ABSENT' else {'checkedIds':[]} if k.endswith('_ABSENT') else {'checked':False}} for k in ['ACCESS_BLOCKED','VM_ABSENT','VOLUMES_ABSENT','SNIPPETS_ABSENT','INGRESS_ABSENT']]},
      'Failure':{'workerId':'{{workerId}}','commandId':'{{commandId}}','desiredRevision':'{{desiredRevision}}','operationId':'REPLACE_ACTUAL_OPERATION_ID','reasonCode':'AGENT_TIMEOUT','observedAt':'{{$isoTimestamp}}','outcomeKnown':False,'accessBlocked':False},
      'Reconcile':{'expectedVersion':'{{expectedVersion}}','commandId':'{{commandId}}','observedAt':'{{$isoTimestamp}}','terminalConfirmed':False,'accessBlocked':False,'operationId':'REPLACE_ACTUAL_OPERATION_ID','reason':'실제 Agent·PVE 확인 내용을 기록'},
      'VmHealth':{'desiredRevision':'{{desiredRevision}}','vmid':'{{vmid}}','gpuGeneration':'{{gpuGeneration}}','observedAt':'{{$isoTimestamp}}','vmState':'UNKNOWN','healthPassed':False,'accessEnabled':False,'hostKeyFingerprint':None},
    }
    return values[name]

def raw_json(data):
    out=json.dumps(data,ensure_ascii=False,indent=2)
    for name in ['serverId','serverVersion','expectedVersion','desiredRevision','credentialVersion','vmid','gpuGeneration','memberId','jobId','allocationId','ipLeaseId']:
        out=out.replace('"{{'+name+'}}"','{{'+name+'}}')
    return out

VARIABLES={'baseUrl':'http://127.0.0.1:18082','username':'junseok@demo.local','password':'Demo1234!','accessToken':'','refreshToken':'','studentToken':'','studentTwoToken':'','adminToken':'','workerToken':'','serverId':'1','rentalId':'','jobId':'','memberId':'0','allocationId':'0','ipLeaseId':'0','notificationId':'','workerId':'eom-worker-1','commandId':'','expectedVersion':'0','serverVersion':'0','desiredRevision':'0','credentialVersion':'1','vmid':'2000','ip':'192.168.101.10','gpuGeneration':'0','bookingDate':'','reservationKey':'','serverDeleteKey':''}
PRE='''if (!pm.collectionVariables.get('bookingDate')) {
 const kst = new Date(Date.now() + 9*3600000 + 2*86400000);
 pm.collectionVariables.set('bookingDate', kst.toISOString().slice(0,10));
}
if (!pm.collectionVariables.get('reservationKey')) pm.collectionVariables.set('reservationKey', pm.variables.replaceIn('{{$guid}}'));
if (!pm.collectionVariables.get('serverDeleteKey')) pm.collectionVariables.set('serverDeleteKey', pm.variables.replaceIn('{{$guid}}'));'''
CAPTURE='''if (pm.response.code >= 200 && pm.response.code < 300 && pm.response.code !== 204) {
 const b=pm.response.json();
 const save=(k,v)=>{pm.collectionVariables.set(k,v);pm.environment.set(k,v);};
 if (b.accessToken) {save('accessToken',b.accessToken);save(pm.variables.get('username')==='admin@demo.local'?'adminToken':pm.variables.get('username')==='student2@demo.local'?'studentTwoToken':'studentToken',b.accessToken);}
 if (b.refreshToken) save('refreshToken',b.refreshToken);
 if (b.version !== undefined) pm.collectionVariables.set(pm.request.url.getPath().includes('/servers')?'serverVersion':'expectedVersion',b.version);
 if (b.serverVersion !== undefined) pm.collectionVariables.set('serverVersion',b.serverVersion);
 if (b.credentialVersion !== undefined) pm.collectionVariables.set('credentialVersion',b.credentialVersion);
 if (b.allocation) pm.collectionVariables.set('vmid',b.allocation.vmid);
 if (b.ip) pm.collectionVariables.set('ip',b.ip.address);
 if (b.gpu) pm.collectionVariables.set('gpuGeneration',b.gpu.generation);
 if (b.desiredRevision !== undefined) pm.collectionVariables.set('desiredRevision',b.desiredRevision);
 if (b.jobId !== undefined) pm.collectionVariables.set('jobId',b.jobId);
 if (b.commandId !== undefined) {pm.collectionVariables.set('commandId',b.commandId);pm.collectionVariables.set('jobId',b.id);}
 if (pm.request.method==='POST' && pm.request.url.getPath()==='/api/v1/rentals') pm.collectionVariables.set('rentalId',b.id);
}'''

def create_item(path,method,op):
    role='workerToken' if path.startswith('/api/internal/') else 'adminToken' if '/admin/' in path else 'accessToken'
    id_name='serverId' if '/servers/' in path else 'jobId' if '/jobs/' in path else 'notificationId' if '/notifications/' in path else 'rentalId'
    route=path.replace('{id}','{{'+id_name+'}}')
    query=[]
    for p in op.get('parameters',[]):
        if p['in']!='query':continue
        n=p['name'];v={'from':'{{bookingDate}}T00:00:00+09:00','to':'{{bookingDate}}T23:59:59+09:00','workerId':'{{workerId}}','commandId':'{{commandId}}','limit':'50','offset':'0','categoryId':'1'}[n]
        query.append({'key':n,'value':v,'disabled':not p.get('required',False)})
    req={'method':method.upper(),'header':[{'key':'Content-Type','value':'application/json'}],'url':{'raw':'{{baseUrl}}'+route,'host':['{{baseUrl}}'],'path':route.strip('/').split('/'),'query':query},'description':op['summary']+'\n'+op.get('description','')+'\n실제 장비 보고 예시는 UNKNOWN으로 둔다. 실측 없이 성공으로 바꾸지 않는다.'}
    enabled_query=[p['key']+'='+p['value'].replace('+','%2B') for p in query if not p['disabled']]
    if enabled_query:req['url']['raw']+='?'+'&'.join(enabled_query)
    if op.get('security'):req['auth']={'type':'bearer','bearer':[{'key':'token','value':'{{'+role+'}}','type':'string'}]}
    if any(p['name']=='Idempotency-Key' for p in op.get('parameters',[])):
        req['header'].append({'key':'Idempotency-Key','value':'{{reservationKey}}' if path=='/api/v1/rentals' else '{{serverDeleteKey}}' if method=='delete' else '{{$guid}}'})
    if 'requestBody' in op:
        if path=='/formLogin':
            req['header']=[{'key':'Content-Type','value':'application/x-www-form-urlencoded'}]
            req['body']={'mode':'urlencoded','urlencoded':[{'key':'username','value':'{{username}}'},{'key':'password','value':'{{password}}'},{'key':'largeLogin','value':'false'}]}
        else:
            name=op['requestBody']['content']['application/json']['schema']['$ref'].rsplit('/',1)[-1]
            req['body']={'mode':'raw','raw':raw_json(payload(name)),'options':{'raw':{'language':'json'}}}
    return {'name':method.upper()+' '+path+' — '+op['summary'],'request':req,'event':[{'listen':'test','script':{'type':'text/javascript','exec':CAPTURE.splitlines()}}]}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--local-private',action='store_true');args=parser.parse_args();DOCS.mkdir(parents=True,exist_ok=True)
    groups={}
    for path,methods in SPEC['paths'].items():
        for method,op in methods.items():groups.setdefault(op['tags'][0],[]).append(create_item(path,method,op))
    count=sum(len(g) for g in groups.values())
    collection={'info':{'name':'Server Allday API '+SPEC['info']['version']+' — 발표 데모·연결용','schema':'https://schema.getpostman.com/json/collection/v2.1.0/collection.json','description':f'{count}개 API. 먼저 username을 선택하고 /formLogin 실행. 토큰은 자동 저장. 예약 serverId는 서버 목록에서 선택한다. 관리자·반납 요청이 있어 전체 Runner 일괄 실행은 피한다.'},'variable':[{'key':k,'value':v,'type':'string'} for k,v in VARIABLES.items()],'event':[{'listen':'prerequest','script':{'type':'text/javascript','exec':PRE.splitlines()}}],'item':[{'name':k,'item':v} for k,v in groups.items()]}
    (DOCS/'Server_Allday.postman_collection.json').write_text(json.dumps(collection,ensure_ascii=False,indent=2)+'\n')
    env={'name':'Server Allday — 본인 환경에서 토큰 입력','values':[{'key':k,'value':v,'enabled':True,'type':'secret' if 'Token' in k else 'default'} for k,v in VARIABLES.items() if k=='baseUrl' or 'Token' in k],'_postman_variable_scope':'environment'}
    (DOCS/'environment.example.json').write_text(json.dumps(env,ensure_ascii=False,indent=2)+'\n')
    if args.local_private:
        config=json.loads((ROOT/'.local/development.json').read_text());mapping={'studentToken':'student_one_token','studentTwoToken':'student_two_token','adminToken':'admin_token','workerToken':'worker_token'}
        env['name']='Server Allday — 내 로컬 비밀 환경'
        for item in env['values']:
            if item['key'] in mapping:item['value']=config[mapping[item['key']]]
        destination=ROOT/'.local/postman.private.environment.json'
        fd=os.open(destination,os.O_CREAT|os.O_TRUNC|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as f:json.dump(env,f,ensure_ascii=False,indent=2)
        destination.chmod(0o600);print('개인용 환경 파일을 .local에 저장했습니다. 비밀값은 출력하지 않았습니다.')
    print('Postman 요청',sum(len(g) for g in groups.values()),'개 생성')
if __name__=='__main__':main()
