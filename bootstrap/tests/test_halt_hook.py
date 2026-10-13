"""``نظام.عند_الوقف`` outside native Linux (spec ٠٧ §8; ``مترجم/خطة-اللوحات.md`` W-11).

The hook was Linux-only: a built-in that stores the function, and a ``__ain_halt`` between the trap and
``__ain_panic``.  Nothing in that design is about Linux, so every row that has a trap routine of its own
now takes it, and the rest still refuse by name:

==========================  ==========================================================================
row                         judge
==========================  ==========================================================================
``ماك-arm64`` (native)      the program is run here
``سي-ماك-arm64``            ``clang`` builds the C, the program is run here
``arm64`` (Windows PE)      the image is run under ``bootstrap/إقلاع_ماك/pe_run`` (a PE loader over a
                            kernel32 shim) -- the compiler's own runtime, but **not** Windows itself
``x64`` (Windows PE)        built only; ``llvm-objdump`` shows the hook called with the address of the
                            ``نص`` pair in ``rcx`` under 32 bytes of shadow space (never run)
boards, native 32-bit       ``عين شغّل --لوحة`` under QEMU (``lm3s6965evb`` and ``sifive_e``)
``ريسك٦٤``, ``واسم٣٢``,      refused by name
``x64`` freestanding
==========================  ==========================================================================

The freestanding arm64 row is judged in ``test_kernel_qemu.HaltHook``, and native Linux in
``test_elf_shared`` as before.

In every row the order is the Linux one: the hook receives the whole message
(``ملف:سطر:عمود: السبب``) first, then the trap writes its line and the program exits with 3.
"""

from __future__ import annotations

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

from test_c32_corpus import qemu  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BRIDGE = os.path.join(BOOTSTRAP, "إقلاع_ماك")
MAC = sys.platform == "darwin" and os.uname().machine == "arm64"

#: The hook prints what it was handed, cut after the last ": " so no path is compared.  The padding
#: constant only moves ``.data`` off the last 16 KiB page of ``.text`` -- ``pe_run`` refuses an image
#: whose writable section shares a host page with code, and a small program's does.
PROGRAM = """\
هات نظام

خلي حشو: [٤٠٠٠٠]ط٨ = [٧؛ ٤٠٠٠٠]

دالة عند_الوقفة(رسالة: نص) {
    خلي ش = رسالة.بايتات()
    حط بداية: مقاس = ٠
    حط ي: مقاس = ٠
    طول ما ي + ١ < ش.طول {
        لو ش[ي] == ب':' و ش[ي + ١] == ب' ' { بداية = ي + ٢ }
        ي += ١
    }
    اطبع("الخطّاف: {ش.طول - بداية} بايت من {ش.طول}")
}

دالة ابدأ() {
    اطبع("قبل {حشو[٥]}")
    نظام.عند_الوقف(عند_الوقفة)
    حط أ: [٣]ص٦٤ = [١، ٢، ٣]
    حط ي: مقاس = ٢
    ي += ٢
    اطبع("{أ[ي]}")
    اطبع("مش المفروض نوصل هنا")
}
"""

#: "فهرس بره المدى" is 26 bytes; the whole message is ``<file>:22:12: `` longer.
REASON = "فهرس بره المدى"


def objdump() -> "str | None":
    return shutil.which("llvm-objdump") or next(
        (p for p in ("/opt/homebrew/opt/llvm/bin/llvm-objdump", "/usr/local/opt/llvm/bin/llvm-objdump")
         if os.path.isfile(p)), None)


class HaltHook(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe = ""
    _src = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-halt-hook-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._src = os.path.join(cls._tmp.name, "وقف.عين")
        with open(cls._src, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def ain(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([self._exe, *args], capture_output=True, timeout=600)

    def build(self, target: str, name: str) -> str:
        assert self._tmp
        out = os.path.join(self._tmp.name, name)
        done = self.ain("ابني", self._src, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return out

    def check_run(self, argv: "list[str]") -> None:
        """The hook saw the message before the trap line was written, and the exit code is the trap's."""
        done = subprocess.run(argv, capture_output=True, timeout=120)
        out = done.stdout.decode("utf-8").replace("\r\n", "\n")
        err = done.stderr.decode("utf-8").replace("\r\n", "\n")
        whole = len("وقف.عين:22:12: ".encode("utf-8")) + len(REASON.encode("utf-8"))
        lines = (out + err).splitlines()
        self.assertEqual(done.returncode, 3, out + err)
        self.assertEqual(lines[0], "قبل 7", out + err)
        self.assertIn("الخطّاف: %d بايت من %d" % (len(REASON.encode("utf-8")), whole), lines, out + err)
        self.assertTrue(any(line.endswith("وقف.عين:22:12: " + REASON) for line in lines), out + err)
        self.assertNotIn("مش المفروض نوصل هنا", out + err)

    @unittest.skipUnless(MAC, "على ماك arm64 بس")
    def test_native_mac(self) -> None:
        exe = self.build("ماك-arm64", "وقف_ماك")
        self.check_run([exe])

    @unittest.skipUnless(MAC and shutil.which("clang"), "على ماك arm64 وفيه clang بس")
    def test_the_c_path_on_mac(self) -> None:
        assert self._tmp
        c = self.build("سي-ماك-arm64", "وقف_سي.c")
        exe = os.path.join(self._tmp.name, "وقف_سي")
        built = subprocess.run(["clang", "-O1", "-w", c, "-o", exe], capture_output=True, timeout=300)
        self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[:3000])
        self.check_run([exe])

    @unittest.skipUnless(MAC and shutil.which("clang"), "محمّل PE بتاع إقلاع ماك بس")
    def test_the_windows_arm64_image_under_the_pe_loader(self) -> None:
        """Not Windows: the image's own ``__ain_trap``/``__ain_halt``/``__ain_panic`` over a kernel32 shim."""
        assert self._tmp
        pe_run = os.path.join(self._tmp.name, "pe_run")
        built = subprocess.run(["clang", "-O2", "-w", "-o", pe_run, os.path.join(BRIDGE, "pe_run.c"),
                                os.path.join(BRIDGE, "k32.c")], capture_output=True, timeout=300)
        self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[:3000])
        self.check_run([pe_run, self.build("arm64", "وقف_ويندوز.exe")])

    def test_the_windows_x64_image_passes_the_text_by_address(self) -> None:
        """``__ain_halt`` on Windows x64, read back with a disassembler we did not write.

        ``نص`` is 16 bytes, so Microsoft's convention passes its address: the pair is pushed (length above
        pointer), 40 bytes are reserved (32 of shadow space, 8 to realign), and ``rcx`` gets ``rsp+40``.
        """
        tool = objdump()
        if tool is None:
            self.skipTest("مفيش llvm-objdump")
        exe = self.build("x64", "وقف_x64.exe")
        text = subprocess.run([tool, "-d", "--no-show-raw-insn", exe], capture_output=True,
                              timeout=120).stdout.decode("utf-8", "replace")
        ops = [" ".join(line.split("\t")[1:]).strip() for line in text.splitlines() if "\t" in line]
        want = ["pushq %rdx", "pushq %rcx", "subq $0x28, %rsp"]
        at = next((i for i in range(len(ops) - 12) if ops[i:i + 3] == want), None)
        self.assertIsNotNone(at, "مفيش __ain_halt بالشكل المتوقع")
        body = ops[at + 3:at + 13]
        self.assertTrue(body[0].startswith("leaq") and body[0].split("#")[0].strip().endswith("(%rip), %rax"), body)
        self.assertEqual(body[1:3], ["movq (%rax), %rax", "testq %rax, %rax"], body)
        self.assertTrue(body[3].startswith("je "), body)
        self.assertEqual(body[4:9], ["leaq 0x28(%rsp), %rcx", "callq *%rax", "addq $0x28, %rsp",
                                     "popq %rcx", "popq %rdx"], body)
        self.assertTrue(body[9].startswith("jmp "), body)

    @unittest.skipUnless(qemu("qemu-system-arm") and qemu("qemu-system-riscv32"), "QEMU not installed")
    def test_the_boards(self) -> None:
        # نفس البرنامج من غير الحشو: رام `sifive_e` ١٦ ك.
        assert self._tmp
        small = os.path.join(self._tmp.name, "لوحة", "وقف.عين")
        os.makedirs(os.path.dirname(small))
        with open(small, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM.replace("[٤٠٠٠٠]ط٨ = [٧؛ ٤٠٠٠٠]", "[٨]ط٨ = [٧؛ ٨]"))
        for board in ("lm3s6965evb", "sifive_e"):
            with self.subTest(board):
                self.check_run([self._exe, "شغّل", small, "--مكتبة", LIBRARY, "--لوحة", board])

    def test_the_rows_without_it_refuse_by_name(self) -> None:
        assert self._tmp
        out = os.path.join(self._tmp.name, "مرفوض")
        cases = [
            (["--هدف", "ريسك٦٤"], "خطأ: ريسك٦٤: دالة مدمجة مش متغطّاة — ركب_خطاف_الوقف_خام"),
            (["--هدف", "واسم٣٢"], "خطأ: واسم: دالة مدمجة صنفها لسه — ركب_خطاف_الوقف_خام"),
        ]
        for flags, expected in cases:
            with self.subTest(flags[-1]):
                done = self.ain("ابني", self._src, "--مكتبة", LIBRARY, *flags, "--ناتج", out)
                self.assertEqual(done.returncode, 1)
                self.assertEqual(done.stderr.decode("utf-8", "replace").strip(), expected)
        kernel = os.path.join(self._tmp.name, "نواة_x64.عين")
        with open(kernel, "w", encoding="utf-8", newline="\n") as handle:
            handle.write('هات نظام\n\nدالة خ(رسالة: نص) { _ = رسالة }\n\n'
                         '@تصدير @اسم("_start")\nدالة بداية() {\n    نظام.عند_الوقف(خ)\n}\n')
        done = self.ain("ابني", kernel, "--مكتبة", LIBRARY, "--هدف", "x64", "--من_غير_نظام", "--ناتج", out)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stderr.decode("utf-8", "replace").strip(),
                         "خطأ: «نظام.عند_الوقف» على «x64» من غير نظام لسه")


if __name__ == "__main__":
    unittest.main()
