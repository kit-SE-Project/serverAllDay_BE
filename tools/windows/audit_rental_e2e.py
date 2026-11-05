"""Read-only cross-check of the four real browser rental tests and physical cleanup."""
from datetime import datetime, timezone
from urllib.error import HTTPError
import json
import sqlite3
import sys
import uuid
import main as stack

sys.path.insert(0, str(stack.MANAGER))
from manager.proxmox import PveClient
from manager.helper_client import HelperTransport

OUT = stack.ROOT / 'docs/evidence/reservation-e2e-2026-11-03'


def run():
    cases = []
    for kind, account in [('scheduled', 'root'), ('scheduled', 'student'),
                          ('immediate', 'root'), ('immediate', 'student')]:
        proof = json.loads((OUT / f'{kind}-{account}-after-fix.json').read_text(encoding='utf-8'))
        stack.require(proof.get('passed') is True, f'Incomplete browser case: {kind}-{account}')
        stack.require(type(proof['rentalId']) is int and proof['rentalId'] >= 1000000, 'Invalid test rental')
        cases.append(proof)
    ids = ','.join(str(p['rentalId']) for p in cases)
    # Only public status/timing fields are selected; credentials and tokens are excluded.
    rows = json.loads(stack.sql(f"""SELECT jsonb_agg(to_jsonb(q) ORDER BY q.id) FROM (
      SELECT r.id,r.member_id,r.status,r.contract_start,r.contract_end,
        (SELECT coalesce(jsonb_agg(jsonb_build_object('step',e.reason_code,'at',e.created_at,
          'actorId',e.actor_id,'source',e.source) ORDER BY e.id),'[]'::jsonb)
          FROM rental_event e WHERE e.rental_id=r.id AND
          e.reason_code IN ('ADMIN_PREPARE_NOW','ADMIN_START_NOW')) AS admin_events,
        (SELECT jsonb_agg(jsonb_build_object('type',j.type,'status',j.status,'reason',j.reason_code)
          ORDER BY j.id) FROM job j WHERE j.rental_id=r.id) AS jobs,
        (SELECT count(*) FROM vmid_allocation a WHERE a.rental_id=r.id AND a.released_at IS NULL) AS live_vmids,
        (SELECT count(*) FROM ip_lease a WHERE a.rental_id=r.id AND a.released_at IS NULL) AS live_ips,
        (SELECT count(*) FROM vm_credential c WHERE c.rental_id=r.id AND c.status IN ('ACTIVE','PENDING')) AS live_credentials,
        (SELECT count(*) FROM rental_slot s WHERE s.rental_id=r.id AND s.state<>'CANCELLED') AS live_slots
      FROM rental r WHERE r.id IN ({ids})
    ) q;"""))
    stack.require(len(rows) == 4, 'Missing database evidence')
    by_id = {r['id']: r for r in rows}
    accounts = json.loads((stack.LOCAL / 'operator-accounts.json').read_text(encoding='utf-8'))
    for proof in cases:
        row = by_id[proof['rentalId']]
        stack.require(row['member_id'] == proof['memberId'], 'Reservation ownership changed')
        stack.require(row['status'] == 'RETURNED', 'Test rental was not returned')
        stack.require(not any(row[k] for k in ['live_vmids', 'live_ips', 'live_credentials', 'live_slots']),
                      'Returned rental retains a live allocation')
        stack.require(not any(j['status'] in ['PENDING', 'RUNNING', 'FAILED'] for j in row['jobs']),
                      'Fresh test has an unfinished or failed backend job')
        original = datetime.fromisoformat(proof['requestedStart'].replace('Z', '+00:00'))
        actual = datetime.fromisoformat(row['contract_start'])
        end = datetime.fromisoformat(proof['requestedEnd'].replace('Z', '+00:00'))
        stack.require(datetime.fromisoformat(row['contract_end']) == end, 'End time was changed')
        steps = {e['step'] for e in row['admin_events']}
        if proof['kind'] == 'scheduled':
            stack.require(actual == original and not steps, 'Scheduled rental used an admin override')
        else:
            stack.require(actual < original and steps == {'ADMIN_PREPARE_NOW', 'ADMIN_START_NOW'},
                          'Immediate rental lacks the expected audit events')
            stack.require(all(e['actorId'] == accounts['root']['memberId'] for e in row['admin_events']),
                          'Immediate rental was not activated by the intended admin')

    # Use an already RETURNED rental, so even an authorization regression cannot
    # start a VM. The student must be rejected before any lifecycle processing.
    student_case = next(p for p in cases if p['account'] == 'student')
    pair = stack.login(accounts['student'])
    denied = []
    try:
        for action in ['prepare-now', 'start-now']:
            endpoint = f'/api/v1/admin/rentals/{student_case["rentalId"]}/{action}'
            try:
                stack.api(endpoint, pair['accessToken'], {'serverId': 57, 'memberId': student_case['memberId'],
                          'expectedVersion': 0, 'reason': 'Verify student privilege denial on returned test rental'})
            except HTTPError as error:
                stack.require(error.code == 403, 'Student control did not return 403')
                denied.append({'action': action, 'status': error.code})
            else:
                raise RuntimeError('Student admin control unexpectedly accepted')
    finally:
        stack.api('/logoutProc', pair['accessToken'], {'refreshToken': pair['refreshToken']})

    cfg = json.loads(stack.CONFIG.read_text(encoding='utf-8-sig'))
    database = stack.LOCAL / 'manager/state.sqlite3'
    with sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True) as db:
        in_flight = db.execute("SELECT count(*) FROM operations WHERE status IN ('PENDING','RUNNING','UNKNOWN')").fetchone()[0]
        test_jobs = db.execute(f"SELECT job_id,stage FROM jobs WHERE json_extract(payload,'$.rentalId') IN ({ids})").fetchall()
    stack.require(in_flight == 0, 'Manager has an unresolved operation')
    stack.require(test_jobs and all(stage == 'DONE' for _, stage in test_jobs), 'Manager result not fully reported')
    api = PveClient(cfg['proxmox'])
    physical = []
    for server in cfg['server_ids']:
        node = cfg['nodes'][str(server)]
        prefix = '/nodes/' + node['node_name']
        vms = api.call('GET', prefix + '/qemu')
        test_vmids = {p['vm']['vmid'] for p in cases}
        stack.require(not any(int(v['vmid']) in test_vmids for v in vms), 'A test VM still exists')
        stack.require(any(int(v['vmid']) == 100 and v.get('template') == 1 for v in vms), 'Base template is missing')
        active = api.call('GET', prefix + '/tasks', {'source': 'active', 'limit': 1000})
        response = HelperTransport(node['helper'])({'schemaVersion': 1, 'commandId': 'e2e-audit-' + str(uuid.uuid4()),
            'serverId': server, 'operation': 'READ_STATUS', 'payload': {}})
        stack.require(response.get('ok') is True, 'Helper status failed')
        helper = response['result']
        stack.require(helper.get('ownerRentalId') is None and helper.get('accessEnabled') is False
                      and helper.get('needsRecovery') is False and helper.get('pendingCleanup') == []
                      and helper.get('activeTaskCount') == 0 and not active, 'Helper is not clean')
        physical.append({'serverId': server, 'remainingVmids': sorted(int(v['vmid']) for v in vms),
                         'activeTaskCount': len(active), 'ownerRentalId': helper['ownerRentalId'],
                         'accessEnabled': helper['accessEnabled'], 'needsRecovery': helper['needsRecovery'],
                         'pendingCleanup': helper['pendingCleanup']})
    result = {'checkedAt': datetime.now(timezone.utc).isoformat(), 'readOnly': True,
              'rentals': rows, 'managerInFlightOperations': in_flight,
              'managerJobsFullyReported': True, 'studentAdminControlsDenied': denied,
              'physical': physical, 'passed': True}
    stack.save(OUT / 'independent-audit.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    run()
