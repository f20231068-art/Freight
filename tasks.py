"""Task runner that works without make (DECISIONS.md D-31): python tasks.py <task>."""

import os
import shutil
import subprocess
import sys

NPM = shutil.which("npm") or "npm"  # npm is a .cmd file on Windows

TASKS = {
    "setup": [["uv", "sync"], [NPM, "--prefix", "web", "install"]],
    "migrate": [["uv", "run", "alembic", "upgrade", "head"]],
    "test": [["uv", "run", "pytest"]],
    "lint": [["uv", "run", "ruff", "check", "."]],
    "api": [["uv", "run", "uvicorn", "app.api.main:create_app", "--factory", "--reload"]],
    "web": [[NPM, "--prefix", "web", "run", "dev"]],
    # Wipe the local database and load the demo purchase orders and history.
    "demo": [["uv", "run", "python", "-m", "app.demo.seed", "--reset"]],
    # Sign in to the invoice inbox once; takes the client secret file as an extra argument.
    "gmail": [["uv", "run", "python", "-m", "app.gmail.connect"]],
    # The whole product on http://127.0.0.1:8000.
    "start": [
        [NPM, "--prefix", "web", "run", "build"],
        ["uv", "run", "uvicorn", "app.api.main:create_app", "--factory", "--port", "8000"],
    ],
}

# "demo" and "start" read documents for real.
# An EXTERNAL_CALLS set in the shell still wins; .env does not.
ENV = {"demo": {"EXTERNAL_CALLS": "live"}, "start": {"EXTERNAL_CALLS": "live"}}


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in TASKS or (len(argv) > 1 and argv[0] != "gmail"):
        print(f"usage: python tasks.py [{' | '.join(TASKS)}]")
        return 2
    env = {**ENV.get(argv[0], {}), **os.environ}
    for command in TASKS[argv[0]]:
        code = subprocess.run(command + argv[1:], env=env).returncode
        if code:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
