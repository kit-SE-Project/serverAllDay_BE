#!/usr/bin/env python3
"""Run as root on C: narrowly update task fencing, without bootstrap or VM writes."""
import argparse
import ast
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid

ROOT = Path('/opt/server-allday/node-helper')
POLICY = 'CONSOLE_ONLY_EXEMPT_V1'
CONSOLES = {'vncshell', 'vncproxy', 'spiceproxy'}
MODULE = '''"""Only known interactive console tasks are exempt from VM-operation fencing."""

TASK_POLICY = "CONSOLE_ONLY_EXEMPT_V1"
CONSOLE_TASK_TYPES = frozenset({"vncshell", "vncproxy", "spiceproxy"})


def blocking_tasks(tasks):
    # Missing and new task types remain blocking. A shell can still run a real
    # mutation; that mutation's separate PVE task must pass this same check.
    return [task for task in tasks if not isinstance(task, dict)
            or task.get("type") not in CONSOLE_TASK_TYPES]
'''


def patched(source):
    if 'from .task_policy import TASK_POLICY, blocking_tasks' in source:
        return source
    changes = [
        ('from .store import OperationStore', 'from .store import OperationStore\nfrom .task_policy import TASK_POLICY, blocking_tasks', 1),
        ('if self.host.tasks():', 'if blocking_tasks(self.host.tasks()):', 2),
        ('if op == "READ_STATUS":\n            ingress = self.host.ingress()',
         'if op == "READ_STATUS":\n            ingress = self.host.ingress()\n            tasks = self.host.tasks()\n            blockers = blocking_tasks(tasks)', 1),
        ('"activeTaskCount": len(self.host.tasks())}',
         '"activeTaskCount": len(tasks), "blockingTaskCount": len(blockers),\n                    "observationalTaskCount": len(tasks) - len(blockers), "taskPolicy": TASK_POLICY}', 1),
        ('check("TASKS", lambda: [x["upid"] for x in self.host.tasks()])',
         'check("TASKS", lambda: [x["upid"] for x in blocking_tasks(self.host.tasks())])', 1),
    ]
    for before, after, count in changes:
        if source.count(before) != count:
            raise RuntimeError('Installed source differs: review required before applying task policy')
        source = source.replace(before, after)
    ast.parse(source)
    return source


def atomic(path, data):
    if path.is_symlink():
        raise RuntimeError('Refusing symlink target')
    fd, temporary = tempfile.mkstemp(prefix='.console-policy-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), 0o644)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if os.name != 'posix' or os.geteuid() != 0:
        raise SystemExit('Run this script as root on the Proxmox C node')
    sys.path.insert(0, str(ROOT))
    from node_helper.config import Config
    from node_helper.host import SystemHost
    from node_helper.service import NodeHelper
    config = Config.load('/etc/server-allday/node-helper/config.json')
    host = SystemHost(config)
    helper = NodeHelper(config, host)
    service = ROOT / 'node_helper/service.py'
    module = ROOT / 'node_helper/task_policy.py'
    original = service.read_bytes()
    replacement = patched(original.decode('utf-8').replace('\r\n', '\n')).encode('utf-8')
    backup = None
    try:
        with helper.store.locked():
            state = helper.store.state()
            ingress = host.ingress()
            if (state['owner'] is not None or state['active'] or state['needsRecovery'] or state['pendingCleanup']
                    or ingress['target'] is not None or ingress['leaseValid']):
                raise RuntimeError('A rental/access/recovery is present; leave its state unchanged')
            if any(t.get('type') not in CONSOLES for t in host.tasks()):
                raise RuntimeError('A VM-changing or unknown PVE task is active')
            if any(config.vm_id_min <= vm['vmid'] <= config.vm_id_max for vm in host.vms()):
                raise RuntimeError('Rental VM still exists; complete normal cleanup first')
            if not args.apply:
                print(json.dumps({'ready': True, 'apply': False, 'taskPolicy': POLICY}))
                return
            backup = Path('/var/backups/server-allday') / ('console-policy-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'))
            backup.mkdir(parents=True, mode=0o700)
            shutil.copy2(service, backup / 'service.py')
            if module.exists(): shutil.copy2(module, backup / 'task_policy.py')
            with sqlite3.connect(backup / 'operations.sqlite3') as target:
                helper.store.db.backup(target)
            atomic(module, MODULE.encode('utf-8'))
            atomic(service, replacement)
    finally:
        helper.close()
    request = {'schemaVersion': 1, 'commandId': 'console-policy-check-' + str(uuid.uuid4()),
               'serverId': config.server_id, 'operation': 'READ_STATUS', 'payload': {}}
    try:
        result = subprocess.run(['/usr/local/sbin/allday-node-helper'], input=json.dumps(request),
                                capture_output=True, text=True, timeout=30, check=True)
        reply = json.loads(result.stdout)
        status = reply['result']
        if not reply['ok'] or status.get('taskPolicy') != POLICY or status['blockingTaskCount'] != 0:
            raise RuntimeError('New Helper did not confirm console-only fencing')
    except Exception:
        atomic(service, original)
        if (backup / 'task_policy.py').exists(): atomic(module, (backup / 'task_policy.py').read_bytes())
        else: module.unlink(missing_ok=True)
        raise
    proof = {'applied': True, 'taskPolicy': POLICY, 'backup': str(backup), 'vmMutationsPerformed': False,
             **{k: status.get(k) for k in ['generation', 'ownerRentalId', 'accessEnabled', 'activeTaskCount', 'blockingTaskCount', 'observationalTaskCount']}}
    (backup / 'result.json').write_text(json.dumps(proof, indent=2), encoding='utf-8')
    print(json.dumps(proof, indent=2))


if __name__ == '__main__':
    main()
