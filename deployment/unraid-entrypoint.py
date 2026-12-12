"""Run the API and web server together in the Unraid image."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time


def main() -> int:
    """Apply database migrations, then supervise both application processes.

    Returns:
        The exit status of the process that stopped first, or a signal-derived status.
    """
    os.chdir("/app/backend")
    migration = subprocess.run(["alembic", "upgrade", "head"], check=False)
    if migration.returncode:
        return migration.returncode

    children = [
        subprocess.Popen(["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]),
        subprocess.Popen(["node", "/app/frontend/server.js"], cwd="/app/frontend"),
    ]

    def stop_children(_signum: int, _frame: object) -> None:
        """Forward container shutdown signals to both child servers.

        Args:
            _signum: Signal received by the supervisor.
            _frame: Python signal frame supplied by the runtime.
        """
        for child in children:
            if child.poll() is None:
                child.terminate()

    signal.signal(signal.SIGTERM, stop_children)
    signal.signal(signal.SIGINT, stop_children)
    try:
        while True:
            for child in children:
                status = child.poll()
                if status is not None:
                    return status
            time.sleep(1)
    finally:
        stop_children(signal.SIGTERM, None)
        for child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    sys.exit(main())
