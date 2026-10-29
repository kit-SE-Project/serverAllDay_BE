# Server Allday 프론트 API 연동 안내

작성·접속 확인: **2026-10-23**, API 계약: **0.5.0**.

전체 백엔드 API 52개 중 **프론트용 36개**를 정리했다. 관리자 화면 API도 포함한다. 관리 서버 전용 `/api/internal/**` 16개는 이번 프론트 목록에서 제외했다. 프론트는 사용자 로그인 JWT를 사용한다.

## 1. 연결 주소와 전달 파일

```text
https://herbal-ribcage-basics.ngrok-free.dev
```

위 주소를 API 기본 주소로 사용한다. ngrok 주소 자체가 프론트 웹 페이지를 제공하지는 않는다. 프론트는 별도로 실행하고 해당 주소의 API를 호출한다. 맥의 백엔드·DB·ngrok이 실행 중이어야 한다.

| 파일 | 내용 |
| --- | --- |
| [API_LIST.md](API_LIST.md) | 36개 전체 목록, 메서드·경로·권한·파라미터·본문·성공 응답 |
| [frontend-openapi.json](frontend-openapi.json) | 요청·응답 전체 모델을 포함한 프론트 전용 OpenAPI |
| [frontend.postman_collection.json](frontend.postman_collection.json) | 실제 HTTPS 기본 주소가 설정된 프론트 전용 36개 요청 |
| [demo-api.js](demo-api.js) | 로그인·갱신·로그아웃·ngrok 헤더가 구현된 브라우저 클라이언트 |
| [connection-checks.json](connection-checks.json) | 이번 접속 검사 결과. 실제 로그인 토큰·학생 VM 암호 제외 |

OpenAPI와 Postman은 파일을 Import해서 사용한다. 현재 별도 Swagger UI 주소는 제공하지 않는다. Postman은 로그인 요청부터 수동으로 실행한다. 전체 Runner 실행은 예약·관리자 변경 요청까지 호출하므로 연결 확인 용도로 사용하지 않는다.

## 2. 현재 확인한 상태

- 공개 HTTPS `/health`: HTTP 200, 백엔드·DB UP.
- 공개 HTTPS 데모 로그인: HTTP 200, 토큰 발급 정상.
- 공개 HTTPS `/mypage`: HTTP 200.
- 로그인 후 카테고리 목록: HTTP 200, 2개.
- 로그인 후 서버 목록: HTTP 200, **8개**.
- 로그인 없이 서버 목록 조회: HTTP 401. 서버 목록이 비었다고 처리하지 말고 로그인 필요 상태를 표시한다.
- 검사에 사용한 로그인 세션은 로그아웃했다.

프론트 화면 렌더링은 아직 확인하지 않았다. CORS 검사는 아래 localhost 출처들을 대상으로 수행했다. 실제 Windows·Proxmox·GPU 통합 완료를 뜻하지 않으며 현재 발표용 DEMO 인증이다.

## 3. 필수 헤더·CORS

ngrok API 요청에는 로그인·갱신을 포함해 다음 헤더를 붙인다.

```http
ngrok-skip-browser-warning: true
```

로그인 후에는 `/refresh`, `/health`를 제외한 보호 API에 access 토큰을 보낸다. `/formLogin`은 토큰 없이 호출한다.

```http
Authorization: Bearer <accessToken>
```

JSON 본문이 있는 요청에는 `Content-Type: application/json`을 사용한다. **로그인은 예외**이며 `application/x-www-form-urlencoded`다. 쿠키 인증 방식이 아니므로 `credentials: 'include'`를 설정하지 않는다.

현재 확인한 허용 프론트 출처:

```text
http://localhost:3000
http://127.0.0.1:3000
http://localhost:3001
http://127.0.0.1:3001
http://localhost:5173
http://127.0.0.1:5173
```

Vercel·다른 포트·LAN IP 등 다른 출처를 사용한다면 **프론트 브라우저 주소의 origin**을 백엔드 담당자에게 전달해 CORS 설정에 추가한다. ngrok 백엔드 주소를 프론트 origin 대신 넣지 않는다. 허용 요청 헤더는 `Authorization`, `Content-Type`, `Idempotency-Key`, `ngrok-skip-browser-warning`이며 응답에서 `X-Request-Id`, `Location`을 읽을 수 있다.

## 4. 로그인·인증

| 테스트 계정 | 용도 |
| --- | --- |
| `junseok@demo.local` | 기본 발표 회원 |
| `student2@demo.local` | 타인 예약 접근 차단 시험 |
| `admin@demo.local` | 관리자 화면 |
| `guest@demo.local` | 대여 자격 없음: 예약 403 시험 |
| `suspended@demo.local` | 정지 계정: 로그인 거부 시험 |

공개 DEMO 계정 암호는 모두 `Demo1234!`다. 운영 회원 계정이 아니다.

```http
POST /formLogin
Content-Type: application/x-www-form-urlencoded
ngrok-skip-browser-warning: true

username=junseok%40demo.local&password=Demo1234%21&largeLogin=false
```

응답은 별도 `data` 봉투 없이 다음 객체다. 아래 토큰은 형식 설명용 자리 표시다.

```json
{
  "accessToken": "<로그인으로 발급받은 값>",
  "refreshToken": "<로그인으로 발급받은 값>"
}
```

- 회원 정보: `GET /mypage`. `roles` 배열의 `ROLE_ADMIN`, `rentalEligible` 등을 화면 권한에 사용한다. 최종 인가는 서버가 수행한다.
- 갱신: `POST /refresh`, JSON `{ "refreshToken": "..." }`. 응답의 access·refresh 토큰을 **모두 교체**한다. 같은 refresh 토큰을 병렬로 재사용하지 않는다.
- 로그아웃: `POST /logoutProc`, access Authorization과 JSON refreshToken을 함께 보낸다.
- access 토큰 유효 시간은 30분이다. refresh는 기본 6시간, `largeLogin=true`면 30일이다.
- 잘못된 암호 5회는 10분 제한을 유발한다. 반복 로그인 실패를 자동 재시도하지 않는다.
- `GET /api/v1/me`도 현재 인증 주체를 반환하지만 회원 화면에는 `/mypage`를 우선 사용한다. 둘의 응답 모델은 다르다.
- 프론트에는 worker·Agent·Proxmox 토큰과 SSH 개인키를 넣지 않는다.

## 5. 바로 실행할 JavaScript 예제

전달한 `demo-api.js`를 프론트 소스에 복사하고 아래처럼 사용한다. 토큰은 클라이언트 내부 메모리에 보관된다. 페이지 새로고침 후에는 다시 로그인해야 한다.

```javascript
import { createDemoApi } from './demo-api.js';

const api = createDemoApi(
  'https://herbal-ribcage-basics.ngrok-free.dev'
);

const profile = await api.login('junseok@demo.local', 'Demo1234!');
const categories = await api.request('/api/v1/categories');
const servers = await api.servers();

// categories와 servers는 응답 배열 자체다.
// servers.data 또는 servers.content를 읽는 구조가 아니다.
```

helper는 로그인, access 갱신, 로그아웃, ngrok 헤더, 멱등 키를 처리한다. 나머지 API도 `api.request(path, { method, body, idempotencyKey })`로 호출할 수 있다. 직접 fetch/axios를 쓴다면 같은 계약을 적용한다.

## 6. 화면별 호출 순서

| 화면·행동 | 호출 순서 |
| --- | --- |
| 로그인 | `POST /formLogin` → `GET /mypage` |
| 서버 목록 | `GET /api/v1/categories` → `GET /api/v1/servers?categoryId=...` |
| 예약 달력 | `GET /api/v1/servers/{id}/availability?from=...&to=...` |
| 예약 신청 | `POST /api/v1/rental-previews` → 가능 여부 확인 → `POST /api/v1/rentals` |
| 내 대여 | `GET /api/v1/rentals` → `GET /api/v1/rentals/{id}` |
| 준비 상태 | 계약 상세를 제한된 간격으로 재조회. 예약 201만으로 접속 완료 처리하지 않음 |
| SSH·Jupyter 안내 | `GET /api/v1/rentals/{id}/connection`, `available=true`일 때만 버튼 활성화 |
| 암호 보기 | 본인 계약의 `GET /api/v1/rentals/{id}/credential` |
| 취소·반납·암호 변경 | 최신 계약 version 조회 → 해당 변경 API → 상세 재조회 |
| 관리자 서버 편집 | 관리자 로그인 → `GET /api/v1/admin/servers` → PATCH → 목록 재조회 |

목록 응답은 대부분 배열 자체이며, 계약 상세는 `slots`, `jobs`, `vm`을 포함한 객체다. 모든 성공 응답을 `{ data: ... }`로 감싸서 반환하지 않는다. 상세 필드와 nullable 여부는 OpenAPI를 따른다.

## 7. 예약 요청과 정책

예약 미리보기와 확정은 같은 본문을 사용한다. `slots` 또는 `rule` **정확히 하나**를 보낸다. 아래 시간은 예시이며 실제 서버의 가용 시간을 조회한 뒤 바꾼다.

```json
{
  "serverId": 1,
  "purpose": "중간 발표 연동 시험",
  "slots": [
    {
      "startAt": "2026-10-24T08:00:00+09:00",
      "endAt": "2026-10-24T15:00:00+09:00"
    }
  ]
}
```

- 본문에 `memberId`를 넣지 않는다. 예약 주체는 access 토큰으로 결정한다.
- 날짜·시각은 ISO 8601로 보낸다. UTC `Z` 또는 명시적인 `+09:00`을 사용한다. 쿼리 문자열의 `+`는 `URLSearchParams`로 인코딩한다.
- 과거 예약 불가, 슬롯 1~256개, 시작 < 종료. 종료 한도는 한국 시간에서 현재 시각 + 달력 2개월이다.
- 서로 다른 계약 사이의 최소 전환 간격은 현재 기본 3600초다. 실제 `minimumSwitchSeconds`, `serverNow`, `reservationHorizonAt`를 따른다.
- 반복 예약 `rule`: `from`, `to` 날짜 양끝 포함, `weekdays`는 `MONDAY` 등 영문 enum, `bands`는 `MORNING`·`AFTERNOON`·`ALL_DAY`다. 현재 구현은 한국 시간 오전 08–15, 오후 16–23, 종일 08–23이다.
- 연속 슬롯은 야간이라고 자동 분리하지 않는다. 별도 `LONG_TERM` 필드는 없다.
- `reservationAllowed=false`면 신청 버튼을 막고 사유를 안내한다. 최종 확정은 preview/create의 서버 판단을 따른다.

## 8. 변경 요청·상태·접속 처리

`Idempotency-Key`가 필요한 요청은 API_LIST에 표시했다. 같은 사용자 행동의 통신 재시도에는 같은 키와 같은 본문을 재사용하고, 새 행동에는 새 키를 만든다. 키 형식은 영문·숫자·`.`·`_`·`:`·`-`의 1~128자이며 서버 기록은 24시간 유효하다. `crypto.randomUUID()`를 사용할 수 있다.

`expectedVersion`은 서버가 반환한 최신 version이다. 계약 변경은 계약 version, 서버 편집은 서버 version을 사용한다. 관리자 job 변경은 연결된 계약의 최신 version을 확인한다. 409면 최신 상세·가용 시간을 다시 조회하고 사용자 의도를 확인한 뒤 새 요청을 만든다.

계약 상태는 `RESERVED`, `PROVISIONING`, `READY`, `ACTIVE`, `RETAINED`, `RETURNING`, `RETURNED`, `CANCELLED`다. 접속 가능 여부는 상태 이름만으로 판단하지 않는다.

```json
{ "available": false, "reason": "<접속 불가 사유 코드>" }
```

`connection.available=false`면 SSH·Jupyter 버튼을 비활성화하고 reason을 표시한다. true일 때 응답의 `sshCommand`, `jupyterTunnelCommand`, `jupyterUrl`, 호스트 키 지문을 사용한다. DEMO 접속 정보는 실장비 연결 성공을 보장하지 않는다.

관리자 서버 정보 PATCH는 일부 필드만 보내는 방식이 아니다. `expectedVersion`, `categoryId`, `displayName`, `cpuModel`, `memoryGb`, `gpuModel`, `reason`을 모두 보낸다. 진행 대여가 있으면 표시명만 변경 가능하다. 예약 내역의 사양은 `serverSnapshot`을 사용한다.

서버 DELETE는 JSON `{ "expectedVersion": 0, "reason": "..." }`와 멱등 키를 보내며 성공 응답은 **204, 본문 없음**이다. `response.json()`을 호출하지 않는다. 예시 0을 고정하지 말고 실제 최신 version을 넣는다. 삭제는 등록 정보의 논리 삭제이며 VM 삭제 API가 아니다.

암호는 적용 완료 후 본인만 조회할 수 있다. 브라우저 콘솔·로그·localStorage 등에 학생 VM 암호를 기록하지 않는다. 관리자 권한만으로 다른 회원의 VM 암호를 조회할 수 없다.

## 9. 오류와 빈 화면 확인 순서

```json
{
  "status": 409,
  "code": "VERSION_CONFLICT",
  "message": "서버 정보가 변경되었습니다. 다시 조회하세요.",
  "requestId": "<서버가 생성한 추적 ID>"
}
```

| HTTP | 프론트 처리 |
| --- | --- |
| 401 | 로그인·access 만료 확인. 필요 시 refresh 한 번 후 재시도 |
| 403 | 권한·대여 자격·본인 소유 여부 확인 |
| 404 | 삭제·미존재 리소스 확인 |
| 409 | 최신 version·예약 충돌·자원 사용 상태 재조회 |
| 415 | 로그인 form과 일반 JSON의 Content-Type 확인 |
| 422 | 필수 필드·타입·시간·슬롯·추가 필드 검사 |
| 429 | 로그인 제한. 반복 자동 재시도 중단 |
| 503 | 백엔드 또는 장비 상태 확인, 잠시 후 명시적 재시도 |

현재 공개 API에서 로그인과 서버 목록 8개 반환까지 확인했다. 화면이 비어 있다면 브라우저 개발자 도구 Network에서 **요청 URL·상태 코드·Content-Type·응답 형태**를 확인한다.

1. 요청 URL에 `[https://...](https://...)`가 들어 있지 않은지 확인한다. 주소 문자열만 사용한다.
2. `/formLogin`에 form 본문으로 로그인했는지, 이후 Authorization이 `Bearer <accessToken>`인지 확인한다.
3. 서버 목록의 401을 빈 배열로 바꾸어 숨기고 있지 않은지 확인한다.
4. 모든 ngrok 요청에 안내 우회 헤더가 있는지 확인한다. HTML 안내 페이지를 JSON으로 파싱하면 실패할 수 있다.
5. 실제 프론트 origin이 CORS 목록에 있는지 확인한다.
6. 서버 목록은 배열 자체다. `data`·`content` 등의 응답 봉투를 가정하지 않는다.
7. 204 응답에서 JSON 파싱을 하지 않는다. 외부 프록시·CORS·망 오류는 서버 오류 JSON이 아닐 수 있으므로 별도로 표시한다.

ngrok은 현재 HTTP 검사 기능을 끈 상태다. 터미널에 개별 요청 목록이 안 보인다는 사실만으로 API 연결 실패라고 판단하지 않는다. 토큰이나 암호가 포함된 요청 전문을 공유하지 말고 상태 코드·오류 code·requestId를 전달한다.
