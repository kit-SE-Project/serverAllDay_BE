from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from node_helper.config import Config
from node_helper.errors import HelperError
from node_helper.host import SimulationHost, SystemHost
from node_helper.rules import base_batch, inspect_rules, simulated_listing, target_batch
from node_helper.service import NodeHelper
from node_helper.validation import MAX_REQUEST_BYTES, parse_request
from unittest.mock import patch
from integration.windows_adapter import ManagerAdapter

ROOT = Path(__file__).resolve().parents[1]
HASH = "$6$demoOnlySalt$" + "A" * 86


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        config = json.loads((ROOT / "config/dev.json").read_text())
        config.update(snippetDirectory=str(self.root / "snippets"), stateDirectory=str(self.root / "state"))
        self.config_path = self.root / "config.json"
        self.config_path.write_text(json.dumps(config))
        self.config = Config.load(self.config_path)
        self.host = SimulationHost(self.config)
        self.helper = NodeHelper(self.config, self.host)
        self.helper.bootstrap()
        self.index = 0

    def tearDown(self):
        self.helper.close()
        self.temp.cleanup()

    def request(self, op, payload=None, generation=None, key=None):
        self.index += 1
        return {"schemaVersion": 1, "commandId": key or f"test-{self.index}", "serverId": 1,
                "operation": op, "generation": self.helper.store.state()["generation"] if generation is None else generation,
                "payload": payload or {}}

    def send(self, op, payload=None, generation=None, key=None):
        return self.helper.handle(self.request(op, payload, generation, key))

    def register(self, rental=1042, vm=10120, ip="10.70.1.120", volumes=None):
        response = self.send("REGISTER_RESOURCE", {"rentalId": rental, "vmId": vm, "vmIp": ip, "volumeIds": volumes or []})
        self.assertTrue(response["ok"], response)
        return response

    def snippet(self, rental=1042):
        return self.send("PUT_SNIPPET", {"rentalId": rental, "username": f"r{rental}", "hostname": f"allday-r{rental}", "passwordHash": HASH})

    def prepare(self, rental=1042, vm=10120, ip="10.70.1.120"):
        self.register(rental, vm, ip)
        self.assertTrue(self.snippet(rental)["ok"])

    def start(self, rental=1042, vm=10120, ip="10.70.1.120"):
        generation = self.helper.store.state()["generation"]
        response = self.send("ADVANCE_GENERATION", {"rentalId": rental, "expectedGeneration": generation}, generation + 1)
        self.assertTrue(response["ok"], response)
        self.host.change(vms=[{"vmid": vm, "status": "running"}], sshReady=[ip])
        response = self.send("APPLY_INGRESS", {"rentalId": rental})
        self.assertTrue(response["ok"], response)
        return response

    def test_wrong_server_is_rejected(self):
        request = self.request("READ_STATUS")
        request["serverId"] = 2
        self.assertEqual(self.helper.handle(request)["code"], "WRONG_SERVER")

    def test_unknown_fields_operations_and_boolean_ids_are_rejected(self):
        for update in ({"operation": "RUN_SHELL"}, {"serverId": True}, {"schemaVersion": True}, {"shell": "touch /tmp/x"}):
            request = self.request("READ_STATUS")
            request.update(update)
            self.assertEqual(self.helper.handle(request)["code"], "INVALID_REQUEST")

    def test_json_rejects_duplicate_fields_trailing_data_and_oversized_input(self):
        for data in (b'{"serverId":1,"serverId":2}', b'{}{}', b'{"x":NaN}', b'\xff', b' ' * (MAX_REQUEST_BYTES + 1)):
            with self.assertRaises(HelperError):
                parse_request(data)

    def test_vm_ip_and_id_are_bounded_to_the_node(self):
        for vm, ip in ((9001, "10.70.1.120"), (10120, "10.70.2.120"), (10120, "10.70.1.1"), (10120, "10.70.1.0"), (10120, "10.70.1.255")):
            result = self.send("REGISTER_RESOURCE", {"rentalId": 1042, "vmId": vm, "vmIp": ip, "volumeIds": []})
            self.assertFalse(result["ok"])

    def test_manifest_prevents_duplicate_ip_vm_and_path_injection(self):
        self.register()
        for vm, ip in ((10120, "10.70.1.121"), (10121, "10.70.1.120")):
            result = self.send("REGISTER_RESOURCE", {"rentalId": 1043, "vmId": vm, "vmIp": ip, "volumeIds": []})
            self.assertEqual(result["code"], "RESOURCE_CONFLICT")
        result = self.send("REGISTER_RESOURCE", {"rentalId": 1043, "vmId": 10121, "vmIp": "10.70.1.121", "volumeIds": ["local:../../etc/passwd"]})
        self.assertEqual(result["code"], "INVALID_REQUEST")

    def test_manifest_allows_adding_created_volumes_but_never_removing_them(self):
        self.register()
        self.register(volumes=["local-lvm:vm-10120-disk-0"])
        result = self.send("REGISTER_RESOURCE", {"rentalId": 1042, "vmId": 10120, "vmIp": "10.70.1.120", "volumeIds": []})
        self.assertEqual(result["code"], "RESOURCE_CONFLICT")

    def test_snippets_contain_hash_and_trusted_network_and_no_sudo(self):
        self.register()
        result = self.snippet()
        self.assertTrue(result["ok"])
        paths = self.helper.snippets.paths(1042)
        user = json.loads(paths["user"].read_text().split("\n", 1)[1])
        self.assertEqual(user["users"][0]["passwd"], HASH)
        self.assertNotIn("sudo", user["users"][0])
        network = json.loads(paths["network"].read_text())["ethernets"]["ens18"]
        self.assertEqual(network["addresses"], ["10.70.1.120/24"])
        self.assertEqual(network["routes"], [{"to": "default", "via": "10.70.1.1"}])
        self.assertIn("local:snippets/allday-r1042-user.yaml", result["result"]["references"].values())
        self.assertNotIn(HASH, json.dumps(result))
        self.assertNotIn(HASH, self.helper.store.db.execute("SELECT response FROM operations WHERE command_id=?", (result["commandId"],)).fetchone()[0])

    def test_plaintext_password_and_username_injection_are_rejected(self):
        self.register()
        for changed in ({"passwordHash": "Demo1234!"}, {"username": "root"}, {"username": "r1042; id"}, {"hostname": "../../bad"}):
            payload = {"rentalId": 1042, "username": "r1042", "hostname": "allday-r1042", "passwordHash": HASH}
            payload.update(changed)
            self.assertEqual(self.send("PUT_SNIPPET", payload)["code"], "INVALID_REQUEST")

    def test_settings_are_not_changed_while_vm_is_running(self):
        self.register()
        self.host.change(vms=[{"vmid": 10120, "status": "running"}])
        self.assertEqual(self.snippet()["code"], "VM_NOT_STOPPED")

    def test_symbolic_link_is_never_followed(self):
        if not hasattr(Path, "symlink_to"):
            self.skipTest("No symlinks")
        self.register()
        target = self.root / "unrelated.txt"
        target.write_text("keep")
        path = self.helper.snippets.paths(1042)["user"]
        try:
            path.symlink_to(target)
        except OSError:
            self.skipTest("Windows symlink privilege is unavailable")
        self.assertEqual(self.snippet()["code"], "UNSAFE_PATH")
        self.assertEqual(target.read_text(), "keep")

    def test_bootstrap_is_closed_and_preserves_generation(self):
        self.prepare()
        self.start()
        self.helper.bootstrap()
        self.assertIsNone(self.host.ingress()["target"])
        self.assertEqual(self.helper.store.state()["generation"], 1)
        self.assertIsNone(self.helper.store.state()["owner"])

    def test_new_boot_rejects_commands_until_bootstrap(self):
        self.host.change(bootId="simulation-boot-2")
        self.assertEqual(self.send("READ_STATUS")["code"], "BOOTSTRAP_REQUIRED")
        self.helper.bootstrap()
        self.assertTrue(self.send("READ_STATUS")["ok"])

    def test_fencing_rejects_delayed_previous_generation(self):
        self.prepare()
        self.start()
        self.assertEqual(self.send("DISABLE_INGRESS", generation=0)["code"], "STALE_GENERATION")
        self.assertEqual(self.host.ingress()["target"], "10.70.1.120")

    def test_owner_advance_requires_previous_vm_stopped(self):
        self.prepare()
        self.host.change(vms=[{"vmid": 10121, "status": "running"}])
        result = self.send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 1)
        self.assertEqual(result["code"], "VM_NOT_STOPPED")
        self.assertEqual(self.helper.store.state()["generation"], 0)

    def test_owner_advance_rejects_active_task(self):
        self.prepare()
        self.host.change(tasks=[{"upid": "UPID:test"}])
        result = self.send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 1)
        self.assertEqual(result["code"], "TASK_IN_PROGRESS")

    def test_console_tasks_allow_start_renew_and_verified_cleanup(self):
        self.host.change(tasks=[{"upid": "console-" + kind, "type": kind}
                                for kind in ("vncshell", "vncproxy", "spiceproxy")])
        self.prepare()
        self.start()
        self.assertTrue(self.send("RENEW_INGRESS", {"rentalId": 1042})["ok"])
        status = self.send("READ_STATUS")["result"]
        self.assertEqual((3, 0, 3), (status["activeTaskCount"], status["blockingTaskCount"], status["observationalTaskCount"]))
        self.assertTrue(self.send("DISABLE_INGRESS")["ok"])
        self.host.change(vms=[], volumes={storage: [] for storage in self.config.storage_ids})
        self.assertTrue(self.send("REMOVE_SNIPPET", {"rentalId": 1042})["ok"])
        self.assertEqual("PASS", self.send("VERIFY_CLEANUP", {"rentalId": 1042})["result"]["result"])
        self.assertTrue(self.send("RELEASE_RESOURCE", {"rentalId": 1042})["ok"])

    def test_console_exception_does_not_allow_real_or_unknown_tasks(self):
        self.prepare()
        for kind in ("qmclone", "qmstart", "qmstop", "qmshutdown", "qmdestroy", "vzdump", "qmigrate", "new-task", None):
            with self.subTest(kind=kind):
                self.host.change(tasks=[{"upid": "console", "type": "vncshell"}, {"upid": "mutation", "type": kind}])
                result = self.send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 1)
                self.assertEqual("TASK_IN_PROGRESS", result["code"])
                self.assertEqual(0, self.helper.store.state()["generation"])

    def test_generation_cannot_skip_or_go_back(self):
        self.prepare()
        self.assertEqual(self.send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 2)["code"], "INVALID_REQUEST")

    def test_access_requires_current_owner(self):
        self.prepare()
        self.assertEqual(self.send("APPLY_INGRESS", {"rentalId": 1042})["code"], "NOT_LEASE_OWNER")

    def test_access_requires_exactly_one_running_student_vm(self):
        self.prepare()
        self.send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 1)
        self.host.change(vms=[{"vmid": 10120, "status": "running"}, {"vmid": 10121, "status": "running"}])
        self.assertEqual(self.send("APPLY_INGRESS", {"rentalId": 1042})["code"], "VM_NOT_EXCLUSIVE")
        self.assertIsNone(self.host.ingress()["target"])

    def test_access_requires_ssh_identification(self):
        self.prepare()
        self.send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 1)
        self.host.change(vms=[{"vmid": 10120, "status": "running"}])
        self.assertEqual(self.send("APPLY_INGRESS", {"rentalId": 1042})["code"], "SSH_NOT_READY")

    def test_tampered_snippet_blocks_access(self):
        self.prepare()
        self.send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 1)
        self.host.change(vms=[{"vmid": 10120, "status": "running"}], sshReady=["10.70.1.120"])
        self.helper.snippets.paths(1042)["user"].write_text("modified")
        self.assertEqual(self.send("APPLY_INGRESS", {"rentalId": 1042})["code"], "SNIPPET_VERIFY_FAILED")

    def test_idempotent_apply_returns_receipt_without_deleting_new_connections(self):
        self.prepare()
        result = self.start()
        request = self.request("APPLY_INGRESS", {"rentalId": 1042}, key="same-request")
        self.assertTrue(self.helper.handle(request)["ok"])
        self.host.change(connections={"10.70.1.120": 3})
        response = self.helper.handle(request)
        self.assertTrue(response["replayed"])
        self.assertTrue(response["historicalResult"])
        self.assertEqual(self.host.connections("10.70.1.120"), 3)
        self.assertEqual(result["result"]["ingress"]["mappingCount"], 1)

    def test_same_command_id_different_body_is_rejected(self):
        self.register()
        first = self.request("DISABLE_INGRESS", key="same-id")
        self.assertTrue(self.helper.handle(first)["ok"])
        changed = {**first, "operation": "REMOVE_SNIPPET", "payload": {"rentalId": 1042}}
        self.assertEqual(self.helper.handle(changed)["code"], "COMMAND_ID_CONFLICT")

    def test_crashed_receipt_is_not_executed_blindly(self):
        request = self.request("DISABLE_INGRESS", key="crashed")
        digest = hashlib.sha256(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.helper.store.begin(request["commandId"], digest)
        self.assertEqual(self.helper.handle(request)["code"], "OPERATION_UNCERTAIN")

    def test_disable_closes_before_connection_cleanup(self):
        self.prepare()
        self.start()
        clear = self.host.clear_connections
        def observed_clear(address):
            self.assertIsNone(self.host.ingress()["target"])
            clear(address)
        self.host.clear_connections = observed_clear
        self.host.change(connections={"10.70.1.120": 2})
        response = self.send("DISABLE_INGRESS")
        self.assertTrue(response["ok"])
        self.assertEqual(self.host.connections("10.70.1.120"), 0)

    def test_failed_connection_cleanup_keeps_access_closed_and_prevents_next_owner(self):
        self.prepare()
        self.start()
        clear = self.host.clear_connections
        def failed(address):
            raise HelperError("CONNECTION_CLEANUP_FAILED", "injected failure")
        self.host.clear_connections = failed
        self.assertFalse(self.send("DISABLE_INGRESS")["ok"])
        self.assertIsNone(self.host.ingress()["target"])
        self.host.change(vms=[])
        self.assertEqual(self.send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 1}, 2)["code"], "RECOVERY_REQUIRED")
        self.host.clear_connections = clear
        self.assertTrue(self.send("DISABLE_INGRESS")["ok"])

    def test_unknown_apply_outcome_is_closed_and_requires_recovery(self):
        self.prepare()
        self.send("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 1)
        self.host.change(vms=[{"vmid": 10120, "status": "running"}], sshReady=["10.70.1.120"])
        apply = self.host.set_target
        def lost_response(address=None, lease_seconds=60):
            result = apply(address, lease_seconds)
            if address:
                raise HelperError("HOST_TIMEOUT", "injected response loss")
            return result
        self.host.set_target = lost_response
        self.assertEqual(self.send("APPLY_INGRESS", {"rentalId": 1042})["code"], "HOST_TIMEOUT")
        self.assertIsNone(self.host.ingress()["target"])
        self.assertTrue(self.helper.store.state()["needsRecovery"])
        self.assertEqual(self.send("APPLY_INGRESS", {"rentalId": 1042})["code"], "RECOVERY_REQUIRED")

    def test_cleanup_fails_if_vm_or_volume_or_snippet_remains(self):
        self.prepare()
        self.host.change(vms=[{"vmid": 10120, "status": "stopped"}], volumes={"local": [], "local-lvm": [{"volid": "local-lvm:vm-10120-disk-0", "vmid": 10120}]})
        response = self.send("VERIFY_CLEANUP", {"rentalId": 1042})
        self.assertEqual(response["result"]["result"], "FAIL")
        self.assertEqual(self.send("RELEASE_RESOURCE", {"rentalId": 1042})["code"], "CLEANUP_INCOMPLETE")

    def test_cleanup_unknown_is_never_pass(self):
        self.register()
        def unavailable(storage):
            raise HelperError("HOST_TIMEOUT", "injected storage outage")
        self.host.volumes = unavailable
        result = self.send("VERIFY_CLEANUP", {"rentalId": 1042})
        self.assertEqual(result["result"]["result"], "UNKNOWN")
        self.assertEqual(self.send("RELEASE_RESOURCE", {"rentalId": 1042})["code"], "CLEANUP_INCOMPLETE")

    def test_settings_are_removed_only_after_vm_deleted(self):
        self.prepare()
        self.host.change(vms=[{"vmid": 10120, "status": "stopped"}])
        self.assertEqual(self.send("REMOVE_SNIPPET", {"rentalId": 1042})["code"], "VM_STILL_EXISTS")
        self.host.change(vms=[])
        self.assertTrue(self.send("REMOVE_SNIPPET", {"rentalId": 1042})["ok"])

    def test_release_requires_verified_cleanup_and_allows_reusing_ip_and_vm(self):
        self.prepare()
        self.assertTrue(self.send("REMOVE_SNIPPET", {"rentalId": 1042})["ok"])
        self.assertEqual(self.send("VERIFY_CLEANUP", {"rentalId": 1042})["result"]["result"], "PASS")
        self.assertTrue(self.send("RELEASE_RESOURCE", {"rentalId": 1042})["ok"])
        self.register(rental=1043)

    def test_recovery_state_blocks_releasing_resources(self):
        self.register()
        state = self.helper.store.state()
        state["needsRecovery"] = True
        self.helper.store.save_state(state)
        self.assertEqual(self.send("VERIFY_CLEANUP", {"rentalId": 1042})["result"]["result"], "UNKNOWN")

    def test_twenty_switches_have_one_mapping_and_preserve_new_connections_on_replay(self):
        self.prepare()
        self.prepare(1043, 10121, "10.70.1.121")
        for index in range(20):
            rental, vm, ip = (1042, 10120, "10.70.1.120") if index % 2 == 0 else (1043, 10121, "10.70.1.121")
            self.assertTrue(self.send("DISABLE_INGRESS")["ok"])
            self.host.change(vms=[])
            self.start(rental, vm, ip)
            self.assertEqual(self.host.ingress()["mappingCount"], 1)
            self.assertEqual(self.host.ingress()["ingressRuleCount"], 1)
            self.host.change(connections={ip: 1})
            self.assertTrue(self.send("APPLY_INGRESS", {"rentalId": rental})["ok"])
            self.assertEqual(self.host.connections(ip), 1)

    def test_concurrent_duplicate_commands_are_serialized_and_only_one_executes(self):
        self.prepare()
        request = self.request("PUT_SNIPPET", {"rentalId": 1042, "username": "r1042", "hostname": "allday-r1042", "passwordHash": HASH}, key="parallel")
        def run():
            helper = NodeHelper(self.config, SimulationHost(self.config))
            try:
                return helper.handle(request)
            finally:
                helper.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: run(), range(2)))
        self.assertTrue(all(r["ok"] for r in results), results)
        self.assertEqual(sum(r["replayed"] for r in results), 1)

    def test_kernel_rule_drift_is_detected(self):
        listing = simulated_listing(self.config)
        listing["nftables"].append({"rule": {"comment": "foreign", "expr": [{"accept": None}]}})
        self.host.change(nft=listing)
        self.assertEqual(self.send("READ_STATUS")["code"], "RULES_DRIFT")

    def test_out_of_subnet_kernel_mapping_is_rejected_even_if_the_guard_agrees(self):
        self.host.change(nft=simulated_listing(self.config, "192.0.2.10"))
        self.assertEqual(self.send("READ_STATUS")["code"], "RULES_DRIFT")

    def test_firewall_only_uses_owned_table_and_atomic_set_map_update(self):
        base = base_batch(self.config, True)
        self.assertNotIn("ruleset", json.dumps(base))
        batch = target_batch(self.config, "10.70.1.120")
        self.assertEqual(len(batch["nftables"]), 6)
        self.assertTrue(all("rule" not in json.dumps(x) for x in batch["nftables"]))
        self.assertEqual(inspect_rules(self.config, simulated_listing(self.config, "10.70.1.120"))["target"], "10.70.1.120")

    def test_conntrack_filter_is_scoped_to_old_vm_node_port_and_zone(self):
        args = SystemHost(self.config).connection_args("10.70.1.120", 1)
        self.assertIn("--orig-dst", args)
        self.assertIn("192.0.2.20", args)
        self.assertIn("7540", args)
        self.assertIn("--reply-src", args)
        self.assertIn("10.70.1.120", args)
        self.assertNotIn("-F", args)

    def test_kernel_lease_expiry_blocks_status_and_cannot_be_renewed(self):
        self.prepare()
        with patch("node_helper.host.time.monotonic", return_value=100):
            self.start()
        with patch("node_helper.host.time.monotonic", return_value=161):
            status = self.send("READ_STATUS")["result"]
            self.assertFalse(status["accessEnabled"])
            self.assertEqual(status["ingress"]["target"], "10.70.1.120")
            self.assertEqual(self.send("RENEW_INGRESS", {"rentalId": 1042})["code"], "LEASE_EXPIRED")
            self.assertEqual(self.send("APPLY_INGRESS", {"rentalId": 1042})["code"], "LEASE_EXPIRED")
            self.assertTrue(self.send("DISABLE_INGRESS")["ok"])

    def test_renewal_extends_lease_but_replay_and_repeated_apply_do_not(self):
        self.prepare()
        with patch("node_helper.host.time.monotonic", return_value=100):
            self.start()
            request = self.request("RENEW_INGRESS", {"rentalId": 1042, "leaseSeconds": 60})
        with patch("node_helper.host.time.monotonic", return_value=130):
            self.assertTrue(self.helper.handle(request)["ok"])
            self.host.change(connections={"10.70.1.120": 3})
        with patch("node_helper.host.time.monotonic", return_value=150):
            self.assertTrue(self.helper.handle(request)["replayed"])
            self.assertTrue(self.send("APPLY_INGRESS", {"rentalId": 1042})["ok"])
            self.assertEqual(self.host.ingress()["leaseRemainingSeconds"], 40)
            self.assertEqual(self.host.connections("10.70.1.120"), 3)

    def test_renewal_never_opens_closed_access(self):
        self.prepare()
        self.start()
        self.assertTrue(self.send("DISABLE_INGRESS")["ok"])
        self.assertEqual(self.send("RENEW_INGRESS", {"rentalId": 1042})["code"], "LEASE_NOT_ACTIVE")
        for invalid in (0, True, 121, -1, "60"):
            self.assertEqual(self.send("APPLY_INGRESS", {"rentalId": 1042, "leaseSeconds": invalid})["code"], "INVALID_REQUEST")

    def test_lease_rule_tampering_is_not_accepted_as_valid_access(self):
        for seconds in (0, 121):
            self.host.change(nft=simulated_listing(self.config, "10.70.1.120", seconds))
            self.assertEqual(self.send("READ_STATUS")["code"], "RULES_DRIFT")
        listing = simulated_listing(self.config, "10.70.1.120")
        lease = next(x["set"] for x in listing["nftables"] if x.get("set", {}).get("name") == "access_lease")
        lease["elem"][0]["elem"]["val"] = "10.70.1.121"
        self.host.change(nft=listing)
        self.assertEqual(self.send("READ_STATUS")["code"], "RULES_DRIFT")

    def test_control_revision_is_separate_persistent_and_mandatory_after_activation(self):
        self.prepare()
        request = self.request("ADVANCE_GENERATION", {"rentalId": 1042, "expectedGeneration": 0}, 1)
        request["controlRevision"] = 37
        self.assertTrue(self.helper.handle(request)["ok"])
        self.host.change(vms=[{"vmid": 10120, "status": "running"}], sshReady=["10.70.1.120"])
        opened = self.request("APPLY_INGRESS", {"rentalId": 1042})
        opened["controlRevision"] = 37
        self.assertTrue(self.helper.handle(opened)["ok"])
        closed = self.request("DISABLE_INGRESS")
        closed["controlRevision"] = 38
        self.assertTrue(self.helper.handle(closed)["ok"])
        delayed = {**opened, "commandId": "delayed-old-open"}
        self.assertEqual(self.helper.handle(delayed)["code"], "STALE_CONTROL_REVISION")
        self.assertEqual(self.send("APPLY_INGRESS", {"rentalId": 1042})["code"], "CONTROL_REVISION_REQUIRED")
        self.helper.bootstrap()
        status = self.send("READ_STATUS")["result"]
        self.assertEqual(status["controlRevision"], 38)
        self.assertEqual(status["generation"], 1)

    def test_manager_adapter_runs_revision_37_38_39_across_two_helper_generations(self):
        self.prepare()
        self.prepare(1043, 10121, "10.70.1.121")
        adapter = ManagerAdapter(1, self.helper.handle)
        def invoke(action, revision=None, generation=None, rental=None):
            self.index += 1
            value = {"action": action, "commandId": f"bridge-{self.index}", "serverId": 1}
            if action != "check":
                value.update(controlRevision=revision, helperGeneration=generation)
            if rental:
                value["rentalId"] = rental
            return adapter.handle(value)
        self.assertTrue(invoke("claim", 37, 0, 1042)["ok"])
        self.host.change(vms=[{"vmid": 10120, "status": "running"}], sshReady=["10.70.1.120"])
        self.assertTrue(invoke("open", 37, 1, 1042)["ok"])
        self.assertTrue(invoke("close", 38, 1)["ok"])
        self.assertEqual(invoke("open", 37, 1, 1042)["code"], "STALE_CONTROL_REVISION")
        self.assertEqual(invoke("claim", 39, 1, 1043)["code"], "VM_NOT_STOPPED")
        self.host.change(vms=[])
        self.assertTrue(invoke("claim", 39, 1, 1043)["ok"])
        self.host.change(vms=[{"vmid": 10121, "status": "running"}], sshReady=["10.70.1.121"])
        self.assertTrue(invoke("open", 39, 2, 1043)["ok"])
        self.assertEqual(invoke("close", 38, 1)["code"], "STALE_GENERATION")
        self.assertTrue(invoke("check")["helperResponse"]["result"]["accessEnabled"])


if __name__ == "__main__":
    unittest.main()
