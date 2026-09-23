"""الجزء ٥ من المواصفة، مشغّلاً: the acceptance test for milestone M6.

``docs/مواصفة/٠٥-أمثلة.md`` is 23 sections and every one of them is a whole
program (or a whole pair of files) with its expected output written underneath.
That chapter is the language as promised, so the honest way to ask "is M6
finished?" is to *run* it.  This module does exactly that:

* it extracts every fenced code block together with the expected-output block
  that follows it, the section heading, and the ``[عين-٠]`` marker if any;
* it builds the **عين compiler** once with stage 0 (the pattern comes from
  ``test_stage1_traits.py``), then compiles each sample with it, runs the
  result, and compares stdout against the documented output byte for byte
  (``tests/programs/README.md``: trailing spaces count -- §6 really does print
  ``0 1 2 `` with a space after the ``2``);
* a section whose marker is the bare ``[عين-٠]`` is a promise about the
  bootstrap subset, so it is compiled with **stage 0 as well**.

Every run prints a table -- section, compiled, ran, output matched, and the
exact first diagnostic when it did not.  That table is the M6 progress meter,
in the spirit of the counters ``test_stage1_types.py`` prints.

**Failures here are recorded, not skipped.**  :data:`EXPECTED` says, for each
of the 23 sections, whether it is supposed to work today and -- when it is not
-- which missing feature stands in the way, or, with :data:`SPEC_BUG`, that the
sample in the specification is itself wrong.  Seven sections carried
:data:`SPEC_BUG` at one time or another and every one of them has since been
corrected **in the chapter**, not worked around here -- most recently §12's
unqualified ``مشكلة_ملف`` and its use-after-free, §17's interpolated binding,
and §20's shadowed ``مشكلة_ذاكرة`` and ``ص٣٢``/``ص٦٤`` mismatch
(``مترجم/سجل-الاقتباس-والأمثلة.md``).  The test asserts the observed
outcome equals the recorded one *in both directions*: a section that starts
working fails this test until it is moved to :data:`WORKS`, and a section that
stops working fails it too.  That is what makes "M6 is finished" a measurable
statement instead of a judgement call -- it is finished when every entry in
:data:`EXPECTED` says :data:`WORKS`.

Running a PE needs a Windows arm64 host; elsewhere the samples are still
compiled by both stages, which is the half of the table that catches a
regression in the compiler, and only the execution column is left blank.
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
# Robust under both ``unittest discover -s tests`` and ``python -m unittest
# tests.test_spec_samples``: the sibling helper is imported by plain name.
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import driver  # noqa: E402

from test_programs import can_run, normalize  # noqa: E402

SPEC = os.path.join(PROJECT, "docs", "مواصفة", "٠٥-أمثلة.md")
STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
#: The **stage-1** library (decision D-13).  Chapter 5 is written against the
#: whole language, so the samples get the library that grows with it; the
#: ``[عين-٠]`` half of the table still goes through stage 0 and ``مكتبة٠``.
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 20.0

#: The chapter has 23 numbered sections and a shrunken chapter is a failure.
SECTIONS = 23

#: The name a sample's own file gets when the chapter does not name one.  Only
#: §18 names its files (``هندسة/أشكال.عين`` and ``ابدأ.عين``).
MAIN_FILE = "ابدأ.عين"


# --------------------------------------------------------------------------- #
# استخراج الأمثلة من المواصفة                                                 #
# --------------------------------------------------------------------------- #

_HEADING = re.compile(r"^##\s+(\d+)\.\s+(.*?)\s*$")
#: The trailing ``[…]`` of a heading: ``[عين-٠]``, ``[عين-٠ ما عدا …]``, ….
_MARKER = re.compile(r"\[([^\]]*)\]\s*$")
#: The line that names the file a code block belongs to: ``` `ابدأ.عين`: ```.
_NAMED = re.compile(r"^`([^`]+)`\s*:\s*$")
#: ``…: خطأ: …`` or a bare ``خطأ: …`` -- one rendered diagnostic's headline.
_ERROR_LINE = re.compile(r"(^|: )خطأ: ")


class Sample:
    """واحد من الأمثلة الـ٢٣: ملفاته، وخرجه المتوقع، وعلامته."""

    def __init__(self, number: int, title: str) -> None:
        self.number = number
        self.title = title
        marker = _MARKER.search(title)
        #: What the brackets said, without them: ``عين-٠``, ``عين-٠ ما عدا …``.
        self.marker = marker.group(1).strip() if marker else ""
        #: ``(اسم الملف، نصه)`` بترتيب المواصفة.
        self.files: list[tuple[str, str]] = []
        #: الخرج المكتوب تحت البرنامج، سطر سطر.
        self.expected: list[str] = []
        #: The chapter said «خرج `عين اختبر`» rather than plain «الخرج»: the
        #: sample is a *test file*, so the verb that produces that output is
        #: ``عين اختبر`` and not build-then-run (§23).
        self.test_verb = False

    @property
    def bootstrap_promise(self) -> bool:
        """A bare ``[عين-٠]``: a promise the sample compiles with stage 0 too.

        A qualified marker (``[عين-٠ ما عدا تنسيق الكسور]``) promises the
        opposite about the sample *as written* -- it names what falls outside
        the subset -- so only the bare marker is checked.
        """
        return self.marker == "عين-٠"

    @property
    def entry(self) -> str:
        for name, _ in self.files:
            if name == MAIN_FILE:
                return name
        return self.files[-1][0]

    @property
    def name(self) -> str:
        return f"§{self.number}"


def extract(path: str = SPEC) -> list[Sample]:
    """Every ``## N. …`` section of chapter 5, in order.

    Inside a section the fenced blocks are, in order, its source files and then
    its expected output: the **last** block is the output, and each earlier one
    is a file -- named by a ``` `path`: ``` line above it when the chapter names
    it (only §18 does), and ``ابدأ.عين`` when it does not.

    The output block's lead-in line says «الخرج» in one of four shapes -- plain,
    «الخرج (لما `أ.txt` يكون موجود)», «الخرج (على `little-endian`)» and «خرج
    `عين اختبر`» -- except in §12, where it is the condition «لو `إعدادات.txt`
    جواه …».  Both shapes are checked, so a fifth one is a loud failure here
    rather than a sample quietly read as its own expected output.
    """
    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.read().replace("\r\n", "\n").split("\n")

    samples: list[Sample] = []
    blocks: list[tuple[str, list[str]]] = []
    current: Sample | None = None

    def close() -> None:
        if current is None or not blocks:
            return
        lead, body = blocks[-1]
        if "خرج" not in lead and not lead.startswith("لو "):
            raise AssertionError(f"{current.name}: آخر بلوك مش الخرج: {lead!r}")
        current.expected = normalize("\n".join(body))
        current.test_verb = "عين اختبر" in lead
        for lead, body in blocks[:-1]:
            named = _NAMED.match(lead)
            name = named.group(1) if named else MAIN_FILE
            current.files.append((name, "\n".join(body) + "\n"))

    index = 0
    while index < len(lines):
        line = lines[index]
        heading = _HEADING.match(line)
        if heading:
            close()
            blocks = []
            current = Sample(int(heading.group(1)), heading.group(2))
            samples.append(current)
            index += 1
            continue
        if line.startswith("```") and current is not None:
            back = index - 1
            while back >= 0 and not lines[back].strip():
                back -= 1
            lead = lines[back].strip() if back >= 0 else ""
            body: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].startswith("```"):
                body.append(lines[index])
                index += 1
            index += 1
            blocks.append((lead, body))
            continue
        index += 1
    close()
    return samples


#: الملفات اللي المثال بيقرا منها وقت التشغيل.  §12 بيقرا «إعدادات.txt» (والنص
#: هنا هو اللي المواصفة نفسها بتقوله: «لو إعدادات.txt جواه مستخدم = منى ولغة =
#: عين»)، و§14 بينسخ «أ.txt» («الخرج لما أ.txt يكون موجود») ومحتواه ما بيبانش
#: في الخرج.
FIXTURES: dict[int, dict[str, str]] = {
    12: {"إعدادات.txt": "مستخدم = منى\nلغة = عين\n"},
    14: {"أ.txt": "أهلا يا دنيا\n"},
}


# --------------------------------------------------------------------------- #
# الحالة المتوقعة لكل مثال — دي جدول تقدّم M6                                 #
# --------------------------------------------------------------------------- #

#: بيترجم، وبيتشغّل، وخرجه مطابق للمواصفة بالحرف.
WORKS = "شغال"
#: المترجم لسه ناقصه الميزة اللي في السبب.
GAP = "ناقص"
#: المثال نفسه غلط: خرجه أو كوده مش متسق مع اللغة زي ما الأجزاء ٢–٤ بتوصفها،
#: بغض النظر عن اللي متعمل في المترجم.  الأربعة دول اتأكدوا بالإيد: لما تتصلّح
#: الغلطة اللي في السبب، الجزء ده من المثال بيترجم وبيطلع الخرج المكتوب.
SPEC_BUG = "المواصفة"
#: مش برنامج كامل أصلاً، فمفيش «يشتغل» يتقاس.  **مافيش مقطع عليه دلوقتي**:
#: §23 كان الوحيد، وطلع إن المشكلة مش إنه مش برنامج — هي إن الفعل اللي
#: الفصل نفسه بيسمّيه («خرج `عين اختبر`») ما كانش موجود.  دلوقتي موجود،
#: والمقطع بيتقاس بيه (`_measure_test_verb`).  الاسم متساب لأن مقطع جاي
#: ممكن يحتاجه، والشيل بيخفي التصنيف نفسه.
NOT_A_PROGRAM = "مش برنامج"

#: القسم → (الحالة، السبب).  السبب بيتطبع في الجدول، وهو المطلوب عمله بعدين.
EXPECTED: dict[int, tuple[str, str]] = {
    1: (WORKS, ""),
    2: (WORKS, ""),
    3: (WORKS, ""),
    4: (WORKS, ""),
    5: (WORKS, ""),
    6: (WORKS, ""),
    7: (WORKS, ""),
    8: (WORKS, ""),
    9: (WORKS, ""),
    10: (WORKS, ""),
    11: (WORKS, ""),
    12: (WORKS, ""),
    13: (WORKS, ""),
    14: (WORKS, ""),
    15: (WORKS, ""),
    16: (WORKS, ""),
    17: (WORKS, ""),
    18: (WORKS, ""),
    19: (WORKS, ""),
    20: (WORKS, ""),
    21: (WORKS, ""),
    22: (WORKS, ""),
    23: (WORKS, ""),
}

#: الأقسام اللي عليها علامة «[عين-٠]» الصافية ومع ذلك المرحلة صفر مش بتترجمها.
#: كل واحد فيهم غلطة في المواصفة، مش نقص في المترجم — تفاصيلها في EXPECTED.
#:
#: فاضي دلوقتي: §١٤ كان الأخير، وعلامته كانت **غلط** زي علامة §١٨ بالظبط —
#: «فشل النسخ: {غ}» على `مشكلة_ملف` محتاجة الصفة `مطبوع`، وهي بره عين-٠ (٠٢
#: §٤٫١ بتعدّ اللي بيتحشى في عين-٠ ومفيهوش اتحادات).  العلامة بقت
#: «[عين-٠ ما عدا الصفة «مطبوع»]» في المواصفة — `سجل-ربط-الصفات` §٤.
BOOTSTRAP_BROKEN: dict[int, str] = {}


# --------------------------------------------------------------------------- #
# التشغيل                                                                     #
# --------------------------------------------------------------------------- #

#: نتايج التشغيل المحتملة، وهي اللي بتتقارن بـEXPECTED.
#: أمثلة بتنده ويندوز على طول (`بره "kernel32"`): على ماك لازم تترفض بالاسم.
WINDOWS_ONLY = {19}

RAN_OK = "شغال"
NO_COMPILE = "ما اترجمش"
NO_RUN = "ما اشتغلش"
BAD_OUTPUT = "خرجه مختلف"


class Row:
    """سطر واحد في الجدول."""

    def __init__(self, sample: Sample) -> None:
        self.sample = sample
        self.compiled = False
        self.ran = False
        self.matched = False
        self.exit_code: int | None = None
        self.diagnostic = ""
        self.stage0: bool | None = None

    @property
    def outcome(self) -> str:
        if not self.compiled:
            return NO_COMPILE
        if not can_run():
            # The execution column cannot be filled in here; compiling is all
            # the evidence there is, and it is enough to catch a regression.
            return RAN_OK
        if not self.ran:
            return NO_RUN
        return RAN_OK if self.matched else BAD_OUTPUT

    def mark(self, ok: bool) -> str:
        return "نعم" if ok else "لأ "


def first_error(text: str) -> str:
    """أول سطر تشخيص في اللي المترجم كتبه، من غير سطر المصدر ولا القبّعات."""
    for line in text.replace("\r\n", "\n").split("\n"):
        if _ERROR_LINE.search(line):
            # Drop the file path: it is a temporary directory and it is noise.
            head, sep, tail = line.partition(": خطأ: ")
            if sep:
                place = head.rsplit(os.sep, 1)[-1]
                return f"{place}: {tail}".strip()
            # A driver-level error carries no place: «خطأ: مفيش دالة ابدأ()».
            return line.strip().removeprefix("خطأ: ")
    return text.replace("\r\n", "\n").strip().split("\n")[0][:200]


def stage0_build(entry: str, out_path: str) -> tuple[bool, str]:
    """Compile with stage 0 in process.  ``(succeeded, rendered diagnostics)``."""
    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    try:
        result, image = driver.compile_program(opts, out=buffer)
    except RecursionError:  # pragma: no cover - a compiler crash is its own bug
        return False, "المترجم نفسه وقع: RecursionError"
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        return False, text
    with open(out_path, "wb") as handle:
        handle.write(image)
    return True, text


class SpecSamples(unittest.TestCase):
    """الجزء ٥ كله، مثال مثال."""

    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None
    _samples: list[Sample] = []
    _rows: dict[int, Row] = {}

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(SPEC):
            raise unittest.SkipTest(f"مفيش {SPEC}")
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._samples = extract()
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-spec-samples-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe
        cls._rows = {s.number: cls._measure(s) for s in cls._samples}

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    # ---------------------------------------------------------------- القياس #

    @classmethod
    def _lay_out(cls, sample: Sample) -> str:
        """بيكتب ملفات المثال (ومعاها اللي بيقرا منها) في مجلد لوحده."""
        assert cls._tmp
        directory = os.path.join(cls._tmp.name, f"مثال{sample.number:02d}")
        for name, text in sample.files:
            path = os.path.join(directory, *name.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
        for name, text in FIXTURES.get(sample.number, {}).items():
            with open(os.path.join(directory, name), "w", encoding="utf-8") as handle:
                handle.write(text)
        return directory

    @classmethod
    def _measure(cls, sample: Sample) -> Row:
        """بيترجم المثال ويشغّله ويقارن خرجه، وبيسجّل كل خطوة."""
        assert cls._exe
        row = Row(sample)
        directory = cls._lay_out(sample)
        entry = os.path.join(directory, *sample.entry.split("/"))
        out_path = os.path.join(directory, "برنامج.exe")

        if sample.test_verb:
            return cls._measure_test_verb(sample, row, directory, entry)

        done = subprocess.run(
            [cls._exe, "ابني", entry, "--مكتبة", LIBRARY, "--ناتج", out_path],
            capture_output=True,
            timeout=BUILD_TIMEOUT,
        )
        stderr = done.stderr.decode("utf-8", "replace")
        row.compiled = done.returncode == 0 and os.path.isfile(out_path)
        if not row.compiled:
            row.diagnostic = first_error(stderr)

        if sample.bootstrap_promise:
            zero_out = os.path.join(directory, "برنامج٠.exe")
            row.stage0 = stage0_build(entry, zero_out)[0]

        if not row.compiled or not can_run():
            return row
        try:
            ran = subprocess.run(
                [out_path], cwd=directory, capture_output=True, timeout=RUN_TIMEOUT
            )
        except (subprocess.TimeoutExpired, OSError) as problem:
            row.diagnostic = f"ما اشتغلش: {problem}"
            return row
        row.ran = True
        row.exit_code = ran.returncode
        got = normalize(ran.stdout.decode("utf-8", "replace"))
        row.matched = got == sample.expected and ran.returncode == 0
        if not row.matched:
            if row.exit_code != 0:
                row.diagnostic = f"كود الخروج {row.exit_code}، مش ٠"
            else:
                row.diagnostic = f"الخرج: {got} مقابل {sample.expected}"
        return row

    @classmethod
    def _measure_test_verb(
        cls, sample: Sample, row: Row, directory: str, entry: str
    ) -> Row:
        """§23 عند فعله: the chapter's own words are «خرج `عين اختبر`».

        The file has no ``ابدأ`` -- ``عين اختبر`` appends one (in memory, never
        on disk) that calls a single ``@اختبار`` function chosen by argument,
        builds once, then runs the image once per test so that a trapping test
        cannot take the rest down with it.  The three lines it prints are what
        the chapter documents, and the exit code is 0 only when every test
        passed.
        """
        assert cls._exe
        done = subprocess.run(
            [cls._exe, "اختبر", entry, "--مكتبة", LIBRARY],
            capture_output=True,
            cwd=directory,
            timeout=BUILD_TIMEOUT,
        )
        stdout = done.stdout.decode("utf-8", "replace")
        stderr = done.stderr.decode("utf-8", "replace")
        # ٢ = سطر الأوامر أو الملف نفسه مش مظبوط؛ ١ = فيه اختبار وقع، وده
        # خرج مقروء بيتقارن زي أي خرج تاني.
        row.compiled = done.returncode != 2 and bool(normalize(stdout))
        row.exit_code = done.returncode
        if not row.compiled:
            row.diagnostic = first_error(stderr or stdout)
            return row
        row.ran = True
        got = normalize(stdout)
        row.matched = got == sample.expected and done.returncode == 0
        if not row.matched:
            row.diagnostic = f"الخرج: {got} مقابل {sample.expected}"
        return row

    # ---------------------------------------------------------------- الجدول #

    @classmethod
    def _table(cls) -> str:
        """جدول تقدّم M6 — بيتطبع في كل تشغيلة."""
        working = sum(1 for row in cls._rows.values() if row.outcome == RAN_OK)
        compiled = sum(1 for row in cls._rows.values() if row.compiled)
        ran = sum(1 for row in cls._rows.values() if row.ran)
        matched = sum(1 for row in cls._rows.values() if row.matched)
        promises = [row for row in cls._rows.values() if row.sample.bootstrap_promise]
        kept = sum(1 for row in promises if row.stage0)

        out = [
            "",
            "══════ أمثلة المواصفة (٠٥-أمثلة.md) — عدّاد M6 ══════",
            f"شغالين: {working} من {len(cls._rows)}"
            f"   (اترجم: {compiled}، اتشغّل: {ran}، خرجه مطابق: {matched})",
            f"وعد «[عين-٠]»: {kept} من {len(promises)} بيترجموا بالمرحلة صفر كمان",
            "",
            "  §   ترجم  شغّل  خرج   عين-٠   الحالة",
        ]
        for number in sorted(cls._rows):
            row = cls._rows[number]
            zero = "—" if row.stage0 is None else row.mark(row.stage0)
            state = EXPECTED[number][0]
            out.append(
                f" {number:>2}   {row.mark(row.compiled)}   "
                f"{row.mark(row.ran) if can_run() else ' — '}   "
                f"{row.mark(row.matched) if can_run() else ' — '}   "
                f"{zero:<5}   {state}"
            )
            why = EXPECTED[number][1]
            if why:
                out.append(f"        السبب: {why}")
            if row.diagnostic:
                out.append(f"        قال: {row.diagnostic}")
        out.append("")
        return "\n".join(out)

    # -------------------------------------------------------------- الاختبار #

    def test_the_chapter_is_all_there(self) -> None:
        """٢٣ مقطع، كل واحد فيه برنامج وخرج متوقع."""
        self.assertEqual(
            [s.number for s in self._samples], list(range(1, SECTIONS + 1))
        )
        for sample in self._samples:
            with self.subTest(sample=sample.name):
                self.assertTrue(sample.files, f"{sample.name}: مفيش كود")
                self.assertTrue(sample.expected, f"{sample.name}: مفيش خرج متوقع")
                self.assertIn(sample.number, EXPECTED, f"{sample.name}: مش في الجدول")
        # §18 هو الوحيد اللي بملفين، والمواصفة بتسمّيهم.
        pairs = [s.number for s in self._samples if len(s.files) > 1]
        self.assertEqual(pairs, [18])
        self.assertEqual(
            [name for name, _ in self._samples[17].files],
            ["هندسة/أشكال.عين", MAIN_FILE],
        )

    def test_the_m6_table(self) -> None:
        """كل مثال زي ما هو مسجّل — لا أحسن ولا أوحش."""
        print(self._table())
        wrong: list[str] = []
        for number in sorted(self._rows):
            row = self._rows[number]
            state, why = EXPECTED[number]
            # §١٩ بينده `kernel32` على طول: على ماك الرفض بالاسم هو السلوك الصح (خطة-ماك.md، م-٥).
            if number in WINDOWS_ONLY and sys.platform == "darwin":
                if row.outcome != NO_COMPILE or "kernel32" not in row.diagnostic:
                    wrong.append(f"  §{number}: على ماك مستني رفض بـ«kernel32» ولقيت «{row.outcome}» — {row.diagnostic}")
                continue
            wanted = RAN_OK if state == WORKS else NO_COMPILE
            if row.outcome == wanted:
                continue
            if wanted == NO_COMPILE and row.outcome == RAN_OK:
                wrong.append(
                    f"  §{number} بقى شغال! شيله من «{state}» وحطه في WORKS "
                    f"(كان: {why})"
                )
            else:
                wrong.append(
                    f"  §{number}: مستني «{wanted}» ولقيت «{row.outcome}» — "
                    f"{row.diagnostic}"
                )
        self.assertEqual(wrong, [], "\n" + "\n".join(wrong))

    def test_the_bootstrap_promise(self) -> None:
        """اللي عليه «[عين-٠]» الصافية لازم المرحلة صفر تترجمه كمان."""
        promises = [s.number for s in self._samples if s.bootstrap_promise]
        # خمسة: §١ و§٥ و§٦ و§١١ و§١٦.  §١٨ كان سادس، وعلامته اتصلّحت
        # لـ«[عين-٠ ما عدا تنسيق الكسور]» لأن المثال بيطبع ع٦٤ وبيستعمل
        # «:.٣» (سجل-أمثلة-المواصفة §٣٫٣، وسجل-الكسور)؛ و§١٤ كان سابع،
        # وعلامته اتصلّحت لـ«[عين-٠ ما عدا الصفة «مطبوع»]» لأن
        # «فشل النسخ: {غ}» على `مشكلة_ملف` بتعدّي على `مطبوع`، وهي بره
        # عين-٠ (سجل-ربط-الصفات §٤).
        self.assertGreaterEqual(len(promises), 5, "علامات «[عين-٠]» قلّت")
        wrong: list[str] = []
        for number in promises:
            row = self._rows[number]
            broken = BOOTSTRAP_BROKEN.get(number)
            if row.stage0 and broken:
                wrong.append(f"  §{number} بقت المرحلة صفر بتترجمه — شيله من BOOTSTRAP_BROKEN")
            elif not row.stage0 and not broken:
                wrong.append(f"  §{number}: المرحلة صفر رفضته — {row.diagnostic}")
        for number in BOOTSTRAP_BROKEN:
            if number not in promises:
                wrong.append(f"  §{number} مابقاش عليه «[عين-٠]» — شيله من BOOTSTRAP_BROKEN")
        self.assertEqual(wrong, [], "\n" + "\n".join(wrong))

    def test_the_two_compilers_agree(self) -> None:
        """المرحلة صفر والمرحلة الأولى بيقولوا نفس الكلام على وعود «[عين-٠]».

        دي الحتة اللي بتخلي الجدول ده اختبار على المترجم مش على المواصفة بس:
        لو المرحلة الأولى قبلت مثال المرحلة صفر رفضته (أو العكس) يبقى في فرق
        بين الاتنين لازم يتشاف.
        """
        for sample in self._samples:
            if not sample.bootstrap_promise:
                continue
            row = self._rows[sample.number]
            with self.subTest(sample=sample.name):
                self.assertEqual(
                    row.compiled,
                    row.stage0,
                    f"{sample.name}: المرحلة ١ قالت {row.compiled} "
                    f"والمرحلة ٠ قالت {row.stage0} — {row.diagnostic}",
                )


if __name__ == "__main__":
    unittest.main()
