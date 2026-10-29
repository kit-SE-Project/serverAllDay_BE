#!/usr/bin/env python3
"""Prepare physical rental-computer API requests. No network or database writes."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
IDENTITY = ('categoryId', 'displayName', 'nodeName', 'cpuModel', 'memoryGb', 'gpuModel')
CONFIGURATION = ('vmSubnet', 'ipPoolStart', 'ipPoolEnd', 'vmidStart', 'vmidEnd',
                 'gpuEnabled', 'gpuMappingRef', 'publicSshHost', 'publicSshPort')
TEMPLATE = ('templateVmid', 'imageHash', 'driverVersion')
EXTRA = ('vmGateway', 'nodeIp', 'nodeIngressPort', 'uplinkBridge', 'vmBridge', 'vmInterface',
         'nameservers', 'blockedNetworks', 'storageIds', 'snippetStorage', 'snippetDirectory', 'conntrackZones')


def draft():
    result = {name: None for name in (*IDENTITY, *CONFIGURATION, *TEMPLATE, *EXTRA)}
    result['excludedIps'] = []
    result['nodeIp'] = '192.168.64.20'  # User-provided address; confirm on the equipment.
    return result


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def number(value, name, low=1, high=999999999):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{name}: {low}~{high} 정수가 필요합니다.')


def text(value, name, maximum=200):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f'{name}: 실제 값을 입력하세요.')


def validate(config, identity_only=False):
    if not isinstance(config, dict) or set(config) - set(draft()):
        raise ValueError('설정은 이 도구의 init으로 만든 항목만 사용합니다. 토큰·키는 넣지 마세요.')
    required = IDENTITY if identity_only else (*IDENTITY, *CONFIGURATION, *TEMPLATE, *EXTRA)
    required = tuple(name for name in required if name != 'gpuMappingRef' or config.get('gpuEnabled', True) is not False)
    missing = [name for name in required if (name != 'gpuEnabled' and config.get(name) is None) or config.get(name) == '' or config.get(name) == []]
    if missing:
        raise ValueError('미입력: ' + ', '.join(missing))
    for key in IDENTITY:
        if key in ('categoryId', 'memoryGb'):
            number(config[key], key, high=2147483647)
        else:
            text(config[key], key, 100 if key in ('displayName', 'nodeName') else 200)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', config['nodeName']):
        raise ValueError('nodeName: Helper가 지원하는 실제 Proxmox 노드명(영문·숫자·_·-, 최대 32자)을 입력하세요.')
    if identity_only:
        return config
    subnet = ipaddress.IPv4Network(config['vmSubnet'], strict=True)
    if not any(subnet.subnet_of(ipaddress.IPv4Network(value)) for value in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('VM subnet은 RFC1918 사설 IPv4 대역이어야 합니다.')
    first, last, gateway = (ipaddress.IPv4Address(config[k]) for k in ('ipPoolStart', 'ipPoolEnd', 'vmGateway'))
    if subnet.prefixlen > 30 or any(ip not in subnet or ip in (subnet.network_address, subnet.broadcast_address) for ip in (first, last, gateway)):
        raise ValueError('IP pool과 gateway는 VM 대역의 사용 가능한 호스트 주소여야 합니다.')
    if int(last) < int(first) or int(last) - int(first) > 4095 or int(first) <= int(gateway) <= int(last):
        raise ValueError('IP pool: 정방향 최대 4096개, gateway 제외가 필요합니다.')
    for name in ('vmidStart', 'vmidEnd', 'templateVmid'):
        number(config[name], name, 100)
    if not 0 <= config['vmidEnd'] - config['vmidStart'] <= 100000:
        raise ValueError('VMID pool은 정방향 최대 100001개입니다.')
    if config['vmidStart'] <= config['templateVmid'] <= config['vmidEnd']:
        raise ValueError('템플릿 VMID는 학생 VMID 범위 밖이어야 합니다.')
    if type(config.get('gpuEnabled', True)) is not bool:
        raise ValueError('gpuEnabled는 true 또는 false여야 합니다.')
    if not config.get('gpuEnabled', True) and config.get('gpuMappingRef') is not None:
        raise ValueError('GPU 미사용 시 gpuMappingRef는 JSON null이어야 합니다.')
    for address in config.get('excludedIps', []):
        excluded = ipaddress.IPv4Address(address)
        if int(first) <= int(excluded) <= int(last):
            raise ValueError('IP pool에 제외 주소가 포함되어 있습니다: ' + address)
    for name in ('publicSshHost', 'imageHash', 'driverVersion', 'uplinkBridge', 'vmBridge', 'vmInterface', 'snippetStorage', 'snippetDirectory'):
        text(config[name], name, 253 if name == 'publicSshHost' else 200)
    if config.get('gpuEnabled', True) and (not isinstance(config.get('gpuMappingRef'), str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', config['gpuMappingRef'])):
        raise ValueError('gpuMappingRef: 관리 드라이버가 지원하는 mapping 이름 형식을 확인하세요.')
    if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', config['publicSshHost']):
        raise ValueError('publicSshHost는 학생 SSH 호스트명/IP입니다. https:// 또는 포트를 붙이지 마세요.')
    for name in ('publicSshPort', 'nodeIngressPort'):
        number(config[name], name, 1024 if name == 'nodeIngressPort' else 1, 65535)
    if config['nodeIngressPort'] == 22:
        raise ValueError('학생 진입 포트와 Proxmox 관리 SSH 22를 분리하세요.')
    node = ipaddress.IPv4Address(config['nodeIp'])
    if node in subnet or config['uplinkBridge'] == config['vmBridge']:
        raise ValueError('관리망/VM망과 두 브리지는 분리되어야 합니다.')
    for name in ('nameservers', 'blockedNetworks', 'storageIds', 'conntrackZones'):
        if not isinstance(config[name], list) or not config[name]:
            raise ValueError(f'{name}: 실제 목록이 필요합니다.')
    if len(config['nameservers']) > 4 or len(config['storageIds']) > 16 or len(config['conntrackZones']) > 16:
        raise ValueError('Helper 허용 목록 크기(DNS 4, 저장소/zone 각 16)를 초과했습니다.')
    for name in ('uplinkBridge', 'vmBridge', 'vmInterface', 'snippetStorage'):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', config[name]):
            raise ValueError(f'{name}: Helper가 지원하는 실제 이름을 입력하세요.')
    for address in config['nameservers']:
        ipaddress.IPv4Address(address)
    blocked = [ipaddress.IPv4Network(value, strict=True) for value in config['blockedNetworks']]
    if not any(node in network for network in blocked) or any(subnet.overlaps(network) for network in blocked):
        raise ValueError('관리 IP를 차단 대역에 포함하고 VM망과 차단 대역은 겹치지 않게 하세요.')
    for storage in config['storageIds']:
        if not isinstance(storage, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', storage):
            raise ValueError('storageIds: 실제 저장소 ID를 입력하세요.')
    if config['snippetStorage'] not in config['storageIds'] or not config['snippetDirectory'].startswith('/') or '..' in Path(config['snippetDirectory']).parts:
        raise ValueError('snippet 저장소는 검사 목록에 포함하고 절대 디렉터리를 사용하세요.')
    snippet = Path(config['snippetDirectory'])
    state = Path('/var/lib/server-allday/node-helper')
    if snippet.name != 'snippets' or snippet == state or state in snippet.parents or snippet in state.parents:
        raise ValueError('snippet 경로는 snippets 디렉터리이며 Helper 영속 상태와 겹치지 않아야 합니다.')
    for zone in config['conntrackZones']:
        number(zone, 'conntrackZone', 0, 65535)
    return config


def prepare(config, server_id, version):
    validate(config)
    number(server_id, 'serverId')
    number(version, 'expectedVersion', 0)
    reason = '대여 컴퓨터 연동 준비 — 장비 담당자가 확인한 설정'
    helper = {'mode': 'system', 'serverId': server_id,
              **{k: config[k] for k in EXTRA if k != 'vmGateway'},
              'nodeName': config['nodeName'], 'vmSubnet': config['vmSubnet'], 'vmGateway': config['vmGateway'],
              'vmIdMin': config['vmidStart'], 'vmIdMax': config['vmidEnd'],
              'stateDirectory': '/var/lib/server-allday/node-helper', 'commandTimeoutSeconds': 15, 'lockTimeoutSeconds': 20}
    configuration = {'expectedVersion': version, **{k: config.get(k, True if k == 'gpuEnabled' else None) for k in CONFIGURATION}, 'reason': reason}
    template = {'expectedVersion': version + 1, **{k: config[k] for k in TEMPLATE}, 'reason': reason}
    return {
        '01-register.body.json': {k: config[k] for k in IDENTITY},
        '02-configuration.body.json': configuration,
        '03-template.body.json': template,
        'helper.node.json': helper,
        'manager.node.fragment.json': {'server_ids': [server_id], 'nodes': {str(server_id): {
            'node_name': config['nodeName'], 'gpu_enabled': config.get('gpuEnabled', True), 'gpu_mapping': config['gpuMappingRef'],
            'vm_bridge': config['vmBridge'],
            'gateway': config['vmGateway'], 'public_ssh_port': config['publicSshPort']}}},
        'plan.json': {'schemaVersion': 1, 'backendHosting': 'Existing Mac backend + ngrok; no relocation',
                      'serverId': server_id, 'startingVersion': version, 'databaseWritesPerformed': False,
                      'activateAutomatically': False, 'requiresLatestVersionBeforeEachMutation': True,
                      'sshKeyStatus': 'User reports completed by Eom Taewon on 2026-10-23',
                      'requests': [
                          {'method': 'PATCH', 'path': f'/api/v1/admin/servers/{server_id}/configuration', 'bodyFile': '02-configuration.body.json'},
                          {'method': 'POST', 'path': f'/api/v1/admin/servers/{server_id}/templates', 'bodyFile': '03-template.body.json', 'idempotencyKeyRequired': True}],
                      'notes': ['이 도구는 파일만 생성하며 서버 등록·설정 요청을 보내지 않습니다.',
                                '01-register는 최초 서버 생성용입니다. 이미 생성한 서버에 반복 호출하지 마세요.',
                                '03-template의 version은 02 직후 다른 변경이 없을 때 값입니다. 최신 GET /api/v1/admin/servers로 대조하세요.',
                                'manager fragment는 기존 config에 병합할 값입니다. 전체 config를 덮어쓰거나 PROXMOX로 자동 전환하지 않습니다.',
                                '새 Node Helper 어댑터 연결 및 실장비 시험은 별도입니다.']}}


def main():
    parser = argparse.ArgumentParser(description='대여 컴퓨터 연동 설정 준비. 백엔드 배포·DB 변경 없음.')
    parser.add_argument('command', choices=['init', 'check', 'prepare'])
    parser.add_argument('--config', type=Path, default=ROOT / '.local/rental-node.json')
    parser.add_argument('--identity-only', action='store_true')
    parser.add_argument('--server-id', type=int)
    parser.add_argument('--version', type=int)
    parser.add_argument('--output', type=Path, default=ROOT / '.local/rental-node-handoff')
    args = parser.parse_args()
    if args.command == 'init':
        write_new(args.config, draft())
        print('입력 파일 생성:', args.config)
        return
    config = json.loads(args.config.read_text(encoding='utf-8'))
    validate(config, args.identity_only if args.command == 'check' else False)
    if args.command == 'check':
        print('입력 형식 검사 통과. 장비 상태·연결 확인 및 DB 등록은 실행하지 않았습니다.')
        return
    if args.server_id is None or args.version is None:
        raise ValueError('실제 등록 응답의 --server-id와 최신 --version이 필요합니다.')
    if args.output.exists():
        raise FileExistsError('출력 폴더가 이미 있습니다. 새 폴더를 지정해 기존 결과를 보존하세요.')
    files = prepare(config, args.server_id, args.version)
    args.output.mkdir(parents=True, mode=0o700)
    for name, body in files.items():
        write_new(args.output / name, body)
    print('연동 요청·설정 파일 6개 생성:', args.output)
    print('DB 등록·서버 배포·실모드 전환은 실행하지 않았습니다.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
