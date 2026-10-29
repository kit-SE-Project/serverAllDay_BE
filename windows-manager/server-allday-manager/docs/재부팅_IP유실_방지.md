# 재부팅 뒤 IPv4 설정 유실 방지

## 확인한 현상과 범위

예약 20번의 PREPARE는 성공했지만 뒤이은 START가 `GUEST_IP_UNCONFIRMED`로 중단됐다.
실제 Guest Agent 조회에서 `ens18`에 IPv4가 없었고, 게스트 명령으로 확인한
`/etc/netplan/50-cloud-init.yaml` 및 Cloud-init의 캐시 네트워크 파일이 비어 있었다.
이 VM은 이후 정상 반납 절차로 삭제되어 원래 파일의 유실 경로 전체를 재현할 수는 없었다.

기존 START는 QGA ping을 부팅 준비 완료로 취급하고, PREPARE 직후 실행 중인 VM에도
`status/stop`을 호출했다. 이 강제 전원 차단과 첫 부팅 파일 저장 완료를 기다리지 않는
동작은 네트워크 파일 유실 위험이 있어 수정했다. 단일 원인으로 확정했다는 의미는 아니다.

## 수정

`manager/helper_driver.py`의 Node Helper v0.2 경로에 적용했다.

- PREPARE/START/STOP의 quiesce는 `status/shutdown`, `timeout=90`, `forceStop=0` 사용.
- 정상 종료 실패 시 강제 종료로 우회하지 않음. 접근 차단을 유지하고 실패 처리.
- PREPARE/START는 QGA 준비 후 Cloud-init `done`을 확인. 실제 errors는 거부하고,
  기존 이미지의 deprecation 경고만 있는 exit 2는 허용.
- Cloud-init 및 IP 대기는 제한 시간과 실행 권한 재검증/heartbeat를 유지.
- 배정 IPv4가 보일 때까지 재조회. QGA가 시작됐다는 이유만으로 바로 실패/성공 처리하지 않음.
- 성공 보고 및 학생 접속 허용 전 게스트 `sync` 완료를 확인.
- 템플릿 100, 승인 이미지 해시, Node Helper 소유권·방화벽 검증은 변경하지 않음.

RETURN의 소유권, 삭제, 검증, 자원 해제 절차는 그대로 유지한다. 이 변경으로 기존
UNKNOWN을 자동 성공 처리하거나 삭제하지 않는다.

## 검증

- 단위/통합 테스트 140개 실행, 성공, 3개 환경 의존 테스트 생략.
- 별도의 full clone VM 90057로 실제 Proxmox 재부팅을 2회 검증.
- VM 90057은 학생 VMID 범위 밖이며 NIC `link_down=1`을 유지.
- Node Helper와 같은 NoCloud v2 JSON 네트워크 형식을 로컬 seed로 사용.
- 외부 통신 없이 주소 적용을 확인하기 위해 해당 임시 VM에만 `optional` 및
  `ignore-carrier` netplan 설정을 사용. 이 설정을 학생 VM이나 템플릿에 배포하지 않음.
- 두 재부팅 모두 문서용 IPv4 `192.0.2.57` 유지, 다음 두 파일의 크기와 SHA-256 동일.

| 파일 | 크기 | SHA-256 |
| --- | ---: | --- |
| `/etc/netplan/50-cloud-init.yaml` | 267 | `0d77256e07333725a26f759752a667694a389c38243a95695c6bb2627a3910aa` |
| `/var/lib/cloud/instance/network-config.json` | 306 | `66596eb93ead04bcfd6043d4e3ba451ed958207ba3febb8a6309e3310c1fac85` |

이 검증은 네트워크 설정의 재부팅 유지 시험이다. 새 예약의 PREPARE → START →
학생 SSH → RETURN 전체 시험을 대체하지 않는다.
