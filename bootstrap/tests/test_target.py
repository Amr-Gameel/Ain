"""M11 — the target is one value (``مترجم/خطة-الهدف.md``).

W-2, the driver:

* ``عين أهداف`` lists the built-in rows.
* Every shipped ``مترجم/أهداف/*.هدف`` file builds the **same bytes** as the
  built-in name it describes.  A descriptor file is a set of facts; one that
  reproduces a row the compiler already knows is the proof the reader reads
  every fact the way the table states it.
* A ``.هدف`` file with an unknown key, a bad value or an unsupported combination
  is refused, by file and line.
* ``شغّل``/``اختبر`` carry ``--هدف`` into the build (they used to drop it) and
  refuse a target this host cannot run, instead of building it and failing to
  start it.
"""

from __future__ import annotations

import hashlib
import os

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

from test_programs import can_run, can_run_pe  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY0 = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TARGETS = os.path.join(PROJECT, "مترجم", "أهداف")
HELLO = os.path.join(PROJECT, "examples", "أهلا.عين")
FREESTANDING = os.path.join(PROJECT, "مترجم", "اختبارات", "بدون_نظام", "01_نواة_بتنام.عين")
BUILD_TIMEOUT = 600.0

BUILT_IN = ["arm64", "x64", "لينكس-arm64", "لينكس-x64", "ماك-arm64", "سي", "سي-لينكس-arm64", "سي-لينكس-x64",
            "سي-ماك-arm64", "واسم٣٢", "عويس-arm64", "عويس-x64", "واسم٦٤"]


#: طريق سي لماك (خطة-ماك.md): من غير `-nostdlib` — `libSystem` هي العقد هناك. والمكدس ٦٤ ميجا زي
#: `STACK_COMMIT` على ويندوز، لإن المترجم بيتعمّق.
CLANG_MAC = ["-O1", "-w", "-fno-sanitize=undefined", "-Wl,-stack_size,0x4000000"]

_SHARED: "dict[str, object]" = {}


class _Compiler(unittest.TestCase):
    """المترجم بيتبني مرة واحدة بالمرحلة صفر للملف كله."""

    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        if "exe" not in _SHARED:
            tmp = tempfile.TemporaryDirectory(prefix="ain-target-", ignore_cleanup_errors=True)
            exe = os.path.join(tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
            _SHARED["tmp"] = tmp
            _SHARED["exe"] = exe
        cls._tmp = _SHARED["tmp"]  # type: ignore[assignment]
        cls._exe = _SHARED["exe"]  # type: ignore[assignment]

    def ain(self, *args: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run([self._exe, *args], capture_output=True, timeout=BUILD_TIMEOUT)

    def build_bytes(self, source: str, library: str, *flags: str) -> bytes:
        assert self._tmp
        # اسم واحد لكل بناء: دليل التصدير في PE بيكتب اسم الملف الناتج، فاسمين
        # مختلفين بيطلّعوا صورتين مختلفتين لبرنامج فيه «@تصدير».
        out = os.path.join(self._tmp.name, "صورة")
        done = self.ain("ابني", source, "--مكتبة", library, "--ناتج", out, *flags)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        with open(out, "rb") as handle:
            data = handle.read()
        os.remove(out)
        return data


class TargetsVerb(_Compiler):
    def test_lists_every_built_in_row(self) -> None:
        done = self.ain("أهداف")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        text = done.stdout.decode("utf-8")
        for name in BUILT_IN:
            self.assertIn("  " + name + " ", text)


    def test_lists_the_shipped_boards(self) -> None:
        """Every descriptor in ``مترجم/أهداف/`` that has a ``فلاش`` is a board, and ``عين أهداف`` names it.

        The expected set is read from the files themselves, so a new board cannot ship without appearing
        here; processor descriptors that boards only inherit from (``cortex-m3``) are not boards, and a
        compiler that cannot find the directory prints no section at all.
        """
        boards, others = {}, []
        for name in sorted(os.listdir(TARGETS)):
            if not name.endswith(".هدف"):
                continue
            with open(os.path.join(TARGETS, name), encoding="utf-8") as handle:
                keys = dict((line.split("=", 1)[0].strip(), line.split("=", 1)[1].strip().strip('"'))
                            for line in handle if "=" in line and not line.lstrip().startswith("#"))
            if "فلاش" in keys:
                boards[name[:-len(".هدف")]] = keys
            else:
                others.append(name[:-len(".هدف")])
        self.assertIn("lm3s6965evb", boards)
        done = self.ain("أهداف", "--مكتبة", LIBRARY)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        text = done.stdout.decode("utf-8")
        self.assertIn("\nاللوحات المشحونة — «--لوحة <اسم>»", text)
        section = text.split("اللوحات المشحونة", 1)[1].splitlines()[1:]
        self.assertEqual([line.split()[0] for line in section if line.strip()], sorted(boards))
        for line in section:
            if not line.strip():
                continue
            keys = boards[line.split()[0]]
            self.assertTrue(line.startswith("  "), line)
            self.assertIn(" " + keys["فلاش"] + " ", line)
            self.assertIn(" " + keys["رام"] + " ", line + " ")
            self.assertTrue(line.rstrip().endswith(keys["جهاز_الخرج"]), line)
        for name in others:
            self.assertNotIn(name, [line.split()[0] for line in section if line.strip()])
        # من غير مكتبة جنب المترجم ولا «--مكتبة»: مفيش مجلد أهداف، فمفيش قسم.
        bare = subprocess.run([self._exe, "أهداف"], capture_output=True, timeout=BUILD_TIMEOUT,
                              env={k: v for k, v in os.environ.items() if k != "عين_مكتبة"})
        self.assertNotIn("اللوحات المشحونة", bare.stdout.decode("utf-8"))

    def test_lists_the_package_targets(self) -> None:
        assert self._tmp
        package = os.path.join(self._tmp.name, "حزمة_أهداف")
        os.makedirs(package, exist_ok=True)
        with open(os.path.join(package, "عين.حزمة"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write('اسم = "تجربة"\nأهداف = "arm64 لينكس-x64 مخصوص.هدف"\n')
        with open(os.path.join(package, "مخصوص.هدف"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write('الاسم = "مخصوص"\nالآلة = س٦٤\nالنظام = من_غير_نظام\nالخلفية = أصلية\nالصيغة = خام\n')
        source = os.path.join(package, "ابدأ.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("دالة ابدأ() { }\n")
        done = self.ain("أهداف", source)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        text = done.stdout.decode("utf-8")
        package_part = text.split("أهداف الحزمة", 1)[1]
        self.assertIn("  arm64 ", package_part)
        self.assertIn("  لينكس-x64 ", package_part)
        self.assertRegex(package_part, r"  مخصوص +س٦٤ +من_غير_نظام +أصلية +خام")

    def test_an_unknown_package_target_fails(self) -> None:
        assert self._tmp
        package = os.path.join(self._tmp.name, "حزمة_غلط")
        os.makedirs(package, exist_ok=True)
        with open(os.path.join(package, "عين.حزمة"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write('أهداف = "arm64 طير"\n')
        source = os.path.join(package, "ابدأ.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("دالة ابدأ() { }\n")
        done = self.ain("أهداف", source)
        self.assertEqual(done.returncode, 1)
        self.assertIn("«طير» في «أهداف» مش هدف معروف", done.stderr.decode("utf-8", "replace"))


class DescriptorFiles(_Compiler):
    def test_every_shipped_file_reproduces_its_row(self) -> None:
        shipped = sorted(n for n in os.listdir(TARGETS) if n.endswith(".هدف"))
        self.assertGreaterEqual(len(shipped), len(BUILT_IN) + 1)
        for name in shipped:
            stem = name[: -len(".هدف")]
            path = os.path.join(TARGETS, name)
            with self.subTest(stem):
                if stem.startswith("من_غير_نظام-"):
                    machine = stem.split("-", 1)[1]
                    by_file = self.build_bytes(FREESTANDING, LIBRARY, "--هدف", path)
                    by_name = self.build_bytes(FREESTANDING, LIBRARY, "--هدف", machine, "--من_غير_نظام")
                else:
                    with open(path, encoding="utf-8") as handle:
                        text = handle.read()
                    # واصفات المعالجات واللوحات (M13) مش صفوف مدمجة: `test_board_qemu` بيبنيها.
                    if "المعالج =" in text or "أصل =" in text:
                        continue
                    self.assertIn(stem, BUILT_IN)
                    by_file = self.build_bytes(HELLO, LIBRARY0, "--هدف", path)
                    by_name = self.build_bytes(HELLO, LIBRARY0, "--هدف", stem)
                self.assertEqual(hashlib.sha256(by_file).hexdigest(), hashlib.sha256(by_name).hexdigest())

    def _refused(self, text: str, expected: str) -> None:
        assert self._tmp
        path = os.path.join(self._tmp.name, "غلط.هدف")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        done = self.ain("ابني", HELLO, "--مكتبة", LIBRARY0, "--هدف", path)
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 2, err)
        self.assertIn(expected, err)

    def test_unknown_key(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظم = ويندوز\n", "غلط.هدف:2: مفتاح مش معروف: «النظم»")

    def test_duplicate_key(self) -> None:
        self._refused("الآلة = أرم٦٤\nالآلة = س٦٤\n", "غلط.هدف:2: المفتاح ده متكرر: «الآلة»")

    def test_bad_value(self) -> None:
        self._refused("الآلة = arm64\n", "«الآلة» واحدة من «أرم٦٤ س٦٤ أرم٣٢ ريسك٣٢ واسم٣٢ ريسك٦٤»، مش: «arm64»")

    def test_missing_key(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظام = ويندوز\nالخلفية = أصلية\n", "ناقص المفتاح: «الصيغة»")

    def test_unsupported_combination(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظام = لينكس\nالخلفية = أصلية\nالصيغة = خام\n", "لينكس صيغته «إلف»")

    def test_capability_contradicting_the_system(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظام = من_غير_نظام\nالخلفية = أصلية\nالصيغة = خام\nفيه_نظام = صح\n",
                      "«فيه_نظام» لازم يطابق «النظام»")

    # ── W-3 (خطة-الخيوط.md §١٫٢): طريقة الذرّيات ──

    def test_interrupts_method_needs_one_core(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظام = ويندوز\nالخلفية = أصلية\nالصيغة = بي_إي\nذرّيات = مقاطعات\n",
                      "«ذرّيات = مقاطعات» محتاجة «الأنوية = 1»")

    def test_hardware_method_needs_an_atomic_width(self) -> None:
        self._refused("الآلة = أرم٦٤\nالنظام = ويندوز\nالخلفية = أصلية\nالصيغة = بي_إي\n"
                      "أكبر_ذرّية = 0\nذرّيات = عتاد\n", "«ذرّيات = عتاد» محتاجة «أكبر_ذرّية» أكبر من صفر")

    def test_bad_atomics_values(self) -> None:
        self._refused("الآلة = أرم٦٤\nذرّيات = سريعة\n", "«ذرّيات» واحدة من «عتاد مقاطعات قفل_عتاد»، مش: «سريعة»")
        self._refused("الآلة = أرم٦٤\nأكبر_ذرّية = 3\n", "«أكبر_ذرّية» واحد من «0 1 2 4 8»، مش: «3»")

    def test_the_atomics_flag_is_checked_against_the_target(self) -> None:
        done = self.ain("ابني", HELLO, "--مكتبة", LIBRARY0, "--هدف", "arm64", "--ذرّيات", "مقاطعات")
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("خطأ: «ذرّيات = مقاطعات» محتاجة «الأنوية = 1»", err)
        self.assertIn("(الهدف arm64)", err)
        done = self.ain("ابني", HELLO, "--مكتبة", LIBRARY0, "--هدف", "arm64", "--ذرّيات", "ريشة")
        self.assertEqual(done.returncode, 2)
        self.assertIn("«--ذرّيات» واحدة من «عتاد مقاطعات قفل_عتاد»، مش: «ريشة»",
                      done.stderr.decode("utf-8", "replace"))

    def test_the_package_manifest_sets_the_method(self) -> None:
        assert self._tmp
        root = os.path.join(self._tmp.name, "حزمة_ذرّيات")
        os.makedirs(root, exist_ok=True)
        with open(os.path.join(root, "عين.حزمة"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write('اسم = "تجربة"\nذرّيات = "مقاطعات"\n')
        entry = os.path.join(root, "ابدأ.عين")
        with open(entry, "w", encoding="utf-8", newline="\n") as handle:
            handle.write('دالة ابدأ() { اطبع("أهلا") }\n')
        done = self.ain("ابني", entry, "--مكتبة", LIBRARY, "--ناتج", os.path.join(root, "o.exe"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("«ذرّيات = مقاطعات» محتاجة «الأنوية = 1»", err)
        # والخيار فوق الحزمة.
        done = self.ain("ابني", entry, "--مكتبة", LIBRARY, "--ذرّيات", "عتاد", "--ناتج", os.path.join(root, "o.exe"))
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))

    def _atomic_program(self) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, "ذرّي.عين")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("دالة ابدأ() {\n    حط س: ط٦٤ = ٠\n    حط ص: ط٣٢ = ٠\n    على مسؤوليتي {\n"
                         "        خلي م = &س زي *ط٦٤\n        خلي مص = &ص زي *ط٣٢\n"
                         "        _ = @ذرّي_زوّد(مص، ١، متتابع)\n        _ = @ذرّي_زوّد(م، ١، متتابع)\n"
                         "    }\n    اطبع(\"{س} {ص}\")\n}\n")
        return path

    def _descriptor(self, name: str, extra: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name + ".هدف")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("الآلة = أرم٦٤\nالنظام = ويندوز\nالخلفية = أصلية\nالصيغة = بي_إي\n" + extra)
        return path

    def test_a5_the_cell_fits_the_widest_atomic(self) -> None:
        assert self._tmp
        narrow = self._descriptor("ضيق", "أكبر_ذرّية = 4\n")
        done = self.ain("ابني", self._atomic_program(), "--مكتبة", LIBRARY, "--هدف", narrow,
                        "--ناتج", os.path.join(self._tmp.name, "ضيق.exe"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        errors = [ln for ln in err.splitlines() if ": خطأ: " in ln]
        self.assertEqual(len(errors), 1, err)   # الـط٣٢ عدّت، والـط٦٤ لأ
        self.assertIn(":8:13: خطأ: «ذرّي_زوّد» مش متاحة على الهدف ده (ضيق): الخلية أعرض من «أكبر_ذرّية»", errors[0])

    def test_methods_without_lowering_refuse_by_name(self) -> None:
        assert self._tmp
        one = self._descriptor("نواة_واحدة", "الأنوية = 1\nذرّيات = مقاطعات\n")
        done = self.ain("ابني", self._atomic_program(), "--مكتبة", LIBRARY, "--هدف", one,
                        "--ناتج", os.path.join(self._tmp.name, "واحدة.exe"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        # الطريقة اتعملت على الصفوف الأصلية ٣٢ بت (test_atomics_irq)، وغيرها بيرفضها بالاسم.
        self.assertIn("الذرّيات بطريقة «مقاطعات» متعملة على «أرم٣٢» و«ريسك٣٢» الأصليين بس", err)
        # ومن غير ذرّيات، نفس الوصف بيبني عادي.
        done = self.ain("ابني", HELLO, "--مكتبة", LIBRARY, "--هدف", one, "--ناتج", os.path.join(self._tmp.name, "و.exe"))
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))

    def test_the_c_header_names_the_method(self) -> None:
        assert self._tmp
        out = os.path.join(self._tmp.name, "طريقة.c")
        done = self.ain("ابني", HELLO, "--مكتبة", LIBRARY, "--هدف", "سي", "--ناتج", out)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(out, encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines()[1], "/* ذرّيات: عتاد */")

    def test_not_a_name_nor_a_file(self) -> None:
        done = self.ain("ابني", HELLO, "--هدف", "طير")
        self.assertEqual(done.returncode, 2)
        self.assertIn("«--هدف» عايز اسم هدف", done.stderr.decode("utf-8", "replace"))


class RunCarriesTheTarget(_Compiler):
    def test_run_refuses_a_linux_target_on_windows(self) -> None:
        done = self.ain("شغّل", HELLO, "--مكتبة", LIBRARY0, "--هدف", "لينكس-x64")
        self.assertEqual(done.returncode, 1)
        self.assertIn("الهدف «لينكس-x64» ما بيتشغّلش هنا", done.stderr.decode("utf-8", "replace"))

    def test_test_refuses_the_c_backend(self) -> None:
        suite = os.path.join(PROJECT, "مترجم", "اختبارات", "اختبر", "01_كلهم_تمام.عين")
        done = self.ain("اختبر", suite, "--هدف", "سي")
        self.assertEqual(done.returncode, 1)
        self.assertIn("خلفية سي بتكتب كود مش برنامج", done.stderr.decode("utf-8", "replace"))

    def test_run_builds_for_x64_when_asked(self) -> None:
        # كان «شغّل» بيسقّط «--هدف» ويبني arm64 في سكات. البرنامج بيطبع نفس السطر،
        # فالدليل إن الهدف وصل هو رفض «لينكس-x64» فوق — وهنا إن x64 بيتبني ويشتغل.
        if not can_run_pe():
            self.skipTest("صورة x64 لويندوز — بتشتغل على ويندوز بس")
        done = self.ain("شغّل", HELLO, "--مكتبة", LIBRARY0, "--هدف", "x64")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertEqual(done.stdout.decode("utf-8").strip(), "أهلا يا دنيا")


# ─────────────────────────── W-3 وW-4: البرامج المرجعية ───────────────────────────
#
# كل ملف في ``مترجم/اختبارات/هدف/`` بيقول هو إيه بعلامات:
#
#   // يطلع[<هدف>]: سطر       — السطر ده في خرج البناء لـ<هدف>، بالترتيب
#   // يطلع[*]: سطر           — في خرج كل هدف
#   // غلط[<هدف>|*]: نص       — البناء لـ<هدف> لازم يقع والرسالة فيها النص
#   // أهداف: arm64 x64 …     — الأهداف اللي الملف بيتبني لها (الافتراضي الأربعة الأصلية)
#
# الأصلي على ويندوز بيشتغل هنا (x64 بالمحاكاة)، ولينكس arm64 تحت WSL، ولينكس x64 على
# ``ainbox`` بـssh بمفتاح ومن غير pty. أهداف سي بتتبني وبس: الكود المطلّع مالوش مترجم
# C هنا بيحكم عليه، ومسخّر ``test_c_corpus`` هو اللي بيحكم على طريق سي.

import re  # noqa: E402

from test_elf_smoke import wsl, wsl_available, wsl_path  # noqa: E402
from test_linux_corpus import X64_HOST, shell_quote, ssh_available  # noqa: E402

GOLDENS = os.path.join(PROJECT, "مترجم", "اختبارات", "هدف")
DEFAULT_TARGETS = ["arm64", "x64", "لينكس-arm64", "لينكس-x64"]
MARK = re.compile(r"^// (يطلع|غلط|يبني)\[([^\]]+)\]:? ?(.*)$")
TARGETS_LINE = re.compile(r"^// أهداف: (.+)$")


def read_golden(path: str) -> "tuple[list[str], list[tuple[str, str, str]]]":
    targets: "list[str]" = []
    marks: "list[tuple[str, str, str]]" = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.rstrip("\r\n")
            m = MARK.match(line)
            if m:
                marks.append((m.group(1), m.group(2), m.group(3)))
                continue
            t = TARGETS_LINE.match(line)
            if t:
                targets = t.group(1).split()
    if not targets:
        named = [tag for _, tag, _ in marks if tag != "*"]
        targets = list(dict.fromkeys(named)) or list(DEFAULT_TARGETS)
    return targets, marks


class TargetGoldens(_Compiler):
    #: مجلد المرجعيات؛ ``test_atomics.py`` بيورث الفئة على مجلد «ذرّيات».
    GOLDENS_DIR = GOLDENS
    _wsl: "bool | None" = None
    _ssh: "bool | None" = None

    def _run_linux_arm64(self, image: str) -> "tuple[int, str] | None":
        if TargetGoldens._wsl is None:
            TargetGoldens._wsl = wsl_available()
        if not TargetGoldens._wsl:
            return None
        done = wsl("d=$(mktemp -d) && cp '%s' \"$d/h\" && chmod +x \"$d/h\" && \"$d/h\"; rc=$?; rm -rf \"$d\"; exit $rc"
                   % wsl_path(image))
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def _run_linux_x64(self, image: str) -> "tuple[int, str] | None":
        if TargetGoldens._ssh is None:
            TargetGoldens._ssh = ssh_available(X64_HOST)
        if not TargetGoldens._ssh:
            return None
        with open(image, "rb") as handle:
            data = handle.read()
        ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", X64_HOST]
        up = subprocess.run(ssh + ['d=$(mktemp -d) && cat > "$d/h" && chmod +x "$d/h" && echo "$d"'],
                            input=data, capture_output=True, timeout=120)
        self.assertEqual(up.returncode, 0, up.stderr.decode("utf-8", "replace"))
        where = up.stdout.decode("utf-8").strip()
        done = subprocess.run(ssh + ["cd %s && ./h; rc=$?; cd / && rm -rf %s; exit $rc"
                                     % (shell_quote(where), shell_quote(where))],
                              capture_output=True, timeout=120)
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def _run_c_windows(self, source: str) -> "tuple[int, str] | None":
        """سي لويندوز arm64 بـclang بنفس عقد ``test_c_corpus``، ولو مفيش clang ما بيتحكمش."""
        import shutil
        from test_c_corpus import STACK_COMMIT
        clang = shutil.which("clang")
        if not clang:
            return None
        exe = source + ".exe"
        done = subprocess.run([clang, "--target=aarch64-pc-windows-msvc", "-nostdlib", "-fno-sanitize=undefined",
                               "-mno-stack-arg-probe", "-fuse-ld=lld", "-Wl,/entry:ain_entry",
                               "-Wl,/subsystem:console", "-Xlinker", STACK_COMMIT, source, "-lkernel32",
                               "-o", exe], capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        ran = subprocess.run([exe], capture_output=True, timeout=60)
        os.remove(exe)
        return ran.returncode, ran.stdout.decode("utf-8", "replace")

    def _run_c_linux(self, source: str, target: str) -> "tuple[int, str] | None":
        import shutil
        from test_linux_selfhost import CLANG_LINUX
        clang = shutil.which("clang")
        # `-fuse-ld=lld` (CLANG_LINUX): ماك من غير LLVM كامل مفيهوش `ld.lld`.
        if not clang or not shutil.which("ld.lld"):
            return None
        triple = "aarch64-linux-gnu" if target.endswith("arm64") else "x86_64-linux-gnu"
        image = source + ".elf"
        done = subprocess.run([clang, "--target=" + triple, *CLANG_LINUX, source, "-o", image],
                              capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        try:
            if target.endswith("arm64"):
                return self._run_linux_arm64(image)
            return self._run_linux_x64(image)
        finally:
            os.remove(image)

    def _run_c_mac(self, source: str) -> "tuple[int, str] | None":
        """سي لماك arm64 بـclang الجهاز، وبعدين تشغيل أصلي. «مفيش» لو مش على ماك أو مفيش clang."""
        import shutil
        clang = shutil.which("clang")
        if sys.platform != "darwin" or not clang:
            return None
        exe = source + ".mac"
        done = subprocess.run([clang, *CLANG_MAC, source, "-o", exe], capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
        ran = subprocess.run([exe], capture_output=True, timeout=60)
        os.remove(exe)
        return ran.returncode, ran.stdout.decode("utf-8", "replace")

    def test_every_golden_on_every_target(self) -> None:
        assert self._tmp
        # الملف مرجعي لوحده؛ والمجلد اللي فيه «main.عين» حزمة مرجعية (سطح وبدايله، W-7).
        root = self.GOLDENS_DIR
        files = sorted(n for n in os.listdir(root)
                       if n.endswith(".عين") or os.path.isfile(os.path.join(root, n, "main.عين")))
        self.assertGreater(len(files), 0)
        for name in files:
            path = os.path.join(root, name)
            if os.path.isdir(path):
                path = os.path.join(path, "main.عين")
            targets, marks = read_golden(path)
            self.assertTrue(marks, "%s: مفيش علامات «يطلع» ولا «غلط»" % name)
            for target in targets:
                with self.subTest(name, target=target):
                    # اسم لكل تشغيلة: ويندوز ممكن يفضل ماسك الصورة اللي لسه اشتغلت.
                    out = os.path.join(self._tmp.name, "برنامج_%s" % hashlib.sha1(
                        (name + target).encode("utf-8")).hexdigest()[:10])
                    if target in ("arm64", "x64"):
                        out += ".exe"
                    elif target.startswith("سي"):
                        out += ".c"
                    elif target == "واسم٣٢":
                        out += ".wasm"
                    for leftover in (out,):
                        if os.path.exists(leftover):
                            os.remove(leftover)
                    # الهدف اسم صف مدمج، أو اسم ملف مشحون في «مترجم/أهداف/» (زي
                    # «من_غير_نظام-arm64»، اللي مالوش اسم مدمج).
                    spelled = target
                    shipped = os.path.join(TARGETS, target + ".هدف")
                    if target not in BUILT_IN and os.path.isfile(shipped):
                        spelled = shipped
                    done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", spelled, "--ناتج", out)
                    err = done.stderr.decode("utf-8", "replace")
                    errors = [text for kind, tag, text in marks if kind == "غلط" and tag in ("*", target)]
                    if errors:
                        self.assertNotEqual(done.returncode, 0, "كان لازم يقع:\n" + err)
                        for text in errors:
                            self.assertIn(text, err)
                        continue
                    self.assertEqual(done.returncode, 0, err[:3000])
                    expected = [text for kind, tag, text in marks if kind == "يطلع" and tag in ("*", target)]
                    if target == "سي":
                        if not can_run_pe():
                            continue
                        got = self._run_c_windows(out)
                        if got is None:
                            continue
                        self.assertEqual(got[0], 0, got[1])
                        self.assertEqual(got[1].replace("\r\n", "\n").splitlines(), expected)
                        continue
                    if target in ("سي-لينكس-arm64", "سي-لينكس-x64") and any(
                            tag == target for kind, tag, _ in marks if kind == "يطلع"):
                        # طريق سي للينكس: clang بنفس عقد ``test_linux_selfhost`` وبعدين نفس مكان
                        # التشغيل بتاع الأصلي — بس للمرجعية اللي بتسمّي الصف ده صريح.
                        got = self._run_c_linux(out, target)
                        if got is None:
                            self.skipTest("مفيش مكان يشغّل %s" % target)
                        self.assertEqual(got[0], 0, got[1])
                        self.assertEqual(got[1].replace("\r\n", "\n").splitlines(), expected)
                        continue
                    if target == "سي-ماك-arm64" and any(tag == target for kind, tag, _ in marks if kind == "يطلع"):
                        # طريق سي لماك (خطة-ماك.md): clang بتاع الجهاز بيربط بـ`libSystem` ويشغّل أصلي.
                        # على أي جهاز تاني البناء بس هو اللي بيتحكم (زي صفوف لينكس من غير WSL).
                        got = self._run_c_mac(out)
                        if got is None:
                            self.skipTest("مش على ماك")
                        self.assertEqual(got[0], 0, got[1])
                        self.assertEqual(got[1].replace("\r\n", "\n").splitlines(), expected)
                        continue
                    if target == "سي-واسم٣٢" and any(tag == target for kind, tag, _ in marks if kind == "يطلع"):
                        # M13: wasm32 من طريق سي تحت node، بنفس كعب `test_c32_corpus`.
                        import shutil
                        if not shutil.which("clang") or not shutil.which("node") or not shutil.which("wasm-ld"):
                            self.skipTest("مفيش clang أو node أو wasm-ld (clang بتاع آبل مالوش رابط wasm)")
                        wasm = out + ".wasm"
                        built = subprocess.run(["clang", "--target=wasm32", "-nostdlib", "-O1", "-w", "-x", "c", out,
                                                "-Wl,--no-entry", "-Wl,--export=ain_entry", "-Wl,--allow-undefined",
                                                "-o", wasm], capture_output=True, timeout=300)
                        self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[:2000])
                        ran = subprocess.run(["node", os.path.join(HERE, "c32", "wasm_host.mjs"), wasm],
                                             capture_output=True, timeout=60)
                        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))
                        self.assertEqual(ran.stdout.decode("utf-8", "replace").replace("\r\n", "\n").splitlines(), expected)
                        continue
                    if target == "واسم٣٢":
                        # M14: الوحدة من الخلفية الأصلية أمر WASI تحت node (`c32/wasi_host.mjs`).
                        import shutil
                        if not shutil.which("node"):
                            self.skipTest("مفيش node")
                        ran = subprocess.run(["node", os.path.join(HERE, "c32", "wasi_host.mjs"), out],
                                             capture_output=True, timeout=60)
                        self.assertEqual(ran.returncode, 0, ran.stderr.decode("utf-8", "replace"))
                        self.assertEqual(ran.stdout.decode("utf-8", "replace").replace("\r\n", "\n").splitlines(), expected)
                        continue
                    if target.startswith("سي"):
                        continue
                    if target.startswith("من_غير_نظام"):
                        # مفيش نظام يشغّله؛ الحَكَم إن الصورة اتبنت ومن غير ولا استيراد.
                        import pe_inspect
                        with open(out, "rb") as handle:
                            image = pe_inspect.parse_pe(handle.read())
                        self.assertEqual([d.dll for d in image.imports], [])
                        continue
                    if target == "ماك-arm64":
                        # Mach-O أصلية (خطة-ماك.md، م-٣): بتشتغل على ماك arm64 بس.
                        if sys.platform != "darwin":
                            self.skipTest("مش على ماك")
                        ran = subprocess.run([out], capture_output=True, timeout=60)
                        got_mac = (ran.returncode, ran.stdout.decode("utf-8", "replace"))
                        self.assertEqual(got_mac[0], 0, got_mac[1])
                        self.assertEqual(got_mac[1].splitlines(), expected)
                        continue
                    if target in ("arm64", "x64"):
                        if not can_run_pe():
                            continue          # صورة ويندوز: البناء اتحكم عليه، والتشغيل على ويندوز بس
                        ran = subprocess.run([out], capture_output=True, timeout=60)
                        got: "tuple[int, str] | None" = (ran.returncode, ran.stdout.decode("utf-8", "replace"))
                    elif target == "لينكس-arm64":
                        got = self._run_linux_arm64(out)
                    else:
                        got = self._run_linux_x64(out)
                    if got is None:
                        self.skipTest("مفيش مكان يشغّل %s" % target)
                    self.assertEqual(got[0], 0, got[1])
                    self.assertEqual(got[1].replace("\r\n", "\n").splitlines(), expected)


class ThreadLocalDirectory(_Compiler):
    """W-4c: صورة ويندوز فيها «@محلي_للخيط» عندها الدليل ٩ (`IMAGE_TLS_DIRECTORY64`) بعناوين مطلقة
    عليها تموضعات، ومن غيرها الدليل فاضي."""

    SOURCE = ("@محلي_للخيط\nحط أ: ص٦٤ = ٥\n@محلي_للخيط\nحط ب: ط٨ = ١\n"
              "دالة ابدأ() {\n    على مسؤوليتي { اطبع(\"{أ} {ب}\") }\n}\n")

    def test_the_directory_describes_the_template(self) -> None:
        import struct
        import pe_inspect
        assert self._tmp
        entry = os.path.join(self._tmp.name, "محلي.عين")
        with open(entry, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(self.SOURCE)
        for target in ("arm64", "x64"):
            with self.subTest(target):
                data = self.build_bytes(entry, LIBRARY, "--هدف", target)
                image = pe_inspect.parse_pe(data)
                rva, size = image.optional.directory(9)
                self.assertEqual(size, 40)
                raw = image.read(rva, 40)
                assert raw is not None
                start, end, index, callbacks, zero_fill, flags = struct.unpack("<QQQQII", raw)
                base = image.optional.image_base
                self.assertEqual(end - start, 9)           # ص٦٤ وبعده ط٨
                self.assertEqual(image.read(start - base, 9), bytes([5, 0, 0, 0, 0, 0, 0, 0, 1]))
                data_section = image.section_for_rva(index - base)
                assert data_section is not None
                self.assertEqual(data_section.name, ".data")
                self.assertEqual(image.read(callbacks - base, 8), bytes(8))
                self.assertEqual((zero_fill, flags), (0, 0))
                fixed = {e.rva for block in image.relocations for e in block.entries if e.type == 10}
                for field in range(4):
                    self.assertIn(rva + 8 * field, fixed)

    def test_linux_images_carry_pt_tls(self) -> None:
        """`readelf -l` بيوري `PT_TLS` بحجم القالب ومحاذاة ١٦ — والترويسات بتتقري هنا بالإيد."""
        import struct
        assert self._tmp
        entry = os.path.join(self._tmp.name, "محلي_لينكس.عين")
        with open(entry, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(self.SOURCE)
        for target in ("لينكس-arm64", "لينكس-x64"):
            with self.subTest(target):
                data = self.build_bytes(entry, LIBRARY, "--هدف", target)
                phoff = struct.unpack_from("<Q", data, 0x20)[0]
                phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
                segments = [struct.unpack_from("<IIQQQQQQ", data, phoff + i * phentsize) for i in range(phnum)]
                tls = [seg for seg in segments if seg[0] == 7]
                self.assertEqual(len(tls), 1, segments)
                _, flags, offset, vaddr, _, filesz, memsz, align = tls[0]
                self.assertEqual((flags, filesz, memsz, align), (4, 9, 9, 16))
                self.assertEqual(data[offset:offset + 9], bytes([5, 0, 0, 0, 0, 0, 0, 0, 1]))
                plain = self.build_bytes(HELLO, LIBRARY, "--هدف", target)
                phoff = struct.unpack_from("<Q", plain, 0x20)[0]
                phentsize, phnum = struct.unpack_from("<HH", plain, 0x36)
                self.assertNotIn(7, [struct.unpack_from("<I", plain, phoff + i * phentsize)[0] for i in range(phnum)])

    def test_no_thread_locals_no_directory(self) -> None:
        import pe_inspect
        data = self.build_bytes(HELLO, LIBRARY, "--هدف", "arm64")
        self.assertEqual(pe_inspect.parse_pe(data).optional.directory(9), (0, 0))


class TargetBranchLowering(_Compiler):
    """E-3: الفرع المش مختار ما بيوصلش التمثيل — مفيش «لو» ولا نداء ويندوز في بناء لينكس."""

    def _ir(self, target: str) -> str:
        path = os.path.join(GOLDENS, "05_نداء_ويندوز_من_فرع_مش_متاخد.عين")
        done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", target, "--اطبع_التمثيل")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return done.stdout.decode("utf-8")

    def test_linux_ir_has_one_arm(self) -> None:
        text = self._ir("لينكس-arm64")
        self.assertNotIn("(لو", text)
        self.assertNotIn("(نداء #", text)
        self.assertIn("(نداء_مدمج", text)

    def test_windows_ir_keeps_the_windows_arm_only(self) -> None:
        text = self._ir("arm64")
        self.assertIn("(نداء #", text)
        # «لو ر ≠ ٠» اللي جوه الذراع بتفضل؛ «لو» الهدف نفسها مش موجودة: ذراع
        # «والا» (طباعة «لينكس») مش في التمثيل.
        self.assertEqual(text.count("(نداء_مدمج"), 2)  # عالي ومتوسط، طباعة «ويندوز» بس


class LibraryContract(_Compiler):
    """`مكتبة/هدف.عين` والمترجم لازم يتفقوا، والاختلاف بيقع عند التصريح في كل بناء."""

    def _library_with(self, old: str, new: str) -> str:
        import shutil
        assert self._tmp
        root = os.path.join(self._tmp.name, "مكتبة_متعدّلة")
        if os.path.isdir(root):
            shutil.rmtree(root)
        shutil.copytree(LIBRARY, root)
        target = os.path.join(root, "هدف.عين")
        with open(target, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn(old, text)
        with open(target, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text.replace(old, new, 1))
        return root

    def _fails(self, library: str, expected: str, *flags: str) -> None:
        # البرنامج ما بيستعملش «هدف» خالص: التصريح الغلط لازم يقع برضه.
        done = self.ain("ابني", HELLO, "--مكتبة", library, "--ناتج", os.path.join(self._tmp.name, "x.exe"), *flags)
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn(expected, err)

    def test_a_missing_variant_fails_at_the_declaration(self) -> None:
        library = self._library_with("يا أرم٦٤ ", "")
        self._fails(library, "مفيهوش احتمال «أرم٦٤»")

    def test_a_wrong_type_fails(self) -> None:
        library = self._library_with("@مدمج عام ثابت فيه_نظام: منطقي", "@مدمج عام ثابت فيه_نظام: ص٣٢")
        self._fails(library, "ثابت الهدف «فيه_نظام»: نوعه لازم يبقى «منطقي»")

    def test_an_unknown_name_fails(self) -> None:
        library = self._library_with("@مدمج عام ثابت الأنوية: مقاس", "@مدمج عام ثابت الأنوية: مقاس\n@مدمج عام ثابت فيه_طيران: منطقي")
        self._fails(library, "ثابت الهدف «فيه_طيران»: المترجم ما يعرفش ثابت هدف بالاسم ده")

    def test_the_shipped_library_builds_every_target(self) -> None:
        for target in BUILT_IN:
            with self.subTest(target):
                done = self.ain("ابني", HELLO, "--مكتبة", LIBRARY, "--هدف", target,
                                "--ناتج", os.path.join(self._tmp.name, "ok"))
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])


# ─────────────────────────── W-5: الرفض بالإمكانية والوصول ───────────────────────────

SUITES = os.path.join(PROJECT, "مترجم", "اختبارات")


def asm_programs() -> "list[str]":
    """كل ملف في الحزم فيه «@تجميع(» في الكود نفسه (مش في تعليق)، بره حزمة «هدف»."""
    found = []
    for root, _, names in os.walk(SUITES):
        if os.path.basename(root) == "هدف":
            continue
        for name in sorted(names):
            if not name.endswith(".عين"):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8") as handle:
                code = [ln for ln in handle if not ln.lstrip().startswith("//")]
            if any("@تجميع(" in ln for ln in code):
                found.append(path)
    return sorted(found)


class TargetRefusals(_Compiler):
    """R-1/R-2: الرفض بالهدف وقت الفحص بشكل واحد، وساكت في الكود اللي محدش بيوصله."""

    def _write(self, name: str, text: str) -> str:
        assert self._tmp
        path = os.path.join(self._tmp.name, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_every_asm_program_refuses_at_check_time(self) -> None:
        """الـ٥٦ برنامج تجميع: اللي بيتبني على arm64 بيترفض على x64 وسي من المدقق، مش من الخلفية."""
        from target_refusal import refusal_reasons
        programs = asm_programs()
        self.assertGreaterEqual(len(programs), 50)
        built = 0
        for path in programs:
            out = os.path.join(self._tmp.name, "تجميع.exe")
            flags = ["--من_غير_نظام"] if os.path.basename(os.path.dirname(path)) == "بدون_نظام" else []
            if self.ain("ابني", path, "--مكتبة", LIBRARY, "--ناتج", out, *flags).returncode != 0:
                continue  # مرجعي لغلط عن قصد
            built += 1
            for target in ("x64", "سي"):
                with self.subTest(os.path.basename(path), target=target):
                    done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", target,
                                    "--ناتج", os.path.join(self._tmp.name, "تجميع.out"))
                    err = done.stderr.decode("utf-8", "replace")
                    self.assertNotEqual(done.returncode, 0, err[:1500])
                    self.assertIn("مش متاحة على الهدف ده (%s)" % target, err)
                    self.assertTrue(refusal_reasons(err, target + ":", target), err[:1500])
                    backend = [ln for ln in err.splitlines() if ln.startswith("خطأ: %s:" % target)]
                    self.assertEqual(backend, [], "الخلفية رفضت، والمدقق كان المفروض يرفض قبلها")
        self.assertGreater(built, 10)

    def test_check_summarises_refusals_in_dead_code(self) -> None:
        path = os.path.join(GOLDENS, "13_مش_مدعوم_مكنوسة.عين")
        done = self.ain("افحص", path, "--مكتبة", LIBRARY, "--هدف", "x64")
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 0, err)
        self.assertEqual(err.strip().splitlines(),
                         ["ملحوظة[unsupported-unreached]: 1 حتة مش متاحة على الهدف ده (x64) في كود محدش بيوصله"])
        built = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", "x64",
                         "--ناتج", os.path.join(self._tmp.name, "ميت.exe"))
        self.assertEqual(built.returncode, 0)
        self.assertEqual(built.stderr, b"")

    def test_the_library_alternatives_stay_silent(self) -> None:
        """بناء لينكس بيفحص أجسام «نظام.ويندوز» اللي محدش بيوصلها، ومفيش ملحوظة منها."""
        done = self.ain("افحص", HELLO, "--مكتبة", LIBRARY, "--هدف", "لينكس-x64")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stderr, b"")

    def test_a_naked_branch_must_be_a_target_branch(self) -> None:
        path = self._write("عارية_بشرط.عين", (
            "@بدون_مقدمة\n"
            "على مسؤوليتي دالة ع() {\n"
            "    لو صح { @تجميع(\"ret\") } والا { @تجميع(\"ret\") }\n"
            "}\n"
            "دالة ابدأ() { على مسؤوليتي { ع() } }\n"))
        done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--ناتج", os.path.join(self._tmp.name, "ع.exe"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("دالة «@بدون_مقدمة» فيها «لو»/«شوف» شرطها مش ثابت هدف", err)

    def test_no_os_refusals_name_the_target(self) -> None:
        cases = [("02_اطبع_ممنوعة.عين", "«اطبع» مش موجودة في البناء من غير نظام تحتك (من_غير_نظام-arm64)"),
                 ("19_بره_من_غير_نظام.عين", "ومفيش استيراد في البناء من غير نظام (من_غير_نظام-arm64)")]
        for name, expected in cases:
            with self.subTest(name):
                path = os.path.join(SUITES, "بدون_نظام", name)
                done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", "arm64", "--من_غير_نظام",
                                "--ناتج", os.path.join(self._tmp.name, "ن.exe"))
                self.assertEqual(done.returncode, 1)
                self.assertIn(expected, done.stderr.decode("utf-8", "replace"))

    def test_linux_refuses_an_import_at_check_time(self) -> None:
        path = self._write("استيراد_على_لينكس.عين", (
            "بره \"kernel32\" {\n"
            "    @اسم(\"GetCurrentProcessId\")\n"
            "    دالة رقم_العملية(): ط٣٢\n"
            "}\n"
            "دالة ابدأ() { _ = على مسؤوليتي { رقم_العملية() } }\n"))
        # لينكس الأصلية بتستورد من W-9؛ طريق سي على لينكس لسه صورة ثابتة.
        done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", "سي-لينكس-x64",
                        "--ناتج", os.path.join(self._tmp.name, "لينكس.c"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("«رقم_العملية» جاية من «kernel32»، ومفيش استيراد في الصورة الثابتة (سي-لينكس-x64)", err)
        self.assertNotIn("لينكس:", err)
        # من غير أغلاط أنواع ورا الرفض: «بره» بتتسجّل برضه.
        self.assertEqual(err.count("خطأ"), 1, err)


class Surfaces(_Compiler):
    """W-7: السطح والبدايل (M-1..M-7) — اللي مش باين في المراجع."""

    def _package(self, name: str, files: "dict[str, str]") -> str:
        assert self._tmp
        root = os.path.join(self._tmp.name, name)
        os.makedirs(root, exist_ok=True)
        with open(os.path.join(root, "عين.حزمة"), "w", encoding="utf-8") as handle:
            handle.write('اسم = "%s"\n' % name)
        for stem, text in files.items():
            with open(os.path.join(root, stem + ".عين"), "w", encoding="utf-8") as handle:
                handle.write(text)
        return os.path.join(root, "main.عين")

    def _build(self, main: str, target: str = "arm64") -> "tuple[int, str]":
        done = self.ain("ابني", main, "--مكتبة", LIBRARY, "--هدف", target,
                        "--ناتج", os.path.join(os.path.dirname(main), "out"))
        return done.returncode, done.stderr.decode("utf-8", "replace")

    def test_a_constant_without_a_value_outside_a_surface_fails(self) -> None:
        main = self._package("ثابت_من_غير_قيمة", {
            "main": 'هات تانية\nدالة ابدأ() { اطبع("{تانية.رقم}") }\n',
            "تانية": "عام ثابت رقم: ص٣٢\n"})
        rc, err = self._build(main)
        self.assertEqual(rc, 1, err)
        self.assertIn("الثابت «رقم» من غير قيمة", err)

    def test_the_surface_line_does_not_import_names(self) -> None:
        """M-1: «@على(…) هات بديل» ربط مش استعمال — اسم البديل مش في نطاق السطح."""
        main = self._package("سطر_ربط", {
            "main": "هات مضيفي\nدالة ابدأ() { اطبع(مضيفي.تحية()) }\n",
            "مضيفي": "@على(_) هات بديلي\n\nعام دالة تحية(): نص\n"
                     "عام دالة تانية(): نص = بديلي.تحية()\n",
            "بديلي": 'عام دالة تحية(): نص = "أهلا"\n'})
        rc, err = self._build(main)
        self.assertEqual(rc, 1, err)
        self.assertIn("بديلي", err)

    #: عنصر سطح عام (كان «عنصر السطح ما ينفعش يبقى دالة عامة لسه»): بيتنادى من البديل المختار، وM-4 بتطابق
    #: الأنواع العامة بالموضع والحدود والتوقيع بالحرف.
    GENERIC_SURFACE = ("@على(_) هات بديلي\n\n"
                       "عام دالة أكبر[ت: مقارن](أ: ت، ب: ت): ت\n"
                       "عام دالة أول[ت](ش: []ثابت ت): ت\n")
    GENERIC_MAIN = ('هات مضيفي\n'
                    'دالة ابدأ() {\n'
                    '    خلي أسامي: [٢]نص = ["أ"، "ب"]\n'
                    '    اطبع("{مضيفي.أكبر[ص٦٤](٣، ٧)} {مضيفي.أكبر(٢٫٥، ١٫٥)} {مضيفي.أول(أسامي[..])}")\n'
                    '}\n')

    def test_a_generic_surface_element_calls_the_alternative(self) -> None:
        host = "ماك-arm64" if sys.platform == "darwin" else "arm64"
        main = self._package("سطح_عام", {
            "main": self.GENERIC_MAIN,
            "مضيفي": self.GENERIC_SURFACE,
            # أسامي الأنواع العامة في البديل مش لازم تبقى هي هي: المطابقة بالموضع.
            "بديلي": "عام دالة أكبر[س: مقارن](أ: س، ب: س): س {\n    لو أ > ب { رجّع أ }\n    رجّع ب\n}\n"
                     "عام دالة أول[ع](ش: []ثابت ع): ع = ش[٠]\n"})
        rc, err = self._build(main, host)
        self.assertEqual((rc, err), (0, ""))
        done = subprocess.run([os.path.join(os.path.dirname(main), "out")], capture_output=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.decode("utf-8")), (0, "7 2.5 أ\n"))

    def test_a_generic_surface_element_must_match_every_alternative(self) -> None:
        good = ("عام دالة أكبر[ت: مقارن](أ: ت، ب: ت): ت {\n    لو أ > ب { رجّع أ }\n    رجّع ب\n}\n"
                "عام دالة أول[ت](ش: []ثابت ت): ت = ش[٠]\n")
        cases = [
            ("مش_عامة", good.replace("أول[ت](ش: []ثابت ت): ت = ش[٠]", "أول(ش: []ثابت ص٦٤): ص٦٤ = ش[٠]"),
             "«أول» في «بديل_ويندوز» مش زي تصريحها في السطح «مضيفي»: في السطح دالة عامة، وفي البديل لأ"),
            ("عدد", good.replace("أول[ت](", "أول[ت، غ]("),
             "«أول» في «بديل_ويندوز» مش زي تصريحها في السطح «مضيفي»: عدد الأنواع العامة مختلف"),
            ("حد", good.replace("أكبر[ت: مقارن]", "أكبر[ت: متساوي]").replace("لو أ > ب { رجّع أ }", "لو أ == ب { رجّع أ }"),
             "«أكبر» في «بديل_ويندوز» مش زي تصريحها في السطح «مضيفي»: حدود الأنواع العامة مختلفة"),
            ("حد_ناقص", good.replace("أول[ت](", "أول[ت: مقارن]("),
             "«أول» في «بديل_ويندوز» مش زي تصريحها في السطح «مضيفي»: حدود الأنواع العامة مختلفة"),
            ("نوع", good.replace("أول[ت](ش: []ثابت ت)", "أول[ت](ش: []ت)"),
             "«أول» في «بديل_ويندوز» مش زي تصريحها في السطح «مضيفي»: "
             "النوع في السطح «دالة([]ثابت #ت):#ت» وفي البديل «دالة([]#ت):#ت»"),
        ]
        for name, windows, message in cases:
            with self.subTest(name):
                # البناء للينكس: البديل المختار سليم، والغلط في بديل ويندوز اللي مش مختار — M-4 بتفحصه برضه.
                main = self._package("سطح_عام_" + name, {
                    "main": self.GENERIC_MAIN,
                    "مضيفي": self.GENERIC_SURFACE.replace("@على(_) هات بديلي", "@على(لينكس) هات بديل_لينكس\n"
                                                           "@على(ويندوز) هات بديل_ويندوز"),
                    "بديل_لينكس": good,
                    "بديل_ويندوز": windows})
                rc, err = self._build(main, "لينكس-arm64")
                self.assertEqual(rc, 1, err)
                errors = [line.split(": خطأ: ", 1)[1] for line in err.splitlines() if ": خطأ: " in line]
                self.assertEqual(errors, [message])

    def test_a_generic_surface_element_without_an_alternative_refuses_by_target(self) -> None:
        main = self._package("سطح_عام_من_غير_بديل", {
            "main": self.GENERIC_MAIN,
            "مضيفي": self.GENERIC_SURFACE.replace("@على(_)", "@على(ويندوز)"),
            "بديلي": "عام دالة أكبر[ت: مقارن](أ: ت، ب: ت): ت {\n    لو أ > ب { رجّع أ }\n    رجّع ب\n}\n"
                     "عام دالة أول[ت](ش: []ثابت ت): ت = ش[٠]\n"})
        rc, err = self._build(main, "لينكس-arm64")
        self.assertEqual(rc, 1, err)
        errors = [line.split(": خطأ: ", 1)[1] for line in err.splitlines() if ": خطأ: " in line]
        self.assertEqual(errors, ["«اكبر» مش متاحة على الهدف ده (لينكس-arm64): السطح «مضيفي» مالوش بديل عليه"] * 2 +
                         ["«اول» مش متاحة على الهدف ده (لينكس-arm64): السطح «مضيفي» مالوش بديل عليه"])


class TargetBodies(_Compiler):
    """W-8: الأجسام بالهدف (B-1..B-4) — اللي مش باين في خرج المراجع."""

    def _ir(self, target: str) -> str:
        path = os.path.join(GOLDENS, "16_أجسام_بالهدف.عين")
        done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", target, "--اطبع_التمثيل")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return done.stdout.decode("utf-8")

    def test_one_body_reaches_the_program(self) -> None:
        linux = self._ir("لينكس-arm64")
        windows = self._ir("arm64")
        # «ابدأ» والجسم المختار بس، في المستويين.
        self.assertEqual(linux.count("؛ دالة "), 4)
        self.assertEqual(windows.count("؛ دالة "), 4)
        self.assertNotEqual(linux, windows)

    def test_the_vector_table_lands_in_its_own_section(self) -> None:
        import pe_inspect
        out = os.path.join(self._tmp.name, "متجهات.exe")
        path = os.path.join(GOLDENS, "19_جدول_متجهات_بتموضعين.عين")
        done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", "arm64", "--ناتج", out)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(out, "rb") as handle:
            image = pe_inspect.parse_pe(handle.read())
        self.assertIn(".vect", [section.name for section in image.sections])

    def test_at_on_a_constant_is_refused(self) -> None:
        path = os.path.join(self._tmp.name, "على_ثابت.عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("@على(ويندوز)\nثابت س: ص٣٢ = ١\ndالة ابدأ() { اطبع(\"{س}\") }\n".replace("dالة", "دالة"))
        done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--ناتج", os.path.join(self._tmp.name, "ع.exe"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("«@على» على تعريف دالة بس", err)

    def test_a_plain_definition_next_to_bodies_is_defined_twice(self) -> None:
        path = os.path.join(self._tmp.name, "مرتين.عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("@على(ويندوز)\nدالة س(): ص٣٢ = ١\nدالة س(): ص٣٢ = ٢\nدالة ابدأ() { اطبع(\"{س()}\") }\n")
        done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--ناتج", os.path.join(self._tmp.name, "م.exe"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("معرّف مرتين", err)

class LibrarySurfaces(_Compiler):
    """W-10: المكتبة على السطوح — `نظام.مضيف` و`نظام.نواة_لينكس` والطبقات."""

    def _library_copy(self, name: str) -> str:
        import shutil
        assert self._tmp
        root = os.path.join(self._tmp.name, name)
        if os.path.isdir(root):
            shutil.rmtree(root)
        shutil.copytree(LIBRARY, root)
        return root

    def test_a_changed_linux_signature_breaks_the_windows_build(self) -> None:
        """اختبار الطفرة (W-7): توقيع واحد مختلف في بديل لينكس بيوقع بناء **ويندوز**."""
        root = self._library_copy("مكتبة_طفرة")
        path = os.path.join(root, "نظام", "لينكس.عين")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertEqual(text.count("عام دالة مضيف_اقفل(مقبض: مقاس) {"), 1)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text.replace("عام دالة مضيف_اقفل(مقبض: مقاس) {", "عام دالة مضيف_اقفل(مقبض: ط٣٢) {"))
        done = self.ain("ابني", HELLO, "--مكتبة", root, "--هدف", "arm64",
                        "--ناتج", os.path.join(self._tmp.name, "طفرة.exe"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("«مضيف_اقفل» في «نظام.لينكس» مش زي تصريحها في السطح «نظام.مضيف»", err)

    def test_a_missing_syscall_number_breaks_the_other_machine(self) -> None:
        root = self._library_copy("مكتبة_ناقصة")
        path = os.path.join(root, "نظام", "لينكس_x64.عين")
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
        kept = [ln for ln in lines if not ln.startswith("عام ثابت ن_getpid:")]
        self.assertEqual(len(kept), len(lines) - 1)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(kept))
        done = self.ain("ابني", HELLO, "--مكتبة", root, "--هدف", "لينكس-arm64",
                        "--ناتج", os.path.join(self._tmp.name, "ناقصة"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("البديل «نظام.لينكس_x64» ناقصه «ن_getpid»", err)

    def test_no_library_module_outside_the_system_layer_names_an_os(self) -> None:
        """§٣٫٧: بره `مكتبة/نظام/` مفيش وحدة بتستورد وحدة نظام بعينها ولا فيها «بره»."""
        import re
        banned = re.compile(r"^\s*(?:@\S+\s+)*هات\s+(?:من\s+)?نظام\.(?:ويندوز|لينكس|لينكس_\w+)\b", re.M)
        offenders = []
        for dirpath, dirnames, filenames in os.walk(LIBRARY):
            if os.path.relpath(dirpath, LIBRARY).split(os.sep)[0] == "نظام":
                continue
            for name in filenames:
                if not name.endswith(".عين"):
                    continue
                path = os.path.join(dirpath, name)
                with open(path, encoding="utf-8") as handle:
                    code = "\n".join(ln for ln in handle.read().split("\n") if not ln.lstrip().startswith("//"))
                if banned.search(code) or re.search(r"^\s*(?:عام\s+)?بره\s+\"", code, re.M):
                    offenders.append(os.path.relpath(path, LIBRARY))
        self.assertEqual(offenders, [])

    def test_no_os_build_refuses_the_host_by_name(self) -> None:
        """من غير نظام «نظام.مضيف» مالوش بديل: الاستعمال الموصول بيترفض بالاسم."""
        path = os.path.join(self._tmp.name, "مضيف_من_غير_نظام.عين")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('هات نظام.مضيف\n\n@تصدير @اسم("_start")\nدالة ابدأ_النواة() {\n'
                         '    مضيف.مضيف_اطلع(٠)\n}\n')
        done = self.ain("ابني", path, "--مكتبة", LIBRARY, "--هدف", "arm64", "--من_غير_نظام",
                        "--ناتج", os.path.join(self._tmp.name, "مضيف.img"))
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, err)
        self.assertIn("«مضيف_اطلع» مش متاحة على الهدف ده (من_غير_نظام-arm64): السطح «نظام.مضيف» مالوش بديل عليه", err)

class CBackendMachine(_Compiler):
    """W-6: سي المطلّعة فيها كعوب وأرقام نداءات آلة الوصف بس، وتحت ``#error`` لغيرها."""

    def _c(self, target: str) -> str:
        out = os.path.join(self._tmp.name, "آلة.c")
        done = self.ain("ابني", HELLO, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(out, encoding="utf-8") as handle:
            return handle.read()

    def test_linux_x64_has_no_arm64_stub(self) -> None:
        text = self._c("سي-لينكس-x64")
        self.assertIn('#if !defined(__x86_64__)\n#error "عين.c اتولّد لـx64"', text)
        self.assertNotIn("__aarch64__", text)
        self.assertNotIn("svc #0", text)
        self.assertIn("#define AIN_NR_WRITE 1\n", text)
        self.assertNotIn("#define AIN_NR_WRITE 64", text)

    def test_linux_arm64_has_no_x64_stub(self) -> None:
        text = self._c("سي-لينكس-arm64")
        self.assertIn('#if !defined(__aarch64__)\n#error "عين.c اتولّد لـarm64"', text)
        self.assertNotIn("__x86_64__", text)
        self.assertNotIn("syscall", text)
        self.assertIn("#define AIN_NR_WRITE 64\n", text)

    def test_mac_x64_by_way_of_c_matches_mac_arm64_but_the_guard(self) -> None:
        """ماك إنتل (tools/release/سي-ماك-x64.هدف): نفس سي «سي-ماك-arm64» ما عدا حارس المعمارية."""
        x64 = self._c(os.path.join(PROJECT, "tools", "release", "سي-ماك-x64.هدف"))
        arm64 = self._c("سي-ماك-arm64")
        self.assertIn('#if !defined(__x86_64__)\n#error "عين.c اتولّد لـx64"', x64)
        self.assertNotIn("__aarch64__", x64)
        guard = '#if !defined(__aarch64__)\n#error "عين.c اتولّد لـarm64"'
        self.assertEqual(x64, arm64.replace(guard, '#if !defined(__x86_64__)\n#error "عين.c اتولّد لـx64"'))

    def test_native_mac_x64_is_still_refused(self) -> None:
        assert self._tmp
        path = os.path.join(self._tmp.name, "ماك_x64.هدف")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("الآلة = س٦٤\nالنظام = ماك\nالخلفية = أصلية\nالصيغة = ماخ\nفيه_استيراد = صح\n")
        done = self.ain("ابني", HELLO, "--مكتبة", LIBRARY, "--هدف", path)
        err = done.stderr.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 2, err)
        self.assertIn("ماك على «أرم٦٤»، أو على «س٦٤» من طريق سي بس", err)

    def test_the_wrong_machine_stops_at_the_error_line(self) -> None:
        import shutil
        clang = shutil.which("clang")
        if clang is None:
            self.skipTest("مفيش clang")
        source = os.path.join(self._tmp.name, "غلط_آلة.c")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(self._c("سي-لينكس-arm64"))
        done = subprocess.run([clang, "--target=x86_64-linux-gnu", "-fsyntax-only", source],
                              capture_output=True, timeout=120)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("عين.c اتولّد لـarm64", done.stderr.decode("utf-8", "replace"))


class Stage0StillRefuses(unittest.TestCase):
    """W-12: كل شكل جديد في M11 من المرحلة ١، والمرحلة صفر لازم تفضل رافضاه.

    حزمة «هدف» متشالة من مقارنات المرحلة صفر («SKIP_DIRS»)، والتخطّي ده لازم يفضل
    **مبرَّر**: لو المرحلة صفر اتعلمت شكل منهم، التخطّي يبقى اختلاف محدش بيفحصه.
    والمترجم نفسه (D-15) ما بيستعملش ولا واحد منهم — بايتاته بيبنيها عين-٠.
    """

    def refuse(self, source: str) -> str:
        with tempfile.TemporaryDirectory(prefix="ain-stage0-target-") as tmp:
            entry = os.path.join(tmp, "ابدأ.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            ok, text = stage0_build(entry, os.path.join(tmp, "out.exe"))
        self.assertFalse(ok, "المرحلة صفر ترجمت اللي المفروض ترفضه:\n" + source)
        return text

    def test_a_surface_line(self) -> None:
        self.assertIn("«هات»", self.refuse("@على(ويندوز) هات نظام\nدالة ابدأ() { }\n"))

    def test_a_target_body(self) -> None:
        self.assertIn("المرحلة ١", self.refuse("@على(ويندوز)\nدالة س(): ص٣٢ = ١\nدالة ابدأ() { }\n"))

    def test_a_built_in_constant(self) -> None:
        self.assertIn("«=»", self.refuse("@مدمج عام ثابت س: ص٣٢\nدالة ابدأ() { }\n"))

    def test_thread_local(self) -> None:
        self.assertIn("المرحلة ١", self.refuse("@محلي_للخيط\nحط س: ص٦٤ = ٠\nدالة ابدأ() { }\n"))

    def test_not_supported(self) -> None:
        self.assertIn("عين-٠", self.refuse('دالة ابدأ() { لو صح { @مش_مدعوم("لا") } }\n'))

    def test_the_target_module(self) -> None:
        # «مكتبة٠» متجمّدة ومفيهاش «هدف.عين».
        self.assertIn("«هدف»", self.refuse("هات هدف\nدالة ابدأ() { }\n"))

if __name__ == "__main__":
    unittest.main()
