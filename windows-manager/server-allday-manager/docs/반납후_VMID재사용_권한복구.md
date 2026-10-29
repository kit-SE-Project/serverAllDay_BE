# 반납 후 같은 VMID의 재대여가 실패하는 경우

2026-10-27 예약 20의 PREPARE 작업 747021은 VMID 10000을 재사용했다.
예약 18의 VM 삭제는 성공했으나, Proxmox가 VM별 ACL도 삭제하여 API 토큰의
`/vms/10000` 권한은 빈 객체가 됐다. VM10000의 신규 clone UPID는 없었다.
Proxmox clone은 대상 VMID의 VM.Allocate 또는 명시한 pool의 VM.Allocate를 요구한다.

이를 전역 `/vms` 관리자 권한으로 우회하지 않는다. `nodes["57"].vm_pool`을
`allday-node57`로 설정하고 clone 요청에 `pool`을 전달한다. 전용 pool의 ACL은
멤버 VM 삭제 뒤에도 유지되므로 해당 pool로 복제하는 다음 시도에 사용할 수 있다.
풀 권한이 없으면 Helper 자원 등록이나 snippet 생성 전에 중단한다.

## Proxmox root의 일회성 설정

Windows 관리 프로그램은 중지한 상태에서 아래를 Windows PowerShell에서 실행한다.
root 비밀번호는 SSH 프롬프트에만 입력하고 문서·채팅에 붙여넣지 않는다.

```powershell
scp "C:\Users\user\Documents\GitHub\serverAllDay_md\configure-allday-node57-pool.py" "root@192.168.64.20:/root/configure-allday-node57-pool.py"
ssh root@192.168.64.20 "python3 /root/configure-allday-node57-pool.py --execute"
```

스크립트는 root/pve01, 기존 사용자·토큰, 기존 풀의 용도와 빈 상태를 확인한다.
새 빈 pool 또는 같은 용도의 빈 pool에만 사용자와 토큰의
PVEVMAdmin/PVEPoolUser를 부여한다. VM100·학생 VM·원본 템플릿·기존 ACL을
삭제하거나 전역 관리자 권한을 부여하지 않는다.

root 출력의 pool과 권한을 확인하고 Proxmox 웹 Shell은 모두 닫는다.
Windows에서 `/access/permissions?path=/pool/allday-node57`의 VM.Allocate,
풀 정보 및 빈 멤버 상태를 다시 검증한다. 이 단계가 끝나기 전에 관리 프로그램을
재시작하거나 예약을 추가하지 않는다.

## 기존 예약을 복구

권한을 고쳐도 기존 UNKNOWN 실행이 자동으로 해제되지는 않는다. 예약 20의
VM·clone 작업·진행 작업·접속 경로 부재와 보존된 snippet/자원 소유 정보를
검증하고, 해당 PREPARE 실행에 맞는 감사 복구를 거친 후 백엔드에서 기존
PREPARE 작업을 정식 retry해야 한다. RETURN용 복구 CLI를 PREPARE에 적용하지 않는다.
예약·할당·Helper 자원을 삭제하거나 성공으로 바꾸어 잠금을 우회하지 않는다.
START 작업 747022는 같은 예약의 준비 완료 전에는 claim하지 않도록 보류한다.

## 복제 전 PREPARE 실패의 감사 복구

`scripts/recover_prepare.py`는 전용 풀의 권한과 빈 상태, clone UPID/effect 부재,
VM·모든 조회 가능 저장소의 해당 VMID 볼륨 부재, 종료된 기존 lease,
기존 자원 등록 영수증과 준비 snippet 3개 보존, Helper 미점유·세대·revision,
접속 차단 및 진행 작업 없음을 모두 확인한다. VERIFY_CLEANUP의 SNIPPETS=FAIL은
이 경우 준비 파일이 보존됐다는 증거이며, 전체 정리가 성공했다고 바꾸지 않는다.
파일 누락·다른 소유자·활성 작업·복제 이력·아직 유효한 lease가 있으면 중단한다.

관리 프로그램 중지 및 비공개 DB 백업 후 기본 확인을 실행한다.

```powershell
py -3 scripts/recover_prepare.py --operation op-08fab4f2-fb1e-46dc-87df-1391f91a7cd5 --expected-command job:747021:attempt:0:r0
```

사전 검증 통과 후 운영자 승인 실행:

```powershell
py -3 scripts/recover_prepare.py --operation op-08fab4f2-fb1e-46dc-87df-1391f91a7cd5 --expected-command job:747021:attempt:0:r0 --execute --confirm op-08fab4f2-fb1e-46dc-87df-1391f91a7cd5 --reason "Dedicated pool permission verified; no clone, VM or volumes; registration and snippets preserved for backend retry"
```

기존 실행은 감사 이력과 함께 FAILED / RECOVERED_PREPARE_INCOMPLETE가 된다.
할당·snippet·Helper 자원·기존 operation 및 job은 삭제하지 않는다. 복구는
백엔드 retry/claim을 호출하거나 PREPARE 성공으로 바꾸지 않는다.

Windows 관리 프로그램 재실행 후, 백엔드 담당자가 예약 20의 현재 상태·최신
version을 재조회하고 `POST /api/v1/admin/jobs/747021/retry`로 재승인한다.
첫 PREPARE 재시도의 Idempotency-Key 예시는 `prepare-747021-retry-1`이다.
worker는 새 commandId/lease로 pool을 지정해 복제한다. START 747022는 로컬
PREPARE 성공뿐 아니라 백엔드 결과 보고가 DONE이 될 때까지 보류한다.

참고:
- https://github.com/proxmox/qemu-server/blob/master/src/PVE/API2/Qemu.pm
- https://github.com/proxmox/pve-docs/blob/master/pveum.adoc
