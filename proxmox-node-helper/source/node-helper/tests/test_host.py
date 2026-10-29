from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from node_helper.config import Config
from node_helper.errors import HelperError
from node_helper.host import SystemHost


class HostTests(unittest.TestCase):
    def setUp(self):
        config = Config.load(Path(__file__).resolve().parents[1] / "config/dev.json")
        self.host = SystemHost(config)

    def test_system_commands_use_argument_arrays_timeout_and_a_clean_environment(self):
        reply = subprocess.CompletedProcess([], 0, "{}", "")
        with patch("node_helper.host.subprocess.run", return_value=reply) as run:
            self.host.run("/usr/sbin/nft", ["-j", "-f", "-"], '{"nftables":[]}')
        args, options = run.call_args
        self.assertEqual(args[0], ["/usr/sbin/nft", "-j", "-f", "-"])
        self.assertFalse(options["shell"])
        self.assertEqual(options["timeout"], 15)
        self.assertEqual(options["env"]["LC_ALL"], "C")
        self.assertNotIn("PYTHONPATH", options["env"])

    def test_command_failure_does_not_expose_input_or_tool_output(self):
        reply = subprocess.CompletedProcess([], 2, "SECRET", "SECRET")
        with patch("node_helper.host.subprocess.run", return_value=reply):
            with self.assertRaises(HelperError) as error:
                self.host.run("/usr/sbin/nft", ["-f", "-"], "SECRET")
        self.assertNotIn("SECRET", str(error.exception) + str(error.exception.details))
        self.assertEqual(error.exception.code, "HOST_COMMAND_FAILED")

    def test_command_timeout_is_reported_as_an_unconfirmed_outcome(self):
        with patch("node_helper.host.subprocess.run", side_effect=subprocess.TimeoutExpired("nft", 15)):
            with self.assertRaises(HelperError) as error:
                self.host.run("/usr/sbin/nft", ["-f", "-"])
        self.assertEqual(error.exception.code, "HOST_TIMEOUT")

    def test_malformed_vm_data_is_not_treated_as_deleted(self):
        with patch.object(self.host, "pve_get", return_value=[{"vmid": 10120}]):
            with self.assertRaises(HelperError) as error:
                self.host.vms()
        self.assertEqual(error.exception.code, "HOST_RESPONSE_INVALID")

    def test_active_tasks_include_running_but_not_completed_entries(self):
        data = [{"upid": "pending", "status": "RUNNING"}, {"upid": "done", "status": "OK", "endtime": 1}]
        with patch.object(self.host, "pve_get", return_value=data):
            self.assertEqual([x["upid"] for x in self.host.tasks()], ["pending"])

    def test_invalid_connection_xml_is_not_treated_as_no_connections(self):
        reply = subprocess.CompletedProcess([], 0, "not XML", "")
        with patch.object(self.host, "run", return_value=reply):
            with self.assertRaises(HelperError) as error:
                self.host.connections("10.70.1.120")
        self.assertEqual(error.exception.code, "HOST_RESPONSE_INVALID")

    def test_empty_conntrack_output_requires_an_explicit_zero_summary(self):
        reply = subprocess.CompletedProcess([], 0, "", "conntrack v1.4.9 (conntrack-tools): 0 flow entries have been shown.\n")
        with patch.object(self.host, "run", return_value=reply):
            self.assertEqual(self.host.connections("10.70.1.120"), 0)
        reply.stderr = ""
        with patch.object(self.host, "run", return_value=reply):
            with self.assertRaises(HelperError):
                self.host.connections("10.70.1.120")
