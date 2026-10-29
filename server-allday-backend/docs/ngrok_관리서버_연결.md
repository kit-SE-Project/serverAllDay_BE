# ngrok과 Windows 관리 서버 연결 — 2026-10-14

현재 ngrok 공개 연결은 **미실행**이다. 자동 승인 검토에서 데모 로그인·데이터에 대한 인터넷 공개 범위와 목적지 승인 부족을 이유로 거절했다. 로컬 백엔드와 별도 관리 서버 연결은 검증했고, 공개 연결은 승인을 받은 뒤 아래 스크립트로 실행한다. ngrok이 설치되어 있고 계정 인증 설정이 존재하는 것은 확인했다. 기존 계정 설정과 토큰은 바꾸거나 출력하지 않았다.

## 공개할 대상

- 백엔드 **http://127.0.0.1:18082** 한 개만 ngrok HTTPS 주소로 연결한다.
- 이 포트는 `capdi_demo` DB에 연결하고 실제 SEBoard 운영 인증과는 연결하지 않는다.
- 데모 계정의 로그인·예약·암호·반납 API와 데모 관리자 기능에 외부 접근이 가능해진다. 공개 안내에 들어 있는 데모 로그인 정보로 가상 데이터를 변경할 수 있다.
- 학생 JWT, 관리자 역할, 소유자 검사는 그대로 적용된다. `/api/internal/**`는 별도 비밀 worker 토큰이 필요하다.
- PostgreSQL 25433, Windows Agent 19090, Proxmox 8006은 터널 대상이 아니다.
- ngrok 트래픽 내용 검사를 `--inspect=false`로 끈다. 실제 장비·운영 인증으로 전환할 때는 발표 데모 공개 설정을 다시 검토해야 한다.

## 백엔드 컴퓨터에서 실행

별도 관리 서버 모드의 백엔드가 먼저 실행되어 있어야 한다. Mac에서:

```bash
cd "/Users/injulmi/Desktop/캡디/server-allday-backend"
DEMO_WORKER_ENABLED=false CORS_ORIGIN=http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173 python3 scripts/local.py demo-start
python3 scripts/sharing.py start
python3 scripts/sharing.py status
```

`sharing.py start`는 `/health`를 실제 HTTPS 주소로 확인한 후 주소를 출력하고 `docs/ngrok-current.json`에 공개 주소만 기록한다. 접속 실패면 성공으로 판정하지 않는다. 이 문서에 예시 ngrok 주소를 실제 연결 주소로 쓰지 않는다. 중지: `python3 scripts/sharing.py stop`.

## 프론트 연결

김건우에게 실제로 확인된 `publicBaseUrl`을 전달한다. `/formLogin`을 포함해 모든 ngrok fetch 요청에 `ngrok-skip-browser-warning: true`를 붙인다. 브라우저 화면용 안내 페이지를 API JSON으로 잘못 읽는 문제를 피한다. 제공한 `clients/demo-api.js`에는 이 처리가 들어 있다.

```javascript
import { createDemoApi } from './demo-api.js';
const api = createDemoApi('https://실제로-확인된-ngrok-주소');
await api.login('junseok@demo.local', 'Demo1234!');
const servers = await api.servers();
```

프론트의 출처가 네 개 localhost 출처와 다르면 백엔드의 `CORS_ORIGIN`에 **실제 프론트 출처**를 넣고 다시 시작한다. ngrok 주소는 백엔드 API 주소다. `CORS_ORIGIN`에는 프론트 웹 페이지의 주소를 넣는다. 학생 프론트에는 worker·Agent·Proxmox 비밀을 넣지 않는다.

## Windows 관리 컴퓨터 연결

공개 주소를 얻은 뒤 Mac에서:

```bash
cd "/Users/injulmi/Desktop/캡디/server-allday-manager"
python3 scripts/local.py stop
python3 scripts/local.py setup --backend-url "https://실제로-확인된-ngrok-주소"
```

백엔드 `.local/manager-connection.json`을 Windows PC에 비공개로 옮긴다. Windows에서 [관리 서버 실행 안내](../../server-allday-manager/README.md)를 따른다. manager는 HTTPS로 작업을 가져가므로 Windows 자체를 ngrok으로 공개하지 않는다. 작업·결과 반영은 실시간 push가 아니라 2초 주기의 작업 확인 및 결과 보고이고, 관측 갱신은 약 20초 주기다.

주소만 바꿔도 로컬 시뮬레이션 VM이 물리 VM으로 바뀌지는 않는다. 실제 장비 전환은 별도의 MANUAL/AGENT 인벤토리·승인 템플릿·네트워크·토큰 설정과 물리 시험이 필요하다. ngrok은 중계 서비스라서 Mac의 API와 DB가 실행 중이어야 한다.
