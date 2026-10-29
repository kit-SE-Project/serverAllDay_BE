#!/usr/bin/env python3
"""Read-only comparison of the installed Helper's expected and actual nft table."""
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    if not hasattr(os, 'geteuid') or os.geteuid() != 0 or not Path('/etc/pve').is_dir():
        raise SystemExit('Run on the Proxmox host as root.')
    sys.path.insert(0, '/opt/server-allday/node-helper')
    from node_helper.config import Config
    from node_helper.rules import base_objects, normal, inspect_rules, FAMILY, TABLE
    from node_helper.errors import HelperError

    cfg = Config.load('/etc/server-allday/node-helper/config.json')
    version = subprocess.run(['/usr/sbin/nft', '--version'], capture_output=True,
                             text=True, check=True, timeout=10).stdout.strip()
    listing = subprocess.run(['/usr/sbin/nft', '-j', 'list', 'table', FAMILY, TABLE],
                             capture_output=True, text=True, timeout=15)
    if listing.returncode:
        print(json.dumps({'nftVersion': version, 'listingError': listing.stderr.strip()}))
        return 1
    actual = json.loads(listing.stdout)['nftables']
    expected = base_objects(cfg)

    def identify(item):
        kind, value = next(iter(item.items()))
        return kind, value.get('comment') if kind == 'rule' else value.get('name')

    found = {}
    differences = []
    for item in actual:
        if 'metainfo' in item:
            continue
        key = identify(item)
        if key in found:
            differences.append({'object': key, 'problem': 'duplicate object'})
        found[key] = next(iter(item.values()))
    expected_keys = set()
    for item in expected:
        key = identify(item)
        expected_keys.add(key)
        if key not in found:
            differences.append({'object': key, 'problem': 'missing object'})
            continue
        for field, value in next(iter(item.values())).items():
            observed = found[key].get(field)
            if normal(observed) != normal(value):
                differences.append({'object': key, 'field': field,
                                    'expected': value, 'actual': observed})
    for key in found.keys() - expected_keys:
        differences.append({'object': key, 'problem': 'unexpected object'})
    try:
        validation = {'ok': True, 'result': inspect_rules(cfg, {'nftables': actual})}
    except HelperError as error:
        validation = {'ok': False, 'code': error.code}
    dynamic = {key[1]: found[key].get('elem', []) for key in found
               if key[0] in ('set', 'map')}
    print(json.dumps({'readOnly': True, 'nftVersion': version, 'serverId': cfg.server_id,
                      'expectedObjectCount': len(expected), 'actualObjectCount': len(found),
                      'validation': validation, 'dynamicElements': dynamic,
                      'differences': differences}, indent=2, ensure_ascii=True))
    if not differences:
        print('Base rules match. Inspect lease/map elements next; do not disable rule validation.')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print('Diagnostic failed: '+str(error), file=sys.stderr)
        raise SystemExit(1)
