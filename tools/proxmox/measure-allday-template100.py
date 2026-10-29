#!/usr/bin/env python3
"""Measure the stopped VM100 template; never boots or cleans a guest."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

VERSION = 'ALLDAY_TEMPLATE100_MEASURE_V2'
MANIFEST = Path('/root/allday-template100-manifest.json')
VOLUME = 'local-lvm:base-100-disk-0'
DEVICE = '/dev/pve/base-100-disk-0'


def parse_lv_report(text):
    """Validate identity, read-only permission, health and activation consistently."""
    data = json.loads(text)
    rows = [row for group in data.get('report', []) for row in group.get('lv', [])]
    assert len(rows) == 1, 'Expected exactly one LV report'
    row = rows[0]
    assert row.get('vg_name', '').strip() == 'pve' and row.get('lv_name', '').strip() == 'base-100-disk-0', 'Wrong LV identity'
    attr = row.get('lv_attr', '').strip()
    assert len(attr) == 10 and attr[0] == 'V' and attr[1] == 'r', 'Expected a read-only thin base volume'
    assert attr[4] in ('-', 'a') and attr[8] == '-', 'LV is in an unexpected or unhealthy state'
    assert attr[9] in ('-', 'k'), 'Unexpected activation-skip flag'
    marker = row.get('lv_active')
    assert isinstance(marker, str), 'Missing LV activation report'
    marker = marker.strip()
    if marker in ('', 'inactive', '0'):
        active = False
    elif marker in ('active', '1'):
        active = True
    else:
        raise AssertionError('Unknown LV activation value')
    assert active == (attr[4] == 'a'), 'LV activation fields disagree'
    return active, attr[9] == 'k'


def lv_state():
    return parse_lv_report(command('lvs', '--reportformat', 'json', '-o',
                                   'vg_name,lv_name,lv_attr,lv_active', DEVICE))


def activate_base(skip):
    args = ['lvchange', '-ay']
    if skip:
        # Ignore the template activation-skip flag only for this invocation.
        # Never clear the flag or change the base disk's read-only permissions.
        args.append('--ignoreactivationskip')
    args.append(DEVICE)
    command(*args)


def command(*args, timeout=120):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f'Host command failed: {args[0]}; exit={result.returncode}')
    return result.stdout.strip()


def validate_config(cfg, status):
    assert status == 'status: stopped', 'VM 100 must stay stopped'
    assert cfg.get('template') == '1' and not cfg.get('lock'), 'Template conversion not complete'
    assert cfg.get('scsi0', '').split(',')[0] == VOLUME, 'Unexpected OS disk'
    assert cfg.get('ciuser') == 'student' and cfg.get('onboot') == '0'
    assert 'cloudinit' in cfg.get('ide2', '') and 'bridge=vmbr1' in cfg.get('net0', '')
    assert not any(k in cfg for k in ['cipassword', 'sshkeys', 'cicustom']), 'Inherited authorization remains'
    assert not any(re.fullmatch(r'hostpci\d+', k) for k in cfg), 'Unexpected PCI assignment'
    assert not [k for k in cfg if re.fullmatch(r'(scsi|ide|sata|virtio)\d+', k) and k not in ['scsi0', 'ide2']]


def checked_config():
    cfg = dict(line.split(': ', 1) for line in command('qm', 'config', '100').splitlines() if ': ' in line)
    validate_config(cfg, command('qm', 'status', '100'))
    return cfg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version=VERSION)
    parser.parse_args()
    assert os.name == 'posix' and os.geteuid() == 0 and Path('/etc/pve/local').resolve().name == 'pve01', 'Run as root on pve01'
    assert not MANIFEST.exists() and not MANIFEST.is_symlink(), 'Manifest already exists; inspect it instead of overwriting'
    checked_config()
    assert command('pvesm', 'path', VOLUME) == DEVICE, 'Unexpected storage path'
    backup = Path('/var/lib/vz/dump/vzdump-qemu-100-2026_10_27-19_10_28.vma.zst')
    assert backup.is_file(), 'Known recovery backup not found'
    active, skip = lv_state()
    activated_here = not active
    try:
        if activated_here:
            activate_base(skip)
        assert lv_state() == (True, skip), 'Template LV did not activate as expected'
        for _ in range(20):
            if Path(DEVICE).exists():
                break
            time.sleep(0.25)
        assert stat.S_ISBLK(os.stat(DEVICE).st_mode), 'OS disk is not a block device'
        assert command('blockdev', '--getro', DEVICE) == '1', 'Base disk is not read-only; do not alter its permissions automatically'
        print('Hashing stopped read-only OS disk (32 GiB). VM 100 will NOT be booted. Please wait...', flush=True)
        digest = command('sha256sum', DEVICE, timeout=1800).split()[0]
        assert re.fullmatch(r'[0-9a-f]{64}', digest)
        size = int(command('blockdev', '--getsize64', DEVICE))
        checked_config()
    finally:
        if activated_here:
            # Query first: do not issue repeated deactivation on a failed activation.
            if lv_state()[0]:
                command('lvchange', '-an', DEVICE)
            assert lv_state() == (False, skip), 'Could not restore original inactive/skip state'
    value = {'serverId': 57, 'nodeName': 'pve01', 'templateVmid': 100, 'imageHash': digest,
        'imageHashMethod': 'SHA-256 of the entire stopped raw OS disk', 'volumeId': VOLUME,
        'diskBytes': size, 'driverVersion': 'NOT_APPLICABLE', 'gpuEnabled': False,
        'vmInterface': 'ens18', 'backup': str(backup), 'measurementToolVersion': VERSION,
        'measuredAt': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'lifecycleTested': False}
    fd = os.open(MANIFEST, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as output:
        output.write(json.dumps(value, indent=2) + '\n')
    print(json.dumps(value, indent=2))
    print('HASH_MANIFEST_READY: /root/allday-template100-manifest.json')
    print('Backend registration and real clone/SSH/return tests are still pending.')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('STOP: ' + str(exc), file=sys.stderr)
        sys.exit(1)
