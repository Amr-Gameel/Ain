"""ق-١١ على x64: تعليمات VMX في ``@تجميع`` — بايت ببايت زي LLVM.

عويس عايز يشغّل أنظمة تانية جوّاه بعدين (``EL2`` على arm64 و``VMX`` على x64). على arm64 ده بقى
موجود: ``hvc`` و``eret`` كانوا في المجمّع، وأسامي رجيسترات ``EL2`` كلها في جدول ق-١٩. الناقص كان
مجمّع x64: ``vmxon/vmclear/vmptrld/vmptrst`` بعنوان ذاكرة، و``vmread/vmwrite``، و``invept/invvpid``،
و``vmlaunch/vmresume/vmxoff/vmcall/vmfunc``.

الحَكَم: نفس السطور بتتجمّع بعين (جوّه دالة عارية، بين ``.quad`` علامتين) وبـ``clang`` بصيغة Intel،
والبايتات لازم تطلع زي بعض — بالرجيسترات الفوقانية (``REX``) والإزاحات. والتركيبة الغلط بتترفض.
"""

from __future__ import annotations

import os
import re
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

import pe_inspect  # noqa: E402
from test_stage1_asm import stage0_build  # noqa: E402
from test_sysregs import find_llvm  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
FENCE_A = 0x1122334455667788
FENCE_B = 0x8877665544332211

#: (عين، LLVM Intel) — نفس التعليمة بالصيغتين.
CASES = [
    ("vmcall", "vmcall"),
    ("vmlaunch", "vmlaunch"),
    ("vmresume", "vmresume"),
    ("vmxoff", "vmxoff"),
    ("vmfunc", "vmfunc"),
    ("vmxon [rax]", "vmxon qword ptr [rax]"),
    ("vmxon [r12 + 8]", "vmxon qword ptr [r12 + 8]"),
    ("vmclear [rbx]", "vmclear qword ptr [rbx]"),
    ("vmclear [r13]", "vmclear qword ptr [r13]"),
    ("vmptrld [rcx]", "vmptrld qword ptr [rcx]"),
    ("vmptrst [rdx + 16]", "vmptrst qword ptr [rdx + 16]"),
    ("vmread rax, rbx", "vmread rax, rbx"),
    ("vmread r8, r15", "vmread r8, r15"),
    ("vmread [rsi], rdi", "vmread qword ptr [rsi], rdi"),
    ("vmwrite rax, rbx", "vmwrite rax, rbx"),
    ("vmwrite r9, [r10]", "vmwrite r9, qword ptr [r10]"),
    ("invept rax, [rbx]", "invept rax, xmmword ptr [rbx]"),
    ("invvpid r11, [r12 + 16]", "invvpid r11, xmmword ptr [r12 + 16]"),
]


class VMX(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._llvm = find_llvm()
        if cls._llvm is None:
            raise unittest.SkipTest("مفيش clang")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-vmx-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, lines: list[str], name: str) -> subprocess.CompletedProcess:
        assert self._tmp and self._exe
        body = "\n".join("        " + l for l in [".quad 0x%x" % FENCE_A, *lines, ".quad 0x%x" % FENCE_B])
        src = ("@بدون_مقدمة\nعلى مسؤوليتي دالة كلهم() {\n    @تجميع(\"\"\"\n" + body + "\n    \"\"\")\n}\n\n"
               "دالة ابدأ() {\n    لو غلط { على مسؤوليتي { كلهم() } }\n}\n")
        path = os.path.join(self._tmp.name, name + ".عين")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(src)
        return subprocess.run([self._exe, "ابني", path, "--مكتبة", LIBRARY, "--هدف", "x64", "--ناتج",
                               os.path.join(self._tmp.name, name + ".exe")], capture_output=True, timeout=300)

    def ain_bytes(self, name: str) -> bytes:
        assert self._tmp
        with open(os.path.join(self._tmp.name, name + ".exe"), "rb") as handle:
            data = handle.read()
        for section in pe_inspect.parse_pe(data).sections:
            if section.name == ".text":
                text = data[section.pointer_to_raw_data: section.pointer_to_raw_data + section.size_of_raw_data]
                a = text.index(struct.pack("<Q", FENCE_A)) + 8
                return text[a: text.index(struct.pack("<Q", FENCE_B), a)]
        raise AssertionError("مفيش .text")

    def llvm_bytes(self, lines: list[str]) -> bytes:
        assert self._tmp
        clang, dump = self._llvm
        asm = os.path.join(self._tmp.name, "vmx.s")
        obj = os.path.join(self._tmp.name, "vmx.o")
        with open(asm, "w", encoding="ascii") as handle:
            handle.write(".intel_syntax noprefix\n.text\n" + "\n".join(lines) + "\n")
        subprocess.run([clang, "--target=x86_64-linux-gnu", "-c", asm, "-o", obj], check=True, capture_output=True)
        out = subprocess.run([dump, "-d", obj], check=True, capture_output=True).stdout.decode("utf-8")
        hexes = []
        for line in out.splitlines():
            m = re.match(r"\s+[0-9a-f]+:\s+((?:[0-9a-f]{2} )+)", line)
            if m:
                hexes += m.group(1).split()
        return bytes(int(h, 16) for h in hexes)

    def test_every_form_matches_llvm(self) -> None:
        done = self.build([a for a, _ in CASES], "كلهم")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        ours = self.ain_bytes("كلهم")
        for (ain, llvm) in CASES:
            with self.subTest(instruction=ain):
                want = self.llvm_bytes([llvm])
                self.assertTrue(ours.startswith(want), "%s: عين %s وLLVM %s" % (ain, ours[:len(want)].hex(), want.hex()))
                ours = ours[len(want):]
        self.assertEqual(ours, b"", "بايتات زيادة")

    def test_wrong_forms_are_refused(self) -> None:
        for bad in ("vmxon rax", "vmread eax, ebx", "vmwrite rax, ebx", "invept rax, rbx"):
            with self.subTest(line=bad):
                done = self.build([bad], "غلط")
                self.assertNotEqual(done.returncode, 0, bad)


if __name__ == "__main__":
    unittest.main()
