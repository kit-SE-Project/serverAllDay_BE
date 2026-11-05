"""Operator explanations and strictly selected existing recovery profiles."""
EXPLANATIONS = {
 'HELPER_TASK_IN_PROGRESS': ('PVE 작업이 열려 있음', 'C의 실제 VM 변경 작업을 확인하고 완료를 기다리세요. 구형 Helper라면 Shell·콘솔도 차단됩니다. UNKNOWN은 복구 점검 후 처리합니다.'),
 'HOST_MEMORY_PRESSURE': ('Windows 메모리 여유 부족', '작업 관리자에서 커밋 사용량과 큰 프로세스를 확인하세요. 이 경고는 대여나 서비스를 자동 중지하지 않습니다.'),
 'FRONTEND_MEMORY_HIGH': ('프론트 메모리 증가', 'MAIN은 정적 프론트여야 합니다. frontend 실행 모드와 메모리 사용량을 확인하세요.'),
 'OPERATION_OUTCOME_UNKNOWN': ('실행 결과 불명', '같은 장비의 UNKNOWN 작업을 inspect로 확인하세요. 실제 자원 확인 없이 성공 처리하거나 재실행하지 않습니다.'),
 'SERVER_OPERATION_PENDING': ('이전 장비 작업 미해결', 'UNKNOWN 작업의 안전 복구가 끝나면 대기 중인 반납이 재개될 수 있습니다.'),
 'PVE_TRANSPORT_UNCERTAIN': ('Proxmox에 연결할 수 없음', 'pve01 전원, 192.168.64.20 경로, 8006 서비스 및 인증서를 확인하세요. 전원이 꺼졌다고 단정할 수는 없습니다.'),
 'PVE_HTTP_ERROR': ('Proxmox API 요청 거부/오류', '토큰 권한·장비 작업·VM 잠금 상태를 확인하세요. 오류 발생 단계에 따라 안전 복구 지원 여부가 달라집니다.'),
 'HELPER_TRANSPORT_UNCERTAIN': ('Node Helper SSH 응답 없음', 'C 전원/네트워크, SSH 22, Helper 키와 known_hosts 설정을 확인하세요.'),
 'SERVER_UNAVAILABLE': ('장비가 예약/실행 가능한 상태가 아님', '관리 서버 연결과 120초 이내 정상 관측, 장비 점검 상태를 확인하세요.'),
 'INSUFFICIENT_SWITCH_TIME': ('최소 전환 시간 미충족', 'policy 명령과 최신 예약 가용성에서 전환 간격을 확인하세요. VM 준비 선행 시간은 별도 설정입니다.'),
 'REAL_RENTAL_NOT_APPROVED': ('실장비 승인 회원이 아님', '계정의 memberId가 MAIN real_rental_member_ids에 포함됐는지 확인하세요.'),
 'RESOURCE_LOCK_UNKNOWN': ('자원 소유권 미확인', '이전 대여의 VM/디스크/IP 및 공식 복구 이력을 확인하세요.'),
 'GPU_NOT_FREE': ('노드 자원 소유권 사용 중', 'GPU 미사용 구성에서도 노드 lease가 사용됩니다. 이전 반납 검증과 소유권 해제를 확인하세요.'),
 'VERSION_CONFLICT': ('화면/명령의 예약 버전이 오래됨', '새 상태를 조회한 뒤 동일한 의도인지 확인하고 다시 요청하세요.'),
 'GUEST_IP_UNCONFIRMED': ('게스트 IP 준비 확인 실패', 'QGA·cloud-init·ens18·할당 IP를 확인하세요. 반납 대기 상태에서 지원되는 복구 프로필이 있습니다.'),
 'TRANSPORT_UNCERTAIN': ('백엔드 통신 결과 불명', '백엔드 연결과 저장된 작업 단계를 확인하세요. clone/start 완료 PREPARE는 별도 복구 프로필이 있습니다.'),
 'BACKEND_DOWN': ('Windows 백엔드 응답 없음', 'DB와 backend 포트를 확인하세요. 중지 상태라면 start 명령으로 MAIN 서비스를 시작할 수 있습니다.'),
 'DATABASE_DOWN': ('메인 DB 응답 없음', 'PostgreSQL 25433과 메인 실행 상태를 확인하세요. DB 폴더를 새로 만들거나 지우지 마세요.'),
 'MANAGER_DOWN': ('관리 서버 응답 없음', '예약은 저장돼도 실제 작업 실행이 중단됩니다. start 명령으로 MAIN을 확인/시작하세요.'),
 'CREDENTIAL_APPLY_UNKNOWN': ('VM 암호 적용 상태 불명', '실제 적용 여부를 확인해야 접속 정보를 제공할 수 있습니다.'),
}


def explain(code):
    return EXPLANATIONS.get(code, (code or '상세 코드 없음', 'inspect 작업번호로 원본 상태와 지원되는 조치를 확인하세요.'))


def recovery_plan(operation, effects, local_jobs):
    """Only select a profile. The official offline CLI must still verify all evidence."""
    if not operation or operation.get('status')!='UNKNOWN':
        return None, '현재 UNKNOWN 실행이 아닙니다. 이미 복구된 과거 실패는 재복구하지 않습니다.'
    kind,reason=operation['type'],operation.get('reason')
    completed={e['step'] for e in effects if e['status']=='SUCCEEDED'}
    all_steps={e['step'] for e in effects}
    common=['--operation',operation['id'],'--expected-command',operation['command_id']]
    if kind=='START' and reason in {'HELPER_TASK_IN_PROGRESS','GUEST_IP_UNCONFIRMED'}:
        returns=[j for j in local_jobs if j.get('rentalId')==operation['rentalId'] and j.get('serverId')==operation['serverId']
                 and j.get('type')=='RETURN' and j.get('desiredRevision',-1)>operation['desiredRevision']
                 and j.get('stage') in {'BLOCKED','DEFERRED'} and j.get('operation_id') is None]
        if not returns:return None,'먼저 정상 반납 요청 또는 계약 만료로 RETURN 의도가 등록돼야 합니다. 이 명령은 새 반납을 만들지 않습니다.'
        target=max(returns,key=lambda j:j['job_id'])
        if reason=='HELPER_TASK_IN_PROGRESS' and all_steps==completed=={'quiesce'}:
            return {'script':'recover_start.py','args':common+['--return-job',str(target['job_id']),'--before-generation'],'kind':'START 세대 전환 거부 → 실패 확정 후 기존 RETURN 재개'},None
        if reason=='GUEST_IP_UNCONFIRMED' and all_steps==completed=={'quiesce','start'}:
            return {'script':'recover_start.py','args':common+['--return-job',str(target['job_id'])],'kind':'START IP 미확인 → 실패 확정 후 기존 RETURN 재개'},None
    if kind=='RETURN':
        if reason=='HELPER_TASK_IN_PROGRESS' and 'delete' in completed:
            return {'script':'recover_return.py','args':common+['--after-delete'],'kind':'VM 삭제 완료·나머지 정리 미완료'},None
        if reason=='PVE_HTTP_ERROR' and 'return-stop' in completed and 'delete' not in all_steps:
            return {'script':'recover_return.py','args':common,'kind':'정지 완료·삭제 미전송 RETURN'},None
    if kind=='PREPARE':
        if reason=='PVE_HTTP_ERROR' and not effects:
            return {'script':'recover_prepare.py','args':common,'kind':'복제 전 PREPARE'},None
        if reason=='TRANSPORT_UNCERTAIN' and all_steps==completed=={'clone','start'}:
            return {'script':'recover_prepare.py','args':common+['--after-start'],'kind':'clone/start 완료·백엔드 보고 중단 PREPARE'},None
    return None,'현재 오류/실행 단계에 맞는 자동 복구 프로필이 없습니다. 원인과 실제 자원을 확인해야 하며 잠금을 강제로 해제하지 않습니다.'


def retry_guard(job, operations, physical):
    if job.get('status')!='FAILED':return 'FAILED 상태의 작업만 명시적으로 재시도할 수 있습니다.'
    if job.get('rentalStatus') in {'RETURNED','CANCELLED'}:return '이미 종료된 계약입니다.'
    if job.get('desiredRevision')!=job.get('rentalRevision'):return '이전 의도의 작업입니다. 현재 revision의 작업을 확인하세요.'
    if any(o['serverId']==job['serverId'] and o['status'] in {'PENDING','RUNNING','UNKNOWN'} for o in operations):
        return '같은 장비의 실행 중/UNKNOWN 작업을 먼저 확인해야 합니다.'
    if physical.get('pve',{}).get('ok') is not True or physical.get('helper',{}).get('ok') is not True:
        return 'PVE와 Helper 연결을 먼저 복구하세요.'
    if physical['helper'].get('blockingTaskCount',physical['helper'].get('activeTaskCount',0)):return 'C의 실제 VM 변경 작업이 남아 있습니다.'
    return None
