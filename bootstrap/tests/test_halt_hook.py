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

``وقّف``/``اتأكد`` with a message of their own take the same road (they used to write their line and exit
without the hook on every row that has an output device): native macOS at ``-O0`` and ``-O1``, the C path,
the Windows arm64 image under ``pe_run`` and the two boards are run; ``x64`` and Linux are built and the
halt site is read back with ``llvm-objdump``.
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

#: ``وقّف``/``اتأكد`` with a message of their own.  They never went through ``__ain_trap``: the site writes
#: ``ملف:سطر:عمود: `` and the message piece by piece and calls ``__ain_panic``, so the hook was skipped on
#: every row with an output device.  Now the pieces are handed to ``نظام.وقفة_ضيف`` first and the hook gets
#: the whole line.  ``{halt}`` is the halting statement; the hook prints exactly what it was given.
MESSAGE_PROGRAM = """\
هات نظام

خلي حشو: [٤٠٠٠٠]ط٨ = [٧؛ ٤٠٠٠٠]

دالة عند_الوقفة(رسالة: نص) {{
    اطبع("الخطّاف: [{{رسالة}}]")
}}

دالة ابدأ() {{
    اطبع("قبل {{حشو[٥]}}")
    نظام.عند_الوقف(عند_الوقفة)
    حط عدد: ص٦٤ = ٤٠
    عدد += ٢
    {halt}
    اطبع("مش المفروض نوصل هنا")
}}
"""

#: name -> (the halting statement on line 14, its column, the message both the hook and the trap line carry).
MESSAGE_HALTS = {
    "ثابت": ('وقّف("خلاص كده")', 5, "خلاص كده"),
    "بحشو": ('وقّف("العدد {عدد} مش {عدد + ١:x}")', 5, "العدد 42 مش 2b"),
    "اتأكد": ('اتأكد(عدد == ٤١، "كنت مستني ٤١ ولقيت {عدد}")', 5, "كنت مستني ٤١ ولقيت 42"),
}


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

    def message_source(self, name: str, small: bool = False) -> str:
        """The program for one entry of ``MESSAGE_HALTS``, in a directory of its own (so it is ``رسالة.عين``)."""
        assert self._tmp
        folder = os.path.join(self._tmp.name, "رسالة_%s%s" % (name, "_صغير" if small else ""))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "رسالة.عين")
        text = MESSAGE_PROGRAM.format(halt=MESSAGE_HALTS[name][0])
        if small:
            text = text.replace("[٤٠٠٠٠]ط٨ = [٧؛ ٤٠٠٠٠]", "[٨]ط٨ = [٧؛ ٨]")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def check_message_run(self, name: str, argv: "list[str]") -> None:
        """The hook was handed ``ملف:سطر:عمود: الرسالة`` whole, the same line went to stderr, exit code 3."""
        done = subprocess.run(argv, capture_output=True, timeout=120)
        out = done.stdout.decode("utf-8").replace("\r\n", "\n")
        err = done.stderr.decode("utf-8").replace("\r\n", "\n")
        _, column, message = MESSAGE_HALTS[name]
        line = "رسالة.عين:14:%d: %s" % (column, message)
        lines = (out + err).splitlines()
        self.assertEqual(done.returncode, 3, out + err)
        self.assertEqual(lines[0], "قبل 7", out + err)
        self.assertIn("الخطّاف: [%s]" % line, lines, out + err)
        self.assertIn(line, lines, out + err)
        self.assertNotIn("مش المفروض نوصل هنا", out + err)

    def build_message(self, name: str, target: str, out_name: str, *flags: str) -> str:
        assert self._tmp
        out = os.path.join(self._tmp.name, out_name)
        done = self.ain("ابني", self.message_source(name), "--مكتبة", LIBRARY, "--هدف", target, *flags, "--ناتج", out)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return out

    @unittest.skipUnless(MAC, "على ماك arm64 بس")
    def test_a_halt_with_a_message_reaches_the_hook_on_native_mac(self) -> None:
        """``وقّف``/``اتأكد`` برسالة: the direct backend (``-O0``) and the LIR (``-O1``)."""
        for name in MESSAGE_HALTS:
            for flags in ((), ("-O1",)):
                with self.subTest(name=name, flags=flags):
                    exe = self.build_message(name, "ماك-arm64", "رسالة_ماك_%s_%d" % (name, len(flags)), *flags)
                    self.check_message_run(name, [exe])

    @unittest.skipUnless(MAC and shutil.which("clang"), "على ماك arm64 وفيه clang بس")
    def test_a_halt_with_a_message_reaches_the_hook_on_the_c_path(self) -> None:
        assert self._tmp
        for name in MESSAGE_HALTS:
            with self.subTest(name=name):
                c = self.build_message(name, "سي-ماك-arm64", "رسالة_سي_%s.c" % name)
                exe = os.path.join(self._tmp.name, "رسالة_سي_%s" % name)
                built = subprocess.run(["clang", "-O1", "-w", c, "-o", exe], capture_output=True, timeout=300)
                self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[:3000])
                self.check_message_run(name, [exe])

    @unittest.skipUnless(MAC and shutil.which("clang"), "محمّل PE بتاع إقلاع ماك بس")
    def test_a_halt_with_a_message_reaches_the_hook_in_the_windows_arm64_image(self) -> None:
        assert self._tmp
        pe_run = os.path.join(self._tmp.name, "pe_run_رسالة")
        built = subprocess.run(["clang", "-O2", "-w", "-o", pe_run, os.path.join(BRIDGE, "pe_run.c"),
                                os.path.join(BRIDGE, "k32.c")], capture_output=True, timeout=300)
        self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[:3000])
        for name in MESSAGE_HALTS:
            with self.subTest(name=name):
                self.check_message_run(name, [pe_run, self.build_message(name, "arm64", "رسالة_ويندوز_%s.exe" % name)])

    @unittest.skipUnless(qemu("qemu-system-arm") and qemu("qemu-system-riscv32"), "QEMU not installed")
    def test_a_halt_with_a_message_reaches_the_hook_on_the_boards(self) -> None:
        for name in MESSAGE_HALTS:
            small = self.message_source(name, small=True)
            for board in ("lm3s6965evb", "sifive_e"):
                with self.subTest(name=name, board=board):
                    self.check_message_run(name, [self._exe, "شغّل", small, "--مكتبة", LIBRARY, "--لوحة", board])

    def test_the_rows_that_cannot_be_run_here_call_the_message_hook(self) -> None:
        """``x64`` (Windows and Linux) and Linux arm64: built, and the halt site read back with ``llvm-objdump``.

        Nothing here runs these images, and they carry no symbol table, so what is checked is the shape of
        the calls: somewhere the same routine is called twice (``نظام.وقفة_ضيف``: the position prefix, then
        the text), then a second routine once (``نظام.وقفة_نادي``), then a third twice (the two writes to
        the error stream).  The same program without ``نظام.عند_الوقف`` has no such run of calls -- that
        build is the control.
        """
        assert self._tmp
        tool = objdump()
        if tool is None:
            self.skipTest("مفيش llvm-objdump")

        def halts_through_the_hook(exe: str) -> bool:
            text = subprocess.run([tool, "-d", "--no-show-raw-insn", exe], capture_output=True,
                                  timeout=120).stdout.decode("utf-8", "replace")
            calls = []
            for line in text.splitlines():
                parts = line.split("\t")
                if len(parts) >= 3 and parts[1].strip() in ("callq", "bl"):
                    calls.append(parts[2].strip())
            return any(a == b and d == e and len({a, c, d}) == 3
                       for a, b, c, d, e in zip(calls, calls[1:], calls[2:], calls[3:], calls[4:]))

        plain = os.path.join(self._tmp.name, "من_غير_خطاف", "رسالة.عين")
        os.makedirs(os.path.dirname(plain), exist_ok=True)
        with open(plain, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(MESSAGE_PROGRAM.format(halt=MESSAGE_HALTS["ثابت"][0]).replace(
                "    نظام.عند_الوقف(عند_الوقفة)\n", ""))
        for target, suffix in (("x64", ".exe"), ("لينكس-x64", ""), ("لينكس-arm64", "")):
            with self.subTest(target):
                hooked = self.build_message("ثابت", target, "رسالة_%s%s" % (target, suffix))
                self.assertTrue(halts_through_the_hook(hooked), "مفيش نداءين لمسودة الوقفة وبعدهم نداء الخطّاف")
                control = os.path.join(self._tmp.name, "تحكم_%s%s" % (target, suffix))
                done = self.ain("ابني", plain, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", control)
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
                self.assertFalse(halts_through_the_hook(control), "الحَكَم بيشوف الشكل ده في برنامج من غير خطّاف")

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
