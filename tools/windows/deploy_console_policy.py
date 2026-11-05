"""Pinned root SSH deployment of the approved console-only Helper exception."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

import paramiko

import main as stack
import operator_monitor as monitor


def connect():
    cfg = json.loads((stack.LOCAL / 'pve-root.private.json').read_text(encoding='utf-8-sig'))
    helper = json.loads(stack.CONFIG.read_text(encoding='utf-8-sig'))['nodes']['57']['helper']
    stack.require(cfg.get('host') == helper['host'] and cfg.get('username') == 'root', 'Expected C root SSH identity')
    stack.require(cfg.get('password') or cfg.get('key_file'), 'Fill password or key_file in private pve-root.private.json')
    client = paramiko.SSHClient()
    client.load_host_keys(helper['known_hosts_file'])
    try:
        client.connect(cfg['host'], port=cfg.get('port', 22), username='root',
                       password=cfg.get('password') or None, key_filename=cfg.get('key_file') or None,
                       look_for_keys=False, allow_agent=False, timeout=8, auth_timeout=8)
    except Exception:
        client.close()
        raise
    return client


def execute(client, apply=False):
    source = stack.ROOT / 'tools/proxmox/apply-console-task-policy.py'
    stdin, stdout, stderr = client.exec_command('python3 -' + (' --apply' if apply else ''), timeout=45)
    stdin.write(source.read_text(encoding='utf-8'))
    stdin.flush()
    stdin.channel.shutdown_write()
    output = stdout.read().decode('utf-8')
    error = stderr.read().decode('utf-8')
    code = stdout.channel.recv_exit_status()
    if code:
        # Only the reviewed updater is run; it never reads or prints SSH secrets.
        raise RuntimeError('C preflight/apply refused: ' + (error or output)[-450:])
    return json.loads(output)


def idle(snapshot):
    stack.require(snapshot.get('database', {}).get('ok') is True, 'Backend DB status unavailable')
    stack.require(not any(r['status'] in {'ACTIVE', 'READY', 'PROVISIONING', 'RETURNING'}
                          for r in snapshot['database'].get('rentals', [])), 'A live rental must complete normal return first')
    stack.require(not any(o['status'] in {'PENDING', 'RUNNING'} for o in snapshot['local'].get('operations', [])),
                  'An Agent operation is still running')
    h = snapshot.get('helper', {})
    stack.require(h.get('ok') is True and h.get('ownerRentalId') is None
                  and h.get('accessEnabled') is False and h.get('needsRecovery') is False
                  and h.get('pendingCleanup') == [], 'C ownership/access/cleanup is not clear')


def run(apply=False, probe=False):
    with connect() as client:
        if probe:
            _, stdout, stderr = client.exec_command('id -u', timeout=8)
            stack.require(stdout.read().strip() == b'0' and stdout.channel.recv_exit_status() == 0, 'SSH identity is not root')
            return {'rootSshVerified': True, 'hostKeyPinned': True, 'changesPerformed': False}
        with stack.lock():
            idle(monitor.collect())
            preflight = execute(client)
            if not apply:
                return preflight
            stack.backup()
            running = stack.owned('manager')
            try:
                if running:
                    stack.request('http://127.0.0.1:19090/v1/shutdown', body={}, method='POST',
                                  headers={'Authorization': 'Bearer ' + stack.settings()['agent_token'], 'Content-Type': 'application/json'})
                    deadline = time.monotonic() + 25
                    while stack.owned('manager') and time.monotonic() < deadline:
                        time.sleep(.2)
                    stack.require(not stack.owned('manager'), 'Manager has not stopped; C was not changed')
                proof = execute(client, True)
            finally:
                if running and not stack.owned('manager'):
                    monitor.restart_manager()
            fresh = monitor.helper()
            stack.require(fresh.get('taskPolicy') == 'CONSOLE_ONLY_EXEMPT_V1', 'Restricted Helper did not confirm the new policy')
            proof.update(checkedAt=datetime.now(timezone.utc).isoformat(), restrictedHelperVerified=True, helper=fresh)
            stack.save(stack.ROOT / 'docs/evidence/policy-update-2026-11-04/console-exception-deployed.json', proof)
            return proof


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--apply', action='store_true')
    group.add_argument('--probe', action='store_true')
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.apply, args.probe), ensure_ascii=False, indent=2))
    except Exception as error:
        print(type(error).__name__ + ': ' + str(error), file=sys.stderr)
        sys.exit(1)
