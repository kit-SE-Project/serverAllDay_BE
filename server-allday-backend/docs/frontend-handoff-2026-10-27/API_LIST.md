> 2026-10-27 현재 모드 REAL_TEST. 장비 ID=57, nodeName=pve01. mode 응답에 REAL_TEST가 추가됐고 API 경로 36개는 유지된다.

# 프론트 API 전체 목록 — 2026-10-23

계약 **0.5.0**, **36개**. 기본 주소: `https://herbal-ribcage-basics.ngrok-free.dev`. 공통 인증·사용 순서는 [README.md](README.md), 전체 응답 모델은 [OpenAPI](frontend-openapi.json)를 따른다.

아래 JWT는 로그인 accessToken이다. worker 토큰을 사용하지 않는다. `Idempotency-Key`는 필요 여부를 별도로 표시했다.

## 상태 확인 — 1개

| 메서드 | 경로 | 용도 | 인증 | 멱등 키 | 성공 응답 |
| --- | --- | --- | --- | --- | --- |
| GET | `/health` | DB 실행 확인. 실제 VM 검증 완료를 뜻하지 않음 | 없음 | 불필요 | 200 Health |

## 로그인·회원 — 4개

| 메서드 | 경로 | 용도 | 인증 | 멱등 키 | 성공 응답 |
| --- | --- | --- | --- | --- | --- |
| POST | `/formLogin` | SEBoard 형태의 데모 폼 로그인 | 없음 | 불필요 | 200 TokenPair |
| POST | `/refresh` | 갱신 토큰 회전·이전 토큰 재사용 거부 | 없음 | 불필요 | 200 TokenPair |
| POST | `/logoutProc` | 현재 로그인 세션 폐기 | 사용자 JWT | 불필요 | 200 LogoutResult |
| GET | `/mypage` | 현재 회원·복수 역할·내부 ID 조회 | 사용자 JWT | 불필요 | 200 DemoProfile |

## 학생·공통 화면 — 15개

| 메서드 | 경로 | 용도 | 인증 | 멱등 키 | 성공 응답 |
| --- | --- | --- | --- | --- | --- |
| GET | `/api/v1/me` | 개발 인증 주체 확인 | 사용자 JWT | 불필요 | 200 Actor |
| GET | `/api/v1/categories` | 카테고리 목록 | 사용자 JWT | 불필요 | 200 Category[] |
| GET | `/api/v1/servers` | 서버 목록 | 사용자 JWT | 불필요 | 200 Server[] |
| GET | `/api/v1/servers/{id}/availability` | 예약 차단 구간 | 사용자 JWT | 불필요 | 200 Availability |
| POST | `/api/v1/rental-previews` | 예약 미리보기 — 저장 없음 | 사용자 JWT | 불필요 | 200 Preview |
| POST | `/api/v1/rentals` | 예약 확정 — VM 준비 완료와 구분 | 사용자 JWT | 필수 | 201 ReservationCreated |
| GET | `/api/v1/rentals` | 내 계약 목록 | 사용자 JWT | 불필요 | 200 RentalListItem[] |
| GET | `/api/v1/rentals/{id}` | 계약·슬롯·작업·VM 상태 | 사용자 JWT | 불필요 | 200 RentalDetail |
| POST | `/api/v1/rentals/{id}/cancel` | 예약 취소 | 사용자 JWT | 필수 | 202 RentalChanged; 200 RentalChanged |
| POST | `/api/v1/rentals/{id}/return` | 최종 반납 접수 | 사용자 JWT | 필수 | 202 RentalChanged; 200 RentalChanged |
| POST | `/api/v1/rentals/{id}/credential-resets` | 암호 재설정 접수 | 사용자 JWT | 필수 | 202 RentalChanged |
| GET | `/api/v1/rentals/{id}/credential` | 본인 적용 완료 암호 재조회 | 사용자 JWT | 불필요 | 200 Credential |
| GET | `/api/v1/rentals/{id}/connection` | 시간·관측·접근 경로 검증 후 접속 안내 | 사용자 JWT | 불필요 | 200 Connection |
| GET | `/api/v1/rentals/{id}/events` | 감사 타임라인 | 사용자 JWT | 불필요 | 200 Event[] |
| GET | `/api/v1/rentals/{id}/return-verifications` | 항목별 반납 검증 | 사용자 JWT | 불필요 | 200 VerificationDetail[] |

## 알림 — 2개

| 메서드 | 경로 | 용도 | 인증 | 멱등 키 | 성공 응답 |
| --- | --- | --- | --- | --- | --- |
| GET | `/api/v1/notifications` | 내 서비스 알림 | 사용자 JWT | 불필요 | 200 Notification[] |
| POST | `/api/v1/notifications/{id}/read` | 본인 알림 읽음 | 사용자 JWT | 불필요 | 200 NotificationRead |

## 관리자 화면 — 13개

| 메서드 | 경로 | 용도 | 인증 | 멱등 키 | 성공 응답 |
| --- | --- | --- | --- | --- | --- |
| GET | `/api/v1/admin/rentals` | 관리자 전체 계약 목록 | ADMIN JWT | 불필요 | 200 RentalListItem[] |
| POST | `/api/v1/admin/rentals/{id}/force-return` | 관리자 사유 필수 강제 반납 | ADMIN JWT | 필수 | 202 RentalChanged; 200 RentalChanged |
| POST | `/api/v1/admin/categories` | 카테고리 등록 | ADMIN JWT | 필수 | 201 CategoryCreated |
| POST | `/api/v1/admin/servers` | 서버 등록 — 최초 UNKNOWN | ADMIN JWT | 필수 | 201 ServerCreated |
| GET | `/api/v1/admin/servers` | 관리자 장비·자원 pool 조회 | ADMIN JWT | 불필요 | 200 AdminServer[] |
| PATCH | `/api/v1/admin/servers/{id}/status` | 점검·격리·상태 변경 | ADMIN JWT | 불필요 | 200 ServerChanged |
| POST | `/api/v1/admin/jobs/{id}/retry` | 현재 의도의 실패 작업 재시도 | ADMIN JWT | 필수 | 202 RetryResult |
| GET | `/api/v1/admin/events` | 관리자 감사 로그 | ADMIN JWT | 불필요 | 200 AdminEvent[] |
| PATCH | `/api/v1/admin/servers/{id}` | 서버 표시 정보 전체 편집. 진행 대여 중 표시명만 변경 | ADMIN JWT | 불필요 | 200 Server |
| DELETE | `/api/v1/admin/servers/{id}` | 서버 등록 논리 삭제. 물리 장비·VM 변경 없음 | ADMIN JWT | 필수 | 204 본문 없음 |
| PATCH | `/api/v1/admin/servers/{id}/configuration` | 실제 장비 자원·접속 설정. 활성 대여 자원 존재 시 변경 금지 | ADMIN JWT | 불필요 | 200 ConfiguredResult |
| POST | `/api/v1/admin/servers/{id}/templates` | 관리자 검증 템플릿 승인·활성화 | ADMIN JWT | 필수 | 201 TemplateCreated |
| POST | `/api/v1/admin/jobs/{id}/reconcile` | 만료·이전 의도의 실행 작업에 실제 종료 확인을 반영 | ADMIN JWT | 불필요 | 200 ReconcileResult |

## 연결 보조 — 1개

| 메서드 | 경로 | 용도 | 인증 | 멱등 키 | 성공 응답 |
| --- | --- | --- | --- | --- | --- |
| GET | `/api/v1/demo/scenarios` | 현재 모드·본인 계약·장비 목록 조회 | 사용자 JWT | 불필요 | 200 DemoScenarios |

## API별 요청 상세

`{id}`는 해당 서버·계약·작업·알림의 숫자 ID다. JSON 본문의 추가 필드는 허용하지 않는다.

### `GET /health`

DB 실행 확인. 실제 VM 검증 완료를 뜻하지 않음

- 인증: 없음.
- 성공: 200 Health.

- 본문: 없음.

### `GET /api/v1/me`

개발 인증 주체 확인

- 인증: 사용자 JWT.
- 성공: 200 Actor.

- 본문: 없음.
- `/mypage`와 모델이 다르다. memberId·role·authorities·rentalEligible 등은 Actor 모델을 따른다.

### `GET /api/v1/categories`

카테고리 목록

- 인증: 사용자 JWT.
- 성공: 200 Category[].

- 본문: 없음.

### `GET /api/v1/servers`

서버 목록

- 인증: 사용자 JWT.
- 성공: 200 Server[].

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| query | `categoryId` | 아니오 | integer; minimum=1, format=int64 |

- 본문: 없음.

### `GET /api/v1/servers/{id}/availability`

예약 차단 구간

- 인증: 사용자 JWT.
- 성공: 200 Availability.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |
| query | `from` | 예 | string; format=date-time |
| query | `to` | 예 | string; format=date-time |

- 본문: 없음.

### `POST /api/v1/rental-previews`

예약 미리보기 — 저장 없음

- 인증: 사용자 JWT.
- 성공: 200 Preview.

- 본문 Content-Type: `application/json`.
- 본문 모델: `Reservation`. 아래 본문 필드 정의 참고.

### `POST /api/v1/rentals`

예약 확정 — VM 준비 완료와 구분

- 인증: 사용자 JWT.
- 성공: 201 ReservationCreated.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `Reservation`. 아래 본문 필드 정의 참고.

### `GET /api/v1/rentals`

내 계약 목록

- 인증: 사용자 JWT.
- 성공: 200 RentalListItem[].

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| query | `limit` | 아니오 | integer; minimum=1, maximum=100, default=50, format=int64 |
| query | `offset` | 아니오 | integer; minimum=0, default=0, format=int64 |

- 본문: 없음.

### `GET /api/v1/rentals/{id}`

계약·슬롯·작업·VM 상태

- 인증: 사용자 JWT.
- 성공: 200 RentalDetail.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문: 없음.

### `POST /api/v1/rentals/{id}/cancel`

예약 취소

- 인증: 사용자 JWT.
- 성공: 202 RentalChanged; 200 RentalChanged.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `Change`. 아래 본문 필드 정의 참고.

### `POST /api/v1/rentals/{id}/return`

최종 반납 접수

- 인증: 사용자 JWT.
- 성공: 202 RentalChanged; 200 RentalChanged.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `Change`. 아래 본문 필드 정의 참고.

### `POST /api/v1/rentals/{id}/credential-resets`

암호 재설정 접수

- 인증: 사용자 JWT.
- 성공: 202 RentalChanged.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `Change`. 아래 본문 필드 정의 참고.

### `GET /api/v1/rentals/{id}/credential`

본인 적용 완료 암호 재조회

- 인증: 사용자 JWT.
- 성공: 200 Credential.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문: 없음.

### `GET /api/v1/rentals/{id}/connection`

시간·관측·접근 경로 검증 후 접속 안내

- 인증: 사용자 JWT.
- 성공: 200 Connection.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문: 없음.

### `GET /api/v1/rentals/{id}/events`

감사 타임라인

- 인증: 사용자 JWT.
- 성공: 200 Event[].

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문: 없음.

### `GET /api/v1/rentals/{id}/return-verifications`

항목별 반납 검증

- 인증: 사용자 JWT.
- 성공: 200 VerificationDetail[].

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문: 없음.

### `GET /api/v1/admin/rentals`

관리자 전체 계약 목록

- 인증: ADMIN JWT.
- 성공: 200 RentalListItem[].

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| query | `limit` | 아니오 | integer; minimum=1, maximum=100, default=50, format=int64 |
| query | `offset` | 아니오 | integer; minimum=0, default=0, format=int64 |

- 본문: 없음.

### `POST /api/v1/admin/rentals/{id}/force-return`

관리자 사유 필수 강제 반납

- 인증: ADMIN JWT.
- 성공: 202 RentalChanged; 200 RentalChanged.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `Change`. 아래 본문 필드 정의 참고.
- 공통 Change 모델에서 선택인 reason도 이 API에서는 필수다.

### `POST /api/v1/admin/categories`

카테고리 등록

- 인증: ADMIN JWT.
- 성공: 201 CategoryCreated.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `CategoryInput`. 아래 본문 필드 정의 참고.

### `POST /api/v1/admin/servers`

서버 등록 — 최초 UNKNOWN

- 인증: ADMIN JWT.
- 성공: 201 ServerCreated.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `ServerInput`. 아래 본문 필드 정의 참고.

### `GET /api/v1/admin/servers`

관리자 장비·자원 pool 조회

- 인증: ADMIN JWT.
- 성공: 200 AdminServer[].

- 본문: 없음.

### `PATCH /api/v1/admin/servers/{id}/status`

점검·격리·상태 변경

- 인증: ADMIN JWT.
- 성공: 200 ServerChanged.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문 Content-Type: `application/json`.
- 본문 모델: `ServerStatus`. 아래 본문 필드 정의 참고.

### `POST /api/v1/admin/jobs/{id}/retry`

현재 의도의 실패 작업 재시도

- 인증: ADMIN JWT.
- 성공: 202 RetryResult.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `Change`. 아래 본문 필드 정의 참고.

### `GET /api/v1/admin/events`

관리자 감사 로그

- 인증: ADMIN JWT.
- 성공: 200 AdminEvent[].

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| query | `limit` | 아니오 | integer; minimum=1, maximum=200, default=100, format=int64 |

- 본문: 없음.

### `GET /api/v1/notifications`

내 서비스 알림

- 인증: 사용자 JWT.
- 성공: 200 Notification[].

- 본문: 없음.

### `POST /api/v1/notifications/{id}/read`

본인 알림 읽음

- 인증: 사용자 JWT.
- 성공: 200 NotificationRead.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문: 없음.

### `PATCH /api/v1/admin/servers/{id}`

서버 표시 정보 전체 편집. 진행 대여 중 표시명만 변경

- 인증: ADMIN JWT.
- 성공: 200 Server.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문 Content-Type: `application/json`.
- 본문 모델: `ServerEdit`. 아래 본문 필드 정의 참고.

### `DELETE /api/v1/admin/servers/{id}`

서버 등록 논리 삭제. 물리 장비·VM 변경 없음

- 인증: ADMIN JWT.
- 성공: 204 본문 없음.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `ServerDelete`. 아래 본문 필드 정의 참고.
- JSON 본문과 Idempotency-Key를 함께 보낸다. 204 응답에서는 JSON을 파싱하지 않는다.

### `PATCH /api/v1/admin/servers/{id}/configuration`

실제 장비 자원·접속 설정. 활성 대여 자원 존재 시 변경 금지

- 인증: ADMIN JWT.
- 성공: 200 ConfiguredResult.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문 Content-Type: `application/json`.
- 본문 모델: `Inventory`. 아래 본문 필드 정의 참고.

### `POST /api/v1/admin/servers/{id}/templates`

관리자 검증 템플릿 승인·활성화

- 인증: ADMIN JWT.
- 성공: 201 TemplateCreated.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |
| header | `Idempotency-Key` | 예 | string; pattern=^[A-Za-z0-9._:-]{1,128}$ |

- 본문 Content-Type: `application/json`.
- 본문 모델: `TemplateInput`. 아래 본문 필드 정의 참고.

### `POST /api/v1/admin/jobs/{id}/reconcile`

만료·이전 의도의 실행 작업에 실제 종료 확인을 반영

- 인증: ADMIN JWT.
- 성공: 200 ReconcileResult.

| 위치 | 이름 | 필수 | 타입·제약 |
| --- | --- | --- | --- |
| path | `id` | 예 | integer; minimum=1, format=int64 |

- 본문 Content-Type: `application/json`.
- 본문 모델: `Reconcile`. 아래 본문 필드 정의 참고.
- 운영 복구용이다. 실제 작업 종료·접속 차단 근거 없이 terminalConfirmed/accessBlocked를 true로 보내지 않는다.

### `POST /formLogin`

SEBoard 형태의 데모 폼 로그인

- 인증: 없음.
- 성공: 200 TokenPair.

- 본문 Content-Type: `application/x-www-form-urlencoded`.
- 본문 모델: `LoginForm`. 아래 본문 필드 정의 참고.

### `POST /refresh`

갱신 토큰 회전·이전 토큰 재사용 거부

- 인증: 없음.
- 성공: 200 TokenPair.

- 본문 Content-Type: `application/json`.
- 본문 모델: `RefreshInput`. 아래 본문 필드 정의 참고.

### `POST /logoutProc`

현재 로그인 세션 폐기

- 인증: 사용자 JWT.
- 성공: 200 LogoutResult.

- 본문 Content-Type: `application/json`.
- 본문 모델: `RefreshInput`. 아래 본문 필드 정의 참고.

### `GET /mypage`

현재 회원·복수 역할·내부 ID 조회

- 인증: 사용자 JWT.
- 성공: 200 DemoProfile.

- 본문: 없음.

### `GET /api/v1/demo/scenarios`

현재 모드·본인 계약·장비 목록 조회

- 인증: 사용자 JWT.
- 성공: 200 DemoScenarios.

- 본문: 없음.

## 본문 필드 정의

필수는 모델 공통 기준이다. 예약은 slots/rule 중 정확히 하나, 강제 반납은 reason 필수 등 API별 추가 조건을 함께 적용한다.

### CategoryInput

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `name` | 예 | string | minLength=1; maxLength=100 |
| `description` | 아니오 | string | maxLength=2000 |

### Change

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `expectedVersion` | 예 | integer | minimum=0; format=int64 |
| `reason` | 아니오 | string | maxLength=500 |

### Inventory

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `expectedVersion` | 예 | integer | minimum=0; format=int64 |
| `vmSubnet` | 예 | string |  |
| `ipPoolStart` | 예 | string | format=ipv4 |
| `ipPoolEnd` | 예 | string | format=ipv4 |
| `vmidStart` | 예 | integer | minimum=100; maximum=999999999; format=int64 |
| `vmidEnd` | 예 | integer | minimum=100; maximum=999999999; format=int64 |
| `gpuEnabled` | 아니오 | boolean | 생략 시 true. 현재 장비는 false |
| `gpuMappingRef` | 조건부 | string 또는 null | true이면 mapping 이름 필수, false이면 null |
| `publicSshHost` | 예 | string | pattern=^[A-Za-z0-9.-]{1,253}$ |
| `publicSshPort` | 예 | integer | minimum=1; maximum=65535; format=int64 |
| `reason` | 예 | string | minLength=1; maxLength=500 |

### LoginForm

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `username` | 예 | string | minLength=1; maxLength=254 |
| `password` | 예 | string | minLength=1; maxLength=256 |
| `largeLogin` | 아니오 | boolean | default=False |

### Reconcile

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `expectedVersion` | 예 | integer | minimum=0; format=int64 |
| `commandId` | 예 | string | minLength=1 |
| `observedAt` | 예 | string | format=date-time |
| `terminalConfirmed` | 예 | boolean |  |
| `accessBlocked` | 예 | boolean |  |
| `operationId` | 예 | string | minLength=1; maxLength=200 |
| `reason` | 예 | string | minLength=1; maxLength=500 |

### RefreshInput

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `refreshToken` | 예 | string | minLength=1; maxLength=8192 |

### Reservation

slots와 rule 중 정확히 하나. rule의 날짜는 양끝 포함. 시간대 Asia/Seoul, MORNING 08–15, AFTERNOON 16–23. 현재부터 달력 2개월 정책은 팀 확인이 필요한 구현 기준.

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `serverId` | 예 | integer | minimum=1; format=int64 |
| `purpose` | 예 | string | minLength=1; maxLength=2000 |
| `slots` | 아니오 | Slot[] | minItems=1; maxItems=256; slots/rule 중 하나만 필수 |
| `rule` | 아니오 | Rule | slots/rule 중 하나만 필수 |

### Rule

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `from` | 예 | string | format=date |
| `to` | 예 | string | format=date |
| `weekdays` | 예 | string[] | minItems=1; maxItems=7 |
| `bands` | 예 | string[] | minItems=1; maxItems=3 |

### ServerDelete

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `expectedVersion` | 예 | integer | minimum=0; format=int64 |
| `reason` | 예 | string | minLength=1; maxLength=500 |

### ServerEdit

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `categoryId` | 예 | integer | minimum=1; format=int64 |
| `displayName` | 예 | string | minLength=1; maxLength=100 |
| `cpuModel` | 예 | string | minLength=1; maxLength=200 |
| `memoryGb` | 예 | integer | minimum=1; maximum=2147483647; format=int32 |
| `gpuModel` | 예 | string | minLength=1; maxLength=200 |
| `expectedVersion` | 예 | integer | minimum=0; format=int64 |
| `reason` | 예 | string | minLength=1; maxLength=500 |

### ServerInput

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `categoryId` | 예 | integer | minimum=1; format=int64 |
| `displayName` | 예 | string | minLength=1; maxLength=100 |
| `nodeName` | 예 | string | pattern=^[A-Za-z0-9_-]{1,100}$ |
| `cpuModel` | 예 | string | minLength=1; maxLength=200 |
| `memoryGb` | 예 | integer | minimum=1; maximum=2147483647; format=int32 |
| `gpuModel` | 예 | string | minLength=1; maxLength=200 |

### ServerStatus

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `expectedVersion` | 예 | integer | minimum=0; format=int64 |
| `status` | 예 | string | enum=AVAILABLE, MAINTENANCE, QUARANTINED, UNKNOWN |
| `reason` | 예 | string | minLength=1; maxLength=500 |

### Slot

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `startAt` | 예 | string | format=date-time |
| `endAt` | 예 | string | format=date-time |

### TemplateInput

| 필드 | 필수 | 타입 | 제약·설명 |
| --- | --- | --- | --- |
| `expectedVersion` | 예 | integer | minimum=0; format=int64 |
| `templateVmid` | 예 | integer | minimum=100; maximum=999999999; format=int64 |
| `imageHash` | 예 | string | minLength=1; maxLength=200 |
| `driverVersion` | 예 | string | minLength=1; maxLength=200 |
| `reason` | 예 | string | minLength=1; maxLength=500 |

## 주요 응답 모델의 필드

nullable·필수·enum 및 중첩 상세는 OpenAPI를 따른다. 아래는 화면 매핑을 위한 요약이다.

| 모델 | 필드 |
| --- | --- |
| TokenPair | `accessToken`, `refreshToken` |
| DemoProfile | `accountId`, `userId`, `memberId`, `nickname`, `email`, `roles`, `rentalEligible`, `mode` |
| Actor | `memberId`, `role`, `authorities`, `rentalEligible` |
| Category | `id`, `name`, `description`, `version` |
| Server | `id`, `categoryId`, `displayName`, `nodeName`, `cpuModel`, `memoryGb`, `gpuModel`, `status`, `observedStatus`, `observedAt`, `inventorySource`, `version`, `reservationAllowed` |
| AdminServer | `id`, `categoryId`, `displayName`, `nodeName`, `cpuModel`, `memoryGb`, `gpuModel`, `status`, `observedStatus`, `observedAt`, `inventorySource`, `version`, `subnetAddress`, `subnetPrefix`, `ipPoolStart`, `ipPoolEnd`, `vmidStart`, `vmidEnd`, `gpuEnabled`, `gpuMappingRef`, `activeTemplateVersionId`, `publicSshHost`, `publicSshPort`, `statusReason`, `changedBy`, `changedAt` |
| Availability | `serverId`, `from`, `to`, `reservationAllowed`, `inventorySource`, `blockedSlots`, `minimumSwitchSeconds`, `serverNow`, `reservationHorizonAt` |
| Preview | `serverId`, `slots`, `canReserve`, `serverAvailable`, `conflicts`, `horizonPolicy`, `minimumSwitchSeconds` |
| ReservationCreated | `id`, `status`, `version`, `desiredRevision`, `jobId`, `slots` |
| RentalListItem | `id`, `memberId`, `serverId`, `status`, `retainedReason`, `contractStart`, `contractEnd`, `purpose`, `desiredRevision`, `reasonCode`, `version`, `createdAt`, `serverSnapshot`, `serverName` |
| RentalDetail | `id`, `memberId`, `serverId`, `status`, `retainedReason`, `contractStart`, `contractEnd`, `purpose`, `desiredRevision`, `reasonCode`, `version`, `createdAt`, `serverSnapshot`, `slots`, `jobs`, `vm` |
| RentalChanged | `id`, `status`, `version`, `desiredRevision`, `jobId`, `credentialVersion` |
| ConnectionClosed | `available`, `reason` |
| ConnectionOpen | `available`, `host`, `port`, `username`, `hostKeyFingerprint`, `sshCommand`, `jupyterTunnelCommand`, `jupyterUrl` |
| Credential | `username`, `credentialVersion`, `password` |
| Notification | `id`, `eventKey`, `payload`, `deliveredAt`, `readAt` |
| ServerSnapshot | `id`, `categoryId`, `categoryName`, `displayName`, `nodeName`, `cpuModel`, `memoryGb`, `gpuModel`, `capturedAt`, `origin` |
| Error | `status`, `code`, `message`, `requestId` |
