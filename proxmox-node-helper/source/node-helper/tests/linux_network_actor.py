"""A test-only TCP endpoint/client in a child network namespace."""
import json
import os
import socket
import subprocess
import sys
import threading


def command(args):
    subprocess.run(["/usr/sbin/ip", *args], check=True, capture_output=True, timeout=5)


def serve(listener, name):
    def echo(stream):
        try:
            stream.sendall(f"SSH-2.0-{name}\r\n".encode())
            with stream.makefile("rb") as reader:
                while data := reader.readline():
                    stream.sendall(name.encode() + b":" + data)
        except OSError:
            pass
        finally:
            stream.close()
    while True:
        stream, _ = listener.accept()
        threading.Thread(target=echo, args=(stream,), daemon=True).start()


def main():
    print(os.getpid(), flush=True)
    config = json.loads(sys.stdin.readline())
    command(["link", "set", "lo", "up"])
    command(["address", "add", config["address"], "dev", "peer"])
    command(["link", "set", "peer", "up"])
    command(["route", "add", "default", "via", config["gateway"]])
    for address in config.get("extraAddresses", []):
        command(["address", "add", address, "dev", "lo"])
    for address, port in config["listeners"]:
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((address, port))
        listener.listen()
        threading.Thread(target=serve, args=(listener, config["name"]), daemon=True).start()
    print("READY", flush=True)
    streams = {}
    for line in sys.stdin:
        request = json.loads(line)
        try:
            if request["op"] == "connect":
                stream = socket.create_connection((request["host"], request["port"]), timeout=1)
                stream.settimeout(1)
                streams[request["id"]] = stream
                result = stream.recv(255).decode()
            else:
                stream = streams[request["id"]]
                stream.sendall((request["text"] + "\n").encode())
                result = stream.recv(255).decode()
                if not result:
                    raise OSError("closed")
            print(json.dumps({"ok": True, "value": result}), flush=True)
        except OSError:
            print(json.dumps({"ok": False}), flush=True)


if __name__ == "__main__":
    main()

