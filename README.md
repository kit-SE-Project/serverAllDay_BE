# Server AllDay 백엔드 · Windows 관리 서버

2026-10-29 통합 수정본. 관리 서버와 Helper는 `serverallday/serverAllDay_md`의 `356f303f3928f2074718bc02e2bfa5f44084fba8`에서 가져왔다. 백엔드는 Mac에서 사용하던 프로젝트를 포함한다.

| 위치 | 역할 |
| --- | --- |
| `server-allday-backend` | Java 21 / Spring Boot / PostgreSQL, 인증·예약·작업 큐·반납 판정 |
| `windows-manager/server-allday-manager` | Python worker·Agent, Proxmox API·Node Helper 연결 |
| `proxmox-node-helper/source/node-helper` | 기존 대여 서버용 Helper 원본 |
| `tools/test_rental_cycle.py` | 분리된 시험 DB와 모의 장비로 연속 대여·반납 검사 |

프론트 → Mac 백엔드(ngrok) ← Windows worker → Proxmox / Node Helper → 학생 VM 순서다. Mac에서 대여 서버에 직접 명령하지 않는다.

## 이번 수정

- Agent 실행이 시작되지 않은 작업은 worker의 영속 기록을 확인한 뒤 실행 잠금만 해제한다. 10초 후 재확인하며, 반납으로 바뀐 이전 준비 작업은 종료한다. 실제 실행 결과가 UNKNOWN인 작업은 이 방식으로 풀지 않는다.
- 장비마다 작업을 하나씩 가져와 PREPARE 완료·보고 전에 START가 앞서지 않게 했다.
- PREPARE 재시도는 기존 snippet 암호 해시와 디스크 등록을 재사용한다. 반납 완료 보고가 유실됐으면 Helper의 보존 기록과 실제 정리 상태를 다시 확인한다.
- 반납은 VM·디스크·snippet·접속 경로 정리를 확인한 뒤에만 완료한다. 확인된 반납 후 같은 VMID·IP로 다음 대여가 가능하다.
- `gpuEnabled=false`, `gpuMappingRef=null`인 내장 그래픽 시험은 PCI 패스스루를 요청하지 않는다. 미확인 VM 소유권은 `RESOURCE_LOCK_UNKNOWN`으로 구분한다.
- 시험 계정 10000·10001, 장비 57의 즉시 예약 설정을 제공한다. 다른 예약과 충돌 검사·소유권 검사는 유지한다.

## 현재 연결 환경에 적용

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

최신 결과는 `verification-2026-10-29.json`을 확인한다. 연속 대여 검사는 실제 Java HTTP API·PostgreSQL·worker·Agent·Helper 상태 전이를 사용하고, Proxmox·SSH·게스트·네트워크 장비 경계는 모의 처리한다. 이 검사를 실제 Windows·물리 Proxmox에서의 성공으로 해석하면 안 된다.
