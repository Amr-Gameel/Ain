"""Global variables and ``@محلي_للخيط`` variables in DWARF.

``--معلومات_تصحيح`` described parameters and locals only: a debugger could not show a top-level ``حط`` at all, and a
per-thread variable was the item ``خطة-الخيوط.md`` had left as «مؤجّل».  Every global the program reaches is now a
``DW_TAG_variable`` under the unit -- its name as written, its linkage name (``وحدة.اسم``), its type (any type, see
``test_dwarf_types``) and where it lives:

* an ordinary global: ``DW_OP_addr`` of its symbol, on every row, at any optimisation level (the place is fixed);
* per-thread on Linux: ``DW_OP_const8u <offset in the PT_TLS template>, DW_OP_GNU_push_tls_address`` -- the form
  gdb resolves for the thread it is stopped in;
* per-thread on macOS: ``DW_OP_const8u <the image's one TLV descriptor>, DW_OP_form_tls_address,
  DW_OP_plus_uconst <offset>`` -- lldb reads the descriptor's key and finds that thread's block;
* per-thread on Windows: no DIE (there is no DWARF form a debugger there resolves) -- absent, not wrong.

The judges, none of them ours:

1. ``llvm-dwarfdump --verify`` on Mach-O, ELF and PE (arm64 and x64) and the Owais side file.
2. **The address is the variable**: the bytes at each ``DW_OP_addr`` in the image file (found through the image's
   own segment/section headers) are the variable's initial value; and the bytes at each per-thread offset in the
   ``PT_TLS`` template (ELF) or the ``__thread_data`` section (Mach-O) are that variable's initial value, and the
   Mach-O descriptor address is an entry of ``__thread_vars``.
3. **lldb, live on macOS**, stopped inside a function running on a second thread: the globals have their current
   values, and the per-thread variable reads 9000 on the worker thread and 1234 on the main thread.  Only with
   Developer Mode on.  (gdb on Linux needs a Linux machine: not run here.)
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

import pe_inspect  # noqa: E402
from test_dwarf_mac import developer_mode  # noqa: E402
from test_dwarf_types import parse_dies, tool  # noqa: E402
from test_owais_format import read as read_owais  # noqa: E402
from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")

GLOBALS = """\
نوع نقطة {
    س: ص٣٢
    ص: ص٣٢
}

حط عدّاد: ص٦٤ = ١٠٠
خلي ثابتة: ط٣٢ = 0xCAFE
حط مكان: نقطة = نقطة { س: ٧، ص: -٩ }
"""

# نفس العوام، ومعاهم متغيرين لكل خيط وخيط تاني بيكتب نسخته.
PROGRAM = """\
هات من نظام.مضيف { مضيف_احجز_مكدس، مضيف_سيب_مكدس، مضيف_اعمل_خيط، مضيف_استنى_خيط }

""" + GLOBALS + """
@محلي_للخيط
حط لكل_خيط: ص٦٤ = ٥٥٥

@محلي_للخيط
حط تاني_خيط: ط٣٢ = ٧٧٧

دالة جوه_الخيط(): ص٦٤ {
    خلي قبل = لكل_خيط
    رجّع قبل + (تاني_خيط زي ص٦٤)
}

دالة شغل_الخيط(كتلة: *فاضي) {
    _ = كتلة
    لكل_خيط = ٩٠٠٠
    تاني_خيط = ٤٢
    عدّاد += جوه_الخيط()
}

دالة ابدأ() {
    لكل_خيط = ١٢٣٤
    عدّاد += ١
    مكان.س += ١
    حط كلمة: ط٣٢ = ٠
    حط فاضي_: [١]بايت = [٠]
    خلي مكدس = مضيف_احجز_مكدس(١٠٤٨٥٧٦) والا فاضي_[..٠]
    على مسؤوليتي {
        خلي خ = مضيف_اعمل_خيط(شغل_الخيط، ٠ زي *فاضي، مكدس، ١٠٤٨٥٧٦، مفيش، &كلمة) والا |غ| {
            اطبع("الخيط ما اتعملش: {غ}")
            رجّع
        }
        مضيف_استنى_خيط(خ، &كلمة)
    }
    لو مكدس.طول > ٠ { مضيف_سيب_مكدس(مكدس) }
    اطبع("{عدّاد} {لكل_خيط} {تاني_خيط} {ثابتة} {مكان.س}")
}
"""
OUTPUT = "9143 1234 777 51966 8\n"

OWAIS = GLOBALS + """
دالة ابدأ() {
    عدّاد += ١
    مكان.س += ١
    اطبع("{عدّاد} {ثابتة} {مكان.س}")
}
"""

ROWS = {
    "mac": (PROGRAM, ["--هدف", "ماك-arm64"]),
    # من غير تضمين: lldb بيقف في `جوه_الخيط` نفسها (من c00ec32 المحلي للخيط على المسار المنخفض، فالدالة بتتضمّن).
    "mac-o1": (PROGRAM, ["--هدف", "ماك-arm64", "-O1", "--من_غير", "التضمين"]),
    "linux-arm64": (PROGRAM, ["--هدف", "لينكس-arm64"]),
    "linux-x64": (PROGRAM, ["--هدف", "لينكس-x64"]),
    "pe-arm64": (PROGRAM, ["--هدف", "arm64"]),
    "pe-x64": (PROGRAM, ["--هدف", "x64"]),
    "owais": (OWAIS, ["--هدف", "عويس-arm64"]),
}

# الاسم زي ما اتكتب → (اسم الربط من غير الوحدة، بايتات قيمته الأولى).
INITIAL = {
    "عدّاد": ("عداد", struct.pack("<q", 100)),
    "ثابتة": ("ثابتة", struct.pack("<I", 0xCAFE)),
    "مكان": ("مكان", struct.pack("<ii", 7, -9)),
}
PER_THREAD = {
    "لكل_خيط": struct.pack("<q", 555),
    "تاني_خيط": struct.pack("<I", 777),
}


def elf_segments(data: bytes) -> "list[tuple[int, int, int, int]]":
    """(النوع، العنوان، الإزاحة في الملف، الحجم في الملف) لكل مقطع في ELF64."""
    phoff, = struct.unpack_from("<Q", data, 32)
    phentsize, phnum = struct.unpack_from("<HH", data, 54)
    out = []
    for i in range(phnum):
        p_type, _flags, p_offset, p_vaddr, _pa, p_filesz = struct.unpack_from("<IIQQQQ", data, phoff + phentsize * i)
        out.append((p_type, p_vaddr, p_offset, p_filesz))
    return out


def macho_sections(data: bytes) -> "dict[str, tuple[int, int, int]]":
    """اسم القسم → (العنوان، الحجم، الإزاحة في الملف) من أوامر `LC_SEGMENT_64`."""
    ncmds, = struct.unpack_from("<I", data, 16)
    at = 32
    out = {}
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", data, at)
        if cmd == 0x19:
            nsects, = struct.unpack_from("<I", data, at + 64)
            for s in range(nsects):
                base = at + 72 + 80 * s
                name = data[base:base + 16].rstrip(b"\0").decode("ascii")
                addr, length, offset = struct.unpack_from("<QQI", data, base + 32)
                out[name] = (addr, length, offset)
        at += size
    return out


PROBE = """\
import lldb


def read(thread, name):
    for frame in thread:
        if (frame.GetFunctionName() or "").startswith("g."):
            return frame.FindValue(name, lldb.eValueTypeVariableGlobal)
    return lldb.SBValue()


def probe(debugger, command, result, internal):
    process = debugger.GetSelectedTarget().GetProcess()
    here = process.GetSelectedThread()
    place = read(here, "مكان")
    print("GLOBALS", read(here, "عدّاد").GetValueAsSigned(), read(here, "ثابتة").GetValueAsUnsigned(),
          place.GetChildMemberWithName("س").GetValueAsSigned(), place.GetChildMemberWithName("ص").GetValueAsSigned())
    print("HERE", read(here, "لكل_خيط").GetValueAsSigned(), read(here, "تاني_خيط").GetValueAsUnsigned())
    main = [t for t in process if t.GetIndexID() == 1][0]
    print("MAIN", read(main, "لكل_خيط").GetValueAsSigned(), read(main, "تاني_خيط").GetValueAsUnsigned())


def __lldb_init_module(debugger, internal):
    debugger.HandleCommand("command script add -f probe.probe probe")
"""


class DwarfGlobals(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    images: "dict[str, bytes]" = {}
    units: "dict[str, dict]" = {}

    @classmethod
    def setUpClass(cls) -> None:
        cls.dump = tool("llvm-dwarfdump")
        if not cls.dump:
            raise unittest.SkipTest("مفيش llvm-dwarfdump")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-dwarf-globals-", ignore_cleanup_errors=True)
        d = cls._tmp.name
        cls.native = os.path.join(d, "عين")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])
        cls.images, cls.units, cls.files = {}, {}, {}
        for row, (program, target) in ROWS.items():
            os.makedirs(os.path.join(d, row))
            with open(os.path.join(d, row, "g.عين"), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(program)
            done = subprocess.run([cls.native, "ابني", "g.عين", "--مكتبة", LIBRARY, *target, "--من_غير_مخزن",
                                   "--معلومات_تصحيح", "--ناتج", "g"], capture_output=True, timeout=600,
                                  cwd=os.path.join(d, row))
            if done.returncode != 0:
                raise AssertionError(row + ": " + done.stderr.decode("utf-8", "replace")[-3000:])
            image = os.path.join(d, row, "g")
            with open(image, "rb") as handle:
                cls.images[row] = handle.read()
            cls.files[row] = image + ".dwarf" if row == "owais" else image
            text = subprocess.run([cls.dump, "--debug-info", cls.files[row]], capture_output=True,
                                  timeout=120).stdout.decode("utf-8", "replace")
            cls.units[row] = parse_dies(text)[0]

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def path(self, *names: str) -> str:
        assert self._tmp
        return os.path.join(self._tmp.name, *names)

    def variables(self, row: str) -> "dict[str, dict]":
        """متغيرات الوحدة (مش اللي جوّه الدوال) اللي من ملف الاختبار: الاسم المكتوب → خصائص الـDIE."""
        out = {}
        for die in self.units[row]["children"]:
            a = die["attrs"]
            if die["tag"] == "DW_TAG_variable" and a.get("DW_AT_linkage_name", "").startswith('"g.'):
                out[a["DW_AT_name"].strip('"')] = a
        return out

    def file_offset(self, row: str, address: int) -> int:
        data = self.images[row]
        if row.startswith("linux"):
            for p_type, va, offset, size in elf_segments(data):
                if p_type == 1 and va <= address < va + size:
                    return offset + address - va
        elif row.startswith("mac"):
            for addr, length, offset in macho_sections(data).values():
                if offset and addr <= address < addr + length:
                    return offset + address - addr
        elif row.startswith("pe"):
            image = pe_inspect.parse_pe(data)
            rva = address - image.optional.image_base
            for s in image.sections:
                if s.virtual_address <= rva < s.virtual_address + s.size_of_raw_data:
                    return s.pointer_to_raw_data + rva - s.virtual_address
        else:
            for offset, va, size, _perm in read_owais(data)["sections"]:
                if va <= address < va + size:
                    return offset + address - va
        raise AssertionError("%s: العنوان %#x مش في الملف" % (row, address))

    def test_every_row_verifies(self) -> None:
        for row, image in self.files.items():
            done = subprocess.run([self.dump, "--verify", image], capture_output=True, timeout=120)
            self.assertIn("No errors.", done.stdout.decode("utf-8", "replace"), row)

    def test_the_address_of_a_global_holds_its_initial_value(self) -> None:
        for row in ROWS:
            found = self.variables(row)
            for name, (linkage, initial) in INITIAL.items():
                with self.subTest(row=row, name=name):
                    self.assertIn(name, found, sorted(found))
                    a = found[name]
                    self.assertEqual(a["DW_AT_linkage_name"], '"g.%s"' % linkage)
                    self.assertEqual(a.get("DW_AT_external"), "true")
                    self.assertTrue(a.get("DW_AT_decl_line"))
                    where = re.fullmatch(r"DW_OP_addr 0x([0-9a-f]+)", a.get("DW_AT_location", ""))
                    self.assertTrue(where, a)
                    at = self.file_offset(row, int(where.group(1), 16))
                    self.assertEqual(self.images[row][at:at + len(initial)], initial)
            self.assertRegex(found["مكان"]["DW_AT_type"], r'"g\.نقطة"$', row)

    def test_per_thread_on_linux_is_an_offset_in_the_tls_template(self) -> None:
        for row in ("linux-arm64", "linux-x64"):
            tls = [s for s in elf_segments(self.images[row]) if s[0] == 7]
            self.assertEqual(len(tls), 1, row)
            _type, _va, offset, size = tls[0]
            found = self.variables(row)
            for name, initial in PER_THREAD.items():
                with self.subTest(row=row, name=name):
                    where = re.fullmatch(r"DW_OP_const8u 0x([0-9a-f]+), DW_OP_GNU_push_tls_address",
                                         found[name].get("DW_AT_location", ""))
                    self.assertTrue(where, found[name])
                    at = int(where.group(1), 16)
                    self.assertLessEqual(at + len(initial), size)
                    self.assertEqual(self.images[row][offset + at:offset + at + len(initial)], initial)

    def test_per_thread_on_macos_goes_through_the_tlv_descriptor(self) -> None:
        for row in ("mac", "mac-o1"):
            sections = macho_sections(self.images[row])
            self.assertIn("__thread_vars", sections)
            self.assertIn("__thread_data", sections)
            descriptors, length, _offset = sections["__thread_vars"]
            _addr, template_size, template = sections["__thread_data"]
            found = self.variables(row)
            for name, initial in PER_THREAD.items():
                with self.subTest(row=row, name=name):
                    where = re.fullmatch(r"DW_OP_const8u 0x([0-9a-f]+), DW_OP_form_tls_address, "
                                         r"DW_OP_plus_uconst 0x([0-9a-f]+)", found[name].get("DW_AT_location", ""))
                    self.assertTrue(where, found[name])
                    descriptor, at = int(where.group(1), 16), int(where.group(2), 16)
                    # الواصف مدخل (٢٤ بايت) في `__thread_vars`.
                    self.assertTrue(descriptors <= descriptor < descriptors + length)
                    self.assertEqual((descriptor - descriptors) % 24, 0)
                    self.assertLessEqual(at + len(initial), template_size)
                    self.assertEqual(self.images[row][template + at:template + at + len(initial)], initial)

    def test_per_thread_on_windows_and_no_os_has_no_die(self) -> None:
        for row in ("pe-arm64", "pe-x64"):
            found = self.variables(row)
            for name in PER_THREAD:
                self.assertNotIn(name, found, row)

    @unittest.skipUnless(sys.platform == "darwin", "ماك بس")
    def test_the_image_still_runs(self) -> None:
        for row in ("mac", "mac-o1"):
            done = subprocess.run([self.path(row, "g")], capture_output=True, timeout=60)
            self.assertEqual((done.returncode, done.stdout.decode("utf-8")), (0, OUTPUT), row)

    @unittest.skipUnless(sys.platform == "darwin" and developer_mode(),
                         "Developer Mode مقفول: lldb بيستنّى إذن الواجهة (sudo DevToolsSecurity -enable)")
    def test_lldb_reads_globals_and_each_threads_own_copy(self) -> None:
        lldb = shutil.which("lldb")
        if not lldb:
            self.skipTest("مفيش lldb")
        # الأسامي العربية ما بتعدّيش من محلل أوامر lldb، فالقراية بالاسم من واجهة بايثون: المتغير بيتقرا من إطار
        # في وحدتنا على الخيط المطلوب — والخيط ده هو اللي محلي الخيط بيتحسب ليه.
        with open(self.path("probe.py"), "w", encoding="utf-8") as handle:
            handle.write(PROBE)
        for row in ("mac", "mac-o1"):
            with self.subTest(row=row):
                argv = [lldb, "--batch", "-o", "command script import " + self.path("probe.py"),
                        "-o", "breakpoint set -n g.جوه_الخيط", "-o", "run", "-o", "thread info", "-o", "probe",
                        "-o", "kill", "g"]
                done = subprocess.run(argv, capture_output=True, timeout=180, cwd=self.path(row))
                g = done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")
                self.assertRegex(g, r"thread #2: tid = ", g[-3000:])
                # `ابدأ` زوّدت العدّاد و«مكان.س» قبل ما الخيط يبدأ.
                self.assertIn("GLOBALS 101 51966 8 -9", g, g[-3000:])
                # الخيط التاني كتب نسخته (٩٠٠٠ و٤٢)، والرئيسي نسخته هو (١٢٣٤، والتاني لسه زي القالب).
                self.assertIn("HERE 9000 42", g, g[-3000:])
                self.assertIn("MAIN 1234 777", g, g[-3000:])


if __name__ == "__main__":
    unittest.main()
