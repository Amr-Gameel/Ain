"""M12-ب W-9 — the stress corpus (``مترجم/خطة-الخيوط.md`` §7, W-9).

* :class:`StressGoldens` runs ``مترجم/اختبارات/خيوط/ضغط/`` on every target with the
  golden runner of ``test_target.py``.  Each program runs its workload on 1, 2
  and 64 threads, 20 rounds each, inside one process, and prints one line per
  thread count whose value is exact: N×M ``زوّد`` = N·M; the sum of N producers
  on one consumer; ``مرة_واحدة`` running once per round; the length of a
  ``قفل[قايمة]`` filled by N children; the survivors of a team under
  ``استنى_الكل``; and ``اختار`` not starving a ready case over 10⁵ selections.
* :class:`BrokenTwins` is what makes those lines a judge.  ``ضغط/توائم/`` holds
  the same programs with the synchronisation taken out (``+=`` on the counter's
  word instead of ``زوّد``; a direct write into the list instead of ``جوه``).
  Each twin must differ from its healthy golden -- wrong output or a crash --
  on at least one target.  A twin that prints the healthy lines everywhere
  means the healthy program does not race hard enough to be a witness.

Three outcomes, as everywhere: agrees, refuses by form, differs; a hang is a
timeout and a failure.

Not here: TSan from the C route (W-9's fourth witness).  The C route starts
threads with raw ``clone``, which ThreadSanitizer never sees, and ``ainbox``
has no clang; see the plan's status note.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_target  # noqa: E402

STRESS = os.path.join(PROJECT, "مترجم", "اختبارات", "خيوط", "ضغط")
TWINS = os.path.join(STRESS, "توائم")
#: A floor, so a directory that quietly loses programs is a failure.
FLOOR = 6
#: Where a twin is tried, and how many runs each before giving up on that target.
TWIN_TARGETS = ["arm64", "x64", "لينكس-arm64", "لينكس-x64"]
TWIN_RUNS = 3


class StressGoldens(test_target.TargetGoldens):
    GOLDENS_DIR = STRESS

    def test_the_directory_is_not_shrinking(self) -> None:
        count = len([n for n in os.listdir(STRESS) if n.endswith(".عين")])
        self.assertGreaterEqual(count, FLOOR)


class BrokenTwins(test_target.TargetGoldens):
    GOLDENS_DIR = STRESS
    #: the golden walk belongs to :class:`StressGoldens`.
    test_every_golden_on_every_target = None  # type: ignore[assignment]

    def _run(self, image: str, target: str) -> "tuple[int, str] | None":
        if target in ("arm64", "x64"):
            try:
                ran = subprocess.run([image], capture_output=True, timeout=60)
            except subprocess.TimeoutExpired:
                return (-1, "timeout")
            return ran.returncode, ran.stdout.decode("utf-8", "replace")
        if target == "لينكس-arm64":
            return self._run_linux_arm64(image)
        return self._run_linux_x64(image)

    def test_every_twin_is_caught(self) -> None:
        assert self._tmp
        twins = sorted(n for n in os.listdir(TWINS) if n.endswith(".عين"))
        self.assertGreaterEqual(len(twins), 2)
        for name in twins:
            healthy = os.path.join(STRESS, name)
            self.assertTrue(os.path.isfile(healthy), "%s: مالوش برنامج سليم بنفس الاسم" % name)
            _, marks = test_target.read_golden(healthy)
            with self.subTest(name):
                seen: "list[str]" = []
                caught = False
                for target in TWIN_TARGETS:
                    expected = [text for kind, tag, text in marks if kind == "يطلع" and tag in ("*", target)]
                    out = os.path.join(self._tmp.name, "توأم_%s" % hashlib.sha1(
                        (name + target).encode("utf-8")).hexdigest()[:10])
                    if target in ("arm64", "x64"):
                        out += ".exe"
                    done = self.ain("ابني", os.path.join(TWINS, name), "--مكتبة", test_target.LIBRARY,
                                    "--هدف", target, "--ناتج", out)
                    self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:3000])
                    for _ in range(TWIN_RUNS):
                        got = self._run(out, target)
                        if got is None:
                            break
                        lines = got[1].replace("\r\n", "\n").splitlines()
                        if got[0] != 0 or lines != expected:
                            seen.append("%s: rc=%d %r" % (target, got[0], lines))
                            caught = True
                            break
                    if caught:
                        break
                self.assertTrue(caught, "%s: التوأم العطلان طبع السليم في كل مكان — الحَكَم مش بيحكم" % name)


if __name__ == "__main__":
    unittest.main()
