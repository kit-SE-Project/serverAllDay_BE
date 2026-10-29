# 구현 ERD

최신 문서의 업무 대상 18개와 전역 VMID 할당 원장 1개, 10/12 추가한 회원·역할·세션·로그인 제한 6개를 구현했다. 총 25개 표이며 열의 실제 타입·제약은 Flyway SQL과 데이터 사전이 기준이다.

```mermaid
erDiagram
    accounts ||--o{ role_accounts : has
    roles ||--o{ role_accounts : grants
    accounts ||--|| board_users : identifies
    external_subject_binding ||--|| board_users : maps
    accounts ||--o{ auth_session : authenticates
    auth_login_throttle {
        text login_id PK
        int failures
        timestamptz blocked_until
    }
    category ||--o{ server_node : classifies
    server_node ||--o{ template_version : owns
    external_subject_binding ||--o{ rental : owns
    server_node ||--o{ rental : schedules
    rental ||--|{ rental_slot : contains
    rental ||--o{ vmid_allocation : reserves
    server_node ||--o{ vmid_allocation : hosts
    vmid_allocation ||--o| vm_instance : identifies
    vmid_allocation ||--o{ template_version : identifies
    rental ||--o| vm_instance : retains
    rental ||--o{ vm_credential : versions
    rental ||--o| resource_manifest : records
    rental ||--o{ ip_lease : reserves
    server_node ||--o| gpu_lease : controls
    rental o|--o{ gpu_lease : holds
    rental ||--o{ job : requests
    rental_slot o|--o{ job : targets
    rental ||--o{ rental_event : audits
    job o|--o{ rental_event : explains
    job ||--o{ return_verification : verifies
    return_verification ||--|{ verification_item : details
    external_subject_binding ||--o{ idempotency_record : retries
    external_subject_binding ||--o{ notification_outbox : receives
    metric_window {
        timestamptz window_start PK
        text metric PK
        numeric value
        int sample_count
    }
```

그림의 ‘계약에 슬롯 1개 이상’, ‘검증에 항목 1개 이상’은 서비스 규칙이다. FK만으로 최소 자식 수를 강제하지는 않는다. 예약 트랜잭션과 반납 완료 trigger가 실제 규칙을 보완한다. 서버의 active_template_version_id는 같은 서버 템플릿을 참조하는 복합 FK다.

핵심 제약: 시간 EXCLUDE, 계약·슬롯 서버 일치, 활성 전역 VMID, 활성 노드 IP, 서버별 RUNNING job 1개, 계약당 VM 최대 1개, ACTIVE/PENDING 암호 각각 최대 1개, 현재 검증 모두 PASS 전 반납·lease 해제 금지.
