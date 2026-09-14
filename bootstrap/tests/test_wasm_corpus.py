"""M14 — native wasm32 (``مترجم/خطة-اللوحات.md`` W-8, ``مترجم/خلفية/واسم.عين``).

The golden corpus (``tests/programs/``) and the feature suites (``مترجم/اختبارات/``)
are built for ``--هدف واسم٣٢`` -- the compiler writes the ``.wasm`` module itself,
no C compiler and no linker -- and run under node with the same host shim the
``سي-واسم٣٢`` row uses (``c32/wasm_host.mjs``: ``env.ain_host_write`` /
``ain_host_exit`` / ``ain_host_alloc``).  Each run is compared with the native
**arm64** build: same stdout, same stderr, same exit code (modulo 256).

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
HOST = os.path.join(HERE, "c32", "wasm_host.mjs")
VALIDATE = os.path.join(HERE, "c32", "wasm_validate.mjs")
ROW = "واسم٣٢"
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: (programs, suites) that must agree; raise as slices land.
FLOORS = (55, 93)


class NativeWasm32(unittest.TestCase):
    maxDiff = None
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
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        return os.path.exists(out) and done.returncode == 0, done.stderr.decode("utf-8", "replace")

    def one(self, name: str, entry: str) -> "tuple[str, str]":
        assert self._tmp
        base = os.path.join(self._tmp.name, "p%s" % hashlib.sha1(name.encode("utf-8")).hexdigest()[:12])
        ok, _ = self.build(entry, "arm64", base + ".exe")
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
        ref = subprocess.run([base + ".exe"], capture_output=True, timeout=RUN_TIMEOUT)
        try:
            got = subprocess.run(["node", HOST, base + ".wasm"], capture_output=True, timeout=RUN_TIMEOUT)
        except subprocess.TimeoutExpired:
            return "differs", "مهلة (وقوع)"
        want_out = ref.stdout.replace(b"\r\n", b"\n")
        if name in EXPECTED_32:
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
        ran = subprocess.run(["node", HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual((ran.returncode, ran.stdout), (0, "أهلا من واسم\n".encode("utf-8")))

    def test_an_unsupported_construct_is_refused_by_name(self) -> None:
        """«@تصدير» على دالة: رفض بسطر بيسمّيها، ومفيش ملف بيطلع."""
        assert self._tmp
        source = os.path.join(self._tmp.name, "تصدير.عين")
        out = os.path.join(self._tmp.name, "تصدير.wasm")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write('@تصدير\nدالة بره_() { }\n\ndالة ابدأ() { }\n'.replace("dالة", "دالة"))
        ok, err = self.build(source, ROW, out)
        self.assertFalse(ok)
        self.assertIn("خطأ: واسم: دالة مصدّرة (@تصدير)", err)


if __name__ == "__main__":
    unittest.main()
