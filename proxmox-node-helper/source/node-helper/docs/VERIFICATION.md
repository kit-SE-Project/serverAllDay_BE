# Node Helper 검증 기록

## v0.2.0 / 2026-10-15

| 환경 | 검사 | 결과 |
|---|---|---|
| Windows / Python 3.13 | 전체 자동 시험 56개 | 일반 54개 통과, Linux 전용 2개 제외 |
| WSL Ubuntu / Linux | 실제 커널 검사 포함 전체 56개 | 모두 통과, 15.578초 |
| Windows | run_demo.py | A/B 모의 전환 20회, 갱신·최종 정리 성공 |
| Linux 격리 namespace | timeout set 생성·갱신·자연 만료 | 성공. 만료 원소의 delete+add 갱신은 실패하고 닫힌 상태 유지 |
| Linux 실패킷 | Helper 종료 후 5초 TTL 만료 | 신규 연결과 이미 연결된 TCP 세션의 데이터 전달 모두 차단 |
| Linux 실패킷 | 유효한 갱신 | 기존 학생 세션의 데이터 전달 유지 |
| 일반 시험 | 동일 명령 재전송 | 저장 응답만 반환, TTL 재연장·신규 세션 삭제 없음 |
| 일반 시험 | backend 37/38/39와 Helper 1/2 | 별도 매핑 성공. 지연된 open/close 거부 |
| 일반 시험 | controlRevision 활성화·재부팅 | 낮은 번호·누락 번호 거부, bootstrap 후 번호 유지 |
| 일반 시험 | Windows SSH 참조 전송 | shell=False, 고정 계정, 호스트키 확인, timeout·잘못된/모의 응답 거부 |

Windows 관리 서버 자체는 미제공 상태라 기존 서비스와 실제 SSH 연결·주기적 갱신 공동
시험은 미수행입니다. 참조 변환기를 테스트한 결과와 운영 중인 관리 서버 통합 결과를
구분합니다. 실장비 GPU·QEMU·cloud-init 적용·학생 로그인은 아래 인수 시험으로 남아 있습니다.

기존 방화벽/라우터가 flow offload로 VM 전달 트래픽을 nft forward hook 밖으로 우회시키면
lease 검사를 우회할 수 있습니다. 이 설계는 VM 경로의 별도 flow offload를 사용하지 않는
일반적인 라우팅 경로를 전제로 합니다. 운영 장비에서 다른 규칙·가속 설정도 확인합니다.

## v0.1.0 이력

검증일: 2026-10-14. 실제 대여용 Proxmox 장비에 설치한 결과와 개발 PC의 Linux/Windows 검사 결과를 구분합니다.

## 완료한 검사

| 환경 | 검사 | 결과 |
|---|---|---|
| WSL Ubuntu / Linux | 전체 46개 테스트, 실제 커널 검사 포함 | 46개 모두 통과, 6.354초 |
| Windows / Python 3.13.7 | 일반 자동 시험 43개와 추가 사설망 검사 1개 | 44개 통과. Linux 전용 2개는 Windows에서 제외 |
| Windows | 독립 폴더의 run_demo.py | 모의 전환 20회, 최종 정리·점유 해제 성공 |
| Linux 별도 네트워크 namespace | 실제 nftables 대상 전환 | 20회, DNAT 규칙 1개·대상 1개 유지 |
| Linux 별도 네트워크 namespace | 잘못된 배치 적용 | 사전 검사 실패 및 직접 트랜잭션 실패 모두 기존 규칙 유지 |
| Linux 별도 네트워크 namespace | conntrack 선택 삭제 | 이전 VM 기록만 삭제, 다음 VM 기록 유지 |
| Linux C namespace + 자식 endpoint namespace | 실제 TCP DNAT 경로 | 외부 endpoint → C:7540 → 선택 VM:22 연결 성공 |
| 같은 실제 패킷 환경 | VM에서 외부로 나가는 연결 | MASQUERADE와 정상 응답 전달 성공 |
| 같은 실제 패킷 환경 | 차단한 학교 대역 | 신규 접속 차단 |
| 같은 실제 패킷 환경 | 이전·다음 사용자 전환 | 이전 연결 데이터 전달 차단, 새 연결 데이터 전달 유지 |
| 같은 실제 패킷 환경 | Helper의 SSH 배너 검사 | C에서 VM의 SSH 식별 문자열 확인 성공 |

실제 커널 검사는 nftables 1.1.6과 conntrack-tools 1.4.9를 사용했습니다. 입력 검사·동시 처리·재전송·프로세스 중단·세대번호·설정 파일 변조·FAIL/UNKNOWN 처리·자원 점유 해제도 자동 시험에 포함됩니다.

패킷 시험의 TCP 서버는 SSH 배너와 echo를 제공하는 시험용 endpoint입니다. 실제 Ubuntu SSH 암호 로그인이나 QEMU VM을 실행한 것은 아닙니다. 해당 시험의 Proxmox VM/작업 관측은 fixture를 사용하고, nftables·conntrack·IP 라우팅·TCP 패킷은 실제 Linux 커널을 사용합니다. 시스템 시험은 별도 네트워크 namespace에서 수행했습니다.

## 실제 Proxmox에서 남은 확인

- 노드명·브리지·학교 NAT 목적지·포트·DNS·conntrack zone의 실제 값.
- 설치 사전 검사, 전용 SSH 키 로그인·고정 명령·sudo 진입점.
- 설치 장비의 nftables 버전 및 pve-firewall과의 공동 동작.
- Proxmox pvesh 실제 VM·작업·저장소 응답과 관리 Agent의 REST API 연동.
- Ubuntu cloud-init 계정·암호·NIC·IP 적용 및 실제 로그인.
- GPU passthrough 전환, JupyterLab 서비스와 학생 PC 터널.
- Proxmox 재부팅, 실제 VM/디스크 최종 삭제 후 잔존 검증.

설치 패키지와 코드가 준비된 상태이며, 위 항목은 실제 장비의 인수 시험으로 완료합니다. 설치와 활성화를 구분하므로 패키지를 설치하는 것만으로 기존 네트워크를 전환하지 않습니다.
