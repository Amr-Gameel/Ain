"""Every absolute address in the image is relocatable (M7).

An image with ``DYNAMIC_BASE`` is free to be loaded anywhere, and Windows will
load it anywhere.  Every 64-bit value that holds an address *inside* the image
therefore needs a ``DIR64`` entry in ``.reloc``; one that does not is a pointer
into whatever used to be at the preferred base.

That failure is invisible at the preferred base, which is where every test runs
by default -- so this walks the data sections looking for values that fall
inside the image and checks each one against the relocation table.  It is the
"review every absolute 64-bit value we emit" item from M7, done as a check
rather than as a reading.

The scan is deliberately blunt: any aligned 8-byte value inside
``[ImageBase, ImageBase + SizeOfImage)`` is treated as an address.  A constant
that lands in that range by coincidence would be a false positive, so the
programs are chosen to make that implausible.
"""

from __future__ import annotations

import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pe_inspect  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")

#: Sections whose contents are data the loader will not otherwise fix up.
#: ``.idata`` is excluded: the loader writes the IAT itself.
DATA_SECTIONS = (".data", ".rdata")

DIR64 = 10

#: A program that puts every shape of absolute address into static data:
#: string pointers, a pointer to a global, a function pointer, and an array of
#: each.  Anything the code generator emits as a 64-bit absolute should show up.
SOURCE = '''
حط عداد: ص٦٤ = ٧

دالة واحدة(): ص٦٤ { رجّع ١ }
دالة اتنين(): ص٦٤ { رجّع ٢ }

/// مؤشرات دوال في بيانات ساكنة.
خلي الجدول: [٢]دالة(): ص٦٤ = [واحدة، اتنين]

/// نصوص: كل واحد فيهم مؤشر مطلق لبايتاته.
خلي الأسامي: [٣]نص = ["واحد"، "اتنين"، "تلاتة"]

دالة ابدأ() {
    حط مجموع: ص٦٤ = ٠
    حط ي: مقاس = ٠
    طول ما ي < ٢ {
        مجموع += الجدول[ي]()
        ي += ١
    }
    على مسؤوليتي { مجموع += عداد }
    اطبع("{مجموع} {الأسامي[٠]} {الأسامي[٢]}")
}
'''


class Relocations(unittest.TestCase):
    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-aslr-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def relocated_rvas(self, image: pe_inspect.PEImage) -> set[int]:
        found: set[int] = set()
        for block in image.relocations:
            for entry in block.entries:
                if entry.type == DIR64:
                    found.add(entry.rva)
        return found

    def scan(self, path: str, fixed: set[int] | None = None) -> tuple[list[str], int]:
        """Addresses without a ``DIR64`` entry, and how many were found at all.

        The count matters: a scan that finds nothing to check would pass for
        the wrong reason, and the sections it walks are exactly the ones whose
        contents change shape as the compiler changes.
        """
        with open(path, "rb") as handle:
            data = handle.read()
        image = pe_inspect.parse_pe(data)
        base = image.optional.image_base
        limit = base + image.optional.size_of_image
        if fixed is None:
            fixed = self.relocated_rvas(image)
        seen = 0
        missing: list[str] = []
        for section in image.sections:
            if section.name not in DATA_SECTIONS:
                continue
            start = section.pointer_to_raw_data
            size = min(section.virtual_size, section.size_of_raw_data)
            for offset in range(0, size - 7, 8):
                value = struct.unpack_from("<Q", data, start + offset)[0]
                if not (base <= value < limit):
                    continue
                seen += 1
                rva = section.virtual_address + offset
                if rva not in fixed:
                    missing.append(
                        f"{section.name}+0x{offset:X} (rva 0x{rva:X}) = 0x{value:X}"
                    )
        return missing, seen

    def unrelocated_addresses(self, path: str) -> list[str]:
        missing, _ = self.scan(path)
        return missing

    def build(self, source: str, name: str) -> str:
        assert self._tmp and self._exe
        import subprocess

        src = os.path.join(self._tmp.name, name + ".عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(source)
        out = os.path.join(self._tmp.name, name + ".exe")
        done = subprocess.run(
            [self._exe, "ابني", src, "--مكتبة", LIBRARY, "--ناتج", out],
            capture_output=True,
            timeout=300.0,
        )
        self.assertEqual(
            done.returncode, 0, done.stderr.decode("utf-8", "replace")[:600]
        )
        return out

    def test_every_address_in_static_data_is_relocated(self) -> None:
        """Function pointers, string pointers and globals in ``.data``/``.rdata``."""
        out = self.build(SOURCE, "تموضع")
        missing = self.unrelocated_addresses(out)
        self.assertEqual(missing, [], "قيم مطلقة من غير «DIR64»:\n" + "\n".join(missing))

    def test_the_compiler_itself_is_fully_relocatable(self) -> None:
        """The largest program available, and the one that matters most."""
        assert self._exe
        missing = self.unrelocated_addresses(self._exe)
        self.assertEqual(missing, [], "قيم مطلقة من غير «DIR64»:\n" + "\n".join(missing[:20]))

    def test_the_audit_actually_looks_at_something(self) -> None:
        """The scan has to find addresses before its silence means anything."""
        assert self._exe
        _, seen = self.scan(self._exe)
        self.assertGreater(seen, 50, "المسح ما لقاش عناوين أصلا، فسكوته مش دليل")

    def test_the_audit_would_notice_a_missing_entry(self) -> None:
        """Drop one ``DIR64`` entry and the scan must name that address.

        Without this the whole file could be a check that cannot fail --
        which is the same as no check, but more reassuring, which is worse.
        """
        assert self._exe
        with open(self._exe, "rb") as handle:
            image = pe_inspect.parse_pe(handle.read())
        fixed = self.relocated_rvas(image)
        self.assertGreater(len(fixed), 0)
        dropped = sorted(fixed)[len(fixed) // 2]
        missing, _ = self.scan(self._exe, fixed - {dropped})
        self.assertTrue(
            any(f"rva 0x{dropped:X}" in line for line in missing),
            f"المسح ما مسكش الخانة اللي شلناها: 0x{dropped:X}",
        )

    def test_the_image_asks_to_be_moved(self) -> None:
        """``DYNAMIC_BASE`` without relocations would be a silent lie.

        The checks above only mean anything if the loader is actually allowed
        to move the image; if it is not, the missing entries never bite and the
        audit proves nothing.
        """
        assert self._exe
        with open(self._exe, "rb") as handle:
            image = pe_inspect.parse_pe(handle.read())
        dynamic_base = 0x0040
        self.assertTrue(
            image.optional.dll_characteristics & dynamic_base,
            "الصورة مش طالبة تتحرّك، فالتموضع مالوش معنى",
        )
        self.assertGreater(len(image.relocations), 0, "مفيش جدول تموضع أصلا")
        self.assertEqual(image.reloc_problems, [])
