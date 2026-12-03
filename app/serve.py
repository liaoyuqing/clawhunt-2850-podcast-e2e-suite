"""Container entrypoint: migrate, then serve on the address the container actually owns.

Binding to the container interface address (resolved at runtime) keeps the
service reachable from the compose network without hard-coding any address.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys


def bind_host() -> str:
    explicit = os.environ.get("API_BIND_HOST")
    if explicit:
        return explicit
    return socket.gethostbyname(socket.gethostname())


def main() -> int:
    if os.environ.get("RUN_MIGRATIONS", "1") == "1":
        completed = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=False)
        if completed.returncode != 0:
            print("migration step failed", file=sys.stderr)
            return completed.returncode
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=bind_host(),
        port=int(os.environ.get("API_PORT", "8000")),
        log_level=os.environ.get("LOG_LEVEL", "info"),
        access_log=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
