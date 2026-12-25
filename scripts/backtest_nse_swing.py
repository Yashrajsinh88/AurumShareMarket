"""Run from the repository root using apps/api/.venv/Scripts/python.exe."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

if __name__ == "__main__":
    from app.services.equity_swing_runner import cli

    cli()
