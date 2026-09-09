"""The system instructions ``@تجميع`` will need, checked against the oracle.

``مترجم/مرمّز.عين`` grew ``mrs``/``msr``, ``svc``/``hvc``/``smc``, ``eret`` and
the hints (``wfi``, ``wfe``, ``yield``, ``sev``, ``sevl``) alongside the
barriers.  None of them exist in stage 0 -- it is frozen at عين-٠ and has no use
for a system register -- so the differential test that covers the rest of the
encoder cannot see them.

This is the same argument ``test_stage1_barriers`` makes, one level down: the
words come out of the **encoder** and go into a **decoder written separately
from the Arm manual** (:mod:`tests.arm64_decoder`).  Nothing here spells a word
out by hand, so the test cannot agree with a mistake by copying it.
``مترجم/اختبارات/33_كلمات_النظام.عين`` prints each word in hex next to the
mnemonic it is supposed to be; this module decodes and compares.

The عين side of the same round trip is ``مترجم/اختبارات/32_مفكّك.عين``, which
feeds them to ``مترجم/مفكّك.عين`` and checks the decoded *fields* one by one.
Three implementations, written from one manual, agreeing.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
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

from ain import driver  # noqa: E402

import arm64_decoder  # noqa: E402
from test_programs import can_run  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
PROGRAM = os.path.join(STAGE1, "اختبارات", "33_كلمات_النظام.عين")
LIBRARY = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 60.0
#: A floor, so a program that quietly loses lines is a failure not a pass.
MIN_WORDS = 16

_LINE = re.compile(r"^([0-9a-f]{8}) ([a-z.]+)$")


def stage0_build(entry: str, out_path: str) -> tuple[bool, str]:
    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    result, image = driver.compile_program(opts, out=buffer)
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        return False, text
    with open(out_path, "wb") as handle:
        handle.write(image)
    return True, text


class Stage1SystemEncoders(unittest.TestCase):
    """Every word the encoder makes must decode to the instruction it claims."""

    maxDiff = None

    def test_every_system_word_decodes_to_what_it_says(self) -> None:
        if not os.path.isfile(ENTRY) or not os.path.isfile(PROGRAM):
            self.skipTest("مفيش مترجم المرحلة ١ ولا البرنامج")
        if not can_run():
            self.skipTest("تشغيل الصورة محتاج ويندوز arm64")
        with tempfile.TemporaryDirectory(prefix="ain-sysenc-") as tmp:
            compiler = os.path.join(tmp, "عين١.exe")
            ok, text = stage0_build(ENTRY, compiler)
            self.assertTrue(ok, f"مترجم المرحلة ١ مش بيترجم:\n{text}")
            image = os.path.join(tmp, "كلمات.exe")
            built = subprocess.run(
                [compiler, "ابني", PROGRAM, "--مكتبة", LIBRARY, "--ناتج", image],
                capture_output=True,
                timeout=BUILD_TIMEOUT,
            )
            self.assertEqual(
                built.returncode, 0, built.stderr.decode("utf-8", "replace")[:400]
            )
            run = subprocess.run([image], capture_output=True, timeout=RUN_TIMEOUT)
            self.assertEqual(run.returncode, 0)
            out = run.stdout.decode("utf-8", "replace").replace("\r\n", "\n")

        checked = 0
        wrong: list[str] = []
        for line in out.split("\n"):
            line = line.strip()
            if not line:
                continue
            match = _LINE.match(line)
            self.assertIsNotNone(match, f"سطر مش مفهوم: {line!r}")
            assert match
            word = int(match.group(1), 16)
            claimed = match.group(2)
            decoded = arm64_decoder.decode(word)
            if decoded.mnemonic != claimed:
                wrong.append(
                    f"0x{word:08x}: المرمّز قال {claimed}، والمفكّك قرا "
                    f"{decoded.mnemonic} ({arm64_decoder.disasm(word)})"
                )
            checked += 1

        self.assertGreaterEqual(checked, MIN_WORDS, "البرنامج اتصغّر")
        self.assertEqual(wrong, [], "\n" + "\n".join(wrong))


if __name__ == "__main__":
    unittest.main()
