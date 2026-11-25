# 공개 API 계약 — 김건우 연결용

**최신 프론트 연동 계약 0.5.0 / HTTP 52개:** 서버 정보 수정·논리 삭제, 대여 당시 서버 사양 snapshot, availability의 서버 시각·예약 종료 한도를 추가했다. 백엔드 자동 검사 87개, 새 API 실제 HTTP 검사 29개 통과. [요청서 답변·확정 동작](프론트_API_연동_요청서_답변_2026-10-14.md)을 먼저 확인한다. 실제 SEBoard 운영 인증·팀 프론트·실장비 공동 통합은 미완료이며 아래는 이전 구현·전달 기록이다.

**2026-10-14 현재 계약:** **0.4.0 / HTTP 50동작**. 권위 있는 전체 계약은 `openapi.json`, Postman은 `clients/Server_Allday.postman_collection.json`이다. 추가 worker 전용 GET `/api/internal/inventory`, `/api/internal/health-targets`; 작업 context에는 `server.inventorySource`, `inSlot`이 포함된다. 학생 JWT로 내부 API를 사용할 수 없다. 아래는 기존 서비스 API 설명이다.

2026-10-12 / 현재 계약 0.3.0. 발표용 기본 주소는 `http://127.0.0.1:18082`다. 로그인·갱신·발표 데이터 연결은 [발표 데모 안내](발표_데모_프론트_연결.md)를 먼저 읽는다. 기계용 계약은 `openapi.json`이다. 기존 고정 토큰 환경은 18080에서 유지한다.

## 공통

- `Authorization: Bearer <accessToken>` 사용. 발표 데모에서는 로그인으로 받은 JWT, 기존 18080 개발 환경에서는 학생 1001·1002/관리자 9001 고정 토큰이다. 실제 SEBoard 운영 JWT는 아직 연결하지 않았다.
- `/formLogin`은 폼 인코딩 입력이며 나머지 API는 JSON 입력·출력. 필드 이름은 camelCase, 시간은 ISO 8601과 명시적 오프셋. 날짜·시간대 정책은 `Asia/Seoul`.
- 예약·취소·반납·암호 재설정·관리 등록·재시도에는 `Idempotency-Key` 필수. 영문·숫자·`._:-`의 1–128자.
- 같은 사용자·경로·키 + 같은 입력은 기존 응답 반환. 다른 입력은 422 `IDEMPOTENCY_KEY_REUSED`.
- 키 유효기간은 이 구현에서 24시간. 만료 후 재사용은 새 요청으로 처리한다.
- 모든 응답은 `Cache-Control: no-store`, `X-Request-Id` 포함. 비밀 응답을 화면 공용 상태·콘솔·로컬 영구 저장소에 보관하지 않는다.
- CORS 기본 허용 출처는 `http://localhost:3000`. 프론트 실제 개발 포트에 맞춰 `CORS_ORIGIN` 설정.

## 화면별 경로

| 화면·목적 | 메서드·경로 | 성공 |
| --- | --- | --- |
| 현재 신원 | GET `/api/v1/me` | 200 |
| UI-01 분류 | GET `/api/v1/categories` | 200 배열 |
| UI-01 서버 목록 | GET `/api/v1/servers?categoryId=…` | 200 배열 |
| UI-02 가용 시간 | GET `/api/v1/servers/{id}/availability?from=…&to=…` | 200 |
| UI-03 미리보기 | POST `/api/v1/rental-previews` | 200, 저장 없음 |
| UI-03 신청 | POST `/api/v1/rentals` | 201 |
| UI-04 내 계약 | GET `/api/v1/rentals?limit=50&offset=0` | 200 배열 |
| UI-04 상세·진행 | GET `/api/v1/rentals/{id}` | 200 |
| UI-04 취소 | POST `/api/v1/rentals/{id}/cancel` | 200 또는 202 |
| UI-04 최종 반납 | POST `/api/v1/rentals/{id}/return` | 202, 종료 상태이면 200 |
| UI-04 암호 | GET `/api/v1/rentals/{id}/credential` | 200, 본인만 |
| UI-04 재설정 | POST `/api/v1/rentals/{id}/credential-resets` | 202 |
| UI-04 접속 정보 | GET `/api/v1/rentals/{id}/connection` | 200 |
| UI-04 이력 | GET `/api/v1/rentals/{id}/events` | 200 배열 |
| UI-04 반납 검사 | GET `/api/v1/rentals/{id}/return-verifications` | 200 배열 |
| UI-05 전체 대여 | GET `/api/v1/admin/rentals` | 200 배열 |
| UI-05 강제 반납 | POST `/api/v1/admin/rentals/{id}/force-return` | 202 |
| UI-05 감사 로그 | GET `/api/v1/admin/events?limit=100` | 200 배열 |
| 서버 관리 | POST `/api/v1/admin/categories`, `/api/v1/admin/servers` | 201 |
| 서버 관리 | PATCH `/api/v1/admin/servers/{id}/status` | 200 |
| 작업 관리 | POST `/api/v1/admin/jobs/{id}/retry` | 202 |
| 서비스 알림 | GET `/api/v1/notifications`, POST `/api/v1/notifications/{id}/read` | 200 |

조회 권한: 본인 계약 또는 관리자. 암호·접속 정보는 관리자라도 타인의 정보를 조회할 수 없다. 강제 반납은 관리자·사유 필수.

## 예약 입력

정확한 구간을 보내는 방식:

```json
{
  "serverId": 1,
  "purpose": "모델 학습",
  "slots": [
    {"startAt": "2026-10-08T08:00:00+09:00", "endAt": "2026-10-08T15:00:00+09:00"}
  ]
}
```

반복 규칙을 보내는 방식:

```json
{
  "serverId": 1,
  "purpose": "모델 학습",
  "rule": {
    "from": "2026-10-08",
    "to": "2026-10-15",
    "weekdays": ["MONDAY", "THURSDAY"],
    "bands": ["MORNING", "AFTERNOON"]
  }
}
```

`slots`와 `rule` 중 정확히 하나. 반복 날짜는 양끝 포함. MORNING 08–15, AFTERNOON 16–23, ALL_DAY 08–23. 같은 계약의 오전·오후는 08–23으로 병합해 중간 전환을 만들지 않는다. 여러 날의 비연속 이용은 여러 슬롯으로 보존한다.

원시 `slots`는 API의 정확한 구간 입력 경로로 제공한다. 전체 입력은 미래·양의 길이·최대 256개로 검증한다. 예약 창은 한국 날짜의 오늘을 포함한 달력 2개월이며, `오늘.plusMonths(2)`의 00:00이 `reservationHorizonAt` 종료 경계다. 시작은 이 경계 전이어야 하고 종료는 경계와 같을 수 있다. 2026-11-25에는 2027-01-24까지 선택할 수 있고, 1월 24일 장기 대여는 1월 25일 00:00에 종료할 수 있다. 반복 예약의 `to`도 마지막 선택 날짜를 넘을 수 없다.

미리보기 응답에는 `slots`, `canReserve`, `serverAvailable`, `conflicts`가 있다. `conflicts`는 충돌 시각과 사유를 포함하고 타인 member ID는 포함하지 않는다. 미리보기 성공은 자리 확보가 아니다.

신청 성공 예:

```json
{"id":1,"status":"RESERVED","version":0,"desiredRevision":0,"jobId":1,"slots":[{"startAt":"2026-10-07T23:00:00Z","endAt":"2026-10-08T06:00:00Z"}]}
```

201은 예약 저장 확정이다. VM READY·SSH 가능을 뜻하지 않는다. 실제 준비 결과는 상세·접속 API로 확인한다.

## 상태 변경 입력

취소·반납·재설정:

```json
{"expectedVersion":0,"reason":"이용 계획 변경"}
```

상세 조회에서 받은 현재 version을 보낸다. 강제 반납·작업 재시도는 reason 필수. 같은 멱등 요청은 원응답을 반환한다. 다른 요청이 이미 상태를 바꾸면 409 `VERSION_CONFLICT` 후 다시 조회한다.

자원이 생기기 전 확실히 실행되지 않은 RESERVED 취소만 CANCELLED로 즉시 종료한다. 준비가 시작되었거나 자원을 확인한 계약은 RETURNING으로 넘어가 실제 정리가 필요하다.

## 화면 상태

| 계약 상태 | 화면 의미 |
| --- | --- |
| RESERVED | 예약 저장, 준비 전 |
| PROVISIONING | worker가 준비를 가져감 |
| READY | 준비 보고 성공, 이용 시간·접근 조건 별도 |
| ACTIVE | 슬롯 안에서 준비·접근 개방 보고 확인 |
| RETAINED | 비연속 슬롯 사이 VM·디스크 보존 |
| RETURNING | 반납 중. 실패·UNKNOWN이면 이 상태 유지 |
| RETURNED | 현재 반납 시도의 필수 검증 모두 PASS |
| CANCELLED | 자원 생성 전 취소. 최신 enum에 추가한 제안값 |

job·VM·슬롯의 상태를 계약 상태와 혼합하지 않는다. 상세의 `reasonCode`, VM 관측 시각, job 상태를 함께 표시한다. 암호 적용 UNKNOWN이면 계약 상태만 보고 접속 가능으로 표시하지 않는다.

접속 API의 `available=false`는 준비 전·시간 밖·오래된 관측·불명확한 암호·경로 미설정 등을 뜻한다. 실제 주소를 수령하기 전에는 임의 SSH 명령을 생성하지 않는다. Jupyter는 SSH 로컬 터널 방식이다.

## 오류

```json
{"status":409,"code":"SLOT_CONFLICT","message":"다른 예약과 시간이 겹칩니다.","requestId":"…"}
```

| HTTP | 대표 코드 | 처리 |
| --- | --- | --- |
| 401 | UNAUTHENTICATED | 개발 인증 토큰 확인 |
| 403 | FORBIDDEN, CREDENTIAL_BLOCKED | 권한 안내 |
| 404 | NOT_FOUND | 삭제·존재 여부 재확인 |
| 409 | SLOT_CONFLICT, INSUFFICIENT_SWITCH_TIME | 시간 재선택 |
| 409 | VERSION_CONFLICT | 현재 상세 재조회 |
| 409 | CREDENTIAL_NOT_READY, CREDENTIAL_STATE_UNKNOWN | 적용·복구 대기 |
| 422 | INVALID_INPUT, IDEMPOTENCY_KEY_REUSED | 입력 또는 키 교정 |
| 503 | SERVER_UNAVAILABLE, DATABASE_UNAVAILABLE, AUTH_NOT_CONFIGURED | 상태·설정 확인 및 재시도 안내 |
| 500 | DATABASE_ERROR, INTERNAL_ERROR | requestId로 개발 로그 확인 |

입력 오류를 422로 통일한 것은 이번 구현 기준이다. 기존 문서의 400/422 구분과 함께 팀이 확인해야 한다. 비밀번호 재조회 응답은 일반 목록·감사·알림·멱등 원응답에 저장하지 않는다.

## 0.2.0 추가 경로

| 메서드·경로 | 권한 | 입력 | 성공 |
| --- | --- | --- | --- |
| GET `/api/v1/admin/servers` | 관리자 | 없음 | 200 장비 설정 배열 |
| PATCH `/api/v1/admin/servers/{id}/configuration` | 관리자 | Inventory, version·사유 | 200 |
| POST `/api/v1/admin/servers/{id}/templates` | 관리자 | TemplateInput, 멱등 키 | 201 |
| POST `/api/internal/servers/{id}/observation` | worker | ServerObservation | 200 |
| POST `/api/internal/lifecycle/tick` | worker | 본문 없음 | 200 |
| GET `/api/internal/jobs/{id}/context` | worker | workerId·commandId query | 200 |
| POST `/api/internal/jobs/{id}/resources` | worker | Allocate | 200 |
| POST `/api/internal/jobs/{id}/manifest` | worker | ManifestInput | 200 |
| POST `/api/internal/jobs/{id}/failure` | worker | Failure | 200 |
| POST `/api/v1/admin/jobs/{id}/reconcile` | 관리자 | Reconcile, version·사유 | 200 |
| POST `/api/internal/rentals/{id}/health` | worker | VmHealth | 200 |

입력 필드·응답 필드는 OpenAPI의 71개 schema, Postman 호출 묶음에서 확인한다. 모든 43개 HTTP 동작에 성공·오류 응답 구조를 정의했다. 실제 로컬 응답 15개와 공통 mock 12개를 이 계약으로 검증했다. 자세한 호출 순서는 서비스_수명주기_연결.md를 따른다.

추가 409 코드: INVENTORY_NOT_CONFIGURED, INVENTORY_IN_USE, SUBNET_OVERLAP, TEMPLATE_NOT_APPROVED, VMID_POOL_EXHAUSTED, IP_POOL_EXHAUSTED, GPU_NOT_FREE, PRIOR_JOB_REQUIRED, PREPARATION_NOT_READY, OUTSIDE_SLOT, CONTRACT_EXPIRED, STALE_COMMAND, STALE_GENERATION, STALE_OBSERVATION, WORKER_LEASE_INVALID, HOST_KEY_CHANGED, LEASE_STILL_VALID. 실패 원장과 실제 Agent 상태를 확인하고 재시도하며 자원 상태를 임의로 FREE로 만들지 않는다.
