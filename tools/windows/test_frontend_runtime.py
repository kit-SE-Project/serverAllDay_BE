"""Keep the existing UI alive on build failure and never reuse a stale export."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import frontend_runtime as runtime


def require(condition, message):
    if not condition: raise RuntimeError(message)


class FrontendRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        frontend = self.root / 'frontend'; local = self.root / 'local'
        (frontend / 'node_modules/expo/bin').mkdir(parents=True)
        (frontend / 'node_modules/expo/bin/cli').write_text('fixture')
        (frontend / 'src').mkdir(); (frontend / 'src/App.jsx').write_text('version 1')
        (frontend / 'scripts').mkdir(); local.mkdir()
        self.stack = SimpleNamespace(FRONTEND=frontend, LOCAL=local, TOOLS=self.root / 'tools',
                                     BASE='http://127.0.0.1:18082', require=require,
                                     environment=lambda: {'PATH': ''},
                                     save=lambda p, d: p.write_text(json.dumps(d), encoding='utf-8'))

    def export(self, args, **kwargs):
        if 'export' in args:
            root = Path(args[args.index('--output-dir') + 1])
            (root / 'index.html').write_text('<html></html>')
            (root / 'bundle.js').write_text('fixture')
        return SimpleNamespace(returncode=0)

    def test_unchanged_source_reuses_export_but_changed_source_rebuilds(self):
        with patch.object(runtime.subprocess, 'run', side_effect=self.export) as run:
            first = runtime.prepare_build(self.stack)
            again = runtime.prepare_build(self.stack)
            self.assertEqual(first, again)
            self.assertEqual(1, sum('export' in call.args[0] for call in run.call_args_list))
            (self.stack.FRONTEND / 'src/App.jsx').write_text('version 2')
            changed = runtime.prepare_build(self.stack)
            self.assertNotEqual(first['root'], changed['root'])
            self.assertNotEqual(first['sourceHash'], changed['sourceHash'])

    def test_failed_export_does_not_stop_a_working_frontend(self):
        def failed(args, **kwargs): return SimpleNamespace(returncode=1 if 'export' in args else 0)
        with patch.object(runtime.subprocess, 'run', side_effect=failed), patch.object(runtime, 'stop_owned_frontend') as stop:
            with self.assertRaisesRegex(RuntimeError, 'existing frontend retained'):
                runtime.start_frontend(self.stack)
            stop.assert_not_called()
        self.assertFalse((self.stack.LOCAL / 'frontend-build.json').exists())

    def test_manifest_cannot_serve_a_directory_outside_the_private_builds(self):
        foreign = self.root / 'foreign'; foreign.mkdir()
        (foreign / 'index.html').write_text('private'); (foreign / 'bundle.js').write_text('private')
        meta = {'sourceHash': 'same', 'root': str(foreign), 'bundles': ['bundle.js']}
        self.stack.save(self.stack.LOCAL / 'frontend-build.json', meta)
        self.assertIsNone(runtime.cached_build(self.stack.LOCAL, 'same'))

    def test_unowned_frontend_is_never_terminated(self):
        self.stack.owned = Mock(return_value=False)
        with patch.object(runtime.subprocess, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'unowned'):
                runtime.stop_owned_frontend(self.stack)
            run.assert_not_called()

    def test_backend_secrets_are_not_forwarded_to_the_frontend(self):
        with patch.dict(runtime.os.environ, {'DB_PASSWORD': 'fixture-secret', 'WORKER_TOKEN': 'fixture-secret', 'PGPASSWORD': 'fixture-secret'}):
            env = runtime.public_environment(self.stack)
        self.assertFalse({'DB_PASSWORD', 'WORKER_TOKEN', 'PGPASSWORD'} & env.keys())
