"""O-16 — توائم ``_بترتيب`` في ``مكتبة/ذرّيات.عين``: الترتيب قيمة (``ترتيب_ذرّي``) وافتراضيها ``متتابع``.

كل ذراع في التوأم نداء للمدمجة ``@ذرّي_*`` باسم ترتيبها، فالمفروض كل ترتيب ياخد تعليمة الترتيب ده بالظبط
(خطة-الخيوط.md، جدول §٣). الحَكَم هنا مفكّك مش بتاعنا — ``llvm-objdump`` — على جسم كل توأم برمزه:

* **arm64** (صورة ماك): ``اقرا_بترتيب`` فيها ``ldar`` مرتين بس (اكتساب ومتتابع؛ المرتاح ``ldr`` عادي)،
  و``اكتب_بترتيب`` ``stlr`` مرتين (إطلاق ومتتابع؛ المرتاح ``str``)، ولفات ``زوّد``/``بدّل``/``بدّل_لو`` خمسة:
  ``ldxr`` للمرتاح والإطلاق و``ldaxr`` للباقي، و``stxr`` للمرتاح والاكتساب و``stlxr`` للباقي، و``clrex`` لكل
  ``بدّل_لو``.
* **x64** (صورة لينكس، ما بتشتغلش هنا — الحكم بالتفكيك بس): الكتابة ``mov`` للمرتاح والإطلاق و``xchg``
  للمتتابع بس، والقراية من غير ``lock`` ولا ``xchg``، و``lock xadd``/``xchg``/``lock cmpxchg`` خمسة لكل واحدة.

والتشغيل (كل ترتيب بيدّي نفس القيم، والافتراضي) في ``مترجم/اختبارات/ذرّيات/15_توائم_بترتيب.عين``، وهنا
بيتشغّل على المضيف بالطريقين (الشجرة و‎-O1).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
PROGRAM = os.path.join(PROJECT, "مترجم", "اختبارات", "ذرّيات", "15_توائم_بترتيب.عين")
OBJDUMP = shutil.which("llvm-objdump") or "/opt/homebrew/opt/llvm/bin/llvm-objdump"
OUT = "// يطلع[*]: "
#: رمز التوأم على خلية ``ط٣٢`` (الأسامي في الرموز مطويّة: من غير تشكيل ولا همزات).
TWINS = {"اقرا": "ذريات.ذري.اقرا_بترتيب$ط٣٢", "اكتب": "ذريات.ذري.اكتب_بترتيب$ط٣٢",
         "زود": "ذريات.ذري.زود_بترتيب$ط٣٢", "بدل": "ذريات.ذري.بدل_بترتيب$ط٣٢",
         "بدل_لو": "ذريات.ذري.بدل_لو_بترتيب$ط٣٢"}
LOOP = {"ldxr": 2, "ldaxr": 3, "stxr": 2, "stlxr": 3}
ARM = {
    "اقرا": {"ldar": 2},
    "اكتب": {"stlr": 2},
    "زود": LOOP,
    "بدل": LOOP,
    "بدل_لو": dict(LOOP, clrex=5),
}
ARM_WATCHED = ("ldar", "stlr", "ldxr", "ldaxr", "stxr", "stlxr", "clrex", "ldarb", "stlrb")
X64 = {
    "اقرا": {},
    "اكتب": {"xchg": 1},
    "زود": {"lock xadd": 5},
    "بدل": {"xchg": 5},
    "بدل_لو": {"lock cmpxchg": 5},
}
X64_WATCHED = ("xchg", "lock xadd", "lock cmpxchg", "mfence")


def mnemonics(image: str, symbol: str, extra: "list[str]") -> "list[str]":
    done = subprocess.run([OBJDUMP, "-d", "--no-show-raw-insn", *extra, "--disassemble-symbols=" + symbol, image],
                          capture_output=True, timeout=120)
    text = done.stdout.decode("utf-8", "replace")
    found: "list[str]" = []
    locked = False
    for line in text.splitlines():
        match = re.match(r"\s*[0-9a-f]+:\s+(.*)$", line)
        if not match or not match.group(1).split():
            continue
        parts = match.group(1).split()
        # llvm-objdump بيكتب البادئة `lock` في سطر لوحدها قبل تعليمتها.
        if parts == ["lock"]:
            locked = True
            continue
        found.append("lock " + parts[0] if locked else parts[0])
        locked = False
    return found


def counts(found: "list[str]", watched: "tuple[str, ...]") -> "dict[str, int]":
    return {name: found.count(name) for name in watched if found.count(name)}


@unittest.skipUnless(os.path.exists(OBJDUMP), "مفيش llvm-objdump")
class OrderingTwins(unittest.TestCase):
    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory | None" = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-twins-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, out: str, *flags: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, out)
        done = subprocess.run([self._exe, "ابني", PROGRAM, "--مكتبة", LIBRARY, "--من_غير_مخزن", *flags,
                               "--ناتج", path], capture_output=True, timeout=600)
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        return path

    def test_arm64_instruction_per_ordering(self) -> None:
        image = self.build("a", "--هدف", "ماك-arm64")
        for name, symbol in TWINS.items():
            with self.subTest(twin=name):
                found = mnemonics(image, symbol, [])
                self.assertGreater(len(found), 8, "الرمز %s مش في الصورة" % symbol)
                self.assertEqual(ARM[name], counts(found, ARM_WATCHED))

    def test_x64_instruction_per_ordering(self) -> None:
        image = self.build("x", "--هدف", "لينكس-x64")
        for name, symbol in TWINS.items():
            with self.subTest(twin=name):
                found = mnemonics(image, symbol, ["--x86-asm-syntax=intel"])
                self.assertGreater(len(found), 8, "الرمز %s مش في الصورة" % symbol)
                self.assertEqual(X64[name], counts(found, X64_WATCHED))

    @unittest.skipUnless(sys.platform == "darwin", "التشغيل على المضيف: ماك")
    def test_runs_the_same_under_every_ordering(self) -> None:
        with open(PROGRAM, encoding="utf-8") as handle:
            expected = "".join(line[len(OUT):] for line in handle if line.startswith(OUT))
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                image = self.build("r%d" % len(flags), "--هدف", "ماك-arm64", *flags)
                done = subprocess.run([image], capture_output=True, timeout=60)
                self.assertEqual((expected, 0), (done.stdout.decode("utf-8"), done.returncode))


if __name__ == "__main__":
    unittest.main()
