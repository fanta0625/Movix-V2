"""Run ``cargo`` with the prepared native build environment.

``python tools/native/run_cargo.py test --manifest-path native/movix_native/Cargo.toml``

The script applies the process-level environment from
``tools/native/native_env.py`` (RUSTUP_HOME, CARGO_HOME, CARGO_TARGET_DIR,
MOVIX_FFMPEG_DIR, LIBCLANG_PATH) and, on Windows, the MSVC ``vcvars64``
variables, then forwards the remaining arguments to ``cargo`` verbatim.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from native_env import cargo_executable, msvc_environment  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    command = [str(cargo_executable()), *arguments]
    print("running:", " ".join(command))
    return subprocess.run(command, check=False, env=msvc_environment()).returncode


if __name__ == "__main__":
    raise SystemExit(main())
