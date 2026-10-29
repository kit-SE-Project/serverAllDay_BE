"""Executed only by unshare --net; never invoke directly against a host namespace."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from node_helper.config import Config
from node_helper.errors import HelperError
from node_helper.host import SystemHost
from node_helper.rules import base_objects, normal, target_batch


def main():
    parent_namespace = os.environ.get("ALLDAY_PARENT_NETNS")
    if not parent_namespace or os.readlink("/proc/self/ns/net") == parent_namespace:
        raise RuntimeError("This script requires a distinct network namespace.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        values = json.loads((ROOT / "config/dev.json").read_text())
        values.update(stateDirectory=str(root / "state"), snippetDirectory=str(root / "snippets"))
        (root / "config.json").write_text(json.dumps(values))
        config = Config.load(root / "config.json")
        host = SystemHost(config)
        host.run("/usr/sbin/nft", ["add", "table", "inet", "unrelated"])
        try:
            host.bootstrap()
        except HelperError:
            actual = host.nft_listing()["nftables"]
            for item in base_objects(config):
                kind, value = next(iter(item.items()))
                key = "comment" if kind == "rule" else "name"
                observed = next((x[kind] for x in actual if kind in x and x[kind].get(key) == value.get(key)), {})
                for field, expected in value.items():
                    if normal(expected) != normal(observed.get(field)):
                        print(json.dumps({"object": value.get(key), "field": field, "expected": expected, "actual": observed.get(field)}))
            raise
        for index in range(20):
            address = f"10.70.1.{120 + index % 2}"
            try:
                result = host.set_target(address)
            except HelperError:
                print(json.dumps(host.nft_listing()))
                raise
            assert result["target"] == address and result["mappingCount"] == result["ingressRuleCount"] == 1
        old = {k: v for k, v in host.ingress().items() if k != "leaseRemainingSeconds"}
        bad = target_batch(config, "not-an-ip")
        try:
            host.apply_batch(bad)
        except HelperError:
            pass
        else:
            raise AssertionError("Invalid batch unexpectedly succeeded")
        assert {k: v for k, v in host.ingress().items() if k != "leaseRemainingSeconds"} == old, "Validation failure changed live rules"
        try:
            host.run("/usr/sbin/nft", ["-j", "-f", "-"], json.dumps(bad))
        except HelperError:
            pass
        else:
            raise AssertionError("Invalid direct transaction unexpectedly succeeded")
        assert {k: v for k, v in host.ingress().items() if k != "leaseRemainingSeconds"} == old, "A failed nft transaction partially changed the rules"
        host.set_target("10.70.1.120", 2)
        time.sleep(0.3)
        host.renew_lease("10.70.1.120", 2)
        assert host.ingress()["leaseValid"]
        time.sleep(2.2)
        assert not host.ingress()["leaseValid"], "Kernel lease did not expire"
        try:
            host.renew_lease("10.70.1.120", 2)
        except HelperError:
            pass
        else:
            raise AssertionError("Kernel renewal revived an expired lease")
        assert not host.ingress()["leaseValid"]
        for index, address in enumerate(("10.70.1.120", "10.70.1.121")):
            port = str(51000 + index)
            command = ["/usr/sbin/conntrack", "-I", "-p", "tcp", "--orig-src", "198.51.100.10",
                     "--orig-dst", config.node_ip, "--sport", port, "--dport", str(config.ingress_port),
                     "--reply-src", address, "--reply-dst", "198.51.100.10", "--reply-port-src", "22",
                     "--reply-port-dst", port, "--state", "ESTABLISHED", "--timeout", "60", "--zone", "0"]
            inserted = subprocess.run(command, capture_output=True, text=True, timeout=10)
            assert inserted.returncode == 0, inserted.stderr
        for zone in config.conntrack_zones:
            inspected = host.run("/usr/sbin/conntrack", ["-L", "-f", "ipv4", *host.connection_args("10.70.1.120", zone), "-o", "xml"])
            print(json.dumps({"zone": zone, "stdout": inspected.stdout, "stderr": inspected.stderr}))
        assert host.connections("10.70.1.120") == 1
        assert host.connections("10.70.1.121") == 1
        host.set_target(None)
        host.clear_connections("10.70.1.120")
        assert host.connections("10.70.1.120") == 0
        assert host.connections("10.70.1.121") == 1, "New student's connection was deleted"
        host.run("/usr/sbin/nft", ["list", "table", "inet", "unrelated"])
        host.bootstrap()
        assert host.ingress()["target"] is None
        print(json.dumps({"ok": True, "kernelSwitches": 20, "atomicFailurePreserved": True,
                          "conntrackSelectiveDeletion": True, "unrelatedTablePreserved": True,
                          "kernelLeaseExpiry": True, "expiredRenewalRejected": True}))


if __name__ == "__main__":
    main()

