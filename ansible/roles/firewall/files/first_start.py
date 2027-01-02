"""Starts the OPNsense VM and answers its one question: where to read settings from."""
import re
import socket
import subprocess
import sys
import time

vm = sys.argv[1]
subprocess.run(["qm", "start", vm], check=True)
console = socket.socket(socket.AF_UNIX)
console.connect(f"/var/run/qemu-server/{vm}.serial0")
console.settimeout(1)
seen = ""


def wait_for(text, seconds):
    global seen
    end = time.time() + seconds
    while time.time() < end:
        try:
            seen += console.recv(4096).decode(errors="replace")
        except socket.timeout:
            pass
        found = re.search(text, seen)
        if found:
            seen = seen[found.end():]
            return
    print(seen[-3000:])
    sys.exit(f"Never saw: {text}")


wait_for("start the configuration importer", 180)
console.sendall(b" ")
wait_for("Select device to import from", 60)
console.sendall(b"cd0\n")
wait_for(r"Restoring config\.xml\.\.\.done", 60)
wait_for("login:", 400)
print("The firewall is up.")
