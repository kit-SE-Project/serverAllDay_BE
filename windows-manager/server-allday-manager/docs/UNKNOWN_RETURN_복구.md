# 삭제 요청 제출 전 실패한 RETURN의 운영자 복구

이 절차는 `UNKNOWN / PVE_HTTP_ERROR`인 RETURN 중, VM이 원래 소유자에게 남아
정지되어 있고 삭제 요청의 UPID가 없는 경우만 지원한다. 삭제 작업이 이미
제출됐거나 VM이 없으면 중단한다. 일반적인 UNKNOWN 자동 재시도 기능이 아니다.

복구는 VM/디스크/예약/Helper 자원을 변경하지 않는다. 검증 후 기존 실행을
`FAILED / RECOVERED_RETURN_INCOMPLETE`로 기록하고 `recovery_audits`에 이전
상태·원인·운영자·사유·확인 증거를 원자적으로 보존한다. 기존 commandId,
payload, result, 작업 및 Helper 이력은 그대로 남긴다. 성공 처리하지 않는다.

## 선행 조건

- 백엔드 담당자가 해당 작업의 FAILED, 기존 lease 해제, 예약 RETURNING 및
  소유 자원 보존을 확인한다. 이 백엔드 상태는 운영자 확인이며 도구가 관리자
  권한 없이 독립 조회했다고 주장하지 않는다.
- Windows 관리 프로그램을 중지하고 SQLite backup API로 비공개 백업을 만든다.
  DB 삭제나 작업 행 삭제로 잠금을 우회하지 않는다.
- 도구는 runtime과 동일한 process lock을 사용한다. 프로그램 실행 중 복구는
  거부한다. 오프라인 로컬 운영자 도구이며 원격 HTTP 복구 API를 추가하지 않는다.

## 예약 18의 확인·실행 예시

관리 프로그램 폴더의 Windows PowerShell에서 실행한다.

```powershell
py -3 scripts/local.py stop
py -3 scripts/recover_return.py --operation op-c7677318-dd49-41e1-861d-7596f4dfe2b8 --expected-command job:744324:attempt:0:r1
```

CHECK ONLY가 통과한 뒤, 운영자가 아래 실행을 명시적으로 승인한다.

```powershell
py -3 scripts/recover_return.py --operation op-c7677318-dd49-41e1-861d-7596f4dfe2b8 --expected-command job:744324:attempt:0:r1 --execute --confirm op-c7677318-dd49-41e1-861d-7596f4dfe2b8 --reason "Backend FAILED and released lease confirmed; stopped owned VM and closed ingress verified"
```

기존 작업은 BLOCKED로 보존되지만 이전 UNKNOWN 실행의 장비 잠금은 해제된다.
도구 실행 결과의 auditId를 기록한다. 동일 복구 명령은 중복 감사 행을 생성하지 않는다.

## 백엔드 retry와 새 claim

1. 수정된 Windows 관리 프로그램을 실행한다.
2. 관리자 JWT로 `GET /api/v1/rentals/18`에서 최신 version과 소유자를 다시 확인한다.
3. `POST /api/v1/admin/jobs/744324/retry`를 호출한다. Idempotency-Key는
   `return-744324-retry-1`, expectedVersion은 방금 조회한 값이다. 같은 요청을
   재전송할 때 키와 본문을 바꾸지 않는다.
4. worker가 PENDING을 claim해 새 lease와 **응답의 새 commandId**로 작업한다.
   기존 실행의 commandId나 lease를 재사용하지 않는다. worker가 실행 중이면
   별도 수동 claim으로 경합하지 않는다.
5. VM·등록 볼륨·snippet·ingress·연결 정리, Helper RELEASE 및 백엔드 보고를
   모두 확인한 후에만 반납 완료라고 판정한다.

도구는 백엔드 retry/claim을 호출하지 않는다. 관리자 JWT를 Windows 설정이나
SQLite에 저장하지 않는다. 복구가 거부되면 요청을 바꾸어 우회하지 말고 원인을 조사한다.

## 삭제는 성공하고 REMOVE_SNIPPET에서 작업 진행 오류가 난 경우

`--after-delete`는 별도 검증 경로다. 기존 삭제 effect와 실제 qmdestroy가 모두
성공했고, VM 및 등록된 모든 볼륨이 없으며, Helper 소유자·세대가 유지되고
접속이 차단돼 있어야 한다. REMOVE_SNIPPET 단계가 미완료인
`UNKNOWN / HELPER_TASK_IN_PROGRESS`만 지원한다. 웹 Shell도 active task이므로
모든 Proxmox 웹 Shell 창을 닫아야 한다. 검증을 우회하거나 task 필터를 완화하지 않는다.

예약 18의 두 번째 실행 예시:

```powershell
py -3 scripts/local.py stop
py -3 scripts/recover_return.py --operation op-3ca261de-7b04-4e7c-b900-c1d0213f03fa --expected-command job:744324:attempt:1:r1 --after-delete
py -3 scripts/recover_return.py --operation op-3ca261de-7b04-4e7c-b900-c1d0213f03fa --expected-command job:744324:attempt:1:r1 --after-delete --execute --confirm op-3ca261de-7b04-4e7c-b900-c1d0213f03fa --reason "Delete and volume absence verified; closed ingress and idle host confirmed; remaining cleanup needs fresh backend retry"
py -3 scripts/local.py start
```

기존 시도는 감사 이력과 함께 FAILED가 된다. 삭제 성공 effect는 보존하고
Helper RELEASE나 반납 성공으로 바꾸지 않는다. 백엔드에서 최신 예약 version과
FAILED/해제된 lease를 확인한 뒤 **새 논리적 재시도**를 요청한다. 예를 들어
다음 재시도의 Idempotency-Key는 `return-744324-retry-2`를 사용한다.
`return-744324-retry-1`은 이전 요청 재전송에만 사용하며 새 시도에 재사용하지 않는다.
VM이 없으므로 새 반납 실행은 삭제를 다시 요청하지 않고 남은 정리를 수행한다.
