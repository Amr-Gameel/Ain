# -*- coding: utf-8 -*-
"""Run ``tests/programs/adversarial/`` and print a pass/fail line per program.

That directory is deliberately **not** discovered by ``tests/test_programs.py``
(it has no ``main.عين``), because the ``BUG_*`` programs document defects that
are still open and would turn the main suite red.  This script reuses the very
same header parser and comparison rules as the golden runner, so a ``BUG_*``
file starts passing the day its defect is fixed -- without being edited.

::

    py -3.14 tests/run_adversarial.py            # everything
    py -3.14 tests/run_adversarial.py BUG_       # only names containing BUG_

Exit code is the number of failing programs (capped at 125), so a shell can
watch it.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from test_programs import (  # noqa: E402
    SOURCE_EXTENSIONS,
    TIMEOUT,
    TRAP_LINE,
    Expectations,
    can_run,
    compile_with_codes,
    normalize,
)

DIRECTORY = os.path.join(HERE, "programs", "adversarial")


def check_one(name: str, entry: str) -> list[str]:
    """Every way ``entry`` failed its own header; empty means it passed."""
    expect = Expectations(entry)
    if expect.skip:
        return []
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="ain-adv-") as directory:
        exe = os.path.join(directory, "p.exe")
        try:
            status, rendered, codes = compile_with_codes(entry, exe)
        except RecursionError:
            # A crash is never an acceptable outcome: ARCHITECTURE §1 says a
            # stage records diagnostics, or raises CompileError at worst.
            return ["المترجم نفسه وقع: RecursionError"]
        except Exception as problem:  # noqa: BLE001 - any compiler crash
            return [f"المترجم نفسه وقع: {type(problem).__name__}: {problem}"]
        if expect.errors:
            if status == 0:
                return [f"compiled clean, expected {expect.errors}"]
            if codes != expect.errors:
                return [f"codes {codes} != expected {expect.errors}"]
            return []
        if status:
            return ["compile failed:\n" + rendered.strip()[:600]]
        if not can_run():
            return []
        try:
            done = subprocess.run([exe], capture_output=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            return [f"لف من غير نهاية: اتقطع بعد {TIMEOUT:g} ثانية"]
        except OSError as problem:  # pragma: no cover - non-arm64 host
            return [f"cannot run: {problem}"]
        out = normalize(done.stdout.decode("utf-8", "replace"))
        err = normalize(done.stderr.decode("utf-8", "replace"))
        if out != expect.stdout:
            problems.append(f"stdout {out} != {expect.stdout}")
        if expect.stderr:
            if err != expect.stderr:
                problems.append(f"stderr {err} != {expect.stderr}")
        elif expect.must_trap and not (err and TRAP_LINE.match(err[0])):
            problems.append(f"no «ملف:سطر:عمود: سبب» line, got {err!r}")
        if done.returncode != expect.exit_code:
            problems.append(f"exit {done.returncode} != {expect.exit_code}")
    return problems


def discover() -> list[tuple[str, str]]:
    """``(name, entry file)``, single files and ``NAME/main.عين`` directories."""
    found: list[tuple[str, str]] = []
    for name in sorted(os.listdir(DIRECTORY)):
        path = os.path.join(DIRECTORY, name)
        if os.path.isfile(path) and name.endswith(SOURCE_EXTENSIONS):
            found.append((name, path))
        elif os.path.isdir(path):
            for extension in SOURCE_EXTENSIONS:
                entry = os.path.join(path, "main" + extension)
                if os.path.isfile(entry):
                    found.append((name, entry))
                    break
    return found


def main(argv: list[str]) -> int:
    needle = argv[0] if argv else ""
    if not os.path.isdir(DIRECTORY):
        print("مفيش مجلد adversarial")
        return 0
    failed = 0
    total = 0
    for name, entry in discover():
        if needle not in name:
            continue
        total += 1
        problems = check_one(name, entry)
        if problems:
            failed += 1
            print(f"FAIL  {name}")
            for line in problems:
                for part in line.splitlines():
                    print(f"        {part}")
        else:
            print(f"ok    {name}")
    print(f"\n{total - failed}/{total} ناجح")
    return min(failed, 125)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
