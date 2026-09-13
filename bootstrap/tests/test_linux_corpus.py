"""The golden corpus on Linux arm64: built straight to ELF, judged by the kernel.

M9's first slice (``مترجم/خطة-لينكس.md``).  Every program under
``tests/programs/`` is built twice by the stage-1 compiler, both times with the
real library (``مكتبة/``):

* ``--هدف arm64`` -- a Windows PE, run here;
* ``--هدف لينكس-arm64`` -- a static ELF, run by WSL's arm64 **Linux kernel**.

and the two runs must match: same stdout, same stderr, same exit code.  The
Linux build shares the whole compiler with the Windows one -- checker, IR,
selector, encoder -- and differs in exactly the pieces this slice added: the
ELF writer taking the generator's sections (one ``PT_LOAD`` each, no RWX
bridge), the runtime's ``svc #0`` routines, and ``نظام.مضيف`` resolving to
``نظام.لينكس``.  So a difference is a defect in one of those, and the kernel
-- not a disassembler that agrees with whoever wrote it -- is the witness.

Same three outcomes as the other corpora:

* **agrees** -- counted;
* **refuses** -- the build said ``لينكس: …`` by name and wrote nothing (a
  program calling ``بره "kernel32"`` directly cannot run on Linux, and says so);
* **differs** -- only this is a defect.

``AGREED_AT_LEAST`` is a ratchet.

Exit codes compare modulo 256
-----------------------------
Linux keeps the low eight bits of ``exit_group``'s argument; Windows keeps all
32.  A program ending with ``اطلع(-١)`` exits 4294967295 on one and 255 on the
other, and neither is wrong.  Everything else compares byte for byte.

Why one WSL call, not one per program
-------------------------------------
``wsl.exe`` costs about half a second to start.  The images are copied into the
Linux filesystem once (``/mnt/c`` may be mounted ``noexec``), run by a single
shell script that writes each program's streams back next to the Windows
results, and read from there.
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
from test_c_corpus import golden  # noqa: E402
from test_elf_smoke import wsl, wsl_available, wsl_path  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0
WSL_TIMEOUT = 1200.0

#: Raise as programs start agreeing; never lower without a written reason.
AGREED_AT_LEAST = 54


@unittest.skipUnless(sys.platform == "win32", "المقارنة محتاجة ويندوز ولينكس مع بعض")
class LinuxCorpus(unittest.TestCase):
    maxDiff = None
    _tmp = None

    @classmethod
    def setUpClass(cls) -> None:
        if not wsl_available():
            raise unittest.SkipTest("مفيش لينكس arm64 تحت wsl.exe")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-linux-corpus-",
                                               ignore_cleanup_errors=True)
        cls.compiler = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls.compiler)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _build(self, entry: str, target: str, out: str) -> "tuple[bool, str]":
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run([self.compiler, "ابني", entry, "--مكتبة", LIBRARY,
                               "--هدف", target, "--ناتج", out],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        return os.path.exists(out), done.stderr.decode("utf-8", "replace")

    def test_no_program_differs_and_the_ratchet_holds(self) -> None:
        programs = golden()
        self.assertGreater(len(programs), 20, "المدوّنة صغيرة على غير المتوقّع")
        root = self._tmp.name
        runs = os.path.join(root, "runs")
        os.makedirs(runs, exist_ok=True)

        refused: "list[str]" = []
        reasons: "dict[str, int]" = {}
        built: "list[tuple[str, str]]" = []   # (اسم، رقم الصورة)
        windows: "dict[str, tuple[int, bytes, bytes]]" = {}
        for index, (name, entry) in enumerate(programs):
            tag = "p%03d" % index
            win_img = os.path.join(root, tag + ".exe")
            ok, _ = self._build(entry, "arm64", win_img)
            if not ok:
                continue  # arm64 نفسها رافضاه — برنامج غلط عن قصد، مش شغلنا
            lx_img = os.path.join(root, tag)
            ok, err = self._build(entry, "لينكس-arm64", lx_img)
            if not ok:
                lines = [ln for ln in err.splitlines() if "لينكس:" in ln]
                self.assertTrue(lines, "%s: بناء لينكس فشل من غير سطر «لينكس:» (كراش؟):\n%s"
                                % (name, err[:800]))
                for line in lines:
                    why = line.split("لينكس:", 1)[1].strip()
                    reasons[why] = reasons.get(why, 0) + 1
                refused.append(name)
                continue
            cwd = os.path.join(runs, tag + ".win")
            os.makedirs(cwd, exist_ok=True)
            done = subprocess.run([win_img], cwd=cwd, stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=RUN_TIMEOUT)
            windows[name] = (done.returncode & 0xFF, done.stdout, done.stderr)
            built.append((name, tag))

        # ── لينكس: نسخة واحدة، وسكربت واحد ──
        linux_root = wsl("mktemp -d").stdout.decode("utf-8").strip()
        self.assertTrue(linux_root.startswith("/"), "مش قادر أعمل مجلد مؤقت في WSL")
        runs_wsl = wsl_path(runs)
        root_wsl = wsl_path(root)
        script = ["set -u", "cd '%s'" % linux_root]
        for _name, tag in built:
            script.append("cp '%s/%s' ./%s && chmod +x ./%s" % (root_wsl, tag, tag, tag))
            script.append("mkdir -p ./%s.run && cd ./%s.run" % (tag, tag))
            script.append("../%s </dev/null >'%s/%s.out' 2>'%s/%s.err'; echo $? >'%s/%s.rc'"
                          % (tag, runs_wsl, tag, runs_wsl, tag, runs_wsl, tag))
            script.append("cd ..")
        script.append("cd / && rm -rf '%s'" % linux_root)
        script_path = os.path.join(root, "run.sh")
        with open(script_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(script) + "\n")
        done = subprocess.run(["wsl.exe", "-e", "sh", wsl_path(script_path)],
                              capture_output=True, timeout=WSL_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-2000:])

        agreed: "list[str]" = []
        differed: "list[str]" = []
        for name, tag in built:
            with open(os.path.join(runs, tag + ".rc"), encoding="ascii") as handle:
                rc = int(handle.read().strip()) & 0xFF
            with open(os.path.join(runs, tag + ".out"), "rb") as handle:
                out = handle.read()
            with open(os.path.join(runs, tag + ".err"), "rb") as handle:
                err = handle.read()
            if (rc, out, err) == windows[name]:
                agreed.append(name)
            else:
                differed.append("%s (لينكس=%r ويندوز=%r)" % (name, (rc, out[-300:], err[-300:]),
                                                           tuple(x if isinstance(x, int) else x[-300:]
                                                                 for x in windows[name])))

        print("\nلينكس: اتفق %d، اترفض %d، اختلف %d" % (len(agreed), len(refused), len(differed)))
        if reasons:
            print("أسباب الرفض:")
            for why, count in sorted(reasons.items(), key=lambda kv: -kv[1])[:15]:
                print("  %4d  %s" % (count, why))

        self.assertEqual(differed, [], "برامج بتتصرّف غير ويندوز على لينكس:\n" + "\n".join(differed))
        self.assertGreaterEqual(len(agreed), AGREED_AT_LEAST,
                                "التغطية نزلت: %d اتفقوا، والحد الأدنى %d (اترفض %d)"
                                % (len(agreed), AGREED_AT_LEAST, len(refused)))

    def test_the_host_surface_behaves_like_windows(self) -> None:
        """Arguments, stdin, files, stderr and the exit code -- through ``نظام.مضيف``.

        The corpus runs every program with no arguments and no input, so it never
        reaches half of the host surface: ``مضيف_وسيطات`` (a Windows command line
        split by ``CommandLineToArgvW`` rules on one side, ``/proc/self/cmdline``
        on the other), reading stdin, and the file calls.  This program touches
        each of them, and both runs must also match the text written here -- two
        builds agreeing on the wrong answer would otherwise pass.
        """
        root = self._tmp.name
        source = os.path.join(root, "مضيف.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(HOST_PROGRAM)
        win_img = os.path.join(root, "مضيف.exe")
        lx_img = os.path.join(root, "host_lx")
        for target, image in (("arm64", win_img), ("لينكس-arm64", lx_img)):
            ok, err = self._build(source, target, image)
            self.assertTrue(ok, err[-2000:])

        stdin = "سطر من الدخل\n".encode("utf-8")
        win_cwd = os.path.join(root, "host.win")
        os.makedirs(win_cwd, exist_ok=True)
        done = subprocess.run([win_img, "أ", "ب ج"], cwd=win_cwd, input=stdin,
                              capture_output=True, timeout=RUN_TIMEOUT)
        windows = (done.returncode, done.stdout, done.stderr)

        done = wsl("d=$(mktemp -d) && cp '%s' \"$d/h\" && chmod +x \"$d/h\" && cd \"$d\" && "
                   "./h أ 'ب ج'; rc=$?; cd / && rm -rf \"$d\"; exit $rc"
                   % wsl_path(lx_img), stdin=stdin)
        linux = (done.returncode, done.stdout, done.stderr)

        expected = (5, HOST_STDOUT.encode("utf-8"), "على الأخطاء\n".encode("utf-8"))
        self.assertEqual(windows, expected, "ويندوز نفسه مش بيطلّع المتوقّع")
        self.assertEqual(linux, expected, "لينكس مش بيطلّع زي ويندوز")

    def test_segments_are_never_writable_and_executable(self) -> None:
        """Each section gets its own ``PT_LOAD`` with its own permissions.

        The raw-image bridge this slice replaces was one read-write-execute
        segment.  Checked by reading the program headers, not by trusting the
        writer: no loadable segment may be both ``PF_W`` and ``PF_X``, the code
        must be executable, and ``PT_GNU_STACK`` must be present and not
        executable -- without it the kernel falls back to an executable stack.
        """
        program = dict(golden())["03_int_arith"]
        image = os.path.join(self._tmp.name, "segments")
        ok, err = self._build(program, "لينكس-arm64", image)
        self.assertTrue(ok, err[-2000:])
        with open(image, "rb") as handle:
            data = handle.read()
        self.assertEqual(data[:4], b"\x7fELF")
        phoff = int.from_bytes(data[32:40], "little")
        phentsize = int.from_bytes(data[54:56], "little")
        phnum = int.from_bytes(data[56:58], "little")
        loads, stack = [], None
        for i in range(phnum):
            at = phoff + i * phentsize
            p_type = int.from_bytes(data[at:at + 4], "little")
            p_flags = int.from_bytes(data[at + 4:at + 8], "little")
            if p_type == 1:
                loads.append(p_flags)
            elif p_type == 0x6474E551:
                stack = p_flags
        PF_X, PF_W = 1, 2
        self.assertTrue(loads)
        self.assertEqual([f for f in loads if f & PF_W and f & PF_X], [], "مقطع قابل للكتابة والتنفيذ")
        self.assertTrue(any(f & PF_X for f in loads), "مفيش مقطع كود")
        self.assertIsNotNone(stack, "مفيش PT_GNU_STACK")
        self.assertFalse(stack & PF_X, "المكدس قابل للتنفيذ")


#: البرنامج بتاع «سطح المضيف»، والخرج اللي لازم يطلّعه على النظامين.
HOST_PROGRAM = """\
هات نظام.ملفات باسم ملفات
هات من نظام.ملفات { مشكلة_ملف }

دالة ابدأ(): فاضي والا مشكلة_ملف {
    خلي و_ = نظام.وسيطات(&نظام.مخصص_عمومي) والا { اطبع("مفيش ذاكرة") ؛ رجّع }
    اطبع("وسيطات: {و_.طول - ١}")
    حط ي: مقاس = ١
    طول ما ي < و_.طول {
        اطبع("[{و_[ي]}]")
        ي += ١
    }
    حط مخزن: [٦٤]بايت = [٠؛ ٦٤]
    خلي ن = نظام.إدخال.اقرا(مخزن[..])؟
    اطبع("دخل: {ن} بايت")
    ملفات.اكتب_كله("مضيف_تجربة.txt"، "سطر أول\\nسطر تاني\\n".بايتات())؟
    اطبع("موجود: {ملفات.موجود("مضيف_تجربة.txt")}")
    خلي محتوى = ملفات.اقرا_كله("مضيف_تجربة.txt"، &نظام.مخصص_عمومي)؟
    اطبع("اتقرا: {محتوى.طول}")
    ملفات.امسح("مضيف_تجربة.txt")؟
    اطبع("بعد المسح: {ملفات.موجود("مضيف_تجربة.txt")}")
    _ = نظام.أخطاء.اكتب("على الأخطاء\\n".بايتات())؟
    شوف ملفات.اقرا_كله("مش_موجود.txt"، &نظام.مخصص_عمومي) {
        تمام(_) يبقى اطبع("غريبة")
        مشكلة(غ) يبقى اطبع("غلط: {غ}")
    }
    نظام.اطلع(٥)
}
"""

HOST_STDOUT = """\
وسيطات: 2
[أ]
[ب ج]
دخل: 23 بايت
موجود: صح
اتقرا: 30
بعد المسح: غلط
غلط: الملف مش موجود
"""


if __name__ == "__main__":
    unittest.main(verbosity=2)
