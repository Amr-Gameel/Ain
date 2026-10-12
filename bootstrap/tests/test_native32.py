"""M16-أ/ب/ج — the native ``ريسك٣٢``, ``أرم٣٢`` and ``أرم٣٢-م٠`` rows: ELF32 images with no C compiler and no linker.

``مترجم/خلفية/ريسك٣٢.عين`` lowers every function to the LIR (``بناء_منخفض``), splits 64-bit values
into pairs (``خفض_العرض``), allocates registers and selects RV32IM code (``منخفض_ريسك``), Thumb-2
for ARMv7-M (``منخفض_ثمب``) or Thumb-1 for ARMv6-M (``منخفض_ثمب١``).  The runtime helpers are LIR too (``مساعدات_منخفض``), and output/exit
are semihosting calls inside the image -- the same contract as ``c32/rv32_crt.c`` and ``arm_crt.c``,
so the expectations of the C route (``EXPECTED_32``) apply unchanged.

The golden corpus and the feature suites are built for each row and run under
``qemu-system-riscv32 -M virt`` or ``qemu-system-arm -M mps2-an385`` (Cortex-M3), then compared
with native **arm64**: same stdout, same stderr, same exit code (modulo 256).

QEMU's ``mps2-an385`` only models a Cortex-M3, so the ARMv6-M row runs there (v6-M is a strict subset
of v7-M) and every image is first disassembled with ``llvm-objdump --triple=thumbv6m-none-eabi``: an
``<unknown>`` or any 32-bit instruction other than ``bl`` is a defect, whatever the program prints.  Three outcomes --
**agrees**, **refuses** (a line naming the reason), **differs** -- and only the last is a defect.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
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

from test_c_corpus import golden, suite_programs  # noqa: E402
from test_c32_corpus import EXPECTED_32, qemu  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 600.0   # فرق_الكسور بياخد ١١ ثانية على arm64 نفسه، وأبطأ كتير في QEMU
#: وعلى ARMv6-M وRV32E أبطأ كمان: الضرب الكامل ٣٢×٣٢ مساعد (بأنصاص ١٦ بت، أو بالزحف من غير M)، فالعشري البرمجي بياخد دقايق.
RUN_TIMEOUT_M0 = 1200.0
#: RV32E من غير M: كل ضرب ٣٢ بت لفّة زحف وجمع، و``فرق_الكسور`` (١٫٩ ميجا عشري متنسّق) بياخد أكتر من ساعة تحت
#: QEMU. بيتبني ويتفحص بالتعليمات هنا، واتشغّل مرة لآخره واتطابق بالبايت (M10-ب)؛ مابيتشغّلش في كل مرة.
TOO_SLOW = {"ريسك٣٢-إ": {"كسور/فرق_الكسور"}}

#: row -> (emulator, machine arguments, (programs, suites) that must agree -- raise as slices land).
ROWS = {
    "ريسك٣٢": ("qemu-system-riscv32", ["-M", "virt", "-bios", "none"], (52, 88)),
    "ريسك٣٢-إ": ("qemu-system-riscv32", ["-M", "virt", "-bios", "none", "-cpu", "rv32e,sv32=off"], (52, 88)),
    "أرم٣٢": ("qemu-system-arm", ["-M", "mps2-an385"], (52, 88)),
    "أرم٣٢-م٠": ("qemu-system-arm", ["-M", "mps2-an385"], (52, 88)),
}

DUMP_LINE = re.compile(r"^\s*[0-9a-f]+:\s+([0-9a-f]{4}(?: [0-9a-f]{4})?)\s+(\S+)")


def not_v6m(elf: str) -> "str | None":
    """The first instruction outside ARMv6-M in the image, or ``None``."""
    dump = subprocess.run(["llvm-objdump", "-d", "--triple=thumbv6m-none-eabi", elf], capture_output=True,
                          timeout=RUN_TIMEOUT).stdout.decode("utf-8", "replace")
    for line in dump.splitlines():
        m = DUMP_LINE.match(line)
        if m and (m.group(2) == "<unknown>" or (" " in m.group(1) and m.group(2) != "bl")):
            return line.strip()
    return None

REFUSAL = re.compile("خطأ: ((?:ريسك٣٢-إ|ريسك٣٢|أرم٣٢|أرم٣٢-م٠): [^\n]*|«[^»]+» مش متاحة على الهدف ده[^\n]*)")


def not_rv32e(elf: str) -> "str | None":
    """The first ``.text`` word outside RV32E without M -- a register x16..x31 or a MUL/DIV -- or ``None``.

    QEMU's ``rv32e`` traps on both, but only on the paths a program happens to run; this reads every word.
    """
    data = open(elf, "rb").read()
    shoff, = struct.unpack_from("<I", data, 32)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 46)
    heads = [struct.unpack_from("<10I", data, shoff + i * shentsize) for i in range(shnum)]
    names = data[heads[shstrndx][4]:]
    for h in heads:
        if names[h[0]:names.index(b"\0", h[0])] != b".text":
            continue
        for off in range(h[4], h[4] + h[5] - 3, 4):
            w, = struct.unpack_from("<I", data, off)
            op, rd, rs1, rs2 = w & 0x7F, (w >> 7) & 31, (w >> 15) & 31, (w >> 20) & 31
            f3 = (w >> 12) & 7
            fields = {0x37: [rd], 0x17: [rd], 0x6F: [rd], 0x67: [rd, rs1], 0x13: [rd, rs1], 0x03: [rd, rs1],
                      0x63: [rs1, rs2], 0x23: [rs1, rs2], 0x33: [rd, rs1, rs2],
                      0x73: [rd] + ([rs1] if f3 in (1, 2, 3) else [])}.get(op)
            where = "%#x: %08x" % (h[3] + off - h[4], w)
            if fields is None:
                return where + " (opcode)"
            if op == 0x33 and (w >> 25) == 1:
                return where + " (M)"
            if any(r >= 16 for r in fields):
                return where + " (x16+)"
    return None


def normalise(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


class _Native(unittest.TestCase):
    ROW = ""
    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not cls.ROW:
            raise unittest.SkipTest("قاعدة")
        if not qemu(ROWS[cls.ROW][0]):
            raise unittest.SkipTest("مفيش %s" % ROWS[cls.ROW][0])
        if cls.ROW == "أرم٣٢-م٠" and not shutil.which("llvm-objdump"):
            raise unittest.SkipTest("مفيش llvm-objdump")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-native32-", ignore_cleanup_errors=True)
        compiler = os.environ.get("AIN")
        if compiler:
            cls._exe = compiler
            return
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, entry: str, target: str, out: str) -> "tuple[bool, str]":
        assert self._exe
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        return os.path.exists(out) and done.returncode == 0, done.stderr.decode("utf-8", "replace")

    def one(self, name: str, entry: str) -> "tuple[str, str]":
        assert self._tmp
        emulator, machine, _ = ROWS[self.ROW]
        base = os.path.join(self._tmp.name, "p%s" % hashlib.sha1(name.encode("utf-8")).hexdigest()[:12])
        # المرجع بيشتغل على المضيف: على ماك الصف الأصلي بتاعه، مش صورة ويندوز.
        ok, _ = self.build(entry, "ماك-arm64" if sys.platform == "darwin" else "arm64", base + ".exe")
        if not ok:
            return "skip", ""
        ok, err = self.build(entry, self.ROW, base + ".elf")
        if not ok:
            found = REFUSAL.search(err)
            if not found:
                return "differs", "بناء %s فشل من غير سطر رفض (كراش؟): %s" % (self.ROW, err[:400])
            return "refuses", found.group(1)
        if self.ROW == "ريسك٣٢-إ":
            outside = not_rv32e(base + ".elf")
            if outside:
                return "differs", "تعليمة برّه RV32E: " + outside
        if name in TOO_SLOW.get(self.ROW, ()):
            return "skip", ""
        if self.ROW == "أرم٣٢-م٠":
            outside = not_v6m(base + ".elf")
            if outside:
                return "differs", "تعليمة برّه ARMv6-M: " + outside
        ref = subprocess.run([base + ".exe"], capture_output=True, timeout=RUN_TIMEOUT)
        try:
            got = subprocess.run([qemu(emulator)] + machine + ["-kernel", base + ".elf", "-display", "none",
                                  "-serial", "null", "-monitor", "none",
                                  "-semihosting-config", "enable=on,target=native"],
                                 capture_output=True,
                                 timeout=RUN_TIMEOUT_M0 if self.ROW in ("أرم٣٢-م٠", "ريسك٣٢-إ") else RUN_TIMEOUT)
        except subprocess.TimeoutExpired:
            return "differs", "مهلة (وقوع)"
        want = EXPECTED_32[name][0] if name in EXPECTED_32 else normalise(ref.stdout)
        if (normalise(got.stdout) == want and normalise(got.stderr) == normalise(ref.stderr)
                and (got.returncode & 255) == (ref.returncode & 255)):
            return "agrees", ""
        return "differs", "rc %d/%d out %r err %r" % (got.returncode, ref.returncode, got.stdout[-160:],
                                                      got.stderr[-160:])

    def sweep(self, items: "list[tuple[str, str]]") -> "dict[str, list[str]]":
        tally: "dict[str, list[str]]" = {"agrees": [], "refuses": [], "differs": [], "skip": []}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for (name, _), (kind, detail) in zip(items, pool.map(lambda it: self.one(*it), items)):
                tally[kind].append(name if not detail else "%s: %s" % (name, detail))
        return tally

    def report(self, what: str, tally: "dict[str, list[str]]") -> None:
        print("\n%s على %s: اتفق %d، اترفض %d، اختلف %d" % (
            self.ROW, what, len(tally["agrees"]), len(tally["refuses"]), len(tally["differs"])))
        for line in tally["refuses"]:
            print("  رفض: " + line)

    def test_the_golden_corpus(self) -> None:
        tally = self.sweep(golden())
        self.report("المدوّنة", tally)
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), ROWS[self.ROW][2][0])

    def test_the_feature_suites(self) -> None:
        tally = self.sweep(suite_programs())
        self.report("الحزم", tally)
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), ROWS[self.ROW][2][1])


class NativeRiscv32(_Native):
    ROW = "ريسك٣٢"


class NativeRiscv32e(_Native):
    ROW = "ريسك٣٢-إ"


class NativeThumb2(_Native):
    ROW = "أرم٣٢"


class NativeArmv6m(_Native):
    ROW = "أرم٣٢-م٠"


del _Native

if __name__ == "__main__":
    unittest.main()
