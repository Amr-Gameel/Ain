"""M12-ب W-6 — ``مكتبة/خيوط.عين`` (``مترجم/خطة-الخيوط.md`` §1.6–§1.9, §4).

* :class:`ThreadGoldens` runs ``مترجم/اختبارات/خيوط/`` on every target with the
  golden runner of ``test_target.py``: arm64, x64, Linux arm64 (WSL), Linux x64
  (``ainbox``), C for Windows and -- where a golden names them -- the two C
  rows for Linux.  The positive programs are §8 of the plan (threads and join,
  lock and condition variable, bounded channel and ``اختار``, the team with a
  channel captured by reference from outside, first-problem cancellation,
  ``شغّل_على`` on a caller's block); the negatives are C1, C2, C2ب and C3, each
  refused by form.
* :class:`Stage0StillRefuses` keeps the ``SKIP_DIRS`` entry justified: stage 0
  is frozen at عين-٠ and cannot read the directory.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_target  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

GOLDENS = os.path.join(PROJECT, "مترجم", "اختبارات", "خيوط")
#: A floor, so a directory that quietly loses programs is a failure.
FLOOR = 24


class ThreadGoldens(test_target.TargetGoldens):
    GOLDENS_DIR = GOLDENS

    def test_the_directory_is_not_shrinking(self) -> None:
        count = len([n for n in os.listdir(GOLDENS) if n.endswith(".عين")])
        self.assertGreaterEqual(count, FLOOR)


class Stage0StillRefuses(unittest.TestCase):

    def test_stage0_cannot_read_the_library(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-threads-") as tmp:
            ok, text = stage0_build(os.path.join(GOLDENS, "01_شغّل_واستنى.عين"), os.path.join(tmp, "o.exe"))
            self.assertFalse(ok, "stage 0 built a threads program: drop «خيوط» from SKIP_DIRS")


if __name__ == "__main__":
    unittest.main()
