# Server Allday — 박준석 백엔드

**현재 실행 데이터(2026-10-27):** 실장비 시험 모드 **REAL_TEST**. 데모 장비·예약·작업을 정리했고 사용자 2명·관리자 1명, 장비 **001 / RAM 2GB / UHD Graphics 630** 한 대만 유지한다. 현재 backend serverId는 **57**이다. [전환 결과·남은 관리 서버 설정](docs/실장비_001_전환_2026-10-27.md)을 먼저 본다. 아래 데모 생성 안내는 과거 발표/분리된 시험 환경의 기록이다.

**Mac 연결 실행(2026-10-27):** [복사해서 실행할 명령어](docs/연결_실행_명령어_2026-10-27.md). 관리 서버 연동용 백엔드는 `python3 scripts/local.py connect-start` 한 줄로 실행한다. 기존 Mac + ngrok 구조를 유지한다.

**2026-10-23 담당 작업:** 백엔드는 **Mac + ngrok 유지**다. 별도 호스팅 배포·이전은 하지 않는다. 엄태원의 SSH 키 준비는 완료됐다고 전달받았다. [준석 담당 처리 결과·남은 입력](docs/준석_담당_처리결과_2026-10-23.md), [Node Helper 연동 추가 계약](docs/노드헬퍼_백엔드_연동_추가계약_2026-10-23.md)에 새 예약 허용 목록·접속 갱신 시간 정보·설정 생성 도구를 정리했다. 새 소스는 백엔드 94개·도구 6개 검사 통과. 실행 중인 ngrok 연결 백엔드는 이번에 재시작하지 않았으므로 적용 전이다.

**최신 프론트 연동 계약 0.5.0 / HTTP 52개:** 서버 정보 수정·논리 삭제, 대여 당시 서버 사양 snapshot, availability의 서버 시각·예약 종료 한도를 추가했다. 백엔드 자동 검사 87개, 새 API 실제 HTTP 검사 29개 통과. [요청서 답변·확정 동작](docs/프론트_API_연동_요청서_답변_2026-10-14.md)을 먼저 확인한다. 실제 SEBoard 운영 인증·팀 프론트·실장비 공동 통합은 미완료이며 아래는 이전 구현·전달 기록이다.

**최신 2026-10-14:** 계약 **0.4.0 / HTTP 50개**, 백엔드 자동 검사 70개 통과. 별도 Windows 관리 서버를 `../server-allday-manager`에 추가했고, 내장 데모 worker를 끈 상태에서 예약·암호·반납 및 STOP/START 데모 연결을 검증했다. [현재 구현 결과](../관리서버_구현결과_2026-10-14.md), [관리 서버 실행](../server-allday-manager/README.md), [ngrok 연결](docs/ngrok_관리서버_연결.md)을 먼저 확인한다. 인터넷 공개·Windows 실제 실행·물리 Proxmox·팀 프론트 통합은 아직 미검증이다.

캡디 폴더의 설계와 4주 계획을 기준으로 처음부터 만든 로컬 실행 프로젝트. **DB 저장과 예약·대여 관리 API를 실제 PostgreSQL에서 시험했다.** 실제 VM 실행은 엄태원의 worker/Agent가 연결될 때 이루어진다.

중간 발표와 프론트 연결은 **[발표 데모 연결 안내](docs/발표_데모_프론트_연결.md)**부터 확인한다. 현재 계약은 **0.3.0**, 전체 HTTP 동작 48개다. 10/7의 0.2.0 안내와 시험 결과는 당시 개발 토큰 환경의 기록이다.

```sh
python3 scripts/local.py demo-start
```

발표 API는 `http://127.0.0.1:18082`, 별도 DB는 `capdi_demo`다. SEBoard 형태의 폼 로그인·JWT·현재 DB 권한·갱신·로그아웃을 구현했다. 발표 계정 5개와 DEMO 장비 8대를 자동 등록한다. 실제 SEBoard 인증 연결과 실제 VM/SSH/Jupyter, 팀 프론트 통합은 별도다. 아래 18080 안내는 기존 고정 토큰 개발 환경이다.

## 지금 실행 상태

- API: `http://127.0.0.1:18080`
- 전용 PostgreSQL 16: `127.0.0.1:25433`
- 개발 DB: `capdi_dev` / 시험 DB: `capdi_test`
- Java 21, Spring Boot 3.5.16, Maven, PostgreSQL, Flyway, JDBC 사용.
- 기존 업무 테이블 19개에 회원·역할·세션·로그인 제한 표 6개를 추가한 총 25개. Flyway 이력 표는 별도.
- V1–V11, HTTP 동작 48개, 자동 시험 67개 통과. 최신 검증은 [발표 데모 검증 결과](docs/발표_데모_검증_결과.md), 원래 10/7 검증은 [시험 결과](docs/시험_결과.md).
- 개발 서버 2대는 **DEMO 인벤토리**다. 실제 Proxmox 설치·GPU·SSH 접속이 확인된 장비를 의미하지 않는다.
- 로컬 동작 확인·응답 예시용 계약 두 건은 취소 상태로 남아 있다. 실제 VM은 생성하지 않았다.

## 먼저 실행해 보기

터미널에서 아래 폴더로 이동한다. 이 경로는 박준석 컴퓨터의 예시다. **전달받은 팀원은 압축을 푼 자신의 server-allday-backend 폴더로 이동한다.**

```sh
cd "/Users/injulmi/Desktop/캡디/server-allday-backend"
python3 scripts/local.py status
```

꺼져 있으면 다음으로 DB와 API를 시작한다. 실행 중이면 그대로 사용하면 된다.

```sh
python3 scripts/local.py start
```

처음 실행할 때 전용 저장 공간과 임의 비밀번호·개발 토큰·암호화 키를 만들고, DB 역할을 분리하고, 프로젝트를 빌드한 뒤 API를 실행한다. 기존에 설치된 다른 DB 서비스의 설정을 바꾸지 않는다. 25433 또는 18080이 다른 프로세스에 사용 중이면 중단한다.

다음 명령으로 동작 흐름을 직접 확인한다.

```sh
python3 scripts/demo.py
```

확인하는 순서: 서버 목록 → 예약 미리보기 → 신청 → 같은 요청 재전송 → 다른 학생의 경쟁 예약 409 → 타인 조회 403 → 자원 생성 전 취소. 이 명령은 개발 DB에 확인용 계약을 만들고 취소하며, 감사 기록은 보존한다.

다른 환경에서는 Python 3·Java 21·Maven·PostgreSQL 16 도구와 btree_gist 확장을 사용할 수 있는 설치가 필요하다. macOS Homebrew 경로는 자동으로 찾는다. 다른 플랫폼에서는 `initdb`, `pg_ctl`, `psql`, `pg_dump`, `pg_restore`가 PATH에 있어야 한다.

## 자주 쓸 명령

```sh
python3 scripts/local.py test           # capdi_test만 초기화해 전체 시험
python3 scripts/local.py backup         # 개발 DB 백업
python3 scripts/local.py restore-check  # 새 DB 복원 시험 후 시험용 복원 DB 정리
python3 scripts/local.py stop           # 이 프로젝트의 API·DB 중지, 데이터 유지
python3 scripts/local.py start          # 재실행
```

코드를 바꾼 뒤에는 stop → start 순서로 새 빌드를 적용한다. 자동 시험은 **capdi_test의 데이터를 초기화한다.** 실행 전에 DB 이름을 검사하며 개발 DB를 시험 대상으로 사용하지 않는다. 별도 DB 연결 없이 일반 `mvn test`를 실행하면 PostgreSQL 통합 시험은 건너뛸 수 있으므로 위의 test 명령을 사용한다.

로그는 `.local/api.log`, `.local/postgres.log`, `.local/test-run.log`다. API의 `X-Request-Id`로 실패 요청을 구분할 수 있다. 요청 본문·토큰·암호는 일반 로그에 출력하지 않는다.

## 어떤 파일부터 볼까

| 목적 | 파일 |
| --- | --- |
| 김건우 화면 연결 | [공개 API 계약](docs/API_계약.md), [OpenAPI](docs/openapi.json), [공통 mock](docs/mock/README.md), [Postman](docs/clients/Server_Allday.postman_collection.json) |
| 엄태원 작업 연결 | [worker·Agent 연결 계약](docs/worker_연결_계약.md), [수명주기·자원 연결](docs/서비스_수명주기_연결.md) |
| 테이블·열·관계 이해 | [데이터 사전](docs/데이터_사전.md), [ERD](docs/ERD.md) |
| 10월 20일까지의 완료 판정 | [계획별 판정](docs/10월20일_완료판정.md), [공동 E2E 시험표](docs/공동_E2E_시험표.md) |
| 팀과 맞춰야 할 기준 | [구현 기준과 확정 항목](docs/구현_기준과_확정항목.md) |
| 실제 시험 결과 | [시험 결과](docs/시험_결과.md) |
| 배포·백업·복구 | [운영 절차](docs/운영_복구.md) |

## 개발 인증과 설정

개발용 학생은 1001·1002, 관리자는 9001이다. ID를 요청 본문으로 받지 않고 Bearer 토큰에서 결정한다. worker는 별도의 토큰을 쓴다.

개발 비밀값은 `.local/development.json`에 파일 권한 600으로 저장한다. 이 파일과 `.env`, DB 원본, 백업은 Git에서 제외했다. 처음 만든 암호화 키를 바꾸면 기존 VM 암호를 복호화할 수 없으므로 DB와 함께 복구할 방법을 별도로 유지한다. 개발용 인증을 학과 인증 완료로 취급하지 않는다.

IDE에서 실행하려면 `application.yml`의 DB·마이그레이션·인증·키 환경 변수를 설정해야 한다. `.env`는 Docker용이며 Spring이 자동으로 읽는 파일이 아니다. 로컬 도구는 필요한 환경을 직접 전달한다.

## Docker 대안

Dockerfile과 Compose 설정은 문법 검증을 통과했다. 10/7 독립 시험 환경에서 기동을 시도했으나 PostgreSQL 이미지 다운로드가 완료되지 않아 중지했다. **컨테이너 이미지 빌드·실행 완료는 검증하지 못했다.** 현재 설치형 개발 환경이 검증된 실행 경로다.

```sh
# .env가 아직 없을 때만 생성. 기존 파일은 덮어쓰지 않는다.
python3 scripts/local.py docker-env
docker compose up --build -d
```

Docker 환경의 API는 `http://127.0.0.1:18081`, DB 호스트 포트는 15433이다. 설치형 환경과 별도 볼륨을 사용한다. 개발용 Compose에는 개발 인증·DEMO 인벤토리가 켜져 있다. 학교 장비 배포에서는 환경 변수와 내부 주소를 실제 승인된 값으로 설정한다.

## 지금 완료된 범위와 다음 연결

예약·조회·취소·반납 접수·권한·암호·감사·관리 API, 작업 소유권과 결과 반영, 슬롯 시작/종료·만료 job 생성, pool 기반 자원 할당, manifest 기록, 지속 건강 관측 접수·실패·수동 복구 API를 구현했다. 실제 PVE 명령·UPID 추적·DNAT·건강 검사 수집·물리 삭제와 Agent 조회를 통한 자동 복구 수렴은 엄태원의 worker/Agent 연결이 필요하다.

다음은 실제 학교 망 승인, 장비 주소·템플릿·GPU·접속 포트 수령, worker 연결, 김건우 화면 연결이다. 팀 승인 전의 시간·상태 기준은 [확정 항목](docs/구현_기준과_확정항목.md)에 명시했다.

참고: [Spring Boot 요구 환경](https://docs.spring.io/spring-boot/3.5/system-requirements.html), [Flyway 초기화](https://docs.spring.io/spring-boot/3.5/how-to/data-initialization.html), [PostgreSQL 시간 범위](https://www.postgresql.org/docs/16/rangetypes.html).


## 운영 SEBoard 통합 로그인

[SEBoard와 AllDay의 SSO 환경 변수와 라우팅](https://github.com/kit-SE-Project/SEBoard_BE/blob/codex/server-allday-integration/server-allday/README.md#seboard-통합-로그인)
