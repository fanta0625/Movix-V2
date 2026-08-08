from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def main() -> int:
    from movix.ui.qt.application import main as application_main

    return application_main()


if __name__ == "__main__":
    raise SystemExit(main())
