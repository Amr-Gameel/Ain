"""Golden programs for the ``&ثابت ده`` receiver (``مترجم/خطة-الخيوط.md``, D-30, W-0).

One directory under ``مترجم/اختبارات/``, run by the **stage-1** compiler
against the **stage-1 library** ``مكتبة/``:

``مستقبل_ثابت``
    R1: a method whose receiver is ``&ثابت ده`` is called on any place -- a
    ``خلي``, a ``حط``, a ``&ثابت ت``, a ``&ت`` or a by-value parameter -- and inside
    it ``ده`` is a read-only reference: writing a field or an element through it,
    or calling a ``&ده`` method on a field of it, is refused as ``immutable-self``,
    and ``&ده.حقل`` is ``&ثابت ت`` so it does not coerce to ``&ت``.  R2: a trait
    object ``&أي ص`` is formed from a read-only place only when every required
    method of the trait takes ``ده`` or ``&ثابت ده`` -- before D-30 the compiler
    accepted ``&أي كاتب`` from a ``خلي`` and wrote through it
    (``23_كائن_بيكتب_من_خلي``).

Stage 0 is frozen at عين-٠ and rejects ``&ثابت ده``, so the differential tests
that compare the two stages skip this directory; :class:`Stage0StillRefuses`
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
SUITE = "مستقبل_ثابت"
FLOOR = 18
#: The **stage-1** library (decision D-13): the prelude traits live only here.
LIBRARY = os.path.join(PROJECT, "مكتبة")
SOURCE_EXTENSIONS = (".عين", ".ain")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

_ERROR_LINE = re.compile(r": خطأ: ")

#: The checker's messages, by the ``Diagnostic.code`` they carry.  Every entry
#: is a **prefix-free** substring of the rendered message.
MESSAGE_CODES: list[tuple[str, str]] = [
    ("immutable-self", "«ده» مرجع ثابت هنا"),
    ("type mismatch", "النوع مش مظبوط"),
    # مدقق الاستعارة المحلي (٠٤ §١٣٫٢)
    ("place-before-borrow", " بيتحسب قبل القيمة، والقيمة بتغيّر "),
    ("aliased-borrow", " متاخدين بمرجع في نفس النداء"),
    ("iterator-invalidation", " جوّه «لكل» بتلف على "),
    ("dangling-borrow", " اتغيّرت بعد ما اتاخد"),
    ("dangling-borrow", " بعد القراية دي — اللفّة الجاية بتقراه"),
    # القاعدة ٥: المرجع الراجع من «&ده» مستعار من المستقبِل
    ("dangling-borrow", " مرجع مستعار من "),
    ("local-reference-escape", "، وده محلي في الدالة — بيموت أول ما ترجع"),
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


class Stage1ConstReceiver(unittest.TestCase):
    """Builds ``عين١`` once, then compiles and runs every program in ``مستقبل_ثابت``."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-stage1-const-receiver-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def stage1_build(self, entry: str, out_path: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run(
            [self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--ناتج", out_path],
            capture_output=True,
            timeout=BUILD_TIMEOUT,
        )

    def test_const_receiver_programs(self) -> None:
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
            out_path = os.path.join(self._tmp.name, f"{SUITE}_{index}.exe")
            done = self.stage1_build(entry, out_path)
            stderr = done.stderr.decode("utf-8", "replace")

            if expect.errors:
                got = codes_in(stderr)
                if got != expect.errors:
                    failed.append((name, f"الأكواد: {got} مقابل {expect.errors}"))
                else:
                    compiled += 1
                continue

            if done.returncode != 0 or not os.path.isfile(out_path):
                failed.append((name, f"ما اترجمش: {stderr[:400]}"))
                continue
            compiled += 1
            if not can_run():
                continue
            run = subprocess.run([out_path], capture_output=True, timeout=RUN_TIMEOUT)
            ran += 1
            got_out = normalize(run.stdout.decode("utf-8", "replace"))
            if got_out != expect.stdout:
                failed.append((name, f"الخرج: {got_out} مقابل {expect.stdout}"))
            elif run.returncode != expect.exit_code:
                failed.append(
                    (name, f"كود الخروج {run.returncode} مش {expect.exit_code}")
                )

        report = "\n".join(f"  {name}: {why}" for name, why in failed)
        print(
            f"\n[{SUITE}] برامج: {len(programs)}، اترجمت: {compiled}، "
            f"اتشغّلت: {ran}، وقعت: {len(failed)}"
        )
        self.assertEqual(failed, [], f"\n{report}")


class Stage0StillRefuses(unittest.TestCase):
    """``مستقبل_ثابت`` is excluded from the stage-0/stage-1 comparisons because
    stage 0 cannot parse ``&ثابت ده``; the refusal is asserted, not assumed."""

    def test_stage0_refuses_a_const_receiver(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-refuses-const-self-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(
                    "نوع عداد { قيمة: ص٦٤ }\n"
                    "طبّق على عداد {\n"
                    "    دالة قيمتها(&ثابت ده): ص٦٤ = ده.قيمة\n"
                    "}\n"
                    "دالة ابدأ() { }\n"
                )
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
        self.assertFalse(ok, "المرحلة صفر ترجمت «&ثابت ده»")
        self.assertIn("«&»", text)


if __name__ == "__main__":
    unittest.main()
