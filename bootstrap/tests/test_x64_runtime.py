"""The x64 runtime, emitted by the compiler and **run** (M8, step 2).

``مترجم/خلفية/تشغيل_س٦٤.عين`` is the minimal x64 counterpart of the arm64
``بيئة_التشغيل.عين``: five routines -- ``__ain_start``, ``__ain_init``,
``__ain_exit``, ``__ain_write`` and ``__ain_trap`` -- the amount a
print-and-exit program needs.  ``مترجم/أدوات/اعمل_تشغيل_س٦٤.عين`` links a program
whose ``prog_main`` calls ``__ain_write`` and returns, with ``__ain_start``
driving init → main → exit.

``test_x64_image`` proves the encoder, assembler and PE writer agree on a
hand-assembled program.  This proves the layer above them: a *runtime* emitted
as machine code -- handle caching in ``__ain_init``, the WriteFile loop with its
shadow space and 16-byte stack alignment in ``__ain_write`` -- actually runs.

The run is the whole point.  A mis-cached handle, a frame left misaligned before
a ``call``, or a write loop that stops early does not change the bytes into
something a reader would notice; it changes whether the line comes out.  This
laptop is arm64 and runs x64 under emulation, so the program either prints its
exact UTF-8 bytes and exits 0 or it does not.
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

from test_spec_samples import stage0_build  # noqa: E402

TOOL = os.path.join(PROJECT, "مترجم", "أدوات", "اعمل_تشغيل_س٦٤.عين")
RUNTIME = os.path.join(PROJECT, "مترجم", "خلفية", "تشغيل_س٦٤.عين")
BUILD_TIMEOUT = 600.0

#: Exactly what ``prog_main`` writes -- the message string in the tool, as
#: UTF-8.  Its length (32 bytes) is what ``mov r8d, …`` must carry.
MESSAGE = "أهلا يا دنيا من x64\n".encode("utf-8")


class X64Runtime(unittest.TestCase):
    """The emitted x64 runtime, end to end."""

    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _image: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        for path in (RUNTIME, TOOL):
            if not os.path.isfile(path):
                raise unittest.SkipTest("مفيش %s" % path)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-x64-rt-",
                                               ignore_cleanup_errors=True)
        tool = os.path.join(cls._tmp.name, "اعمل.exe")
        ok, text = stage0_build(TOOL, tool)
        if not ok:
            raise AssertionError("أداة بيئة تشغيل x64 مش بتترجم:\n%s" % text)
        image = os.path.join(cls._tmp.name, "اطبع.exe")
        done = subprocess.run([tool, image], capture_output=True,
                              timeout=BUILD_TIMEOUT)
        if not os.path.exists(image):
            raise AssertionError(
                "الصورة ما اتكتبتش: %s"
                % (done.stdout + done.stderr).decode("utf-8", "replace"))
        cls._image = image

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    def test_the_image_is_a_well_formed_x64_pe(self) -> None:
        import pe_inspect

        assert self._image
        with open(self._image, "rb") as handle:
            raw = handle.read()
        image = pe_inspect.parse_pe(raw)
        self.assertEqual(image.machine_name, "AMD64")
        names = [section.name for section in image.sections]
        for expected in (".text", ".rdata", ".data", ".idata"):
            self.assertIn(expected, names)
        # The runtime writes to its handle cache, so ``.data`` must be writable.
        data = next(s for s in image.sections if s.name == ".data")
        self.assertTrue(data.characteristics & 0x8000_0000, "‎.data مش قابل للكتابة")

    def test_the_image_imports_exactly_kernel32_write_and_exit(self) -> None:
        import pe_inspect

        assert self._image
        with open(self._image, "rb") as handle:
            image = pe_inspect.parse_pe(handle.read())
        by_dll = {d.dll.lower(): d for d in image.imports}
        self.assertIn("kernel32.dll", by_dll)
        names = {f.name for f in by_dll["kernel32.dll"].functions}
        self.assertEqual(names, {"GetStdHandle", "WriteFile", "ExitProcess"})

    def test_it_prints_and_exits(self) -> None:
        """The addresses and the calling convention are right because it runs."""
        assert self._image
        try:
            done = subprocess.run([self._image], capture_output=True,
                                  timeout=60)
        except OSError as failure:
            # Not being able to *launch* an x64 image is a skip; launching it
            # and getting the wrong bytes is a failure.  Keeping them separate
            # is how the test still shouts on the host that can run it.
            raise unittest.SkipTest("الجهاز ده مش بيشغّل صور x64: %s" % failure)
        self.assertEqual(done.stdout, MESSAGE, "الخرج مختلف: %r" % (done.stdout,))
        self.assertEqual(done.stderr, b"", "كتب على مجرى الأخطاء: %r" % (done.stderr,))
        self.assertEqual(done.returncode, 0, "كود الخروج مختلف: %d" % done.returncode)


if __name__ == "__main__":
    unittest.main(verbosity=2)
