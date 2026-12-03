"""A throwaway copy of the platform database, so evaluations leave no rows in the demonstration data.

  python scripts/rag_sandbox.py start   copy the platform database into a new cluster on port 5499
  python scripts/rag_sandbox.py stop    stop that cluster and delete it

The platform database must be running for `start` and can be stopped afterwards. Point a script at the copy with:
  DATABASE_URL=postgresql+psycopg://sandbox@127.0.0.1:5499/rootcause   RAG_SANDBOX=1
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")
FOLDER = ROOT / ".local" / "temp" / "rag-sandbox"
DATA = FOLDER / "data"
PORT = 5499


def run(*args, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True, **kwargs)


def pg_ctl(*args) -> None:
    # The server inherits this process's pipes, so a caller reading them would wait forever.
    subprocess.run([str(BIN / "pg_ctl"), "-D", str(DATA), *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def start() -> None:
    if FOLDER.exists():
        sys.exit(f"{FOLDER} already exists. Run: python scripts/rag_sandbox.py stop")
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if "=" in line and not line.startswith("#"))
    url = make_url(env["DATABASE_URL"])
    FOLDER.mkdir(parents=True)
    dump = FOLDER / "platform.dump"
    run(BIN / "pg_dump", "-h", url.host, "-p", url.port, "-U", url.username, "-d", url.database, "-Fc", "--no-password", "-f", dump, env={**os.environ, "PGPASSWORD": url.password})
    run(BIN / "initdb", "-D", DATA, "-U", "sandbox", "-A", "trust", "-E", "UTF8", "--no-instructions")
    pg_ctl("-l", str(FOLDER / "server.log"), "-w", "-t", "30", "-o", f"-p {PORT} -c listen_addresses=127.0.0.1", "start")
    psql = (BIN / "psql", "-h", "127.0.0.1", "-p", PORT, "-U", "sandbox")
    run(*psql, "-d", "postgres", "-c", "CREATE DATABASE rootcause")
    run(BIN / "pg_restore", "-h", "127.0.0.1", "-p", PORT, "-U", "sandbox", "-d", "rootcause", "--no-owner", "--no-privileges", "--exit-on-error", dump)
    print(f"sandbox ready on port {PORT}")


def stop() -> None:
    if (DATA / "postmaster.pid").exists():
        pg_ctl("-m", "fast", "-w", "stop")
    shutil.rmtree(FOLDER, ignore_errors=True)
    print("sandbox removed")


if __name__ == "__main__":
    if sys.argv[1:] not in (["start"], ["stop"]):
        sys.exit(__doc__)
    {"start": start, "stop": stop}[sys.argv[1]]()
