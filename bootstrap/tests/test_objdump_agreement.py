"""Our disassembler against GNU binutils, through WSL.

Every other check on the arm64 encoder compares implementations *this project*
wrote: :mod:`tests.arm64_decoder` against ``مترجم/مفكّك.عين``, the encoder
against a round trip through them.  Agreement between those is worth a lot, but
it cannot catch a **shared misconception** -- and this project has had one: the
``PAC`` hint names were interleaved in both decoders because both were written
from the same wrong recollection, so both agreed and the differential test
stayed quiet.

``objdump`` has no shared ancestry with anything here.  It also reads our images
directly (``file format pei-aarch64-little``), so no conversion step sits
between the bytes we emit and the disassembly we compare against.

The comparison is on **mnemonics**.  Operand syntax differs between GNU and our
printer in ways that are cosmetic (``b.cs`` versus ``b.hs``, immediate
formatting), and normalising those would mean writing an adapter whose bugs
could hide real disagreements.  A mnemonic is the part where a wrong opcode
table shows up, and it is the part that was wrong in the ``PAC`` case.

Skipped when WSL or ``objdump`` is unavailable; nothing else depends on it.
"""

from __future__ import annotations

import collections
import os
import re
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

import arm64_decoder  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
BUILD_TIMEOUT = 600.0
DUMP_TIMEOUT = 600.0

#: ``   140001810:\t aa0903e6 \tmov\tx6, x9``
LINE = re.compile(r"^\s+([0-9a-f]+):\s+([0-9a-f]{8})\s+(\S+)")

#: Below this the binary is too small to be exercising the decoder.
FLOOR = 10000


def to_wsl(path: str) -> str:
    """``C:\\x\\y`` -> ``/mnt/c/x/y``."""
    full = os.path.abspath(path)
    drive, rest = os.path.splitdrive(full)
    return "/mnt/%s%s" % (drive[0].lower(), rest.replace("\\", "/"))


def objdump(path: str) -> str | None:
    """Disassembly text, or ``None`` if WSL/objdump is not usable here."""
    try:
        # Called through subprocess, not the shell, so no path rewriting.
        done = subprocess.run(
            ["wsl.exe", "--", "objdump", "-d", to_wsl(path)],
            capture_output=True, timeout=DUMP_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", "replace").replace("\x00", "")


class ObjdumpAgreement(unittest.TestCase):
    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _text: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        if sys.platform != "win32":
            raise unittest.SkipTest("objdump بتاع GNU من WSL — ويندوز بس (على ماك: test_mac_selfhost بـotool)")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-objdump-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n%s" % text)
        dumped = objdump(exe)
        if dumped is None:
            raise unittest.SkipTest("مفيش WSL أو objdump")
        cls._text = dumped

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def rows(self):
        assert self._text
        for line in self._text.split("\n"):
            found = LINE.match(line)
            if found:
                yield int(found.group(2), 16), found.group(3)

    def test_every_mnemonic_matches_binutils(self) -> None:
        """The check that a second decoder of our own cannot make."""
        disagreements = collections.Counter()
        checked = 0
        for word, theirs in self.rows():
            checked += 1
            text = arm64_decoder.disasm(word)
            ours = text.split()[0] if text else "(مفيش)"
            if ours != theirs:
                disagreements[(theirs, ours, "%08x" % word)] += 1
        self.assertGreater(checked, FLOOR, "الصورة صغيرة أوي للفحص ده")
        self.assertEqual(
            disagreements,
            collections.Counter(),
            "‏%d اختلاف من %d تعليمة" % (sum(disagreements.values()), checked),
        )

    def test_the_binary_exercises_a_real_spread_of_instructions(self) -> None:
        """A run that only ever saw ``mov`` would pass the check above.

        The point of using the compiler itself is that it is the widest sample
        of our own code generation that exists.
        """
        kinds = {theirs for _, theirs in self.rows()}
        self.assertGreater(len(kinds), 40, "أصناف التعليمات قليلة: %s" % sorted(kinds))
        for expected in ("stp", "ldp", "adrp", "bl", "ret", "cbz"):
            self.assertIn(expected, kinds)
