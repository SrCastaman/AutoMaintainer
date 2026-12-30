"""Exercise the documented demo from a directory outside the checkout."""

import subprocess
import sys
from pathlib import Path


def test_demo_outside_checkout(tmp_path: Path) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "demo.py"
    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=180,
        check=True,
    )
    assert result.stdout.count("COMPLETED") == 2
    for status in ("REJECTED", "NEEDS_CLARIFICATION", "WAITING_FOR_APPROVAL"):
        assert result.stdout.count(status) == 1
    assert "PASS" in result.stdout
    assert not list(tmp_path.iterdir())
