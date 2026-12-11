#!/usr/bin/env bash
# DrogoVault restore - one command to restore a DrogoVault backup on any Linux server.
#
#   bash drogovault-restore.sh BACKUP.tar.zst.age --identity key.txt     # decrypt + restore
#   bash drogovault-restore.sh ./extracted-folder                        # already decrypted (e.g. by Windows)
#   options: --target NAME=TARGET (repeatable)  --only NAME  --list  --yes  --keep-extracted DIR
#
# TARGET: postgres/mysql/mongo/redis URL, sqlite file path, redis data dir.
#         Prefix with docker:CONTAINER: to run the restore tool inside a container,
#         e.g. --target main=docker:app-db:postgresql://app:pw@localhost/app
# Without --target the script uses the same database configured in /etc/drogovault-agent
# on this server (if present) or asks interactively.
set -euo pipefail
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
read -r -d '' DV_RESTORE_PY <<'PYEOF' || true
import argparse, contextlib, datetime as dt, hashlib, json, os, shutil, subprocess, sys, tempfile, urllib.parse
from pathlib import Path

AGENT_CFG = Path(os.environ.get("DV_AGENT_CONFIG_DIR", "/etc/drogovault-agent")) / "config.json"

def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr); sys.exit(2)

def redact(s):
    import re
    return re.sub(r"(://)([^/@\s:]+)(:[^/@\s]*)?@", r"\1***@", str(s))

def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""): h.update(c)
    return h.hexdigest()

def parse_env_file(path):
    out = {}
    for raw in Path(path).read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        if line.startswith("export "): line = line[7:].strip()
        k, v = line.split("=", 1); k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"": v = v[1:-1]
        out[k] = v
    return out

def parse_url(url):
    u = urllib.parse.urlsplit(url)
    qs = dict(urllib.parse.parse_qsl(u.query))
    return {"scheme": u.scheme.split("+", 1)[0], "user": urllib.parse.unquote(u.username or ""),
            "password": urllib.parse.unquote(u.password or ""), "host": qs.get("host") or u.hostname or "",
            "port": str(u.port or ""), "database": urllib.parse.unquote(u.path.lstrip("/")), "query": qs}

def agent_target(name):
    if not AGENT_CFG.exists(): return None
    try: cfg = json.loads(AGENT_CFG.read_text())
    except Exception: return None
    for d in cfg.get("databases", []):
        if d["name"] != name: continue
        url = d.get("url") or (parse_env_file(d["env_file"]).get(d["env_var"], "") if d.get("env_file") and d.get("env_var") else "")
        if d["type"] == "sqlite": url = d.get("path", "")
        if not url and d.get("database"):
            pw = Path(d["password_file"]).read_text().strip() if d.get("password_file") else ""
            scheme = "postgresql" if d["type"] == "postgres" else "mysql"
            auth = urllib.parse.quote(d.get("user", "")) + (":" + urllib.parse.quote(pw) if pw else "")
            url = f"{scheme}://{auth}@{d.get('host') or 'localhost'}{':' + str(d['port']) if d.get('port') else ''}/{d['database']}"
        if d.get("docker_container"): url = f"docker:{d['docker_container']}:{url}"
        return url or None
    return None

def split_docker(target):
    if target.startswith("docker:"):
        _, container, rest = target.split(":", 2)
        return container, rest
    return None, target

def run(cmd, env=None, stdin=None):
    e = dict(os.environ); e.update(env or {})
    print("  $ " + redact(" ".join(cmd)))
    p = subprocess.run(cmd, env=e, stdin=stdin)
    if p.returncode != 0: die(f"{cmd[0]} exited with {p.returncode}")

def dexec(container, env=None, interactive=True):
    c = ["docker", "exec"] + (["-i"] if interactive else [])
    for k, v in (env or {}).items(): c += ["-e", f"{k}={v}"]
    return c + [container]

def restore_postgres(f, target):
    container, url = split_docker(target)
    p = parse_url(url)
    env = {"PGPASSWORD": p["password"]} if p["password"] else {}
    args = ["pg_restore", "--clean", "--if-exists", "--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction"]
    for flag, key in (("--host", "host"), ("--port", "port"), ("--username", "user")):
        if p[key]: args += [flag, p[key]]
    args += ["--dbname", p["database"]]
    if container:
        with open(f, "rb") as fh: run(dexec(container, env) + args, stdin=fh)
    else:
        run(args + [str(f)], env=env)

def restore_mysql(f, target, workdir):
    container, url = split_docker(target)
    p = parse_url(url)
    conn = []
    for flag, key in (("--host", "host"), ("--port", "port"), ("--user", "user")):
        if p[key]: conn += [flag, p[key]]
    if container:
        env = {"MYSQL_PWD": p["password"]} if p["password"] else {}
        with open(f, "rb") as fh: run(dexec(container, env) + ["mysql"] + conn + [p["database"]], stdin=fh)
    else:
        extra = workdir / ".my.cnf"
        fd = os.open(extra, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh: fh.write("[client]\n" + (f"password=\"{p['password']}\"\n" if p["password"] else ""))
        try:
            with open(f, "rb") as fh: run(["mysql", f"--defaults-extra-file={extra}"] + conn + [p["database"]], stdin=fh)
        finally: extra.unlink()

def restore_sqlite(f, target):
    container, path = split_docker(target)
    if container:
        run(["docker", "cp", str(f), f"{container}:{path}"]); return
    dest = Path(path)
    if dest.exists():
        bak = dest.with_name(dest.name + ".pre-restore-" + dt.datetime.now().strftime("%Y%m%d%H%M%S"))
        shutil.copy2(dest, bak); print(f"  previous db saved as {bak}")
        for sfx in ("-wal", "-shm"):
            side = Path(str(dest) + sfx)
            if side.exists(): side.unlink()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(f, dest)
    print("  NOTE: restart the application so it reopens the database file.")

def restore_mongo(f, target, workdir):
    container, url = split_docker(target)
    if container:
        with open(f, "rb") as fh: run(dexec(container) + ["mongorestore", f"--uri={url}", "--archive", "--gzip", "--drop"], stdin=fh)
    else:
        conf = workdir / ".mongo.yaml"
        fd = os.open(conf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh: fh.write(f"uri: {json.dumps(url)}\n")
        try: run(["mongorestore", f"--config={conf}", f"--archive={f}", "--gzip", "--drop"])
        finally: conf.unlink()

def restore_redis(f, target):
    container, path = split_docker(target)
    if container:
        run(["docker", "cp", str(f), f"{container}:{path or '/data'}/dump.rdb"])
        print(f"  NOTE: now run: docker restart {container}   (make sure appendonly is off or remove the AOF dir first)")
        return
    d = Path(path)
    if not d.is_dir(): die("redis target must be the redis data directory (e.g. /var/lib/redis)")
    dest = d / "dump.rdb"
    print("  NOTE: stop redis BEFORE this step, otherwise it overwrites dump.rdb on shutdown.")
    if dest.exists(): shutil.copy2(dest, d / ("dump.rdb.pre-restore-" + dt.datetime.now().strftime("%Y%m%d%H%M%S")))
    shutil.copy2(f, dest)
    with contextlib.suppress(Exception): shutil.chown(dest, "redis", "redis")
    print("  done - start redis again (systemctl start redis-server)")

def decrypt(src, identity, out):
    if not shutil.which("age"): die("age is not installed (apt install age)")
    if not identity:
        for cand in (os.environ.get("DV_IDENTITY"), str(Path.home() / ".config/drogovault/key.txt")):
            if cand and Path(cand).exists(): identity = cand; break
    if not identity: die("need --identity FILE (your age private key / recovery key file)")
    comp = ["gzip", "-dc"] if ".tar.gz" in src.name else ["zstd", "-dc"]
    if comp[0] == "zstd" and not shutil.which("zstd"): die("zstd is not installed (apt install zstd)")
    print(f"decrypting {src.name} ...")
    a = subprocess.Popen(["age", "--decrypt", "-i", identity, str(src)], stdout=subprocess.PIPE)
    c = subprocess.Popen(comp, stdin=a.stdout, stdout=subprocess.PIPE); a.stdout.close()
    t = subprocess.Popen(["tar", "-x", "-C", str(out)], stdin=c.stdout); c.stdout.close()
    t.wait(); c.wait(); a.wait()
    if a.returncode or c.returncode or t.returncode: die("decryption/extraction failed (wrong key or corrupted file)")

def main():
    ap = argparse.ArgumentParser(prog="drogovault-restore.sh")
    ap.add_argument("source")
    ap.add_argument("--identity", "-i")
    ap.add_argument("--target", action="append", default=[], help="NAME=TARGET")
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--yes", "-y", action="store_true")
    ap.add_argument("--keep-extracted")
    a = ap.parse_args()
    os.umask(0o077)
    src = Path(a.source).expanduser().resolve()
    if not src.exists(): die(f"{src} not found")
    targets = {}
    for t in a.target:
        if "=" not in t: die("--target must be NAME=TARGET")
        k, v = t.split("=", 1); targets[k] = v
    tmp = None
    try:
        if src.is_dir():
            root = src
        else:
            base = Path(a.keep_extracted) if a.keep_extracted else None
            if base: base.mkdir(parents=True, exist_ok=True)
            tmp = Path(tempfile.mkdtemp(prefix="dv-restore-", dir=str(base) if base else None))
            root = tmp
            decrypt(src, a.identity, root)
        mf = root / "manifest.json"
        if not mf.exists(): die("manifest.json not found - is this a DrogoVault backup?")
        m = json.loads(mf.read_text())
        if m.get("format") != "drogovault-backup/1": die(f"unsupported manifest format: {m.get('format')}")
        print(f"\nproject:  {m['project']}\ncreated:  {m['created_at']}  host {m.get('hostname')}  reason {m.get('reason')}")
        if m.get("partial"): print(f"WARNING: partial backup - errors: {m.get('errors')}")
        dbs = [d for d in m["databases"] if not a.only or d["name"] in a.only]
        for d in dbs:
            f = root / d["file"]
            ok = f.exists() and sha256_file(f) == d["sha256"]
            print(f"  [{'ok' if ok else 'BAD'}] {d['type']:8} {d['name']:16} {d['size']:>12} bytes  {d.get('tool_version', '')}")
            if not ok: die(f"checksum mismatch for {d['file']}")
        g = m.get("git") or {}
        if g:
            print(f"code:     {g.get('remote', '')} branch {g.get('branch', '')} commit {g.get('sha', '')}")
            if g.get("snapshot"): print(f"          snapshot {g['snapshot']} on branch {g.get('snapshot_branch')}")
        if a.list: return
        for d in dbs:
            target = targets.get(d["name"]) or agent_target(d["name"])
            if not target:
                if not sys.stdin.isatty(): die(f"no target for {d['name']} (use --target {d['name']}=...)")
                hint = {"postgres": "postgresql://user:pass@host:5432/db", "mysql": "mysql://user:pass@host:3306/db",
                        "sqlite": "/path/to/db.sqlite3", "mongo": "mongodb://user:pass@host/db", "redis": "/var/lib/redis"}[d["type"]]
                target = input(f"\ntarget for {d['type']} '{d['name']}' (e.g. {hint}, or docker:CONTAINER:...): ").strip()
                if not target: print("  skipped"); continue
            print(f"\n==> restore {d['type']} '{d['name']}' -> {redact(target)}")
            if not a.yes:
                if not sys.stdin.isatty(): die("refusing to overwrite without --yes in non-interactive mode")
                if input("    this OVERWRITES data in the target. type 'yes' to continue: ").strip() != "yes":
                    print("    skipped"); continue
            f = root / d["file"]
            {"postgres": lambda: restore_postgres(f, target), "mysql": lambda: restore_mysql(f, target, root),
             "sqlite": lambda: restore_sqlite(f, target), "mongo": lambda: restore_mongo(f, target, root),
             "redis": lambda: restore_redis(f, target)}[d["type"]]()
            print(f"    restored '{d['name']}'")
        if g.get("snapshot"):
            print(f"\ncode: git fetch origin {g.get('snapshot_branch')} && git checkout {g['snapshot']}")
        print("\nDONE.")
    finally:
        if tmp and not a.keep_extracted:
            shutil.rmtree(tmp, ignore_errors=True)

main()
PYEOF
exec python3 -u -c "$DV_RESTORE_PY" "$@"
