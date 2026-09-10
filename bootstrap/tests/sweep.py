"""Runs the test modules across cores instead of one after another.

``unittest discover`` takes about forty minutes on this twelve-core laptop, and
spends all of it on one core.  Two things make that avoidable:

* **The work is already partitioned.**  Every test module is independent and
  builds into its own temporary directory.  The only shared output is
  ``bootstrap/build/``, and the harnesses that write there use separate
  subdirectories (``smoke/``, ``x64/``, ``runtime/``).
* **Most of the time is compilation.**  Twenty-four of the thirty-one modules
  build the stage-1 compiler from scratch in ``setUpClass`` -- about sixteen
  seconds each -- and then compile hundreds of small programs with stage 0,
  which is a Python compiler and therefore slow.

Serial: ~40 minutes.  With ``-j 10``: ~4 minutes.  The floor is now the single
slowest module (``test_stage1_checker``, around three and a half minutes), so
further gains would mean splitting *that*, not adding workers.

    py -3.14 tests/sweep.py            # every module, one worker per core
    py -3.14 tests/sweep.py -j 4       # four workers

It prints the slowest modules at the end, because the only useful thing to know
about a suite this size is which part of it is the long pole.

This is a *runner*, not a test: the filename deliberately does not match
``test_*.py``, so ``unittest discover`` ignores it.
"""

from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)

#: Printed in full when a module fails; enough to see the assertion.
TAIL = 3000


def modules() -> list[str]:
    names = []
    for path in sorted(glob.glob(os.path.join(HERE, "test_*.py"))):
        names.append("tests." + os.path.splitext(os.path.basename(path))[0])
    return names


def run_one(name: str):
    started = time.time()
    done = subprocess.run(
        [sys.executable, "-m", "unittest", name],
        cwd=BOOTSTRAP,
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    return (
        name,
        done.returncode,
        time.time() - started,
        done.stderr.decode("utf-8", "replace"),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-j", type=int, default=os.cpu_count() or 4,
                        help="عدد العمليات المتوازية")
    args = parser.parse_args()

    names = modules()
    print("وحدات: %d، عمليات: %d" % (len(names), args.j), flush=True)
    started = time.time()
    results = []
    with ProcessPoolExecutor(max_workers=args.j) as pool:
        for name, code, took, text in pool.map(run_one, names):
            results.append((took, name, code))
            print("  %-42s %-5s %5.1f ث"
                  % (name, "تمام" if code == 0 else "وقع", took), flush=True)
            if code != 0:
                print(text[-TAIL:], flush=True)

    total = time.time() - started
    print("\nالزمن الكلي: %.1f ث (%.1f دقيقة)" % (total, total / 60))
    print("أبطأ عشر وحدات:")
    for took, name, _ in sorted(results, reverse=True)[:10]:
        print("  %-42s %5.1f ث" % (name, took))
    failed = [name for _, name, code in results if code != 0]
    print("\nوقعت: %s" % (", ".join(failed) if failed else "مفيش"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
