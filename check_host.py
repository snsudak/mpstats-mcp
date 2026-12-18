"""Read-only check on a Dokploy Docker Swarm manager. No keys or private URLs printed."""
import json
import re
import subprocess
import sys


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=20,
                                   stderr=subprocess.DEVNULL).strip()


def domains(labels):
    hosts = set()
    for key, value in labels.items():
        if key.startswith("traefik.http.routers.") and key.endswith(".rule"):
            for name in re.findall(r"Host\(`([a-zA-Z0-9.-]+)`\)", value):
                hosts.add(name.lower())
    return sorted(hosts)


def probe():
    rows = docker("service", "ls", "--format", "{{.Name}}").splitlines()
    names = [name for name in rows if re.fullmatch(r"[a-zA-Z0-9_.-]*mpstats[a-zA-Z0-9_.-]*", name, re.I)]
    if not names:
        print("No MPSTATS service found")
        return 2
    ok = True
    for name in names:
        labels = json.loads(docker("service", "inspect", "--format", "{{json .Spec.Labels}}", name)) or {}
        hosts = domains(labels)
        print(name, "HTTPS host(s)", ", ".join(hosts) or "not found")
        containers = docker("ps", "--filter", "label=com.docker.swarm.service.name=" + name,
                            "--format", "{{.ID}}").splitlines()
        if len(containers) != 1 or not re.fullmatch("[a-f0-9]+", containers[0]):
            print("Expected one local container. Skipped quota check.")
            ok = False
            continue
        result = docker("exec", "-i", containers[0], "python", "-c", CHECK)
        if result == "QUOTA_OK":
            print("MPSTATS quota endpoint returned JSON")
        else:
            print("MPSTATS quota endpoint unverified")
            ok = False
    return 0 if ok else 1


# The key stays inside the running container. Do not follow redirects.
CHECK = """
import json, os, httpx
try:
    token = os.environ.get("MPSTATS_TOKEN", "").strip()
    if not token:
        raise ValueError()
    response = httpx.get("https://mpstats.io/api/user/report_api_limit",
        headers={"X-Mpstats-TOKEN":token}, follow_redirects=False, timeout=15)
    payload = response.json()
    if response.status_code == 200 and isinstance(payload, dict) and payload and not payload.get("error"):
        print("QUOTA_OK")
except Exception:
    print("FAILED")
"""


if __name__ == "__main__":
    try:
        sys.exit(probe())
    except Exception:
        sys.exit("Unable to check service. Verify Docker access on the server.")
