"""Exercise the five checked-in issues with an isolated, offline CLI."""

import argparse
import json
import os
import socket
import subprocess
import sysconfig
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CASES = {
    "ambiguous": "NEEDS_CLARIFICATION",
    "infeasible": "REJECTED",
    "approval": "WAITING_FOR_APPROVAL",
    "feature": "COMPLETED",
    "bug": "COMPLETED",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", action="store_true")
    args = parser.parse_args()
    cli = Path(sysconfig.get_path("scripts")) / (
        "automaintainer.exe" if os.name == "nt" else "automaintainer"
    )
    if not cli.is_file():
        parser.exit(
            1,
            "CLI missing. Use the project virtual environment and install the editable package. See arquitectura.html#demo.\n",
        )
    with tempfile.TemporaryDirectory() as tmp:
        env = {k: v for k, v in os.environ.items() if not k.startswith("AM_")}
        env["AM_DB"] = str(Path(tmp) / "demo.sqlite")
        for case, expected in CASES.items():
            proc = subprocess.run(
                [
                    str(cli),
                    "plan",
                    "--issue",
                    f"examples/issues/{case}.json",
                    "--repo",
                    "examples/sample_repository",
                ],
                env=env,
                cwd=ROOT,
                capture_output=True,
                check=True,
                timeout=60,
            )
            state = json.loads(proc.stdout)
            print(f"{case:12} {state['status']}", flush=True)
            if state["status"] != expected or state["provider"] != "FakeProvider":
                raise RuntimeError(f"Unexpected result for {case}")
            if case == "bug" and "calculator.py" not in state["plan"]["files"]:
                raise RuntimeError("Missing calculator evidence")
        print("PASS - all five plans matched the expected outcomes.", flush=True)
        if not args.screenshots:
            return
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        server = subprocess.Popen(
            [
                str(cli),
                "dashboard",
                "--port",
                port,
                "--report",
                "reports/phase13-repeat/results.json",
            ],
            env=env,
            cwd=ROOT,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            assert server.stderr is not None
            line = server.stderr.readline()
            if not line.startswith(b"Dashboard user am | Password "):
                raise RuntimeError("Monitor startup failed")
            subprocess.run(
                ["node", "dashboard/capture.mjs", port],
                cwd=ROOT,
                input=line.split()[-1],
                check=True,
                timeout=60,
            )
        finally:
            server.terminate()
            server.wait()


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(
            f"Demo step failed (exit {exc.returncode}). Check example files and installation in arquitectura.html#demo."
        ) from None
    except subprocess.TimeoutExpired:
        raise SystemExit("Demo timed out. Check the local installation and try again.") from None
    except OSError as exc:
        raise SystemExit(
            f"Unable to start a demo step ({type(exc).__name__}). Check permissions and installation."
        ) from None
