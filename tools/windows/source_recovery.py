"""Register and use a forced-command recovery key; administrator passwords are never stored."""
import argparse
from datetime import datetime
import getpass
import ipaddress
import json
import os
from pathlib import Path
import shlex
import sqlite3
import subprocess
import sys
import time
import uuid

import paramiko
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
import production_workers as workers
from production_reconcile import reconcile_rentals

ROOT = workers.ROOT
RECOVERY = workers.PRODUCTION / 'source-recovery'
PROGRAM = ROOT / 'tools/proxmox/helper_source_recovery.py'
sys.path.insert(0, str(ROOT / 'windows-manager/server-allday-manager'))
from manager.helper_client import HelperTransport
from manager.common import Problem


def status(name, stage, **details):
    RECOVERY.mkdir(parents=True, exist_ok=True)
    path = RECOVERY / (name + '.status.json')
    content = {'node': name, 'stage': stage, 'at': datetime.now().isoformat(), **details}
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, path)


def private_directory(path):
    if path.is_symlink() or not path.resolve().is_relative_to(RECOVERY.resolve()):
        raise RuntimeError('복구 키 경로를 확인하세요.')
    path.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        sid = subprocess.check_output(['whoami', '/user', '/fo', 'csv', '/nh'], text=True).strip().split(',')[-1].strip('"')
        result = subprocess.run(['icacls', str(path), '/inheritance:r', '/grant:r', '*' + sid + ':(OI)(CI)F', '*S-1-5-18:(OI)(CI)F'], capture_output=True)
        if result.returncode:
            raise RuntimeError('복구 키 폴더를 현재 사용자 전용으로 보호하지 못했습니다.')
    else:
        path.chmod(0o700)


def recovery_key(name):
    directory = RECOVERY / name
    private_directory(directory)
    path = directory / 'id_ed25519'
    if path.is_symlink():
        raise RuntimeError('복구 키는 심볼릭 링크일 수 없습니다.')
    if not path.exists():
        key = Ed25519PrivateKey.generate()
        with path.open('xb') as stream:
            stream.write(key.private_bytes(Encoding.PEM, PrivateFormat.OpenSSH, NoEncryption()))
        if os.name != 'nt':
            path.chmod(0o600)
    return paramiko.Ed25519Key.from_private_key_file(str(path))


def helper_config(config):
    if len(config['server_ids']) != 1:
        raise RuntimeError('노드당 단일 담당 장비 설정이 필요합니다.')
    return config['nodes'][str(config['server_ids'][0])]['helper']


def connect(config, account, key=None, password=None):
    helper = helper_config(config)
    client = paramiko.SSHClient()
    client.load_host_keys(helper['known_hosts_file'])
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    try:
        client.connect(helper['host'], port=helper.get('port', 22), username=account,
                       pkey=key, password=password, look_for_keys=False, allow_agent=False,
                       timeout=6, auth_timeout=10, banner_timeout=8)
        return client
    except Exception:
        client.close()
        raise


def read_result(stdout, stderr):
    stdout.channel.settimeout(30)
    raw, diagnostic = stdout.read(65537), stderr.read(4096)
    code = stdout.channel.recv_exit_status()
    if len(raw) > 65536:
        raise RuntimeError('복구 응답 크기를 확인하세요.')
    try:
        result = json.loads(raw)
    except ValueError:
        raise RuntimeError('장비에서 유효한 복구 응답을 받지 못했습니다.') from None
    if code != 0 or not isinstance(result, dict) or result.get('ok') is not True:
        raise RuntimeError(result.get('message', '장비가 복구 요청을 거부했습니다.') if isinstance(result, dict) else '잘못된 복구 응답입니다.')
    return result


def use_recovery(name, config, key):
    with connect(config, 'allday-recovery', key=key) as client:
        stdin, stdout, stderr = client.exec_command('recover-source', timeout=30)
        stdin.close()
        result = read_result(stdout, stderr)
    if result.get('nodeName') != name or type(result.get('changed')) is not bool:
        raise RuntimeError('복구 대상 장비 또는 응답을 확인하세요.')
    ipaddress.IPv4Address(result['sourceIp'])
    return result


def register(name, config, key):
    status(name, 'WAITING_FOR_LOCAL_PASSWORD')
    print('\n' + name + ': 최초 등록을 위한 root 암호를 이 CMD 창에 입력하세요. 암호는 표시·저장되지 않습니다.', flush=True)
    password = getpass.getpass(name + ' root password: ')
    try:
        client = connect(config, 'root', password=password)
    finally:
        password = None
    with client:
        status(name, 'INSTALLING')
        helper_key = paramiko.Ed25519Key.from_private_key_file(helper_config(config)['key_file'])
        request = {'nodeName': name, 'helperPublicKey': helper_key.get_name() + ' ' + helper_key.get_base64(),
                   'recoveryPublicKey': key.get_name() + ' ' + key.get_base64()}
        stage = '/root/.allday-source-recovery-' + uuid.uuid4().hex
        with client.open_sftp() as sftp:
            sftp.mkdir(stage, mode=0o700)
            for filename, data in [('recovery.py', PROGRAM.read_bytes()), ('request.json', json.dumps(request).encode())]:
                with sftp.file(stage + '/' + filename, 'wb') as stream:
                    stream.write(data)
                sftp.chmod(stage + '/' + filename, 0o600)
        command = 'python3 ' + shlex.quote(stage + '/recovery.py') + ' --install ' + shlex.quote(stage + '/request.json')
        stdin, stdout, stderr = client.exec_command(command, timeout=30)
        stdin.close()
        result = read_result(stdout, stderr)
        if result.get('nodeName') != name or result.get('installed') is not True:
            raise RuntimeError('복구 키 등록 결과를 확인하세요.')
    result = use_recovery(name, config, key)
    record = RECOVERY / name / 'registration.json'
    record.write_text(json.dumps({'node': name, 'publicKey': key.get_base64(), 'registeredAt': datetime.now().isoformat()}), encoding='utf-8')
    return result


def verify_helper(name, config):
    command = 'one-click-verify-' + str(uuid.uuid4())
    request = {'schemaVersion': 1, 'commandId': command, 'serverId': config['server_ids'][0], 'operation': 'READ_STATUS', 'payload': {}}
    response = HelperTransport(helper_config(config))(request)
    if response.get('ok') is not True or response.get('mode') != 'system' or any(response.get(k) != request[k] for k in ('commandId', 'serverId', 'operation')):
        raise RuntimeError('Node Helper의 장비 번호와 응답을 확인하세요.')
    result = response.get('result', {})
    if result.get('needsRecovery') is not False or result.get('pendingCleanup'):
        raise RuntimeError('SSH는 정상입니다. 별도의 VM 작업 복구가 필요합니다.')
    print(name + ': Node Helper SSH 정상', flush=True)


def wait_for_observations(configs, timeout=45):
    first = next(iter(configs.values()))
    deadline = time.monotonic() + timeout
    while True:
        try:
            inventory = {row['id']: row for row in workers.request(first['backend_url'].rstrip('/') + '/api/internal/inventory', first['worker_token'])}
            ready = all(inventory.get(config['server_ids'][0], {}).get('observedStatus') == 'AVAILABLE' for config in configs.values())
            if ready:
                print('운영 백엔드 장비 관측 상태: ' + ', '.join(configs) + ' = AVAILABLE', flush=True)
                return True
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if time.monotonic() >= deadline:
            print('SSH 복구 후 장비 정상 보고가 아직 확인되지 않았습니다. 운영워커_시작.cmd에서 상세 상태를 확인하세요.', flush=True)
            return False
        time.sleep(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--setup', action='store_true', help='관리자 암호로 전용 복구 키 최초 등록/재등록')
    parser.add_argument('--check', action='store_true', help='상태 확인만 수행; 등록 및 허용 IP 변경 없음')
    parser.add_argument('--node', choices=workers.NODES, action='append', help='지정한 노드만 점검/등록/복구')
    args = parser.parse_args()
    configs = workers.load_configs()
    if args.node:
        configs = {name: config for name, config in configs.items() if name in args.node}
    print('Server AllDay 운영 워커 연결·대여 상태 복구', flush=True)
    if not args.check:
        workers.ensure_started(configs)
    failures = []
    for name, config in configs.items():
        try:
            if args.check:
                verify_helper(name, config)
                registered = (RECOVERY / name / 'registration.json').is_file()
                print(name + ': 원클릭 복구 키 ' + ('등록됨' if registered else '최초 등록 필요'), flush=True)
                continue
            key = recovery_key(name)
            record = RECOVERY / name / 'registration.json'
            result = register(name, config, key) if args.setup or not record.is_file() else use_recovery(name, config, key)
            print(f"{name}: 장비가 확인한 접속 IP={result['sourceIp']} | " + ('허용 IP 추가 완료' if result['changed'] else '이미 허용된 주소'), flush=True)
            verify_helper(name, config)
            status(name, 'READY', sourceIp=result['sourceIp'])
        except (OSError, ValueError, RuntimeError, Problem, paramiko.SSHException) as error:
            failures.append(name)
            code = error.code if isinstance(error, Problem) else type(error).__name__
            status(name, 'FAILED', code=code)
            print(name + ': 실패 [' + code + '] ' + str(error), flush=True)
    if failures:
        print('복구 확인 필요: ' + ', '.join(failures), flush=True)
    reachable = {name: config for name, config in configs.items() if name not in failures}
    if not reachable:
        return 1
    try:
        reconcile_rentals(reachable, check=args.check)
    except (OSError, ValueError, RuntimeError, Problem, sqlite3.Error) as error:
        print('대여 상태 복구 보류: ' + str(error), flush=True)
        return 1
    if args.check:
        workers.show_status(configs)
        return 1 if failures else 0
    ready = wait_for_observations(reachable)
    return 0 if ready and not failures else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print('\n등록/복구를 중단했습니다. 기존 워커와 VM은 계속 동작합니다.')
        raise SystemExit(130)
