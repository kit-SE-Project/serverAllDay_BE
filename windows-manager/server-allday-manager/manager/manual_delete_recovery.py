"""Read-only proof that a still-open rental's VM was actually destroyed.

A stopped VM, a network error, an incomplete task, or absence from one API
listing is never sufficient to end a rental. Cleanup remains a normal RETURN.
"""
from datetime import datetime
import json
from urllib.parse import quote
import uuid

from .common import now, Problem
from .helper_client import HelperTransport
from .proxmox import PveClient
from .pve_tasks import blocking_tasks, blocking_task_count


def require(value, code):
    if not value:
        raise Problem(code)


def inspect_deleted_rental(store, config, target, rental, locks, api=None, transport=None, allow_open=False):
    server, rental_id, vmid = target['serverId'], target['rentalId'], target['vmid']
    require(server in config['server_ids'] and config['mode'] == 'PROXMOX'
            and config.get('gateway_protocol') == 'NODE_HELPER_V02', 'RECOVERY_ASSIGNMENT_MISMATCH')
    require(rental['id'] == rental_id and rental['serverId'] == server
            and rental['status'] in {'ACTIVE', 'READY', 'RETAINED'}
            and rental['desiredRevision'] == target['desiredRevision']
            and rental.get('vm', {}).get('vmid') == vmid, 'RECOVERY_RENTAL_CHANGED')
    require(locks['rentalId'] == rental_id and locks['serverId'] == server, 'RESOURCE_CONTEXT_MISMATCH')
    gpu = locks['gpuLease']
    owned_gpu = gpu.get('ownerRentalId') == rental_id and gpu.get('ownerVmid') == vmid and gpu.get('state') == 'HELD'
    retained_free = (rental['status'] == 'RETAINED' and gpu.get('state') == 'FREE'
                     and gpu.get('ownerRentalId') is None and gpu.get('ownerVmid') is None)
    require((owned_gpu or retained_free) and gpu.get('generation') == target['gpuGeneration'],
            'RECOVERY_RESOURCE_OWNER_CHANGED')
    allocations, ips = locks['allocations'], locks['ipLeases']
    require(len(allocations) == 1 and allocations[0]['vmid'] == vmid
            and allocations[0]['serverId'] == server and allocations[0]['rentalId'] == rental_id
            and len(ips) == 1 and ips[0]['serverId'] == server and ips[0]['rentalId'] == rental_id
            and ips[0]['address'] == rental['vm']['ip'], 'RESOURCE_CONTEXT_MISMATCH')
    require(not store.row("SELECT id FROM operations WHERE server_id=? AND status IN ('PENDING','RUNNING')", server),
            'RECOVERY_ACTIVE_EXECUTION')
    for operation in store.rows("SELECT payload,reason FROM operations WHERE server_id=? AND status='UNKNOWN'", server):
        payload = json.loads(operation['payload'])
        require(payload.get('rentalId') == rental_id and payload.get('type') == 'START'
                and operation['reason'] == 'STALE_REVISION', 'RECOVERY_UNSUPPORTED_EXECUTION')

    prepared = []
    for operation in store.rows("SELECT * FROM operations WHERE server_id=? AND status='SUCCEEDED' ORDER BY created_at", server):
        payload = json.loads(operation['payload'])
        if (payload.get('type') == 'PREPARE' and payload.get('rentalId') == rental_id
                and payload.get('vmid') == vmid and payload.get('ip') == ips[0]['address']):
            prepared.append(operation)
    require(bool(prepared), 'RECOVERY_PREPARATION_UNCONFIRMED')
    preparation = prepared[-1]
    manifest = json.loads(preparation['result'])['manifest']
    volumes = manifest.get('volumeIds', [])
    snippets = manifest.get('snippetIds', [])
    require(bool(volumes) and all(isinstance(v, str) and f'vm-{vmid}-' in v for v in volumes),
            'RECOVERY_MANIFEST_MISMATCH')
    expected_snippets = {f'allday-r{rental_id}-{kind}.yaml' for kind in ('user', 'network', 'meta')}
    require(len(snippets) == 3 and {v.rsplit('/', 1)[-1] for v in snippets} == expected_snippets,
            'RECOVERY_SNIPPETS_UNCONFIRMED')
    workflow = store.row('SELECT * FROM helper_workflows WHERE server_id=? ORDER BY control_revision DESC LIMIT 1', server)
    require(workflow is not None and workflow['rental_id'] == rental_id, 'RECOVERY_HELPER_OWNER_CHANGED')

    node = config['nodes'][str(server)]
    name = node['node_name']
    api = api or PveClient(config['proxmox'])
    transport = transport or HelperTransport(node['helper'])
    require(not blocking_tasks(api.call('GET', f'/nodes/{name}/tasks?source=active&limit=1000')),
            'RECOVERY_ACTIVE_TASKS')
    require(not any(int(vm['vmid']) == vmid for vm in api.call('GET', f'/nodes/{name}/qemu')),
            'RECOVERY_VM_STILL_PRESENT')
    history = api.call('GET', f'/nodes/{name}/tasks?source=all&vmid={vmid}&limit=1000')
    require(isinstance(history, list) and len(history) < 1000, 'RECOVERY_TASK_HISTORY_INCOMPLETE')
    since = datetime.fromisoformat(preparation['created_at']).timestamp()
    deletes = [task for task in history if task.get('type') == 'qmdestroy' and str(task.get('id')) == str(vmid)
               and task.get('starttime', 0) >= since and task.get('status') == 'OK']
    require(bool(deletes), 'RECOVERY_DELETE_UNCONFIRMED')
    deleted = max(deletes, key=lambda task: task['starttime'])
    result = api.call('GET', f'/nodes/{name}/tasks/{quote(deleted["upid"], safe="")}/status')
    require(result.get('status') == 'stopped' and result.get('exitstatus') == 'OK'
            and result.get('type') == 'qmdestroy' and str(result.get('id')) == str(vmid),
            'RECOVERY_DELETE_UNCONFIRMED')
    storages = api.call('GET', f'/nodes/{name}/storage')
    require(isinstance(storages, list) and bool(storages) and all(s.get('active') == 1 for s in storages),
            'RECOVERY_STORAGE_UNCONFIRMED')
    require({v.split(':', 1)[0] for v in volumes}.issubset({s['storage'] for s in storages}),
            'RECOVERY_STORAGE_UNCONFIRMED')
    for storage in storages:
        content = api.call('GET', f'/nodes/{name}/storage/{quote(storage["storage"], safe="")}/content')
        require(not any(str(volume.get('vmid')) == str(vmid) or f'vm-{vmid}-' in volume.get('volid', '')
                        or volume.get('volid') in volumes for volume in content), 'RECOVERY_VOLUMES_STILL_PRESENT')

    def helper_read(kind, payload):
        request = {'schemaVersion': 1, 'commandId': 'deleted-rental-check-' + uuid.uuid4().hex,
                   'serverId': server, 'operation': kind, 'payload': payload}
        reply = transport(request)
        require(reply.get('schemaVersion') == 1 and reply.get('ok') is True and reply.get('mode') == 'system'
                and all(reply.get(k) == request[k] for k in ('commandId', 'serverId', 'operation')),
                'RECOVERY_HELPER_UNCONFIRMED')
        return reply['result']

    helper = helper_read('READ_STATUS', {})
    require(helper.get('ownerRentalId') == rental_id and helper.get('generation') == workflow['current_generation']
            and helper.get('controlRevision') == workflow['control_revision'], 'RECOVERY_HELPER_OWNER_CHANGED')
    ingress = helper.get('ingress', {})
    require(helper.get('needsRecovery') is False and helper.get('pendingCleanup') == []
            and blocking_task_count(helper) == 0, 'RECOVERY_ACCESS_BLOCK_UNCONFIRMED')
    closed = (helper.get('accessEnabled') is False and ingress.get('target') is None
              and ingress.get('mappingCount') == 0 and ingress.get('leaseValid') is False)
    require(closed or allow_open, 'RECOVERY_ACCESS_BLOCK_UNCONFIRMED')
    require(isinstance(helper.get('vms'), list)
            and not any(int(vm['vmid']) == vmid for vm in helper['vms']), 'RECOVERY_VM_STILL_PRESENT')
    verification = helper_read('VERIFY_CLEANUP', {'rentalId': rental_id})
    checks = {item.get('kind'): item for item in verification.get('checks', [])}
    require(verification.get('rentalId') == rental_id and verification.get('result') in {'PASS', 'FAIL'}
            and all(checks.get(k, {}).get('status') == 'PASS'
                    for k in (('VM', 'TASKS', 'INGRESS', 'CONNECTIONS', 'LOCAL_STATE') if closed else ('VM', 'TASKS', 'LOCAL_STATE'))),
            'RECOVERY_PHYSICAL_STATE_UNCONFIRMED')
    require(checks['VM'].get('remaining') == [], 'RECOVERY_VM_STILL_PRESENT')
    for storage in {v.split(':', 1)[0] for v in volumes}:
        check = checks.get('VOLUMES:' + storage, {})
        require(check.get('status') == 'PASS' and check.get('remaining') == [], 'RECOVERY_VOLUMES_STILL_PRESENT')
    snippet_check = checks.get('SNIPPETS', {})
    require((snippet_check.get('status') == 'PASS' and snippet_check.get('remaining') == []) or
            (snippet_check.get('status') == 'FAIL' and set(snippet_check.get('remaining', [])) == expected_snippets),
            'RECOVERY_SNIPPETS_UNCONFIRMED')
    require(not blocking_tasks(api.call('GET', f'/nodes/{name}/tasks?source=active&limit=1000'))
            and not any(int(vm['vmid']) == vmid for vm in api.call('GET', f'/nodes/{name}/qemu')),
            'RECOVERY_PHYSICAL_STATE_CHANGED')
    return {'checkedAt': now(), 'rentalId': rental_id, 'serverId': server, 'vmid': vmid,
            'desiredRevision': rental['desiredRevision'], 'rentalStatus': rental['status'],
            'vmAbsent': True, 'volumesAbsent': True, 'manualDeleteUpid': deleted['upid'],
            'helperOwnerMatches': True, 'helperGeneration': helper['generation'],
            'helperControlRevision': helper['controlRevision'], 'accessBlocked': closed,
            'noBlockingTasks': True, 'volumeIds': volumes, 'snippetIds': snippets,
            'allocationId': allocations[0]['id'], 'ipLeaseId': ips[0]['id'],
            'resourcesReleased': False, 'returnCompleted': False}


def block_deleted_rental_access(config, evidence, transport=None):
    """Close only the positively identified deleted rental's old ingress."""
    require(evidence.get('vmAbsent') is True and evidence.get('volumesAbsent') is True
            and evidence.get('helperOwnerMatches') is True, 'RECOVERY_EVIDENCE_INCOMPLETE')
    server = evidence['serverId']
    transport = transport or HelperTransport(config['nodes'][str(server)]['helper'])
    def call(kind, payload, guarded=False):
        request = {'schemaVersion': 1, 'commandId': 'deleted-rental-close-' + uuid.uuid4().hex,
                   'serverId': server, 'operation': kind, 'payload': payload}
        if guarded:
            request.update(generation=evidence['helperGeneration'], controlRevision=evidence['helperControlRevision'])
        reply = transport(request)
        require(reply.get('ok') is True and reply.get('mode') == 'system'
                and all(reply.get(k) == request[k] for k in ('commandId', 'serverId', 'operation')),
                'RECOVERY_HELPER_UNCONFIRMED')
        return reply['result']
    state = call('READ_STATUS', {})
    require(state.get('ownerRentalId') == evidence['rentalId']
            and state.get('generation') == evidence['helperGeneration']
            and state.get('controlRevision') == evidence['helperControlRevision'], 'RECOVERY_HELPER_OWNER_CHANGED')
    result = call('DISABLE_INGRESS', {}, guarded=True)
    require(result.get('enabled') is False and result.get('oldConnectionsCleared') is True,
            'RECOVERY_ACCESS_BLOCK_UNCONFIRMED')
    return result
