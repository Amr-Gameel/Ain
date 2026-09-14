"""The golden corpus on Linux, arm64 and x86-64: static ELF, judged by the kernel.

M9's Linux half (``مترجم/خطة-لينكس.md``).  Every program under
``tests/programs/`` is built twice by the stage-1 compiler, both times with the
real library (``مكتبة/``):

* ``--هدف arm64`` -- a Windows PE, run here: the reference;
* ``--هدف لينكس-arm64`` / ``--هدف لينكس-x64`` -- a static ELF, run by a real
  Linux kernel: WSL's aarch64 kernel on this laptop, and ``ainbox`` (an LXC
  container on an always-on Proxmox host) for x86-64.

and the two runs must match: same stdout, same stderr, same exit code.  The
Linux builds share the whole compiler with the Windows one -- checker, IR,
selector, encoders -- and differ in exactly the pieces M9 added: the ELF
writer taking the generator's sections (one ``PT_LOAD`` each, no RWX bridge),
the runtimes' ``svc #0``/``syscall`` routines, ``نظام.مضيف`` resolving to
``نظام.لينكس``, and ``نظام.نواة_لينكس`` resolving to the machine's syscall
numbers.  So a difference is a defect in one of those, and the kernel -- not a
disassembler that agrees with whoever wrote it -- is the witness.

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

One round trip, not one per program
-----------------------------------
``wsl.exe`` costs about half a second to start and ``ssh`` about as much.  The
images go over once with a script that runs them all, and the streams come back
once.  WSL reads them from ``/mnt/c`` and copies them into the Linux filesystem
first (``/mnt/c`` may be mounted ``noexec``); the x86-64 box gets a tar on
stdin and returns a tar on stdout -- ``ssh -T``, no pty, because a pty turns
every LF into CRLF and every line would look like a difference.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_spec_samples import stage0_build  # noqa: E402
from target_refusal import refusal_reasons  # noqa: E402
from test_c_corpus import golden  # noqa: E402
from test_elf_smoke import wsl, wsl_available, wsl_path  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 60.0
BATCH_TIMEOUT = 1200.0

#: The x86-64 box, as named in ``~/.ssh/config``.  Key-based only.
X64_HOST = os.environ.get("AIN_LINUX_X64_HOST", "ainbox")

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

HOST_ARGS = ["أ", "ب ج"]
HOST_STDIN = "سطر من الدخل\n".encode("utf-8")


def ssh_available(host: str) -> bool:
    try:
        done = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
                               host, "uname -m"], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and done.stdout.strip() == b"x86_64"


def shell_quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


class _LinuxBase:
    """What both kernels share: build, compare, report. Subclasses say how to run."""

    TARGET = ""
    MACHINE_X = 0
    AGREED_AT_LEAST = 0
    maxDiff = None
    _tmp = None

    @classmethod
    def _require(cls) -> None:  # pragma: no cover - overridden
        raise NotImplementedError

    @classmethod
    def setUpClass(cls) -> None:
        cls._require()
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

    def _run_batch(self, root: str, tags: "list[str]") -> "dict[str, tuple[int, bytes, bytes]]":
        raise NotImplementedError

    def _run_one(self, image: str, args: "list[str]", stdin: bytes) -> "tuple[int, bytes, bytes]":
        raise NotImplementedError

    #: برامج ويندوز بس: بتنادي `kernel32` بـ«بره» على طول. من M15 W-9 لينكس الأصلية بتستورد، فالبرنامج
    #: بيتبني صورة ديناميكية والمحمّل بيرفضها («kernel32: cannot open shared object file») — ده
    #: التصرّف الصح، مش اختلاف. بيتعدّوا في «اترفض» بالسبب ده.
    WINDOWS_ONLY = {"31_ffi_writefile": "بيستورد kernel32 على طول — برنامج ويندوز"}

    def test_no_program_differs_and_the_ratchet_holds(self) -> None:
        programs = golden()
        self.assertGreater(len(programs), 20, "المدوّنة صغيرة على غير المتوقّع")
        root = os.path.join(self._tmp.name, self.TARGET)
        os.makedirs(root, exist_ok=True)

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
            if name in self.WINDOWS_ONLY:
                why = self.WINDOWS_ONLY[name]
                reasons[why] = reasons.get(why, 0) + 1
                refused.append(name)
                continue
            lx_img = os.path.join(root, tag)
            ok, err = self._build(entry, self.TARGET, lx_img)
            if not ok:
                # «لينكس: …» من المولّد، أو «… (لينكس-…)» من المدقق (M11 W-5).
                lines = refusal_reasons(err, "لينكس:", self.TARGET)
                self.assertTrue(lines, "%s: بناء لينكس فشل من غير سطر رفض (كراش؟):\n%s"
                                % (name, err[:800]))
                for why in lines:
                    reasons[why] = reasons.get(why, 0) + 1
                refused.append(name)
                continue
            cwd = os.path.join(root, tag + ".win")
            os.makedirs(cwd, exist_ok=True)
            done = subprocess.run([win_img], cwd=cwd, stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=RUN_TIMEOUT)
            windows[name] = (done.returncode & 0xFF, done.stdout, done.stderr)
            built.append((name, tag))

        results = self._run_batch(root, [tag for _name, tag in built])

        agreed: "list[str]" = []
        differed: "list[str]" = []
        for name, tag in built:
            rc, out, err = results[tag]
            if (rc & 0xFF, out, err) == windows[name]:
                agreed.append(name)
            else:
                w = windows[name]
                differed.append("%s (لينكس=%r ويندوز=%r)"
                                % (name, (rc, out[-300:], err[-300:]), (w[0], w[1][-300:], w[2][-300:])))

        print("\n%s: اتفق %d، اترفض %d، اختلف %d"
              % (self.TARGET, len(agreed), len(refused), len(differed)))
        if reasons:
            print("أسباب الرفض:")
            for why, count in sorted(reasons.items(), key=lambda kv: -kv[1])[:15]:
                print("  %4d  %s" % (count, why))

        self.assertEqual(differed, [], "برامج بتتصرّف غير ويندوز على لينكس:\n" + "\n".join(differed))
        self.assertGreaterEqual(len(agreed), self.AGREED_AT_LEAST,
                                "التغطية نزلت: %d اتفقوا، والحد الأدنى %d (اترفض %d)"
                                % (len(agreed), self.AGREED_AT_LEAST, len(refused)))

    def test_the_host_surface_behaves_like_windows(self) -> None:
        """Arguments, stdin, files, stderr and the exit code -- through ``نظام.مضيف``.

        The corpus runs every program with no arguments and no input, so it never
        reaches half of the host surface: ``مضيف_وسيطات`` (a Windows command line
        split by ``CommandLineToArgvW`` rules on one side, ``/proc/self/cmdline``
        on the other), reading stdin, and the file calls.  This program touches
        each of them, and both runs must also match the text written here -- two
        builds agreeing on the wrong answer would otherwise pass.
        """
        root = os.path.join(self._tmp.name, self.TARGET + "-host")
        os.makedirs(root, exist_ok=True)
        source = os.path.join(root, "مضيف.عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(HOST_PROGRAM)
        win_img = os.path.join(root, "مضيف.exe")
        lx_img = os.path.join(root, "host")
        for target, image in (("arm64", win_img), (self.TARGET, lx_img)):
            ok, err = self._build(source, target, image)
            self.assertTrue(ok, err[-2000:])

        win_cwd = os.path.join(root, "host.win")
        os.makedirs(win_cwd, exist_ok=True)
        done = subprocess.run([win_img] + HOST_ARGS, cwd=win_cwd, input=HOST_STDIN,
                              capture_output=True, timeout=RUN_TIMEOUT)
        windows = (done.returncode, done.stdout, done.stderr)
        linux = self._run_one(lx_img, HOST_ARGS, HOST_STDIN)

        expected = (5, HOST_STDOUT.encode("utf-8"), "على الأخطاء\n".encode("utf-8"))
        self.assertEqual(windows, expected, "ويندوز نفسه مش بيطلّع المتوقّع")
        self.assertEqual(linux, expected, "لينكس مش بيطلّع زي ويندوز")

    def test_segments_are_never_writable_and_executable(self) -> None:
        """Each section gets its own ``PT_LOAD`` with its own permissions.

        The raw-image bridge this replaced was one read-write-execute segment.
        Checked by reading the program headers, not by trusting the writer: the
        machine is right, no loadable segment is both ``PF_W`` and ``PF_X``, the
        code is executable, and ``PT_GNU_STACK`` is present and not executable --
        without it the kernel falls back to an executable stack.
        """
        program = dict(golden())["03_int_arith"]
        image = os.path.join(self._tmp.name, self.TARGET + "-segments")
        ok, err = self._build(program, self.TARGET, image)
        self.assertTrue(ok, err[-2000:])
        with open(image, "rb") as handle:
            data = handle.read()
        self.assertEqual(data[:4], b"\x7fELF")
        self.assertEqual(int.from_bytes(data[18:20], "little"), self.MACHINE_X)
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


@unittest.skipUnless(sys.platform == "win32", "المقارنة محتاجة ويندوز ولينكس مع بعض")
class LinuxArm64Corpus(_LinuxBase, unittest.TestCase):
    """aarch64: WSL's kernel on this laptop."""

    TARGET = "لينكس-arm64"
    MACHINE_X = 183            # EM_AARCH64
    AGREED_AT_LEAST = 55

    @classmethod
    def _require(cls) -> None:
        if not wsl_available():
            raise unittest.SkipTest("مفيش لينكس arm64 تحت wsl.exe")

    def _run_batch(self, root, tags):
        runs = os.path.join(root, "runs")
        os.makedirs(runs, exist_ok=True)
        linux_root = wsl("mktemp -d").stdout.decode("utf-8").strip()
        self.assertTrue(linux_root.startswith("/"), "مش قادر أعمل مجلد مؤقت في WSL")
        runs_wsl = wsl_path(runs)
        root_wsl = wsl_path(root)
        script = ["set -u", "cd '%s'" % linux_root]
        for tag in tags:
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
                              capture_output=True, timeout=BATCH_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-2000:])
        results = {}
        for tag in tags:
            with open(os.path.join(runs, tag + ".rc"), encoding="ascii") as handle:
                rc = int(handle.read().strip())
            with open(os.path.join(runs, tag + ".out"), "rb") as handle:
                out = handle.read()
            with open(os.path.join(runs, tag + ".err"), "rb") as handle:
                err = handle.read()
            results[tag] = (rc, out, err)
        return results

    def _run_one(self, image, args, stdin):
        quoted = " ".join(shell_quote(a) for a in args)
        done = wsl("d=$(mktemp -d) && cp '%s' \"$d/h\" && chmod +x \"$d/h\" && cd \"$d\" && "
                   "./h %s; rc=$?; cd / && rm -rf \"$d\"; exit $rc" % (wsl_path(image), quoted),
                   stdin=stdin)
        return (done.returncode, done.stdout, done.stderr)


@unittest.skipUnless(sys.platform == "win32", "المقارنة محتاجة ويندوز ولينكس مع بعض")
class LinuxX64Corpus(_LinuxBase, unittest.TestCase):
    """x86-64: a real kernel on ``ainbox``, reached over key-based ssh."""

    TARGET = "لينكس-x64"
    MACHINE_X = 62             # EM_X86_64
    AGREED_AT_LEAST = 55

    @classmethod
    def _require(cls) -> None:
        if not ssh_available(X64_HOST):
            raise unittest.SkipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)

    def _ssh(self, command: str, stdin: bytes) -> "subprocess.CompletedProcess[bytes]":
        return subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               X64_HOST, command], input=stdin, capture_output=True,
                              timeout=BATCH_TIMEOUT)

    def _run_batch(self, root, tags):
        script = ["set -u"]
        for tag in tags:
            script.append("chmod +x ./%s && mkdir -p ./%s.run && cd ./%s.run" % (tag, tag, tag))
            script.append("../%s </dev/null >../out/%s.out 2>../out/%s.err; echo $? >../out/%s.rc"
                          % (tag, tag, tag, tag))
            script.append("cd ..")
        packed = io.BytesIO()
        with tarfile.open(fileobj=packed, mode="w") as tar:
            for tag in tags:
                tar.add(os.path.join(root, tag), arcname=tag)
            body = ("\n".join(script) + "\n").encode("utf-8")
            info = tarfile.TarInfo("run.sh")
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
        done = self._ssh('d=$(mktemp -d) && cd "$d" && tar -x && mkdir out && sh run.sh >/dev/null 2>&1; '
                         'tar -c -C out .; cd / && rm -rf "$d"', packed.getvalue())
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-2000:])
        files = {}
        with tarfile.open(fileobj=io.BytesIO(done.stdout), mode="r") as tar:
            for member in tar.getmembers():
                if member.isfile():
                    files[os.path.basename(member.name)] = tar.extractfile(member).read()
        results = {}
        for tag in tags:
            results[tag] = (int(files[tag + ".rc"].strip()), files[tag + ".out"], files[tag + ".err"])
        return results

    def _run_one(self, image, args, stdin):
        with open(image, "rb") as handle:
            data = handle.read()
        # نداءين مش نداء واحد: `head -c` على أنبوبة ممكن يقرا أكتر من اللي
        # طالبه، فكان هياكل أول الدخل اللي البرنامج مستنيه.
        up = self._ssh('d=$(mktemp -d) && cat > "$d/h" && chmod +x "$d/h" && echo "$d"', data)
        self.assertEqual(up.returncode, 0, up.stderr.decode("utf-8", "replace"))
        where = up.stdout.decode("utf-8").strip()
        quoted = " ".join(shell_quote(a) for a in args)
        done = self._ssh("cd %s && ./h %s; rc=$?; cd / && rm -rf %s; exit $rc"
                         % (shell_quote(where), quoted, shell_quote(where)), stdin)
        return (done.returncode, done.stdout, done.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
