# API 전달 안내 — 2026-10-12

**최신 프론트 연동 계약 0.5.0 / HTTP 52개:** 서버 정보 수정·논리 삭제, 대여 당시 서버 사양 snapshot, availability의 서버 시각·예약 종료 한도를 추가했다. 백엔드 자동 검사 87개, 새 API 실제 HTTP 검사 29개 통과. [요청서 답변·확정 동작](프론트_API_연동_요청서_답변_2026-10-14.md)을 먼저 확인한다. 실제 SEBoard 운영 인증·팀 프론트·실장비 공동 통합은 미완료이며 아래는 이전 구현·전달 기록이다.

**최신 2026-10-14 전달:** `Server_Allday_백엔드_관리서버_2026-10-14.zip` / 계약 **0.4.0, HTTP 50개**. 백엔드와 별도 Windows 관리 서버 소스·문서·시험 증거·실행 JAR을 함께 전달한다. [현재 구현 결과](../../관리서버_구현결과_2026-10-14.md), [ngrok·관리 서버 연결](ngrok_관리서버_연결.md)을 확인한다. 비밀 연결 파일 `.local/manager-connection.json`은 ZIP에 넣지 않는다. 공개 ngrok URL은 아직 없다. 아래는 이전 전달 기록이다.

**현재 전달 묶음은 `Server_Allday_발표데모_API_2026-10-12.zip`, 계약 0.3.0 / HTTP 48개다.** [발표 데모·프론트 연결](발표_데모_프론트_연결.md)을 먼저 확인한다. 데모 주소는 18082이며 `/formLogin`으로 JWT를 발급받는다. 아래는 10/7 고정 개발 토큰 환경의 전달 기록이다.

현재 계약 버전은 **0.2.0**, HTTP 동작 43개다. 소스·실행 도구·DB 마이그레이션과 함께 전달한다. 실제 worker/Agent·프론트 코드와 장비 정보는 아직 받지 않았으므로 실장비 통합 완료를 의미하지 않는다.

## 팀원에게 무엇을 보내나

| 받는 사람 | 먼저 볼 파일 | 사용할 내용 |
| --- | --- | --- |
| 김건우 | API_계약.md, openapi.json, clients/Server_Allday.postman_collection.json, mock/fixtures.json | UI-01~05 공개 API, 필드·상태·오류, 가상 화면 사례 |
| 엄태원 | worker_연결_계약.md, 서비스_수명주기_연결.md, openapi.json | job·자원 할당·manifest·암호 적용·VM 보고·반납 검사·실패 복구 |
| 본인/실행 담당 | ../README.md, 운영_복구.md, 시험_결과.md | 실행·설정·시험·백업·복원 |

압축 파일에는 소스, 마이그레이션, 위 문서, Postman 컬렉션, 실행 JAR, 파일별 SHA-256 목록을 넣는다. `.local`, `.env`, 개인 인증 토큰, DB 원본·백업은 넣지 않는다. 기존 설계 원본 전체를 다시 전달할 필요는 없다.

## ‘API 주소를 보낸다’는 의미

`http://127.0.0.1:18080`은 **접속하는 사람 자신의 컴퓨터**를 가리킨다. 이 주소만 보내면 팀원이 박준석의 컴퓨터에 접속하는 것이 아니다.

지금 권장하는 연결은 전달 묶음을 받은 팀원이 자기 컴퓨터에서 API를 실행하는 방식이다. 그 사람의 로컬 토큰으로 프론트를 먼저 연결할 수 있다. 같은 LAN의 한 서비스 컴퓨터를 공동 사용하려면 실제 서비스 IP와 프론트 출처를 정해야 한다.

```sh
# 같은 LAN 공유가 필요한 개발 환경에서만 설정. DB는 계속 localhost에 둔다.
python3 scripts/local.py stop
API_BIND_ADDRESS=0.0.0.0 CORS_ORIGIN=http://프론트개발주소:3000 python3 scripts/local.py start
```

그때 전달할 주소는 `http://실제서비스IP:18080`이다. 현재 장비 주소가 없으므로 임의 주소를 실제 API 주소로 확정하지 않았다. 인터넷 공개 배포·학교 망 승인은 별도이며, 원격 환경의 비밀 전달에는 승인된 보호 채널을 사용한다.

## Postman에서 바로 확인

1. `clients/Server_Allday.postman_collection.json`을 Import한다.
2. 본인 환경이면 `python3 scripts/export_clients.py --local-private` 후 `.local/postman.private.environment.json`을 Import한다. 이 파일에는 개발 비밀이 있으므로 전달 압축에 넣지 않는다.
3. 다른 환경이면 `clients/environment.example.json`을 Import하고 그 실행 환경의 토큰을 입력한다.
4. baseUrl을 실행 주소로 설정하고 STUDENT_OR_ADMIN 폴더의 현재 신원·서버 목록부터 호출한다.
5. 미리보기 → 예약 신청 → 계약 상세 → 취소 순서로 확인한다. 신청 응답에서 rentalId·jobId·version을 컬렉션 변수에 저장한다.
6. 같은 예약을 다시 보내면 같은 reservationKey로 원결과가 돌아온다. **새 예약을 시작하려면 reservationKey를 비운다.** bookingDate 기본값은 한국 날짜 기준 이틀 뒤다. 오래된 컬렉션 값도 비우고 다시 생성한다.

전체 Runner로 43개를 일괄 실행하지 않는다. 관리자 등록·상태 변경·반납과 실제 worker 보고도 포함돼 있다. 연결할 요청을 순서에 맞게 수동 실행한다. worker 보고 예시는 UNKNOWN/false로 두었으며 실측 없이 PASS로 바꾸지 않는다.

| 변수 | 의미 |
| --- | --- |
| studentToken / studentTwoToken | 학생 1001 / 1002의 개발 토큰 |
| adminToken | 관리자 9001의 개발 토큰 |
| workerToken | 내부 작업 전용 토큰. 사용자 요청에 사용하지 않음 |
| serverId / rentalId / jobId | 선택 서버 / 생성 계약 / 현재 작업 |
| expectedVersion | 최근 상세 조회의 계약 version |
| serverVersion | 최근 관리자 장비 조회의 version |
| desiredRevision / commandId | 현재 계약 의도 / claim에서 받은 현재 작업 시도 |
| vmid / ip / gpuGeneration | 자원 할당 API가 반환한 실제 원장 값 |

## 화면 연결 시 지켜야 할 계약

- 요청 주체는 토큰으로 결정한다. memberId를 예약 본문에 넣지 않는다.
- 예약 POST 201은 저장 확정이며 VM 접속 준비 완료가 아니다.
- 상태·암호·접속은 각 API 결과를 사용한다. ACTIVE라는 글자만 보고 SSH 버튼을 켜지 않는다.
- `connection.available=false`면 reason을 표시하고 접속 명령을 제공하지 않는다.
- 401 인증 확인, 403 권한 안내, 409 현재 상태/시간 재조회, 422 입력 수정, 503 상태 확인으로 구분한다.
- 취소·반납·암호 재설정에는 최근 expectedVersion과 새로운 의도의 멱등 키를 보낸다.
- 암호는 본인만 조회하며 UI 콘솔·localStorage·공유 화면에 영구 보관하지 않는다.
- 개발 인증은 학과 JWT 연동 완료를 뜻하지 않는다. 학과 인증·연장은 4주 범위 밖이다.

## API 전달 후 같이 확인할 항목

CANCELLED 추가, 달력 2개월, 최소 준비 3600초, 원시 시간 구간 허용 범위, 422 입력 오류, 키 24시간 유효, 서비스 scheduler/allocator와 엄태원 worker의 호출 순서를 세 명이 확인한다. 승인 기록과 실제 통합 증거가 쌓이기 전에는 C1·I1·I2·I3를 완료로 표시하지 않는다.
