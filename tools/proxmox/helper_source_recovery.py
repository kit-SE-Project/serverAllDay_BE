#!/usr/bin/python3 -I
"""Restricted SSH recovery: add the authenticated peer to one existing helper key."""
import argparse
import base64
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import uuid

ACCOUNT = 'allday-recovery'
HOME = Path('/var/lib/server-allday/recovery-login')
HELPER_KEYS = Path('/var/lib/server-allday/helper-login/.ssh/authorized_keys')
CONFIG = Path('/etc/server-allday/source-recovery.json')
PROGRAM = Path('/usr/local/sbin/allday-recover-source')
SUDOERS = Path('/etc/sudoers.d/server-allday-source-recovery')
HELPER_COMMAND = '/usr/bin/sudo -n /usr/local/sbin/allday-node-helper'
RECOVERY_COMMAND = '/usr/bin/sudo -n /usr/local/sbin/allday-recover-source'
MAX_SOURCES = 8


def public_key(value):
    parts = value.strip().split()
    if len(parts) != 2 or parts[0] != 'ssh-ed25519':
        raise ValueError('Expected a plain Ed25519 public key without options.')
    decoded = base64.b64decode(parts[1], validate=True)
    prefix = b'\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20'
    if len(decoded) != len(prefix) + 32 or not decoded.startswith(prefix):
        raise ValueError('Invalid Ed25519 public key.')
    return parts[1]


def peer_source(connection):
    parts = connection.split()
    if len(parts) != 4:
        raise ValueError('SSH_CONNECTION is required; caller cannot supply an address.')
    source, destination = ipaddress.IPv4Address(parts[0]), ipaddress.IPv4Address(parts[2])
    if source == destination or source.is_loopback or source.is_multicast or source.is_unspecified:
        raise ValueError('Invalid manager source address.')
    if not all(port.isdecimal() and 1 <= int(port) <= 65535 for port in (parts[1], parts[3])):
        raise ValueError('Invalid SSH connection ports.')
    return str(source)


def updated_keys(text, expected_key, source):
    source = str(ipaddress.IPv4Address(source))
    key_pattern = re.compile(r'(?:^|\s)ssh-ed25519 ' + re.escape(expected_key) + r'(?:\s|$)')
    line_pattern = re.compile(r'from="(?P<sources>[^"]+)",restrict,command="' + re.escape(HELPER_COMMAND)
                              + r'" ssh-ed25519 ' + re.escape(expected_key) + r'(?: [^\r\n]*)?')
    lines = text.splitlines(keepends=True)
    targets = [i for i, line in enumerate(lines) if key_pattern.search(line)]
    if len(targets) != 1:
        raise ValueError('Expected exactly one registered helper key; no changes made.')
    index = targets[0]
    match = line_pattern.fullmatch(lines[index].rstrip('\r\n'))
    if not match:
        raise ValueError('Helper key restrictions changed; no changes made.')
    sources = match['sources'].split(',')
    if any(str(ipaddress.IPv4Address(item)) != item for item in sources):
        raise ValueError('Only explicit IPv4 source addresses are supported.')
    if source in sources:
        return text, False
    if len(sources) >= MAX_SOURCES:
        raise ValueError('Source limit reached; administrator review is required.')
    start, end = match.span('sources')
    lines[index] = lines[index][:start] + ','.join([*sources, source]) + lines[index][end:]
    return ''.join(lines), True


def safe_path(path):
    for item in [*reversed(path.parents), path]:
        if item.is_symlink():
            raise ValueError('Managed paths must not contain symlinks.')
        if item.exists():
            info = item.stat()
            if info.st_uid != 0 or info.st_mode & 0o022:
                raise ValueError('Managed paths must be root-owned and not writable by other users.')


def atomic_write(path, data, mode, backup=False):
    safe_path(path)
    if path.exists() and path.read_bytes() == data:
        return
    if backup and path.exists():
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
        shutil.copy2(path, path.with_name(path.name + '.bak-' + stamp))
    descriptor, temporary = tempfile.mkstemp(prefix='.allday-recovery-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            os.chmod(temporary, mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def recover():
    import fcntl
    if os.geteuid() != 0 or os.environ.get('SUDO_USER') != ACCOUNT:
        raise ValueError('Use the registered restricted recovery SSH account.')
    safe_path(CONFIG)
    config = json.loads(CONFIG.read_text(encoding='utf-8'))
    if config['nodeName'] != socket.gethostname().split('.')[0]:
        raise ValueError('Recovery registration belongs to another node.')
    source = peer_source(os.environ.get('SSH_CONNECTION', ''))
    lock_directory = Path('/run/server-allday-source-recovery')
    safe_path(lock_directory)
    lock_directory.mkdir(mode=0o700, exist_ok=True)
    lock = lock_directory / 'lock'
    safe_path(lock)
    descriptor = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'r+') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        safe_path(HELPER_KEYS)
        updated, changed = updated_keys(HELPER_KEYS.read_text(encoding='utf-8'), config['helperKey'], source)
        if changed:
            atomic_write(HELPER_KEYS, updated.encode(), stat.S_IMODE(HELPER_KEYS.stat().st_mode), backup=True)
    return {'ok': True, 'nodeName': config['nodeName'], 'sourceIp': source, 'changed': changed}


def install(request_path):
    import pwd
    if os.geteuid() != 0:
        raise ValueError('Initial registration requires root.')
    request = json.loads(request_path.read_text(encoding='utf-8'))
    node = socket.gethostname().split('.')[0]
    if node != request['nodeName'] or node not in ('pve01', 'pve06', 'pve07'):
        raise ValueError('Proxmox node identity does not match the requested node.')
    helper_key, recovery_key = public_key(request['helperPublicKey']), public_key(request['recoveryPublicKey'])
    if helper_key == recovery_key:
        raise ValueError('The recovery key must be separate from the worker key.')
    safe_path(HELPER_KEYS)
    updated_keys(HELPER_KEYS.read_text(encoding='utf-8'), helper_key,
                 peer_source(os.environ.get('SSH_CONNECTION', '')))
    for path in (HOME, HOME / '.ssh', CONFIG, PROGRAM, SUDOERS):
        safe_path(path)
    try:
        account = pwd.getpwnam(ACCOUNT)
        if not 0 < account.pw_uid < 1000 or account.pw_dir != str(HOME) or account.pw_shell != '/bin/sh':
            raise ValueError('An unrelated recovery account already exists.')
    except KeyError:
        subprocess.run(['/usr/sbin/useradd', '--system', '--home-dir', str(HOME), '--shell', '/bin/sh', ACCOUNT], check=True, capture_output=True)
    subprocess.run(['/usr/sbin/usermod', '--lock', ACCOUNT], check=True, capture_output=True)
    for directory in (HOME, HOME / '.ssh'):
        directory.mkdir(mode=0o755, parents=True, exist_ok=True)
        safe_path(directory)
        os.chmod(directory, 0o755)
    sudoers = (f'Defaults:{ACCOUNT} env_keep += "SSH_CONNECTION"\n'
               f'{ACCOUNT} ALL=(root) NOPASSWD: {PROGRAM} ""\n').encode()
    with tempfile.NamedTemporaryFile() as candidate:
        candidate.write(sudoers)
        candidate.flush()
        subprocess.run(['/usr/sbin/visudo', '-c', '-f', candidate.name], check=True, capture_output=True)
    atomic_write(CONFIG, (json.dumps({'nodeName': node, 'helperKey': helper_key}) + '\n').encode(), 0o600, backup=True)
    atomic_write(PROGRAM, Path(__file__).read_bytes(), 0o755, backup=True)
    atomic_write(SUDOERS, sudoers, 0o440, backup=True)
    auth = f'restrict,command="{RECOVERY_COMMAND}" ssh-ed25519 {recovery_key} allday-source-recovery\n'
    atomic_write(HOME / '.ssh/authorized_keys', auth.encode(), 0o644, backup=True)
    return {'ok': True, 'installed': True, 'nodeName': node}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--install', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.install) if args.install else recover()))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(json.dumps({'ok': False, 'code': 'SOURCE_RECOVERY_REFUSED', 'message': str(error)}))
        raise SystemExit(1)
