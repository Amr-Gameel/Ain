"""M14 — native wasm32 (``مترجم/خطة-اللوحات.md`` W-8, ``مترجم/خلفية/واسم.عين``).

The golden corpus (``tests/programs/``) and the feature suites (``مترجم/اختبارات/``)
are built for ``--هدف واسم٣٢`` -- the compiler writes the ``.wasm`` module itself,
no C compiler and no linker -- and run as WASI preview 1 commands under
``node:wasi`` (``c32/wasi_host.mjs``, the run directory preopened as ``.``), with
the arm64 reference run in the same directory.  Each run is compared with the
native **arm64** build: same stdout, same stderr, same exit code (modulo 256).
Arguments and files are real here (``نظام.واسي``), so only the programs whose
output is about the 32-bit layout keep an entry in ``EXPECTED_32``.

``--من_غير_نظام`` on the same row gives the host-hook module of the ``سي-واسم٣٢``
row (``نظام.معدن`` over ``env.ain_host_*``, ``c32/wasm_host.mjs``); one test keeps
that mode honest.

That makes three witnesses for one corpus: arm64 native, C→wasm through clang
(``test_c32_corpus.py``), and this backend -- no code-generation line shared
between any two of them.  A program whose output is *meant* to differ on a
32-bit machine with no OS carries its expected stdout in ``EXPECTED_32``, the
same table the C row uses.

Every module that builds must also pass ``WebAssembly.validate``; a module node
refuses to compile is a differs, never a refusal.

Three outcomes: **agrees**, **refuses** (a ``خطأ: واسم…`` line or a checker
refusal naming the target), **differs** -- only the last is a defect.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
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
from test_c_corpus import golden, suite_programs  # noqa: E402
from test_c32_corpus import EXPECTED_32  # noqa: E402
from target_refusal import refusal_reasons  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
HOST = os.path.join(HERE, "c32", "wasi_host.mjs")
HOOKS_HOST = os.path.join(HERE, "c32", "wasm_host.mjs")
ADDON_HOST = os.path.join(HERE, "c32", "wasm_addon.mjs")
#: بينادي تصديرتين بتجميعة: بيحجز صفحة زيادة ويستعملها مخزن.
AGGREGATE_HOST = os.path.join(HERE, "c32", "wasm_aggregate.mjs")
VALIDATE = os.path.join(HERE, "c32", "wasm_validate.mjs")
ROW = "واسم٣٢"
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: (programs, suites) that must agree; raise as slices land.
FLOORS = (55, 95)
#: EXPECTED_32 entries that are about the 32-bit layout (the rest were about having no OS).
LAYOUT_ONLY = ("28_pointers", "صفات/05_تطبيق_عام")


class NativeWasm32(unittest.TestCase):
    maxDiff = None
    #: رايات زيادة لبناء واسم بس (المرجع الأصلي زي ما هو).
    FLAGS: "list[str]" = []
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("node"):
            raise unittest.SkipTest("مفيش node")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-wasm-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    def build(self, entry: str, target: str, out: str) -> "tuple[bool, str]":
        assert self._exe
        if os.path.exists(out):
            os.remove(out)
        flags = self.FLAGS if target == ROW else []
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--هدف", target, *flags, "--ناتج", out],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        return os.path.exists(out) and done.returncode == 0, done.stderr.decode("utf-8", "replace")

    def one(self, name: str, entry: str) -> "tuple[str, str]":
        assert self._tmp
        base = os.path.join(self._tmp.name, "p%s" % hashlib.sha1(name.encode("utf-8")).hexdigest()[:12])
        # المرجع الأصلي للمضيف: arm64 لويندوز، و`ماك-arm64` على الماك (صورة ويندوز ما بتشتغلش هناك).
        ok, _ = self.build(entry, "ماك-arm64" if sys.platform == "darwin" else "arm64", base + ".exe")
        if not ok:
            return "skip", ""
        ok, err = self.build(entry, ROW, base + ".wasm")
        if not ok:
            lines = refusal_reasons(err, "خطأ: واسم", ROW)
            if not lines:
                return "differs", "بناء %s فشل من غير سطر رفض (كراش؟): %s" % (ROW, err[:400])
            return "refuses", lines[0]
        valid = subprocess.run(["node", VALIDATE, base + ".wasm"], capture_output=True, timeout=RUN_TIMEOUT)
        if valid.returncode != 0:
            return "differs", "WebAssembly.validate رفضت الوحدة"
        # مجلد لكل برنامج: الملفات النسبية بتاعته (41_file_io) ما تدوسش على حد.
        workdir = base + ".d"
        os.makedirs(workdir, exist_ok=True)
        ref = subprocess.run([base + ".exe"], capture_output=True, timeout=RUN_TIMEOUT, cwd=workdir)
        try:
            got = subprocess.run(["node", "--no-warnings", HOST, base + ".wasm"], capture_output=True,
                                 timeout=RUN_TIMEOUT, cwd=workdir)
        except subprocess.TimeoutExpired:
            return "differs", "مهلة (وقوع)"
        want_out = ref.stdout.replace(b"\r\n", b"\n")
        if name in EXPECTED_32 and name in LAYOUT_ONLY:
            want_out = EXPECTED_32[name][0]
        same = (got.stdout.replace(b"\r\n", b"\n") == want_out
                and got.stderr.replace(b"\r\n", b"\n") == ref.stderr.replace(b"\r\n", b"\n")
                and (got.returncode & 255) == (ref.returncode & 255))
        if same:
            return "agrees", ""
        return "differs", "rc %d/%d out %r err %r" % (got.returncode, ref.returncode, got.stdout[:160],
                                                    got.stderr[:160])

    def sweep(self, items: "list[tuple[str, str]]") -> "dict[str, list[str]]":
        tally: "dict[str, list[str]]" = {"agrees": [], "refuses": [], "differs": [], "skip": []}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for (name, _), (kind, detail) in zip(items, pool.map(lambda it: self.one(*it), items)):
                tally[kind].append(name if not detail else "%s: %s" % (name, detail))
        return tally

    def test_the_golden_corpus(self) -> None:
        tally = self.sweep(golden())
        print("\n%s على المدوّنة: اتفق %d، اترفض %d، اختلف %d" % (
            ROW, len(tally["agrees"]), len(tally["refuses"]), len(tally["differs"])))
        for line in tally["refuses"]:
            print("  رفض: " + line)
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), FLOORS[0])

    def test_the_feature_suites(self) -> None:
        tally = self.sweep(suite_programs())
        print("\n%s على الحزم: اتفق %d، اترفض %d، اختلف %d" % (
            ROW, len(tally["agrees"]), len(tally["refuses"]), len(tally["differs"])))
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), FLOORS[1])

    def test_a_module_is_written_without_a_toolchain(self) -> None:
        """الناتج وحدة واسم: السحر والنسخة، والامتداد الافتراضي `.wasm`، ومفيش ملف سي جنبها."""
        assert self._tmp
        source = os.path.join(self._tmp.name, "أهلا.عين")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write('دالة ابدأ() {\n    اطبع("أهلا من واسم")\n}\n')
        done = subprocess.run([self._exe, "ابني", source, "--مكتبة", LIBRARY, "--هدف", ROW],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        module = os.path.join(self._tmp.name, "أهلا.wasm")
        with open(module, "rb") as handle:
            self.assertEqual(handle.read(8), b"\0asm\1\0\0\0")
        self.assertFalse(os.path.exists(os.path.join(self._tmp.name, "أهلا.c")))
        ran = subprocess.run(["node", "--no-warnings", HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual((ran.returncode, ran.stdout), (0, "أهلا من واسم\n".encode("utf-8")))

    def test_bit_counts_are_clamped_to_the_operand_width(self) -> None:
        """``@عدّ_أصفار_النهاية``/``@عدّ_أصفار_البداية`` بيتحسبوا على ``i64`` وبيتقصّوا لعرض النوع.

        القص كان مقلوب بـ‎-O0 (``>`` مكان ``<`` قبل ``select``)، فأي قيمة مش صفر كانت بترجّع العرض نفسه: ٣٢ لـ
        ``0x80_0000`` بدل ٢٣، و٦٤ لصفر على ``مقاس`` بدل ٣٢. طلع وهو المسح كلمة كلمة في ``نص`` بيدوّر على البايت بيه.
        """
        assert self._tmp
        source = os.path.join(self._tmp.name, "بتات.عين")
        module = os.path.join(self._tmp.name, "بتات.wasm")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("دالة ابدأ() {\n"
                         "    حط أ: مقاس = 0x80_0000\n    حط ب: ط٣٢ = 0x80_0000\n    حط ج: ط٦٤ = 0x80_0000\n"
                         "    حط د: ط١٦ = 0x80\n    حط ه: مقاس = ٠\n"
                         "    اطبع(\"{@عدّ_أصفار_النهاية(أ)} {@عدّ_أصفار_النهاية(ب)} {@عدّ_أصفار_النهاية(ج)} "
                         "{@عدّ_أصفار_النهاية(د)} {@عدّ_أصفار_النهاية(ه)}\")\n"
                         "    اطبع(\"{@عدّ_أصفار_البداية(أ)} {@عدّ_أصفار_البداية(ب)} {@عدّ_أصفار_البداية(د)} "
                         "{@عدّ_أصفار_البداية(ه)}\")\n}\n")
        done = subprocess.run([self._exe, "ابني", source, "--مكتبة", LIBRARY, "--هدف", ROW, *self.FLAGS,
                               "--ناتج", module], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        ran = subprocess.run(["node", "--no-warnings", HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (0, "23 23 23 7 32\n8 8 8 32\n"))

    def test_without_an_os_the_module_talks_to_host_hooks(self) -> None:
        """«--من_غير_نظام»: استيرادات `env.ain_host_*` و`ain_entry` زي صف سي-واسم٣٢، ومفيش WASI."""
        assert self._tmp
        source = os.path.join(self._tmp.name, "خطافات.عين")
        module = os.path.join(self._tmp.name, "خطافات.wasm")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write('دالة ابدأ() {\n    اطبع("من غير نظام {٦ * ٧}")\n    وقّف("خلاص")\n}\n')
        done = subprocess.run([self._exe, "ابني", source, "--مكتبة", LIBRARY, "--هدف", ROW, "--من_غير_نظام",
                               "--ناتج", module], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(module, "rb") as handle:
            data = handle.read()
        self.assertIn(b"ain_host_write", data)
        self.assertNotIn(b"wasi_snapshot_preview1", data)
        ran = subprocess.run(["node", HOOKS_HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(ran.returncode, 3, ran.stderr.decode("utf-8", "replace"))
        self.assertEqual(ran.stdout, "من غير نظام 42\n".encode("utf-8"))
        self.assertTrue(ran.stderr.decode("utf-8").endswith("خلاص\n"), ran.stderr)

    def test_an_addon_exports_its_functions_to_node(self) -> None:
        """إضافة: وحدة من غير «ابدأ» (من غير نظام)، و«@تصدير» بتطلع دوال بأنواع JavaScript."""
        assert self._tmp
        source = os.path.join(self._tmp.name, "إضافة.عين")
        module = os.path.join(self._tmp.name, "إضافة.wasm")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write('@تصدير @اسم("اجمع")\nدالة اجمع_ص٣٢(أ: ص٣٢، ب: ص٣٢): ص٣٢ = أ + ب\n\n'
                         '@تصدير @اسم("مربع")\nدالة مربع(س: ط٦٤): ط٦٤ = س * س\n\n'
                         '@تصدير @اسم("قول")\nدالة قول(ن: ط٨) {\n    اطبع("إضافة عين {ن}")\n}\n')
        done = subprocess.run([self._exe, "ابني", source, "--مكتبة", LIBRARY, "--هدف", ROW, "--من_غير_نظام",
                               "--ناتج", module], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        for args, expected in ((["اجمع", "3", "4"], "7\n"), (["اجمع", "-5", "2"], "-3\n"),
                               (["مربع", "12"], "144\n"), (["قول", "200"], "إضافة عين 200\n")):
            ran = subprocess.run(["node", ADDON_HOST, module, *args], capture_output=True, timeout=RUN_TIMEOUT)
            self.assertEqual((ran.returncode, ran.stdout.decode("utf-8").replace("\r\n", "\n")), (0, expected),
                             ran.stderr.decode("utf-8", "replace"))

    def test_an_export_takes_and_returns_an_aggregate(self) -> None:
        """التجميعة على حدود `@تصدير`: المعامل إزاحة في الذاكرة الخطّية، والرجوع بمخزن من بره
        (`ar` معامل أولاني) وبترجّع نفس الإزاحة عشان اللي بره يسلسل."""
        assert self._tmp
        source = os.path.join(self._tmp.name, "تجميعة.عين")
        module = os.path.join(self._tmp.name, "تجميعة.wasm")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write('نوع نقطة {{ عام س: ص٣٢ ؛ عام ص: ص٣٢ }}\n\n'
                         '@تصدير @اسم("مجموع")\nدالة مجموع(ن: نقطة): ص٣٢ = ن.س + ن.ص\n\n'
                         '@تصدير @اسم("ازاحة")\n'
                         'دالة ازاحة(ن: نقطة، د: ص٣٢): نقطة = نقطة {{ س: ن.س + د، ص: ن.ص + د }}\n'
                         .replace("{{", "{").replace("}}", "}"))
        done = subprocess.run([self._exe, "ابني", source, "--مكتبة", LIBRARY, "--هدف", ROW,
                               "--من_غير_نظام", "--ناتج", module],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        ran = subprocess.run(["node", AGGREGATE_HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))
        self.assertEqual(ran.stdout.decode("utf-8").replace("\r\n", "\n"), "7\nصح 13 14\n")

    def test_an_unsupported_construct_is_refused_by_name(self) -> None:
        """«@قسم» على دالة (مالهاش معنى في وحدة واسم): رفض بسطر بيسمّيها، ومفيش ملف بيطلع."""
        assert self._tmp
        source = os.path.join(self._tmp.name, "تصدير.عين")
        out = os.path.join(self._tmp.name, "تصدير.wasm")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write('@قسم(".nas2")\nدالة ف() { }\n\nدالة ابدأ() {\n    ف()\n}\n')
        ok, err = self.build(source, ROW, out)
        self.assertFalse(ok)
        self.assertIn("خطأ: واسم: دالة في قسم مسمّى (@قسم)", err)


class NativeWasm32O1(NativeWasm32):
    """١٧-هـ: نفس المدوّنة والحزم بـ‎-O1 — الدوال بتطلع من التمثيل المنخفض بعد مرورات المحسّن (واللي بيترفض
    هناك من الطريق القديم)، والمرجع هو هو الأصلي. التانيين مالهمش دعوة بالتحسين فمبيتعادوش."""
    FLAGS = ["-O1"]
    test_a_module_is_written_without_a_toolchain = None  # type: ignore[assignment]
    test_without_an_os_the_module_talks_to_host_hooks = None  # type: ignore[assignment]
    test_an_addon_exports_its_functions_to_node = None  # type: ignore[assignment]
    test_an_export_takes_and_returns_an_aggregate = None  # type: ignore[assignment]
    test_an_unsupported_construct_is_refused_by_name = None  # type: ignore[assignment]


if __name__ == "__main__":
    unittest.main()
