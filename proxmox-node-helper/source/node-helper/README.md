# Server Allday Node Helper

Proxmox 호스트에 설치하는 Python 3 실행 도구입니다. 중간 관리 서버가 내부 관리 SSH로 JSON을 보내면, 허용된 작업을 수행하고 JSON 결과를 반환합니다. Python 3.11 이상과 표준 라이브러리를 사용합니다. 웹 서버와 추가 수신 포트는 없습니다.

실제 호스트용 실행 코드와 Windows/Linux에서 실행할 수 있는 파일 기반 시뮬레이션이 들어 있습니다. 기본 설정은 `simulation`입니다. 실제 장비와 관리 Agent를 연결하기 전에는 Proxmox 설치·동작 완료로 판단하지 않습니다.

설치 파일은 `server-allday-node-helper_0.2.0_all.deb`, 수정 가능한 소스 묶음은 `Server_Allday_Node_Helper_v0.2.0.zip`입니다. 패키지 설치 후 장비 설정과 B 공개키를 지정하는 절차는 `docs/INSTALL.md`를 따릅니다. 검증 범위와 결과는 `docs/VERIFICATION.md`에 기록했습니다.

v0.2.0은 관리 서버 장애 시 접속 자동 만료, 별도 작업 revision 검사, Windows SSH 변환 예제를 추가했습니다. **관리 서버는 접속을 연 뒤 주기적으로 갱신해야 합니다.** 기존 관리 서버에 이미 통합된 상태는 아닙니다. 변경 사항과 연결 순서는 `docs/WINDOWS_INTEGRATION.md`부터 확인합니다.

## 먼저 실행해 보기

이 `node-helper` 폴더에서 실행합니다.

```powershell
python -m unittest discover -s tests -v
python run_demo.py
```

`run_demo.py`는 별도의 `.runtime/demos/<새 ID>/` 폴더에서 VM A/B 전환 20회와 최종 정리를 시뮬레이션합니다. 기존 개발 데이터와 호스트 네트워크를 변경하지 않습니다. 마지막 출력의 `report` 경로에서 명령별 JSON 결과를 확인할 수 있습니다. 이 데모의 비밀번호 해시는 형식 검증용 가짜 값이며 실제 Ubuntu 로그인에 사용하지 않습니다.

단일 명령을 직접 보내려면 먼저 초기화합니다.

```powershell
python run_helper.py --config config/dev.json bootstrap
Get-Content -Raw examples/register.json | python run_helper.py --config config/dev.json serve
Get-Content -Raw examples/status.json | python run_helper.py --config config/dev.json serve
```

Linux에서는 입력 파일을 `< examples/status.json` 형식으로 전달할 수 있습니다. 한 번 실행할 때 JSON 문서 하나를 보내고 입력 스트림을 닫습니다. 출력은 JSON 한 줄이며 성공 종료 코드는 0, 실패는 1입니다.

## 제공하는 기능

| 명령 | 동작 |
|---|---|
| `REGISTER_RESOURCE` | 대여 ID·VMID·사설 IP·디스크 목록 등록. 사용 중인 VMID/IP 중복 방지 |
| `PUT_SNIPPET` | 계정·비밀번호 해시·호스트명으로 user-data 생성. 신뢰 설정의 IP·게이트웨이·DNS로 network-data 생성. 메타데이터와 함께 저장·해시 검사 |
| `REMOVE_SNIPPET` | VM 삭제 확인 후 해당 대여의 설정 파일 3개만 삭제 |
| `ADVANCE_GENERATION` | 접속 차단·연결 정리·이전 학생 VM 정지·진행 작업 없음 확인 후 다음 대여로 세대번호 변경 |
| `APPLY_INGRESS` | 소유권·세대·단일 실행 VM·설정 파일·SSH 응답을 확인한 뒤 학생 접속 대상 적용 |
| `RENEW_INGRESS` | 현재 살아 있는 접속 허용만 갱신. 기본 60초, 허용 5~120초. 만료·차단된 접속은 다시 열지 않음 |
| `DISABLE_INGRESS` | 접속 대상과 활성 VM 허용 목록을 동시에 비우고 이전 VM 연결 기록만 삭제 |
| `READ_STATUS` | 현재 세대·소유자·규칙·VM·진행 작업·복구 필요 여부 조회 |
| `VERIFY_CLEANUP` | VM·진행 작업·허용 저장소의 디스크/백업·설정 파일·접속 규칙·연결·로컬 상태 검사 |
| `RELEASE_RESOURCE` | 모든 정리 결과가 PASS일 때만 VMID/IP의 로컬 점유 해제 |

클라이언트가 임의 셸 명령·파일 경로·게이트웨이·포트를 전달할 수 없습니다. 포트·망·DNS·저장소는 호스트의 관리자 설정에서 읽습니다. 계정에는 sudo 권한을 부여하지 않습니다. 실제 학생 비밀번호 생성·암호화 보관은 서비스/Agent의 담당이며, Helper에는 SHA-512 crypt 해시만 전달합니다.

## 전체 처리 순서

```mermaid
sequenceDiagram
    participant A as 서비스·Worker
    participant B as 관리 Agent
    participant H as Node Helper
    participant P as Proxmox
    A->>B: 준비 작업·대여 ID·서버 ID
    B->>H: REGISTER_RESOURCE / PUT_SNIPPET
    H-->>B: 검증된 파일 참조
    B->>P: REST API로 clone 완료 확인·cicustom 설정
    B->>H: DISABLE_INGRESS
    B->>P: 이전 VM shutdown·stopped 확인
    B->>H: ADVANCE_GENERATION
    H-->>B: 실제 정지·작업 없음 확인
    B->>P: 다음 VM start·GPU/Jupyter 검사
    B->>H: APPLY_INGRESS
    H-->>B: SSH 확인·DNAT 적용 결과
    loop 현재 예약과 작업 번호가 유효할 때만, 예: 20초마다
        B->>H: RENEW_INGRESS (새 commandId)
        H-->>B: 커널 접속 허용 만료 시간 갱신
    end
    B-->>A: 실제 이용 가능 상태
```

VM 복제·GPU 설정·시작·종료·삭제는 관리 Agent가 Proxmox REST API로 실행합니다. Helper의 `pvesh get`은 호스트에서 상태를 독립적으로 읽기 위한 조회입니다. Helper는 Proxmox 내부 소스나 학생 VM의 OS를 수정하지 않습니다.

## 중복과 실패 처리

- 호스트별 파일 잠금으로 Helper 실행을 하나씩 처리하고, SQLite에 명령 접수와 결과를 영속 저장합니다. 이 DB는 서비스의 PostgreSQL과 별개입니다.
- 같은 `commandId`와 같은 입력은 저장된 결과를 반환합니다. `replayed=true`, `historicalResult=true`는 당시 결과를 뜻합니다. 현재 접속 가능 여부는 `READ_STATUS`로 다시 확인합니다.
- 같은 ID의 다른 입력은 `COMMAND_ID_CONFLICT`로 거부합니다. 입력 해시만 저장하고 비밀번호 해시나 원본 요청 전체를 감사 로그에 저장하지 않습니다.
- 접수 후 프로세스가 죽어 결과가 없으면 `OPERATION_UNCERTAIN`으로 반환합니다. 원래 명령을 맹목적으로 반복하지 않습니다.
- 접속 변경 직전에 복구 필요 상태를 먼저 기록합니다. 결과를 확인하지 못하면 다음 사용자 접속을 열지 않습니다. 차단·재관측 후 새 명령 ID로 복구합니다.
- 재부팅 시 활성 접속을 복원하지 않습니다. 부팅 서비스가 빈 규칙을 적용하고 이전 연결을 정리합니다. 세대번호는 유지하며 Agent가 실제 상태를 확인한 뒤 다시 소유권을 설정합니다.

세대번호는 이미 Proxmox에 접수된 UPID를 취소하지 않습니다. 관리 Agent에서도 물리 서버별 단일 실행 큐, 만료/계약 revision 검사, 진행 중인 작업 확인이 필요합니다. Helper는 SSH 접속 직전의 호스트 상태를 검증하며 GPU·Jupyter·사용자 로그인 성공은 Agent가 별도로 검사합니다.

접속 허용은 커널 `access_lease` set의 timeout으로 만료됩니다. Helper 프로세스나 Windows가 살아 있어야 만료되는 구조가 아닙니다. 만료 시 새 연결과 기존 연결의 VM 전달 트래픽을 차단하며, VM 자체·디스크·연산은 정지시키지 않습니다. DNAT map이나 conntrack 기록이 물리적으로 즉시 삭제되는 것은 아니므로 `READ_STATUS.accessEnabled`로 실제 허용 여부를 판단하고 복구 시 `DISABLE_INGRESS`로 정리합니다. 직접 VM망에 접근하는 경로나 다른 브리지는 별도 방화벽 통제가 필요합니다.

## 파일 안내

| 파일 | 내용 |
|---|---|
| `node_helper/validation.py` | 명령·JSON·식별자·사설 IP·비밀번호 해시 검사 |
| `node_helper/snippets.py` | cloud-init 파일 생성·저장·참조·검사·삭제 |
| `node_helper/rules.py` | nftables JSON 생성·실제 규칙 비교 |
| `node_helper/host.py` | Linux 명령 실행과 파일 기반 모의 하드웨어 |
| `node_helper/store.py` | SQLite 결과·리소스·세대·감사 기록과 실행 잠금 |
| `node_helper/service.py` | 작업 순서·접속 전환·실패 처리·정리 검증 |
| `run_helper.py` | JSON 실행 진입점 |
| `deploy/` | Proxmox 설치 프로그램·SSH 진입점·부팅 서비스 |
| `docs/INSTALL.md` | 실제 장비 설치와 네트워크 설정 절차 |
| `docs/API.md` | 관리 Agent가 사용할 요청·응답 계약 |
| `integration/windows_adapter.py` | open/close/check/claim/renew 변환기와 Windows OpenSSH 전송 예제 |
| `docs/WINDOWS_INTEGRATION.md` | 자동 만료·별도 revision·기존 Agent 연결 및 업그레이드 절차 |
| `tests/` | 정상·동시성·장애·재전송·Linux 커널 시험 |

## 실제 Linux 규칙 검사

일반 자동 시험은 시스템 도구를 실행하지 않습니다. 다음 시험은 Linux root와 `nftables`, `conntrack`, `util-linux` 설치가 필요합니다. `unshare --net`으로 만든 별도 네트워크 공간에서 실제 커널 규칙 전환 20회, 잘못된 트랜잭션의 원상 유지, 이전 연결만 삭제, 다른 테이블 보존을 확인합니다.

```bash
sudo env ALLDAY_KERNEL_TESTS=1 python3 -m unittest tests.test_linux_kernel -v
```

Proxmox 실제 배포 전에는 설치 문서의 장비 인수 시험도 완료해야 합니다. 특히 학교 라우터의 외부/내부 포트 매핑, Proxmox 방화벽과의 공동 동작, conntrack zone, VM 인터페이스 이름은 실장비 값으로 확인합니다.

