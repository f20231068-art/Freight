"""Task runner that works without make (DECISIONS.md D-31): python tasks.py <task>."""

import subprocess
import sys

TASKS = {
    "setup": [["uv", "sync"]],
    "migrate": [["uv", "run", "alembic", "upgrade", "head"]],
    "test": [["uv", "run", "pytest"]],
    "lint": [["uv", "run", "ruff", "check", "."]],
    "api": [["uv", "run", "uvicorn", "app.api.main:create_app", "--factory", "--reload"]],
}


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in TASKS:
        print(f"usage: python tasks.py [{' | '.join(TASKS)}]")
        return 2
    for command in TASKS[argv[0]]:
        code = subprocess.run(command).returncode
        if code:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
