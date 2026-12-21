#!/usr/bin/python3 -I
"""Renew the public relay's peer certificates on its own node (ADR 0544).

relay-renew.timer runs this every day. Each relay instance (stack imprint: relay-a,
relay-b, relay-c) holds a 90-day certificate from the CA in /root/relay-pki/current,
which was made on this node and never leaves it. A certificate with fewer than 30
days left, or from another CA, is replaced: the script issues a new one with the
relay image's own `relay pki` command, stores it as new Docker secrets and restarts
that one instance (stop-first), then waits until every instance sees the other two
again before it touches the next.

Trust moves in safe steps. An instance takes the bundle in trust.crt only when that
bundle still accepts the certificates the others present, and presents a new
certificate only when every other instance already trusts its CA. So a new CA is
first added to every instance's trust, then issues their certificates, and is left
as the only trusted CA once all three present one of its certificates. When the CA
has fewer than 180 days left the script makes the next one and moves to it the same way.

After each restart it writes the secret names into the stack file, so a later
`docker stack deploy` keeps what runs, and at the end it removes the secrets no
service uses any more. It shares relay-deploy.sh's lock, so a release and a renewal
never overlap.

  relay-renew.py              renew what is due (what the timer runs)
  relay-renew.py status       how each certificate and the CA stand, as JSON
  relay-renew.py init CA.crt  make this node's first CA; trust it beside the given CA
                              certificates until every instance has moved to it

The copy in the repository (docker/relay-host/) mirrors /root/stacks/relay-renew.py.
"""
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

STACK = os.environ.get("RELAY_STACK", "imprint")
MEMBERS = os.environ.get("RELAY_MEMBERS", "a b c").split()
PREFIX = os.environ.get("RELAY_SECRET_PREFIX", "relay")
PKI = Path(os.environ.get("RELAY_PKI", "/root/relay-pki"))
STACK_FILE = Path(os.environ.get("RELAY_STACK_FILE", "/root/stacks/imprint-relay.yml"))
CLUSTER = os.environ.get("RELAY_CLUSTER", "relays.internal")
RENEW_DAYS = float(os.environ.get("RELAY_RENEW_DAYS", "30"))
CA_ROLL_DAYS = float(os.environ.get("RELAY_CA_ROLL_DAYS", "180"))
LOCK = os.environ.get("RELAY_LOCK", "/run/relay-deploy.lock")

TRUST = PKI / "trust.crt"  # the bundle every instance should trust
CURRENT = PKI / "current"  # link to the CA that issues new certificates
STATUS = PKI / "status.json"  # the last renewal run
WORK = PKI / "work"  # certificates being issued
ISSUED = PKI / "issued"  # public copies of the certificates handed out
TARGETS = {"trust": "ca.crt", "cert": "peer.crt", "key": "peer.key"}
RENEWED = set()  # members that got a certificate in this run: not due again by date
MANAGED = re.compile(
    rf"{re.escape(PREFIX)}-(trust-[0-9a-f]{{12}}|ca-v\d+|({'|'.join(map(re.escape, MEMBERS))})-(cert|key)-v\d+)"
)
PEM = re.compile(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", re.S)


class Failure(Exception):
    pass


def log(message):
    print(message, flush=True)


def now():
    return dt.datetime.now(dt.timezone.utc)


def run(*args, input_text=None):
    result = subprocess.run(args, input=input_text, capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise Failure(f"{' '.join(args[:4])}: {(result.stderr or result.stdout).strip()}")
    return result.stdout


def read(path):
    return Path(path).read_text(encoding="utf-8")


def write_atomic(path, text, mode=0o644):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def certs(pem):
    return [c + "\n" for c in PEM.findall(pem)]


def service(member):
    return f"{STACK}_relay-{member}"


# --- what runs ------------------------------------------------------------------------

def container(member):
    ids = run("docker", "ps", "-q", "--filter", f"label=com.docker.swarm.service.name={service(member)}",
              "--filter", "status=running").split()
    if len(ids) != 1:
        raise Failure(f"{service(member)} has {len(ids)} running tasks")
    return ids[0]


def task_file(member, path):
    return run("docker", "exec", container(member), "cat", path)


def presented(member):
    """(trusted bundle, certificate) of the member's running task."""
    return task_file(member, "/run/secrets/ca.crt"), task_file(member, "/run/secrets/peer.crt")


def health(member):
    try:
        return json.loads(run("docker", "exec", container(member), "wget", "-qO-", "-T", "3",
                              "http://127.0.0.1:8430/health"))
    except (Failure, ValueError):
        return {}


def describe():
    return ", ".join(f"{m}: peers {health(m).get('peers', 'no answer')}" for m in MEMBERS)


def wait_whole(seconds=180):
    want = len(MEMBERS) - 1
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if all(h.get("status") == "ok" and h.get("peers") == want for h in map(health, MEMBERS)):
            return
        time.sleep(3)
    raise Failure(f"the instances do not all see each other: {describe()}")


def spec(member):
    return json.loads(run("docker", "service", "inspect", service(member)))[0]["Spec"]


def secret_refs(member):
    refs = {r["File"]["Name"]: r for r in spec(member)["TaskTemplate"]["ContainerSpec"].get("Secrets") or []}
    missing = [t for t in TARGETS.values() if t not in refs]
    if missing:
        raise Failure(f"{service(member)} mounts no {', '.join(missing)}")
    return {kind: refs[target] for kind, target in TARGETS.items()}


def secret_exists(name):
    return subprocess.run(["docker", "secret", "inspect", name], capture_output=True).returncode == 0


# --- certificates ---------------------------------------------------------------------

def tmpfile(text):
    fd, path = tempfile.mkstemp(dir=WORK)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def accepts(bundle, certificate):
    """Would an instance trusting `bundle` accept a peer presenting `certificate`?"""
    chain = certs(certificate)
    if not chain or not certs(bundle):
        return False
    paths = [tmpfile(bundle), tmpfile(chain[0])]
    args = ["openssl", "verify", "-CAfile", paths[0]]
    if len(chain) > 1:
        paths.append(tmpfile("".join(chain[1:])))
        args += ["-untrusted", paths[2]]
    try:
        return subprocess.run(args + [paths[1]], capture_output=True).returncode == 0
    finally:
        for path in paths:
            os.unlink(path)


def days_left(pem):
    out = run("openssl", "x509", "-noout", "-enddate", "-dateopt", "iso_8601", input_text=certs(pem)[0])
    end = dt.datetime.strptime(out.strip().split("=", 1)[1], "%Y-%m-%d %H:%M:%SZ")
    return (end.replace(tzinfo=dt.timezone.utc) - now()).total_seconds() / 86400


def current_ca():
    if not CURRENT.is_symlink() or not TRUST.exists():
        raise Failure(f"no CA on this node yet: run {sys.argv[0]} init")
    return CURRENT.resolve()


def pki_tool(*args):
    """The relay image's own `relay pki` command, on PKI mounted at /pki."""
    image = spec(MEMBERS[0])["TaskTemplate"]["ContainerSpec"]["Image"]
    run("docker", "run", "--rm", "--network", "none", "--read-only", "--user", "0:0",
        "-v", f"{PKI}:/pki", "--entrypoint", "/usr/local/bin/imprint", image, "relay", "pki", *args)


def make_ca():
    name = "ca-" + now().strftime("%Y%m%d-%H%M%S")
    if (PKI / name).exists():
        raise Failure(f"{PKI / name} exists already")
    pki_tool("init", f"/pki/{name}")
    os.chmod(PKI / name / "ca.key", 0o600)
    link = PKI / "current.tmp"
    if link.is_symlink():
        link.unlink()
    link.symlink_to(name)
    os.replace(link, CURRENT)
    log(f"made the CA {name}, valid for {days_left(read(PKI / name / 'ca.crt')):.0f} days")
    return PKI / name


def issue(member, ca):
    out = WORK / f"{member}-{now().strftime('%Y%m%dT%H%M%S%f')}"
    pki_tool("issue", f"/pki/{ca.name}", CLUSTER, f"relay-{member}.internal", f"/pki/{out.relative_to(PKI)}")
    return out


# --- one instance ---------------------------------------------------------------------

def swap(ref, name):
    f = ref["File"]
    return ["--secret-rm", ref["SecretName"], "--secret-add",
            f"source={name},target={f['Name']},uid={f['UID']},gid={f['GID']},mode=0{f['Mode']:o}"]


def next_version(member, current_name):
    found = re.fullmatch(rf"{re.escape(PREFIX)}-{re.escape(member)}-cert-v(\d+)", current_name)
    n = int(found.group(1)) + 1 if found else 1
    while (secret_exists(f"{PREFIX}-{member}-cert-v{n}") or secret_exists(f"{PREFIX}-{member}-key-v{n}")
           or (ISSUED / f"{member}-v{n}").exists()):
        n += 1
    return n


def apply(member, refs, trust, fresh):
    args, wanted, said = [], {}, []
    if trust:
        name = f"{PREFIX}-trust-{hashlib.sha256(''.join(certs(trust)).encode()).hexdigest()[:12]}"
        if not secret_exists(name):
            path = tmpfile(trust)
            try:
                run("docker", "secret", "create", name, path)
            finally:
                os.unlink(path)
        args += swap(refs["trust"], name)
        wanted["trust"] = name
        said.append(f"trust {name}")
    if fresh:
        n = next_version(member, refs["cert"]["SecretName"])
        for kind, file in (("cert", "peer.crt"), ("key", "peer.key")):
            name = f"{PREFIX}-{member}-{kind}-v{n}"
            run("docker", "secret", "create", name, str(fresh / file))
            args += swap(refs[kind], name)
            wanted[kind] = name
        said.append(f"certificate v{n} until {(now() + dt.timedelta(days=days_left(read(fresh / 'peer.crt')))):%Y-%m-%d}")
    log(f"{service(member)}: restarting with {' and '.join(said)}")
    try:
        run("docker", "service", "update", "--quiet", "--detach=false", *args, service(member))
    except Failure as e:
        raise Failure(f"{service(member)}: the update failed: {e}") from e
    live = secret_refs(member)  # Swarm reports success after a rollback too
    if any(live[kind]["SecretName"] != name for kind, name in wanted.items()):
        raise Failure(f"{service(member)}: Swarm rolled the update back")
    wait_whole()
    if fresh:
        (fresh / "peer.key").unlink()  # Swarm holds it now
        fresh.rename(ISSUED / f"{member}-v{n}")
        RENEWED.add(member)
    sync_stack_file()
    log(f"{service(member)}: back, and every instance sees the other {len(MEMBERS) - 1}")


def step(member, ca):
    """Move one instance as far towards trust.crt and a fresh certificate as is safe."""
    refs = secret_refs(member)
    running = {m: presented(m) for m in MEMBERS}
    my_trust, my_cert = running[member]
    others = [m for m in MEMBERS if m != member]
    want_trust = read(TRUST)
    due = not accepts(read(ca / "ca.crt"), my_cert) or (member not in RENEWED and days_left(my_cert) < RENEW_DAYS)
    fresh = issue(member, ca) if due else None
    fresh_cert = read(fresh / "peer.crt") if fresh else None
    options = [(want_trust, fresh_cert), (my_trust, fresh_cert)] if fresh else []
    options.append((want_trust, None))
    for trust, cert in options:
        new_trust = None if certs(trust) == certs(my_trust) else trust
        if new_trust is None and cert is None:
            continue
        if not accepts(trust, cert or my_cert):
            continue  # an instance checks its own certificate when it starts
        if new_trust and not all(accepts(new_trust, running[m][1]) for m in others):
            continue
        if cert and not all(accepts(running[m][0], cert) for m in others):
            continue
        apply(member, refs, new_trust, fresh if cert else None)
        if fresh and not cert:
            shutil.rmtree(fresh)
        return True
    if fresh:
        shutil.rmtree(fresh)
        log(f"{service(member)}: its new certificate waits until the others trust {ca.name}")
    return False


# --- the run --------------------------------------------------------------------------

def converge(ca):
    for _ in range(6):
        changed = [m for m in MEMBERS if step(m, ca)]
        if not changed:
            return
    raise Failure("the instances still change after six passes")


def narrow(ca):
    """Once every instance presents a certificate from the current CA, trust only it."""
    ca_pem = read(ca / "ca.crt")
    if certs(read(TRUST)) == certs(ca_pem):
        return False
    if all(accepts(ca_pem, presented(m)[1]) for m in MEMBERS):
        write_atomic(TRUST, ca_pem)
        log(f"every instance presents a certificate from {ca.name}: trust.crt now holds only it")
        for old in PKI.glob("ca-*"):  # their keys can no longer sign anything trusted
            if old.is_dir() and old.resolve() != ca:
                shutil.rmtree(old)
                log(f"deleted the old CA {old.name}")
        return True
    return False


def sync_stack_file():
    """Write the secrets each instance runs with into the stack file."""
    live = {f"relay-{m}": secret_refs(m) for m in MEMBERS}
    lines = read(STACK_FILE).split("\n")
    section = svc = None
    for i, line in enumerate(lines):
        if re.match(r"[^\s#]", line):
            section, svc = line.split(":")[0], None
            continue
        found = re.match(r"  ([\w.-]+):", line)
        if section == "services" and found:
            svc = found.group(1)
        elif section == "services" and svc in live:
            for kind, target in TARGETS.items():
                lines[i] = re.sub(rf"(source: )[\w.-]+(, target: {re.escape(target)}\b)",
                                  rf"\g<1>{live[svc][kind]['SecretName']}\g<2>", lines[i])
    text = "\n".join(lines)
    used = set(re.findall(r"source: ([\w.-]+),", text))
    # Top-level secrets: declare exactly the managed names a service mounts.
    start = next(i for i, line in enumerate(lines) if line.rstrip() == "secrets:")
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"[^\s#]", lines[i])), len(lines))
    block, i = [], start + 1
    while i < end:  # the managed declarations are written again below, in order
        found = re.match(r"  ([\w.-]+):\s*$", lines[i])
        if found and MANAGED.fullmatch(found.group(1)):
            i += 1
            while i < end and lines[i].startswith("    "):
                i += 1
            continue
        block.append(lines[i])
        i += 1
    managed = sorted((n for n in used if MANAGED.fullmatch(n)), key=lambda n: ("-trust-" not in n, n))
    new = [f"  {n}:\n    external: true" for n in managed]
    text = "\n".join(lines[:start + 1] + new + block + lines[end:])
    try:
        import yaml
    except ImportError:
        yaml = None
    if yaml:
        data = yaml.safe_load(text)
        for name, refs in live.items():
            mounted = {s["target"]: s["source"] for s in data["services"][name]["secrets"]}
            if any(mounted.get(TARGETS[k]) != r["SecretName"] for k, r in refs.items()):
                raise Failure(f"{STACK_FILE} would not name what {name} runs; left unchanged")
        if not all(s["source"] in data["secrets"] for svc_ in data["services"].values()
                   for s in svc_.get("secrets", [])):
            raise Failure(f"{STACK_FILE} would mount an undeclared secret; left unchanged")
    if text != read(STACK_FILE):
        write_atomic(STACK_FILE, text)


def remove_unused_secrets():
    """Only after a whole run: the stack file's names stay even when no service runs."""
    used = set(re.findall(r"source: ([\w.-]+),", read(STACK_FILE)))
    for sid in run("docker", "service", "ls", "-q").split():
        refs = json.loads(run("docker", "service", "inspect", sid))[0]["Spec"]["TaskTemplate"]["ContainerSpec"]
        used |= {r["SecretName"] for r in refs.get("Secrets") or []}
    for name in run("docker", "secret", "ls", "--format", "{{.Name}}").split():
        if MANAGED.fullmatch(name) and name not in used:
            try:
                run("docker", "secret", "rm", name)
                log(f"removed the unused secret {name}")
            except Failure as e:
                log(f"kept {name}: {e}")


def renew():
    for m in MEMBERS:
        secret_refs(m)
    ca = current_ca()
    for leftover in WORK.iterdir():  # from a run that stopped halfway
        shutil.rmtree(leftover) if leftover.is_dir() else leftover.unlink()
    wait_whole(120)
    if days_left(read(ca / "ca.crt")) < CA_ROLL_DAYS:
        log(f"{ca.name} has fewer than {CA_ROLL_DAYS:.0f} days left")
        ca = make_ca()
        write_atomic(TRUST, read(TRUST) + read(ca / "ca.crt"))
    converge(ca)
    if narrow(ca):
        converge(ca)
    for m in MEMBERS:
        cert = presented(m)[1]
        if not accepts(read(ca / "ca.crt"), cert) or (m not in RENEWED and days_left(cert) < RENEW_DAYS):
            raise Failure(f"{service(m)} still presents a certificate that is due")
    sync_stack_file()
    left = min(days_left(presented(m)[1]) for m in MEMBERS)
    log(f"every instance presents a certificate from {ca.name}; the first ends in {left:.0f} days")


def status():
    report = {"checked": now().isoformat(timespec="seconds"), "members": {}}
    try:
        ca = current_ca()
        ca_pem = read(ca / "ca.crt")
        report["ca"] = {"name": ca.name, "days_left": round(days_left(ca_pem), 1)}
        report["trusted_cas"] = len(certs(read(TRUST)))
    except Failure as e:
        report["ca"], ca_pem = {"error": str(e)}, None
    for m in MEMBERS:
        try:
            cert = presented(m)[1]
            report["members"][m] = {"days_left": round(days_left(cert), 1),
                                    "from_current_ca": bool(ca_pem) and accepts(ca_pem, cert),
                                    "peers": health(m).get("peers")}
        except Failure as e:
            report["members"][m] = {"error": str(e)}
    report["last_run"] = json.loads(read(STATUS)) if STATUS.exists() else None
    print(json.dumps(report, indent=2))


def locked():
    fd = os.open(LOCK, os.O_WRONLY | os.O_CREAT, 0o600)
    end = time.monotonic() + 900
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            if time.monotonic() > end:
                raise Failure("a relay deploy or renewal still runs")
            time.sleep(5)


def main(argv):
    command = argv[1] if len(argv) > 1 else "renew"
    if command not in ("renew", "status", "init") or (command == "init") != (len(argv) > 2):
        print(__doc__, file=sys.stderr)
        return 2
    os.umask(0o077)
    for path in (PKI, WORK, ISSUED):
        path.mkdir(mode=0o700, exist_ok=True)
    if command == "status":
        status()
        return 0
    locked()
    if command == "init":
        if CURRENT.exists() or TRUST.exists():
            raise Failure(f"{PKI} has a CA already")
        keep = "".join(c for path in argv[2:] for c in certs(read(path)))
        if not keep:
            raise Failure("no CA certificate in " + " ".join(argv[2:]))
        ca = make_ca()
        write_atomic(TRUST, keep + read(ca / "ca.crt"))
        log(f"trust.crt holds {len(certs(read(TRUST)))} CA certificates; the next renewal moves every instance to {ca.name}")
        return 0
    started, ok, error = now(), False, None
    try:
        renew()
        ok = True
        try:
            remove_unused_secrets()
        except Failure as e:
            log(f"could not tidy the secrets: {e}")
    except Failure as e:
        error = str(e)
        log(f"renewal stopped: {error}")
    finally:
        write_atomic(STATUS, json.dumps({"at": started.isoformat(timespec="seconds"), "ok": ok, "error": error}) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Failure as e:
        log(str(e))
        sys.exit(1)
