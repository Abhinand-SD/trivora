#!/usr/bin/env python3
"""Usage: inject.py <cpu|latency|leak|crash|baddeploy> <gateway|orders|payments> [value]. Needs the stack up (ports 8000-8002)."""
import sys, urllib.request

PORTS = {"gateway": 8000, "orders": 8001, "payments": 8002}
kind, svc = sys.argv[1], sys.argv[2]
val = sys.argv[3] if len(sys.argv) > 3 else None
if kind == "baddeploy":  # redeploy the service on the broken image tag (needs ./setup.sh to have run)
    import os, subprocess
    # compose can't swap a container the ops brain recreated through the Docker API (name conflict), so remove it by name first
    subprocess.call(["docker", "rm", "-f", f"{os.path.basename(os.getcwd()).lower()}-{svc}-1"], stdout=subprocess.DEVNULL)
    sys.exit(subprocess.call(["docker", "compose", "up", "-d", "--no-deps", svc], env={**os.environ, f"{svc.upper()}_TAG": "bad"}))
q = {"cpu": "seconds", "latency": "ms", "leak": "mb"}.get(kind)
url = f"http://localhost:{PORTS[svc]}/chaos/{kind}" + (f"?{q}={val}" if q and val else "")
print(urllib.request.urlopen(urllib.request.Request(url, method="POST")).read().decode())
