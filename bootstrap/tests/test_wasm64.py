"""wasm64 — the memory64 row of the native WebAssembly backend (D-24, ``مترجم/خطة-اللوحات.md`` W-a).

``--هدف واسم٦٤`` is the ``واسم٣٢`` machine and backend with ``عرض_المؤشر = ٨``: the module's
memory is a memory64 one, so every address in it -- the operand of every load and store,
the operands of ``memory.copy/fill/grow``, the shadow-stack global, the data segment offset --
is ``i64``.  WASI preview 1 has no 64-bit variant, so the row is freestanding only: output,
exit and the heap come from the three ``env.ain_host_*`` hooks, and pointers cross that
boundary as ``i64`` (``BigInt`` in JavaScript; ``c32/wasm64_host.mjs``).

What is judged, and by whom:

* **The corpus.**  ``tests/programs/`` and ``مترجم/اختبارات/`` are built for the row at tree
  level and at ``-O1`` and run under node.  Each run must equal the native arm64 run (same
  stdout, stderr, exit code).  Where it does not, the same source is built for
  ``واسم٣٢ --من_غير_نظام`` -- the other freestanding row, same hooks -- and the two
  freestanding runs must be equal: that is a program about having no OS (arguments, files),
  and the set of those is asserted exactly.
* **Above 4 GiB, for real.**  The corpus runs with ``AIN_WASM64_HIGH=1``: the host grows the
  memory by 4 GiB before the entry point, so every heap address the program ever sees is
  above 2^32.  An address truncated to 32 bits anywhere reads other memory.  This is the
  oracle that matters: a compiler that kept the wasm32 pointer mask in scaled addressing
  passes the whole corpus with a low heap and fails four programs with the high one
  (measured while writing this file).  One program more allocates 5 GiB itself and reads,
  writes, copies and prints through pointers past the boundary.
* **The module, by decoders we did not write.**  ``WebAssembly.validate`` in V8 type-checks
  every body against the memory's address type, so a module with an ``i32`` address left
  anywhere does not validate; LLVM's ``obj2yaml`` and ``llvm-objdump`` (when installed)
  read the memory limits flag, the global, the data offset and the import signatures.
* **Refusals.**  WASI on a 64-bit wasm row, the C route, ``--خام``, threads, thread-locals
  and inline assembly are refused with exact diagnostics, and no file is written.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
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
from test_c_corpus import golden, suite_programs  # noqa: E402
from target_refusal import refusal_reasons  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
SUITES = os.path.join(PROJECT, "مترجم", "اختبارات")
HOST = os.path.join(HERE, "c32", "wasm64_host.mjs")
HOST_32 = os.path.join(HERE, "c32", "wasm_host.mjs")
ADDON_HOST = os.path.join(HERE, "c32", "wasm64_addon.mjs")
AGGREGATE_HOST = os.path.join(HERE, "c32", "wasm64_aggregate.mjs")
VALIDATE = os.path.join(HERE, "c32", "wasm_validate.mjs")
LLVM = "/opt/homebrew/opt/llvm/bin"
ROW = "واسم٦٤"
ROW_32 = "واسم٣٢"
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0

#: (programs, suites) that must agree with native arm64; raise as the corpus grows.
FLOORS = (56, 176)
#: Programs whose output is about having no OS: both freestanding rows agree with each other, not with arm64.
NO_OS = {"40_args_count", "41_file_io"}
#: نفس الحكاية في الحزم: برنامج عن الملفات بيقول «مفيش ملفات» من غير نظام، زي `واسم٣٢ --من_غير_نظام` بالحرف.
NO_OS_SUITES = {"مكتبة/11_ملف_روح_ل"}
#: Every refusal the corpus may meet on this row, by the start of its reason.
KNOWN_REFUSALS = (
    "مفيش مجمّع نصي للآلة دي",
    "من غير نظام مفيش خيوط",
    ": الخيوط و«@محلي_للخيط» لسه",
    ": متغير عام مصدّر أو في قسم مسمّى (@تصدير/@قسم)",
)

#: ٥ جيجا من الكومة: القراية والكتابة والنسخ والطباعة من مؤشرات فوق ٢^٣٢.
ABOVE_4GIB = """هات ذاكرة

دالة ابدأ() {
    // ٥ جيجا من صفحات المضيف: آخرها عنوانه فوق ٢^٣٢ حتماً، مهما كان أولها فين.
    خلي جيجا: مقاس = ١٠٢٤ * ١٠٢٤ * ١٠٢٤
    خلي حجم: مقاس = ٥ * جيجا
    حط ش = ذاكرة.صفحات.احجز[بايت](حجم) والا {
        اطبع("الحجز فشل")
        رجّع
    }
    خلي فوق: مقاس = حجم - ٧
    ش[فوق] = 0xA5
    ش[٣] = 0x5A
    على مسؤوليتي {
        خلي أول = ش.مؤشر زي مقاس
        // نفس البايت من مؤشر خام محسوب بالجمع، مش بالفهرس.
        خلي م = ش.مؤشر + فوق
        اطبع("{*م} {ش[٣]} {ش[فوق - ١]}")
        خلي عنوانه = م زي مقاس
        اطبع("فوق ٤ جيجا: {عنوانه > 0xFFFF_FFFF} والفرق {عنوانه - أول == فوق}")
        // نسخ عبر الحد: `memory.copy` بأطراف `i64`.
        حط ك: [٨]بايت = [١، ٢، ٣، ٤، ٥، ٦، ٧، ٨]
        ذاكرة.انسخ(م، &ك[٠] زي *ثابت بايت، ٧)
        اطبع("{ش[فوق]} {ش[فوق + ٦]} {ش.طول == حجم}")
        خلي كلمة = &ش[فوق - ٩] زي *ط٦٤
        *كلمة = 0x1122_3344_5566_7788
        اطبع("{*كلمة == 0x1122_3344_5566_7788} {ش[فوق - ٩]} {ش[فوق - ٢]}")
    }
}
"""
ABOVE_4GIB_OUT = "165 90 0\nفوق ٤ جيجا: صح والفرق صح\n1 7 صح\nصح 136 17\n"

#: ثوابت «هدف» على الصف: الآلة لسه «واسم٣٢» (والـ«شوف» الشامل القديم شامل)، والعرض هو اللي بيقول.
TARGET_CONSTANTS = """هات هدف

نوع زوج { عام أ: بايت ؛ عام م: *بايت؟ ؛ عام ن: []ثابت بايت }

@على(واسم٣٢)
دالة آلته(): نص = "واسم"

@على(_)
دالة آلته(): نص = "غيرها"

// شامل من غير «_»: احتمالات «آلة» ما اتغيّرتش بـ«واسم٦٤» — هو آلة «واسم٣٢» بعرض مؤشر ٨.
دالة اسم_الآلة(): نص {
    شوف هدف.الآلة {
        هدف.آلة.أرم٦٤ يبقى رجّع "أرم٦٤"
        هدف.آلة.س٦٤ يبقى رجّع "س٦٤"
        هدف.آلة.أرم٣٢ يبقى رجّع "أرم٣٢"
        هدف.آلة.ريسك٣٢ يبقى رجّع "ريسك٣٢"
        هدف.آلة.واسم٣٢ يبقى رجّع "واسم٣٢"
        هدف.آلة.ريسك٦٤ يبقى رجّع "ريسك٦٤"
    }
}

دالة ابدأ() {
    اطبع("{اسم_الآلة()} {آلته()} مؤشر {هدف.عرض_المؤشر} ذرّية {هدف.أكبر_ذرّية}")
    اطبع("نظام {هدف.فيه_نظام} استيراد {هدف.فيه_استيراد} خرج {هدف.فيه_جهاز_خرج} ملفات {هدف.فيه_ملفات} معدن {هدف.النظام == هدف.نظام_تشغيل.من_غير_نظام}")
    اطبع("{@حجم(مقاس)} {@حجم(*بايت)} {@حجم([]بايت)} {@حجم(نص)} {@حجم(زوج)} {@محاذاة(زوج)}")
}
"""
TARGET_OUT_64 = "واسم٣٢ واسم مؤشر 8 ذرّية 8\nنظام غلط استيراد صح خرج صح ملفات غلط معدن صح\n8 8 16 16 32 8\n"
TARGET_OUT_32 = "واسم٣٢ واسم مؤشر 4 ذرّية 4\nنظام غلط استيراد صح خرج صح ملفات غلط معدن صح\n4 4 8 8 16 4\n"

ADDON = ('@تصدير @اسم("اجمع")\nدالة اجمع_ص٣٢(أ: ص٣٢، ب: ص٣٢): ص٣٢ = أ + ب\n\n'
         '@تصدير @اسم("مربع")\nدالة مربع(س: ط٦٤): ط٦٤ = س * س\n\n'
         '@تصدير @اسم("قول")\nدالة قول(ن: ط٨) {\n    اطبع("إضافة عين {ن}")\n}\n\n'
         '@تصدير @اسم("بعده")\nدالة بعده(م: *ثابت بايت، ن: مقاس): مقاس = ن + @حجم(*بايت)\n')
AGGREGATE = ('نوع نقطة { عام س: ص٣٢ ؛ عام ص: ص٣٢ }\n\n'
             '@تصدير @اسم("مجموع")\nدالة مجموع(ن: نقطة): ص٣٢ = ن.س + ن.ص\n\n'
             '@تصدير @اسم("ازاحة")\nدالة ازاحة(ن: نقطة، د: ص٣٢): نقطة = نقطة { س: ن.س + د، ص: ن.ص + د }\n')

WASI_64 = "الآلة = واسم٣٢\nالنظام = واسي\nالخلفية = أصلية\nالصيغة = واسم\nعرض_المؤشر = 8\n"
BARE_64 = "الآلة = واسم٣٢\nالنظام = من_غير_نظام\nالخلفية = أصلية\nالصيغة = واسم\nعرض_المؤشر = 8\n"
C_64 = "الآلة = واسم٣٢\nالنظام = من_غير_نظام\nالخلفية = سي\nالصيغة = سي\nعرض_المؤشر = 8\n"

REFUSE_WASI = ("«النظام = واسي» مع «عرض_المؤشر = 8» مالوش وجود: WASI preview 1 عناوينها ٣٢ بت ومالهاش نسخة ٦٤ — "
               "«واسم٦٤» من غير نظام بس (خطّافات «ain_host_*»)")
REFUSE_C_FILE = "«عرض_المؤشر = 8» على «واسم٣٢» (wasm64) بالخلفية الأصلية بس: طريق سي واقف عند wasm32"
REFUSE_ROUTE = ("خطأ: «واسم٦٤» وحدة WebAssembly (memory64) من الخلفية الأصلية وبس: من غير «--بالسي» (طريق سي واقف عند "
                "wasm32) ولا «--خام» ولا «--صيغة عويس»")


class NativeWasm64(unittest.TestCase):
    maxDiff = None
    #: رايات زيادة لبناء واسم بس (المرجع الأصلي زي ما هو).
    FLAGS: "list[str]" = []
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("node"):
            raise unittest.SkipTest("مفيش node")
        probe = subprocess.run(["node", "-e", "new WebAssembly.Memory({address:'i64',initial:1n})"],
                               capture_output=True, timeout=RUN_TIMEOUT)
        if probe.returncode != 0:
            raise unittest.SkipTest("node ده مالوش memory64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-wasm64-", ignore_cleanup_errors=True)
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

    # ─────────────────────────── أدوات ───────────────────────────

    def ain(self, *args: str) -> "subprocess.CompletedProcess[bytes]":
        assert self._exe
        return subprocess.run([self._exe, *args], capture_output=True, timeout=BUILD_TIMEOUT)

    def build(self, entry: str, target: str, out: str, *extra: str) -> "tuple[bool, str]":
        if os.path.exists(out):
            os.remove(out)
        flags = self.FLAGS if target != self.native() else []
        done = self.ain("ابني", entry, "--مكتبة", LIBRARY, "--هدف", target, *flags, *extra, "--ناتج", out)
        return os.path.exists(out) and done.returncode == 0, done.stderr.decode("utf-8", "replace")

    @staticmethod
    def native() -> str:
        """المرجع الأصلي للمضيف: arm64 لويندوز، و`ماك-arm64` على الماك."""
        return "ماك-arm64" if sys.platform == "darwin" else "arm64"

    def write(self, name: str, text: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def module(self, name: str, text: str, *extra: str) -> str:
        """بيبني `text` للصف وبيرجّع مسار الوحدة."""
        assert self._tmp
        source = self.write(name + ".عين", text)
        out = os.path.join(self._tmp.name, name + ".wasm")
        ok, err = self.build(source, ROW, out, *extra)
        self.assertTrue(ok, err)
        return out

    @staticmethod
    def node(host: str, module: str, *args: str, high: bool = False, cwd: "str | None" = None):
        env = dict(os.environ, AIN_WASM64_HIGH="1" if high else "0")
        return subprocess.run(["node", "--no-warnings", host, module, *args], capture_output=True, timeout=RUN_TIMEOUT,
                              cwd=cwd, env=env)

    def run_text(self, module: str, high: bool = False) -> "tuple[int, str, str]":
        ran = self.node(HOST, module, high=high)
        return ran.returncode, ran.stdout.decode("utf-8", "replace"), ran.stderr.decode("utf-8", "replace")

    # ─────────────────────────── المدوّنة ───────────────────────────

    def one(self, name: str, entry: str) -> "tuple[str, str]":
        assert self._tmp
        base = os.path.join(self._tmp.name, "p%s" % hashlib.sha1(name.encode("utf-8")).hexdigest()[:12])
        ok, _ = self.build(entry, self.native(), base + ".exe")
        if not ok:
            return "skip", ""
        ok, err = self.build(entry, ROW, base + ".wasm")
        if not ok:
            lines = refusal_reasons(err, "خطأ: واسم", ROW)
            if not lines:
                return "differs", "بناء %s فشل من غير سطر رفض (كراش؟): %s" % (ROW, err[:400])
            if not lines[0].startswith(KNOWN_REFUSALS):
                return "differs", "رفض مش من المعروفين: %s" % lines[0]
            return "refuses", lines[0]
        valid = subprocess.run(["node", VALIDATE, base + ".wasm"], capture_output=True, timeout=RUN_TIMEOUT)
        if valid.returncode != 0:
            return "differs", "WebAssembly.validate رفضت الوحدة"
        workdir = base + ".d"
        os.makedirs(workdir, exist_ok=True)

        def outcome(done) -> "tuple[int, bytes, bytes]":
            return (done.returncode & 255, done.stdout.replace(b"\r\n", b"\n"), done.stderr.replace(b"\r\n", b"\n"))

        ref = outcome(subprocess.run([base + ".exe"], capture_output=True, timeout=RUN_TIMEOUT, cwd=workdir))
        try:
            # الكومة كلها فوق ٤ جيجا: العنوان اللي بيتقص لـ٣٢ بت بيقرا من مكان تاني.
            got = outcome(self.node(HOST, base + ".wasm", high=True, cwd=workdir))
        except subprocess.TimeoutExpired:
            return "differs", "مهلة (وقوع)"
        if got == ref:
            return "agrees", ""
        # مش زي الأصلي: يبقى لازم زي الصف التاني اللي من غير نظام بالحرف (برنامج عن الوسيطات أو الملفات).
        ok, err = self.build(entry, ROW_32, base + ".32.wasm", "--من_غير_نظام")
        if ok:
            bare = outcome(subprocess.run(["node", "--no-warnings", HOST_32, base + ".32.wasm"], capture_output=True,
                                          timeout=RUN_TIMEOUT, cwd=workdir))
            if bare == got:
                return "no-os", ""
        return "differs", "rc %d/%d out %r err %r" % (got[0], ref[0], got[1][:160], got[2][:160])

    def sweep(self, items: "list[tuple[str, str]]") -> "dict[str, list[str]]":
        tally: "dict[str, list[str]]" = {"agrees": [], "refuses": [], "differs": [], "skip": [], "no-os": []}
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for (name, _), (kind, detail) in zip(items, pool.map(lambda it: self.one(*it), items)):
                tally[kind].append(name if not detail else "%s: %s" % (name, detail))
        return tally

    def test_the_golden_corpus(self) -> None:
        tally = self.sweep(golden())
        print("\n%s على المدوّنة: اتفق %d، من غير نظام %d، اترفض %d، اختلف %d" % (
            ROW, len(tally["agrees"]), len(tally["no-os"]), len(tally["refuses"]), len(tally["differs"])))
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertEqual(set(tally["no-os"]), NO_OS)
        self.assertGreaterEqual(len(tally["agrees"]), FLOORS[0])

    def test_the_feature_suites(self) -> None:
        tally = self.sweep(suite_programs())
        print("\n%s على الحزم: اتفق %d، من غير نظام %d، اترفض %d، اختلف %d" % (
            ROW, len(tally["agrees"]), len(tally["no-os"]), len(tally["refuses"]), len(tally["differs"])))
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertEqual(set(tally["no-os"]), NO_OS_SUITES)
        self.assertGreaterEqual(len(tally["agrees"]), FLOORS[1])

    # ─────────────────────────── فوق ٤ جيجا ───────────────────────────

    def test_memory_above_4gib_is_addressed(self) -> None:
        """٥ جيجا من الخطّاف: قراية وكتابة ونسخ وكلمة ٨ بايت من مؤشرات فوق ٢^٣٢ — والكومة تحت أو فوق."""
        module = self.module("فوق٤", ABOVE_4GIB)
        for high in (False, True):
            with self.subTest(high=high):
                self.assertEqual(self.run_text(module, high), (0, ABOVE_4GIB_OUT, ""))

    def test_an_export_takes_and_returns_an_aggregate_above_4gib(self) -> None:
        """التجميعة على حدود `@تصدير`: إزاحتها `i64` (`BigInt`) رايح جاي، والمخزن اللي بره حاطّه فوق ٤ جيجا —
        وعند نفس الإزاحة مقصوصة لـ٣٢ بت قيم تانية، فالقص كان هيطلّع ١١٠ مش ٧."""
        module = self.module("تجميعة", AGGREGATE)
        ran = self.node(AGGREGATE_HOST, module)
        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))
        self.assertEqual(ran.stdout.decode("utf-8"), "7\nصح bigint 13 14\n")

    # ─────────────────────────── الوحدة والحدود ───────────────────────────

    def test_the_module_is_memory64_by_decoders_we_did_not_write(self) -> None:
        """V8 بيقبل الوحدة (فحص الأنواع بيلزم كل عنوان `i64`)، وLLVM بيقرا راية الذاكرة والعام والبيانات والاستيراد."""
        module = self.module("أهلا", 'دالة ابدأ() {\n    اطبع("أهلا من واسم٦٤ {٦ * ٧}")\n}\n')
        with open(module, "rb") as handle:
            data = handle.read()
        self.assertEqual(data[:8], b"\0asm\1\0\0\0")
        self.assertIn(b"ain_host_write", data)
        self.assertNotIn(b"wasi_snapshot_preview1", data)
        valid = subprocess.run(["node", VALIDATE, module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(valid.returncode, 0, valid.stdout.decode("utf-8", "replace"))
        self.assertEqual(self.run_text(module), (0, "أهلا من واسم٦٤ 42\n", ""))
        # ذاكرة عنوانها `i64` بتكبر فوق ٦٥٥٣٦ صفحة؛ ذاكرة wasm32 عمرها ما تعدّيها. والخطّاف بيرمي لو المؤشر مش BigInt.
        grown = subprocess.run(["node", "--input-type=module", "-e", (
            "import fs from 'node:fs';"
            "const env={ain_host_write(){},ain_host_exit(){},ain_host_alloc(){return 0n}};"
            "const {instance}=await WebAssembly.instantiate(fs.readFileSync(process.argv[1]),{env});"
            "const m=instance.exports.memory;const old=m.grow(65537n);"
            "console.log(typeof old, m.buffer.byteLength > 4294967296);"), module],
            capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual((grown.returncode, grown.stdout.decode()), (0, "bigint true\n"), grown.stderr.decode())
        obj2yaml = os.path.join(LLVM, "obj2yaml")
        if not os.path.exists(obj2yaml):
            self.skipTest("مفيش obj2yaml (LLVM): الوحدة عدّت V8 بس")
        yaml = subprocess.run([obj2yaml, module], capture_output=True, timeout=RUN_TIMEOUT).stdout.decode("utf-8")
        flat = " ".join(yaml.split())
        self.assertIn("Memories: - Flags: [ IS_64 ]", flat)
        self.assertIn("Globals: - Index: 0 Type: I64 Mutable: true InitExpr: Opcode: I64_CONST", flat)
        self.assertIn("InitFlags: 0 Offset: Opcode: I64_CONST Value: 1024", flat)
        # ain_host_write(قناة i32، مؤشر i64، طول i32)؛ ain_host_alloc(i64) -> i64.
        self.assertIn("- Index: 0 ParamTypes: - I32 - I64 - I32 ReturnTypes: []", flat)
        self.assertIn("ParamTypes: - I64 ReturnTypes: - I64", flat)
        self.assertIn("Field: ain_host_write Kind: FUNCTION SigIndex: 0", flat)
        # الجدول فهرسه `i32` على الاتنين (`call_indirect` مالوش دعوة بعرض الذاكرة): الراية على الذاكرة وبس.
        self.assertEqual(flat.count("IS_64"), 1)
        objdump = os.path.join(LLVM, "llvm-objdump")
        if os.path.exists(objdump):
            listing = subprocess.run([objdump, "-d", module], capture_output=True, timeout=RUN_TIMEOUT)
            text = listing.stdout.decode("utf-8", "replace")
            self.assertEqual(listing.returncode, 0, listing.stderr.decode("utf-8", "replace"))
            self.assertNotIn("unknown", text)
            self.assertIn("memory.copy", text)
            # اللي فاضل من `i32.wrap_i64`: طول الكتابة وكود الخروج (أطراف `int32_t` في الخطّافات) وبس.
            self.assertLessEqual(text.count("i32.wrap_i64"), 2, text.count("i32.wrap_i64"))

    def test_the_wasm32_module_keeps_its_i32_addresses(self) -> None:
        """نفس المصدر على `واسم٣٢ --من_غير_نظام`: ذاكرة ٣٢ بت وخطّافات `i32` — الراية ما لمستش الصف القديم."""
        assert self._tmp
        source = self.write("أهلا٣٢.عين", 'دالة ابدأ() {\n    اطبع("أهلا")\n}\n')
        out = os.path.join(self._tmp.name, "أهلا٣٢.wasm")
        ok, err = self.build(source, ROW_32, out, "--من_غير_نظام")
        self.assertTrue(ok, err)
        obj2yaml = os.path.join(LLVM, "obj2yaml")
        if not os.path.exists(obj2yaml):
            self.skipTest("مفيش obj2yaml (LLVM)")
        flat = " ".join(subprocess.run([obj2yaml, out], capture_output=True, timeout=RUN_TIMEOUT).stdout.decode().split())
        self.assertNotIn("IS_64", flat)
        self.assertIn("Globals: - Index: 0 Type: I32 Mutable: true InitExpr: Opcode: I32_CONST", flat)
        self.assertIn("- Index: 0 ParamTypes: - I32 - I32 - I32 ReturnTypes: []", flat)

    def test_the_hooks_and_the_trap_path(self) -> None:
        """الخرج والوقفة من الخطّافات: الرسالة على الأخطاء وكود الخروج ٣، والمؤشر `BigInt` (الكعب بيرمي لو لأ)."""
        module = self.module("خطافات", 'دالة ابدأ() {\n    اطبع("من غير نظام {٦ * ٧}")\n    وقّف("خلاص")\n}\n')
        code, out, err = self.run_text(module, high=True)
        self.assertEqual((code, out), (3, "من غير نظام 42\n"), err)
        self.assertTrue(err.endswith("خلاص\n"), err)

    def test_an_addon_exports_its_functions_to_node(self) -> None:
        """إضافة: اللي ٤ بايت رقم عادي، و`ط٦٤` والمؤشر و`مقاس` `BigInt`."""
        module = self.module("إضافة", ADDON)
        for args, expected in ((["اجمع", "3", "4"], "number 7\n"), (["اجمع", "-5", "2"], "number -3\n"),
                               (["مربع", "12"], "bigint 144\n"), (["قول", "200"], "إضافة عين 200\n"),
                               (["بعده", "5", "7"], "bigint 15\n")):
            ran = self.node(ADDON_HOST, module, *args)
            self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (0, expected),
                             ran.stderr.decode("utf-8", "replace"))

    # ─────────────────────────── الوصف ───────────────────────────

    def test_the_target_module_says_wasm32_with_an_8_byte_pointer(self) -> None:
        """`هدف.الآلة` لسه `واسم٣٢` (الـ`شوف` الشامل القديم بيتبني زي ما هو)، و`هدف.عرض_المؤشر` ٨، والتخطيط بيه."""
        assert self._tmp
        module = self.module("هدفه", TARGET_CONSTANTS)
        self.assertEqual(self.run_text(module), (0, TARGET_OUT_64, ""))
        out = os.path.join(self._tmp.name, "هدفه٣٢.wasm")
        ok, err = self.build(os.path.join(self._tmp.name, "هدفه.عين"), ROW_32, out, "--من_غير_نظام")
        self.assertTrue(ok, err)
        ran = subprocess.run(["node", HOST_32, out], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual((ran.returncode, ran.stdout.decode("utf-8")), (0, TARGET_OUT_32))

    def test_the_row_is_listed_and_a_descriptor_file_reproduces_it(self) -> None:
        """`عين أهداف` بيعدّه، وملف `.هدف` بنفس الحقايق (آلة واسم٣٢، عرض ٨، من غير نظام) بيطلّع نفس البايتات."""
        assert self._tmp
        listed = self.ain("أهداف")
        self.assertEqual(listed.returncode, 0)
        self.assertIn("  واسم٦٤ ", listed.stdout.decode("utf-8"))
        source = self.write("صف.عين", 'دالة ابدأ() {\n    اطبع("صف")\n}\n')
        named = os.path.join(self._tmp.name, "صف_باسمه.wasm")
        filed = os.path.join(self._tmp.name, "صف_بملفه.wasm")
        ok, err = self.build(source, ROW, named)
        self.assertTrue(ok, err)
        ok, err = self.build(source, self.write("معدن٦٤.هدف", BARE_64), filed)
        self.assertTrue(ok, err)
        with open(named, "rb") as a, open(filed, "rb") as b:
            self.assertEqual(a.read(), b.read())
        # «--من_غير_نظام» على الصف مالهاش أثر: هو من غير نظام أصلاً. و«wasm64» نفس الإملاء.
        for extra, target in (("--من_غير_نظام", ROW), (None, "wasm64")):
            again = os.path.join(self._tmp.name, "صف_تاني.wasm")
            ok, err = self.build(source, target, again, *([extra] if extra else []))
            self.assertTrue(ok, err)
            with open(named, "rb") as a, open(again, "rb") as b:
                self.assertEqual(a.read(), b.read(), target)

    # ─────────────────────────── الرفض ───────────────────────────

    def refused(self, source: str, *args: str) -> "tuple[int, str]":
        assert self._tmp
        out = os.path.join(self._tmp.name, "مرفوض.wasm")
        if os.path.exists(out):
            os.remove(out)
        done = self.ain("ابني", source, "--مكتبة", LIBRARY, *args, "--ناتج", out)
        self.assertFalse(os.path.exists(out), "الرفض ساب ملف")
        return done.returncode, done.stderr.decode("utf-8", "replace")

    def test_wasi_on_wasm64_is_refused_by_name(self) -> None:
        """WASI preview 1 مالهاش نسخة ٦٤ بت: واصف بيطلب «واسي» بعرض ٨ بيترفض بسطر بيقول ليه وإيه البديل."""
        hello = self.write("مرفوض.عين", 'دالة ابدأ() {\n    اطبع("لأ")\n}\n')
        code, err = self.refused(hello, "--هدف", self.write("واسي٦٤.هدف", WASI_64))
        self.assertEqual(code, 2, err)
        self.assertIn("واسي٦٤.هدف: " + REFUSE_WASI + "\n", err)

    def test_the_c_route_and_raw_images_are_refused_by_name(self) -> None:
        """طريق سي واقف عند wasm32 (ترويسته `__wasm32__` وعرضه ٤)، والصورة الخام مالهاش معنى لوحدة واسم."""
        hello = self.write("مرفوض.عين", 'دالة ابدأ() {\n    اطبع("لأ")\n}\n')
        for flag in ("--بالسي", "--خام"):
            with self.subTest(flag):
                code, err = self.refused(hello, "--هدف", ROW, flag)
                self.assertEqual((code, err.splitlines()[:1]), (1, [REFUSE_ROUTE]), err)
        code, err = self.refused(hello, "--هدف", self.write("سي٦٤.هدف", C_64))
        self.assertEqual(code, 2, err)
        self.assertIn("سي٦٤.هدف: " + REFUSE_C_FILE + "\n", err)
        # وعرض ٨ على آلة ٣٢ بت تانية لسه غلط زي ما كان.
        arm = "الآلة = أرم٣٢\nالنظام = من_غير_نظام\nالخلفية = أصلية\nالصيغة = إلف\nعرض_المؤشر = 8\n"
        code, err = self.refused(hello, "--هدف", self.write("أرم٨.هدف", arm))
        self.assertEqual(code, 2, err)
        self.assertIn("أرم٨.هدف: آلة ٣٢ بت «عرض_المؤشر» بتاعها ٤\n", err)

    def test_threads_thread_locals_and_assembly_are_refused_by_name(self) -> None:
        """الخيوط (مفيش نظام تحتها) و`@محلي_للخيط` و`@تجميع` (مفيش مجمّع نصي لواسم): رفض بالاسم ومفيش وحدة."""
        cases = (
            (os.path.join(SUITES, "خيوط", "01_شغّل_واستنى.عين"),
             "من غير نظام مفيش خيوط: الخيوط محتاجة نظام تشغيل (أو نواة) تحتها"),
            (self.write("محلي.عين", '@محلي_للخيط\nحط عداد: ص٦٤ = ٧\n\nدالة ابدأ() {\n    عداد += ١\n    اطبع("{عداد}")\n}\n'),
             ": الخيوط و«@محلي_للخيط» لسه"),
            (os.path.join(SUITES, "تجميع", "02_بتتنفذ_فعلا.عين"),
             "مفيش مجمّع نصي للآلة دي، والنص بيتجمّع «arm64» و«x64» و«ريسك٣٢» و«ريسك٦٤» و«أرم٣٢» بس"),
        )
        for source, reason in cases:
            with self.subTest(os.path.basename(source)):
                code, err = self.refused(source, "--هدف", ROW)
                self.assertEqual(code, 1, err)
                self.assertIn(reason, refusal_reasons(err, "خطأ: واسم", ROW), err)

    def test_run_is_refused_without_an_os(self) -> None:
        assert self._exe
        hello = self.write("مرفوض.عين", 'دالة ابدأ() {\n    اطبع("لأ")\n}\n')
        done = subprocess.run([self._exe, "شغّل", hello, "--مكتبة", LIBRARY, "--هدف", ROW], capture_output=True,
                              timeout=BUILD_TIMEOUT)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("خطأ: «شغّل» مع برنامج من غير نظام: مفيش نظام تحته يشغّله هنا", done.stderr.decode("utf-8"))


class NativeWasm64O1(NativeWasm64):
    """١٧-هـ على الصف: نفس المدوّنة والحزم بـ‎-O1 — الدوال من التمثيل المنخفض (صنف المؤشر فيه `ص٦٤`، فالعنوان
    بيوصل تعليمة الذاكرة `i64` من غير قص). واللي مالوش دعوة بالتحسين ما بيتعادش."""
    FLAGS = ["-O1"]
    test_the_module_is_memory64_by_decoders_we_did_not_write = None  # type: ignore[assignment]
    test_the_wasm32_module_keeps_its_i32_addresses = None  # type: ignore[assignment]
    test_the_hooks_and_the_trap_path = None  # type: ignore[assignment]
    test_the_target_module_says_wasm32_with_an_8_byte_pointer = None  # type: ignore[assignment]
    test_the_row_is_listed_and_a_descriptor_file_reproduces_it = None  # type: ignore[assignment]
    test_wasi_on_wasm64_is_refused_by_name = None  # type: ignore[assignment]
    test_the_c_route_and_raw_images_are_refused_by_name = None  # type: ignore[assignment]
    test_threads_thread_locals_and_assembly_are_refused_by_name = None  # type: ignore[assignment]
    test_run_is_refused_without_an_os = None  # type: ignore[assignment]

    def test_the_low_ir_route_is_the_one_taken(self) -> None:
        """`--اطبع_التحسين`: الدوال طالعة من التمثيل المنخفض فعلاً على الصف ده، مش راجعة كلها للطريق القديم."""
        assert self._tmp
        source = os.path.join(SUITES, "مخصص", "01_كائن_مخصص.عين")
        out = os.path.join(self._tmp.name, "منخفض.wasm")
        done = self.ain("ابني", source, "--مكتبة", LIBRARY, "--هدف", ROW, "-O1", "--اطبع_التحسين", "--ناتج", out)
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 0, err)
        line = [text for text in err.splitlines() if text.startswith("واسم ‎-O1: ")]
        self.assertEqual(len(line), 1, err)
        found = re.search(r"(\d+) دالة من المنخفض، و(\d+) من القديم", line[0])
        self.assertIsNotNone(found, line[0])
        self.assertGreater(int(found.group(1)), 20, line[0])
        self.assertEqual(int(found.group(2)), 0, line[0])


if __name__ == "__main__":
    unittest.main()
