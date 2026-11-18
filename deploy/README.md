# SE K3s 운영 배포 (seboard.site)

AllDay 백엔드를 SE K3s `seboard` 네임스페이스에 `seboard-allday`로 올린다. 기존 Postgres 안의 `allday` DB를 쓰고, ingress에서 `/api/v1`·`/api/internal`만 받는다.

| 파일 | 내용 | 적용 시점 |
| --- | --- | --- |
| `sql/create-allday-db.sql` | `allday` DB, `allday_owner`(Flyway), `allday_app`(앱) | 1단계 |
| `k8s/secret.env.example` | Secret 키 목록. 채운 사본은 저장소 밖에 둔다 | 4단계 |
| `k8s/configmap.yaml` | 비밀이 아닌 운영 설정 | 4단계 |
| `k8s/deployment.yaml` | Deployment + Service | 4단계 |
| `k8s/ingress.yaml` | `/api/v1`, `/api/internal` → AllDay | 6단계 (SE에 영향) |
| `../.github/workflows/cd.yml` | push(main)=빌드, 수동 실행=빌드+배포 | 3단계 |
| `local-e2e/` | 같은 구조를 PC 한 대(`127.0.0.1:3100`)에 띄워 SSO 왕복을 미리 시험 | 배포 전 |
| `운영배포_명령어.md` | se1에서 그대로 붙여넣는 실제 배포 명령(①~⑨)과 되돌리기 | 배포 당일 |

## 순서

1. DB 준비: `sql/create-allday-db.sql`을 대화형 psql에 붙여 넣는다.
2. 백엔드 브랜치를 main에 합친다. push로 이미지가 `ghcr.io/kit-se-project/serverallday_be:<sha>`에 올라간다(배포는 안 됨).
3. `configmap.yaml`, `deployment.yaml`의 `TODO`를 채운다(첫 이미지 태그, 자원 한도, SSH 주소). Postgres·SE 백엔드 주소와 Ingress class는 2026-11-18 서버에서 확인해 반영했다.
4. Secret과 리소스를 만든다.

   ```sh
   kubectl create secret generic seboard-allday-secret -n seboard --from-env-file=<채운 secret.env>
   # 이미지 받기: 기존 ghcr-secret(SE 조직 관리자 토큰)을 같이 쓴다. ImagePullBackOff가 날 때만 아래로 따로 만든다.
   # read:packages 토큰을 파일에 두고 읽어서 명령 기록에 값이 남지 않게 하고, 적용 후 파일은 지운다.
   #   kubectl create secret docker-registry allday-ghcr -n seboard --docker-server=ghcr.io \
   #     --docker-username=<토큰 발급 계정> --docker-password="$(cat <토큰 파일>)"
   #   그 뒤 deployment.yaml의 imagePullSecrets 이름을 allday-ghcr로 바꾼다.
   kubectl apply -f k8s/configmap.yaml -f k8s/deployment.yaml
   kubectl rollout status deployment/seboard-allday -n seboard
   kubectl logs deploy/seboard-allday -n seboard          # Flyway 적용 확인
   ```

5. SE 백엔드에 `ALLDAY_SSO_CALLBACK_URL=https://seboard.site/api/v1/sso/callback`, `ALLDAY_SSO_CLIENT_SECRET`을 넣는다(재시작, 박사님과 시간 조율).
6. `kubectl apply -f k8s/ingress.yaml` 후 SE 경로(`/`, `/v1`, `/alarm`)와 `curl -i https://seboard.site/api/v1/sso/start`를 확인한다. 되돌리기: `kubectl delete ingress seboard-allday -n seboard`.
7. SE-FE를 다시 합쳐 `/allday/sso`, `/allday/`를 연다.
8. 관리 PC `backend_url`을 `https://seboard.site`로 바꾼다.

이후 배포는 Actions → `CD - AllDay Backend` → Run workflow(main).
