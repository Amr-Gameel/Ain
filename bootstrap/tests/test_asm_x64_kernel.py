"""ق-٤١ (عويس): تعليمات نواة x64 في ``@تجميع`` — بايت ببايت زي LLVM.

نواة عويس على س٦٤ كانت بتكتب دول بـ``.byte``: ``lock`` و``cmpxchg``/``xadd``/``xchg`` بذاكرة، و``fs:``/``gs:`` في
العناوين، وتحميل القطاعات برجيستر ١٦ بت، و``retfq``، و``xsetbv``/``xgetbv``، و``bt``/``bts``/``btr``/``btc``،
والتفرّع المشروط لدالة.

الحَكَم نفس حَكَم ``test_vmx``: السطور بتتجمّع بعين جوّه دالة عارية بين علامتين، وبـ``clang`` بصيغة Intel،
والبايتات لازم تطلع زي بعض. وللي LLVM بيختار له ترميز تاني **مكافئ** (بادئة ``66`` على نقل القطاعات — المعالج
بياخد الـ١٦ اللي تحت في الحالتين — و``push fs`` اللي LLVM بيخليها ١٦ بت) البايتات مكتوبة هنا من دليل Intel.
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_vmx  # noqa: E402
from test_stage1_asm import stage0_build  # noqa: E402

LIBRARY = test_vmx.LIBRARY

#: نفس السطر بالصيغتين (صيغة عين هي صيغة Intel هنا).
SAME = [
    "lock cmpxchg qword ptr [rdi], rsi",
    "lock cmpxchg dword ptr [rdi], esi",
    "lock cmpxchg byte ptr [r9 + 4], cl",
    "cmpxchg qword ptr [rdi], rsi",
    "cmpxchg rdx, rsi",
    "lock xadd qword ptr [rdi], rax",
    "xadd dword ptr [rdi], eax",
    "xchg qword ptr [rdi], rax",
    "xchg byte ptr [rdi], al",
    "xchg dword ptr [r12 + rax*4 + 8], r10d",
    "lock inc qword ptr [rdi]",
    "lock dec dword ptr [rdi]",
    "lock add qword ptr [rdi], rax",
    "lock or dword ptr [rdi], 1",
    "lock bts qword ptr [rdi], 3",
    "mov rax, qword ptr gs:[0]",
    "mov qword ptr gs:[8], rax",
    "mov rax, qword ptr gs:[rdi + 16]",
    "mov rax, qword ptr fs:[0]",
    "mov eax, dword ptr gs:[0x10]",
    "add rax, qword ptr gs:[24]",
    "mov r15, qword ptr gs:[r8 + r9*8 + 0x100]",
    "retfq",
    "xsetbv",
    "xgetbv",
    "bt rax, 5",
    "bts rax, 5",
    "btr rax, 5",
    "btc rax, 1",
    "bts eax, ecx",
    "bts qword ptr [rdi], rax",
    "bt dword ptr [rsi + 4], 31",
    "btr r11, r12",
    "rdfsbase rax",
    "rdgsbase r9",
    "wrfsbase rax",
    "wrgsbase r10",
    "xsave [rdi]",
    "xrstor [rdi]",
    "stosq",
    "movsb",
]

#: ترميز مكافئ غير اللي LLVM بيختاره: (السطر، البايتات من دليل Intel).
FIXED = [
    ("mov ds, ax", "8ed8"),
    ("mov es, ax", "8ec0"),
    ("mov ss, ax", "8ed0"),
    ("mov fs, ax", "8ee0"),
    ("mov gs, ax", "8ee8"),
    ("mov ax, ds", "668cd8"),
    ("push fs", "0fa0"),
    ("push gs", "0fa8"),
    ("pop fs", "0fa1"),
    ("pop gs", "0fa9"),
]

#: التفرّع المشروط لدالة: `0F 84 rel32` و`0F 85 rel32` بين علامتين، والهدف الدالة «تانية».
JUMP = """دالة تانية() {}

@بدون_مقدمة
على مسؤوليتي دالة كلهم() {
    @تجميع(\"\"\"
        .quad 0x%x
        jz تانية
        jne تانية
        .quad 0x%x
    \"\"\")
}

دالة ابدأ() {
    لو غلط { على مسؤوليتي { كلهم() } }
    تانية()
}
""" % (test_vmx.FENCE_A, test_vmx.FENCE_B)


class X64KernelAsm(test_vmx.VMX):
    """بيورث البناء والقراية من ``VMX``؛ اختباراته هو بتاعته."""

    test_every_form_matches_llvm = None  # type: ignore[assignment]
    test_wrong_forms_are_refused = None  # type: ignore[assignment]

    @classmethod
    def setUpClass(cls) -> None:
        import shutil
        import tempfile

        cls._llvm = test_vmx.find_llvm()
        if cls._llvm is None:
            raise unittest.SkipTest("مفيش clang")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-asm-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        if os.environ.get("AIN"):
            shutil.copy(os.environ["AIN"], exe)
        else:
            ok, text = stage0_build(test_vmx.ENTRY, exe)
            if not ok:
                raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe

    def test_every_new_form_matches_llvm(self) -> None:
        done = self.build(SAME, "تعليمات")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        ours = self.ain_bytes("تعليمات")
        for line in SAME:
            with self.subTest(instruction=line):
                want = self.llvm_bytes([line])
                self.assertTrue(ours.startswith(want), "%s: عين %s وLLVM %s" % (line, ours[:len(want)].hex(), want.hex()))
                ours = ours[len(want):]
        self.assertEqual(ours, b"", "بايتات زيادة")

    def test_segment_forms_have_the_manual_bytes(self) -> None:
        done = self.build([line for line, _ in FIXED], "قطاعات")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertEqual(self.ain_bytes("قطاعات").hex(), "".join(code for _, code in FIXED))

    def test_lock_needs_a_memory_operand(self) -> None:
        for bad in ("lock add rax, rcx", "lock nop", "cmpxchg qword ptr [rdi], 5", "bts al, 1", "bt rax, 64",
                    "mov rax, qword ptr es:[0]"):
            with self.subTest(line=bad):
                done = self.build([bad], "غلط")
                self.assertNotEqual(done.returncode, 0, bad)

    def test_a_conditional_jump_reaches_a_function(self) -> None:
        """كان بيترفض: «التفرّع المشروط بيروح للافتة جوه البلوك بس». الرابط بيملا `rel32` زي `jmp`."""
        assert self._tmp and self._exe
        source = os.path.join(self._tmp.name, "قفز.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(JUMP)
        out = os.path.join(self._tmp.name, "قفز.exe")
        done = subprocess.run([self._exe, "ابني", source, "--مكتبة", LIBRARY, "--هدف", "x64", "--ناتج", out],
                              capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        code = self.ain_bytes("قفز")
        self.assertEqual(len(code), 12)
        self.assertEqual((code[0:2], code[6:8]), (b"\x0f\x84", b"\x0f\x85"))
        first, second = struct.unpack_from("<i", code, 2)[0], struct.unpack_from("<i", code, 8)[0]
        # الاتنين لنفس العنوان: التاني بعد الأول بست بايتات. ومش صفر — الحقل اترقّع بعنوان الدالة.
        self.assertEqual(first - second, 6)
        self.assertNotEqual(first, 0)


if __name__ == "__main__":
    unittest.main()
