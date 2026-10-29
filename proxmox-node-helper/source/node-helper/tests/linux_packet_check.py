"""End-to-end routing checks inside an isolated C namespace with child endpoints."""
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
from node_helper.host import SystemHost
from node_helper.service import NodeHelper


class TestPveHost(SystemHost):
    """Only PVE VM/storage observations are fixtures; network effects use the kernel."""
    vm_states = []

    def vms(self):
        return self.vm_states

    def tasks(self):
        return []

    def volumes(self, storage):
        return []


def ip(*args):
    subprocess.run(["/usr/sbin/ip", *args], check=True, capture_output=True, timeout=5)


def ask(process, request):
    process.stdin.write(json.dumps(request) + "\n")
    process.stdin.flush()
    return json.loads(process.stdout.readline())


def main():
    original = os.environ.get("ALLDAY_PARENT_NETNS")
    if not original or os.readlink("/proc/self/ns/net") == original:
        raise RuntimeError("This test requires an isolated network namespace.")
    processes = []
    helper = None
    try:
        ip("link", "set", "lo", "up")
        ip("link", "add", "vmbr1", "type", "bridge")
        ip("address", "add", "10.70.1.1/24", "dev", "vmbr1")
        ip("link", "set", "vmbr1", "up")
        Path("/proc/sys/net/ipv4/ip_forward").write_text("1\n")
        actor_script = str(Path(__file__).with_name("linux_network_actor.py"))
        actors = {}
        configurations = [
            {"name": "external", "address": "192.0.2.10/24", "gateway": "192.0.2.20",
             "extraAddresses": ["198.51.100.80/32"], "listeners": [["192.0.2.10", 8080], ["198.51.100.80", 8080]]},
            {"name": "vm-a", "address": "10.70.1.120/24", "gateway": "10.70.1.1", "listeners": [["10.70.1.120", 22]]},
            {"name": "vm-b", "address": "10.70.1.121/24", "gateway": "10.70.1.1", "listeners": [["10.70.1.121", 22]]},
        ]
        for index, value in enumerate(configurations):
            process = subprocess.Popen(["unshare", "--net", sys.executable, "-u", actor_script],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            processes.append(process)
            pid = process.stdout.readline().strip()
            assert pid.isdigit(), "Endpoint process did not start"
            host_device = "vmbr0" if index == 0 else f"veth{index}"
            peer_device = f"peer{index}"
            ip("link", "add", host_device, "type", "veth", "peer", "name", peer_device)
            ip("link", "set", peer_device, "netns", pid)
            subprocess.run(["nsenter", f"--net=/proc/{pid}/ns/net", "/usr/sbin/ip", "link", "set", peer_device, "name", "peer"],
                           check=True, capture_output=True, timeout=5)
            if index == 0:
                ip("address", "add", "192.0.2.20/24", "dev", host_device)
            else:
                ip("link", "set", host_device, "master", "vmbr1")
            ip("link", "set", host_device, "up")
            if index == 0:
                ip("route", "add", "default", "via", "192.0.2.10")
            process.stdin.write(json.dumps(value) + "\n")
            process.stdin.flush()
            assert process.stdout.readline().strip() == "READY", "Endpoint network configuration failed"
            actors[value["name"]] = process
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            values = json.loads((ROOT / "config/dev.json").read_text())
            values.update(stateDirectory=str(root / "state"), snippetDirectory=str(root / "snippets"))
            (root / "config.json").write_text(json.dumps(values))
            host = TestPveHost(Config.load(root / "config.json"))
            helper = NodeHelper(host.config, host)
            helper.bootstrap()
            sequence = 0
            def send(op, payload=None, generation=None):
                nonlocal sequence
                sequence += 1
                request = {"schemaVersion": 1, "commandId": f"packet-{sequence}", "serverId": 1, "operation": op,
                           "generation": helper.store.state()["generation"] if generation is None else generation, "payload": payload or {}}
                response = helper.handle(request)
                assert response["ok"], response
                return response
            for rental, vm, address in ((1042, 10120, "10.70.1.120"), (1043, 10121, "10.70.1.121")):
                send("REGISTER_RESOURCE", {"rentalId": rental, "vmId": vm, "vmIp": address, "volumeIds": []})
                send("PUT_SNIPPET", {"rentalId": rental, "username": f"r{rental}", "hostname": f"allday-r{rental}",
                                     "passwordHash": "$6$demoOnlySalt$" + "A" * 86})
            external = actors["external"]
            assert not ask(external, {"op": "connect", "id": "closed", "host": "192.0.2.20", "port": 7540})["ok"]
            send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 1)
            host.vm_states = [{"vmid": 10120, "status": "running"}]
            send("APPLY_INGRESS", {"rentalId": 1042})
            connected = ask(external, {"op": "connect", "id": "old", "host": "192.0.2.20", "port": 7540})
            if not connected["ok"]:
                print(host.run("/usr/sbin/nft", ["list", "table", "inet", "allday"]).stdout)
                print(host.run("/usr/sbin/conntrack", ["-L"]).stdout)
            assert "vm-a" in connected.get("value", ""), connected
            assert ask(external, {"op": "exchange", "id": "old", "text": "first"})["ok"]
            assert ask(actors["vm-a"], {"op": "connect", "id": "internet", "host": "198.51.100.80", "port": 8080})["ok"]
            assert not ask(actors["vm-a"], {"op": "connect", "id": "school", "host": "192.0.2.10", "port": 8080})["ok"]
            send("DISABLE_INGRESS")
            assert not ask(external, {"op": "exchange", "id": "old", "text": "old-must-not-pass"})["ok"]
            host.vm_states = []
            send("ADVANCE_GENERATION", {"rentalId": 1043, "expectedGeneration": 1}, 2)
            host.vm_states = [{"vmid": 10121, "status": "running"}]
            send("APPLY_INGRESS", {"rentalId": 1043})
            assert "vm-b" in ask(external, {"op": "connect", "id": "new", "host": "192.0.2.20", "port": 7540})["value"]
            send("APPLY_INGRESS", {"rentalId": 1043})
            assert ask(external, {"op": "exchange", "id": "new", "text": "new-stays-connected"})["ok"]
            send("RENEW_INGRESS", {"rentalId": 1043, "leaseSeconds": 5})
            assert ask(external, {"op": "exchange", "id": "new", "text": "renew-keeps-session"})["ok"]
            helper.close()
            helper = None
            # No helper/manager process handles expiry. Only the kernel lease runs.
            time.sleep(5.2)
            assert not host.ingress()["leaseValid"]
            assert not ask(external, {"op": "exchange", "id": "new", "text": "expired-must-block"})["ok"]
            assert not ask(external, {"op": "connect", "id": "expired-new", "host": "192.0.2.20", "port": 7540})["ok"]
            helper = NodeHelper(host.config, host)
            assert not send("READ_STATUS")["result"]["accessEnabled"]
            send("DISABLE_INGRESS")
            helper.close()
            helper = None
        print(json.dumps({"ok": True, "realDnat": True, "hostSshProbe": True, "internetReply": True,
                          "schoolBlocked": True, "oldSessionBlocked": True, "newSessionPreserved": True,
                          "kernelExpiryWithoutHelper": True, "expiredEstablishedSessionBlocked": True,
                          "expiredNewSessionBlocked": True, "pveObservation": "FIXTURE"}))
    finally:
        if helper:
            helper.close()
        for process in processes:
            process.kill()
            process.wait(timeout=5)
            process.stdin.close()
            process.stdout.close()
            process.stderr.close()


if __name__ == "__main__":
    main()

