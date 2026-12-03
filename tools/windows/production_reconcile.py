"""Reconcile verified deleted VMs and stale STARTs through normal RETURN cleanup.

This is an operator command, not an administrator credential in the worker.
Neither VM absence nor an expired timestamp is treated as a completed return.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import getpass
import json
from pathlib import Path
import sqlite3
import sys
import time

import production_workers as workers
from production_admin import Client

sys.path.insert(0, str(workers.ROOT / 'windows-manager/server-allday-manager'))
from manager.common import HttpClient, Problem, digest, now
from manager.manual_delete_recovery import block_deleted_rental_access, inspect_deleted_rental
from manager.proxmox import PveClient
from manager.recovery import inspect_start_for_return
from manager.server import process_lock
from manager.store import Store


class ReadOnlyStore:
    def __init__(self, path):
        self.path = Path(path)

    def rows(self, sql, *args):
        with closing(sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(sql, args)]

    def row(self, sql, *args):
        rows = self.rows(sql, *args)
        return rows[0] if rows else None


@contextmanager
def stopped_worker(name, config):
    health = workers.health(config)
    if health.get('status') != 'UP' and health.get('status') != '응답 없음':
        raise RuntimeError('복구 대상 워커의 포트와 신원을 확인하세요.')
    stopped = False
    try:
        if health.get('status') == 'UP':
            HttpClient('http://127.0.0.1:' + str(config['port']), config['agent_token']).call('POST', '/v1/shutdown', {})
            stopped = True
        deadline = time.monotonic() + 12
        while True:
            lock = process_lock(config['state_path'])
            try:
                lock.__enter__()
                break
            except RuntimeError:
                if time.monotonic() >= deadline:
                    raise RuntimeError('워커가 종료되지 않아 상태 기록 복구를 보류했습니다.') from None
                time.sleep(0.25)
        try:
            yield
        finally:
            lock.__exit__(None, None, None)
    finally:
        if stopped:
            workers.ensure_started({name: config})


def backup(path):
    folder = Path(path).parent / 'recovery-backups'
    folder.mkdir(exist_ok=True)
    target = folder / ('before-operator-return-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.sqlite3')
    with target.open('xb'):
        pass
    target.chmod(0o600)
    source = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return target


def inspect(config, store, operation, client):
    payload = json.loads(operation['payload'])
    server, rental_id = payload['serverId'], payload['rentalId']
    if server not in config['server_ids']:
        raise Problem('RECOVERY_ASSIGNMENT_MISMATCH')
    rental = client.request('GET', f'/api/v1/rentals/{rental_id}')[2]
    if rental['serverId'] != server or rental['status'] != 'RETURNING' or rental['desiredRevision'] <= payload['desiredRevision']:
        raise Problem('RECOVERY_RETURN_INTENT_CHANGED')
    old = next((j for j in rental['jobs'] if j['id'] == payload['jobId']), None)
    if not old or old['type'] != 'START' or old['desiredRevision'] != payload['desiredRevision'] or old['status'] not in {'RUNNING', 'SUPERSEDED'}:
        raise Problem('RECOVERY_JOB_CHANGED')
    pending = next((j for j in rental['jobs'] if j['type'] == 'RETURN' and j['status'] == 'PENDING'
                    and j['desiredRevision'] == rental['desiredRevision']), None)
    if not pending:
        raise Problem('RECOVERY_RETURN_INTENT_CHANGED')
    locks = client.request('GET', f'/api/v1/admin/rentals/{rental_id}/resource-lock')[2]
    gpu = locks['gpuLease']
    if (gpu.get('ownerRentalId') != rental_id or gpu.get('ownerVmid') != payload['vmid'] or
            gpu.get('generation') != payload['gpuGeneration'] or len(locks['allocations']) != 1 or
            locks['allocations'][0]['vmid'] != payload['vmid'] or len(locks['ipLeases']) != 1 or
            locks['ipLeases'][0]['address'] != payload['ip']):
        raise Problem('RESOURCE_CONTEXT_MISMATCH')
    if store.row("SELECT id FROM operations WHERE server_id=? AND status IN ('PENDING','RUNNING')", server):
        raise Problem('RECOVERY_ACTIVE_EXECUTION')
    backend = HttpClient(config['backend_url'], config['worker_token'], ca=config.get('backend_ca_file'))
    evidence = inspect_start_for_return(store, config, operation['id'], payload['commandId'],
                                       pending['id'], backend, superseded=True)
    return payload, rental, old, evidence, backend


def reconcile_operation(config, store, operation, client):
    payload, rental, old, evidence, backend = inspect(config, store, operation, client)
    saved = backup(config['state_path'])
    reason = ('Operator recovery verified the Proxmox VM/disks, completed old START tasks, '
              'matching Helper ownership and blocked access. Supersede this START only; '
              'the existing RETURN must independently clean and verify all resources.')
    if old['status'] == 'RUNNING':
        result = client.request('POST', f'/api/v1/admin/jobs/{payload["jobId"]}/reconcile', {
            'expectedVersion': rental['version'], 'commandId': payload['commandId'], 'observedAt': now(),
            'terminalConfirmed': True, 'accessBlocked': True, 'operationId': operation['id'], 'reason': reason})[2]
        if result['status'] != 'SUPERSEDED' or result['resourcesReleased'] is not False:
            raise Problem('RECOVERY_BACKEND_RESULT_CHANGED')
    try:
        backend.query(f'/api/internal/jobs/{payload["jobId"]}/context',
                      workerId=config['worker_id'], commandId=payload['commandId'])
    except Problem as error:
        if error.code != 'WORKER_LEASE_INVALID' or error.status != 409:
            raise Problem('RECOVERY_OLD_LEASE_UNCONFIRMED') from None
    else:
        raise Problem('RECOVERY_OLD_LEASE_STILL_VALID')
    evidence['backendSuperseded'] = True
    result = Store(config['state_path']).resolve_incomplete_operation(
        operation['id'], operation['payload_hash'], evidence, getpass.getuser(), reason)
    folder = workers.PRODUCTION / 'rental-recovery'
    folder.mkdir(exist_ok=True)
    report = {'checkedAt': now(), 'workerId': config['worker_id'], 'backup': str(saved),
              'evidence': evidence, 'localResolution': result, 'returnCompleted': False}
    path = folder / (result['auditId'] + '.json')
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    path.chmod(0o600)
    return payload['rentalId'], evidence['returnJobId']


def wait_for_returns(client, rentals, timeout=90):
    waiting = set(rentals)
    deadline = time.monotonic() + timeout
    previous = {}
    while waiting:
        for rental_id in tuple(waiting):
            rental = client.request('GET', f'/api/v1/rentals/{rental_id}')[2]
            state = rental['status']
            if previous.get(rental_id) != state:
                print(f'대여 {rental_id}: {state}', flush=True)
                previous[rental_id] = state
            if state == 'RETURNED':
                locks = client.request('GET', f'/api/v1/admin/rentals/{rental_id}/resource-lock')[2]
                if locks['allocations'] or locks['ipLeases'] or locks['gpuLease'].get('ownerRentalId') == rental_id:
                    raise Problem('RECOVERY_RELEASE_UNCONFIRMED')
                waiting.remove(rental_id)
                print(f'대여 {rental_id}: 반납 검증 완료 · VMID/IP/자원 점유 해제 확인', flush=True)
            elif any(j['type'] == 'RETURN' and j['desiredRevision'] == rental['desiredRevision']
                     and j['status'] == 'FAILED' for j in rental['jobs']):
                raise Problem('RECOVERY_RETURN_FAILED')
        if waiting:
            if time.monotonic() >= deadline:
                raise RuntimeError('반납 완료를 아직 확인하지 못했습니다. 완료 처리하지 않았으며 워커는 계속 실행됩니다.')
            time.sleep(3)


def missing_targets(config):
    backend = HttpClient(config['backend_url'], config['worker_token'], ca=config.get('backend_ca_file'))
    targets = [target for target in backend.call('GET', '/api/internal/health-targets')
               if target['serverId'] in config['server_ids'] and target['status'] in {'ACTIVE', 'READY', 'RETAINED'}]
    if not targets:
        return []
    api = PveClient(config['proxmox'])
    listings = {}
    missing = []
    for target in targets:
        name = config['nodes'][str(target['serverId'])]['node_name']
        if name not in listings:
            listings[name] = api.call('GET', f'/nodes/{name}/qemu')
        if not any(int(vm['vmid']) == target['vmid'] for vm in listings[name]):
            missing.append(target)
        else:
            print(f'{name}: 대여 {target["rentalId"]} VM {target["vmid"]} 존재 · 대여 유지', flush=True)
    return missing


def reconcile_missing_vm(config, view, target, client, check=False):
    rental_id = target['rentalId']
    rental = client.request('GET', f'/api/v1/rentals/{rental_id}')[2]
    if rental['status'] in {'RETURNING', 'RETURNED'}:
        return rental_id if rental['status'] == 'RETURNING' else None
    locks = client.request('GET', f'/api/v1/admin/rentals/{rental_id}/resource-lock')[2]
    evidence = inspect_deleted_rental(view, config, target, rental, locks, allow_open=True)
    if check:
        print(f'대여 {rental_id}: VM 삭제 확인 · 예약 상태 {rental["status"]} 불일치 '
              '· 반납 절차로 복구 가능 (변경 없음)', flush=True)
        return None
    saved = backup(config['state_path'])
    key = 'operator-deleted-vm-' + digest({'rentalId': rental_id, 'version': rental['version'],
                                          'delete': evidence['manualDeleteUpid']})[:40]
    reason = ('Proxmox VM deletion was independently verified through qmdestroy, absent VM/disks, '
              'matching Helper and backend ownership. Synchronize this deleted rental through '
              'normal RETURN cleanup even when its original rental period has not ended.')
    body = {'expectedVersion': rental['version'], 'reason': reason}
    folder = workers.PRODUCTION / 'rental-recovery'
    folder.mkdir(exist_ok=True)
    report = {'checkedAt': now(), 'backup': str(saved), 'evidence': evidence,
              'idempotencyKey': key, 'request': body, 'returnCompleted': False}
    path = folder / (key + '.json')
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    path.chmod(0o600)
    if not evidence['accessBlocked']:
        report['accessClosure'] = block_deleted_rental_access(config, evidence)
        evidence = inspect_deleted_rental(view, config, target, rental, locks)
        report['evidence'] = evidence
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if evidence['accessBlocked'] is not True:
        raise Problem('RECOVERY_ACCESS_BLOCK_UNCONFIRMED')
    result = client.request('POST', f'/api/v1/admin/rentals/{rental_id}/force-return', body,
                            headers={'Idempotency-Key': key})[2]
    if result['status'] != 'RETURNING':
        raise Problem('RECOVERY_BACKEND_RESULT_CHANGED')
    print(f'대여 {rental_id}: 실제 VM 삭제 확인 · 예약 상태를 반납 중으로 전환 · 남은 자원 정리 시작', flush=True)
    return rental_id


def stage_pending_return(config, view, rental_id):
    """Record an authoritative pending RETURN, without claiming or executing it.

After creating a new RETURN while the worker is paused, its local queue may not
exist yet. Staging it lets the same command inspect a stale START immediately.
"""
    backend = HttpClient(config['backend_url'], config['worker_token'], ca=config.get('backend_ca_file'))
    pending = [job for job in backend.call('GET', '/api/internal/jobs')
               if job['serverId'] in config['server_ids'] and job['rentalId'] == rental_id
               and job['type'] == 'RETURN' and job['status'] == 'PENDING']
    if len(pending) != 1:
        raise Problem('RECOVERY_RETURN_INTENT_CHANGED')
    job = pending[0]
    if view.row('SELECT * FROM jobs WHERE job_id=?', job['id']) is None:
        Store(config['state_path']).job(job['id'], job['commandId'], 'DEFERRED', job)


def reconcile_rentals(configs, check=False):
    client = None
    recovered = set()
    for name, config in configs.items():
        view = ReadOnlyStore(config['state_path'])
        missing = missing_targets(config)
        unresolved = view.rows("SELECT * FROM operations WHERE status='UNKNOWN'")
        candidates = [op for op in unresolved if op['reason'] == 'STALE_REVISION'
                      and json.loads(op['payload']).get('type') == 'START']
        print(f'{name}: 미확정 작업 {len(unresolved)}건 · 만료/반납 START 복구 대상 {len(candidates)}건', flush=True)
        if not candidates and not missing:
            continue
        if client is None:
            client = Client(config['backend_url'])
            client.login()
        if check:
            for target in missing:
                reconcile_missing_vm(config, view, target, client, check=True)
            for operation in candidates:
                payload, _, _, evidence, _ = inspect(config, view, operation, client)
                print(f'{name}: 대여 {payload["rentalId"]} · VM {payload["vmid"]} '
                      f'{"삭제됨" if evidence["vmAbsent"] else evidence["vmState"]} · 복구 검증 통과 (변경 없음)', flush=True)
            continue
        with stopped_worker(name, config):
            view = ReadOnlyStore(config['state_path'])
            for target in missing:
                rental_id = reconcile_missing_vm(config, view, target, client)
                if rental_id is not None:
                    recovered.add(rental_id)
                    if candidates:
                        stage_pending_return(config, view, rental_id)
            for operation in candidates:
                current = view.row('SELECT * FROM operations WHERE id=?', operation['id'])
                if current['status'] != 'UNKNOWN':
                    continue
                rental_id, return_job = reconcile_operation(config, view, current, client)
                recovered.add(rental_id)
                print(f'{name}: 이전 START 정리 완료 · 기존 반납 작업 {return_job} 재개', flush=True)
    if recovered:
        wait_for_returns(client, recovered)
    return recovered
