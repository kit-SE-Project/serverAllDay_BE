"""Response and integration models shared by the contract exporter."""
def enrich(schemas,paths,add,ref,text,integer,array,obj,instant,query):
    boolean={'type':'boolean'}
    nullable=lambda schema:{**schema,'nullable':True} if '$ref' not in schema else {'allOf':[schema],'nullable':True}
    any_json={'type':'object','additionalProperties':True}
    strings=lambda:array(text(maxLength=300),maxItems=512)
    rental_status=text(enum=['RESERVED','PROVISIONING','READY','ACTIVE','RETAINED','RETURNING','RETURNED','CANCELLED'])
    states=text(enum=['AVAILABLE','MAINTENANCE','QUARANTINED','UNKNOWN'])
    job_status=text(enum=['PENDING','RUNNING','SUCCEEDED','FAILED','CANCELLED','SUPERSEDED'])
    job_type=text(enum=['PREPARE','START','STOP','SWITCH','RETURN','RESET_CREDENTIAL'])
    schemas.update({
      'Inventory':obj({'expectedVersion':integer(minimum=0),'vmSubnet':text(example='192.168.101.0/24'),'ipPoolStart':text(format='ipv4'),'ipPoolEnd':text(format='ipv4'),'vmidStart':integer(minimum=100,maximum=999999999),'vmidEnd':integer(minimum=100,maximum=999999999),'gpuEnabled':{'type':'boolean','default':True},'gpuMappingRef':nullable(text(minLength=1,maxLength=64)),'publicSshHost':text(pattern='^[A-Za-z0-9.-]{1,253}$'),'publicSshPort':integer(minimum=1,maximum=65535),'reason':text(minLength=1,maxLength=500)},['expectedVersion','vmSubnet','ipPoolStart','ipPoolEnd','vmidStart','vmidEnd','publicSshHost','publicSshPort','reason']),
      'TemplateInput':obj({'expectedVersion':integer(minimum=0),'templateVmid':integer(minimum=100,maximum=999999999),'imageHash':text(minLength=1,maxLength=200),'driverVersion':text(minLength=1,maxLength=200),'reason':text(minLength=1,maxLength=500)},['expectedVersion','templateVmid','imageHash','driverVersion','reason']),
      'ServerObservation':obj({'observedAt':instant,'status':states},['observedAt','status']),
      'Allocate':obj({'workerId':text(minLength=1),'commandId':text(minLength=1)},['workerId','commandId']),
      'ManifestInput':obj({'workerId':text(minLength=1),'commandId':text(minLength=1),'volumeIds':strings(),'snippetIds':strings(),'ingressRuleIds':strings()},['workerId','commandId','volumeIds','snippetIds','ingressRuleIds']),
      'Failure':obj({'workerId':text(minLength=1),'commandId':text(minLength=1),'desiredRevision':integer(minimum=0),'operationId':text(minLength=1,maxLength=200),'reasonCode':text(pattern='^[A-Z0-9_]{1,100}$'),'observedAt':instant,'outcomeKnown':boolean,'accessBlocked':boolean},['workerId','commandId','desiredRevision','operationId','reasonCode','observedAt','outcomeKnown','accessBlocked']),
      'Reconcile':obj({'expectedVersion':integer(minimum=0),'commandId':text(minLength=1),'observedAt':instant,'terminalConfirmed':boolean,'accessBlocked':boolean,'operationId':text(minLength=1,maxLength=200),'reason':text(minLength=1,maxLength=500)},['expectedVersion','commandId','observedAt','terminalConfirmed','accessBlocked','operationId','reason']),
      'VmHealth':obj({'desiredRevision':integer(minimum=0),'vmid':integer(minimum=100),'gpuGeneration':integer(minimum=0),'observedAt':instant,'vmState':text(enum=['RUNNING','STOPPED','UNKNOWN']),'healthPassed':boolean,'accessEnabled':boolean,'hostKeyFingerprint':nullable(text(maxLength=200))},['desiredRevision','vmid','gpuGeneration','observedAt','vmState','healthPassed','accessEnabled']),
      'Health':obj({'status':text(),'database':text(),'vmIntegration':text()},['status','database','vmIntegration']),
      'Actor':obj({'memberId':integer(),'role':text(enum=['STUDENT','ADMIN']),'authorities':strings(),'rentalEligible':boolean},['memberId','role','authorities','rentalEligible']),
      'Category':obj({'id':integer(),'name':text(),'description':nullable(text()),'version':integer()},['id','name','description','version']),
    })
    schemas['Inventory']['description']='gpuEnabled 생략 시 true. true이면 mapping 필수, false이면 mapping은 JSON null 또는 생략. 문자열 null/nu11 불가.'
    schemas['Inventory']['oneOf']=[{'properties':{'gpuEnabled':{'enum':[False]},'gpuMappingRef':{'nullable':True,'enum':[None]}},'required':['gpuEnabled']},{'properties':{'gpuEnabled':{'enum':[True]},'gpuMappingRef':text(pattern='^[A-Za-z0-9_-]{1,64}$')},'required':['gpuMappingRef']}]
    schemas['Observation']['properties']['gpuDetached']=nullable(boolean)
    schemas['Observation']['description']='STOP 성공은 STOPPED·슬롯 밖·accessEnabled=false·gpuDetached=true 필요. 다른 준비·시작 성공은 RUNNING. 보고는 실제 Agent 결과여야 한다.'
    schemas['Reservation']['oneOf']=[{'required':['slots'],'not':{'required':['rule']}},{'required':['rule'],'not':{'required':['slots']}}]
    server_props={'id':integer(),'categoryId':integer(),'displayName':text(),'nodeName':text(),'cpuModel':text(),'memoryGb':integer(),'gpuModel':text(),'status':states,'observedStatus':states,'observedAt':nullable(instant),'inventorySource':text(enum=['DEMO','MANUAL','AGENT']),'version':integer(),'reservationAllowed':boolean}
    schemas['Server']=obj(server_props,list(server_props))
    schemas['AdminServer']=obj({k:v for k,v in server_props.items() if k!='reservationAllowed'}|{'subnetAddress':nullable(text()),'subnetPrefix':nullable(integer()),'ipPoolStart':nullable(text(format='ipv4')),'ipPoolEnd':nullable(text(format='ipv4')),'vmidStart':nullable(integer()),'vmidEnd':nullable(integer()),'gpuEnabled':boolean,'gpuMappingRef':nullable(text()),'activeTemplateVersionId':nullable(integer()),'publicSshHost':nullable(text()),'publicSshPort':nullable(integer()),'statusReason':nullable(text()),'changedBy':nullable(integer()),'changedAt':nullable(instant)})
    slot_props={'id':integer(),'startAt':instant,'endAt':instant,'blockedStart':instant,'blockedEnd':instant,'state':text(enum=['SCHEDULED','ACTIVE','COMPLETED','CANCELLED'])}
    schemas['RentalSlot']=obj(slot_props,list(slot_props))
    schemas['BlockedSlot']=obj({k:v for k,v in slot_props.items() if k!='id'},[k for k in slot_props if k!='id'])
    schemas['Availability']=obj({'serverId':integer(),'from':instant,'to':instant,'reservationAllowed':boolean,'inventorySource':text(),'blockedSlots':array(ref('BlockedSlot')),'minimumSwitchSeconds':integer(),'serverNow':instant,'reservationHorizonAt':instant},['serverId','from','to','reservationAllowed','inventorySource','blockedSlots','minimumSwitchSeconds'])
    schemas['Conflict']=obj({'code':text(enum=['SLOT_CONFLICT','INSUFFICIENT_SWITCH_TIME']),'candidate':ref('Slot'),'blockedStart':instant,'blockedEnd':instant},['code','candidate','blockedStart','blockedEnd'])
    schemas['Preview']=obj({'serverId':integer(),'slots':array(ref('Slot')),'canReserve':boolean,'serverAvailable':boolean,'conflicts':array(ref('Conflict')),'horizonPolicy':text(),'minimumSwitchSeconds':integer()},['serverId','slots','canReserve','serverAvailable','conflicts','horizonPolicy','minimumSwitchSeconds'])
    rental_props={'id':integer(),'memberId':integer(),'serverId':integer(),'status':rental_status,'retainedReason':nullable(text()),'contractStart':instant,'contractEnd':instant,'purpose':text(),'desiredRevision':integer(),'reasonCode':nullable(text()),'version':integer(),'createdAt':instant}
    snapshot={'id':integer(),'categoryId':integer(),'categoryName':text(),'displayName':text(),'nodeName':text(),'cpuModel':text(),'memoryGb':integer(),'gpuModel':text(),'capturedAt':instant,'origin':text(enum=['RESERVATION','BACKFILL'])}
    schemas['ServerSnapshot']=obj(snapshot,list(snapshot))
    rental_props['serverSnapshot']=ref('ServerSnapshot')
    # Optional in legacy captured fixtures; every rental from V12 has an immutable snapshot.
    schemas['Rental']=obj(rental_props,[k for k in rental_props if k!='serverSnapshot'])
    schemas['RentalListItem']=obj(rental_props|{'serverName':text()},[*[k for k in rental_props if k!='serverSnapshot'],'serverName'])
    job_props={'id':integer(),'type':job_type,'status':job_status,'step':text(),'desiredRevision':integer(),'retryCount':integer(),'nextRunAt':instant,'reasonCode':nullable(text())}
    schemas['RentalJob']=obj(job_props,list(job_props))
    vm_props={'vmid':integer(),'ip':nullable(text(format='ipv4')),'state':text(enum=['UNKNOWN','PROVISIONING','STOPPED','RUNNING','DELETING','DELETED','FAILED']),'observedAt':nullable(instant),'hostKeyFingerprint':nullable(text())}
    schemas['RentalVm']=obj(vm_props,list(vm_props))
    schemas['RentalDetail']=obj(rental_props|{'slots':array(ref('RentalSlot')),'jobs':array(ref('RentalJob')),'vm':nullable(ref('RentalVm'))},[*[k for k in rental_props if k!='serverSnapshot'],'slots','jobs','vm'])
    schemas['ReservationCreated']=obj({'id':integer(),'status':rental_status,'version':integer(),'desiredRevision':integer(),'jobId':integer(),'slots':array(ref('Slot'))},['id','status','version','desiredRevision','jobId','slots'])
    schemas['RentalChanged']=obj({'id':integer(),'status':rental_status,'version':integer(),'desiredRevision':integer(),'jobId':nullable(integer()),'credentialVersion':integer()},['id','status','version'])
    schemas['ConnectionClosed']=obj({'available':{'type':'boolean','enum':[False]},'reason':text()},['available','reason'])
    schemas['ConnectionOpen']=obj({'available':{'type':'boolean','enum':[True]},'host':text(),'port':integer(),'username':text(),'hostKeyFingerprint':text(),'sshCommand':text(),'jupyterTunnelCommand':text(),'jupyterUrl':text()},['available','host','port','username','hostKeyFingerprint','sshCommand','jupyterTunnelCommand','jupyterUrl'])
    schemas['Connection']={'oneOf':[ref('ConnectionClosed'),ref('ConnectionOpen')]}
    event_props={'id':integer(),'jobId':nullable(integer()),'operationId':nullable(text()),'upid':nullable(text()),'actorId':nullable(integer()),'source':text(),'requestId':text(),'beforeStatus':nullable(text()),'afterStatus':nullable(text()),'step':nullable(text()),'reasonCode':nullable(text()),'createdAt':instant}
    schemas['Event']=obj(event_props,list(event_props));schemas['AdminEvent']=obj(event_props|{'rentalId':integer(),'reasonText':nullable(text())},[*event_props,'rentalId','reasonText'])
    schemas['VerificationDetail']=obj({'id':integer(),'rentalId':integer(),'jobId':integer(),'result':text(enum=['PASS','FAIL','UNKNOWN']),'verifiedAt':instant,'attempt':integer(),'items':array({'allOf':[ref('VerificationItem')],'description':'조회에는 checkedAt도 포함'})},['id','rentalId','jobId','result','verifiedAt','attempt','items'])
    schemas['VerificationDetail']['properties']['items']=array(obj({'kind':schemas['VerificationItem']['properties']['kind'],'passed':nullable(boolean),'evidence':any_json,'checkedAt':instant},['kind','passed','evidence','checkedAt']))
    schemas['Notification']=obj({'id':integer(),'eventKey':text(),'payload':any_json,'deliveredAt':nullable(instant),'readAt':nullable(instant)},['id','eventKey','payload','deliveredAt','readAt'])
    schemas['NotificationRead']=obj({'id':integer(),'read':boolean},['id','read'])
    schemas['CategoryCreated']=ref('Category')
    schemas['ServerCreated']=obj({'id':integer(),'status':states,'version':integer()},['id','status','version'])
    schemas['ServerChanged']=ref('ServerCreated')
    schemas['RetryResult']=obj({'jobId':integer(),'status':job_status,'attempt':integer()},['jobId','status','attempt'])
    jv={k:v for k,v in job_props.items() if k!='reasonCode'}|{'serverId':integer(),'rentalId':integer(),'slotId':nullable(integer()),'lockedUntil':nullable(instant),'commandId':text()}
    schemas['JobView']=obj(jv,list(jv))
    schemas['HeartbeatResult']=obj({'jobId':integer(),'renewed':boolean},['jobId','renewed'])
    schemas['AppliedResult']=obj({'jobId':integer(),'credentialVersion':integer(),'applied':nullable(boolean)},['jobId','credentialVersion','applied'])
    schemas['ObservedResult']=obj({'jobId':integer(),'rentalId':integer(),'status':rental_status,'healthPassed':boolean},['jobId','rentalId','status','healthPassed'])
    schemas['VerifiedResult']=obj({'verificationId':integer(),'result':text(enum=['PASS','FAIL','UNKNOWN']),'rentalStatus':rental_status},['verificationId','result','rentalStatus'])
    schemas['ConfiguredResult']=obj({'id':integer(),'version':integer(),'inventorySource':text(),'observedStatus':states},['id','version','inventorySource','observedStatus'])
    schemas['TemplateCreated']=obj({'id':integer(),'serverId':integer(),'templateVmid':integer(),'serverVersion':integer(),'approved':boolean},['id','serverId','templateVmid','serverVersion','approved'])
    schemas['ServerObservedResult']=obj({'id':integer(),'observedStatus':states,'observedAt':instant},['id','observedStatus','observedAt'])
    schemas['TickResult']=obj({'createdJobs':integer(),'expiredRentals':integer(),'checkedAt':instant},['createdJobs','expiredRentals','checkedAt'])
    schemas['Manifest']=obj({'rentalId':integer(),'serverId':integer(),'vmid':integer(),'volumeIds':strings(),'snippetIds':strings(),'ingressRuleIds':strings(),'createdByCommandIds':strings()},['rentalId','serverId','vmid','volumeIds','snippetIds','ingressRuleIds','createdByCommandIds'])
    schemas['Allocation']=obj({'id':integer(),'vmid':integer(),'serverId':integer(),'rentalId':integer(),'kind':text()},['id','vmid','serverId','rentalId','kind'])
    schemas['GpuLease']=obj({'serverId':integer(),'ownerRentalId':nullable(integer()),'ownerVmid':nullable(integer()),'generation':integer(),'state':text(enum=['FREE','HELD','UNKNOWN']),'changedAt':instant},['serverId','ownerRentalId','ownerVmid','generation','state','changedAt'])
    schemas['Resources']=obj({'allocation':nullable(ref('Allocation')),'ip':nullable(obj({'address':text(format='ipv4')},['address'])),'manifest':nullable(ref('Manifest')),'gpu':ref('GpuLease')},['allocation','ip','manifest','gpu'])
    schemas['WorkerServer']=obj({'id':integer(),'nodeName':text(),'inventorySource':text(enum=['DEMO','MANUAL','AGENT']),'vmSubnet':nullable(text()),'gpuEnabled':boolean,'gpuMappingRef':nullable(text()),'publicSshHost':nullable(text()),'publicSshPort':nullable(integer()),'activeTemplateVersionId':nullable(integer()),'status':states,'observedStatus':states,'observedAt':nullable(instant)})
    schemas['WorkerTemplate']=obj({'id':integer(),'templateVmid':integer(),'imageHash':text(),'driverVersion':text(),'approvedAt':nullable(instant),'deprecatedAt':nullable(instant)})
    schemas['AccessWindow']=obj({'checkedAt':instant,'slotEndAt':nullable(instant),'validUntil':instant,'maxLeaseSeconds':integer(minimum=0,maximum=60)},['checkedAt','slotEndAt','validUntil','maxLeaseSeconds'])
    schemas['AccessWindow']['description']='Helper lease 상한. 전송/시계 오차 여유를 뺀 남은 validUntil과 maxLeaseSeconds 중 작은 값만 사용. 5초 미만은 차단. job/소유권/암호/현재 권한 검증을 대체하지 않음.'
    schemas['JobContext']=obj({'job':ref('JobView'),'rental':ref('Rental'),'server':ref('WorkerServer'),'template':nullable(ref('WorkerTemplate')),'resources':ref('Resources'),'inSlot':boolean,'accessWindow':ref('AccessWindow')},['job','rental','server','template','resources','inSlot','accessWindow'])
    schemas['FailureResult']=obj({'jobId':integer(),'status':job_status,'reasonCode':text(),'resourcesReleased':boolean},['jobId','status','reasonCode','resourcesReleased'])
    schemas['ReconcileResult']=obj({'jobId':integer(),'status':job_status,'resourcesReleased':boolean,'version':integer()},['jobId','status','resourcesReleased','version'])
    schemas['VmHealthResult']=obj({'rentalId':integer(),'observedAt':instant,'vmState':text(),'accessEnabled':boolean,'resourcesReleased':boolean},['rentalId','observedAt','vmState','accessEnabled','resourcesReleased'])
    edit={k:schemas['ServerInput']['properties'][k] for k in ['categoryId','displayName','cpuModel','memoryGb','gpuModel']}
    edit.update(expectedVersion=integer(minimum=0),reason=text(minLength=1,maxLength=500))
    schemas['ServerEdit']=obj(edit,list(edit))
    schemas['ServerDelete']=obj({'expectedVersion':integer(minimum=0),'reason':text(minLength=1,maxLength=500)},['expectedVersion','reason'])
    add('/api/v1/admin/servers/{id}','patch','서버 표시 정보 전체 편집. 진행 대여 중 표시명만 변경','ServerEdit',response='Server')
    add('/api/v1/admin/servers/{id}','delete','서버 등록 논리 삭제. 물리 장비·VM 변경 없음','ServerDelete',204,idem=True,response='Server')
    paths['/api/v1/admin/servers/{id}']['delete']['responses']['204']={'description':'논리 삭제 완료 또는 이미 삭제됨. 본문 없음.'}
    add('/api/v1/admin/servers','get','관리자 장비·자원 pool 조회',list_response=True,response='AdminServer')
    add('/api/v1/admin/servers/{id}/configuration','patch','실제 장비 자원·접속 설정. 활성 대여 자원 존재 시 변경 금지','Inventory',response='ConfiguredResult')
    add('/api/v1/admin/servers/{id}/templates','post','관리자 검증 템플릿 승인·활성화','TemplateInput',201,idem=True,response='TemplateCreated')
    schemas['WorkerInventoryServer']=obj({'gpuEnabled':boolean,'id':integer(),'nodeName':text(),'inventorySource':text(),'status':states,'observedStatus':states,'activeTemplateVersionId':nullable(integer())},['id','nodeName','inventorySource','status','observedStatus','activeTemplateVersionId'])
    schemas['HealthTarget']=obj({'rentalId':integer(),'serverId':integer(),'desiredRevision':integer(),'status':rental_status,'vmid':integer(),'gpuGeneration':integer(),'inventorySource':text(),'accessAllowed':boolean,'accessWindow':ref('AccessWindow')},['rentalId','serverId','desiredRevision','status','vmid','gpuGeneration','inventorySource','accessAllowed','accessWindow'])
    add('/api/internal/inventory','get','worker 장비 배정 확인 — 비밀 제외',list_response=True,response='WorkerInventoryServer')
    add('/api/internal/health-targets','get','주기적 관측 대상과 현재 접근 허용 여부',list_response=True,response='HealthTarget')
    add('/api/internal/servers/{id}/observation','post','관리자 점검 상태와 분리된 실제 서버 관측','ServerObservation',response='ServerObservedResult')
    add('/api/internal/lifecycle/tick','post','슬롯 START/STOP·만료 RETURN 의도 생성. 기본 5초 자동 실행',response='TickResult')
    add('/api/internal/jobs/{id}/context','get','유효한 작업 소유자의 장비·템플릿·자원 문맥',params=[query('workerId',text(),True),query('commandId',text(),True)],response='JobContext')
    add('/api/internal/jobs/{id}/resources','post','VMID/IP/GPU 할당·재사용. 외부 생성 전에 호출','Allocate',response='Resources')
    add('/api/internal/jobs/{id}/manifest','post','소유 자원 목록 추가. 빈 배열은 기존 목록을 지우지 않음','ManifestInput',response='Manifest')
    add('/api/internal/jobs/{id}/failure','post','작업 실패·불명 결과 기록. 자원 해제 없음','Failure',response='FailureResult')
    add('/api/v1/admin/jobs/{id}/reconcile','post','만료·이전 의도의 실행 작업에 실제 종료 확인을 반영','Reconcile',response='ReconcileResult')
    add('/api/internal/rentals/{id}/health','post','현재 revision·GPU generation의 주기적 VM 관측','VmHealth',response='VmHealthResult')
    mapping={
     ('/health','get'):'Health',('/api/v1/me','get'):'Actor',('/api/v1/categories','get'):'Category',('/api/v1/servers','get'):'Server',('/api/v1/servers/{id}/availability','get'):'Availability',('/api/v1/rental-previews','post'):'Preview',('/api/v1/rentals','post'):'ReservationCreated',('/api/v1/rentals','get'):'RentalListItem',('/api/v1/rentals/{id}','get'):'RentalDetail',('/api/v1/rentals/{id}/connection','get'):'Connection',('/api/v1/rentals/{id}/events','get'):'Event',('/api/v1/rentals/{id}/return-verifications','get'):'VerificationDetail',('/api/v1/admin/rentals','get'):'RentalListItem',('/api/v1/admin/categories','post'):'CategoryCreated',('/api/v1/admin/servers','post'):'ServerCreated',('/api/v1/admin/servers/{id}/status','patch'):'ServerChanged',('/api/v1/admin/jobs/{id}/retry','post'):'RetryResult',('/api/v1/admin/events','get'):'AdminEvent',('/api/v1/notifications','get'):'Notification',('/api/v1/notifications/{id}/read','post'):'NotificationRead',('/api/internal/jobs','get'):'JobView',('/api/internal/jobs/{id}/claim','post'):'JobView',('/api/internal/jobs/{id}/heartbeat','post'):'HeartbeatResult',('/api/internal/jobs/{id}/credential-applied','post'):'AppliedResult',('/api/internal/jobs/{id}/observation','post'):'ObservedResult',('/api/internal/jobs/{id}/return-verification','post'):'VerifiedResult'
    }
    for suffix in ['cancel','return','credential-resets']:mapping[('/api/v1/rentals/{id}/'+suffix,'post')]='RentalChanged'
    mapping[('/api/v1/admin/rentals/{id}/force-return','post')]='RentalChanged'
    for (path,method),schema in mapping.items():
        for status,response in paths[path][method]['responses'].items():
            if not status.startswith('2'):continue
            original=response['content']['application/json']['schema']
            response['content']['application/json']['schema']=array(ref(schema)) if original.get('type')=='array' else ref(schema)
    for path,item in paths.items():
        for method,operation in item.items():
            role='WORKER' if path.startswith('/api/internal/') else 'ADMIN' if '/admin/' in path else 'PUBLIC' if path=='/health' else 'STUDENT_OR_ADMIN'
            operation['tags']=[role]
            operation['description']+=((' 관리자 권한 필요.' if role=='ADMIN' else ' 별도 worker 토큰 필요.' if role=='WORKER' else ''))
            for response in operation['responses'].values():
                response['headers']={'X-Request-Id':{'schema':text(),'description':'요청 추적 ID'},'Cache-Control':{'schema':text(example='no-store')}}
    schemas.pop('GenericObject',None)
