# Server AllDay 배포와 SEBoard 통합 로그인

## SEBoard 통합 로그인

게시판 메뉴의 서버 대여 링크는 AllDay의 `GET /api/v1/sso/start`로 이동합니다. AllDay가 로그인 요청을 브라우저 쿠키와 연결하고 SE 게시판으로 이동합니다. SE 프론트는 기존 로그인 상태로 코드를 요청합니다. SE access token이 만료됐거나 없으면 기존 refresh token으로 먼저 갱신합니다. 갱신 자격이 없으면 게시판 로그인 화면을 거쳐 대여 요청을 이어갑니다.

- SEBoard는 등록된 AllDay 콜백으로만 일회용 코드와 `state`를 보냅니다. 코드는 최대 60초 동안 유효하며, AllDay가 백엔드에서 공유 비밀과 PKCE S256 검증값으로 교환합니다.
- 브라우저는 AllDay의 호스트 전용 `HttpOnly` 세션 쿠키를 받습니다. AllDay의 `memberId`는 SEBoard `accounts.account_id`입니다. AllDay는 유효한 세션의 계정과 역할 조회 결과를 인스턴스별로 최대 30초 캐시합니다.
- 코드를 교환하면 SEBoard grant와 AllDay 세션을 최대 8시간 동안 사용할 수 있습니다. SEBoard는 로그아웃 시 해당 계정의 grant를 즉시 무효화하며, AllDay는 게시판 로그아웃·권한 변경·계정 삭제를 캐시 만료 후 반영합니다. AllDay에서 로그아웃하면 현재 브라우저의 대여 세션을 바로 종료합니다.
- `ROLE_ADMIN`은 장비 및 카테고리를 관리할 수 있습니다. 대여 자격은 `SEBOARD_RENTAL_AUTHORITY`에 지정한 DB 역할로 확인하며 기본값은 `ROLE_KUMOH`입니다. SEBoard SSO 운영에서는 금오인 인증을 마친 회원과 관리자가 실장비를 예약할 수 있으며, 과거 시험용 `REAL_RENTAL_MEMBER_IDS`가 남아 있어도 회원 ID로 추가 제한하지 않습니다. 이 ID 목록은 SSO를 사용하지 않는 독립 실장비 시험에만 적용합니다. 클라이언트가 보낸 이메일 문자열로 자격을 부여하지 않습니다.
- 기존 대여 DB의 개발·데모 회원 ID가 SEBoard 계정 ID와 충돌하면 새 세션을 거부합니다. 기존 대여를 이전할 때는 대여 소유자와 실제 SEBoard 계정 매핑을 먼저 확인하세요.

### 웹 라우팅과 설정

운영에서는 두 웹사이트 모두 HTTPS를 사용합니다. AllDay 웹과 `/api/v1/`은 같은 공개 오리진에서 제공하고, `/api/internal/`은 매니저 전용으로 제공합니다. SE 웹의 `/allday/sso`는 프론트 SPA 경로이고, `POST /allday/sso/authorize`는 기존 SE API 주소를 통해 SE 백엔드로 전달합니다. `POST /internal/allday/sso/exchange`와 `POST /internal/allday/sso/identity`는 백엔드 간 경로이며 공개 프론트에서 라우팅하지 않습니다. 콜백을 마치면 AllDay는 공개 오리진의 `/allday/`로, 실패하면 `/allday/?sso=expired` 또는 `/allday/?sso=unavailable`로 이동시킵니다.

| 설정 위치 | 환경 변수 | 예시 값 |
| --- | --- | --- |
| SE 백엔드 | `ALLDAY_SSO_CALLBACK_URL` | `https://rental.example/api/v1/sso/callback` |
| SE 백엔드, AllDay 백엔드 | `ALLDAY_SSO_CLIENT_SECRET` | 두 서버에 같은 32바이트 이상의 전용 무작위 비밀값 |
| SE 프론트 빌드 | `REACT_APP_ALLDAY_ORIGIN` | `https://rental.example` |
| AllDay 백엔드 | `SEBOARD_SSO_BACKEND_ORIGIN` | `https://seboard-api.internal.example` 또는 K8s 클러스터 내부 Service `http://seboard-backend.seboard.svc.cluster.local:8080` (HTTP는 `.svc.cluster.local` 주소만 허용) |
| AllDay 백엔드 | `SEBOARD_SSO_PORTAL_URL` | `https://board.example/allday/sso` |
| AllDay 백엔드 | `ALLDAY_SSO_PUBLIC_ORIGIN`, `CORS_ORIGIN` | `https://rental.example` |
| AllDay 웹 빌드 | `EXPO_PUBLIC_SEBOARD_SSO_ENABLED` | `true` |

SE-FE GitHub 빌드는 `ALLDAY_ORIGIN` 저장소 변수를 읽습니다. AllDay 세션 테이블은 Flyway V17이 생성합니다. SE 백엔드는 기존 PostgreSQL 계정·권한과 Redis 6.2 이상을 사용합니다. 권한 캐시가 만료된 뒤 SEBoard 조회가 실패하면 AllDay API는 `503 SEBOARD_AUTH_UNAVAILABLE`을 반환합니다. 프록시 액세스 로그에서 콜백 쿼리와 인증 헤더를 제외하세요. [OAuth 보안 권고 RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html)

기존 30분 버전을 배포한 환경에서는 AllDay 백엔드를 먼저 올린 다음 SE 백엔드와 SE 프론트를 적용합니다. 기존 SEBoard grant는 새 로그아웃 세대 키가 없으므로 최초 전환 시 통합 로그인을 다시 진행합니다.

## 데이터베이스 및 실행

SEBoard PostgreSQL 인스턴스에 AllDay 전용 데이터베이스(예: `server_allday`)를 만듭니다. SEBoard 회원과 역할은 SEBoard 자체 연결에서 읽고, AllDay의 Flyway는 전용 DB에만 적용합니다. 앱 DB 역할에는 전용 DB 접속과 해당 스키마의 DML 및 시퀀스 사용 권한을, 마이그레이션 역할에는 전용 DB와 스키마의 소유 권한을 부여합니다. 새 테이블과 시퀀스에도 권한이 부여되도록 마이그레이션 역할의 기본 권한을 설정합니다.

| 환경 변수 | 운영 값 |
| --- | --- |
| `DB_URL` | AllDay 전용 PostgreSQL JDBC URL |
| `DB_USER`, `DB_PASSWORD` | AllDay 앱 DB 계정 |
| `DB_MIGRATION_USER`, `DB_MIGRATION_PASSWORD` | 별도 Flyway 계정 |
| `PRIMARY_ENABLED` | `true` |
| `CREDENTIAL_KEY` | VM 암호 보관용 무작위 32바이트 키의 Base64 값 |
| `WORKER_TOKEN` | 관리 서버와 공유하는 별도 난수 토큰 |
| `CORS_ORIGIN` | 프론트 오리진. 여러 개일 때 쉼표로 구분 |

`DEV_AUTH_ENABLED`, `DEV_SEED_ENABLED`, `DEMO_AUTH_ENABLED`, `DEMO_SEED_ENABLED`, `DEMO_WORKER_ENABLED`는 모두 기본값인 `false`를 사용합니다. 백엔드 내부 프록시 또는 컨테이너의 네트워크 구성에 맞춰 `API_BIND_ADDRESS`와 `API_PORT`를 지정합니다.

```bash
cd server-allday-backend
mvn -B -DskipTests package
java -jar target/server-allday-backend-0.1.0.jar
```

마이그레이션 V15는 카테고리 논리 삭제를 추가합니다. V16 적용 전 이미 동일 회원에게 여러 건이 열려 있다면 기존 계약은 정상 반납할 수 있고 모든 계약이 종료된 뒤 새 대여를 접수합니다.

## GPU 장비 등록

1. 각 노드에 독립적인 Proxmox 노드명, VM 사설망, VMID 구간, SSH 전달 주소·포트와 승인 템플릿을 지정합니다. [노드 Helper 설치](../../proxmox-node-helper/source/node-helper/docs/INSTALL.md)를 참고하세요.
2. GPU 장비는 호스트에서 IOMMU 및 PCI 패스스루를 구성하고 Proxmox에서 해당 노드의 물리 GPU를 가리키는 PCI Resource Mapping을 만듭니다. 매니저 API 토큰에 해당 매핑의 사용 권한을 부여하고, 게스트 템플릿에 장비에 맞는 드라이버를 준비합니다. [Proxmox VE PCI Passthrough 및 Resource Mapping](https://pve.proxmox.com/pve-docs/pve-admin-guide.pdf)
3. 관리자 API에서 서버를 등록하고 `PATCH /api/v1/admin/servers/{id}/configuration`에 GPU 장비는 `gpuEnabled: true`와 `gpuMappingRef`를, CPU 전용 장비는 `gpuEnabled: false`와 `gpuMappingRef: null`을 전달합니다. 템플릿은 `POST /api/v1/admin/servers/{id}/templates`에서 승인합니다. 대여 작업이나 자원이 점유된 동안 인벤토리 변경은 `409 INVENTORY_IN_USE`입니다.
4. [매니저 설정 예시](../../windows-manager/server-allday-manager/config.multinode.example.json)의 `server_ids`와 `nodes`를 실제 장비로 채웁니다. 백엔드에 등록한 노드명, GPU 플래그 및 매핑 이름을 그대로 사용합니다. 같은 Proxmox 클러스터의 노드들은 하나의 매니저 설정에 넣을 수 있습니다. 독립 클러스터라면 클러스터별 Proxmox 주소·인증서·API 토큰과 서로 다른 매니저 ID·상태 파일·리스닝 포트를 사용합니다. 매니저 폴더에서 `python -m pip install --require-hashes -r requirements.txt`로 의존성을 설치합니다. 실장비와 격리망 설정을 확인한 뒤 `allow_real_mutations` 및 `network_isolation_confirmed`를 `true`로 설정하고 `python -m manager.server --config <비공개 설정 파일>`을 실행합니다.
5. 매니저가 각 노드를 정상 관측하면 관리자 API에서 장비를 `AVAILABLE`로 설정합니다. GPU 노드에서 준비·접속·정지·재시작·반납을 각각 확인하고 게스트 안에서 GPU 드라이버 인식도 확인합니다. CPU 전용 노드에서도 동일한 대여·반납 흐름을 확인합니다.

각 장비에 물리 GPU 매핑 하나를 할당합니다. VM 시작 시 매핑을 연결하고 슬롯 사이에 정지하면 PCI 장치를 분리합니다. 최종 반납에서는 기존 VM·디스크·진입 규칙 정리 검증을 완료한 뒤 점유를 해제합니다.

[프론트 API 계약](카테고리_대여_GPU_API.md)
