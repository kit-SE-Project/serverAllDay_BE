# 프론트 연결 — 2026-10-27 실장비 시험

API 기본 주소: https://herbal-ribcage-basics.ngrok-free.dev

- 현재 mode는 REAL_TEST. 로그인·권한·API 경로는 유지한다.
- 사용자: junseok@demo.local, student2@demo.local. 관리자: admin@demo.local. 기존 시험 암호 Demo1234! 유지.
- GET /api/v1/servers의 장비는 ID 57, Proxmox 노드 pve01, 표시명 대여 컴퓨터 001 한 대. RAM 2GB, Intel UHD Graphics 630, CPU 미확인.
- 이전 데모 장비 ID를 고정 사용하지 않고 API 목록에서 ID를 선택한다. 현재 예약·작업·VM 목록은 비어 있다.
- 장비 상태 UNKNOWN, reservationAllowed=false. VM 대역 10.10.0.0/24, GPU 사용 false/mapping null은 반영했다. 학생 IP/VMID 범위·템플릿 이미지 해시·학생 SSH 경로 등록과 실제 관측이 필요하다. 프론트가 AVAILABLE/접속 가능으로 바꾸어 표시하지 않는다.
- /mypage의 mode에 REAL_TEST를 허용한다. 기존 /api/v1/demo/scenarios도 REAL_TEST와 hardwareIntegration=NOT_VERIFIED를 반환한다.
- 프론트 자체 mock/fallback 데이터가 켜져 있다면 실제 API 응답으로 목록을 갱신한다.

frontend-openapi.json은 프론트 API 36개만 포함한다. frontend.postman_collection.json에서 서버 ID는 57이며 토큰은 비워 두었다. 관리 요청은 개별 실행한다. 확정되지 않은 장비 설정은 실제 값으로 채운 뒤 사용한다.

현재 template VMID는 100이며 template: 1은 사용자 확인. 백엔드 템플릿 승인과 실제 생성 시험은 아직이다. VM 브리지 vmbr1, gateway 10.10.0.1. 배정 범위에서 원본 IP 10.10.0.100과 gateway를 제외한다.
