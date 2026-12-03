"""Normal SEBoard administrator login/SSO for an operator recovery command.

The long-running worker never receives administrator credentials. The recovery
command reads the operator's existing Windows-encrypted credential in memory.
"""
import http.cookiejar
import json
import os
from pathlib import Path
import subprocess
import urllib.error
import urllib.parse
import urllib.request

ORIGIN = 'https://seboard.site'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Client:
    def __init__(self, origin=ORIGIN):
        if origin.rstrip('/') != ORIGIN:
            raise RuntimeError('저장된 관리자 인증은 SEBoard 운영 주소에서만 사용할 수 있습니다.')
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NoRedirect())

    def request(self, method, path, body=None, headers=None, form=False):
        url = path if path.startswith(ORIGIN + '/') else ORIGIN + path
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != 'https' or parsed.netloc != 'seboard.site' or parsed.username or parsed.password:
            raise RuntimeError('관리자 요청의 대상 주소를 확인하세요.')
        request_headers = {'Accept': 'application/json', 'User-Agent': 'ServerAllday-OperatorRecovery/0.1'}
        if method != 'GET':
            request_headers['Origin'] = ORIGIN
        request_headers.update(headers or {})
        data = None
        if body is not None:
            request_headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
            data = (urllib.parse.urlencode(body) if form else json.dumps(body)).encode()
        request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
        try:
            response = self.opener.open(request, timeout=20)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read(1000001)
            if len(raw) > 1000000:
                raise RuntimeError('관리자 API 응답 크기를 확인하세요.')
            try:
                value = json.loads(raw) if raw else None
            except ValueError:
                value = None
            if response.status >= 400:
                code = value.get('code', 'HTTP_ERROR') if isinstance(value, dict) else 'HTTP_ERROR'
                raise RuntimeError('관리자 API 요청 실패: HTTP ' + str(response.status) + ' / ' + str(code))
            return response.status, dict(response.headers), value

    def login(self):
        path = Path(os.environ.get('ALLDAY_ADMIN_CREDENTIAL_FILE',
                    str(Path.home() / '.codex/private/seboard-system.credential.xml'))).resolve()
        if not path.is_file():
            raise RuntimeError('대여 기록 복구에 사용할 Windows 암호화 관리자 인증 파일이 없습니다. '
                               'ALLDAY_ADMIN_CREDENTIAL_FILE에 기존 인증 파일 경로를 지정하세요.')
        command = ("[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false);"
                   "$c=Import-Clixml -LiteralPath '" + str(path).replace("'", "''") + "';"
                   "[pscustomobject]@{username=$c.UserName;password=$c.GetNetworkCredential().Password}"
                   "|ConvertTo-Json -Compress")
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                                capture_output=True, timeout=20)
        if result.returncode:
            raise RuntimeError('현재 Windows 사용자로 저장된 관리자 인증을 읽을 수 없습니다.')
        try:
            credentials = json.loads(result.stdout.decode('utf-8-sig'))
        except (ValueError, UnicodeError):
            raise RuntimeError('암호화 관리자 인증 파일 형식을 확인하세요.') from None
        result = None
        try:
            _, _, pair = self.request('POST', '/v1/formLogin', credentials, form=True)
        finally:
            credentials.clear()

        def access_token(value):
            if isinstance(value, dict):
                if isinstance(value.get('accessToken'), str):
                    return value['accessToken']
                for nested in value.values():
                    found = access_token(nested)
                    if found:
                        return found
            return None

        access = access_token(pair)
        if not access:
            raise RuntimeError('SEBoard 관리자 로그인에 실패했습니다.')
        code, headers, _ = self.request('GET', '/api/v1/sso/start')
        if code not in (302, 303):
            raise RuntimeError('AllDay 로그인 중계 응답을 확인하세요.')
        target = next(v for k, v in headers.items() if k.lower() == 'location')
        fields = urllib.parse.parse_qs(urllib.parse.urlsplit(target).fragment)
        _, _, authorization = self.request('POST', '/v1/allday/sso/authorize', {
            'state': fields['state'][0], 'codeChallenge': fields['code_challenge'][0]},
            headers={'Authorization': access if access.startswith('Bearer ') else 'Bearer ' + access})
        access = pair = None
        callback = authorization['callbackUrl']
        parsed = urllib.parse.urlsplit(callback)
        if parsed.scheme != 'https' or parsed.netloc != 'seboard.site' or parsed.path != '/api/v1/sso/callback':
            raise RuntimeError('AllDay 로그인 중계 대상 주소가 다릅니다.')
        self.request('GET', callback)
        identity = self.request('GET', '/api/v1/me')[2]
        if identity.get('role') != 'ADMIN':
            raise RuntimeError('대여 기록 복구에는 관리자 권한이 필요합니다.')
        return identity
