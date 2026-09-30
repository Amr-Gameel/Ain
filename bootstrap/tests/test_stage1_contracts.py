"""Golden programs for contracts (Owais ق-١٢: ``@يتطلب``, ``@يضمن``, ``قديم``, ``النتيجة``, ``@صافي``).

One directory under ``مترجم/اختبارات/``, run by the **stage-1** compiler
against the **stage-1 library** ``مكتبة/``:

``عقود``
    ``@يتطلب(شرط[، رسالة])`` is checked on entry and ``@يضمن(شرط[، رسالة])`` on
    every return (``النتيجة`` is the returned value, ``قديم(تعبير)`` its value on
    entry).  A broken contract traps with its message (or «@يتطلب» على «اسم»
    اتكسر) at the contract's own line.  A contract may only call ``@صافي``
    functions, and a ``@صافي`` body may not print, write a global, take a
    mutable reference or go ``على مسؤوليتي`` (``impure-contract``).

Every program that compiles is built and run twice, at -O0 and at -O1, and the
two must agree: at -O1 a contract that passed is a fact the optimizer uses, so
this is where a wrong fact would show.

Stage 0 is frozen at عين-٠ and cannot parse a contract, so the differential
tests that compare the two stages skip this directory; :class:`Stage0StillRefuses`
keeps that skip justified.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import driver  # noqa: E402

from test_programs import (  # noqa: E402
    Expectations,
    can_run,
    normalize,
)

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
TESTS = os.path.join(STAGE1, "اختبارات")
#: The directory this module owns, and the floor under its size so a shrunken
#: corpus is a failure rather than a pass.
SUITE = "عقود"
FLOOR = 22
#: The **stage-1** library (decision D-13): the prelude traits live only here.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's messages, by the ``Diagnostic.code`` they carry.  Every entry
#: is a **prefix-free** substring of the rendered message.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("impure-contract", "جوّه عقد"),
    ("impure-contract", "في دالة «@صافي»"),
    ("impure-contract", "دالة «@صافي» ما"),
    ("wrong-arg-count", " بتاخد شرط، ورسالة بعده لو عايز"),
    ("wrong-arg-count", " وسيط، وانت مديها "),
    ("bad-contract", "على الدوال بس"),
    ("bad-contract", "على دالة ليها جسم عادي بس"),
    ("bad-contract", "لسه مش مدعومة"),
    ("unknown-name", "مش عارف الاسم"),
]


def discover() -> list[tuple[str, str]]:
    """``(test name, entry file)`` for every program in the suite directory."""
    found: list[tuple[str, str]] = []
    root = os.path.join(TESTS, SUITE)
    if not os.path.isdir(root):
        return found
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if os.path.isfile(path) and name.endswith(SOURCE_EXTENSIONS):
            found.append((os.path.splitext(name)[0], path))
    return found


def stage0_build(entry: str, out_path: str) -> tuple[bool, str]:
    """Compile with stage 0.  ``(succeeded, rendered diagnostics)``."""
    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    result, image = driver.compile_program(opts, out=buffer)
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        return False, text
    with open(out_path, "wb") as handle:
        handle.write(image)
    return True, text


def codes_in(stderr: str) -> list[str]:
    """The diagnostic codes the stage-1 compiler reported, in order."""
    codes: list[str] = []
    for line in stderr.replace("\r\n", "\n").split("\n"):
        if not _ERROR_LINE.search(line) and not line.startswith("خطأ: "):
            continue
        for code, needle in MESSAGE_CODES:
            if needle in line:
                codes.append(code)
                break
        else:
            codes.append("?")
    return codes


class Stage1Contracts(unittest.TestCase):
    """Builds ``عين١`` once, then compiles and runs every program in ``عقود`` at -O0 and -O1."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-contracts-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def stage1_build(self, entry: str, out_path: str, *flags: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run(
            [self._exe, "ابني", entry, "--مكتبة", LIBRARY, *flags, "--ناتج", out_path],
            capture_output=True,
            timeout=BUILD_TIMEOUT,
        )

    def test_contract_programs(self) -> None:
        assert self._tmp
        programs = discover()
        self.assertGreaterEqual(len(programs), FLOOR, f"{SUITE}: الحزمة اتصغّرت")
        compiled = 0
        ran = 0
        failed: list[tuple[str, str]] = []
        for index, (name, entry) in enumerate(programs):
            expect = Expectations(entry)
            if expect.skip:
                continue
            if expect.errors:
                out_path = os.path.join(self._tmp.name, f"{SUITE}_{index}.exe")
                done = self.stage1_build(entry, out_path)
                stderr = done.stderr.decode("utf-8", "replace")
                got = codes_in(stderr)
                if got != expect.errors:
                    failed.append((name, f"الأكواد: {got} مقابل {expect.errors}"))
                else:
                    compiled += 1
                continue

            for opt in ("", "-O1"):
                flags = (opt,) if opt else ()
                out_path = os.path.join(self._tmp.name, f"{SUITE}_{index}{opt}.exe")
                done = self.stage1_build(entry, out_path, *flags)
                stderr = done.stderr.decode("utf-8", "replace")
                label = f"{name} {opt}".strip()
                if done.returncode != 0 or not os.path.isfile(out_path):
                    failed.append((label, f"ما اترجمش: {stderr[:400]}"))
                    continue
                compiled += 1
                if not can_run():
                    continue
                run = subprocess.run([out_path], capture_output=True, timeout=RUN_TIMEOUT)
                ran += 1
                got_out = normalize(run.stdout.decode("utf-8", "replace"))
                got_err = run.stderr.decode("utf-8", "replace").strip()
                if got_out != expect.stdout:
                    failed.append((label, f"الخرج: {got_out} مقابل {expect.stdout}"))
                elif run.returncode != expect.exit_code:
                    failed.append((label, f"كود الخروج {run.returncode} مش {expect.exit_code}"))
                elif expect.trap_reason and not got_err.endswith(": " + expect.trap_reason):
                    failed.append((label, f"سبب الوقفة: {got_err!r} مش {expect.trap_reason!r}"))

        report = "\n".join(f"  {name}: {why}" for name, why in failed)
        print(
            f"\n[{SUITE}] برامج: {len(programs)}، اترجمت: {compiled}، "
            f"اتشغّلت: {ran}، وقعت: {len(failed)}"
        )
        self.assertEqual(failed, [], f"\n{report}")


class Stage0StillRefuses(unittest.TestCase):
    """``عقود`` is excluded from the stage-0/stage-1 comparisons because stage 0
    cannot parse a contract; the refusal is asserted, not assumed."""

    def test_stage0_refuses_a_contract(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-contract-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(
                    "@يتطلب(س > ٠)\n"
                    "دالة ف(س: ص٦٤): ص٦٤ { س }\n"
                    "دالة ابدأ() { }\n"
                )
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
        self.assertFalse(ok, "المرحلة صفر ترجمت عقد")


if __name__ == "__main__":
    unittest.main()
