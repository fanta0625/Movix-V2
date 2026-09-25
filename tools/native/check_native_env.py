"""Verify the local Rust Program Preview build environment.

Run ``python tools/native/check_native_env.py`` after
``python tools/native/prepare_native_env.py``.  The command exits non-zero when
any required resource is missing or fails a version check, so it can gate CI or
a local build.  ``--json`` emits a machine-readable summary.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from native_env import (  # noqa: E402
    NativeEnvStatus,
    cargo_executable,
    check_environment,
    environment,
)


def _version(command: list[str]) -> str | None:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            check=False,
            env=environment(),
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", errors="replace").strip().splitlines()[0]


def _collect() -> list[NativeEnvStatus]:
    checks = check_environment()
    cargo = str(cargo_executable())
    checks.append(
        NativeEnvStatus(
            "cargo-version",
            _version([cargo, "--version"]) is not None,
            _version([cargo, "--version"]) or "cargo did not run",
        )
    )
    rustc = str(Path(str(cargo)).with_name("rustc.exe" if sys.platform == "win32" else "rustc"))
    checks.append(
        NativeEnvStatus(
            "rustc-version",
            _version([rustc, "--version"]) is not None,
            _version([rustc, "--version"]) or "rustc did not run",
        )
    )
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args(argv)

    checks = _collect()
    if args.json:
        print(
            json.dumps(
                {
                    "ok": all(check.ok for check in checks),
                    "checks": [
                        {
                            "name": check.name,
                            "ok": check.ok,
                            "detail": check.detail,
                        }
                        for check in checks
                    ],
                },
                indent=2,
            )
        )
    else:
        for check in checks:
            marker = "ok" if check.ok else "FAIL"
            print(f"[{marker}] {check.name}: {check.detail}")
    return 0 if all(check.ok for check in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
