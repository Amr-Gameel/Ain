#!/usr/bin/env python3
"""عين-٠ — the stage-0 compiler's command line (ARCHITECTURE §12).

    py -3.14 ain0.py ابني ملف.عين --ناتج out.exe
    py -3.14 ain0.py شغّل ملف.عين
    py -3.14 ain0.py افحص ملف.عين
    py -3.14 ain0.py مساعدة

Every verb and option has an Egyptian Arabic name (docs/سياسة-اللغة.md §3); the
older English spellings still resolve as hidden aliases.  See ``ain/driver.py``.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ain.driver import main  # noqa: E402


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:  # pragma: no cover - a non-reconfigurable stream
            pass
    sys.exit(main(sys.argv[1:]))
