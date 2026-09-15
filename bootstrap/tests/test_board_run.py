"""M16 W-25 (emulator half) -- ``عين شغّل --لوحة X`` runs the board image under the descriptor's ``محاكي``.

The same program on the three QEMU twins (``lm3s6965evb`` and ``netduinoplus2`` through their UARTs on stdio,
``sifive_e`` through semihosting): the output reaches the terminal and the image's exit code is the command's
exit code -- 0 when ``ابدأ`` returns, 3 with the trap message when an index is out of range.
"""

from __future__ import annotations

import os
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
BOARDS = ("lm3s6965evb", "netduinoplus2", "sifive_e")

HELLO = 'دالة ابدأ() {\n    اطبع("أهلا من اللوحة {٤٠ + ٢}")\n}\n'
TRAP = 'دالة ابدأ() {\n    اطبع("قبل")\n    حط أ: [٣]ص٦٤ = [١، ٢، ٣]\n    حط ي: مقاس = ٢\n    ي += ٢\n    اطبع("{أ[ي]}")\n}\n'


@unittest.skipUnless(qemu("qemu-system-arm") and qemu("qemu-system-riscv32"), "QEMU not installed")
class BoardRun(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-board-run-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def run_on(self, board: str, text: str) -> subprocess.CompletedProcess:
        assert self._tmp
        src = os.path.join(self._tmp.name, "برنامج_%s.عين" % abs(hash(text)))
        with open(src, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return subprocess.run([self._exe, "شغّل", src, "--مكتبة", LIBRARY, "--لوحة", board],
                              capture_output=True, timeout=300)

    def test_hello_everywhere(self) -> None:
        for board in BOARDS:
            with self.subTest(board=board):
                done = self.run_on(board, HELLO)
                self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
                self.assertEqual("أهلا من اللوحة 42", done.stdout.decode("utf-8").replace("\r\n", "\n").strip())

    def test_trap_exit_code(self) -> None:
        for board in ("lm3s6965evb", "sifive_e"):
            with self.subTest(board=board):
                done = self.run_on(board, TRAP)
                self.assertEqual(3, done.returncode)
                self.assertIn("قبل", done.stdout.decode("utf-8"))
                self.assertIn("فهرس بره المدى", done.stdout.decode("utf-8") + done.stderr.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
