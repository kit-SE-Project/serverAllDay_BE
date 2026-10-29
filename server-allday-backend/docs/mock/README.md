# 공통 화면 예시

`fixtures.json`은 화면·상태 회의용으로 만든 가상 데이터다. 실제 장비 결과나 개발 DB seed가 아니다. 12개 상태 시나리오와 8개 오류 응답을 포함한다.

각 `scenarios[]`의 `mockNow`를 화면의 기준 시각으로 사용한다. `detail.body`는 계약 상세 응답, `connection.body`는 접속 응답 예시다. 서로 독립된 화면 사례이며 순서대로 DB에 저장하지 않는다. 미래 시각을 지금 시각과 혼합하면 ACTIVE·RETAINED 표현이 어긋날 수 있다.

ACTIVE도 접속 경로가 미설정이면 `available=false`다. 이 파일의 IP·VMID·호스트키는 가상값이고 비밀번호·개발 인증 토큰을 포함하지 않는다. 반납 FAIL·UNKNOWN은 RETURNING을 유지하는 화면을 확인한다. 상세 작업의 step·reasonCode는 worker 연결 시 팀 계약으로 맞춘다.

실제 HTTP 응답을 확인하려면 프로젝트의 `scripts/demo.py`를 실행한다. 기계용 입력 계약은 `../openapi.json`, 의미 설명은 `../API_계약.md`를 본다.
