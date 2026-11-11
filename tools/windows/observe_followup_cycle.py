"""Observe the one console-policy reservation; never control a VM or alter a job."""
import argparse
import ctypes
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

import main as stack
import operator_monitor as monitor

OUT = stack.ROOT / 'docs/evidence/followup-check-2026-11-05'
LOCAL = stack.LOCAL / 'followup-check-2026-11-05'
STATE = OUT / 'observation.json'
def now(): return datetime.now(timezone.utc)
def instant(value): return datetime.fromisoformat(value.replace('Z', '+00:00'))
def load(path, default=None): return json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else default


def audit(identifier):
    return json.loads(stack.sql(f'''SELECT jsonb_build_object(
      'events',(SELECT coalesce(jsonb_agg(jsonb_build_object('at',created_at,'reason',reason_code,
        'source',source,'actorId',actor_id,'after',after_status) ORDER BY id),'[]') FROM rental_event WHERE rental_id={identifier} AND reason_code<>'CREDENTIAL_REVEALED'),
      'liveVmids',(SELECT count(*) FROM vmid_allocation WHERE rental_id={identifier} AND released_at IS NULL),
      'liveIps',(SELECT count(*) FROM ip_lease WHERE rental_id={identifier} AND released_at IS NULL),
      'liveCredentials',(SELECT count(*) FROM vm_credential WHERE rental_id={identifier} AND status IN ('ACTIVE','PENDING')));'''))


def watch():
    plan = load(OUT / 'reservation.json'); stack.require(plan and plan.get('registered'), 'No registered console test')
    identifier = int(plan['rentalId']); deadline = instant(plan['requestedEnd']) + timedelta(minutes=3)
    stack.require(now() < deadline, 'Test observation deadline passed')
    accounts = load(stack.LOCAL / 'operator-accounts.json'); pair = stack.login(accounts['student2'])
    state = load(STATE, {'rentalId': identifier, 'startedAt': now().isoformat(), 'timeline': [], 'sshChecks': [], 'errors': [], 'passed': False})
    stack.require(state['rentalId'] == identifier, 'Observation belongs to another reservation')
    sys.path.insert(0, str(stack.MANAGER))
    from manager.proxmox import PveClient
    pve = PveClient(load(stack.CONFIG)['proxmox'])
    stack.save(LOCAL / 'observer.json', {'pid': __import__('os').getpid(), 'startedAt': now().isoformat(), 'rentalId': identifier})
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    console_child = None
    try:
        while now() < deadline:
            try:
                token = pair['accessToken']
                detail = stack.api(f'/api/v1/rentals/{identifier}', token)
                connection = stack.api(f'/api/v1/rentals/{identifier}/connection', token)
                helper = monitor.helper()
                tasks = pve.call('GET', '/nodes/pve01/tasks?source=active&limit=1000')
                if detail['status'] == 'READY' and console_child is None:
                    vmid = detail['vm']['vmid']
                    config = pve.call('GET', f'/nodes/pve01/qemu/{vmid}/config')
                    stack.require(f"rental={identifier}" in config.get('description',''), 'Unexpected VM ownership')
                    display = config.get('vga', 'std (default)')
                    state['display'] = {'vmid': vmid, 'vga': display, 'spiceConfigured': display.startswith('qxl'), 'at': now().isoformat()}
                    stack.save(OUT / 'display-capability.json', state['display'])
                    with (LOCAL / 'vnc-holder.log').open('ab') as log:
                        console_child = subprocess.Popen([str(stack.ROOT/'.local/windows-dev/tools/node/node.exe'), str(stack.ROOT/'tools/windows/hold_guest_vnc.cjs'), '--execute', f'--vmid={vmid}'], stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
                console = load(LOCAL / 'vnc-status.json', {})
                sampled = now()
                held = (console.get('rentalId') == identifier and console.get('connected') is True
                        and (sampled-instant(console['lastCheckedAt'])).total_seconds() < 15
                        and any(t.get('upid') == console.get('upid') and t.get('type') == 'vncproxy' for t in tasks))
                point = {'at': sampled.isoformat(), 'status': detail['status'], 'connectionAvailable': connection.get('available'),
                         'connectionReason': connection.get('reason'), 'vncHeld': held, 'helper': helper,
                         'jobs': [{k: j.get(k) for k in ['id', 'type', 'status', 'reasonCode']} for j in detail['jobs']]}
                state['timeline'].append(point); state['lastCheckedAt'] = sampled.isoformat()
                if held and sampled < instant(plan['requestedStart']): state['vncConnectedBeforeStart'] = True
                if detail['status'] == 'ACTIVE' and sampled < instant(plan['requestedEnd']):
                    stack.require(held and console.get('viewOnly'), 'Actual guest VNC was not observed active and view-only')
                stack.require(detail['memberId'] == plan['memberId'] and detail['serverId'] == 57, 'Wrong test owner')
                stack.require(instant(detail['contractStart']) == instant(plan['requestedStart']) and instant(detail['contractEnd']) == instant(plan['requestedEnd']), 'Contract time changed')
                stack.require(not any(j['status'] == 'FAILED' for j in detail['jobs']), 'A test job failed')
                if sampled < instant(plan['requestedStart']):
                    stack.require(not connection.get('available'), 'Access opened before start')
                    if detail['status'] == 'READY': state['readyBeforeStart'] = True
                if detail['status'] == 'ACTIVE' and sampled < instant(plan['requestedEnd']):
                    stack.require(connection.get('available'), 'ACTIVE VM connection unavailable')
                    state.setdefault('activeObservedAt', sampled.isoformat())
                    phase = 'initial' if not state['sshChecks'] else 'after-60s' if len(state['sshChecks']) == 1 and (sampled-instant(state['sshChecks'][0]['checkedAt'])).total_seconds() >= 60 else None
                    if phase:
                        folder = OUT / ('ssh-' + phase)
                        completed = subprocess.run([str(stack.PYTHON), '-B', str(stack.ROOT/'tools/windows/check_rental_ssh.py'), '--rental-id', str(identifier), '--account-key', 'student2', '--output-directory', str(folder)], capture_output=True, timeout=40, creationflags=subprocess.CREATE_NO_WINDOW)
                        stack.require(completed.returncode == 0, 'Real SSH check failed')
                        state['sshChecks'].append({'phase': phase, **load(folder / f'{identifier}-ssh.json')})
                if sampled >= instant(plan['requestedEnd']): stack.require(not connection.get('available'), 'Expired connection remains available')
                if detail['status'] == 'RETURNED':
                    stack.require(all(j['status'] == 'SUCCEEDED' for j in detail['jobs']), 'Not every scheduled job completed successfully')
                    state['returnVerifications'] = stack.api(f'/api/v1/rentals/{identifier}/return-verifications', token)
                    verification = state['returnVerifications'][0]
                    stack.require(verification['result'] == 'PASS' and len(verification['items']) == 5 and all(i['passed'] for i in verification['items']), 'Physical cleanup verification failed')
                    evidence = audit(identifier); state['databaseAudit'] = evidence
                    expiry = [e for e in evidence['events'] if e['reason'] == 'CONTRACT_EXPIRED']
                    stack.require(expiry and all(e['source'] == 'WORKER' and e['actorId'] is None and instant(e['at']) >= instant(plan['requestedEnd']) for e in expiry), 'No automatic contract expiry')
                    stack.require(not any(e['reason'] in {'ADMIN_START_NOW','ADMIN_PREPARE_NOW','ADMIN_FORCE_RETURN','USER_RETURN','USER_CANCEL'} for e in evidence['events']), 'Manual intervention changed test')
                    stack.require(all(evidence[k] == 0 for k in ['liveVmids','liveIps','liveCredentials']), 'Test retains live allocation')
                    state['passed'] = bool(state.get('readyBeforeStart') and state.get('vncConnectedBeforeStart') and state.get('activeObservedAt') and len(state['sshChecks']) >= 2 and not state['errors'])
                    state.update(monitorStatus='COMPLETED', finishedAt=now().isoformat(), vmControlCommandsPerformed=False)
                    state['consoleAtReturn'] = console
                    stack.save(STATE, state); break
            except Exception as error:
                state['errors'].append({'at': now().isoformat(), 'kind': type(error).__name__, 'message': str(error)[:180]})
            stack.save(STATE, state)
            time.sleep(10)
        else:
            state.update(monitorStatus='DEADLINE_REACHED', passed=False); stack.save(STATE, state)
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        (LOCAL / 'stop-vnc').write_text('Guest console observer finished.\n', encoding='utf-8')
        stack.api('/logoutProc', pair['accessToken'], {'refreshToken': pair['refreshToken']})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--watch', action='store_true')
    if parser.parse_args().watch:
        import msvcrt
        LOCAL.mkdir(parents=True, exist_ok=True)
        with (LOCAL / 'observer.lock').open('a+b') as lock:
            lock.seek(0); lock.write(b'0'); lock.flush(); lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            watch()
    else:
        state = load(STATE, {})
        print(json.dumps({k: state.get(k) for k in ['rentalId','monitorStatus','lastCheckedAt','passed','sshChecks','errors']}, ensure_ascii=False, indent=2))
