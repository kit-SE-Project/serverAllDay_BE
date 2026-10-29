# Windows 관리 컴퓨터 서버

**2026-10-29 통합 수정본:** 최신 적용 방법과 검증 범위는 [저장소 안내](../../README.md)를 먼저 확인한다. 백엔드 문서는 `../../server-allday-backend/docs`에 있다. 아래 날짜별 기록은 당시 검사 결과다.

**2026-10-27 최신 Helper 연결:** [실제 VM 첫 연결](docs/실제_VM_첫연결_2026-10-27.md). Node Helper v0.2용 JSON/SSH 드라이버와 원본 Helper 모의 연동 검사를 추가했다. Windows에서는 최신 전달본으로 갱신하고 `scripts/probe_equipment.py` 결과를 먼저 확인한다. 실제 Proxmox VM 실행은 아직 미검증이다.

**같은 날 앞선 GPU 변경:** [pve01 · GPU 미사용 설정과 전달 코드](docs/pve01_GPU미사용_적용_2026-10-27.md). 실제 장비는 backend serverId 57, Proxmox pve01, GPU 사용 false/mapping null이다. 관리 코드 36개 검사 통과. Windows에 적용된 별도 Helper 어댑터와 비교·병합하고 기존 토큰·SQLite를 유지한다.

**처음 설치:** [Windows 설치·실행 가이드](Windows_설치_실행_가이드.md)에 프로그램 일괄 설치, Git으로 코드 받기, 비공개 연결 파일 준비, 설정·실행·중지 명령을 정리했다.

**현재 실장비 진행 기준(2026-10-23):** [담당별 설치·연동 실행 계획](docs/실장비_연동_담당별_실행계획_2026-10-23.md)과 [설정값 기입표](docs/실장비_설정값_기입표_2026-10-23.md)를 먼저 본다.

**팀원 Node Helper v0.2.0 검토:** [새 검토 결과](docs/노드헬퍼_v02_검토결과_2026-10-23.md). 헬퍼는 이미 구현됐고 접속 자동 만료·RENEW·Windows 참조 어댑터가 포함됐다. Mac 일반 검사 54개 통과·Linux 커널 전용 2개 제외, 모의 전환 20회 성공. 기존 관리 서버에 어댑터를 연결하고 실제 Proxmox에서 설치·통합 시험하는 작업은 남아 있다. 아래의 기존 iptables Gateway 설명은 현재 관리 서버 코드 설명이며 새 헬퍼와 자동 호환되는 것은 아니다.

**백엔드 계약 갱신:** 현재 0.5.0 / API 52개이며 서버 수정·삭제와 대여 사양 snapshot을 추가했다. 관리 worker API는 호환된다. [프론트 연동 계약](../server-allday-backend/docs/프론트_API_연동_요청서_답변_2026-10-14.md)을 확인한다. 아래 시험 개수는 관리 서버 전달 시점의 기록이다.

**관리 컴퓨터 전달·터미널 실행:** [관리컴퓨터_터미널_실행.md](관리컴퓨터_터미널_실행.md)를 먼저 본다. `Server_Allday_관리컴퓨터_전달용_2026-10-14.zip`은 관리 서버만 포함하며 인접 백엔드 소스 없이 설정·실행할 수 있다. 개발 Mac은 DEMO 시험 용도로 사용한다. 터미널 실행은 `py -3 scripts/local.py run`, 설정 확인은 `check-config`, 종료는 Ctrl+C 또는 `stop`이다.

2026-10-14 기준. 관리 컴퓨터 OS는 **Windows**, 대여 컴퓨터에는 **Proxmox**가 설치돼 있으며 주소는 **https://192.168.64.20:8006**이다. 여기에는 별도 관리 서버와 worker/Agent, 데모 실행기, 실제 Proxmox 연결 코드가 들어 있다. 로컬 Mac에서 데모는 검증했다. Windows에서의 실제 실행과 물리 장비 시험은 아직 하지 않았다.

## 어느 컴퓨터가 무엇을 하는가

```text
프론트 → 백엔드(인증·예약·PostgreSQL)
                  ↑ HTTPS / worker 토큰
        Windows 관리 서버(worker + Agent + SQLite)
                  ↓ HTTPS / Proxmox API 토큰
        대여 컴퓨터 Proxmox(192.168.64.20:8006)
                  ↓ 승인된 템플릿 복제
        학생용 VM
```

Windows 서버가 백엔드의 작업을 가져가는 구조다. 관리 서버 자체를 ngrok으로 공개할 필요가 없다. 프론트는 기존 백엔드 API를 사용한다. Proxmox 8006은 장비 관리 주소이며, 프론트 API 주소나 학생 VM의 SSH 주소와는 다르다.

백엔드는 예약, 소유자, 슬롯 시간, VMID·IP·GPU 배정, 암호 버전, 반납 판정을 맡는다. worker는 2초마다 작업을 확인하고 백엔드 소유권을 확보한다. Agent는 외부 작업을 실행하고 결과를 SQLite에 저장한다. 결과 전송은 재시도해도 같은 내용과 관측 시각을 사용한다.

## 현재 검증된 것

- 실제 PostgreSQL을 사용한 백엔드 자동 검사 70개 통과.
- 관리 서버 자동 검사 30개 통과: 인증, 동시 중복 요청, 소유자·revision 검증, 재시작, 결과 전송 끊김, 접근 차단 등.
- 실제 백엔드 HTTP 데모 검사 30개 통과: 로그인·예약·암호 변경·반납.
- 별도 관리 서버 HTTP 검사 7개 통과: 첫 슬롯 ACTIVE → STOP/GPU 분리 → RETAINED → 다음 슬롯에서 같은 VMID START → 최종 반납.
- 완료 작업을 보존한 채 관리 서버 종료·재시작 확인.
- 전달 ZIP만 임시 폴더에 풀어 인접 백엔드 코드 없이 설정·터미널 실행·상태·중지·재실행·Ctrl+C 검사 9개 통과. 모의 백엔드를 사용했고 Mac에서 시험했다.

VM·SSH·GPU 결과는 **DEMO 시뮬레이션**이다. 실제 Proxmox에 생성·삭제 명령을 보내지 않았다. 이 Mac에서 192.168.64.20:8006 TCP 연결은 시간 초과였다. Windows 관리 PC에서 같은 망으로 접속할 수 있는지는 별도로 확인해야 한다.

시험 상세는 `docs/automatic-tests.json`, `docs/demo-e2e.json`, 옆 백엔드의 `docs/evidence/presentation-demo.json`에 있다. 이후 사용자가 ngrok을 직접 실행해 2026-10-23에는 공개 백엔드 연결과 Windows worker의 폴링·관측 응답을 확인했다. 이 연결 확인은 실제 VM·GPU 실행 검증과 별개다. 현재 공유 주소·프론트 API는 [2026-10-23 프론트 전달 문서](../server-allday-backend/docs/frontend-handoff-2026-10-23/README.md)를 본다.

## Mac에서 현재 데모 실행

캡디 폴더 안의 두 프로젝트를 함께 둔다. 경로에 공백·한글이 있으면 따옴표로 감싼다.

```bash
cd "/Users/injulmi/Desktop/캡디/server-allday-backend"
DEMO_WORKER_ENABLED=false CORS_ORIGIN=http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173 python3 scripts/local.py demo-start
cd "../server-allday-manager"
python3 scripts/local.py setup --backend-url http://127.0.0.1:18082
python3 scripts/local.py start
python3 scripts/local.py status
```

백엔드 http://127.0.0.1:18082, 관리 서버 http://127.0.0.1:19090/health. 첫 실행은 빌드 때문에 시간이 걸릴 수 있다. `start`는 백그라운드 실행하므로 명령을 친 터미널을 계속 열어둘 필요는 없다. 컴퓨터가 꺼지거나 잠자기에 들어가면 서비스가 중단된다.

별도 관리 서버를 사용할 때 백엔드 내장 데모 worker를 반드시 끈다. 이미 실행 중인 백엔드의 설정은 새 명령만으로 바뀌지 않는다. 기존 worker 모드를 바꾸려면 관리 서버를 중지하고 `demo-stop`, 위의 `demo-start` 순서로 다시 시작한다. DB 데이터를 초기화하지 않는다.

종료:

```bash
cd "/Users/injulmi/Desktop/캡디/server-allday-manager"
python3 scripts/local.py stop
cd "../server-allday-backend"
python3 scripts/sharing.py stop
python3 scripts/local.py demo-stop
```

## Windows 관리 컴퓨터에서 실행

Python 3.10 이상과 Python launcher `py`가 필요하다. 데모에는 추가 패키지 설치가 필요 없다. PowerShell에서 `py -3 --version`으로 먼저 확인한다.

1. 전달 ZIP의 `server-allday-manager`를 예를 들어 `C:\ServerAllday\server-allday-manager`에 푼다.
2. 백엔드가 실제로 접속 가능한 HTTPS 주소로 실행된 다음, 백엔드 컴퓨터에서 `setup --backend-url 실제주소`를 실행해 연결 파일을 만든다.
3. 백엔드의 `.local/manager-connection.json`을 별도 비공개 방법으로 Windows PC에 복사한다. 이 파일에는 worker 토큰이 있으므로 공개 ZIP·Git·프론트 코드에 넣지 않는다. 2026-10-23에는 현재 ngrok HTTPS 주소로 준비했다. 주소가 바뀌면 다시 확인하며 Mac의 127.0.0.1 주소는 Windows에서 사용할 수 없다.
4. 아래를 실행한다. 이때 `.local`에 Windows 현재 사용자와 SYSTEM 권한을 설정하고, 별도의 Agent 토큰과 worker ID를 생성한다.

```powershell
cd "C:\ServerAllday\server-allday-manager"
.\scripts\start-manager.ps1 -ConnectionFile "C:\ServerAllday\private\manager-connection.json"
py -3 scripts/local.py status
```

PowerShell에서 스크립트 실행이 제한되면 이 스크립트 한 번을 직접 지정한다. 시스템 전체 실행 정책을 바꾸지는 않는다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-manager.ps1 -ConnectionFile "C:\ServerAllday\private\manager-connection.json"
```

이미 설정된 다음 실행과 중지:

```powershell
py -3 scripts/local.py start
py -3 scripts/local.py status
py -3 scripts/local.py stop
```

백엔드 공개 주소가 바뀌면 **관리 서버를 중지**하고 `py -3 scripts/local.py setup --backend-url "https://새주소"`, `start`를 실행한다. 이 변경은 worker ID·Agent 토큰·SQLite 작업 기록을 보존한다.

Mac에서 만든 DEMO VM 기록은 Windows로 자동 이동하지 않는다. 발표를 Windows 관리 서버로 옮길 때는 진행 중인 Mac 데모 대여를 먼저 반납하고 Mac 관리 서버를 멈춘 후 Windows에서 새 데모 예약으로 시험한다. 한 물리 장비는 한 관리 서버에 배정하고, 실제 모드에서는 `server_ids`를 명시한다.

Windows 로그인 후 자동 실행은 초기 설정·연결 시험을 마친 다음 선택적으로 등록한다:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-logon-task.ps1
```

작업 스케줄러의 `ServerAlldayManager`이며 **사용자가 로그인할 때 실행**된다. 부팅 직후·로그인 전 실행이나 서비스 장애 자동 재시작을 보장하는 Windows 서비스는 아니다. 등록만으로 PC를 끄거나 잠자기에 넣어도 실행되지는 않는다. 삭제: `Unregister-ScheduledTask -TaskName "ServerAlldayManager" -Confirm:$false`.

## 인증·작업 기록

| 구간 | 인증 | 공개 여부 |
| --- | --- | --- |
| 프론트 → 백엔드 | 로그인 access JWT | HTTPS 백엔드 주소 |
| 관리 worker → 백엔드 `/api/internal/**` | 백엔드 private worker 토큰 | 학생 JWT 사용 불가 |
| 관리 서버 `/v1/**` | 별도 Agent 토큰 | 기본 localhost 전용 |
| Windows → Proxmox | 별도 Proxmox API 토큰 + 검증되는 CA 인증서 | 사설망 |
| Windows → Linux SSH 게이트웨이 | 지정 SSH 키 + 사전 확인된 호스트 키 | 사설망 |

`.local/config.json`에 인증 설정, `.local/state.sqlite3`에 작업·단계·UPID·전송 대기 결과가 저장된다. 같은 `commandId`를 같은 내용으로 보내면 원래 operation을 반환하고 내용이 바뀌면 409다. 서버 하나에 진행 또는 UNKNOWN 작업이 있으면 다른 명령을 막는다. 학생 VM 암호는 백엔드에서 작업 직전에 메모리로 받아 적용하며 OperationStore와 로그에 평문으로 저장하지 않는다. 데모에는 암호 해시만 저장한다.

중간에 종료된 RUNNING 작업은 재시작 시 UNKNOWN이 된다. 자동 VM 생성·삭제 반복을 하지 않는다. `/v1/recovery`로 확인하고 **실제 작업 종료·접근 차단·장비 상태를 확인한 뒤** 백엔드의 운영 복구 절차를 적용해야 한다. UNKNOWN 작업을 자동 해결하는 API나 Windows 복구 화면은 아직 없다. SQLite 파일을 지워서 작업을 다시 실행하면 안 된다.

관리 서버 API 7개는 `docs/openapi.json`에 있다. 프론트가 이 API나 worker/Agent 토큰을 사용할 필요는 없다.

## 실제 Proxmox로 바꾸기 전

`docs/실제_Proxmox_연결.md`를 따른다. 주소 하나만 넣어서 바로 VM을 생성할 수는 없다. **노드명, 승인 템플릿 VMID, GPU mapping, VM 전용 네트워크, API 토큰 권한·CA, SSH 접속 경로**가 필요하다.

`config.windows.example.json`은 실주소가 들어 있는 예시이며 비밀값·노드·GPU 등은 빈 자리 표시다. `.local/config.json`에 필요한 내용을 병합하고 `mode=PROXMOX`, `server_ids`, 두 실장비 확인 플래그를 설정한다. 설정만 바꾸어 장비가 검증 완료되었다고 판정하지 않는다. DEMO 장비와 실제 MANUAL/AGENT 장비는 코드에서 구분하여 교차 실행을 거부한다.

실제 SSH 접근은 Linux 게이트웨이의 전용 iptables 규칙으로 열고 닫는다. Windows에서 SSH로 제한된 helper를 호출한다. 백엔드 연결이 끊기면 관리 서버는 접근 차단을 시도하고, Windows가 멈춰도 Linux의 독립 만료 타이머가 SSH 규칙을 제거한다. 이 helper와 타이머는 아직 실제 장비에 설치하지 않았다.

## 시험 재실행

```bash
python3 scripts/local.py test
python3 scripts/demo_e2e.py
```

Windows에서는 `python3` 대신 `py -3`를 쓴다. Linux 게이트웨이 전용 검사 세 개는 Windows에서 건너뛴다. `demo_e2e.py`는 실행 중인 DEMO 백엔드와 관리 서버가 필요하고, 자체 시험 예약을 만들고 반납한다. 시험 도중 실패한 예약은 백엔드에서 상태를 확인해 처리해야 한다. Docker·Ubuntu service 파일은 대안 배포 자료이며 이번에 실행 검증하지 않았다.
