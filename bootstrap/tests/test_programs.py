"""The golden-program runner (ARCHITECTURE §11.2, ``tests/programs/README.md``).

Every ``NN_name.عين`` directly in ``tests/programs/`` and every
``NN_name/main.عين`` becomes one :class:`unittest.TestCase` method.  A test:

1. compiles the entry file into a temp directory with the real driver;
2. for a ``// خطأ:`` header, asserts the compile failed with exactly those
   diagnostic codes and stops;
3. otherwise asserts the compile succeeded, runs the ``.exe`` with a 10 second
   timeout, and compares stdout line by line (CRLF normalized, trailing blank
   lines ignored), stderr against ``// يطلع_خطأ:`` and the exit code -- where
   ``// كود: يوقّف`` means :data:`ain.program.TRAP_EXIT_CODE` plus a
   well-formed ``file:line:col: reason`` line on standard error.

Running the executable needs a Windows arm64 host; elsewhere the program is
still compiled (which is what catches a broken code generator through
``tests/pe_inspect.py`` and ``tests/arm64_decoder.py``) and only the execution
step is skipped.

Select a subset with the environment variable ``AIN_TESTS``::

    AIN_TESTS=01-20      only the programs numbered 01 to 20
    AIN_TESTS=13         only number 13
    AIN_TESTS=01-16,38   a comma-separated list of numbers and ranges
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ain import driver  # noqa: E402
from ain.program import TRAP_EXIT_CODE  # noqa: E402

PROGRAMS = os.path.join(HERE, "programs")
#: Programs written to break the compiler rather than to show it off; they use
#: the same header format and are discovered too, under this name prefix.
ADVERSARIAL = "adversarial"
#: The stage-1 compiler's own tests (``مترجم/اختبارات/``).  Same header format,
#: same runner -- Part 6 §7 wants one corpus for every stage.
STAGE1_TESTS = os.path.join(os.path.dirname(ROOT), "مترجم", "اختبارات")
STAGE1_PREFIX = "مترجم_"
SOURCE_EXTENSIONS = (".عين", ".ain")
TIMEOUT = 10.0

# The tests print Arabic, and on Windows a *redirected* ``sys.stdout`` is
# cp1252: piping the suite to a file used to raise ``UnicodeEncodeError``
# inside ``print``.  Every stage-1 test prints its counts **before** its
# ``assertEqual``, so twenty real assertions never ran and the run still
# reported "errors, no failures".  Every one of those modules imports this
# one, so fixing the streams here fixes them all.  (``ain0.py`` does the same
# for the compiler's own output.)
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # pragma: no cover - a non-reconfigurable stream
        pass


#: Header directives (``tests/programs/README.md``); the prefix is exact.
D_DESC = "//!"
D_OUT = "// يطلع: "
D_ERR_OUT = "// يطلع_خطأ: "
D_CODE = "// كود: "
D_ERROR = "// خطأ: "
#: The reason a trap prints, without the machine-specific ``path:line:col: ``.
D_TRAP_REASON = "// سبب_الوقفة: "
D_SKIP = "// تخطى: "
TRAP_WORD = "يوقّف"

#: ``path:line:col: reason`` -- what every trap prints (Part 4 §2.1).
TRAP_LINE = re.compile(r"^.+:\d+:\d+: .+$")


#: Bidi control marks ``عين نسّق`` may put in front of a comment line.
BIDI_MARKS = "‎‏؜"


class Expectations:
    """The header of one golden program."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.description = ""
        self.stdout: list[str] = []
        self.stderr: list[str] = []
        self.exit_code = 0
        self.must_trap = False
        self.trap_reason = ""
        self.errors: list[str] = []
        self.skip = ""
        self.parse()

    def parse(self) -> None:
        with open(self.path, "r", encoding="utf-8") as handle:
            for raw in handle:
                # ``عين نسّق`` puts a RIGHT-TO-LEFT MARK in front of a comment
                # line whose first strong character is Latin, so a formatted
                # golden file can hold ``‏// يطلع: …``.  The mark is not
                # whitespace, so it has to come off before the ``//`` test --
                # otherwise the header parse stops at that line and every
                # expectation below it is silently lost.
                line = raw.rstrip("\n").rstrip("\r").lstrip(BIDI_MARKS)
                stripped = line.strip()
                if not stripped:
                    continue
                if not stripped.startswith("//"):
                    break
                if line.startswith(D_DESC):
                    if not self.description:
                        self.description = line[len(D_DESC) :].strip()
                elif line.startswith(D_OUT):
                    self.stdout.append(line[len(D_OUT) :])
                elif line.startswith(D_ERR_OUT):
                    self.stderr.append(line[len(D_ERR_OUT) :])
                elif line.startswith(D_CODE):
                    text = line[len(D_CODE) :].strip()
                    if text == TRAP_WORD:
                        self.must_trap = True
                        self.exit_code = TRAP_EXIT_CODE
                    else:
                        self.exit_code = int(text)
                elif line.startswith(D_TRAP_REASON):
                    self.trap_reason = line[len(D_TRAP_REASON) :]
                elif line.startswith(D_ERROR):
                    self.errors.append(line[len(D_ERROR) :].strip())
                elif line.startswith(D_SKIP):
                    self.skip = line[len(D_SKIP) :].strip()


def _discover_in(root: str, prefix: str = "") -> list[tuple[str, str]]:
    """``(test name, entry file)`` for one directory, in listing order.

    A single ``NN_name.عين`` is one test; a directory is one test when it holds
    ``main.عين`` (its own directory is then the package root, so ``هات``
    resolves inside it).  ``prefix`` is prepended to every test name.
    """
    found: list[tuple[str, str]] = []
    if not os.path.isdir(root):
        return found
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if os.path.isfile(path) and name.endswith(SOURCE_EXTENSIONS):
            found.append((prefix + os.path.splitext(name)[0], path))
        elif os.path.isdir(path):
            for extension in SOURCE_EXTENSIONS:
                entry = os.path.join(path, "main" + extension)
                if os.path.isfile(entry):
                    found.append((prefix + name, entry))
                    break
    return found


def discover() -> list[tuple[str, str]]:
    """``(test name, entry file)`` for every golden program, in listing order.

    ``tests/programs/`` itself, then ``tests/programs/adversarial/`` -- the same
    header format, the same comparison rules, one flat list of tests.
    """
    found = _discover_in(PROGRAMS)
    found += _discover_in(
        os.path.join(PROGRAMS, ADVERSARIAL), prefix=ADVERSARIAL + "_"
    )
    found += _discover_in(STAGE1_TESTS, prefix=STAGE1_PREFIX)
    return found


def _selection() -> list[tuple[int, int]] | None:
    """``AIN_TESTS=01-20,38`` -> the inclusive ranges it names."""
    spec = os.environ.get("AIN_TESTS", "").strip()
    if not spec:
        return None
    ranges: list[tuple[int, int]] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            low, _, high = part.partition("-")
            ranges.append((int(low), int(high)))
        else:
            ranges.append((int(part), int(part)))
    return ranges or None


def selected(name: str) -> bool:
    ranges = _selection()
    if ranges is None:
        return True
    if name.startswith(ADVERSARIAL + "_") or name.startswith(STAGE1_PREFIX):
        # ``AIN_TESTS`` names numbers in the main sequence; the adversarial and
        # stage-1 programs are not in it, so a selection excludes them.
        return False
    head = name.split("_", 1)[0]
    try:
        number = int(head)
    except ValueError:
        return True
    return any(low <= number <= high for low, high in ranges)


def normalize(text: str) -> list[str]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    while lines and not lines[-1]:
        lines.pop()
    return lines


IMAGE_FILE_MACHINE_ARM64 = 0xAA64


def native_machine() -> int:
    """The **host** machine, even from an emulated x64 Python (``IsWow64Process2``).

    ``platform.machine()`` reports the *interpreter's* architecture, so an x64
    build of Python running under Prism on Windows on ARM says ``AMD64`` while
    the arm64 executables it just produced run perfectly well.
    """
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.IsWow64Process2.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.WORD),
            ctypes.POINTER(wintypes.WORD),
        ]
        kernel32.IsWow64Process2.restype = wintypes.BOOL
        process = wintypes.WORD()
        native = wintypes.WORD()
        if kernel32.IsWow64Process2(
            kernel32.GetCurrentProcess(), ctypes.byref(process), ctypes.byref(native)
        ):
            return int(native.value)
    except Exception:  # pragma: no cover - older Windows, or not Windows at all
        pass
    return (
        IMAGE_FILE_MACHINE_ARM64
        if platform.machine().lower() in ("arm64", "aarch64")
        else 0
    )


def can_run() -> bool:
    """البرامج اللي المترجم بيبنيها بتشتغل هنا؟ ويندوز arm64 (المرحلة صفر بتبني المترجم)، أو ماك arm64
    بمترجم جاهز في `AIN` (خطة-ماك.md، م-٥): صورة المرحلة صفر مش بتشتغل على ماك، والمترجم الأصلي هناك
    هدفه الافتراضي `ماك-arm64`، فالبرامج بتشتغل على طول."""
    if sys.platform == "win32":
        return native_machine() == IMAGE_FILE_MACHINE_ARM64
    return sys.platform == "darwin" and platform.machine() == "arm64" and bool(os.environ.get("AIN"))


def can_run_pe() -> bool:
    """صورة `PE` بتشتغل هنا؟ ويندوز arm64 بس — للحزم اللي لازم تشغّل صورة ويندوز بعينها (x64، سي لويندوز،
    صور المرحلة صفر) مش البرنامج بهدف المضيف."""
    return sys.platform == "win32" and native_machine() == IMAGE_FILE_MACHINE_ARM64


#: البناء على `مكتبة٠` لبرنامج بيشتغل على المضيف: على ماك تراكب ماك بيبدّل نظامها الويندوزي (خطة-ماك.md، م-٥).
HOST_LIBRARY0_FLAGS: "list[str]" = (
    ["--تراكب", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "تراكب_ماك")]
    if sys.platform == "darwin" else [])


def host_exit_code(code: int) -> int:
    """كود الخروج المكتوب في مرجعية (بمصطلحات ويندوز) على المضيف ده. على ماك `brk` بيدّي `SIGTRAP`
    (بايثون بيقول ‎-5)، وويندوز بيسمّيه `STATUS_ILLEGAL_INSTRUCTION`."""
    if sys.platform == "darwin" and code == 0xC000001D:
        return -5
    return code


def compile_with_codes(entry: str, out_path: str) -> tuple[int, str, list[str]]:
    """Compile ``entry`` with the real driver: ``(status, rendered, codes)``."""
    import io

    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    try:
        result, image = driver.compile_program(opts, out=buffer)
    except RecursionError:
        # ARCHITECTURE §1: a stage records problems; a crash is never an
        # acceptable outcome, so it fails the test with a readable reason.
        raise AssertionError("المترجم نفسه وقع: RecursionError") from None
    codes = [d.code for d in result.diags.in_source_order() if d.is_error]
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if not result.diags.has_errors and image:
        with open(out_path, "wb") as handle:
            handle.write(image)
        return 0, text, codes
    return 1, text, codes


class GoldenPrograms(unittest.TestCase):
    """One method per golden program (generated below)."""

    maxDiff = None

    def _run_program(self, name: str, entry: str) -> None:
        expect = Expectations(entry)
        if expect.skip:
            self.skipTest(expect.skip)
        with tempfile.TemporaryDirectory(prefix="ain-golden-") as directory:
            exe = os.path.join(directory, name + ".exe")
            status, rendered, codes = compile_with_codes(entry, exe)
            if expect.errors:
                self.assertNotEqual(
                    status, 0, f"{name}: expected a compile error\n{rendered}"
                )
                self.assertEqual(codes, expect.errors, f"{name}:\n{rendered}")
                return
            if status and codes and set(codes) == {"unimplemented"}:
                # A hole in the stage-0 compiler, not a broken program: every
                # `diagnostics.unimplemented` is a line item in its status
                # report (ARCHITECTURE §11.2), so the test skips with the
                # reason and turns back into a real test the day it is filled.
                self.skipTest(f"لسه ما اتعملش:\n{rendered.strip()[:400]}")
            self.assertEqual(status, 0, f"{name}: compile failed\n{rendered}")
            self.assertTrue(os.path.isfile(exe), f"{name}: no executable")
            if not can_run():
                self.skipTest("running a PE needs a Windows arm64 host")
            try:
                completed = subprocess.run([exe], capture_output=True, timeout=TIMEOUT)
            except subprocess.TimeoutExpired:
                self.fail(f"{name}: لف من غير نهاية، اتقطع بعد {TIMEOUT:g} ثانية")
            except OSError as problem:  # pragma: no cover - a non-arm64 host
                self.skipTest(f"cannot run the image here: {problem}")
            out = normalize(completed.stdout.decode("utf-8", "replace"))
            err = normalize(completed.stderr.decode("utf-8", "replace"))
            self.assertEqual(out, expect.stdout, f"{name}: stdout")
            if expect.stderr:
                self.assertEqual(err, expect.stderr, f"{name}: stderr")
            elif expect.must_trap:
                self.assertTrue(
                    err and TRAP_LINE.match(err[0]),
                    f"{name}: expected a «ملف:سطر:عمود: سبب» line, got {err!r}",
                )
            if expect.trap_reason:
                # The path is where the checkout happens to be, so only the
                # reason after ``path:line:col: `` is pinned.
                self.assertTrue(err, f"{name}: nothing on stderr")
                self.assertTrue(
                    err[0].endswith(": " + expect.trap_reason),
                    f"{name}: trap reason, got {err[0]!r}",
                )
            self.assertEqual(
                completed.returncode, expect.exit_code, f"{name}: exit code"
            )


def _install() -> None:
    for name, entry in discover():
        if not selected(name):
            continue

        def method(self, name=name, entry=entry):  # noqa: B008 - late binding on purpose
            self._run_program(name, entry)

        method.__name__ = f"test_{name}"
        method.__doc__ = Expectations(entry).description or name
        setattr(GoldenPrograms, method.__name__, method)


_install()


if __name__ == "__main__":
    unittest.main()
