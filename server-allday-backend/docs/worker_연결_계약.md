# worker·Agent 연결 계약 — 엄태원 연결용

**2026-10-14 추가:** 별도 Windows 관리 worker/Agent를 `../../server-allday-manager`에 구현하고 DEMO 연결을 검증했다. [실행·인증·복구 안내](../../server-allday-manager/README.md), [실장비 준비](../../server-allday-manager/docs/실제_Proxmox_연결.md)를 함께 확인한다. 현재 API 계약은 0.4.0이며 실장비 검증 완료를 의미하지 않는다.

서비스 PostgreSQL과 공개 API는 박준석 경계, 실제 PVE·Agent·영속 worker 실행은 엄태원 경계다. 이 문서는 현재 구현된 서비스 측 연결 계약이며 **팀 승인 전 제안**이다. B의 OperationStore는 별도 영속 저장소이고, A 서비스 DB의 job과 operation ID/command ID로 연결한다.

**2026-10-07 추가:** [수명주기·자원 연결 계약](서비스_수명주기_연결.md)에 장비 등록·allocator·START/STOP/만료·지속 건강 보고·실패·수동 복구 경로를 명시했다. 두 문서를 함께 사용한다.

## API와 식별자

사용자와 다른 `WORKER_TOKEN`을 Bearer로 보낸다. 내부 경로에는 학생·관리자 토큰이 통하지 않는다.

| 경로 | 용도 |
| --- | --- |
| GET `/api/internal/jobs` | 실행 시각이 도래한 현재 revision의 PENDING 작업 |
| POST `/api/internal/jobs/{id}/claim` | 서버별 실행 소유권 확보 |
| POST `/api/internal/jobs/{id}/heartbeat` | 120초 lease 갱신 |
| GET `/api/internal/jobs/{id}/pending-credential` | 현재 작업의 암호 전달 |
| POST `/api/internal/jobs/{id}/credential-applied` | 실제 VM의 암호 적용 결과 |
| POST `/api/internal/jobs/{id}/observation` | VM·건강·접근 경로 관측 결과 |
| POST `/api/internal/jobs/{id}/return-verification` | 최종 삭제 검증 결과 |

claim 입력: `{"workerId":"eom-worker-1"}`. 응답에는 job ID, rental/server ID, type, desiredRevision, retryCount, lockedUntil, commandId가 있다.

`commandId=job:{jobId}:attempt:{retryCount}:r{desiredRevision}`는 서비스의 현재 명령 시도 식별자다. Agent의 operationId·PVE UPID와 같은 값이라고 가정하지 않는다. Agent 명령·StoredOperation에 이 commandId와 GPU generation을 함께 전달한다.

heartbeat 입력: `{"workerId":"eom-worker-1","commandId":"…"}`. lease 만료 후에는 단순히 다시 실행하지 않는다. Agent/PVE의 기존 작업과 실제 자원을 수렴한 뒤 실패·SUPERSEDED·재시도 의도를 정한다. **만료된 RUNNING을 자동으로 회수해 중복 외부 명령을 보내는 데몬은 이 프로젝트에 없다.**

## DB 갱신 원칙

일관된 잠금 순서: `server_node → rental → job → gpu_lease`. API의 예약·취소·반납도 서버 행을 잠그므로 같은 규칙을 사용한다. 외부 PVE 작업을 기다리는 동안 DB 트랜잭션을 열어 두지 않는다.

- version: 계약 행 수정 경쟁 방어.
- desiredRevision: 취소·반납·재설정 등 현재 의도.
- GPU generation: 소유권 세대.
- retryCount와 commandId: 같은 job의 재시도 구분.
- lockedUntil: 현재 worker의 소유권 만료 시각.

이 값들은 서로 대체하지 않는다. 옛 revision·attempt·generation 결과는 현재 상태를 덮으면 안 된다. 현재 API는 commandId·revision·lease, 관측 결과는 GPU generation과 실제 DB 소유자까지 확인한다.

예약 시 PREPARE는 첫 슬롯 시작 전의 `next_run_at`으로 기록된다. job이 있다고 즉시 VM을 생성하지 않는다. claim은 계약을 PROVISIONING으로 바꾸고 version을 올린다. READY·ACTIVE는 준비·암호·건강·접근 조건을 관측한 뒤 기록한다.

## 자원은 외부 생성 전에 소유권을 기록한다

ResourceAllocator 연결 시 다음을 DB 트랜잭션에서 확보해야 한다.

1. `vmid_allocation`: kind=RENTAL, rental/server ID, 사용할 VMID. 활성 VMID는 템플릿과 계약 VM을 포함해 전역 UNIQUE.
2. `ip_lease`: 실제 노드 대역의 IP. 임의 다른 노드 IP를 쓰지 않는다.
3. `resource_manifest`: 소유 VMID, volume/snippet/진입 규칙/생성 명령 ID 목록. 생성 단계마다 소유 목록을 영속 기록한다.
4. `gpu_lease`: 실제 GPU 이전·검증과 일치한 소유 계약·VMID·generation.

템플릿 VMID도 먼저 kind=TEMPLATE 할당 원장에 넣고 template_version에 연결한다. active_template_version_id는 같은 서버 템플릿만 참조할 수 있다.

관리자 장비 설정·템플릿 승인 API와 pool 기반 allocator를 추가했다. 실제 값 등록 후 worker가 resources API로 VMID/IP/GPU를 확보하고 manifest API로 생성 목록을 추가한다. 소유권이 없는 VMID/IP 또는 manifest 없이 READY 보고를 보내면 거절된다. 실제 PVE 템플릿 생성·검증은 Agent와 장비에서 먼저 수행해야 한다.

## 암호 적용

다음 GET의 query에 workerId와 claim의 commandId를 보낸다.

```text
/api/internal/jobs/{id}/pending-credential?workerId=eom-worker-1&commandId=…
```

암호 응답은 PREPARE 또는 RESET_CREDENTIAL의 유효한 소유권에서만 제공한다. 비밀을 로그·명령 인자·감사·OperationStore의 평문 결과에 복사하지 않는다. B로 전달되는 구체 비밀 경로는 실제 채널과 맞춰야 한다.

적용 결과:

```json
{"workerId":"eom-worker-1","commandId":"…","credentialVersion":1,"desiredRevision":0,"operationId":"…","upid":"…","passed":true}
```

- true: 해당 버전이 실제 VM에 적용됐다고 확인. 기존 ACTIVE를 RETIRED, 새 버전을 ACTIVE로 전환.
- false: 미적용이 확실한 실패. 기존 ACTIVE는 유지.
- null: 적용 여부를 모름. CREDENTIAL_APPLY_UNKNOWN을 기록하고 사용자 암호 조회·접속 안내를 보류. 실제 접근 차단과 복구는 worker가 수행.

PREPARE의 암호 성공만으로 job이나 VM 준비를 완료하지 않는다. 그 후 observation이 필요하다. 재설정 실패 재시도는 새 pending 버전을 만들고, 원래 ACTIVE는 실제 새 적용이 확인될 때까지 유지한다.

## 준비·시작·정지 관측

```json
{
 "workerId":"eom-worker-1", "commandId":"…", "desiredRevision":0,
 "vmid":2000, "ip":"192.168.101.10", "gpuGeneration":7,
 "observedAt":"2026-10-06T03:00:00Z", "vmState":"RUNNING",
 "healthPassed":true, "accessEnabled":false,
 "hostKeyFingerprint":"SHA256:…", "operationId":"…", "upid":"…"
}
```

위 주소와 VMID는 형식 예시다. 실제 할당 원장의 값으로 교체한다.

VMID/IP/manifest 소유권과 GPU generation을 검사한다. RUNNING이면 GPU 현재 소유자도 일치해야 한다. 접근을 true로 보고하려면 현재 슬롯·건강 성공·ACTIVE 암호·호스트키가 모두 필요하다. 관측은 120초 이내이며 미래 5초까지 허용한다.

시작 전 성공은 READY, 슬롯 내 실행·접근 개방 성공은 ACTIVE, 비연속 슬롯 사이 보존은 RETAINED다. 슬롯의 ACTIVE·COMPLETED도 함께 수렴한다. 만료 뒤에는 준비 결과로 다시 READY를 만들지 않고 반납 흐름이 필요하다.

Reconciler의 지속 관측은 동일한 revision·VMID·generation·소유권 조건으로 DB에 반영해야 한다. 여기의 observation API는 작업 결과용이다. 주기적 결과는 새 health API로 보고하며, 실제 health를 수집하는 데몬은 worker/Agent에서 연결해야 한다. 관측이 오래되면 API는 접속 가능 안내를 닫는다.

## 최종 반납

사용자/관리자 API는 RETURNING과 새 revision의 RETURN job을 기록하고 미래 PENDING 작업을 무효화한다. 기존 RUNNING 결과가 뒤늦게 도착하면 현재 revision과 달라 적용하지 못한다. 이미 외부에 보낸 명령의 정리·수렴은 worker가 해야 한다.

반납 순서: 실제 접근 차단 → 정지 → 소유 VM/디스크/snippet/진입 규칙 삭제 → 잔존 검사 → 결과 보고.

필수 검사 종류는 다음 5개이며 중복 없이 모두 보낸다.

| kind | evidence |
| --- | --- |
| ACCESS_BLOCKED | 실제 접근 차단 검사 근거 |
| VM_ABSENT | 소유 `vmid` |
| VOLUMES_ABSENT | manifest volume IDs 전체의 `checkedIds` |
| SNIPPETS_ABSENT | manifest snippet IDs 전체의 `checkedIds` |
| INGRESS_ABSENT | manifest ingress IDs 전체의 `checkedIds` |

```json
{
 "workerId":"eom-worker-1", "desiredRevision":1, "commandId":"…",
 "operationId":"…", "upid":"…", "observedAt":"2026-10-06T03:00:00Z",
 "items":[
  {"kind":"ACCESS_BLOCKED","passed":true,"evidence":{"checked":true}},
  {"kind":"VM_ABSENT","passed":true,"evidence":{"vmid":2000}},
  {"kind":"VOLUMES_ABSENT","passed":true,"evidence":{"checkedIds":["volume-1"]}},
  {"kind":"SNIPPETS_ABSENT","passed":null,"evidence":{"checkedIds":["snippet-1"]}},
  {"kind":"INGRESS_ABSENT","passed":true,"evidence":{"checkedIds":["ingress-1"]}}
 ]
}
```

true/false/null을 그대로 보존한다. 모두 true여야 PASS. 하나라도 false면 FAIL, 나머지에 null이 있으면 UNKNOWN. FAIL/UNKNOWN이면 RETURNING을 유지하고 IP·VMID·GPU를 해제하지 않는다. job은 FAILED로 남겨 명시적인 재시도 대상으로 삼는다.

PASS에는 manifest의 VMID와 전체 checkedIds 일치가 필요하다. 현재 시도의 검증 5개가 모두 PASS라는 DB trigger 확인까지 거쳐 RETURNED로 변경하고, 미래 슬롯 취소·VM DELETED·비밀 RETIRED·lease 해제·GPU generation 증가를 같은 트랜잭션으로 반영한다. 같은 terminal 결과 재전송은 원결과를 돌려준다. 같은 operation 결과를 다른 내용으로 바꾸면 거절한다.

이 API는 신뢰하는 worker의 보고를 검증·기록하는 서비스다. 자체적으로 Proxmox에 접속해 삭제 사실을 확인한 것은 아니므로 실제 PVE E2E 시험 증거를 따로 남겨야 한다.
