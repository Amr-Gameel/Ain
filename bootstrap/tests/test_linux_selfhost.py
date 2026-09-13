"""The compiler hosted on Linux: it runs there, and it rebuilds itself to a fixpoint.

M9's acceptance asks for "a ``عين٢ == عين٣`` fixpoint independently on each
host".  ``test_linux_corpus`` shows that programs the compiler builds run on a
Linux kernel; this shows that *the compiler itself* does.

How the compiler gets to Linux at all
-------------------------------------
It is built with ``bootstrap/مكتبة٠``, which is frozen (D-13) and read by
stage 0 on every build, so it cannot grow a Linux half.  Its own OS needs --
exe path, environment, absolute paths, temp dir, spawning, directory listing --
live in one package module, ``مترجم/منصة.عين`` (Windows).  The Linux build uses
``--تراكب bootstrap/تراكب_لينكس``: that directory's ``مكتبة/`` replaces
``نظام``, ``ذاكرة`` and ``نظام.ملفات`` and adds the Linux syscall modules, and its
``حزمة/منصة.عين`` replaces the compiler's platform module.  Neither stage 0 nor
``مكتبة٠`` is touched, and the language has no conditional compilation.

What is checked
---------------
1. The Windows compiler cross-builds the compiler for ``لينكس-arm64`` (``ع١``).
2. Under WSL, ``ع١`` builds and runs a program, then builds the compiler
   (``ع٢``), which builds it again (``ع٣``), which builds it again (``ع٤``).
3. ``ع٢ == ع٣ == ع٤`` byte for byte.  (``ع١`` differs from them only because a
   Windows host embedded Windows source paths in its trap messages.)

And, because the overlay carries *copies* of ``مكتبة/نظام/لينكس*.عين`` (a
library root cannot see another root's files), a test that the copies still
match their originals.
"""

from __future__ import annotations

import filecmp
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
from test_elf_smoke import wsl_available, wsl_path  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY0 = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
LIBRARY = os.path.join(PROJECT, "مكتبة")
OVERLAY = os.path.join(PROJECT, "bootstrap", "تراكب_لينكس")
TIMEOUT = 1800.0

HELLO = 'دالة ابدأ() {\n    اطبع("أهلا من مترجم عين شغال على لينكس")\n}\n'


class OverlayCopies(unittest.TestCase):
    def test_the_overlay_linux_modules_match_the_library(self) -> None:
        for name in ("لينكس.عين", "لينكس_arm64.عين", "لينكس_x64.عين"):
            original = os.path.join(LIBRARY, "نظام", name)
            copy = os.path.join(OVERLAY, "مكتبة", "نظام", name)
            self.assertTrue(filecmp.cmp(original, copy, shallow=False),
                            "نسخة التراكب من %s اتفرقت عن المكتبة" % name)


@unittest.skipUnless(sys.platform == "win32", "بيبني من ويندوز وبيشغّل تحت WSL")
class LinuxArm64SelfHost(unittest.TestCase):
    _tmp = None

    @classmethod
    def setUpClass(cls) -> None:
        if not wsl_available():
            raise unittest.SkipTest("مفيش لينكس arm64 تحت wsl.exe")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-linux-selfhost-", ignore_cleanup_errors=True)
        cls.native = os.path.join(cls._tmp.name, "عين.exe")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_the_linux_compiler_runs_and_reaches_a_fixpoint(self) -> None:
        d = self._tmp.name
        cross = os.path.join(d, "ain1")
        done = subprocess.run([self.native, "ابني", ENTRY, "--مكتبة", LIBRARY0, "--تراكب", OVERLAY,
                               "--هدف", "لينكس-arm64", "--ناتج", cross],
                              capture_output=True, timeout=TIMEOUT)
        self.assertTrue(os.path.exists(cross), done.stderr.decode("utf-8", "replace")[-3000:])
        with open(os.path.join(d, "h.عين"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(HELLO)

        entry, lib0, lib, overlay = (wsl_path(p) for p in (ENTRY, LIBRARY0, LIBRARY, OVERLAY))
        here = wsl_path(d)
        build = ("./%%s ابني '%s' --مكتبة '%s' --تراكب '%s' --هدف لينكس-arm64 --ناتج %%s"
                 % (entry, lib0, overlay))
        script = "\n".join([
            "set -u",
            'w=$(mktemp -d) && cd "$w"',
            "cp '%s/ain1' ./ain1 && chmod +x ./ain1" % here,
            "./ain1 ابني '%s/h.عين' --مكتبة '%s' --هدف لينكس-arm64 --ناتج h; echo \"build-hello=$?\"" % (here, lib),
            "./h; echo \"run-hello=$?\"",
            build % ("ain1", "ain2") + '; echo "build2=$?"',
            build % ("ain2", "ain3") + '; echo "build3=$?"',
            build % ("ain3", "ain4") + '; echo "build4=$?"',
            'cmp -s ain2 ain3 && echo "same23"',
            'cmp -s ain3 ain4 && echo "same34"',
            'cd / && rm -rf "$w"',
        ]) + "\n"
        script_path = os.path.join(d, "selfhost.sh")
        with open(script_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        done = subprocess.run(["wsl.exe", "-e", "sh", wsl_path(script_path)],
                              capture_output=True, timeout=TIMEOUT)
        out = done.stdout.decode("utf-8", "replace")
        report = out + done.stderr.decode("utf-8", "replace")[-2000:]
        for line in ("build-hello=0", "أهلا من مترجم عين شغال على لينكس", "run-hello=0",
                     "build2=0", "build3=0", "build4=0", "same23", "same34"):
            self.assertIn(line, out, report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
