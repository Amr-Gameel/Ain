"""ق-١٨: ``نظام.شغّل_بمهلة`` really kills, on time, and leaves nothing running.

The golden ``مترجم/اختبارات/هدف/37_تشغيل_بمهلة.عين`` (run on every target by
``test_target``) proves the *answers*: a child that exits with 7 comes back as
7, and a child that spins forever comes back as "killed" -- and if nothing were
killed the parent would hang and never print its last line.

What an output golden cannot see is a function that *says* "killed" without
killing: the parent would return on time and the child would keep spinning in the
background.  So this judge checks the two things around the output:

* **time** -- the whole program, including a 300 ms timeout, finishes in well
  under the bound;
* **nothing left** -- no process is still executing the image once the parent
  has returned (the spinning child *is* the same image).  Asked directly, of
  the process list, on Windows and under WSL.  Deleting the image was tried
  first and is not a sound check: a freshly built x64 image stays locked for a
  moment after every process from it is gone (emulation cache or the scanner).

It was shown to fail: with ``TerminateProcess`` removed, both Windows targets
fail in 35 s ("the parent hung, the child was not killed", only the first line
out) and nothing is left running; with the Linux ``kill`` removed, the WSL half
fails in 16 s with only the first line.  On macOS, with the ``kill`` in ``نظام.ماك``
removed, the Mac half fails the same way (the parent hangs past the bound).
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_elf_smoke import wsl, wsl_available, wsl_path  # noqa: E402
from test_stage1_asm import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
GOLDEN = os.path.join(PROJECT, "مترجم", "اختبارات", "هدف", "37_تشغيل_بمهلة.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
WANT = "خلص بكود 7\nاتقتل بعد المهلة\n"
#: The child is killed after 300 ms; everything else is a couple of process starts.
BOUND = 15.0


def running_from(image: str, kill: bool = False) -> int:
    """How many Windows processes are executing ``image`` right now -- and, with
    ``kill``, stop them, so a failing run never leaves a child spinning."""
    command = "$p = @(Get-Process | Where-Object { $_.Path -eq '%s' }); $p.Count" % image
    if kill:
        command += "; $p | Stop-Process -Force"
    done = subprocess.run(["powershell", "-NoProfile", "-Command", command],
                          capture_output=True, timeout=60)
    return int(done.stdout.decode("ascii", "replace").strip().splitlines()[0] or "0")


def run_bounded(image: str, seconds: float) -> "tuple[bool, bytes, float]":
    """``(timed_out, stdout, seconds)``.

    stdout goes to a **file**, not a pipe: a child that outlives its parent
    inherits the pipe, and ``subprocess.run`` then waits for it to close -- for
    ever, which is exactly the hang ق-١٨ exists to prevent.  Seen: the first
    version of this judge hung on a broken build instead of failing.
    """
    out_path = image + ".out"
    began = time.monotonic()
    with open(out_path, "wb") as out:
        proc = subprocess.Popen([image], stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        try:
            proc.wait(timeout=seconds)
            timed_out = False
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            timed_out = True
    spent = time.monotonic() - began
    with open(out_path, "rb") as handle:
        return timed_out, handle.read(), spent


class RunWithTimeout(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-run-timeout-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n" + text)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, target: str, out: str) -> None:
        assert self._exe
        done = subprocess.run([self._exe, "ابني", GOLDEN, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:800])

    def test_windows_kills_and_leaves_nothing(self) -> None:
        if os.name != "nt":
            self.skipTest("ويندوز بس")
        assert self._tmp
        for target in ("arm64", "x64"):
            with self.subTest(target=target):
                image = os.path.join(self._tmp.name, "مهلة_%s.exe" % target)
                self.build(target, image)
                try:
                    timed_out, out, spent = run_bounded(image, BOUND)
                    # العيل المعلّق هو نفس الصورة، فأي عملية لسه شغّالة منها يبقى هو.
                    left = running_from(image)
                finally:
                    running_from(image, kill=True)
                self.assertFalse(timed_out, "الأب علّق — العيل ما اتقتلش، خرجه: %r" % out)
                self.assertEqual(out.decode("utf-8").replace("\r\n", "\n"), WANT)
                self.assertLess(spent, BOUND, "المهلة ٣٠٠ ملي والبرنامج خد %.1f ثانية" % spent)
                self.assertEqual(left, 0, "العيل المعلّق لسه شغّال بعد ما الأب رجع")

    def test_mac_kills_and_leaves_nothing(self) -> None:
        """ماك الأصلي (خطة-ماك.md، م-٥): `نظام.ماك` بيقتل بـ`kill(SIGKILL)` وبيستنى بـ`waitpid`."""
        if sys.platform != "darwin":
            self.skipTest("ماك بس")
        assert self._tmp
        image = os.path.join(self._tmp.name, "مهلة_ماك")
        self.build("ماك-arm64", image)
        try:
            timed_out, out, spent = run_bounded(image, BOUND)
            time.sleep(0.3)
            listed = subprocess.run(["pgrep", "-f", image], capture_output=True, timeout=60)
            left = len(listed.stdout.split())
        finally:
            subprocess.run(["pkill", "-9", "-f", image], capture_output=True, timeout=60)
        self.assertFalse(timed_out, "الأب علّق — العيل ما اتقتلش، خرجه: %r" % out)
        self.assertEqual(out.decode("utf-8"), WANT)
        self.assertLess(spent, BOUND, "المهلة ٣٠٠ ملي والبرنامج خد %.1f ثانية" % spent)
        self.assertEqual(left, 0, "العيل المعلّق لسه شغّال بعد ما الأب رجع")

    def test_linux_kills_and_leaves_nothing(self) -> None:
        if not wsl_available():
            self.skipTest("مفيش WSL")
        assert self._tmp
        image = os.path.join(self._tmp.name, "مهلة_لينكس")
        self.build("لينكس-arm64", image)
        # الخرج في ملف والمدة محدودة بـ`timeout`، لنفس السبب اللي في `run_bounded`.
        script = (
            'd=$(mktemp -d) && cp "%s" "$d/h" && chmod +x "$d/h" && s=$(date +%%s%%N) && '
            'timeout -s KILL %d "$d/h" > "$d/o" 2>/dev/null < /dev/null; rc=$?; '
            'e=$(( ($(date +%%s%%N) - s) / 1000000 )); sleep 0.3; '
            'if pgrep -f "$d/h" >/dev/null; then left=yes; pkill -9 -f "$d/h"; else left=no; fi; '
            'cat "$d/o"; echo "#rc=$rc ms=$e left=$left"; rm -rf "$d"' % (wsl_path(image), int(BOUND))
        )
        done = wsl(script)
        text = done.stdout.decode("utf-8", "replace")
        body, _, tail = text.rpartition("#rc=")
        self.assertEqual(body, WANT)
        fields = dict(part.split("=") for part in ("rc=" + tail.strip()).split())
        self.assertEqual(fields["rc"], "0")
        self.assertLess(int(fields["ms"]), BOUND * 1000)
        self.assertEqual(fields["left"], "no", "العيل المعلّق لسه شغّال بعد ما الأب رجع")


if __name__ == "__main__":
    unittest.main()
