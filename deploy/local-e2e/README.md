# 로컬 SSO 통합 시험 환경

운영 `seboard.site`의 경로 구조(A안)를 PC 한 대의 `http://127.0.0.1:3100`으로 재현한다. SE 로그인 → AllDay SSO → 대여 웹 진입까지 실제 서버 코드로 확인한다. 학교 서버와 운영 DB에는 접속하지 않는다.

```
브라우저 → 127.0.0.1:3100 (ingress 역할 nginx)
             ├ /v1/*            → SE 백엔드 (경로 /v1 떼고)   ghcr.io/kit-se-project/seboard_be:64a3a40
             ├ /api/v1/*        → AllDay 백엔드 (경로 그대로)  ../../server-allday-backend
             ├ /api/internal/*  → AllDay 백엔드 (관리 PC, WORKER_TOKEN 필요)
             ├ /v1/internal/*   → 404 (SE 백엔드끼리만 쓰는 경로)
             └ 그 밖            → SE-FE 통합 웹 (게시판, /allday/, /allday/sso)
           Postgres 15 하나에 seboard DB와 allday DB, Redis 7
```

## 준비물

- Docker(Docker Desktop 또는 colima)와 `docker compose`
- Node 20 이상(자동 확인 스크립트)
- 인터넷(이미지 내려받기, SE 백엔드가 시작할 때 카카오 OIDC 설정을 조회함)
- `SE-FE` 저장소가 이 저장소와 같은 폴더에 있어야 한다. 다른 곳이면 `SE_FE_DIR`에 경로를 지정한다.

## 실행

```sh
cd deploy/local-e2e
docker compose up -d --build     # 처음에는 이미지 빌드로 몇 분 걸린다
docker compose ps                # 6개가 모두 running인지 확인
node check-sso.mjs seed          # SE 시험 계정 3개 생성
node check-sso.mjs seed-data     # 화면 확인용 데이터: 대여 카테고리 2·서버 3, 게시글 3
node check-sso.mjs check         # 경로·로그인 왕복·권한·로그아웃 자동 확인
```

처음 띄운 DB는 비어 있어서 `seed-data` 전에는 대여 서버 목록과 게시판 글이 빈 화면으로 보인다(오류가 아니다). `seed-data`는 이름에 "(로컬 시험)"이 붙은 예시 데이터를 관리자 API로 등록하고, 다시 실행해도 중복으로 만들지 않는다. 관리 PC가 연결되지 않아 서버의 관측 상태가 `UNKNOWN`이므로 목록·상세는 보이지만 예약은 "예약 불가"로 표시되는 것이 정상이다.

Windows PowerShell에서 SE-FE 위치가 다르면 먼저 `$env:SE_FE_DIR = 'C:\경로\SE-FE'`를 실행한다.

ARM 맥에서는 SE 운영 이미지가 amd64 전용이라 같은 커밋으로 직접 빌드해 지정한다.

```sh
git clone https://github.com/kit-SE-Project/SEBoard_BE.git && git -C SEBoard_BE checkout 64a3a40
docker build -t seboard_be:64a3a40-arm64 SEBoard_BE
SEBOARD_IMAGE=seboard_be:64a3a40-arm64 docker compose up -d --build
```

## 브라우저 시험

`localhost`가 아니라 반드시 `http://127.0.0.1:3100`으로 연다(SSO 주소가 127.0.0.1로 고정돼 있다).

1. `http://127.0.0.1:3100/`에서 게시판이 열리는지 본다(비로그인).
2. 메뉴의 "서버 대여 (테스트중)" → `/allday/` → 로그인 버튼.
3. SE 로그인 화면에서 시험 계정으로 로그인하면 `/allday/sso`를 거쳐 `/allday/`로 돌아온다.
4. 다시 들어가면 SE 로그인 상태를 재사용해 바로 대여 화면으로 간다.
5. 관리자 계정에만 관리 화면이 보이는지, 로그아웃 후 다시 로그인이 필요한지 확인한다.

| 시험 계정 | SE 역할 | AllDay에서 기대값 |
| --- | --- | --- |
| `e2e-kumoh` | `ROLE_USER`, `ROLE_KUMOH` | 일반 사용자, 대여 가능 |
| `e2e-admin` | `ROLE_USER`, `ROLE_KUMOH`, `ROLE_ADMIN` | 관리자 |
| `e2e-guest` | `ROLE_USER` | 대여 자격 없음 |

비밀번호는 이 로컬 환경 전용 기본값(`check-sso.mjs`의 `E2E_ACCOUNT_PASSWORD` 기본값)이다. 바꾸려면 `seed` 전에 같은 환경변수를 지정한다.

## 프론트에서 쓰는 주소

| 용도 | 주소 |
| --- | --- |
| 웹 오리진(`REACT_APP_ALLDAY_ORIGIN` 생략 시 이 값) | `http://127.0.0.1:3100` |
| SE API 기본 주소(`REACT_APP_API_ENDPOINT`) | `http://127.0.0.1:3100/v1` |
| SE 로그인 | `POST /v1/formLogin` (form: `username`, `password`) |
| SSO 코드 발급(`/allday/sso` 화면) | `POST /v1/allday/sso/authorize` (`Authorization: Bearer <SE access token>`, JSON `state`, `codeChallenge`) → `callbackUrl` |
| SSO 시작(대여 웹 로그인 버튼) | `GET /api/v1/sso/start` → 303 `/allday/sso#state=…&code_challenge=…` |
| SSO 콜백(SE가 보냄) | `GET /api/v1/sso/callback?code=…&state=…` → 303 `/allday/` |
| 대여 API | `/api/v1/...` (예: `GET /api/v1/me`, `GET /api/v1/sso/profile`, `POST /api/v1/sso/logout`) |

SE-FE 코드를 고친 뒤에는 `docker compose up -d --build web`으로 웹만 다시 빌드한다.

## 정리

```sh
docker compose logs -f seboard-backend allday-backend   # 로그 보기
docker compose down        # 중지(데이터 유지)
docker compose down -v     # 중지하고 DB까지 초기화
```

비밀번호·키 기본값은 모두 이 로컬 시험 전용이다. 운영이나 공유 서버에 그대로 쓰지 않는다.
