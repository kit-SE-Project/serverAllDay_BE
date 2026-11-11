# Server AllDay 백엔드 · Windows 관리 서버

**현재 실행 기준(2026-11-03): 이 Windows PC가 메인 DB·백엔드·관리 서버다.** 프론트는 이웃 `serverAllDay_FE`에서 함께 실행하며, C Proxmox는 실제 대여 서버로 유지한다. [Windows 메인 서버 실행 안내](docs/Windows_메인서버_실행_2026-11-03.md)의 `main.ps1 start`를 사용한다. 아래 Mac·ngrok 적용 절차는 이전 분리 운영 환경의 기록이다.

Windows에서는 루트의 [`전체서버_시작.cmd`](전체서버_시작.cmd)를 더블클릭하면 메인 DB → 백엔드 → 관리 서버 → 프론트를 실행한다. [`백엔드_시작.cmd`](백엔드_시작.cmd)는 DB와 백엔드만 실행한다. 실행 중인 서비스는 재사용하며 결과 확인 창을 닫아도 서버는 계속 실행된다. 화면은 <http://127.0.0.1:3000/>, 백엔드 상태는 <http://127.0.0.1:18082/health>다. 로그는 `.local/windows-main/`에 남고 전체 종료는 `tools/windows/main.ps1 stop`을 사용한다.

2026-10-29 통합 수정본. 관리 서버와 Helper는 `serverallday/serverAllDay_md`의 `356f303f3928f2074718bc02e2bfa5f44084fba8`에서 가져왔다. 백엔드는 Mac에서 사용하던 프로젝트를 포함한다.

| 위치 | 역할 |
| --- | --- |
| `server-allday-backend` | Java 21 / Spring Boot / PostgreSQL, 인증·예약·작업 큐·반납 판정 |
| `windows-manager/server-allday-manager` | Python worker·Agent, Proxmox API·Node Helper 연결 |
| `proxmox-node-helper/source/node-helper` | 기존 대여 서버용 Helper 원본 |
| `tools/test_rental_cycle.py` | 분리된 시험 DB와 모의 장비로 연속 대여·반납 검사 |

현재 구조는 프론트 → Windows 백엔드·PostgreSQL ← Windows Worker·Agent → C Proxmox / Node Helper → 학생 VM 순서다.

## 프로젝트 안내 문서

- [대여별 SSH 호스트키 구분](docs/SSH_대여별_호스트키_구분_2026-11-06.md): 새 대여의 호스트키 충돌 방지와 여러 이용 시간 사이 같은 VM 재접속.
- [메모리 부족 원인과 조치](docs/메모리_부족_원인과_조치_2026-11-04.md): 프론트 Node의 약 23GB 사용 기록, MAIN 정적 서버 전환과 메모리 경고·검증 결과.
- [관리 CMD 모니터](docs/관리_CMD_모니터_사용법_2026-11-04.md): `관리서버_모니터.cmd`에서 연결·예약·오류 로그와 안전 복구를 확인한다.
- [정책 변경·관리자 반납 복구](docs/정책_변경과_관리자_반납_복구_2026-11-04.md): 전환 0초·별도 준비 180초와 검증을 거친 반납 복구. [전체 정책 검토](docs/테스트를_막는_정책_검토_2026-11-04.md)에서 나머지 후보를 확인한다.
- [예약 자동 시작·즉시 대여 검증](docs/예약_자동시작과_즉시대여_검증_2026-11-03.md): 관리자·학생 실장비 4개 경로, 실제 SSH·반납 결과와 수정한 문제.
- [실제 VM 생성 점검 결과](docs/실제_VM_생성_점검결과_2026-11-03.md): 과거 자원 정리, 실제 VM 생성·SSH 접속 결과와 남은 운영 제약.
- [Windows 메인 서버 실행](docs/Windows_메인서버_실행_2026-11-03.md): 실제 장비 연결, 메인 DB와 계정, 실행·백업 명령, 대여·반납 흐름과 검증 범위.
- [Windows 통합 개발 환경 실행](docs/Windows_통합개발_실행_2026-11-03.md): 한 PC에서 프론트·백엔드·DB·DEMO 관리 서버를 시작·확인·중지하는 명령과 실장비 전환 전제 조건.

- [시스템 한눈에 이해하기](시스템_한눈에_이해하기.md): 구성 요소의 기술·역할과 대여·반납 흐름을 그림으로 설명한다.
- [3쪽 PDF 안내서](output/pdf/Server_AllDay_한눈에_이해하기.pdf) · [편집용 Word](output/docx/Server_AllDay_한눈에_이해하기.docx)
- [전체 시스템 구조와 정보 흐름](전체_시스템_구조와_정보흐름.md): 실제 API·전달 정보·코드 위치를 확인한다.
- [Windows 관리 서버 운영 폴더 이전](docs/관리서버_운영폴더_이전_2026-10-31.md): md에서 옮긴 운영 파일·경로 변경과 검증 결과를 기록했다. 현재 manager는 중지 상태이며, 백엔드 DB의 PC 간 이전은 별도다.

## 이번 수정

- Agent 실행이 시작되지 않은 작업은 worker의 영속 기록을 확인한 뒤 실행 잠금만 해제한다. 10초 후 재확인하며, 반납으로 바뀐 이전 준비 작업은 종료한다. 실제 실행 결과가 UNKNOWN인 작업은 이 방식으로 풀지 않는다.
- 장비마다 작업을 하나씩 가져와 PREPARE 완료·보고 전에 START가 앞서지 않게 했다.
- PREPARE 재시도는 기존 snippet 암호 해시와 디스크 등록을 재사용한다. 반납 완료 보고가 유실됐으면 Helper의 보존 기록과 실제 정리 상태를 다시 확인한다.
- 반납은 VM·디스크·snippet·접속 경로 정리를 확인한 뒤에만 완료한다. 확인된 반납 후 같은 VMID·IP로 다음 대여가 가능하다.
- `gpuEnabled=false`, `gpuMappingRef=null`인 내장 그래픽 시험은 PCI 패스스루를 요청하지 않는다. 미확인 VM 소유권은 `RESOURCE_LOCK_UNKNOWN`으로 구분한다.
- 메인 실제 대여 허용 회원은 로컬 설정의 현재 7개 계정(10000~10006), 장비는 57이다. 예약 충돌·소유권·관리자 권한 검사는 유지한다.

## 이전 분리 운영 환경에 적용한 기록

기존 `.local` 폴더는 DB·토큰·SSH 설정·실행 이력이므로 그대로 보존한다. 소스만 갱신하고 관리 프로그램을 재시작한다. 이 저장소에는 개인 설정·토큰·DB·SSH 비밀키가 없다. 이미 UNKNOWN인 실행은 원인 확인과 공식 복구 후 재시도해야 한다.

### Mac 백엔드

현재 사용하는 `server-allday-backend`에 이 저장소의 같은 폴더 소스를 반영한다. 실행 프로필 예시는 `config/real-test.runtime-profile.example.json`이며, 기존 환경에는 `.local/runtime-profile.json`으로 적용한다. 새 DB로 바꾸지 않는다.

```bash
python3 scripts/local.py connect-start
ngrok http http://127.0.0.1:18082
```

각 명령은 백엔드 폴더에서 실행하고 ngrok는 별도 터미널에서 실행한다. 이미 ngrok가 켜져 있으면 기존 터널을 유지한다. 백엔드 소스 변경 후에는 `python3 scripts/local.py demo-stop`으로 API만 종료한 다음 `connect-start`한다.

### Windows 관리 서버

현재 사용 중인 관리 서버 폴더에서 기존 프로그램을 종료한 뒤, 이 저장소의 `windows-manager/server-allday-manager` 소스를 덮어쓴다. `.local`·SSH 키·실행 DB는 삭제하거나 교체하지 않는다. 기존 config.json의 `mode=PROXMOX`, `gateway_protocol=NODE_HELPER_V02`, 장비 57 설정을 유지한다.

```powershell
py -3 scripts/local.py stop
# 새 소스를 덮어쓴 다음 아래 명령 실행
py -3 -m pip install --require-hashes -r requirements.txt
py -3 scripts/local.py check-config
py -3 scripts/local.py run
```

관리 프로그램은 한 개만 실행한다. Helper 소스는 이번에 변경하지 않았으므로 이미 설치된 같은 버전을 재설치할 필요는 없다.

## 인증과 검증 범위

현재 시험 프로필은 사용자 access/refresh 토큰을 만료 없이 사용한다. worker 토큰도 정적 설정값이다. 로그아웃·계정 정지 시에는 인증이 취소된다. 공개 ngrok를 통해 VM 제어가 가능하므로 인증은 계속 필요하다. 작업 실행 lease와 학생 접속 lease는 인증 토큰과 별개이며 계속 갱신·검사한다.

최신 검수 범위와 미완료 항목은 [2026-11-05 추가 검수·장애 복구](docs/추가_검수와_장애_복구_2026-11-05.md), [실제 Shell을 연 상태의 자동 대여·반납](docs/콘솔을_연_상태의_VM_대여반납_검수_2026-11-04.md)을 확인한다. [2026-11-03 예약·즉시 대여 검증](docs/예약_자동시작과_즉시대여_검증_2026-11-03.md)도 보존한다. 이전 `verification-2026-10-29.json`의 연속 대여 검사는 실제 Java HTTP API·PostgreSQL·worker·Agent·Helper 상태 전이를 사용하고, Proxmox·SSH·게스트·네트워크 장비 경계는 모의 처리한 기록이다.
