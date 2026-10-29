#!/usr/bin/env python3
"""Explicit backend ADMIN registration only; never starts worker or enables rentals."""
import argparse
import ctypes
import getpass
import html
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

VERSION = 'ALLDAY_NODE57_REGISTER_V8'

CONFIG_FIELDS = ['vmSubnet', 'ipPoolStart', 'ipPoolEnd', 'vmidStart', 'vmidEnd',
                 'gpuEnabled', 'gpuMappingRef', 'publicSshHost', 'publicSshPort']
EXPECTED_CONFIGURATION = {'vmSubnet': '10.10.0.0/24',
    'ipPoolStart': '10.10.0.101', 'ipPoolEnd': '10.10.0.120',
    'vmidStart': 10000, 'vmidEnd': 10019, 'gpuEnabled': False, 'gpuMappingRef': None,
    'publicSshHost': '192.168.64.20', 'publicSshPort': 2201}


def normalized_configuration(row):
    """Read the observed split-subnet DTO without ignoring missing/conflicting values."""
    result = {key: row[key] for key in CONFIG_FIELDS if key in row}
    networks = []
    if 'vmSubnet' in row:
        try:
            if not isinstance(row['vmSubnet'], str):
                raise ValueError()
            networks.append(str(ipaddress.IPv4Network(row['vmSubnet'], strict=True)))
        except (ValueError, TypeError):
            raise RuntimeError('Invalid vmSubnet in configuration read-back') from None
    if 'subnetAddress' in row or 'subnetPrefix' in row:
        address, prefix = row.get('subnetAddress'), row.get('subnetPrefix')
        try:
            if (not isinstance(address, str) or
                    not (type(prefix) is int or isinstance(prefix, str) and re.fullmatch(r'[0-9]{1,2}', prefix))):
                raise ValueError()
            if not 0 <= int(prefix) <= 32:
                raise ValueError()
            networks.append(str(ipaddress.IPv4Network(f'{address}/{prefix}', strict=True)))
        except (ValueError, TypeError):
            raise RuntimeError('Invalid or incomplete subnetAddress/subnetPrefix in configuration read-back') from None
    if len(set(networks)) > 1:
        raise RuntimeError('Conflicting vmSubnet and split subnet fields in configuration read-back')
    if networks:
        result['vmSubnet'] = networks[0]
    return result


def configuration_differences(configuration):
    # Do not allow False == 0 (or True == 1) to hide wrong DTO types.
    return [key for key, value in EXPECTED_CONFIGURATION.items()
            if key not in configuration or type(configuration[key]) is not type(value)
            or configuration[key] != value]


def public_configuration_snapshot(value):
    """Show response structure and exact public configuration paths, not whole DTOs."""
    known = set(CONFIG_FIELDS + ['id', 'serverId', 'nodeName', 'version', 'inventorySource',
                                'activeTemplateVersionId', 'status', 'observedStatus',
                                'templateVmid', 'driverVersion', 'subnetAddress', 'subnetPrefix'])
    paths, structures = [], []

    def walk(item, path='$', depth=0):
        if depth > 5:
            return
        if isinstance(item, dict):
            structures.append({'path': path, 'fields': sorted(str(k) for k in item)[:60]})
            for key, child in item.items():
                if key in known and (child is None or type(child) in (str, int, bool)):
                    paths.append({'path': path + '.' + key, 'value': child})
                elif isinstance(child, (dict, list)):
                    walk(child, path + '.' + key, depth + 1)
        elif isinstance(item, list):
            for index, child in enumerate(item[:10]):
                walk(child, path + '[' + str(index) + ']', depth + 1)

    walk(value)
    return {'responseType': type(value).__name__, 'configurationValues': paths, 'structure': structures}


def read_windows_clipboard_token():
    """Opt-in native Unicode clipboard read; no shell, pipe encoding, output or writes."""
    if os.name != 'nt':
        raise RuntimeError('--token-from-clipboard is only supported on Windows')
    from ctypes import wintypes
    try:
        user = ctypes.WinDLL('user32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        user.OpenClipboard.argtypes, user.OpenClipboard.restype = [wintypes.HWND], wintypes.BOOL
        user.CloseClipboard.argtypes, user.CloseClipboard.restype = [], wintypes.BOOL
        user.GetClipboardData.argtypes, user.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
        kernel.GlobalLock.argtypes, kernel.GlobalLock.restype = [wintypes.HANDLE], ctypes.c_void_p
        kernel.GlobalUnlock.argtypes, kernel.GlobalUnlock.restype = [wintypes.HANDLE], wintypes.BOOL
        kernel.GlobalSize.argtypes, kernel.GlobalSize.restype = [wintypes.HANDLE], ctypes.c_size_t
        if not user.OpenClipboard(None):
            raise RuntimeError('Clipboard is busy; close its popup and try the read-only diagnostic again')
        try:
            handle = user.GetClipboardData(13)  # CF_UNICODETEXT; never read images/files/other formats.
            if not handle:
                raise RuntimeError('Clipboard has no text. Copy the ADMIN accessToken after the prompt')
            size = kernel.GlobalSize(handle)
            if not 2 <= size <= 65536:
                raise RuntimeError('Clipboard text size is unsuitable for a JWT; copy only accessToken')
            pointer = kernel.GlobalLock(handle)
            if not pointer:
                raise RuntimeError('Clipboard text could not be read; no token was sent')
            try:
                return ctypes.wstring_at(pointer, size // ctypes.sizeof(ctypes.c_wchar)).split('\0', 1)[0]
            finally:
                kernel.GlobalUnlock(handle)
        finally:
            user.CloseClipboard()
    except (OSError, UnicodeError):
        raise RuntimeError('Native clipboard read failed; no contents were displayed or sent') from None


def token_input_summary(raw):
    """Only booleans and known formatting-code counts; never token text or letter codes."""
    formatting = {'\ufeff', '\u200b', '\u200c', '\u200d', '\u2060', '\u00a0', '\u2028', '\u2029',
                  '\r', '\n', '\t', ' ', '\x16', '\x1b', '\x00', '\x1f', '\x7f'}
    return {'empty': not raw, 'compactJwtShape': bool(re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', raw)),
        'looksLikeJson': raw.lstrip().startswith(('{', '[')),
        'hasBearerPrefix': raw.strip(' \r\n\ufeff')[:7].lower() == 'bearer ',
        'hasOtherNonAsciiText': any(ord(c) > 127 and c not in formatting for c in raw),
        'formatCharacters': [{'code': f'U+{ord(c):04X}', 'count': raw.count(c)} for c in sorted(formatting) if c in raw]}


def validate_token_input(raw, require_compact_jwt=False):
    if not isinstance(raw, str):
        raise RuntimeError('Token input must be text; no token was sent')
    # Permit ordinary outer line endings, but never silently discard Ctrl+V/escape codes.
    token = raw.strip(' \r\n\ufeff')
    if not token:
        raise RuntimeError('Token input/clipboard is empty. After the copy prompt appears, copy the ADMIN accessToken again, return here and press Enter only; no token was sent')
    if token.lower() == 'bearer':
        raise RuntimeError('Only the Bearer prefix was copied; the accessToken value is missing; no token was sent')
    if token[:7].lower() == 'bearer ':
        # A single HTTP auth-scheme prefix is not part of the JWT. Accept copied
        # Authorization-header values without weakening token/control checks.
        token = token[7:].lstrip(' ')
        if not token:
            raise RuntimeError('The accessToken value after Bearer is missing; no token was sent')
    if any(ord(c) < 32 or ord(c) == 127 for c in token):
        raise RuntimeError('Token contains control characters; use --token-from-clipboard with a freshly copied single-line accessToken; no token was sent')
    if not token.isascii() or any(c.isspace() for c in token):
        raise RuntimeError('Token contains non-ASCII text/whitespace; copy only the accessToken value; no token was sent')
    if require_compact_jwt and not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', token):
        raise RuntimeError('Clipboard is not a compact JWT. Copy only accessToken from the BACKEND ADMIN login response, not a Proxmox/worker token or whole JSON response; no token was sent')
    return token


def safe_error_details(raw, secrets=()):
    """Keep useful API validation errors without echoing tokens or rejected values."""
    decoded = raw.decode('utf-8', errors='replace')
    for encoding in ('utf-8-sig', 'cp949'):
        try:
            decoded = raw.decode(encoding)
            value = json.loads(decoded)
            break
        except (UnicodeError, ValueError):
            value = None
    def clean(text):
        if not isinstance(text, str):
            return None
        text = html.unescape(text)
        for secret in sorted((s for s in secrets if isinstance(s, str) and s), key=len, reverse=True):
            for form in [secret, urllib.parse.quote(secret, safe=''), urllib.parse.quote_plus(secret)]:
                text = text.replace(form, '[REDACTED]')
        text = re.sub(r'(?i)Bearer\s+[^\s,"<>]+', 'Bearer [REDACTED]', text)
        text = re.sub(r'\b[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b', '[REDACTED_JWT]', text)
        text = re.sub(r'\b[0-9a-fA-F]{32,}\b', '[REDACTED_LONG_HEX]', text)
        text = re.sub(r'\b[A-Za-z0-9_=-]{40,}\b', '[REDACTED_LONG_VALUE]', text)
        return text[:1000]

    if not isinstance(value, dict):
        # Do not dump arbitrary HTML, scripts, comments or request/header reflections.
        # Extract only an error heading and conventional error-message paragraphs.
        body = re.sub(r'<(?:script|style)\b[^>]*>.*?</(?:script|style)\s*>', '', decoded, flags=re.I | re.S)
        result = {'responseFormat': 'NON_JSON', 'bodyBytesRead': len(raw)}
        title = re.search(r'<title\b[^>]*>(.*?)</title\s*>', body, re.I | re.S)
        if title:
            result['htmlTitle'] = clean(re.sub(r'<[^>]+>', ' ', title.group(1)).strip())
        messages = re.findall(r'<p\b[^>]*>\s*((?:Message|Error code|Error code explanation)\s*:.*?)</p\s*>', body, re.I | re.S)
        if messages:
            result['errorParagraphs'] = [clean(re.sub(r'<[^>]+>', ' ', item).strip()) for item in messages[:5]]
        codes = re.findall(r'\bERR_NGROK_[0-9]+\b', body)
        if codes:
            result['ngrokErrorCodes'] = sorted(set(codes))[:5]
        signals = {'BAD_REQUEST_SYNTAX': 'bad request syntax', 'BAD_REQUEST_VERSION': 'bad request version',
            'INVALID_HEADER': 'invalid header', 'INVALID_HTTP_REQUEST': 'invalid http request',
            'HEADER_TOO_LONG': 'header line too long', 'HEADER_TOO_LARGE': 'request header fields too large',
            'WHITELABEL_ERROR_PAGE': 'whitelabel error page', 'REQUIRED_REQUEST_PARAMETER': 'required request parameter'}
        result['signals'] = [key for key, text in signals.items() if text in body.lower()]
        return result

    result = {}
    for key in ['code', 'message', 'requestId', 'error', 'detail', 'title']:
        text = clean(value.get(key))
        if text is not None:
            result[key] = text
    for key in ['errors', 'fieldErrors', 'violations']:
        if isinstance(value.get(key), list):
            result[key] = [{k: clean(row[k]) for k in ['field', 'property', 'message', 'code']
                            if isinstance(row.get(k), str)} for row in value[key][:20] if isinstance(row, dict)]
    return result or {'responseFormat': 'JSON_ERROR_WITHOUT_PUBLIC_DETAILS'}


def explain_http_error(method, path, error, secrets=()):
    details = safe_error_details(error.read(16000), secrets)
    if error.headers:
        details['responseHeaders'] = {key: error.headers.get(key)[:200] for key in
            ['Content-Type', 'Server', 'Ngrok-Error-Code', 'X-Ngrok-Error-Code'] if error.headers.get(key)}
    return f'ADMIN API HTTP {error.code} at {method} {path}; details=' + json.dumps(details, ensure_ascii=False)


def candidates(value):
    found = []
    if isinstance(value, dict):
        if value.get('id') == 57 and value.get('nodeName') == 'pve01' and type(value.get('version')) is int:
            found.append(value)
        for item in value.values():
            found.extend(candidates(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(candidates(item))
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', action='version', version=VERSION)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--diagnose', action='store_true', help='Only GET admin configuration; no configuration or template writes')
    mode.add_argument('--template-only', action='store_true', help='Require existing configuration to match; register template without PATCHing configuration')
    parser.add_argument('--token-from-clipboard', action='store_true', help='Windows opt-in: copy accessToken when prompted, then press Enter only; no token entry/storage')
    parser.add_argument('--manager-dir', required=True, type=Path)
    parser.add_argument('--manifest', required=True, type=Path)
    args = parser.parse_args()
    cfg = json.loads((args.manager_dir / '.local/config.json').read_text(encoding='utf-8-sig'))
    manifest = json.loads(args.manifest.read_text(encoding='utf-8-sig'))
    assert manifest.get('serverId') == 57 and manifest.get('templateVmid') == 100 and manifest.get('nodeName') == 'pve01'
    assert re.fullmatch(r'[0-9a-f]{64}', manifest['imageHash']), 'Invalid measured disk hash'
    assert manifest.get('driverVersion') == 'NOT_APPLICABLE'
    assert cfg.get('mode') == 'PROXMOX' and 57 in cfg.get('server_ids', [])
    if not args.diagnose:
        assert cfg.get('allow_real_mutations') is False, 'Stop manager and keep real mutations disabled during registration'
        sys.path.insert(0, str(args.manager_dir.resolve()))
        from manager.proxmox import PveClient
        api = PveClient(cfg['proxmox'])
        vm = api.call('GET', '/nodes/pve01/qemu/100/config')
        status = api.call('GET', '/nodes/pve01/qemu/100/status/current')
        assert int(vm.get('template', 0)) == 1 and status.get('status') == 'stopped', 'Template not ready'
        assert vm['scsi0'].split(',')[0] == manifest['volumeId'], 'Template volume differs from manifest'
        assert not any(re.fullmatch(r'hostpci\d+', key) for key in vm), 'Unexpected passthrough'
        cluster_vms = api.call('GET', '/nodes/pve01/qemu')
        assert not [v for v in cluster_vms if 10000 <= int(v['vmid']) <= 10019], 'VMID pool already in use'
    base = cfg['backend_url'].rstrip('/')
    parsed = urllib.parse.urlsplit(base)
    assert parsed.scheme == 'https' and parsed.hostname, 'HTTPS backend required'
    assert not (parsed.username or parsed.password or parsed.query or parsed.fragment), 'Backend URL must not contain credentials/query/fragment'
    context = ssl.create_default_context(cafile=cfg.get('backend_ca_file'))
    # No JWT in shell history, files or output. Do not use worker_token or a Proxmox token here.
    if args.token_from_clipboard:
        print('First copy accessToken from the backend ADMIN login response. Do not paste it into this terminal.', flush=True)
        # Wait AFTER the command was pasted: copying this command must not replace the token.
        # Echo is disabled even for this Enter-only confirmation, to protect accidental pastes.
        confirmation = getpass.getpass('Copy accessToken NOW, return here, then press Enter ONLY (do NOT paste): ')
        if confirmation:
            raise RuntimeError('Press Enter only at the clipboard confirmation. Nothing was read from clipboard or sent.')
        print('Reading copied accessToken locally from Windows clipboard; contents will not be displayed or saved.', flush=True)
        clipboard_text = read_windows_clipboard_token()
        if args.diagnose:
            print(json.dumps({'readOnly': True, 'clipboardReader': 'WIN32_UNICODE',
                              'clipboardInputCheck': token_input_summary(clipboard_text)}, ensure_ascii=False), flush=True)
        token = validate_token_input(clipboard_text, require_compact_jwt=True)
    else:
        token = getpass.getpass('Backend ADMIN JWT (hidden input; without Bearer): ').strip(' \r\n')
    if args.diagnose:
        print(json.dumps({'readOnly': True, 'configFile': str((args.manager_dir / '.local/config.json').resolve()),
            'backendOrigin': parsed.scheme + '://' + parsed.netloc, 'backendBasePath': parsed.path,
            'tokenInputMode': 'WINDOWS_CLIPBOARD' if args.token_from_clipboard else 'HIDDEN_PROMPT',
            'tokenFormat': {'compactJwtShape': bool(re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', token)),
                'hasWhitespace': any(c.isspace() for c in token), 'hasNonAscii': not token.isascii(),
                'hasControlCharacters': any(ord(c) < 32 or ord(c) == 127 for c in token),
                'hasSurroundingQuotes': token.startswith(('"', "'")) or token.endswith(('"', "'"))},
            'httpsProxyConfigured': bool(urllib.request.getproxies().get('https'))}, ensure_ascii=False), flush=True)
    token = validate_token_input(token, require_compact_jwt=args.token_from_clipboard)

    def call(method, path, body=None, idem=None):
        if args.diagnose:
            assert method == 'GET' and body is None and idem is None, 'Diagnostic mode forbids backend writes'
        print(f'ADMIN REQUEST: {method} {path}', flush=True)
        headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json',
                   'Accept': 'application/json', 'ngrok-skip-browser-warning': 'true'}
        if idem:
            headers['Idempotency-Key'] = idem
        req = urllib.request.Request(base + path, headers=headers, method=method,
            data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(req, context=context, timeout=30) as response:
                data = response.read()
                return json.loads(data) if data else None
        except urllib.error.HTTPError as exc:
            secrets = [token, cfg.get('worker_token'), cfg.get('agent_token'), cfg.get('proxmox', {}).get('token_secret')]
            raise RuntimeError(explain_http_error(method, path, exc, secrets)) from None
        except (urllib.error.URLError, TimeoutError):
            raise RuntimeError('ADMIN API result uncertain. Inspect server 57 before retrying; do not blindly repeat writes.') from None

    def server():
        matches = candidates(call('GET', '/api/v1/admin/servers'))
        assert len(matches) == 1, 'Cannot uniquely read server 57/version; check current backend ADMIN response schema'
        row = matches[0]
        assert row.get('inventorySource') in ['MANUAL', 'AGENT'], 'Not a real equipment entry'
        return row

    if args.diagnose:
        print('READ ONLY: no configuration/template writes; JWT is not stored.', flush=True)
        result = call('GET', '/api/v1/admin/servers')
        matches = candidates(result)
        print(json.dumps({'readOnly': True, 'responseType': type(result).__name__,
            'responseKeys': list(result)[:30] if isinstance(result, dict) else None,
            'matchingServerCount': len(matches),
            'servers': [{k: row.get(k) for k in ['id', 'nodeName', 'version', 'inventorySource', 'activeTemplateVersionId']}
                        for row in matches]}, ensure_ascii=False, indent=2))
        for row in matches:
            try:
                configuration = normalized_configuration(row)
                normalized = {'configuration': configuration,
                              'mismatchedOrMissingFields': configuration_differences(configuration)}
            except RuntimeError as error:
                normalized = {'configurationReadBackError': str(error)}
            print(json.dumps({'readOnly': True, 'source': 'GET /api/v1/admin/servers: server 57',
                'missingTopLevelConfigurationFields': [k for k in CONFIG_FIELDS if k not in row],
                'normalizedReadBack': normalized,
                'response': public_configuration_snapshot(row)}, ensure_ascii=False, indent=2))
        # Discover read-back DTOs using GET only. Unsupported read routes are reported,
        # never replaced with a PATCH/POST and never interpreted as failed configuration.
        for path in ['/api/v1/admin/servers/57/configuration', '/api/v1/admin/servers/57']:
            try:
                detail = call('GET', path)
            except RuntimeError as error:
                print(str(error), flush=True)
                continue
            print(json.dumps({'readOnly': True, 'source': 'GET ' + path,
                'response': public_configuration_snapshot(detail)}, ensure_ascii=False, indent=2))
        return

    row = server()
    assert row.get('activeTemplateVersionId') is None, 'An active template already exists; review instead of replacing it'
    pending = args.manifest.parent / 'allday-template100-registration-request.json'
    assert not pending.exists(), 'A prior template request exists; inspect result before retrying'
    differences = configuration_differences(normalized_configuration(row))
    if args.template_only and differences:
        raise RuntimeError('Template-only mode: existing configuration mismatch; no writes performed: ' + ', '.join(differences))
    if differences:
        print('Will configure server 57 / pve01: IPs 10.10.0.101-120, VMIDs 10000-10019, GPU disabled.')
    else:
        print('CONFIGURATION_ALREADY_MATCHES: configuration PATCH will be skipped; only template registration remains.')
    print('SSH endpoint is LAN-only: 192.168.64.20:2201. No public/router endpoint is configured.')
    print('Confirm the ENTIRE IP pool is unused using your network inventory; ping silence is not proof.')
    if input('After checking the pool, type REGISTER-NODE57: ').strip() != 'REGISTER-NODE57':
        raise RuntimeError('Cancelled; backend unchanged')
    if differences:
        body = dict(EXPECTED_CONFIGURATION, expectedVersion=row['version'],
                    reason='CPU-only VM trial on pve01; isolated vmbr1; original VM IP excluded')
        call('PATCH', '/api/v1/admin/servers/57/configuration', body)
        row = server()
    differences = configuration_differences(normalized_configuration(row))
    assert not differences, 'Configuration read-back mismatch: ' + ', '.join(differences)
    body = {'templateVmid': 100, 'imageHash': manifest['imageHash'],
            'driverVersion': 'NOT_APPLICABLE', 'expectedVersion': row['version'],
            'reason': 'Prepared CPU-only Ubuntu template; measured SHA-256 of stopped raw OS disk; clone lifecycle test pending'}
    # Persist the public request and idempotency key BEFORE POST, for recovery after lost response.
    key = 'template100-' + str(uuid.uuid4())
    pending.write_text(json.dumps({'idempotencyKey': key, 'body': body}, indent=2) + '\n')
    call('POST', '/api/v1/admin/servers/57/templates', body, key)
    final = server()
    assert final.get('activeTemplateVersionId') is not None, 'Template activation not confirmed; inspect backend'
    print(json.dumps({k: final.get(k) for k in ['id', 'nodeName', 'version', 'activeTemplateVersionId',
          'vmSubnet', 'subnetAddress', 'subnetPrefix', 'ipPoolStart', 'ipPoolEnd', 'vmidStart', 'vmidEnd', 'gpuEnabled',
          'publicSshHost', 'publicSshPort']}, indent=2))
    print('REGISTERED. Manager was NOT started; AVAILABLE/mutation flags were NOT enabled. Real clone/SSH/delete test remains.')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('STOP: ' + str(exc), file=sys.stderr)
        sys.exit(1)
