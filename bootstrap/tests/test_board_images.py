"""M16 W-7 and W-30 — native board images: flash budget, UF2 and Intel HEX (``مترجم/خطة-اللوحات.md``).

The native 32-bit back ends write the flash image themselves, so its size is theirs to answer for:
``بلينكي.عين`` (a tick handler and an LED, no printing) must fit in 4 KB of flash and
``أهلا.عين`` in 12 KB on a Cortex-M3.  Both numbers are the plan's ratchet; the measured sizes are
far below them since functions, strings and trap messages are emitted on demand.

``--ناتج X.uf2`` and ``--ناتج X.hex`` wrap the same flash bytes: every loadable byte of the ELF at
its physical address (the RAM image's load copy included) must come back out of the UF2 blocks and
the HEX records, which are parsed here independently (and the HEX again by ``llvm-objcopy`` where it
can read it -- it asserts on start addresses past 1 MB).  ``عيلة_uf2`` in a descriptor sets the
family flag and id in every block.
"""

from __future__ import annotations

import os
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

from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
TARGETS = os.path.join(PROJECT, "مترجم", "أهداف")
BOARDS = os.path.join(PROJECT, "مترجم", "اختبارات", "لوحات")
BLINKY = os.path.join(BOARDS, "بلينكي.عين")
HELLO = os.path.join(BOARDS, "أهلا.عين")
DATA = os.path.join(BOARDS, "بيانات.عين")


def load_segments(elf: bytes) -> "list[tuple[int, int, int, bytes]]":
    """``(vaddr, paddr, memsz, file bytes)`` for every ``PT_LOAD`` of an ELF32."""
    assert elf[:4] == b"\x7fELF" and elf[4] == 1
    phoff = struct.unpack_from("<I", elf, 28)[0]
    phnum = struct.unpack_from("<H", elf, 44)[0]
    out = []
    for i in range(phnum):
        typ, off, vaddr, paddr, filesz, memsz, _, _ = struct.unpack_from("<8I", elf, phoff + 32 * i)
        if typ == 1:
            out.append((vaddr, paddr, memsz, elf[off:off + filesz]))
    return out


def flash_bytes(elf: bytes) -> "dict[int, int]":
    image: "dict[int, int]" = {}
    for _, paddr, _, data in load_segments(elf):
        for k, byte in enumerate(data):
            image[paddr + k] = byte
    return image


def parse_uf2(data: bytes) -> "tuple[dict[int, int], set[tuple[int, int]]]":
    assert len(data) % 512 == 0, len(data)
    count = len(data) // 512
    image: "dict[int, int]" = {}
    families = set()
    for block in range(count):
        m0, m1, flags, addr, size, number, total, family = struct.unpack_from("<8I", data, block * 512)
        assert (m0, m1) == (0x0A324655, 0x9E5D5157), block
        assert struct.unpack_from("<I", data, block * 512 + 508)[0] == 0x0AB16F30, block
        assert (size, number, total) == (256, block, count), (size, number, total)
        families.add((flags, family))
        for k in range(size):
            image[addr + k] = data[block * 512 + 32 + k]
    return image, families


def parse_hex(text: bytes) -> "tuple[dict[int, int], int | None]":
    image: "dict[int, int]" = {}
    base, entry, ended = 0, None, False
    for line in text.splitlines():
        assert line[:1] == b":" and not ended, line
        record = bytes.fromhex(line[1:].decode("ascii"))
        assert sum(record) & 0xFF == 0, line
        length, addr, kind = record[0], (record[1] << 8) | record[2], record[3]
        body = record[4:4 + length]
        assert len(body) == length
        if kind == 0:
            for k, byte in enumerate(body):
                image[base + addr + k] = byte
        elif kind == 4:
            base = int.from_bytes(body, "big") << 16
        elif kind == 5:
            entry = int.from_bytes(body, "big")
        elif kind == 1:
            ended = True
        else:
            raise AssertionError("record type %d" % kind)
    assert ended
    return image, entry


class BoardImages(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-images-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, source: str, board: str, name: str) -> bytes:
        assert self._tmp and self._exe
        out = os.path.join(self._tmp.name, name)
        done = subprocess.run([self._exe, "ابني", source, "--مكتبة", LIBRARY, "--لوحة", board, "--ناتج", out],
                              capture_output=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(out, "rb") as handle:
            return handle.read()

    def flash_size(self, elf: bytes, base: int) -> int:
        return sum(len(data) for _, paddr, _, data in load_segments(elf) if paddr >= base)

    def test_flash_budget_on_a_cortex_m3(self) -> None:
        blinky = self.flash_size(self.build(BLINKY, "lm3s6965evb", "blinky.elf"), 0)
        hello = self.flash_size(self.build(HELLO, "lm3s6965evb", "hello.elf"), 0)
        self.assertLess(blinky, 4 * 1024, "بلينكي %d بايت" % blinky)
        self.assertLess(hello, 12 * 1024, "أهلا %d بايت" % hello)

    def test_uf2_and_hex_carry_the_elf_flash_bytes(self) -> None:
        for source, board in ((DATA, "lm3s6965evb"), (HELLO, "netduinoplus2"), (HELLO, "sifive_e")):
            with self.subTest(board):
                stem = "img_" + board
                elf = self.build(source, board, stem + ".elf")
                want = flash_bytes(elf)
                self.assertEqual(len(load_segments(elf)), 2)
                uf2, families = parse_uf2(self.build(source, board, stem + ".uf2"))
                self.assertEqual(families, {(0, 0)})
                hex_text = self.build(source, board, stem + ".hex")
                hexed, entry = parse_hex(hex_text)
                self.assertEqual(struct.unpack_from("<I", elf, 24)[0], entry)
                for image in (uf2, hexed):
                    self.assertEqual({a: image.get(a, 0) for a in want}, want)
                    # UF2 pads the last block with zeros; nothing outside the flash image.
                    self.assertTrue(all(image[a] == 0 for a in image if a not in want))
                objcopy = shutil.which("llvm-objcopy")
                if objcopy and entry is not None and entry <= 0xFFFFF:
                    assert self._tmp
                    hex_path = os.path.join(self._tmp.name, stem + ".hex")
                    bin_path = os.path.join(self._tmp.name, stem + ".bin")
                    done = subprocess.run([objcopy, "-I", "ihex", "-O", "binary", hex_path, bin_path],
                                          capture_output=True, timeout=60)
                    self.assertEqual(done.returncode, 0, done.stderr[:400])
                    low = min(want)
                    with open(bin_path, "rb") as handle:
                        flat = handle.read()
                    self.assertEqual(flat, bytes(want.get(low + k, 0) for k in range(max(want) + 1 - low)))

    def test_uf2_family_from_the_descriptor(self) -> None:
        assert self._tmp
        for name in ("lm3s6965evb.هدف", "cortex-m3.هدف"):
            shutil.copy(os.path.join(TARGETS, name), self._tmp.name)
        descriptor = os.path.join(self._tmp.name, "عيلة.هدف")
        with open(descriptor, "w", encoding="utf-8") as handle:
            handle.write('أصل = "lm3s6965evb"\nعيلة_uf2 = "0xE48BFF59"\n')
        _, families = parse_uf2(self.build(BLINKY, descriptor, "family.uf2"))
        self.assertEqual(families, {(0x2000, 0xE48BFF59)})


if __name__ == "__main__":
    unittest.main()
