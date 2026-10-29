# Proxmox 운영 도구

현재 유지하는 도구는 네 가지입니다. VM 100의 초기 준비·중단 복구·준비 전 진단과 구버전 Helper 갱신 스크립트는 정리했습니다.

| 파일 | 역할 |
| --- | --- |
| `diagnose-node-helper-rules.py` | Node Helper 방화벽 규칙 진단 |
| `measure-allday-template100.py` | 정지된 VM 100 템플릿 이미지 해시 측정 |
| `register-allday-node57.py` | 백엔드 노드 57 설정·템플릿 등록 및 진단 |
| `configure-allday-node57-pool.py` | 빈 대여 리소스 풀 초기 생성 및 관리 계정·API 토큰 권한 부여 |

`test-*.py` 세 개는 측정·등록·풀 설정의 회귀 검사입니다. 삭제한 준비 도구의 테스트에 함께 있던 등록 검사 두 개는 등록 테스트로 합쳤습니다.

## 로컬 설정과 기록

`local/`에는 노드 설정, 템플릿 측정 결과와 등록 요청 기록을 보관합니다. Git에서는 제외됩니다.

- `local/allday-node57.json`
- `local/allday-template100-manifest.json`
- `local/allday-template100-registration-request.json`

등록 도구에는 `--manager-dir`로 관리 서버 폴더를, `--manifest`로 위 manifest 경로를 지정합니다. 등록 요청 기록은 manifest와 같은 폴더를 사용합니다.

풀 초기 설정 도구는 빈 풀을 대상으로 합니다. 이후 VM을 생성할 때는 관리 서버의 `vm_pool` 값을 복제 요청의 `pool`로 지정해 풀 권한을 상속받습니다.

## 로컬 검사

저장소 루트의 PowerShell에서 실행합니다. 실제 Proxmox나 백엔드에 연결하지 않습니다.

```powershell
Get-ChildItem tools/proxmox/test-*.py | ForEach-Object {
    py -3 -B $_.FullName
    if ($LASTEXITCODE -ne 0) { throw "장비 도구 테스트 실패" }
}
```

Helper 변경은 [현재 소스의 적용 문서](../../proxmox-node-helper/source/node-helper/docs/DNS_단일주소_RULES_DRIFT_수정.md)를 확인합니다.
