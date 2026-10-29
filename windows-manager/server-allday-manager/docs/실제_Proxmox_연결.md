# Windows → Proxmox 실장비 연결 준비

확인된 주소: **https://192.168.64.20:8006**, 관리 OS: **Windows**. 이 Mac에서는 TCP 접속이 되지 않았다. 실제 연결·변경은 수행하지 않았다.

## 팀에서 정할 값

| 항목 | 필요한 이유 | 입력 위치 |
| --- | --- | --- |
| Proxmox 노드명 | `/nodes/{node}/qemu` 대상 | 백엔드 server.nodeName + manager nodes.node_name |
| 승인 템플릿 VMID | 새 학생 VM을 복제할 기준 | 백엔드 templates API |
| 템플릿 이미지·드라이버 버전 | 시험한 기준을 식별 | template imageHash, driverVersion |
| GPU resource mapping 이름 | VM에 hostpci0로 연결 | 백엔드 gpuMappingRef + manager gpu_mapping |
| VMID pool 범위 | 기존 VM과 충돌 방지 | 백엔드 configuration API |
| VM 전용 subnet·IP pool·gateway | 학생 VM IP 할당과 격리 | 백엔드 vmSubnet/ipPool + manager gateway |
| 학생 SSH 접속 host/port | 학생이 접속할 실제 목적지 | 백엔드 publicSshHost/publicSshPort + manager public_ssh_port |
| Proxmox API 토큰 ID·권한·비밀 | VM 복제·설정·상태·삭제와 QEMU guest agent | private config의 proxmox 항목 |
| 검증할 Proxmox CA 인증서 | HTTPS 인증서 신뢰 | proxmox.ca_file |
| Linux 게이트웨이 위치·외부 NIC | SSH 접근 제어 및 만료 | gateway.example.json + gateway_command |
| Windows→게이트웨이 SSH 사용자·키 | 제한된 helper 실행 | gateway_command와 Windows SSH 설정 |

토큰 비밀은 채팅이나 팀 공개 문서에 붙이지 않고 `.local/config.json`에 넣는다. 인증서 검증을 끄는 옵션은 없다. Windows에서 먼저 아래로 네트워크 연결만 확인할 수 있다:

```powershell
Test-NetConnection 192.168.64.20 -Port 8006
```

## 템플릿에 필요한 준비

템플릿 VM에는 Linux·SSH 서버·QEMU guest agent, 사용자 `student`, 필요한 GPU 드라이버, VM별 고유 SSH host key 생성 방식이 있어야 한다. Proxmox에서는 template 상태여야 한다. Agent가 guest agent로 `student` 암호를 설정하고 `/etc/ssh/ssh_host_ed25519_key.pub`을 읽는다. VM 네트워크 bridge는 학생 VM 전용 격리망이어야 하며, 별도의 기존 공인 SSH 경로나 직접 접근 경로가 남아 있으면 helper로 접근 차단을 보장할 수 없다.

API 토큰 권한은 사용할 노드·템플릿·저장소·VMID 범위에 맞춰 담당자가 설정하고, 복제·설정·전원·삭제·guest agent 호출을 하나씩 확인한다. 여기서는 실제 권한 ACL과 장비 상태를 조회하지 못했으므로 필요한 권한이 이미 설정됐다고 판정하지 않는다.

## 백엔드 장비 등록

데모 장비를 실제 장비로 덮어쓰지 않고 관리자 계정으로 실제 서버를 새로 등록한다. 백엔드의 OpenAPI와 Postman에 다음 API가 있다.

1. `POST /api/v1/admin/servers`: 카테고리·표시 이름·실제 nodeName·사양.
2. `PATCH /api/v1/admin/servers/{id}/configuration`: 기대 version·VM subnet·IP pool·VMID pool·GPU mapping·학생 SSH 접속 주소.
3. `POST /api/v1/admin/servers/{id}/templates`: 시험한 템플릿을 승인·활성화.
4. 관리 서버 `server_ids`와 `nodes`에 같은 서버 ID·nodeName·GPU mapping·gateway·SSH port를 설정.

MANUAL/AGENT 서버만 실제 driver가 사용한다. 해당 서버의 상태와 템플릿 승인·최신 관측이 예약 조건에 맞아야 한다. 데모 학생 계정·공개 암호를 운영 인증으로 그대로 사용하면 안 되며, 운영 전 SEBoard 인증 통합 검증도 별도다.

## Linux SSH 게이트웨이 helper

Windows가 Proxmox API를 제어하더라도 SSH NAT·차단은 해당 Linux 게이트웨이에서 실행한다. 실제 네트워크 경로에 있는 컴퓨터를 정해야 한다. Proxmox 호스트를 게이트웨이로 사용할 수 있는지는 팀의 bridge·라우팅 설정에 따라 결정된다.

helper는 `ALD_NAT`, `ALD_ACCESS`, `ALD_SNAT` 전용 chain과 `allday-r{rentalId}-s{serverId}` 규칙을 관리한다. 지정 subnet의 SSH 트래픽을 기본 차단하고, 허용된 대여만 NAT·forward·SNAT 규칙을 추가한다. 기존 공유망에 적용하면 다른 SSH 사용에 영향을 줄 수 있으므로 학생 VM 전용망으로 격리를 확인해야 한다.

설치 담당자가 수행할 준비:

1. `scripts/gateway.py`를 `/opt/server-allday-manager/scripts/gateway.py`에 배치하고 root 소유로 보호한다. SSH 사용자가 파일·설정을 수정할 수 없어야 한다.
2. `gateway.example.json`을 `/etc/server-allday-gateway.json`에 복사하여 **실제 subnet·external_interface·state_path**를 정한다. 예시 NIC를 그대로 사용하지 않는다.
3. 해당 host의 iptables 도구·IPv4 forwarding과 실제 NAT 경로를 확인한다. 기존 방화벽과 전용 chain의 동작을 검증한다.
4. 제한된 SSH 사용자에게 **해당 helper와 고정 설정 파일만** root로 실행할 권한을 부여한다. 일반적인 모든 명령의 무암호 sudo는 주지 않는다. Windows SSH 키와 호스트 키 검증을 준비한다.
5. `deploy/allday-gateway-expiry.service`, `.timer`를 `/etc/systemd/system/`에 배치하고 `systemctl daemon-reload`, `systemctl enable --now allday-gateway-expiry.timer`를 실행한다.

helper의 `open`은 만료 타이머가 active가 아니면 거부한다. 기본 규칙 lease는 45초이고 관리 서버가 주기적으로 갱신한다. 타이머는 5초 간격으로 만료 규칙을 제거한다. 이는 0초 즉시 차단 보장이 아니며, Linux host·systemd·iptables가 정상 동작한다는 조건이 있다. Window↔백엔드 연결 단절 시 차단 시도와 독립 타이머를 모두 사용한다.

## 실장비 시험 순서

관리 서버를 중지한 상태에서 private 설정을 준비하고 실장비 변경·격리 확인 플래그를 적용한다. 실행 후 새 시험 대여 하나를 사용한다.

1. VM 복제 성공, 소유자 description, VMID/IP 배정과 guest agent 확인.
2. 사용자 암호 적용, 고유 SSH host key, GPU mapping과 실제 학생 SSH 접속 확인.
3. 슬롯 종료 때 SSH 차단·VM STOPPED·GPU 분리, VM·디스크·IP 보존 확인.
4. 다음 슬롯에서 같은 VMID/디스크/IP로 START·GPU 재부착 확인.
5. 암호 재설정 뒤 새 암호 적용·이전 암호 사용 불가 확인.
6. RETURN 때 접근·VM·소유 볼륨·snippet·ingress 다섯 항목이 실제로 제거되는지 확인.
7. Windows 프로세스 종료·백엔드 연결 단절·응답 유실을 시험하여 접근 차단과 UNKNOWN 작업의 운영 복구를 확인.

실제 코드에는 clone/start/stop/delete UPID 저장과 확인, VM 소유자 검증, manifest에 있는 볼륨만 제거 여부 확인이 들어 있다. 이미 진행하던 물리 작업의 결과가 불명확하면 UNKNOWN으로 남긴다. 장비를 실제로 관측한 증거 없이 운영자 확인을 PASS로 바꾸지 않는다. 실장비 반납·방화벽·GPU 검증은 아직 미완료다.

Proxmox API 근거: [공식 QEMU API 소스](https://github.com/proxmox/qemu-server/blob/master/src/PVE/API2/Qemu.pm), [공식 QEMU guest agent API 소스](https://github.com/proxmox/qemu-server/blob/master/src/PVE/API2/Qemu/Agent.pm).
