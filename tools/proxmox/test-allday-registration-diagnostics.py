import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location('register_tool', Path(__file__).with_name('register-allday-node57.py'))
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class DiagnosticTests(unittest.TestCase):
    def test_find_backend_server_in_wrapped_page(self):
        row = {'id': 57, 'nodeName': 'pve01', 'version': 3}
        self.assertEqual([row], tool.candidates({'data': {'content': [row, {'id': 99}]}}))

    def test_reject_wrong_node_and_unknown_version(self):
        self.assertEqual([], tool.candidates([{'id': 57, 'nodeName': 'other', 'version': 3},
            {'id': 57, 'nodeName': 'pve01', 'version': None}]))

    def test_split_subnet_is_validated_and_normalized(self):
        for prefix in [24, '24']:
            row = dict(tool.EXPECTED_CONFIGURATION)
            del row['vmSubnet']
            row.update(subnetAddress='10.10.0.0', subnetPrefix=prefix)
            self.assertEqual(tool.EXPECTED_CONFIGURATION, tool.normalized_configuration(row))
            self.assertEqual([], tool.configuration_differences(tool.normalized_configuration(row)))

    def test_subnet_missing_is_not_treated_as_matching(self):
        row = dict(tool.EXPECTED_CONFIGURATION)
        del row['vmSubnet']
        self.assertEqual(['vmSubnet'], tool.configuration_differences(tool.normalized_configuration(row)))

    def test_invalid_or_conflicting_split_subnet_is_rejected(self):
        for fields in [
            {'subnetAddress': '10.10.0.0'},
            {'subnetPrefix': 24},
            {'subnetAddress': '10.10.0.1', 'subnetPrefix': 24},
            {'subnetAddress': '10.10.0.0', 'subnetPrefix': True},
            {'subnetAddress': '10.10.0.0', 'subnetPrefix': 33},
            {'subnetAddress': '10.10.0.0', 'subnetPrefix': '24\n'},
            {'vmSubnet': '10.11.0.0/24', 'subnetAddress': '10.10.0.0', 'subnetPrefix': 24},
            {'vmSubnet': None},
        ]:
            with self.subTest(fields=fields), self.assertRaises(RuntimeError):
                tool.normalized_configuration(fields)

    def test_wrong_boolean_type_does_not_match(self):
        row = dict(tool.EXPECTED_CONFIGURATION, gpuEnabled=0)
        self.assertEqual(['gpuEnabled'], tool.configuration_differences(row))

    def run_template_only(self, row, expect_error=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.local').mkdir()
            (root / '.local/config.json').write_text(json.dumps({'mode': 'PROXMOX', 'server_ids': [57],
                'backend_url': 'https://backend.invalid', 'allow_real_mutations': False, 'proxmox': {}}))
            manifest = root / 'manifest.json'
            manifest.write_text(json.dumps({'serverId': 57, 'nodeName': 'pve01', 'templateVmid': 100,
                'imageHash': 'a' * 64, 'driverVersion': 'NOT_APPLICABLE', 'volumeId': 'local-lvm:base-100-disk-0'}))
            pve = MagicMock()
            pve.call.side_effect = [{'template': 1, 'scsi0': 'local-lvm:base-100-disk-0'},
                                    {'status': 'stopped'}, [{'vmid': 100}]]
            pve_module = SimpleNamespace(PveClient=MagicMock(return_value=pve))
            final = dict(row, activeTemplateVersionId=123, version=5)
            replies = [json.dumps([row]).encode(), b'{}', json.dumps([final]).encode()]
            argv = ['register', '--template-only', '--manager-dir', str(root), '--manifest', str(manifest)]
            with patch.object(sys, 'argv', argv), patch.object(sys, 'path', list(sys.path)), \
                    patch.dict(sys.modules, {'manager.proxmox': pve_module}), \
                    patch.object(tool.getpass, 'getpass', return_value='private-admin-token'), \
                    patch('builtins.input', return_value='REGISTER-NODE57'), \
                    patch.object(tool.urllib.request, 'urlopen', side_effect=lambda *a, **k: io.BytesIO(replies.pop(0))) as request, \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                if expect_error:
                    with self.assertRaisesRegex(RuntimeError, expect_error):
                        tool.main()
                else:
                    tool.main()
            methods = [invocation.args[0].method for invocation in request.call_args_list]
            if expect_error:
                self.assertEqual(['GET'], methods)
                self.assertFalse((root / 'allday-template100-registration-request.json').exists())
            else:
                self.assertEqual(['GET', 'POST', 'GET'], methods)
                self.assertIn('CONFIGURATION_ALREADY_MATCHES', output.getvalue())
                post = request.call_args_list[1].args[0]
                self.assertTrue(post.full_url.endswith('/api/v1/admin/servers/57/templates'))
                self.assertEqual(4, json.loads(post.data)['expectedVersion'])
                saved = json.loads((root / 'allday-template100-registration-request.json').read_text())
                self.assertEqual(json.loads(post.data), saved['body'])
                self.assertNotIn('private-admin-token', json.dumps(saved))
            self.assertNotIn('private-admin-token', output.getvalue())

    def test_template_only_skips_patch_and_uses_current_version(self):
        row = dict(tool.EXPECTED_CONFIGURATION, id=57, nodeName='pve01', version=4,
                   inventorySource='MANUAL', activeTemplateVersionId=None)
        del row['vmSubnet']
        row.update(subnetAddress='10.10.0.0', subnetPrefix=24)
        self.run_template_only(row)

    def test_template_only_mismatch_stops_before_any_write(self):
        row = dict(tool.EXPECTED_CONFIGURATION, id=57, nodeName='pve01', version=4,
                   inventorySource='MANUAL', activeTemplateVersionId=None, vmSubnet='10.11.0.0/24')
        self.run_template_only(row, expect_error='existing configuration mismatch')

    def test_public_config_snapshot_exposes_nested_values_not_secrets(self):
        row = {'id': 57, 'nodeName': 'pve01', 'version': 4,
            'configuration': {'vmSubnet': '10.10.0.0/24', 'vmidStart': 10000,
                'password': 'private-password-value', 'tokenSecret': 'private-token-value'}}
        result = tool.public_configuration_snapshot(row)
        self.assertIn({'path': '$.configuration.vmSubnet', 'value': '10.10.0.0/24'}, result['configurationValues'])
        self.assertNotIn('private-password-value', json.dumps(result))
        self.assertNotIn('private-token-value', json.dumps(result))

    def test_control_character_input_is_not_silently_repaired(self):
        for value in ['\x16abcdefgh.ijklmnop.qrstuvwx', '\x1fabcdefgh.ijklmnop.qrstuvwx',
                      'abcdefgh.ijkl\nmnop.qrstuvwx', '\x1b[200~abcdefgh.ijklmnop.qrstuvwx']:
            with self.assertRaises(RuntimeError):
                tool.validate_token_input(value, require_compact_jwt=True)

    def test_clipboard_token_allows_only_outer_normal_line_endings(self):
        value = 'abcdefgh.ijklmnop.qrstuvwx'
        self.assertEqual(value, tool.validate_token_input(' ' + value + '\r\n', require_compact_jwt=True))

    def test_single_bearer_prefix_is_accepted_without_modifying_jwt(self):
        token = 'abcdefgh.ijklmnop.qrstuvwx'
        for prefix in ['Bearer ', 'bearer ', 'BEARER  ']:
            self.assertEqual(token, tool.validate_token_input(prefix + token, require_compact_jwt=True))

    def test_empty_input_has_specific_error_without_token_content(self):
        with self.assertRaisesRegex(RuntimeError, 'clipboard is empty'):
            tool.validate_token_input(' \r\n', require_compact_jwt=True)

    def test_prefix_does_not_allow_control_or_multiple_bearer_values(self):
        for value in ['Bearer \x16abcdefgh.ijklmnop.qrstuvwx',
                      'Bearer Bearer abcdefgh.ijklmnop.qrstuvwx', 'Bearer ']:
            with self.assertRaises(RuntimeError):
                tool.validate_token_input(value, require_compact_jwt=True)

    def test_wrong_clipboard_content_never_revealed(self):
        for value in ['private-proxmox-secret', '{"accessToken":"private-value"}', 'Bearer private-value', '']:
            with self.assertRaises(RuntimeError) as raised:
                tool.validate_token_input(value, require_compact_jwt=True)
            if value:
                self.assertNotIn(value, str(raised.exception))

    def test_native_clipboard_read_never_prints_and_releases_handles(self):
        value = 'abcdefgh.ijklmnop.qrstuvwx'
        user, kernel = MagicMock(), MagicMock()
        user.OpenClipboard.return_value = 1
        user.GetClipboardData.return_value = 123
        kernel.GlobalSize.return_value = 200
        kernel.GlobalLock.return_value = 456
        with patch.object(tool.os, 'name', 'nt'), \
                patch.object(tool.ctypes, 'WinDLL', side_effect=[user, kernel], create=True), \
                patch.object(tool.ctypes, 'wstring_at', return_value=value + '\0unused'):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(value, tool.read_windows_clipboard_token())
        self.assertEqual('', output.getvalue())
        user.GetClipboardData.assert_called_once_with(13)
        kernel.GlobalUnlock.assert_called_once_with(123)
        user.CloseClipboard.assert_called_once()

    def test_native_clipboard_without_text_is_closed(self):
        user, kernel = MagicMock(), MagicMock()
        user.OpenClipboard.return_value = 1
        user.GetClipboardData.return_value = 0
        with patch.object(tool.os, 'name', 'nt'), \
                patch.object(tool.ctypes, 'WinDLL', side_effect=[user, kernel], create=True):
            with self.assertRaises(RuntimeError) as raised:
                tool.read_windows_clipboard_token()
        self.assertIn('no text', str(raised.exception))
        user.CloseClipboard.assert_called_once()
        kernel.GlobalLock.assert_not_called()

    def test_outer_bom_is_not_a_jwt_character(self):
        value = 'abcdefgh.ijklmnop.qrstuvwx'
        self.assertEqual(value, tool.validate_token_input('\ufeff' + value + '\r\n', require_compact_jwt=True))

    def test_format_summary_does_not_echo_text_or_nonascii_letter_codes(self):
        value = '\ufeffabcdefgh.ijklmnop.qrstuvwx\u200b\ud55c\uae00'
        report = tool.token_input_summary(value)
        self.assertIn({'code': 'U+FEFF', 'count': 1}, report['formatCharacters'])
        self.assertIn({'code': 'U+200B', 'count': 1}, report['formatCharacters'])
        self.assertTrue(report['hasOtherNonAsciiText'])
        self.assertNotIn('abcdefgh', json.dumps(report))
        self.assertNotIn('U+D55C', json.dumps(report))

    def test_internal_invisible_character_is_not_silently_removed(self):
        with self.assertRaises(RuntimeError):
            tool.validate_token_input('abcdefgh.ijklmnop.qrstuvwx\u200b', require_compact_jwt=True)

    def test_tokens_and_rejected_values_are_not_printed(self):
        token = 'private-actual-admin-value'
        raw = json.dumps({'code': 'BAD_REQUEST', 'message': 'Invalid ' + token,
            'fieldErrors': [{'field': 'page', 'message': 'Required', 'rejectedValue': token}],
            'authorization': token}).encode()
        result = tool.safe_error_details(raw, [token])
        self.assertNotIn(token, json.dumps(result))
        self.assertEqual('BAD_REQUEST', result['code'])
        self.assertEqual([{'field': 'page', 'message': 'Required'}], result['fieldErrors'])

    def test_json_korean_error_is_preserved(self):
        message = '\ud398\uc774\uc9c0 \uac12\uc744 \ud655\uc778\ud558\uc138\uc694'
        raw = json.dumps({'code': 'INVALID_REQUEST', 'message': message}, ensure_ascii=False).encode()
        self.assertEqual(message, tool.safe_error_details(raw)['message'])

    def test_non_json_is_not_echoed(self):
        self.assertNotIn('private-value', json.dumps(tool.safe_error_details(b'<html>private-value</html>')))

    def test_html_error_identifies_source_without_echoing_token_or_scripts(self):
        token = 'private-secret-value'
        raw = ('<html><title>Error response</title><script>' + token + '</script>'
               '<p>Error code: 400</p><p>Message: Bad request syntax (Bearer ' + token + ')</p>'
               '<p>Error code explanation: Bad request</p></html>').encode()
        result = tool.safe_error_details(raw, [token])
        self.assertEqual('Error response', result['htmlTitle'])
        self.assertIn('BAD_REQUEST_SYNTAX', result['signals'])
        self.assertNotIn(token, json.dumps(result))

    def test_html_encoded_token_is_redacted(self):
        result = tool.safe_error_details(b'<title>Error</title><p>Message: Bad header secret&amp;value</p>', ['secret&value'])
        self.assertNotIn('secret&value', json.dumps(result))

    def test_ngrok_error_marker_is_reported(self):
        result = tool.safe_error_details(b'<title>ngrok error</title><div>ERR_NGROK_3004</div>')
        self.assertEqual(['ERR_NGROK_3004'], result['ngrokErrorCodes'])

    def test_error_response_only_reports_selected_headers(self):
        error = urllib.error.HTTPError('https://backend.invalid', 400, 'Bad Request',
            {'Content-Type': 'text/html', 'Server': 'nginx', 'Set-Cookie': 'private-session-value'},
            io.BytesIO(b'<title>Bad Request</title>'))
        value = tool.explain_http_error('GET', '/api/v1/admin/servers', error)
        self.assertIn('text/html', value)
        self.assertNotIn('private-session-value', value)

    def test_generic_bearer_and_jwt_redacted(self):
        raw = json.dumps({'message': 'Bearer secret-value abcdefgh.ijklmnop.qrstuvwx'}).encode()
        value = tool.safe_error_details(raw)['message']
        self.assertNotIn('secret-value', value)
        self.assertNotIn('abcdefgh.ijklmnop.qrstuvwx', value)

    def test_http_error_reports_route_and_code(self):
        error = urllib.error.HTTPError('https://backend.invalid', 400, 'Bad Request', {},
            io.BytesIO(b'{"code":"INVALID_QUERY","message":"page is required"}'))
        value = tool.explain_http_error('GET', '/api/v1/admin/servers', error)
        self.assertIn('GET /api/v1/admin/servers', value)
        self.assertIn('INVALID_QUERY', value)

    def test_diagnose_only_sends_gets_and_saves_no_token(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.local').mkdir()
            cfg = {'mode': 'PROXMOX', 'server_ids': [57], 'backend_url': 'https://backend.invalid'}
            (root / '.local/config.json').write_text(json.dumps(cfg))
            manifest = root / 'manifest.json'
            manifest.write_text(json.dumps({'serverId': 57, 'nodeName': 'pve01', 'templateVmid': 100,
                'imageHash': 'a' * 64, 'driverVersion': 'NOT_APPLICABLE'}))
            response = json.dumps({'data': [{'id': 57, 'nodeName': 'pve01', 'version': 2}]}).encode()
            argv = ['register', '--diagnose', '--manager-dir', str(root), '--manifest', str(manifest)]
            with patch.object(sys, 'argv', argv), patch.object(tool.getpass, 'getpass', return_value='private-admin-token'), \
                    patch.object(tool.urllib.request, 'urlopen', side_effect=lambda *a, **k: io.BytesIO(response)) as request, \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                tool.main()
            self.assertEqual(3, request.call_count)
            for invocation in request.call_args_list:
                self.assertEqual('GET', invocation.args[0].method)
                self.assertIsNone(invocation.args[0].data)
            self.assertNotIn('private-admin-token', output.getvalue())
            self.assertFalse((root / 'allday-template100-registration-request.json').exists())

    def test_clipboard_diagnostic_only_confirms_enter_and_does_not_write_backend(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.local').mkdir()
            (root / '.local/config.json').write_text(json.dumps({'mode': 'PROXMOX', 'server_ids': [57],
                'backend_url': 'https://backend.invalid'}))
            manifest = root / 'manifest.json'
            manifest.write_text(json.dumps({'serverId': 57, 'nodeName': 'pve01', 'templateVmid': 100,
                'imageHash': 'a' * 64, 'driverVersion': 'NOT_APPLICABLE'}))
            token = 'abcdefgh.ijklmnop.qrstuvwx'
            argv = ['register', '--diagnose', '--token-from-clipboard', '--manager-dir', str(root), '--manifest', str(manifest)]
            with patch.object(sys, 'argv', argv), patch.object(tool, 'read_windows_clipboard_token', return_value=token), \
                    patch.object(tool.getpass, 'getpass', return_value='') as prompt, \
                    patch.object(tool.urllib.request, 'urlopen', side_effect=lambda *a, **k: io.BytesIO(b'{"data":[]}')) as request, \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                tool.main()
            prompt.assert_called_once()
            self.assertIn('Enter ONLY', prompt.call_args.args[0])
            self.assertEqual(3, request.call_count)
            for invocation in request.call_args_list:
                self.assertEqual('GET', invocation.args[0].method)
                self.assertIsNone(invocation.args[0].data)
            self.assertNotIn(token, output.getvalue())
            self.assertFalse((root / 'allday-template100-registration-request.json').exists())


if __name__ == '__main__':
    unittest.main()
