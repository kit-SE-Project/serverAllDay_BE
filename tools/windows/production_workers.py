"""Start the existing production supervisor and show worker health/logs in a console."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
PRODUCTION = ROOT / '.local/windows-production'
NODES = ('pve01', 'pve06', 'pve07')
LEGACY_LOCAL = ROOT / 'windows-manager/server-allday-manager/.local'
CONFIG_FILES = {'pve01': LEGACY_LOCAL / 'config.prod.json',
                'pve06': PRODUCTION / 'pve06.json', 'pve07': PRODUCTION / 'pve07.json'}


def load_configs():
    configs = {}
    for name in NODES:
        config = json.loads(CONFIG_FILES[name].read_text(encoding='utf-8-sig'))
        if config.get('mode') != 'PROXMOX' or config.get('bind') != '127.0.0.1':
            raise ValueError(name + ': 운영용 로컬 PROXMOX 설정을 확인하세요.')
        if not config.get('server_ids') or not config.get('backend_url', '').startswith('https://'):
            raise ValueError(name + ': 운영 백엔드와 담당 장비 설정을 확인하세요.')
        if len(config['server_ids']) != 1 or config.get('nodes', {}).get(str(config['server_ids'][0]), {}).get('node_name') != name:
            raise ValueError(name + ': 담당 장비와 Proxmox 노드 이름이 일치하지 않습니다.')
        configs[name] = config
    if len({c['backend_url'] for c in configs.values()}) != 1 or len({c['server_ids'][0] for c in configs.values()}) != len(configs):
        raise ValueError('운영 백엔드 주소 또는 중복된 장비 번호를 확인하세요.')
    return configs


def request(url, token=None):
    headers = {'User-Agent': 'ServerAllday-Manager/0.1'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=3) as response:
        return json.load(response)


def health(config):
    try:
        result = request('http://127.0.0.1:' + str(config['port']) + '/health')
        if result.get('workerId') != config['worker_id'] or result.get('mode') != 'PROXMOX':
            return {'status': '다른 프로그램이 포트를 사용 중', 'backend': '-'}
        return result
    except (OSError, ValueError):
        return {'status': '응답 없음', 'backend': '-'}


def show_status(configs):
    first = next(iter(configs.values()))
    inventory, inventory_error = {}, None
    try:
        inventory = {item['id']: item for item in request(first['backend_url'].rstrip('/') + '/api/internal/inventory', first['worker_token'])}
    except urllib.error.HTTPError as error:
        inventory_error = 'HTTP ' + str(error.code)
    except (OSError, ValueError, TypeError, KeyError):
        inventory_error = '조회 실패'
    print('\n[' + datetime.now().strftime('%H:%M:%S') + '] 운영 워커 상태', flush=True)
    for name, config in configs.items():
        current = health(config)
        observed = ', '.join(str(inventory.get(server, {}).get('observedStatus', '확인 불가')) for server in config['server_ids'])
        print(f"  {name}: 워커={current['status']} | 백엔드={current.get('backend', '-')} | 장비 관측={observed}", flush=True)
    if inventory_error:
        print('  운영 장비 상태: ' + inventory_error, flush=True)


def show_logs(offsets):
    for name in NODES:
        record = PRODUCTION / (name + '.process.json')
        if not record.exists() and name != 'pve01':
            continue
        try:
            paths = (json.loads(record.read_text(encoding='utf-8-sig')) if record.exists() else
                     {kind: str(LEGACY_LOCAL / ('manager-prod.' + kind + '.log')) for kind in ('stdout', 'stderr')})
            for kind in ('stdout', 'stderr'):
                path = Path(paths[kind]).resolve()
                allowed = path.is_relative_to(PRODUCTION.resolve()) or (name == 'pve01' and path.is_relative_to(LEGACY_LOCAL.resolve()))
                if not allowed or not path.is_file():
                    continue
                previous = offsets.get(path)
                size = path.stat().st_size
                start = max(0, size - 16384) if previous is None else (previous if previous <= size else 0)
                with path.open('rb') as stream:
                    stream.seek(start)
                    raw = stream.read(65536)
                    offsets[path] = stream.tell()
                lines = raw.decode('utf-8', errors='replace').splitlines()
                for line in (lines[-8:] if previous is None else lines):
                    if line.strip():
                        label = '저장 로그' if previous is None else '새 로그'
                        print(f'  [{name} {label} {kind}] {line}', flush=True)
        except (OSError, ValueError, KeyError):
            print('  [' + name + '] 로그 파일을 확인할 수 없습니다.', flush=True)


def ensure_started(configs):
    if any(health(config).get('status') != 'UP' for config in configs.values()):
        supervisor = PRODUCTION / 'run-workers.ps1'
        if not supervisor.is_file():
            raise RuntimeError('운영 자동 실행기 .local/windows-production/run-workers.ps1이 없습니다.')
        subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden',
                          '-ExecutionPolicy', 'Bypass', '-File', str(supervisor)],
                         cwd=PRODUCTION, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        print('운영 자동 실행기에 시작을 요청했습니다. 상태가 UP이 되는지 확인하세요.', flush=True)
    else:
        print('실행 중인 운영 워커를 재사용합니다.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true', help='시작하지 않고 현재 상태만 확인')
    args = parser.parse_args()
    configs = load_configs()
    print('Server AllDay 운영 워커 ' + ' / '.join(NODES), flush=True)
    print('백엔드: ' + next(iter(configs.values()))['backend_url'], flush=True)
    if not args.once:
        ensure_started(configs)
    print('이 창은 상태와 로그를 표시합니다. 창을 닫거나 Ctrl+C를 눌러도 워커는 계속 동작합니다.', flush=True)
    offsets = {}
    while True:
        show_status(configs)
        show_logs(offsets)
        if args.once:
            return
        time.sleep(15)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\n상태 창을 종료합니다. 운영 워커는 계속 실행됩니다.')
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        print('[오류] ' + str(error), flush=True)
        raise SystemExit(1)
