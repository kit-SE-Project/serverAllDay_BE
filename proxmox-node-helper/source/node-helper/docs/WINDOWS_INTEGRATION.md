# Windows 관리 서버 연결과 v0.2.0 변경 사항

이 파일은 실제 팀 관리 서버 소스를 확보하지 않은 상태에서 만든 **연결 계약과 참조 코드**입니다.
`integration/windows_adapter.py`는 동작하는 변환·SSH 전송 코드지만 기존 Windows 서비스에
자동으로 설치되거나 연결되는 프로그램은 아닙니다. 기존 open/close/check의 실제 필드와
응답 모델은 관리 서버 담당자가 이 계약에 맞춰 연결해야 합니다.

## 1. 세 가지 수정

| 기존 문제 | 변경 |
|---|---|
| B가 죽어도 허용 규칙이 남음 | nftables access_lease set의 커널 timeout. 갱신 없으면 트래픽 차단 |
| open/close/check 형식 불일치 | ManagerAdapter가 Helper JSON으로 변환. claim/renew 단계 추가 |
| 백엔드 generation과 Helper generation 혼용 | controlRevision과 helperGeneration을 분리. 오래된 revision 영속 차단 |

## 2. 자동 만료의 정확한 동작

APPLY는 기본 60초 동안만 전달 트래픽을 허용합니다. B는 예를 들어 20초마다
RENEW를 보내고 각 갱신은 새 commandId를 사용합니다. 5~120초 범위의 leaseSeconds를
명시할 수 있습니다. 커널 타이머이므로 B·Helper가 둘 다 종료되어도 만료됩니다.

확인된 established 연결보다 먼저 lease를 검사하므로 이미 연결된 SSH와 Jupyter
터널도 만료 이후 데이터를 전달하지 못합니다. TCP FIN/RST를 보내는 기능은 아니므로
학생 화면에는 연결이 잠시 멈춘 것처럼 보일 수 있습니다. VM 연산·디스크·프로세스는
그대로입니다. VM 종료·GPU 회수까지 보장하려면 별도의 로컬 운영 정책이 필요합니다.

lease만 사라지고 DNAT map·active_vm·conntrack 기록은 남을 수 있습니다. 이는 접속이
열려 있다는 뜻이 아닙니다. READ_STATUS의 accessEnabled를 읽습니다. 복구 때 B가
DISABLE_INGRESS로 map/set/이전 연결을 정리합니다. 학교 라우터 규칙은 변경하지 않습니다.

만료한 접속은 RENEW로 되살릴 수 없습니다. 갱신은 해당 원소를 delete+add하는 단일
커널 트랜잭션입니다. 이미 만료돼 원소가 없으면 새 원소 추가까지 함께 실패합니다.
다시 열려면 현 예약·revision·소유권을 재확인하고 DISABLE 후 새로운 APPLY가 필요합니다.
같은 APPLY나 RENEW 요청을 재전송해도 저장 응답만 반환하고 TTL을 연장하지 않습니다.

TTL은 **실제 커널 적용 시점부터** 계산합니다. 예약 종료 시각이 아니라는 점에 주의하세요.
B는 매 갱신 전 최신 예약 상태, 종료까지 남은 시간, 백엔드 권한 확인 유효 기간을 확인합니다.
백엔드 통신이 끊겼는데 무조건 갱신하는 루프를 만들면 B 장애만 방어하고 서비스 단절은
방어하지 못합니다. TTL을 권한 유효 기간·예약 잔여 시간 이하로 줄이고 5초 미만이면
차단합니다. 정확한 예약 종료에는 별도 close 작업도 실행합니다. 큐 지연·통신 지연은
완전히 제거할 수 없으므로 엄격한 절대 종료 시각 보장이 필요하면 별도 계약이 필요합니다.

## 3. 번호를 나누는 법

- controlRevision: 서버별로 영속 저장하는 단조 증가 작업 의도 번호. 시작·정지·반납·사용자
  전환 등 **원하는 상태가 바뀔 때** 증가합니다. 대여마다 0으로 초기화하면 안 됩니다.
- Helper generation: Helper가 정지·작업 없음·이전 접속 정리를 확인한 소유권 인계 번호.
  ADVANCE_GENERATION에서만 정확히 1 증가합니다.
- commandId: 한 단계 요청의 재전송 식별자. 같은 요청은 같은 ID·본문을 재사용합니다.

최초 controlRevision을 보낸 이후 모든 변경 명령(REGISTER/PUT/REMOVE/RELEASE 포함)에
이 필드가 필수입니다. 더 낮은 번호는 STALE_CONTROL_REVISION으로 거부합니다. 같은 의도의
서로 다른 단계는 같은 revision을 사용합니다. 더 높은 번호가 유효한 세대로 접수되면
그 단계가 이후 실패하더라도 이전 revision으로 돌아가지 않습니다. 부팅 초기화도 번호를
초기화하지 않습니다. 복구 작업에는 현재 또는 새로운 의도를 사용합니다.

백엔드가 가진 번호가 서버별이 아니라 계약별이면 B의 영속 DB에 별도의 서버별 번호를
추가하고 원본 계약 revision과 매핑해야 합니다. 원본 값을 무조건 그대로 쓰지 마세요.

| 시점 | controlRevision | Helper generation | 동작 |
|---|---|---|---|
| A 시작 준비 | 37 | 0 → 1 | claim 후 응답의 generation=1 저장 |
| A 실행 완료 | 37 | 1 | open |
| A 종료 | 38 | 1 | close 후 Proxmox shutdown·정지 확인 |
| B 시작 준비 | 39 | 1 → 2 | claim 후 generation=2 저장 |
| B 실행 완료 | 39 | 2 | open, 현재 유효하면 renew |
| 늦은 A open | 37 | 1 | 세대 또는 revision 불일치로 거부 |

claim은 VM을 시작하지 않습니다. 이전 VM이 stopped이고 진행 UPID가 없어야 성공합니다.
세대번호가 맞지 않을 때 READ_STATUS의 최신 번호로 옛 open을 재작성하지 않습니다.
관측은 복구 판단에 사용하고, 현재 작업을 다시 유효하다고 승인하는 근거로 쓰지 않습니다.

## 4. 실제 코드 연결 예제

Windows에 Python 3.11 이상과 Windows OpenSSH Client가 있다고 가정합니다.
프로젝트 루트가 Python import 경로에 포함되도록 코드와 integration 폴더를 함께 배포합니다.
Java Agent라면 동일 계약을 ProcessBuilder/Jackson으로 구현해도 됩니다.

```python
from integration.windows_adapter import ManagerAdapter, SshTransport

transport = SshTransport(
    host="192.0.2.20",                  # C의 내부 관리 IP, 예시값
    key_file=r"C:\ServerAllday\keys\node-helper",
    known_hosts_file=r"C:\ServerAllday\keys\known_hosts",
)
adapter = ManagerAdapter(server_id=1, transport=transport)

status = adapter.handle({"action": "check", "commandId": "check-unique-id", "serverId": 1})
```

check 결과는 `helperResponse.result`에 있습니다. SSH 호스트키를 미리 신뢰 등록하고
키 파일 ACL을 관리 서비스 계정에만 허용합니다. worker_token은 이 SSH 요청에 넣지 않습니다.
그 토큰은 A ↔ B 인증에만 사용합니다. 추가 HTTP 포트를 열지 않습니다.

아래는 순서 예시입니다. 실제 코드에서는 commandId·revision·응답 generation을 영속
저장합니다. claim의 0은 이번 작업에 저장한 expected Helper generation이지 무조건 0이 아닙니다.

```json
{"action":"claim","commandId":"start-37-claim","serverId":1,"controlRevision":37,"helperGeneration":0,"rentalId":1042}
```

Helper generation=1이 반환됐으면 이를 저장한 뒤 Proxmox start/건강검사를 실행합니다.
재전송에서는 위 본문과 ID를 그대로 유지하고 generation을 1로 바꿔 보내지 않습니다.

```json
{"action":"open","commandId":"start-37-open","serverId":1,"controlRevision":37,"helperGeneration":1,"rentalId":1042,"leaseSeconds":60}
```

실제 Helper에는 다음처럼 변환되어 전달됩니다.

```json
{"schemaVersion":1,"commandId":"start-37-open","serverId":1,"controlRevision":37,"generation":1,"operation":"APPLY_INGRESS","payload":{"rentalId":1042,"leaseSeconds":60}}
```

```json
{"action":"renew","commandId":"heartbeat-37-001","serverId":1,"controlRevision":37,"helperGeneration":1,"rentalId":1042,"leaseSeconds":60}
{"action":"close","commandId":"stop-38-close","serverId":1,"controlRevision":38,"helperGeneration":1}
```

ManagerAdapter 응답은 action/ok/code/commandId/serverId/helperResponse입니다. 기존
Windows Agent의 성공·실패 DTO는 이 결과에 맞춰 변환해야 합니다. 모든 예외와
helperResponse.replayed/historicalResult도 처리합니다. 전송 timeout은 실패 확정이 아닌
TRANSPORT_UNCERTAIN이며 PVE start를 무조건 반복하면 안 됩니다.

## 5. Windows 관리 서버에서 추가할 작업

1. 서버별 단일 큐에 준비·close·shutdown·claim·start·open·renew를 함께 직렬화합니다.
2. 예약과 의도 revision을 저장하고, 계약 취소·종료·오류 때 갱신을 즉시 중단합니다.
3. REGISTER_RESOURCE/PUT_SNIPPET은 API.md 원형으로 보내되 controlRevision을 함께 보냅니다.
4. claim 성공 generation과 원본 commandId를 저장합니다. 프로세스 재시작 때 관측·복구합니다.
5. open 성공 후 유효한 작업만 20초 주기로 renew합니다. 서비스 장애 때의 갱신 중단을 시험합니다.
6. close를 확인한 뒤 PVE shutdown·정지 확인, 다음 claim을 실행합니다.
7. 최종 반납은 기존 DELETE/REMOVE/VERIFY/RELEASE 파이프라인을 따릅니다.

이 참조 변환기는 예약 DB·PVE start·주기 스케줄러 자체를 구현하지 않습니다. 기존 B 코드의
해당 부분에 연결하는 부품입니다. 실제 소스 확인 없이 기존 요청 형식을 추정하지 않았습니다.

## 6. v0.1.0에서 안전하게 업그레이드

점검 시간에 별도 콘솔/관리 SSH 접속 경로를 확보한 뒤 진행합니다.

1. 새 대여 작업과 갱신을 멈추고 기존 버전의 DISABLE_INGRESS 성공을 확인합니다.
2. 기존 학생 VM/UPID 상태를 확인합니다. 필요하면 정상 종료하고 점검 상태로 둡니다.
3. root 전용 위치에 설정과 SQLite 상태를 백업합니다. 비밀 정보가 있는 백업을 공유하지 않습니다.
4. `apt install ./server-allday-node-helper_0.2.0_all.deb`로 코드를 갱신합니다.
5. INSTALL.md의 `deploy/install.py --check-only` 후 실제 installer를 재실행합니다.
6. `systemctl restart allday-node-helper-bootstrap.service`로 새 빈 규칙을 적용합니다.
7. READ_STATUS에서 빈 대상·accessEnabled=false·기존 generation 유지 여부를 확인합니다.
8. 갱신까지 구현된 B를 연결한 후 시험 VM 하나로 시작합니다. 이전 DB를 삭제하지 않습니다.

두 버전의 nft 규칙 구조를 섞으면 RULES_DRIFT가 발생합니다. 코드만 갱신한 채 기존
규칙을 억지로 통과시키지 않습니다. 처음 controlRevision을 활성화한 뒤 구버전 B로
되돌리면 변경 요청이 거부되므로, 롤백도 별도 점검·번호 정책 확인이 필요합니다.

## 7. 반드시 같이 확인할 장비 시험

- 갱신 중 새·기존 학생 SSH 연결이 유지되는지.
- Windows 전원 중단·SSH 단절·백엔드 단절 각각에서 마지막 TTL 이후 전달이 차단되는지.
- 만료된 renew, 예전 open/close/claim과 재전송이 접속을 되살리지 못하는지.
- B 재시작·C 재부팅 후 controlRevision/generation이 유지되고 자동 접속이 열리지 않는지.
- 학교 라우터·Proxmox 방화벽·실제 GPU·학생 로그인 공동 시험.

구현 근거: [nftables timeout sets](https://wiki.nftables.org/wiki-nftables/index.php/Sets),
[libnftables JSON](https://manpages.debian.org/trixie/libnftables1/libnftables-json.5.en.html).
