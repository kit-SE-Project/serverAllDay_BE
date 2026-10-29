import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest


class LinuxKernelTests(unittest.TestCase):
    def run_namespace_script(self, name):
        self.assertEqual(os.geteuid(), 0, "Run this opt-in test with sudo.")
        for tool in ("unshare", "nsenter", "ip", "nft", "conntrack"):
            self.assertIsNotNone(shutil.which(tool), f"Missing tool: {tool}")
        script = Path(__file__).with_name(name)
        env = {**os.environ, "ALLDAY_PARENT_NETNS": os.readlink("/proc/self/ns/net")}
        result = subprocess.run(["unshare", "--net", sys.executable, str(script)],
                                capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(sys.platform == "linux" and os.environ.get("ALLDAY_KERNEL_TESTS") == "1", "Opt-in Linux network namespace test")
    def test_real_nftables_and_conntrack_in_an_isolated_namespace(self):
        self.run_namespace_script("linux_netns_check.py")

    @unittest.skipUnless(sys.platform == "linux" and os.environ.get("ALLDAY_KERNEL_TESTS") == "1", "Opt-in Linux packet routing test")
    def test_real_packet_routing_and_session_switch(self):
        self.run_namespace_script("linux_packet_check.py")

