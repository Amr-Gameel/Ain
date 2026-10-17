"""ق-٢٨: ``--هدف عويس-arm64`` — برنامج عين عادي بيتبني لعويس من غير ``_start`` بالإيد.

الهدف ده صورة بصيغة عويس (زي ``--صيغة عويس``، شوف ``test_owais_format``)، بس **ببيئة تشغيل**: الدخول
``__ain_start`` اللي بينادي ``ابدأ``، وبعدين ``__ain_exit`` اللي بيبعت «النهاية» على قناة البداية ويخرج
(``Owais/واجهة/المواصفة.md`` §١٣.٣). الحَكَم ده **قارئ مستقل** مكتوب من الوصف، مش من الكاتب:

* الترويسة والأقسام زي ``test_owais_format``: كل قسم جوه الملف، ومفيش «و^ت»، والدخول في كود، والصورة
  على ``0x8000_0000`` من غير ``--أساس_الصورة`` (§١٣.٦).
* الدخول: ``bl`` التانية فيه رايحة للدالة اللي اسمها ``ابدأ`` في جدول الرموز، والتالتة لروتين الخروج.
* الخروج: بيحط ``OWNHAY1`` (سحر النهاية) و٢٦ (طولها) على المكدس، وبينادي «ابعت» (٢٢) على المقبض ٢، وبعدين
  «اطلع» (٠) — كله ``svc #0`` والرقم في ``x0``. ده بيتقرا بفك تعليمات ``movz``/``movk``/``orr`` هنا.
* ``.هدف`` المشحون بيطلّع نفس البايتات، و``@محلي_للخيط`` والخيوط بيترفضوا بالاسم.

ق-٤٣: ``--هدف عويس-x64`` — التوأم على س٦٤ (:class:`OwaisTargetX64`). نفس الصورة ونفس العقد، والنداء غير
(``Owais/س٦٤/حزمة/نواة/متجهات.عين`` و``واجهة/داخلي/نداءات.عين``): الرقم في ``rax``، والوسايط في ``rdx r8 r9 r10``،
والتعليمة **أربع بايت بالظبط** ``66 90 0F 05`` — النواة بتعيد النداء اللي نام بإنها ترجّع المؤشر ٤، فـ``syscall``
عريانة (بايتين) في أي حتة من الصورة غلطة بتبان بس لما برنامج ينام. الحَكَم بيفك الصورة بـ``llvm-objdump``/``llvm-mc``
(مفكّك ما كتبناهوش)، والبايتات الثابتة مكتوبة هنا من دليل Intel.
"""

from __future__ import annotations

import os
import re
import shutil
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

from test_stage1_asm import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
SHIPPED = os.path.join(PROJECT, "مترجم", "أهداف", "عويس-arm64.هدف")
BASE = 0x8000_0000
MAGIC_IMG = 0x0031_5F53_4941_574F    # "OWAIS_1\0"
MAGIC_END = 0x0031_5941_484E_574F    # "OWNHAY1\0"
R, W, X = 1, 2, 4
SVC0 = 0xD4000001
BRK_MASK, BRK = 0xFFE0001F, 0xD4200000

PROGRAM = """هات نظام
هات هدف

دالة ابدأ() {
    اطبع("سلام من عين على عويس")
    خلي وس = نظام.وسيطات(&نظام.مخصص_عمومي) والا { رجّع }
    لكل س في وس { اطبع("وسيطة: {س}") }
    شوف هدف.النظام {
        هدف.نظام_تشغيل.عويس يبقى اطبع("النظام عويس")
        _ يبقى اطبع("نظام تاني")
    }
}
"""

THREAD_LOCAL = """@محلي_للخيط
حط عدّاد: ط٦٤ = ٠

دالة ابدأ() {
    عدّاد += ١
    اطبع("{عدّاد}")
}
"""

THREADS = """هات خيوط
هات نظام

دالة واحد(): مقاس = ١

دالة ابدأ() {
    حط خ = خيوط.شغّل(&نظام.مخصص_عمومي، خيوط.خيارات_خيط {}، واحد) والا { رجّع }
    اطبع("{خ.استنى()}")
}
"""


def read(data: bytes) -> dict:
    magic, ver, entry, n, syms, _lines = struct.unpack_from("<6Q", data, 0)
    secs = [struct.unpack_from("<4Q", data, 48 + 32 * i) for i in range(n)]

    def at(va: int) -> int:
        for off, sva, size, _ in secs:
            if sva <= va < sva + size:
                return off + va - sva
        raise KeyError(hex(va))

    o = at(syms)
    _m, count = struct.unpack_from("<2Q", data, o)
    sym = [(struct.unpack_from("<Q", data, o + 16 + 32 * i)[0],
            data[o + 24 + 32 * i: o + 48 + 32 * i].rstrip(b"\0").decode("utf-8")) for i in range(count)]
    return {"magic": magic, "version": ver, "entry": entry, "sections": secs, "symbols": sym, "at": at}


def word(data: bytes, info: dict, va: int) -> int:
    return struct.unpack_from("<I", data, info["at"](va))[0]


def bl_target(w: int, va: int) -> int | None:
    if w & 0xFC000000 != 0x94000000:
        return None
    imm = w & 0x3FFFFFF
    if imm & (1 << 25):
        imm -= 1 << 26
    return va + imm * 4


class Regs:
    """قيم الرجيسترات من `movz`/`movk`/`movn` و`orr` بالقيمة المنطقية — اللي بتحط ثوابت بس."""

    def __init__(self) -> None:
        self.v: dict[int, int] = {}

    def step(self, w: int) -> None:
        rd = w & 31
        sf = w >> 31
        mask = (1 << 64) - 1 if sf else (1 << 32) - 1
        top = (w >> 23) & 0x3F      # op «move wide» = 100101
        if top == 0b100101:
            opc = (w >> 29) & 3
            hw = (w >> 21) & 3
            imm = ((w >> 5) & 0xFFFF) << (16 * hw)
            if opc == 2:            # movz
                self.v[rd] = imm & mask
            elif opc == 0:          # movn
                self.v[rd] = ~imm & mask
            elif opc == 3 and rd in self.v:     # movk
                self.v[rd] = (self.v[rd] & ~(0xFFFF << (16 * hw)) | imm) & mask
            return
        # orr بالقيمة المنطقية وأول مصدر xzr = mov بثابت.
        if (w >> 23) & 0x3F == 0b100100 and (w >> 29) & 3 == 1 and (w >> 5) & 31 == 31:
            n, immr, imms = (w >> 22) & 1, (w >> 16) & 63, (w >> 10) & 63
            self.v[rd] = decode_bitmask(n, imms, immr, 64 if sf else 32) & mask
            return
        self.v.pop(rd, None)


def decode_bitmask(n: int, imms: int, immr: int, size_bits: int) -> int:
    length = (n << 6 | (~imms & 63)).bit_length() - 1
    esize = 1 << length
    levels = esize - 1
    s, r = imms & levels, immr & levels
    welem = (1 << (s + 1)) - 1
    elem = ((welem >> r) | (welem << (esize - r))) & ((1 << esize) - 1)
    out = 0
    for i in range(size_bits // esize):
        out |= elem << (i * esize)
    return out


class OwaisTarget(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-owais-target-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe
        cls._img = cls.build(PROGRAM, "--هدف", "عويس-arm64")
        cls._info = read(cls._img)

    @classmethod
    def run_ain(cls, source: str, *flags: str, out: str = "برنامج.صورة") -> subprocess.CompletedProcess:
        assert cls._tmp and cls._exe
        src = os.path.join(cls._tmp.name, "برنامج.عين")
        with open(src, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(source)
        path = os.path.join(cls._tmp.name, out)
        if os.path.exists(path):
            os.remove(path)
        return subprocess.run([cls._exe, "ابني", src, "--مكتبة", LIBRARY, *flags, "--ناتج", path],
                              capture_output=True, timeout=300)

    @classmethod
    def build(cls, source: str, *flags: str) -> bytes:
        assert cls._tmp
        done = cls.run_ain(source, *flags)
        if done.returncode != 0:
            raise AssertionError(done.stderr.decode("utf-8", "replace"))
        with open(os.path.join(cls._tmp.name, "برنامج.صورة"), "rb") as handle:
            return handle.read()

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_header_and_sections(self) -> None:
        info = self._info
        self.assertEqual((info["magic"], info["version"]), (MAGIC_IMG, 1))
        for off, va, size, perm in info["sections"]:
            self.assertLessEqual(off + size, len(self._img))
            self.assertEqual(off % 8, 0)
            self.assertFalse(perm & W and perm & X, "قسم بيتكتب ويتنفّذ (ق-٧)")
            self.assertTrue(perm & R)
            self.assertTrue(BASE <= va < BASE + 0x1000_0000, "الصورة مش على 0x8000_0000 (§١٣.٦): " + hex(va))
        self.assertTrue(any(va <= info["entry"] < va + size and perm & X
                            for _, va, size, perm in info["sections"]), "الدخول مش في كود")

    def entry_calls(self) -> list[int]:
        calls: list[int] = []
        va = self._info["entry"]
        for _ in range(16):
            w = word(self._img, self._info, va)
            target = bl_target(w, va)
            if target is not None:
                calls.append(target)
            if w & BRK_MASK == BRK:
                break
            va += 4
        return calls

    def test_entry_calls_ابدأ_then_exit(self) -> None:
        # الأسامي في الجدول بعد التسوية (الهمزة والشدّة بيتشالوا): «ابدأ» ← «ابدا».
        start = dict((n, a) for a, n in self._info["symbols"])["ابدا"]
        calls = self.entry_calls()
        self.assertEqual(len(calls), 3, [hex(c) for c in calls])
        self.assertEqual(calls[1], start, "الدخول مش بينادي «ابدأ»")

    def test_exit_sends_the_ending_then_exits(self) -> None:
        va = self.entry_calls()[2]
        regs = Regs()
        stores: dict[int, int] = {}
        svcs: list[int] = []
        for _ in range(96):
            w = word(self._img, self._info, va)
            if w == SVC0:
                svcs.append(regs.v.get(0, -1))
            # str (مقيس، 64/32 بت) على sp: `f9000000`/`b9000000` مع rn=31.
            if w & 0xBFC003E0 == 0xB90003E0:
                size = 8 if w >> 30 & 1 else 4
                off = ((w >> 10) & 0xFFF) * size
                if w & 31 in regs.v:
                    stores[off] = regs.v[w & 31]
            if w & BRK_MASK == BRK:
                break
            regs.step(w)
            va += 4
        self.assertEqual(stores.get(0), MAGIC_END, "سحر النهاية مش في أول المكدس")
        self.assertEqual(stores.get(8), 26, "طول النهاية")
        self.assertIn(22, svcs, "مفيش «ابعت»")
        self.assertEqual(svcs[-1], 0, "آخر نداء مش «اطلع»")
        self.assertLess(svcs.index(22), len(svcs) - 1)

    def test_no_start_by_hand(self) -> None:
        names = {n for _, n in self._info["symbols"]}
        self.assertIn("ابدا", names)
        self.assertNotIn("_start", names)

    def test_shipped_file_is_the_same_row(self) -> None:
        by_file = self.build(PROGRAM, "--هدف", SHIPPED)
        self.assertEqual(by_file, self._img)

    def test_thread_local_sets_tpidr_el0(self) -> None:
        """ق-٤٨: النواة بتحفظ ``TPIDR_EL0`` مع كل خيط، فـ``@محلي_للخيط`` بتاخد تخطيط لينكس الثابت: ``__ain_tls_setup``
        بتحط مؤشر كتلة الخيط الأصلي (``msr tpidr_el0``) والوصول ``mrs`` + إزاحة."""
        img = self.build(THREAD_LOCAL, "--هدف", "عويس-arm64")
        words = set(struct.unpack_from("<%dI" % (len(img) // 4), img))
        self.assertTrue(any((w & ~0x1F) == 0xD51BD040 for w in words), "مفيش msr tpidr_el0")
        self.assertTrue(any((w & ~0x1F) == 0xD53BD040 for w in words), "مفيش mrs tpidr_el0")

    def test_threads_start_through_the_owais_trampoline(self) -> None:
        """ق-٤٨: ``خيوط.شغّل`` بتتبني على «اعمل خيط» (٣٥): الخيط بيبدأ عند ``خيط_بيبدأ`` وبيرجع لـ``خيط_خلص``."""
        info = read(self.build(THREADS, "--هدف", "عويس-arm64"))
        names = {n for _, n in info["symbols"]}
        self.assertTrue(any("خيط_بيبدا" in n for n in names), sorted(names)[:40])
        self.assertTrue(any("خيط_خلص" in n for n in names))


# ───────────────────────────── ق-٤٣: عويس على س٦٤ ─────────────────────────────

SHIPPED_X64 = os.path.join(PROJECT, "مترجم", "أهداف", "عويس-x64.هدف")
#: نداء نواة عويس على س٦٤: ``nop`` ببادئة ``66`` وبعدها ``syscall`` — أربع بايت.
OWAIS_SYSCALL = bytes([0x66, 0x90, 0x0F, 0x05])
#: ``خام_س٦٤`` في ``مكتبة/نظام/عويس.عين``: ``mov rax, rcx ; mov r10, [rsp+40] ; 66 90 0F 05 ; ret``.
RAW_STUB = bytes([0x48, 0x89, 0xC8, 0x4C, 0x8B, 0x54, 0x24, 0x28]) + OWAIS_SYSCALL + bytes([0xC3])

#: برنامج بينام وبيقرا الساعة: «نام» هو النداء اللي النواة بتعيده (بترجّع المؤشر ٤)، والساعة ``rdtsc`` وترددها نداء.
X64_PROGRAM = """هات وقت

دالة ابدأ() {
    وقت.نام(١٠٠٠٠٠٠)
    اطبع("{وقت.دلوقتي_نانو() > ٠}")
}
"""


def llvm_tool(name: str) -> "str | None":
    found = shutil.which(name)
    if found:
        return found
    for root in ("/opt/homebrew/opt/llvm/bin", "/usr/local/opt/llvm/bin", r"C:\Program Files\LLVM\bin"):
        for ext in ("", ".exe"):
            path = os.path.join(root, name + ext)
            if os.path.isfile(path):
                return path
    return None


def mc_disassemble(code: bytes) -> "list[str] | None":
    """تعليمات س٦٤ بصيغة Intel من ``llvm-mc``، أو «مفيش» لو الأداة مش موجودة."""
    tool = llvm_tool("llvm-mc")
    if not tool:
        return None
    text = " ".join("0x%02x" % b for b in code)
    done = subprocess.run([tool, "--disassemble", "--triple=x86_64", "--output-asm-variant=1"],
                          input=text.encode(), capture_output=True, timeout=120)
    return [re.sub(r"\s+", " ", line.strip()) for line in done.stdout.decode().splitlines()
            if line.strip() and not line.strip().startswith(".")]


def call_target(code: bytes, at: int, va: int) -> "int | None":
    """هدف ``call rel32`` (``E8``) اللي عند ``code[at]`` وعنوانه ``va``."""
    if code[at] != 0xE8:
        return None
    return va + 5 + struct.unpack_from("<i", code, at + 1)[0]


class OwaisTargetX64(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-owais-x64-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe
        cls._img = cls.build(PROGRAM, "--هدف", "عويس-x64")
        cls._info = read(cls._img)

    run_ain = OwaisTarget.__dict__["run_ain"]
    build = OwaisTarget.__dict__["build"]

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def code(self, va: int, size: int) -> bytes:
        o = self._info["at"](va)
        return self._img[o:o + size]

    def test_header_and_sections(self) -> None:
        info = self._info
        self.assertEqual((info["magic"], info["version"]), (MAGIC_IMG, 1))
        for off, va, size, perm in info["sections"]:
            self.assertLessEqual(off + size, len(self._img))
            self.assertEqual(off % 8, 0)
            self.assertFalse(perm & W and perm & X, "قسم بيتكتب ويتنفّذ (ق-٧)")
            self.assertTrue(perm & R)
            self.assertTrue(BASE <= va < BASE + 0x1000_0000, "الصورة مش على 0x8000_0000 (§١٣.٦): " + hex(va))
        self.assertTrue(any(va <= info["entry"] < va + size and perm & X
                            for _, va, size, perm in info["sections"]), "الدخول مش في كود")

    def entry_calls(self) -> "list[int]":
        """المدخل: ``sub rsp, 0x20`` (النواة بتدخل بـ``rsp`` متحاذي ومن غير عنوان رجوع)، وتلات نداءات، و``int3``."""
        entry = self._info["entry"]
        code = self.code(entry, 32)
        self.assertEqual(code[:4], bytes([0x48, 0x83, 0xEC, 0x20]), code.hex())
        calls = []
        at = 4
        while code[at] != 0xCC:
            target = call_target(code, at, entry + at)
            if target is not None:
                calls.append(target)
                at += 5
            else:
                # بين النداء التاني والتالت: ``mov ecx, eax`` (89 C1) أو ``xor ecx, ecx`` (31 C9) — كود الخروج.
                self.assertIn(code[at:at + 2], (bytes([0x89, 0xC1]), bytes([0x31, 0xC9])), code.hex())
                at += 2
        return calls

    def test_entry_calls_ابدأ_then_exit(self) -> None:
        start = dict((n, a) for a, n in self._info["symbols"])["ابدا"]
        calls = self.entry_calls()
        self.assertEqual(len(calls), 3, [hex(c) for c in calls])
        self.assertEqual(calls[1], start, "الدخول مش بينادي «ابدأ»")

    def exit_routine(self) -> bytes:
        va = self.entry_calls()[2]
        code = self.code(va, 512)
        # الروتين بيخلص عند ``int3`` اللي بعد آخر نداء («اطلع»).
        end = code.index(OWAIS_SYSCALL + bytes([0xCC]))
        return code[:end + 5]

    def test_exit_sends_the_ending_then_exits(self) -> None:
        code = self.exit_routine()
        # ``movabs rax, OWNHAY1`` (REX.W B8 imm64) و``mov [rsp], rax`` (48 89 04 24): السحر في أول النهاية.
        magic = bytes([0x48, 0xB8]) + struct.pack("<Q", MAGIC_END) + bytes([0x48, 0x89, 0x04, 0x24])
        self.assertIn(magic, code, "سحر النهاية مش في أول المكدس")
        # ``mov eax, 26`` (B8 imm32) و``mov [rsp+8], eax`` (89 44 24 08): الطول.
        self.assertIn(bytes([0xB8, 26, 0, 0, 0, 0x89, 0x44, 0x24, 0x08]), code, "طول النهاية")
        # كل نداء: ``mov eax, رقم`` (B8 imm32) لازق في ``66 90 0F 05``.
        numbers = []
        at = code.find(OWAIS_SYSCALL)
        while at >= 0:
            self.assertEqual(code[at - 5], 0xB8, code[at - 5:at + 4].hex())
            numbers.append(struct.unpack_from("<I", code, at - 4)[0])
            at = code.find(OWAIS_SYSCALL, at + 4)
        self.assertIn(22, numbers, "مفيش «ابعت»")
        self.assertEqual(numbers[-1], 0, "آخر نداء مش «اطلع»")
        self.assertLess(numbers.index(22), len(numbers) - 1)
        # «ابعت» على المقبض ٢ (قناة البداية) في ``rdx``: ``mov edx, 2`` (BA imm32) قبل النداء.
        send = code.index(bytes([0xB8, 22, 0, 0, 0]) + OWAIS_SYSCALL)
        self.assertIn(bytes([0xBA, 2, 0, 0, 0]), code[:send])
        # ونفس الروتين بمفكّك LLVM: الأرقام هي هي، وكل ``syscall`` قبلها ``nop``.
        lines = mc_disassemble(code)
        if lines is None:
            return
        seen = []
        for i, line in enumerate(lines):
            if line == "syscall":
                self.assertEqual(lines[i - 1], "nop", lines[i - 3:i + 1])
                m = re.fullmatch(r"mov eax, (\d+)", lines[i - 2])
                self.assertTrue(m, lines[i - 3:i + 1])
                seen.append(int(m.group(1)))
        self.assertEqual(seen, numbers)
        self.assertIn("mov edx, 2", lines)
        self.assertEqual(lines[-1], "int3")

    def test_every_syscall_in_the_image_is_the_four_byte_form(self) -> None:
        """برنامج بينام وبيقرا الساعة: كل ``syscall`` في أقسام الكود قبلها ``66 90``.

        بالبايتات الأول (أي ``0F 05`` في قسم كود لازم قبلها ``66 90``)، وبعدين بمفكّك ``llvm-objdump`` لو موجود:
        كل سطر فكّه ``syscall`` السطر اللي قبله ``nop`` من بايتين. (الفك خطّي وبيتوه في حشو المحاذاة بين
        الروتينات، فالعدّ على البايتات مش عليه.)
        """
        assert self._tmp
        image = self.build(X64_PROGRAM, "--هدف", "عويس-x64")
        info = read(image)
        bare = 0
        for off, _, size, perm in info["sections"]:
            if not perm & X:
                continue
            code = image[off:off + size]
            at = code.find(bytes([0x0F, 0x05]))
            while at >= 0:
                self.assertEqual(code[at - 2:at], bytes([0x66, 0x90]), "syscall عريانة عند +%#x" % at)
                bare += 1
                at = code.find(bytes([0x0F, 0x05]), at + 2)
        # الخروج (ابعت، ومعلومة الإقلاع، ونام، واطلع)، والكتابة، و``خام_س٦٤`` بتاعة المكتبة.
        self.assertGreaterEqual(bare, 6)
        # والساعة: ``lfence ; rdtsc`` (0F AE E8 ، 0F 31) موجودة في الكود.
        self.assertTrue(any(bytes([0x0F, 0xAE, 0xE8, 0x0F, 0x31]) in image[off:off + size]
                            for off, _, size, perm in info["sections"] if perm & X), "مفيش rdtsc")
        objcopy, objdump = llvm_tool("llvm-objcopy"), llvm_tool("llvm-objdump")
        if not objcopy or not objdump:
            return
        total = 0
        for index, (off, va, size, perm) in enumerate(info["sections"]):
            if not perm & X:
                continue
            raw = os.path.join(self._tmp.name, "كود%d.bin" % index)
            elf = os.path.join(self._tmp.name, "كود%d.elf" % index)
            with open(raw, "wb") as handle:
                handle.write(image[off:off + size])
            done = subprocess.run([objcopy, "-I", "binary", "-O", "elf64-x86-64", raw, elf], capture_output=True)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            listing = subprocess.run([objdump, "-D", "-M", "intel", elf], capture_output=True, timeout=300)
            self.assertEqual(listing.returncode, 0, listing.stderr.decode("utf-8", "replace"))
            # سطر التعليمة: «عنوان: بايتات <tab> التعليمة».
            row = re.compile(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)\s*\t(.*)$")
            lines = [m.groups() for m in map(row.match, listing.stdout.decode("utf-8", "replace").splitlines()) if m]
            self.assertTrue(lines)
            for i, (where, _raw, text) in enumerate(lines):
                if text.strip() != "syscall":
                    continue
                total += 1
                before = lines[i - 1]
                self.assertEqual((before[1].strip(), before[2].strip()), ("66 90", "nop"),
                                 "syscall من غير «66 90» عند " + where)
                self.assertEqual(int(before[0], 16) + 2, int(where, 16))
        self.assertGreater(total, 0, "المفكّك ما شافش ولا syscall")

    def test_the_library_stub_is_the_owais_contract(self) -> None:
        sym = dict((n, a) for a, n in self._info["symbols"])
        self.assertIn("خام_س64", sym, sorted(sym)[:40])
        self.assertEqual(self.code(sym["خام_س64"], len(RAW_STUB)), RAW_STUB)
        lines = mc_disassemble(RAW_STUB)
        if lines is not None:
            self.assertEqual(lines, ["mov rax, rcx", "mov r10, qword ptr [rsp + 40]", "nop", "syscall", "ret"])

    def test_no_start_by_hand(self) -> None:
        names = {n for _, n in self._info["symbols"]}
        self.assertIn("ابدا", names)
        self.assertNotIn("_start", names)

    def test_shipped_file_is_the_same_row(self) -> None:
        by_file = self.build(PROGRAM, "--هدف", SHIPPED_X64)
        self.assertEqual(by_file, self._img)

    def test_thread_local_sets_fs_with_call_53(self) -> None:
        """ق-٤٨: من غير ``FSGSBASE`` البرنامج مايقدرش يكتب قاعدة ``FS``، فـ``__ain_tls_setup`` بتنده «حط خاصّتي» (٥٣):
        ``mov rdx, rsi ; mov eax, 53 ; 66 90 0F 05`` — والوصول ``mov rax, fs:[0]``."""
        code = self.build(THREAD_LOCAL, "--هدف", "عويس-x64")
        at = code.find(bytes([0xB8, 53, 0, 0, 0]) + OWAIS_SYSCALL)
        if at < 0:
            at = code.find(bytes([0x48, 0xC7, 0xC0, 53, 0, 0, 0]) + OWAIS_SYSCALL)
        self.assertGreaterEqual(at, 0, "مفيش نداء ٥٣ في الصورة")
        self.assertIn(bytes([0x64, 0x48, 0x8B, 0x04, 0x25, 0, 0, 0, 0]), code)

    def test_threads_start_through_the_owais_trampoline(self) -> None:
        img = self.build(THREADS, "--هدف", "عويس-x64")
        names = {n for _, n in read(img)["symbols"]}
        self.assertTrue(any("خيط_يبدا_س64" in n for n in names), sorted(names)[:40])
        # الترامبولين: ``mov rcx, rax ; sub rsp, 32 ; call rdx`` وبعدها «اطلع».
        self.assertIn(bytes([0x48, 0x89, 0xC1, 0x48, 0x83, 0xEC, 0x20, 0xFF, 0xD2, 0x31, 0xC0]) + OWAIS_SYSCALL, img)


if __name__ == "__main__":
    unittest.main()
