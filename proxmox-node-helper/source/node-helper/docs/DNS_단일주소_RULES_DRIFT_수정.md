# DNS 하나인 경우의 RULES_DRIFT 수정

2026-10-27 pve01의 nftables v1.1.3 실제 진단에서 36개 객체 중
`allday:approved-dns`의 IPv4 목적지 표현만 달랐다. Helper가 생성한
`{"set":["168.126.63.1"]}`를 nftables가 `"168.126.63.1"`로 출력했다.
빈 active_vm/access_lease/ingress_target은 정상이며 다른 차이는 보고되지 않았다.

`node_helper/rules.py`는 DNS가 하나이면 처음부터 단일 주소를 생성한다.
DNS가 여러 개이면 기존 집합을 유지한다. inspect_rules 검증, 만료/격리 규칙,
세대 검사와 설정 스키마는 변경하지 않는다.

회귀 검사는 보고된 실제 DNS 규칙 표현으로 기존 RULES_DRIFT를 재현한 뒤
수정 후 통과를 확인했다. 잘못된 DNS, 복수 DNS 누락, 포트/프로토콜/판정 변경,
inactive/expired-source 규칙 삭제도 계속 거부한다.
Windows Python에서 전체 61개 중 58개 통과, Linux 커널 전용 2개와
Windows symlink 권한이 필요한 1개는 제외됐다. 실장비 적용 성공은 별도 확인한다.

## 기존 설치에 적용

B의 대여 처리를 중지한 상태에서 수정한 rules.py를 Proxmox의 root 전용
임시 파일로 전송한다. 기존 `/opt/server-allday/node-helper/node_helper/rules.py`를
백업하고 Python 구문을 확인한 뒤 root:root 0644로 교체한다.
`diagnose-node-helper-rules.py`에서 differences가 비고 validation.ok가 true인지
먼저 확인한다. 그 뒤 초기 설치에서 실패했던 bootstrap 서비스를 재시작하고
READ_STATUS의 accessEnabled=false, needsRecovery=false를 확인한다.
bootstrap 재시작은 관리 테이블을 닫힌 상태로 다시 적용하므로 진행 중 대여가 있는
운영 환경에서 실행하지 않는다. SQLite, SSH 키, config.json은 변경하지 않는다.

원래 `install/server-allday-node-helper_0.2.0_all.deb` 및
`node-helper-v02-from-manager3-20261027.tar.gz`에는 이 수정이 포함되지 않는다.
이전 패키지를 재설치하거나 원본 소스로 다시 덮어쓰면 수정이 사라질 수 있다.
Manager 3의 테스트 fixture는 원본 프로토콜 검사용으로 보존하고 변경하지 않았다.
