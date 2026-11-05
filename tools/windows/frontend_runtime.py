"""Build once and serve static web assets in MAIN; never keep Metro running."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import uuid

SOURCE_ENTRIES = ('src', 'assets', 'public', 'app', 'index.js', 'App.js', 'App.jsx',
                  'App.tsx', 'app.json', 'app.config.js', 'app.config.ts', 'package.json',
                  'package-lock.json', 'babel.config.js', 'metro.config.js',
                  'tailwind.config.js', 'global.css', 'tsconfig.json', '.env.local')


def source_hash(frontend, api_base):
    digest = hashlib.sha256(api_base.encode())
    for entry in SOURCE_ENTRIES:
        path = frontend / entry
        files = sorted(p for p in path.rglob('*') if p.is_file()) if path.is_dir() else [path] if path.is_file() else []
        for file in files:
            digest.update(file.relative_to(frontend).as_posix().encode() + b'\0')
            digest.update(file.read_bytes() + b'\0')
    return digest.hexdigest()


def public_environment(stack):
    env = dict(os.environ, PATH=stack.environment()['PATH'], BROWSER='none', CI='1',
               EXPO_PUBLIC_API_URL=stack.BASE, NODE_OPTIONS='--max-old-space-size=1024')
    for key in ('DB_PASSWORD', 'DB_MIGRATION_PASSWORD', 'WORKER_TOKEN', 'CREDENTIAL_KEY',
                'DEMO_JWT_KEY', 'AGENT_TOKEN', 'PGPASSWORD'):
        env.pop(key, None)
    return env


def cached_build(local, fingerprint):
    try:
        meta = json.loads((local / 'frontend-build.json').read_text(encoding='utf-8'))
        root = Path(meta['root']).resolve()
        if (meta['sourceHash'] == fingerprint and root.is_relative_to((local / 'frontend-builds').resolve())
                and (root / 'index.html').is_file()
                and all((root / name).is_file() for name in meta['bundles']) and meta['bundles']):
            return meta
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def prepare_build(stack):
    frontend, local = stack.FRONTEND, stack.LOCAL
    node = stack.TOOLS / 'node/node.exe'
    expo = frontend / 'node_modules/expo/bin/cli'
    stack.require(expo.is_file(), 'Install frontend dependencies')
    env = public_environment(stack)
    log = local / 'frontend-build.log'
    with log.open('ab') as output:
        synced = subprocess.run([str(node), str(frontend / 'scripts/sync-brand-logo.cjs')],
                                cwd=frontend, env=env, stdout=output, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        stack.require(synced.returncode == 0, 'Frontend logo sync failed; see frontend-build.log')
        fingerprint = source_hash(frontend, stack.BASE)
        cached = cached_build(local, fingerprint)
        if cached:
            return cached
        root = local / 'frontend-builds' / (fingerprint[:16] + '-' + uuid.uuid4().hex[:8])
        root.mkdir(parents=True)
        print('Building MAIN static frontend (one bundler worker, 1024 MiB Node old-space).', flush=True)
        built = subprocess.run([str(node), str(expo), 'export', '--platform', 'web',
                                '--max-workers', '1', '--output-dir', str(root)],
                               cwd=frontend, env=env, stdout=output, stderr=subprocess.STDOUT,
                               creationflags=subprocess.CREATE_NO_WINDOW)
        stack.require(built.returncode == 0, 'Frontend export failed; existing frontend retained. See frontend-build.log')
    bundles = [p.relative_to(root).as_posix() for p in root.rglob('*.js')]
    stack.require((root / 'index.html').is_file() and bool(bundles), 'Incomplete frontend export')
    stack.require(source_hash(frontend, stack.BASE) == fingerprint, 'Frontend source changed during export; run start again')
    meta = {'sourceHash': fingerprint, 'root': str(root), 'bundles': bundles,
            'apiBase': stack.BASE, 'builtAt': datetime.now(timezone.utc).isoformat()}
    stack.save(local / 'frontend-build.json', meta)
    return meta


def stop_owned_frontend(stack):
    stack.require(stack.owned('frontend'), 'Refusing to stop an unowned frontend process')
    pid = stack.records()['frontend']['pid']
    if os.name == 'nt':
        # Ownership includes PID creation time; terminate only this dev-server tree.
        result = subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        stack.require(result.returncode == 0 or not stack.owned('frontend'), 'Could not stop the owned frontend tree')
    else:
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 10
    while (stack.owned('frontend') or stack.listening(stack.PORTS['frontend'])) and time.monotonic() < deadline:
        time.sleep(.1)
    stack.require(not stack.owned('frontend') and not stack.listening(stack.PORTS['frontend']), 'Frontend port is still occupied')


def start_frontend(stack):
    # Build before stopping a working frontend so a compilation failure cannot
    # take the existing screen down. Older builds remain available for review.
    meta = prepare_build(stack)
    current = stack.records().get('frontend', {})
    if stack.owned('frontend') and (current.get('mode') != 'STATIC' or current.get('buildRoot') != meta['root']):
        stop_owned_frontend(stack)
    env = public_environment(stack)
    env.pop('NODE_OPTIONS', None)
    stack.launch('frontend', [stack.TOOLS / 'node/node.exe', '--max-old-space-size=256',
                 stack.ROOT / 'tools/windows/serve_frontend.cjs',
                 stack.FRONTEND / 'scripts/preview.cjs', meta['root'], str(stack.PORTS['frontend'])], stack.FRONTEND, env)
    stack.ready('frontend', lambda: b'html' in stack.request('http://127.0.0.1:3000/'), 30)
    state = stack.records()
    state['frontend'].update(mode='STATIC', buildRoot=meta['root'], sourceHash=meta['sourceHash'])
    stack.save(stack.LOCAL / 'processes.json', state)
    return meta
