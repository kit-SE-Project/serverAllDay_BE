# GPU 없는 실제 Ubuntu VM 시험

## 현재 지원 범위

`manager/proxmox.py`는 노드별 `gpu_enabled: false`를 명시하면 실제 Proxmox에서
GPU 설정 없이 복제·시작·정지·Guest Agent·학생 암호 적용을 수행할 수 있다.
`gpu_enabled` 생략 시 기존 GPU 필수 동작을 유지한다. CPU 노드의 `gpu_mapping`은
`null` 또는 빈 문자열이어야 하며 A의 `gpuMappingRef`도 비어 있어야 한다.
CPU 노드의 원본 또는 대상 VM에 `hostpci0`뿐 아니라 다른 `hostpciN`이 있어도
시작을 거부한다. 정기 상태 확인에서도 예상한 하드웨어가 아니면 학생 접속을 닫는다.

이 변경은 실제 장비 시험 완료를 뜻하지 않는다. 인증서 검증, 소유자 검증,
승인 템플릿, 작업 revision 검사와 Helper 필요 조건은 그대로 유지한다.
테스트는 가짜 PVE API를 사용하며 실장비를 생성하지 않는다.

현재 확인된 값: B는 Windows, C는 `pve01` / `192.168.64.20`, 원본 VM은 100,
VM 브리지는 `vmbr1`, 현재 VM 주소는 `10.10.0.100/24`, 설정된 gateway는 `10.10.0.1`.
이 값만으로 브리지 격리나 gateway의 실제 동작까지 증명되지는 않는다.

## 1. 원본 VM의 학생 계정 준비

Proxmox **pve01 → Shell**에서 실행한다. Windows PowerShell용 명령과 섞지 않는다.
아래 첫 명령은 없는 경우에만 `student`를 만들며 기존 `capstone`은 변경하지 않는다.

```bash
qm guest exec 100 -- /bin/bash -c 'set -e; if ! id student >/dev/null 2>&1; then useradd --create-home --user-group --home-dir /home/student --shell /bin/bash student; fi; install -d -m 700 -o student -g "$(id -gn student)" /home/student/notebooks; id student'
qm guest exec 100 -- /usr/sbin/runuser -u student -- /opt/server-allday/venv/bin/jupyter lab --version
```

두 명령 모두 `exitcode`가 0인지 확인한다.
계정 생성 시 sudo 권한이나 로그인 비밀번호를 추가하지 않는다. 시험 로그인 비밀번호는
장비 콘솔의 `qm guest passwd 100 student`로 대화형 설정할 수 있다.
비밀번호를 명령 인자·문서·채팅에 적지 않는다. 운영 대여에서는 관리 Agent가 적용한다.

## 2. 학생 Jupyter 서비스 준비

한 VM 안에서 8888 포트의 Jupyter는 하나만 실행한다. `capstone`으로 수동 실행 중이면
그 터미널에서 작업을 저장하고 Ctrl+C로 종료한 뒤 진행한다. 임의의 프로세스를 kill하지 않는다.

B PowerShell에서 저장소의 실제 경로로 이동한 후 서비스 파일만 VM에 복사한다.

```powershell
cd "C:\Users\user\Documents\GitHub\serverAllDay_md\windows-manager\server-allday-manager"
scp -o ProxyJump=root@192.168.64.20 -i "$env:USERPROFILE\.ssh\id_ed25519" ".\deploy\allday-jupyter@.service" "capstone@10.10.0.100:/tmp/allday-jupyter@.service"
```

Ubuntu VM의 `capstone` 터미널에서 설치한다. 동일 경로에 다른 서비스 설정이 있다면
먼저 내용을 비교·백업하고 병합한다.

```bash
sudo install -o root -g root -m 644 /tmp/allday-jupyter@.service /etc/systemd/system/allday-jupyter@.service
sudo systemd-analyze verify /etc/systemd/system/allday-jupyter@.service
sudo systemctl daemon-reload
sudo systemctl enable --now allday-jupyter@student.service
systemctl is-active ssh qemu-guest-agent allday-jupyter@student.service
ss -ltn 'sport = :8888'
```

세 서비스가 active이고 Jupyter가 `127.0.0.1:8888`에서 듣는지 확인한다.
오류가 나면 `sudo journalctl -u allday-jupyter@student.service -n 50 --no-pager`로
진단하되 로그에 나올 수 있는 Jupyter 토큰은 공유하지 않는다.
서비스의 `User=student`, `WorkingDirectory=~`에 따라 학생 홈의 notebooks를 사용한다.
토큰 인증은 유지한다. systemd 동작 근거:
[systemd.exec WorkingDirectory](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#WorkingDirectory=).

## 3. 관리용 임시 SSH 터널로 원본에서 접속 확인

B의 새 PowerShell 창에서 실행한 뒤 창을 유지한다.

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18888:127.0.0.1:8888 -J root@192.168.64.20 -i "$env:USERPROFILE\.ssh\id_ed25519" capstone@10.10.0.100
```

브라우저는 `http://127.0.0.1:18888/lab`을 사용한다. Ubuntu에서 아래 명령으로
학생 서버의 현재 토큰을 확인해 브라우저에만 입력한다.

```bash
sudo -H -u student /opt/server-allday/venv/bin/jupyter server list
```

Python 노트북에서 `print("CPU VM 연결 성공")`을 실행하고 저장한다.
이것은 관리자가 원본 VM을 시험하는 임시 접속이다. Helper의 학생 접속 허용·만료나
B의 자동 복제 성공을 입증하지 않는다. 시험 후 터널은 Ctrl+C로 종료한다.

## 4. 복제·자동 대여 전에 필요한 준비

- 원본의 SSH·Cloud-Init·고유 machine-id/호스트 키 생성·student 권한을 검증한다.
  현재 Cloud-Init은 NoCloud 실행을 완료했지만 deprecated `user` 경고가 있다.
  생성된 user-data와 버전 호환성을 확인한다. 경고를 숨기는 설정으로 대체하지 않는다.
- `capstone` 관리자 계정, 준비용 authorized_keys, 테스트 노트북/토큰이 학생 복제본에
  남지 않게 정리한다. 현재 관리 접속을 확보한 상태에서 별도로 수행한다.
- 정지·템플릿 변환은 원본 백업과 준비 완료 후 수행한다. 실행 중 원본을 바로
  템플릿으로 바꾸거나 `cloud-init clean`을 무작정 실행하지 않는다.
- 실제 VM 목록·IP 사용을 확인해 시험 VMID/IP를 선택한다. 100은 원본이므로
  학생 VM 배정 범위에서 제외한다. 임의의 새 ID/IP를 이미 비었다고 간주하지 않는다.
- B에 PVE API 토큰과 신뢰 CA를 설정하고 읽기 전용 API 조회부터 확인한다.
- 게이트웨이·학생망 격리와 Helper의 학생 접속 허용/만료를 검증한다.

### 현재 코드에서 별도로 연결해야 하는 부분

현재 B의 `Gateway`는 기존 `scripts/gateway.py` 계약이다. 별도 스타터팩의
Node Helper v0.2.0은 다른 계약이므로 `gateway_command` 경로만 바꿔 연결할 수 없다.
자원 등록·snippet·generation·주기 renew·반납 검증과 영속 상태를 연동해야 한다.
Helper 없이 성공을 반환하는 더미 gateway나 호스트 관리 SSH를 학생 입구로 사용하지 않는다.

현재 저장소에 A 백엔드 소스는 없다. B의 Worker/Agent 계약은 여전히
`resources.gpu.generation`과 정수 `gpuGeneration`을 요구한다.
A가 CPU 전용 장비 등록·예약·IP/VMID 배정·GPU 없는 작업 context/관측을 지원하는지
실제 계약을 확인해야 한다. A가 GPU 객체를 null로 반환한다면 B도 명시적으로
계약을 보완해야 하며, GPU를 가진 것처럼 가짜 mapping이나 generation을 넣지 않는다.
따라서 이번 driver 변경만으로 A→B 자동 대여까지 완료됐다고 판정하지 않는다.

CPU 노드 설정의 **병합 예시**는 다음과 같다. `ACTUAL_SERVER_ID`를 A가 발급한
실제 ID로 바꾸고 기존 private 설정의 worker 토큰·ID·SQLite 경로는 보존한다.
이 조각만으로 전체 config.json을 덮어쓰지 않는다.

```json
{
  "nodes": {
    "ACTUAL_SERVER_ID": {
      "node_name": "pve01",
      "gpu_enabled": false,
      "gpu_mapping": null,
      "gateway": "10.10.0.1",
      "public_ssh_port": 2201
    }
  }
}
```

`public_ssh_port: 2201`은 예시이며 실제 Helper/라우터 접속 경로에 맞춰야 한다.
API 인증·격리·승인 템플릿·Helper·A/B 계약 준비가 끝난 후에만 관리 프로그램을
중지하고 백업한 다음 실제 mode/flags를 적용한다. 기존 DB를 삭제하지 않는다.

## 5. 실제 복제본의 완료 기준

1. B가 요청한 시험 VM 하나가 선택한 새 VMID/IP로 복제된다. `hostpciN`이 없다.
2. 새 VM의 Cloud-Init 계정·IP, QGA, SSH, Jupyter 서비스가 정상이다.
3. 원본과 machine-id·SSH 호스트 키가 다르고 학생에게 관리자 권한·준비용 키가 없다.
4. 승인된 학생 접속 경로에서 SSH 터널과 Jupyter Python 실행/저장이 성공한다.
5. 접속 종료·만료·통신 단절 시 차단이 동작하고 반납 시 소유 자원만 제거된다.

실장비 관측 전에는 `realHardwareVerified`를 true로 바꾸지 않는다.
