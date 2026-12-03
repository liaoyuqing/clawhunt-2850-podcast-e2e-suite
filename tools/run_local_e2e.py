"""Run the full end-to-end suite on one machine without any container runtime.

The suite itself is unchanged: this script only prepares a throwaway SQLite database
and a local object directory, then hands over to pytest.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main(argv: list[str]) -> int:
    workdir = ROOT / "_local"
    (workdir / "storage").mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.setdefault("DATABASE_URL", f"sqlite+pysqlite:///{(workdir / 'podcast.db').as_posix()}")
    env.setdefault("SCHEMA_MODE", "create_all")
    env.setdefault("STORAGE_BACKEND", "local")
    env.setdefault("STORAGE_DIR", str(workdir / "storage"))
    env.setdefault("LICENSE_TOKEN_SECRET", "local-run-secret")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.pop("PG_SCHEMA", None)

    command = [
        sys.executable,
        "-m",
        "pytest",
        "-v",
        "-s",
        "--junitxml=docs/checks/junit-local.xml",
        *argv,
    ]
    started = time.time()
    print("[local-e2e] " + " ".join(command))
    completed = subprocess.run(command, cwd=ROOT, env=env)
    elapsed = time.time() - started
    print(f"[local-e2e] exit_code={completed.returncode} elapsed_sec={elapsed:.1f}")
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
