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

    def test_thread_local_is_refused(self) -> None:
        done = self.run_ain(THREAD_LOCAL, "--هدف", "عويس-arm64")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("«@محلي_للخيط» على عويس لسه", done.stderr.decode("utf-8", "replace"))

    def test_threads_are_refused_by_name(self) -> None:
        done = self.run_ain(THREADS, "--هدف", "عويس-arm64")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("الخيوط على عويس لسه", done.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
