"""Makes ``unittest discover`` pick up the arm64 PE smoke test (``smoke_arm64_pe.py``).

The smoke test lives in a file that does not match the ``test*.py`` discovery pattern
so it can double as a script; this shim re-exports its test case.  Run either::

    cd bootstrap && py -3.14 -m unittest discover -s tests -v
    cd bootstrap && py -3.14 tests/smoke_arm64_pe.py
"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from smoke_arm64_pe import SmokeArm64PE  # noqa: E402,F401  (re-exported for discovery)

if __name__ == "__main__":
    unittest.main(verbosity=2)
