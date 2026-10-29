"""Exercise the full helper contract with fake hardware in a new local directory."""
import json
from pathlib import Path
import uuid

from node_helper.config import Config
from node_helper.files import write_json
from node_helper.host import SimulationHost
from node_helper.service import NodeHelper


def main():
    root = Path(__file__).resolve().parent
    output = root / ".runtime" / "demos" / uuid.uuid4().hex[:12]
    output.mkdir(parents=True)
    values = json.loads((root / "config/dev.json").read_text())
    values.update(stateDirectory=str(output / "state"), snippetDirectory=str(output / "snippets"))
    write_json(output / "config.json", values)
    config = Config.load(output / "config.json")
    host = SimulationHost(config)
    helper = NodeHelper(config, host)
    responses = []
    try:
        responses.append({"operation": "BOOTSTRAP", "result": helper.bootstrap()})
        def send(op, payload=None, generation=None):
            request = {"schemaVersion": 1, "commandId": f"demo-{len(responses)}", "serverId": 1,
                       "operation": op, "generation": helper.store.state()["generation"] if generation is None else generation,
                       "payload": payload or {}}
            response = helper.handle(request)
            responses.append(response)
            if not response["ok"]:
                raise RuntimeError(f"Demo failed: {response['code']}")
            return response
        for rental, vm, ip in ((1042, 10120, "10.70.1.120"), (1043, 10121, "10.70.1.121")):
            send("REGISTER_RESOURCE", {"rentalId": rental, "vmId": vm, "vmIp": ip, "volumeIds": [f"local-lvm:vm-{vm}-disk-0"]})
            send("PUT_SNIPPET", {"rentalId": rental, "username": f"r{rental}", "hostname": f"allday-r{rental}",
                                  "passwordHash": "$6$demoOnlySalt$" + "A" * 86})
        for index in range(20):
            rental, vm, ip = (1042, 10120, "10.70.1.120") if index % 2 == 0 else (1043, 10121, "10.70.1.121")
            send("DISABLE_INGRESS")
            host.change(vms=[])
            old = helper.store.state()["generation"]
            send("ADVANCE_GENERATION", {"rentalId": rental, "expectedGeneration": old}, old + 1)
            host.change(vms=[{"vmid": vm, "status": "running"}], sshReady=[ip])
            send("APPLY_INGRESS", {"rentalId": rental})
            host.change(connections={ip: 1})
            send("APPLY_INGRESS", {"rentalId": rental})
            if host.connections(ip) != 1:
                raise RuntimeError("The new student's connection was cleared.")
            send("RENEW_INGRESS", {"rentalId": rental})
        send("DISABLE_INGRESS")
        host.change(vms=[], volumes={x: [] for x in config.storage_ids})
        for rental in (1042, 1043):
            send("REMOVE_SNIPPET", {"rentalId": rental})
            send("RELEASE_RESOURCE", {"rentalId": rental})
        write_json(output / "report.json", {"mode": "simulation", "switchCount": 20, "responses": responses})
        print(json.dumps({"ok": True, "mode": "simulation", "switchCount": 20, "report": str(output / "report.json")}, ensure_ascii=True))
    finally:
        helper.close()


if __name__ == "__main__":
    main()
