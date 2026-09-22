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

The same compiler through C
---------------------------
``--هدف سي-لينكس-arm64`` emits the compiler as one C file whose runtime talks to
the kernel (a small ``__asm__`` stub per architecture for ``ain_sys`` and
``_start``; no libc, D-8).  clang cross-compiles it for ``aarch64-linux-gnu``
on this Windows host, and under WSL that binary builds the compiler for
``لينكس-arm64``.  The result must be **byte-identical** to what the native
Linux compiler builds from the same source at the same paths -- every
function of the compiler ran through clang's code instead of ours to get
there.

On x86-64
---------
``ainbox`` (an LXC container, 512 MB of RAM) runs the same fixpoint: the
Windows compiler cross-builds the compiler for ``لينكس-x64``, and on the box it
builds a program and then itself three times, ``ع٢ == ع٣ == ع٤``.  That did not
fit at first -- the compiler ran on one arena whose ``سيب`` did nothing, peaked
at 1.2 GB, and the first attempt swapped the container until SSH stopped
answering.  On the general allocator the peak is about 310 MB, same bytes, same
time.

And the C route there too: the Linux x64 compiler generated natively and the
one clang built from ``--هدف سي-لينكس-x64`` build every golden program on the
box to byte-identical images -- both fail the same way on the programs written
for ``مكتبة٠``'s allocator interface.

And, because the overlay carries *copies* of ``مكتبة/نظام/لينكس*.عين`` (a
library root cannot see another root's files), a test that the copies still
match their originals.
"""

from __future__ import annotations

import io
import os
import shutil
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
from test_elf_smoke import wsl_available, wsl_path  # noqa: E402
from test_c_corpus import golden  # noqa: E402
from test_linux_corpus import X64_HOST, ssh_available  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY0 = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
LIBRARY = os.path.join(PROJECT, "مكتبة")
OVERLAY = os.path.join(PROJECT, "bootstrap", "تراكب_لينكس")
TIMEOUT = 1800.0

HELLO = 'دالة ابدأ() {\n    اطبع("أهلا من مترجم عين شغال على لينكس")\n}\n'
CLANG_LINUX = ["-O2", "-nostdlib", "-static", "-ffreestanding", "-fno-builtin",
               "-fno-sanitize=undefined", "-fuse-ld=lld", "-w"]


def for_library0(text: str) -> str:
    """النسخة زي ما التراكب بيشيلها: `مكتبة٠` المتجمّدة فيها `مخصص` نوع مش صفة، فـ`&أي مخصص` بتبقى `&مخصص`."""
    return text.replace("&أي مخصص", "&مخصص")


class OverlayCopies(unittest.TestCase):
    """M-8: التراكب فيه سطح خاص بيه وبدايل مطابقة لنسخ المكتبة (بعد `for_library0`)."""

    def test_the_overlay_linux_modules_match_the_library(self) -> None:
        for name in ("لينكس.عين", "لينكس_arm64.عين", "لينكس_x64.عين", "نواة_لينكس.عين"):
            with open(os.path.join(LIBRARY, "نظام", name), encoding="utf-8") as handle:
                original = for_library0(handle.read())
            with open(os.path.join(OVERLAY, "مكتبة", "نظام", name), encoding="utf-8") as handle:
                copy = handle.read()
            self.assertTrue(copy == original, "نسخة التراكب من %s اتفرقت عن المكتبة" % name)

    @staticmethod
    def _surface_elements(path: str) -> "list[str]":
        """سطور العناصر (`عام …` و`@…` قبلها) من غير سطور `@على … هات` والتعليقات."""
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
        body = [ln.rstrip() for ln in lines
                if ln.strip() and not ln.lstrip().startswith("//") and "هات" not in ln]
        return body

    def test_the_overlay_surface_has_the_shipped_elements(self) -> None:
        shipped = [for_library0(e) for e in self._surface_elements(os.path.join(LIBRARY, "نظام", "مضيف.عين"))]
        overlay = self._surface_elements(os.path.join(OVERLAY, "مكتبة", "نظام", "مضيف.عين"))
        self.assertEqual(overlay, shipped)
        with open(os.path.join(OVERLAY, "مكتبة", "نظام", "مضيف.عين"), encoding="utf-8") as handle:
            lines = [ln for ln in handle.read().split("\n") if ln.startswith("@على")]
        self.assertEqual(lines, ["@على(لينكس) هات نظام.لينكس"])

    def test_a_replaced_file_is_neither_surface_nor_alternative(self) -> None:
        """ملف التراكب اللي بيبدّل ملف في `مكتبة٠` ما ينفعش يبقى سطح ولا بديل في `مكتبة/`."""
        replaced = []
        for dirpath, _, filenames in os.walk(os.path.join(OVERLAY, "مكتبة")):
            for name in filenames:
                rel = os.path.relpath(os.path.join(dirpath, name), os.path.join(OVERLAY, "مكتبة"))
                if os.path.exists(os.path.join(LIBRARY0, rel)):
                    replaced.append(rel)
        self.assertEqual(sorted(replaced), sorted(["نظام.عين", "ذاكرة.عين", os.path.join("نظام", "ملفات.عين")]))
        targets = set()
        for dirpath, _, filenames in os.walk(LIBRARY):
            for name in filenames:
                if name.endswith(".عين"):
                    with open(os.path.join(dirpath, name), encoding="utf-8") as handle:
                        for ln in handle:
                            if ln.startswith("@على") and " هات " in ln:
                                targets.add(ln.split(" هات ", 1)[1].strip())
        for rel in replaced:
            module = rel[: -len(".عين")].replace(os.sep, ".")
            self.assertNotIn(module, targets)
            with open(os.path.join(OVERLAY, "مكتبة", rel), encoding="utf-8") as handle:
                self.assertNotIn("@على", handle.read())


@unittest.skipUnless(sys.platform == "win32", "بيبني بمترجم ويندوز")
class OverlayMutation(unittest.TestCase):
    """اختبار الطفرة على نسخة التراكب: توقيع مختلف في بديل التراكب بيوقع بناء الإقلاع."""

    def test_a_changed_overlay_signature_breaks_the_bootstrap_build(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-overlay-mutation-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين.exe")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:4000])
            overlay = os.path.join(d, "تراكب")
            shutil.copytree(OVERLAY, overlay)
            path = os.path.join(overlay, "مكتبة", "نظام", "لينكس.عين")
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
            self.assertEqual(source.count("عام دالة مضيف_اقفل(مقبض: مقاس) {"), 1)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(source.replace("عام دالة مضيف_اقفل(مقبض: مقاس) {", "عام دالة مضيف_اقفل(مقبض: ط٦٤) {"))
            done = subprocess.run([native, "ابني", ENTRY, "--مكتبة", LIBRARY0, "--تراكب", overlay,
                                   "--هدف", "لينكس-arm64", "--ناتج", os.path.join(d, "ain")],
                                  capture_output=True, timeout=TIMEOUT)
            err = done.stderr.decode("utf-8", "replace")
            self.assertNotEqual(done.returncode, 0, err[-2000:])
            self.assertIn("«مضيف_اقفل» في «نظام.لينكس» مش زي تصريحها في السطح «نظام.مضيف»", err)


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
        cls.cross = os.path.join(cls._tmp.name, "ain1")
        done = subprocess.run([cls.native, "ابني", ENTRY, "--مكتبة", LIBRARY0, "--تراكب", OVERLAY,
                               "--هدف", "لينكس-arm64", "--ناتج", cls.cross],
                              capture_output=True, timeout=TIMEOUT)
        if not os.path.exists(cls.cross):
            raise AssertionError(done.stderr.decode("utf-8", "replace")[-3000:])
        with open(os.path.join(cls._tmp.name, "h.عين"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(HELLO)

    def _wsl_script(self, name: str, lines: "list[str]") -> str:
        script_path = os.path.join(self._tmp.name, name)
        with open(script_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines) + "\n")
        done = subprocess.run(["wsl.exe", "-e", "sh", wsl_path(script_path)],
                              capture_output=True, timeout=TIMEOUT)
        out = done.stdout.decode("utf-8", "replace")
        self._report = out + done.stderr.decode("utf-8", "replace")[-2000:]
        return out

    def _build_line(self, compiler: str, out: str) -> str:
        entry, lib0, overlay = (wsl_path(p) for p in (ENTRY, LIBRARY0, OVERLAY))
        return ("./%s ابني '%s' --مكتبة '%s' --تراكب '%s' --هدف لينكس-arm64 --ناتج %s"
                % (compiler, entry, lib0, overlay, out))

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_the_linux_compiler_runs_and_reaches_a_fixpoint(self) -> None:
        here, lib = wsl_path(self._tmp.name), wsl_path(LIBRARY)
        out = self._wsl_script("selfhost.sh", [
            "set -u",
            'w=$(mktemp -d) && cd "$w"',
            "cp '%s/ain1' ./ain1 && chmod +x ./ain1" % here,
            "./ain1 ابني '%s/h.عين' --مكتبة '%s' --هدف لينكس-arm64 --ناتج h; echo \"build-hello=$?\"" % (here, lib),
            "./h; echo \"run-hello=$?\"",
            self._build_line("ain1", "ain2") + '; echo "build2=$?"',
            self._build_line("ain2", "ain3") + '; echo "build3=$?"',
            self._build_line("ain3", "ain4") + '; echo "build4=$?"',
            'cmp -s ain2 ain3 && echo "same23"',
            'cmp -s ain3 ain4 && echo "same34"',
            'cd / && rm -rf "$w"',
        ])
        for line in ("build-hello=0", "أهلا من مترجم عين شغال على لينكس", "run-hello=0",
                     "build2=0", "build3=0", "build4=0", "same23", "same34"):
            self.assertIn(line, out, self._report)

    def test_run_defaults_to_the_host(self) -> None:
        """ط-١٤: مترجم لينكس بيشغّل من غير `--هدف` — الافتراضي هو المضيف، مش ويندوز arm64.

        قبل كده: «الهدف arm64 ما بيتشغّلش هنا: ده ويندوز والمضيف لينكس».
        """
        here, lib = wsl_path(self._tmp.name), wsl_path(LIBRARY)
        out = self._wsl_script("run_default.sh", [
            "set -u",
            'w=$(mktemp -d) && cd "$w"',
            "cp '%s/ain1' ./ain1 && chmod +x ./ain1" % here,
            "./ain1 شغّل '%s/h.عين' --مكتبة '%s'; echo \"run-default=$?\"" % (here, lib),
            "./ain1 ابني '%s/h.عين' --مكتبة '%s' --ناتج h2; echo \"build-default=$?\"" % (here, lib),
            "head -c 4 h2 | od -An -c | tr -d ' '",
            'cd / && rm -rf "$w"',
        ])
        for line in ("أهلا من مترجم عين شغال على لينكس", "run-default=0", "build-default=0", "177ELF"):
            self.assertIn(line, out, self._report)

    def test_the_compiler_through_c_builds_the_same_linux_compiler(self) -> None:
        clang = shutil.which("clang")
        if clang is None:
            self.skipTest("مفيش clang يعدّي سي للينكس")
        d = self._tmp.name
        source = os.path.join(d, "ain.c")
        done = subprocess.run([self.native, "ابني", ENTRY, "--مكتبة", LIBRARY0, "--تراكب", OVERLAY,
                               "--هدف", "سي-لينكس-arm64", "--ناتج", source],
                              capture_output=True, timeout=TIMEOUT)
        self.assertTrue(os.path.exists(source), done.stderr.decode("utf-8", "replace")[-3000:])
        image = os.path.join(d, "ainc")
        done = subprocess.run([clang, "--target=aarch64-linux-gnu", *CLANG_LINUX, source, "-o", image],
                              capture_output=True, timeout=TIMEOUT)
        self.assertTrue(os.path.exists(image), done.stderr.decode("utf-8", "replace")[-3000:])

        here, lib = wsl_path(d), wsl_path(LIBRARY)
        out = self._wsl_script("through_c.sh", [
            "set -u",
            'w=$(mktemp -d) && cd "$w"',
            "cp '%s/ain1' ./ain1 && cp '%s/ainc' ./ainc && chmod +x ./ain1 ./ainc" % (here, here),
            "./ainc ابني '%s/h.عين' --مكتبة '%s' --هدف لينكس-arm64 --ناتج h; echo \"build-hello=$?\"" % (here, lib),
            "./h; echo \"run-hello=$?\"",
            self._build_line("ainc", "by_c") + '; echo "build-c=$?"',
            self._build_line("ain1", "by_native") + '; echo "build-native=$?"',
            'cmp -s by_c by_native && echo "same"',
            'cd / && rm -rf "$w"',
        ])
        for line in ("build-hello=0", "أهلا من مترجم عين شغال على لينكس", "run-hello=0",
                     "build-c=0", "build-native=0", "same"):
            self.assertIn(line, out, self._report)


@unittest.skipUnless(sys.platform == "win32", "بيبني من ويندوز وبيشغّل على ainbox")
class LinuxX64SelfHost(unittest.TestCase):
    """The compiler on a real x86-64 Linux kernel, rebuilding itself to a fixpoint."""

    def test_the_x64_linux_compiler_reaches_a_fixpoint_on_the_box(self) -> None:
        if not ssh_available(X64_HOST):
            self.skipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)
        with tempfile.TemporaryDirectory(prefix="ain-linux-x64-self-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين.exe")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:4000])
            ainx = os.path.join(d, "ainx")
            done = subprocess.run([native, "ابني", ENTRY, "--مكتبة", LIBRARY0, "--تراكب", OVERLAY,
                                   "--هدف", "لينكس-x64", "--ناتج", ainx],
                                  capture_output=True, timeout=TIMEOUT)
            self.assertTrue(os.path.exists(ainx), done.stderr.decode("utf-8", "replace")[-3000:])

            # المصادر بمسارات نسبية تحت `src/`: نفس الشجرة، فالبنيات التلاتة على
            # الصندوق بتشوف نفس المسارات وتطلع بنفس البايتات.
            build = ('./%s ابني "$S/مترجم/عين.عين" --مكتبة "$S/bootstrap/مكتبة٠" '
                     '--تراكب "$S/bootstrap/تراكب_لينكس" --هدف لينكس-x64 --ناتج %s')
            lines = [
                "set -u",
                "chmod +x ./ainx",
                'S="$(pwd)/src"',
                "cp ./ainx ./ain1",
                './ain1 ابني h.عين --مكتبة "$S/مكتبة" --هدف لينكس-x64 --ناتج h; echo "build-hello=$?"',
                './h; echo "run-hello=$?"',
                build % ("ain1", "ain2") + '; echo "build2=$?"',
                build % ("ain2", "ain3") + '; echo "build3=$?"',
                build % ("ain3", "ain4") + '; echo "build4=$?"',
                'cmp -s ain2 ain3 && echo "same23"',
                'cmp -s ain3 ain4 && echo "same34"',
            ]
            bundle = io.BytesIO()
            with tarfile.open(fileobj=bundle, mode="w", format=tarfile.PAX_FORMAT) as tar:
                tar.add(ainx, "ainx")
                compiler_dir = os.path.dirname(ENTRY)
                for root, dirs, files in os.walk(compiler_dir):
                    dirs[:] = [x for x in dirs if x != "اختبارات"]
                    for name in files:
                        if name.endswith(".عين") or name.endswith(".حزمة"):
                            full = os.path.join(root, name)
                            rel = os.path.relpath(full, PROJECT).replace(os.sep, "/")
                            tar.add(full, "src/" + rel)
                for folder in (LIBRARY0, OVERLAY, LIBRARY):
                    rel = os.path.relpath(folder, PROJECT).replace(os.sep, "/")
                    tar.add(folder, "src/" + rel, filter=lambda i: None if "__pycache__" in i.name else i)
                hello = HELLO.encode("utf-8")
                info = tarfile.TarInfo("h.عين")
                info.size = len(hello)
                tar.addfile(info, io.BytesIO(hello))
                data = ("\n".join(lines) + "\n").encode("utf-8")
                info = tarfile.TarInfo("run.sh")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            done = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", X64_HOST,
                                   'd=$(mktemp -d) && cd "$d" && tar -x && sh run.sh 2>&1; cd / && rm -rf "$d"'],
                                  input=bundle.getvalue(), capture_output=True, timeout=TIMEOUT)
            out = done.stdout.decode("utf-8", "replace")
            for line in ("build-hello=0", "أهلا من مترجم عين شغال على لينكس", "run-hello=0",
                         "build2=0", "build3=0", "build4=0", "same23", "same34"):
                self.assertIn(line, out, out[-3000:])


@unittest.skipUnless(sys.platform == "win32", "بيبني من ويندوز وبيشغّل على ainbox")
class LinuxX64ThroughC(unittest.TestCase):
    """The native and the clang-built Linux x64 compilers, program by program."""

    #: Golden programs both compilers build to the same image.  A ratchet.
    AGREED_AT_LEAST = 54

    def test_the_c_built_compiler_builds_the_same_images(self) -> None:
        clang = shutil.which("clang")
        if clang is None:
            self.skipTest("مفيش clang يعدّي سي للينكس")
        if not ssh_available(X64_HOST):
            self.skipTest("مفيش لينكس x86-64 على «%s»" % X64_HOST)
        with tempfile.TemporaryDirectory(prefix="ain-linux-x64-c-", ignore_cleanup_errors=True) as d:
            native = os.path.join(d, "عين.exe")
            ok, text = stage0_build(ENTRY, native)
            self.assertTrue(ok, text[:4000])
            ainx = os.path.join(d, "ainx")
            source = os.path.join(d, "ain.c")
            for target, out in (("لينكس-x64", ainx), ("سي-لينكس-x64", source)):
                done = subprocess.run([native, "ابني", ENTRY, "--مكتبة", LIBRARY0, "--تراكب", OVERLAY,
                                       "--هدف", target, "--ناتج", out],
                                      capture_output=True, timeout=TIMEOUT)
                self.assertTrue(os.path.exists(out), done.stderr.decode("utf-8", "replace")[-3000:])
            ainc = os.path.join(d, "ainc")
            done = subprocess.run([clang, "--target=x86_64-linux-gnu", *CLANG_LINUX, source, "-o", ainc],
                                  capture_output=True, timeout=TIMEOUT)
            self.assertTrue(os.path.exists(ainc), done.stderr.decode("utf-8", "replace")[-3000:])

            names = [name for name, entry in golden() if entry.endswith(name + ".عين")]
            lines = ["chmod +x ./ainx ./ainc", "mkdir -p a c"]
            for name in names:
                lines.append('./ainx ابني "p/%s.عين" --مكتبة "$(pwd)/lib" --هدف لينكس-x64 --ناتج "a/%s" '
                             '>/dev/null 2>&1; ra=$?' % (name, name))
                lines.append('./ainc ابني "p/%s.عين" --مكتبة "$(pwd)/lib" --هدف لينكس-x64 --ناتج "c/%s" '
                             '>/dev/null 2>&1; rc=$?' % (name, name))
                lines.append('if [ $ra -eq 0 ] && cmp -s "a/%s" "c/%s"; then echo "same %s"; '
                             'else echo "result %s $ra $rc"; fi' % (name, name, name, name))
            lines.append('./c/01_hello; echo "run-hello=$?"')
            bundle = io.BytesIO()
            with tarfile.open(fileobj=bundle, mode="w", format=tarfile.PAX_FORMAT) as tar:
                tar.add(ainx, "ainx")
                tar.add(ainc, "ainc")
                tar.add(LIBRARY, "lib", filter=lambda i: None if "__pycache__" in i.name else i)
                for name in names:
                    tar.add(os.path.join(HERE, "programs", name + ".عين"), "p/%s.عين" % name)
                data = ("\n".join(lines) + "\n").encode("utf-8")
                info = tarfile.TarInfo("run.sh")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            done = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", X64_HOST,
                                   'd=$(mktemp -d) && cd "$d" && tar -x && sh run.sh 2>&1; cd / && rm -rf "$d"'],
                                  input=bundle.getvalue(), capture_output=True, timeout=TIMEOUT)
            out = done.stdout.decode("utf-8", "replace")
            same = [l for l in out.split("\n") if l.startswith("same ")]
            # كل برنامج مااتبناش لازم يكون فشل عند الاتنين بنفس الكود.
            for line in out.split("\n"):
                if line.startswith("result "):
                    _, name, ra, rc = line.split(" ")
                    self.assertTrue(ra == rc and ra != "0", "اختلاف في «%s»: %s" % (name, line))
            self.assertIn("run-hello=0", out, out[-2000:])
            self.assertGreaterEqual(len(same), self.AGREED_AT_LEAST, out[-3000:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
