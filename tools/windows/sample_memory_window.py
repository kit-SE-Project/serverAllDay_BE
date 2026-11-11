"""Finite read-only memory sampling of the currently owned MAIN frontend."""
import argparse
import ctypes
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import urllib.request
import main as stack
from memory_status import collect_memory, memory_issues


def run(minutes, output):
    output.mkdir(parents=True, exist_ok=True)
    path = output / 'memory-window.json'
    stack.require(not path.exists(), 'Preserve the existing sampling window')
    state = {'startedAt': datetime.now(timezone.utc).isoformat(), 'plannedMinutes': minutes, 'samples': [], 'errors': []}
    deadline = time.monotonic() + minutes * 60
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        while True:
            at = datetime.now(timezone.utc).isoformat()
            try:
                record = stack.records().get('frontend', {})
                stack.require(stack.owned('frontend'), 'MAIN frontend process ownership changed')
                memory = collect_memory(record['pid'])
                with urllib.request.urlopen('http://127.0.0.1:3000/', timeout=3) as response:
                    http = response.status
                    mode = response.headers.get('X-AllDay-Frontend')
                state['samples'].append({'at': at, 'process': record, 'memory': memory, 'issues': memory_issues(memory), 'http': http, 'mode': mode})
            except Exception as error:
                state['errors'].append({'at': at, 'kind': type(error).__name__})
            state['lastCheckedAt'] = at
            stack.save(path, state)
            if time.monotonic() >= deadline:
                break
            time.sleep(min(15, max(0, deadline - time.monotonic())))
        state['finishedAt'] = datetime.now(timezone.utc).isoformat()
        records = {(s['process']['pid'], s['process']['created']) for s in state['samples']}
        values = [s['memory'].get('frontend', {}).get('privateBytes') for s in state['samples']]
        state['summary'] = {'processIdentities': len(records), 'samples': len(values), 'minPrivateBytes': min(v for v in values if v is not None), 'maxPrivateBytes': max(v for v in values if v is not None), 'firstPrivateBytes': values[0], 'lastPrivateBytes': values[-1], 'allHttp200': all(s['http'] == 200 for s in state['samples']), 'warningSamples': sum(bool(s['issues']) for s in state['samples']), 'readErrors': len(state['errors'])}
        stack.save(path, state)
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=int, default=30)
    parser.add_argument('--output-directory', type=Path, required=True)
    args = parser.parse_args()
    stack.require(1 <= args.minutes <= 120, 'Use a finite 1–120 minute window')
    run(args.minutes, args.output_directory)
