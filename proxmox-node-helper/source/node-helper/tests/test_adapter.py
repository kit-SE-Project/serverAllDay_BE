from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from integration.windows_adapter import ManagerAdapter, SshTransport
from node_helper.errors import HelperError


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        def transport(request):
            self.sent.append(request)
            return {"ok": True, "code": "OK", "commandId": request["commandId"], "serverId": 1}
        self.adapter = ManagerAdapter(1, transport)

    def intent(self, action, **kwargs):
        return {"action": action, "commandId": f"job-{action}", "serverId": 1, **kwargs}

    def test_claim_converts_backend_37_to_helper_1_without_forwarding_37_as_epoch(self):
        self.adapter.handle(self.intent("claim", controlRevision=37, helperGeneration=0, rentalId=1042))
        request = self.sent[-1]
        self.assertEqual(request["generation"], 1)
        self.assertEqual(request["controlRevision"], 37)
        self.assertEqual(request["payload"]["expectedGeneration"], 0)

    def test_open_close_check_and_renew_are_explicit_not_auto_claims(self):
        for action, operation in (("open", "APPLY_INGRESS"), ("renew", "RENEW_INGRESS")):
            self.adapter.handle(self.intent(action, controlRevision=39, helperGeneration=2, rentalId=1043))
            self.assertEqual(self.sent[-1]["operation"], operation)
            self.assertEqual(self.sent[-1]["generation"], 2)
        self.adapter.handle(self.intent("close", controlRevision=40, helperGeneration=2))
        self.assertEqual(self.sent[-1]["operation"], "DISABLE_INGRESS")
        self.adapter.handle(self.intent("check"))
        self.assertNotIn("generation", self.sent[-1])

    def test_ambiguous_old_generation_missing_revision_or_extra_fields_are_rejected(self):
        for value in (self.intent("open", rentalId=1042),
                      self.intent("close", generation=37), self.intent("check", shell="id"),
                      self.intent("close", controlRevision=True, helperGeneration=1)):
            with self.assertRaises(HelperError):
                self.adapter.handle(value)
        self.assertFalse(self.sent)

    def test_windows_ssh_uses_arguments_fixed_account_and_verified_host_key(self):
        with tempfile.TemporaryDirectory() as directory:
            key, hosts = Path(directory) / "key", Path(directory) / "known_hosts"
            key.touch()
            hosts.touch()
            transport = SshTransport("192.0.2.20", key, hosts)
            request = {"commandId": "x", "serverId": 1, "operation": "READ_STATUS"}
            response = b'{"schemaVersion":1,"commandId":"x","serverId":1,"operation":"READ_STATUS","mode":"system","ok":true,"code":"OK"}'
            with patch("integration.windows_adapter.subprocess.run", return_value=subprocess.CompletedProcess([], 0, response, b"")) as run:
                self.assertTrue(transport(request)["ok"])
            args, options = run.call_args
            self.assertIn("StrictHostKeyChecking=yes", args[0])
            self.assertEqual(args[0][-1], "allday-helper@192.0.2.20")
            self.assertFalse(options["shell"])
            self.assertIsInstance(options["input"], bytes)
            with patch("integration.windows_adapter.subprocess.run", side_effect=subprocess.TimeoutExpired("ssh", 45)):
                with self.assertRaises(HelperError) as error:
                    transport(request)
                self.assertEqual(error.exception.code, "TRANSPORT_UNCERTAIN")
            for invalid in (response.replace(b'"system"', b'"simulation"'), response.replace(b'"x"', b'"wrong"')):
                with patch("integration.windows_adapter.subprocess.run", return_value=subprocess.CompletedProcess([], 0, invalid, b"")):
                    with self.assertRaises(HelperError) as error:
                        transport(request)
                    self.assertEqual(error.exception.code, "TRANSPORT_RESPONSE_INVALID")
