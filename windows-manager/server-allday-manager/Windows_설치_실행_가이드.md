# Windows 관리 컴퓨터 설치·실행 안내

Windows 10/11의 PowerShell 기준이다. 관리 서버 소스는 `C:\ServerAllday\server-allday-manager`에 있다고 가정한다. 다른 위치라면 아래 `cd` 경로를 실제 위치로 바꾼다.

## 1. 필요한 프로그램

| 프로그램 | 용도 | 설치 여부 |
| --- | --- | --- |
| Python 3.13 | 관리 서버 실행 | 필수 |
| OpenSSH 클라이언트 | 실제 Linux 게이트웨이에 SSH 연결 | 실장비 연결 시 필요 |
| SQLite | 작업 기록 저장 | Python에 포함 |
| Git | 저장소에서 소스 내려받기 | Git으로 받을 때만 필요 |

관리 서버는 Python 기본 라이브러리를 사용하므로 `pip install` 명령이 필요 없다. 백엔드는 별도 컴퓨터에서 실행한다. Windows 관리 서버만 실행한다면 Java·Maven·PostgreSQL·Docker·Node.js·ngrok을 설치할 필요는 없다.

## 2. 프로그램 한 번에 설치

시작 메뉴에서 **PowerShell**을 검색하고 **관리자 권한으로 실행**한다. OpenSSH는 Windows 선택 기능이므로 설치할 때 관리자 권한이 필요하다. 아래 전체를 붙여 넣는다.

```powershell
# Python 3.13 설치
winget install --id Python.Python.3.13 --exact --source winget --scope machine --silent --accept-package-agreements --accept-source-agreements

# 실제 장비 연결에 사용할 OpenSSH 클라이언트 설치
$alldaySshClient = Get-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0
if ($alldaySshClient.State -ne "Installed") {
    Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0
} else {
    Write-Host "OpenSSH 클라이언트는 이미 설치되어 있습니다."
}
```

설치가 끝나면 PowerShell 창을 닫고 새로 연다. `RestartNeeded : True`가 나오면 먼저 재부팅한다. 아래 두 명령에서 Python과 OpenSSH 버전이 나오면 설치 확인이 된 것이다.

```powershell
py -3.13 --version
ssh -V
```

`winget`을 찾을 수 없으면 [Microsoft 앱 설치 관리자](https://apps.microsoft.com/detail/9nblggh4nns1)를 설치하거나 업데이트한 뒤 PowerShell을 다시 열고 설치 명령을 실행한다. OpenSSH 설치에 실패해도 Python이 설치되어 있으면 DEMO 실행은 가능하다. 실제 모드를 시작하기 전에 OpenSSH 설치 오류를 해결한다.

공식 참고: [WinGet](https://learn.microsoft.com/en-us/windows/package-manager/winget/), [OpenSSH](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_install_firstuse).

## 3. 코드 준비

이미 전달받은 코드를 압축 해제했다면 Git 설치·복제는 생략한다. 다음 파일이 있어야 한다.

```text
C:\ServerAllday\server-allday-manager\scripts\local.py
```

```powershell
cd "C:\ServerAllday\server-allday-manager"
Test-Path ".\scripts\local.py"
```

`True`가 나오면 경로가 맞다.

### Git에서 두 프로젝트를 함께 내려받는 경우

관리자 PowerShell에서 Git을 설치한다.

```powershell
winget install --id Git.Git --exact --source winget --silent --accept-package-agreements --accept-source-agreements
```

설치 후 새 PowerShell에서 아래를 실행한다. `GITHUB_REPOSITORY_URL`을 실제 저장소 주소로 바꾼다. 이 예시는 백엔드와 관리 서버가 함께 있는 저장소 기준이며, **대상 폴더가 아직 없을 때** 사용한다. 이미 받은 폴더 위에 다시 복제하지 않는다.

```powershell
git --version
git clone "GITHUB_REPOSITORY_URL" "C:\ServerAllday"
cd "C:\ServerAllday\server-allday-manager"
Test-Path ".\scripts\local.py"
```

## 4. 백엔드 연결 파일 준비

`manager-connection.json`에는 실제 접속 가능한 백엔드 HTTPS 주소와 실제 worker 토큰이 필요하다. 이 파일은 Git과 공개 ZIP에 넣지 않고 비공개로 전달한다. `connection.example.json`은 형식 예시이며 자리 표시 값을 그대로 사용해서는 연결되지 않는다.

```json
{
  "backend_url": "https://REPLACE_WITH_REACHABLE_BACKEND_ADDRESS",
  "worker_token": "REPLACE_FROM_BACKEND_PRIVATE_WORKER_TOKEN"
}
```

백엔드 담당자가 준비한 실제 파일을 다음 위치에 둔다.

```text
C:\ServerAllday\private\manager-connection.json
```

- `backend_url`: 백엔드 컴퓨터에서 연 ngrok의 실제 HTTPS 주소 또는 다른 접속 가능한 백엔드 주소.
- `worker_token`: 백엔드 private 설정과 일치하는 worker 토큰. 학생 로그인 JWT나 Agent 토큰을 넣지 않는다.
- 관리 컴퓨터의 `127.0.0.1:18082`는 그 컴퓨터 자신을 뜻하므로 다른 컴퓨터의 백엔드 주소로 사용할 수 없다.
- `https://192.168.64.20:8006`은 Proxmox 주소이며 백엔드 주소가 아니다.
- ngrok으로 백엔드를 공유한다면 백엔드와 ngrok이 모두 실행 중이어야 한다.

## 5. 처음 한 번 설정

이제부터 일반 PowerShell에서 실행한다. 연결 파일이 준비된 후 아래 블록을 붙여 넣는다. 각 명령이 성공했는지 확인하면서 진행한다.

```powershell
cd "C:\ServerAllday\server-allday-manager"
py -3.13 scripts/local.py setup --connection-file "C:\ServerAllday\private\manager-connection.json"
py -3.13 scripts/local.py check-config
```

설정은 `.local/config.json`에 저장되고 worker ID와 별도 Agent 토큰이 생성된다. `check-config`의 `configuration=VALID`는 설정 형식 검사 성공이며 네트워크나 실제 장비 연결 성공을 뜻하지 않는다.

## 6. 관리 서버 실행

```powershell
cd "C:\ServerAllday\server-allday-manager"
py -3.13 scripts/local.py run
```

터미널에 로그가 표시된다. 실행 창을 유지하고 종료할 때 Ctrl+C를 누른다. 컴퓨터 종료·잠자기 상태에서는 서버가 계속 동작하지 않는다. 기본 모드는 **DEMO**이므로 실제 Proxmox VM을 생성하지 않는다.

## 7. 상태 확인

다른 PowerShell 창에서 실행한다.

```powershell
cd "C:\ServerAllday\server-allday-manager"
py -3.13 scripts/local.py status
```

| 상태 | 의미 |
| --- | --- |
| `status=UP` | 관리 서버 실행 중 |
| `backend=CONNECTED` | 백엔드와 주기적 통신 성공 |
| 연결 중·통신 불확실·인증 오류 | 백엔드 실행 상태, 주소, worker 토큰, 네트워크 확인 필요 |

`backend=CONNECTED`만으로 실제 Proxmox·GPU·학생 SSH 검증이 끝난 것은 아니다.

## 8. 중지·다음 실행

종료는 실행 창에서 Ctrl+C를 누르거나 다른 창에서 아래 명령을 실행한다.

```powershell
cd "C:\ServerAllday\server-allday-manager"
py -3.13 scripts/local.py stop
```

다음 실행에는 `setup`을 다시 할 필요가 없다.

```powershell
cd "C:\ServerAllday\server-allday-manager"
py -3.13 scripts/local.py run
```

터미널을 점유하지 않는 실행을 원하면 `run` 대신 `start`를 사용한다. 로그는 `.local/manager.log`에 저장된다. 상태 확인과 중지는 위의 같은 명령을 사용한다. `start`는 Windows 부팅 자동 실행 등록이 아니다.

```powershell
py -3.13 scripts/local.py start
py -3.13 scripts/local.py status
```

## 9. 백엔드 주소 변경

ngrok 주소 등 백엔드 주소가 바뀌면 실제 새 주소로 아래의 자리 표시 값을 바꾸고 실행한다. 먼저 관리 서버 중지를 확인한다.

```powershell
cd "C:\ServerAllday\server-allday-manager"
py -3.13 scripts/local.py stop
py -3.13 scripts/local.py setup --backend-url "https://REPLACE_WITH_NEW_BACKEND_ADDRESS"
py -3.13 scripts/local.py check-config
py -3.13 scripts/local.py run
```

기존 worker ID·Agent 토큰·SQLite 작업 기록을 보존한다. worker 토큰도 변경되었다면 새 비공개 연결 파일을 준비해서 `setup --connection-file`로 갱신한다.

## 10. 실제 Proxmox 연결

프로그램 설치만으로 실장비 연결이 완료되지는 않는다. 노드명·템플릿 VMID·GPU mapping·VM 네트워크·API 토큰·CA 인증서·SSH 키 및 호스트 키 준비가 필요하다. Linux 게이트웨이 helper와 독립 만료 타이머는 해당 Linux 장비에 설치한다.

[실제 Proxmox 연결 안내](docs/실제_Proxmox_연결.md)와 `config.windows.example.json`을 참고한다. Windows 장비에서의 실행 및 실제 Proxmox 통합 시험은 아직 검증하지 않았다.

## 11. Git 포함·제외 파일

포함: 프로그램 소스, `.gitignore`, README, API 문서, `*.example.json`, 배포 예시.

제외: `.local/`, `.env`, `private/`, 실제 `manager-connection.json`, DB, 로그, 실제 토큰·SSH 개인 키. 예시 파일에는 실제 비밀값을 넣지 않는다. `.local`은 운영 기록이므로 Git에서 제외하되 운영 중 삭제하지 않는다.
