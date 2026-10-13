"""ق-٣٥: ``--جدول_التموضع`` مع صيغة عويس — المحمّل يحط الصورة في أي عنوان ويصلّحها.

الترويسة بتبقى ٥٦ بايت والنسخة ٢، والخانة عند البايت ٤٨ عنوان قسم للقراية بس: ``OWRELO1\\0``، والعدد،
ولكل مدخل ٨ بايت إزاحة من أساس الصورة لكلمة ٦٤ بت فيها عنوان مطلق. الحَكَم ده **قارئ مستقل**، والدليل
مش إن الجدول «شكله صح»، الدليل **فرق ربطتين**:

* نفس البرنامج بيتربط مرتين، على ``0x8000_0000`` وعلى أساس تاني بعيد. الكود نسبي للمؤشر، فكل بايت
  بيختلف بين الصورتين لازم يكون جوّه كلمة الجدول بيسمّيها — ولما نزوّد الفرق على كلمات الجدول في
  الصورة الأولى، **كل قسم فيها لازم يطلع بالبايت زي نفس القسم في التانية**. كلمة ناقصة من الجدول
  بتبان كفرق، وكلمة زيادة بتبوّظ بايتات كانت سليمة.
* جدول الرموز وجدول السطور جوّه الصورة برضه (الطلب بيسمّي الرموز): كل عنوان فيهم كلمة في الجدول.
* من غير الراية: نسخة ١ و٤٨ بايت، زي ما ``test_owais_format`` و``test_owais_target`` بيقولوا.
* عنوان مطلق ٣٢ بت (``.long لافتة`` في تجميع x64) مالوش مدخل في جدول كلماته ٦٤ بت: بيترفض بدل ما
  الصورة تتنقل وهو شايف العنوان القديم — في صيغة عويس وفي ``--خام`` (ق-٦) كمان.
* ``ريسك٦٤`` (ق-١٠): نفس الصيغة بنفس الحَكَم، والكود قسم «اقرا ونفّذ» والبيانات قسم «اقرا واكتب» على
  صفحته. وفوق كده الصورة **بتشتغل**: أقسامها بتتحط في رام ``virt`` بجهاز ``loader`` بتاع QEMU (مفيش محمّل
  عويس على RISC-V)، مرة في أساسها ومرة بعد ما الجدول يتطبّق على أساس تاني — ونفس الخرج في المرتين.
"""

from __future__ import annotations

import os
import struct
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

from test_c32_corpus import qemu  # noqa: E402
from test_stage1_asm import stage0_build  # noqa: E402
from test_owais_format import PROGRAM as BARE_PROGRAM  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
X64_KERNEL = os.path.join(PROJECT, "مترجم", "اختبارات", "نواة", "02_x64_مقاطعات_وخيط.عين")
BASE = 0x8000_0000
OTHER = 0x7_1234_0000          # بعيد، وفوق ٤ جيجا، ومضاعف ٦٤ كيبي زي ما الصيغة عايزة
MAGIC_IMG = 0x0031_5F53_4941_574F    # "OWAIS_1\0"
MAGIC_SYM = 0x0031_4D55_4F52_574F    # "OWROUM1\0"
MAGIC_LIN = 0x0031_5254_5341_574F    # "OWASTR1\0"
MAGIC_REL = 0x0031_4F4C_4552_574F    # "OWRELO1\0"
R, W, X = 1, 2, 4
#: خرج «PROGRAM»، و«ريسك٦٤» بيطبعه بـsemihosting من جوّه الصورة.
PROGRAM_OUT = "مثلث: 3\nمربع: 4\nخماسي: 5\n14\n21\nمشمش\n"

# مؤشرات في البيانات من كل نوع: نص في ثابت، وجدول دوال، ومصفوفة هياكل فيها نصوص، وكائن صفة.
PROGRAM = """نوع شكل {
    الاسم: نص
    الضلوع: ط٦٤
}

ثابت أشكال: [٣]شكل = [شكل { الاسم: "مثلث"، الضلوع: ٣ }، شكل { الاسم: "مربع"، الضلوع: ٤ }، شكل { الاسم: "خماسي"، الضلوع: ٥ }]

دالة مرتين(س: ط٦٤): ط٦٤ = س * ٢
دالة تلاتة(س: ط٦٤): ط٦٤ = س * ٣

ثابت دوال: [٢]دالة(ط٦٤): ط٦٤ = [مرتين، تلاتة]

صفة بيتكلم {
    دالة قول(&ده): نص
}

نوع قطة { الاسم: نص }

طبّق بيتكلم على قطة {
    دالة قول(&ده): نص = ده.الاسم
}

دالة سمّع(ب: &أي بيتكلم) { اطبع(ب.قول()) }

دالة ابدأ() {
    لكل ش في أشكال { اطبع("{ش.الاسم}: {ش.الضلوع}") }
    لكل د في دوال { اطبع("{د(٧)}") }
    حط ق = قطة { الاسم: "مشمش" }
    سمّع(&ق)
}
"""


def read(data: bytes) -> dict:
    magic, ver, entry, n, syms, lines = struct.unpack_from("<6Q", data, 0)
    header = 48
    rel = 0
    if ver == 2:
        rel = struct.unpack_from("<Q", data, 48)[0]
        header = 56
    secs = [struct.unpack_from("<4Q", data, header + 32 * i) for i in range(n)]
    info = {"magic": magic, "version": ver, "entry": entry, "sections": secs, "syms": syms,
            "lines": lines, "rel": rel}
    if rel:
        o = at(secs, rel)
        m, count = struct.unpack_from("<2Q", data, o)
        info["rel_magic"] = m
        info["entries"] = list(struct.unpack_from(f"<{count}Q", data, o + 16))
    return info


def at(secs: list, va: int) -> int:
    for off, sva, size, _ in secs:
        if sva <= va < sva + size:
            return off + va - sva
    raise KeyError(hex(va))


def relocated(data: bytes, info: dict, delta: int) -> bytearray:
    """الصورة بعد ما المحمّل يزوّد «الفرق» على كل كلمة في الجدول."""
    out = bytearray(data)
    base = info["base"]
    for rva in info["entries"]:
        o = at(info["sections"], base + rva)
        word = struct.unpack_from("<Q", out, o)[0]
        struct.pack_into("<Q", out, o, (word + delta) & 0xFFFF_FFFF_FFFF_FFFF)
    return out


class OwaisRelocations(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-owais-rel-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe
        cls._app = cls.write("تطبيق.عين", PROGRAM)
        cls._bare = cls.write("عاري.عين", BARE_PROGRAM)

    @classmethod
    def write(cls, name: str, text: str) -> str:
        assert cls._tmp
        path = os.path.join(cls._tmp.name, name)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def run_build(self, src: str, *flags: str) -> tuple[int, bytes, str]:
        assert self._tmp and self._exe
        out = os.path.join(self._tmp.name, "ناتج.صورة")
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, *flags, "--ناتج", out],
                              capture_output=True, timeout=300)
        data = b""
        if done.returncode == 0:
            with open(out, "rb") as handle:
                data = handle.read()
        return done.returncode, data, done.stderr.decode("utf-8", "replace")

    def build(self, src: str, *flags: str) -> bytes:
        rc, data, err = self.run_build(src, *flags)
        self.assertEqual(rc, 0, err)
        return data

    def check_pair(self, src: str, *flags: str) -> "tuple[bytes, dict]":
        one = self.build(src, *flags, "--جدول_التموضع", "--أساس_الصورة", hex(BASE))
        two = self.build(src, *flags, "--جدول_التموضع", "--أساس_الصورة", hex(OTHER))
        a, b = read(one), read(two)
        a["base"], b["base"] = BASE, OTHER
        delta = OTHER - BASE
        self.assertEqual((a["magic"], a["version"]), (MAGIC_IMG, 2))
        self.assertEqual(a.get("rel_magic"), MAGIC_REL)
        self.assertEqual(len(a["sections"]), len(b["sections"]))
        for key in ("entry", "syms", "lines", "rel"):
            self.assertEqual(a[key] + delta, b[key], key)
        # الجدول نفسه: قسم للقراية بس، ومداخله مترتّبة ومش مكررة، وكل كلمة جوّه قسم.
        rel_sec = next(s for s in a["sections"] if s[1] == a["rel"])
        self.assertEqual(rel_sec[3] & (W | X), 0, "جدول التموضع لازم يبقى للقراية بس")
        entries = a["entries"]
        self.assertTrue(entries, "الجدول فاضي")
        self.assertEqual(entries, sorted(set(entries)))
        hi = max(va + size for _, va, size, _ in a["sections"])
        for rva in entries:
            o = at(a["sections"], BASE + rva)
            self.assertEqual(at(a["sections"], BASE + rva + 7), o + 7, f"كلمة +{rva:#x} مقسومة بين قسمين")
            word = struct.unpack_from("<Q", one, o)[0]
            self.assertTrue(BASE <= word <= hi, f"كلمة +{rva:#x} = {word:#x} مش عنوان جوّه الصورة")
        # الفرق بين الربطتين هو الجدول بالظبط.
        fixed = relocated(one, a, delta)
        for (oa, va, size, pa), (ob, vb, sb, pb) in zip(a["sections"], b["sections"]):
            self.assertEqual((va + delta, size, pa), (vb, sb, pb))
            if fixed[oa:oa + size] != two[ob:ob + size]:
                diff = next(i for i in range(size) if fixed[oa + i] != two[ob + i])
                self.fail(f"القسم {va:#x}: بعد التصليح بيختلف عند +{va - BASE + diff:#x}")
        # كل عنوان في جدول الرموز وجدول السطور كلمة في الجدول.
        want = set()
        o = at(a["sections"], a["syms"])
        m, count = struct.unpack_from("<2Q", one, o)
        self.assertEqual(m, MAGIC_SYM)
        want |= {a["syms"] - BASE + 16 + 32 * i for i in range(count)}
        o = at(a["sections"], a["lines"])
        m, rows = struct.unpack_from("<2Q", one, o)
        self.assertEqual(m, MAGIC_LIN)
        want |= {a["lines"] - BASE + 24 + 16 * i for i in range(rows)}
        self.assertTrue(count and rows)
        self.assertEqual(want - set(entries), set(), "عناوين الرموز والسطور لازم تبقى في الجدول")
        # ومن غير الراية: الصورة القديمة (نسخة ١).
        plain = read(self.build(src, *flags, "--أساس_الصورة", hex(BASE)))
        self.assertEqual((plain["version"], plain["rel"]), (1, 0))
        return one, a

    def test_owais_target(self) -> None:
        self.check_pair(self._app, "--هدف", "عويس-arm64")

    def test_owais_target_optimised(self) -> None:
        self.check_pair(self._app, "--هدف", "عويس-arm64", "-O1")

    def test_owais_target_x64(self) -> None:
        """ق-٤٣: هدف ``عويس-x64`` ببيئة تشغيله — نفس الحَكَم (فرق ربطتين)، على ‎-O0 و‎-O1."""
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                self.check_pair(self._app, "--هدف", "عويس-x64", *flags)

    def test_bare_owais_format(self) -> None:
        self.check_pair(self._bare, "--صيغة", "عويس")

    def test_bare_owais_format_x64(self) -> None:
        """ق-٤٠ (عويس): صيغة عويس وجدول تموضعها على س٦٤ — نفس الرابط ونفس القارئ، على ‎-O0 و‎-O1.

        ده اللي عويس كان بيعمله بأداة عنده (صورة خام بجدول وتتلفّ بالصيغة). وهدف ``عويس-x64`` ببيئة تشغيله
        (ق-٤٣) في ``test_owais_target_x64`` فوق.
        """
        for flags in ((), ("-O1",)):
            with self.subTest(flags=flags):
                # نفس البرنامج العاري بتعليمات س٦٤ مكان A64 (النداء شكله بس — الصورة ما بتتشغّلش هنا).
                text = BARE_PROGRAM.replace('@تجميع("b شغّال")', '@تجميع("jmp شغّال")').replace(
                    '"mov x0, {١} ; mov x1, {٢} ; svc #0 ; mov {٠}, x0"',
                    '"mov rax, {١} ; mov rdx, {٢} ; syscall ; mov {٠}, rax"').replace(
                    'يبوظ: ["x0"، "x1"]', 'يبوظ: ["rax"، "rdx"، "rcx"، "r11"]')
                self.assertNotIn("svc", text)
                bare = self.write("عاري٦٤.عين", text)
                self.check_pair(bare, "--هدف", "x64", "--صيغة", "عويس", *flags)

    def run_rv64(self, image: bytes, info: dict, delta: int) -> "subprocess.CompletedProcess[bytes]":
        """الأقسام في رام ``virt`` على «أساسها + الفرق» (بعد تطبيق الجدول)، والمعالج بيبدأ من الدخول."""
        assert self._tmp
        data = relocated(image, info, delta) if delta else image
        args = [qemu("qemu-system-riscv64") or "", "-M", "virt", "-bios", "none", "-m", "128M", "-display", "none",
                "-serial", "null", "-monitor", "none", "-semihosting-config", "enable=on,target=native"]
        for i, (off, va, size, _) in enumerate(info["sections"]):
            path = os.path.join(self._tmp.name, "قسم%d.bin" % i)
            with open(path, "wb") as handle:
                handle.write(data[off:off + size])
            args += ["-device", "loader,file=%s,addr=%#x,force-raw=on" % (path, va + delta)]
        args += ["-device", "loader,addr=%#x,cpu-num=0" % (info["entry"] + delta)]
        return subprocess.run(args, capture_output=True, timeout=120)

    def test_rv64_owais_format(self) -> None:
        for flags in ([], ["-O1"]):
            with self.subTest(flags=flags):
                one, a = self.check_pair(self._app, "--هدف", "ريسك٦٤", "--صيغة", "عويس", *flags)
                # «و^ت»: الكود اقرا ونفّذ، والبيانات اقرا واكتب على صفحتها، والباقي للقراية بس.
                perms = [p for _, _, _, p in a["sections"]]
                self.assertEqual(perms[0], R | X)
                self.assertEqual(perms[1], R | W)
                self.assertTrue(all(p == R for p in perms[2:]), perms)
                self.assertTrue(all(va % 4096 == 0 for _, va, _, _ in a["sections"]))
                self.assertEqual(a["entry"], BASE)
                if not qemu("qemu-system-riscv64"):
                    continue
                # في أساسها، وبعد التموضع على ٢ ميجا فوقه (جوّه رام ``virt``).
                for delta in (0, 0x20_0000):
                    ran = self.run_rv64(one, a, delta)
                    self.assertEqual(ran.stdout.decode("utf-8").replace("\r\n", "\n"), PROGRAM_OUT, (delta, ran.stderr[-400:]))
                    self.assertEqual(ran.returncode, 0)

    def test_rv64_refusals(self) -> None:
        # من غير صيغة عويس الصورة ELF بعنوانها: مفيش جدول، والأساس لازم على حد صفحة.
        rc, _, err = self.run_build(self._app, "--هدف", "ريسك٦٤", "--جدول_التموضع")
        self.assertEqual(rc, 1, err)
        self.assertIn("خطأ: «--جدول_التموضع» على «ريسك٦٤» مع «--صيغة عويس» بس", err)
        rc, _, err = self.run_build(self._app, "--هدف", "ريسك٦٤", "--صيغة", "عويس", "--أساس_الصورة", "0x80000100")
        self.assertEqual(rc, 1, err)
        self.assertIn("خطأ: «--أساس_الصورة» على «ريسك٦٤» لازم يبقى على حد صفحة", err)

    def test_absolute32_is_refused(self) -> None:
        for flags in (["--صيغة", "عويس"], ["--خام"]):
            with self.subTest(flags=flags):
                rc, _, err = self.run_build(X64_KERNEL, "--هدف", "x64", "--من_غير_نظام", *flags,
                                            "--أساس_الصورة", "0x100000", "--جدول_التموضع")
                self.assertEqual(rc, 1, err)
                self.assertIn("عنوان مطلق ٣٢ بت", err)
                # ومن غير الجدول نفس النواة بتتبني عادي.
                rc, _, err = self.run_build(X64_KERNEL, "--هدف", "x64", "--من_غير_نظام", *flags,
                                            "--أساس_الصورة", "0x100000")
                self.assertEqual(rc, 0, err)


if __name__ == "__main__":
    unittest.main()
