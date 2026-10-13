"""The contract prover (Owais ق-١٢ follow-up: ``--أثبت_العقود``), checked against oracles it does not share code with.

``--أثبت_العقود`` generates verification conditions from the low IR of every function that carries or calls a
contract and decides them with a DPLL(T) solver for linear integer arithmetic written in عين.  Every verdict is one
of «اتثبت» (proved), «اتكسر» (refuted, with a counterexample) or «مش معروف» (unknown).  Nothing here trusts that
solver or that VC generator:

``Corpus``
    The programs under ``مترجم/اختبارات/إثبات_العقود/`` carry the verdicts they expect (``// إثبات: …``, with the
    counterexample after «اتكسر» left out).  Every VC is dumped as SMT-LIB2 (``--اطبع_شروط_smt``) and handed to
    **z3**: our «proved» must be z3 "unsat", always; a model we found must make z3 say "sat" when every variable is
    pinned to it.  Every refuted contract is **replayed**: ``ابدأ`` is replaced by a call to the function the
    counterexample belongs to, with its values, and the program must stop at that contract (exit 3, its line).
    Non-linear arithmetic (a product of two unknowns, a division by one) is a *defined* variable: our solver sees
    it through linear lemmas, the dump states the definition itself (``(* x y)``, ``div``) **without** the lemmas,
    so z3 judges them too — and every such variable gets a dump of its own («الهدف: لمّة») saying that its range
    and lemmas follow from the definition.  ``12``–``14`` are the non-linear terms, the calls to functions without
    a contract (inlined, or summarised by what they can write) and the loops that write; each has negative twins
    (overflow and wrap-around, a callee writing through a pointer or to the global the fact is about, recursion,
    an indirect call, the runtime) that must be refuted or stay unknown — and on the compiler before this work
    they are all unknown, so the expected verdicts fail there.  ``15`` is ``@بيكتب``: checked and trusted
    declarations, and a trusted one that lies (the report line «متصدّق» is the warning).
``Solver fuzz``
    Random QF_LIA formulas (bounds up to 2^64, ite, boolean structure) solved by ``عين حلّ`` and by z3.
    0 unsound answers; the unknowns where z3 decides are counted and printed.
``Random programs``
    Random functions over 8-bit parameters with random contracts and loop invariants.  Each one is built with the
    prover and then run over its **whole** input domain: a contract the prover called proved must never stop the
    program, and a contract that stops it must not have been called proved.  Refutations are replayed as above.
    The expressions include products, quotients, remainders and shifts of two unknowns and masks; the functions
    read and write a global, snapshot it, and call helpers **without contracts** — small ones (inlined), ones
    with a loop (summarised: writes nothing, writes the global, writes through its pointer parameter) — on locals
    whose address is taken and on the global itself.  Half of those helpers carry a ``@بيكتب`` declaration that
    is right by construction (it must be accepted, and is then what callers see); a looped ``@صافي`` reader of
    the global is called before and after those writes (its result may only be equated across writes that miss
    what it reads).
``Exact bounds``
    Random non-linear and bitwise expressions over one 8-bit parameter under their **exact** range (the minimum
    and maximum are computed here): the true contract is never refuted, and the same contract tightened by one —
    which stops the program on some input — is never called proved.  This is the check on the exact encodings
    z3 does not see (masks with any constant, ``|`` and ``^`` with a constant, shifts by a variable).
``Random types``
    Random structs with a ``@ثابت_النوع``, mutators, getters whose postconditions lean on the invariant, a trait
    impl — and, at random, each way the invariant can be broken behind a method's back: a field written from
    outside the type, a method called (directly, or through a global that aliases the receiver) while a mutator
    has the fields half-written, a reference to a field handed out, ``ده`` passed whole.  ``ابدأ`` drives every
    object of a small domain through every method.  The prover assumes the invariant on entry only for a type it
    calls «مفروض»; the same rule holds: a proved contract never stops the program.

``Verbs``
    ``شغّل`` and ``اختبر`` carry the flag over to the build they make (the report comes before the program's
    output; ``--عقود_لازم_تتثبت`` keeps the program from running), and a cached build still runs the prover.

Without z3 the cross-checks are skipped and the rest still runs.  The whole module fails on a compiler without
the prover (the flag is unknown), which is the "prove the oracle first" check.
"""

from __future__ import annotations

import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
if BOOTSTRAP not in sys.path:
    sys.path.insert(0, BOOTSTRAP)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ain import driver  # noqa: E402

from test_programs import Expectations, can_run, normalize  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
CORPUS = os.path.join(STAGE1, "اختبارات", "إثبات_العقود")
LIBRARY = os.path.join(PROJECT, "مكتبة")
FLOOR = 15
BUILD_TIMEOUT = 300.0
RUN_TIMEOUT = 60.0

#: How much random work each run does (the gate runs the defaults; set higher by hand for a long hunt).
FUZZ_FORMULAS = int(os.environ.get("AIN_PROVER_FUZZ", "1200"))
FUZZ_PROGRAMS = int(os.environ.get("AIN_PROVER_PROGRAMS", "40"))
FUZZ_TYPES = int(os.environ.get("AIN_PROVER_TYPES", "60"))
FUZZ_EXACT = int(os.environ.get("AIN_PROVER_EXACT", "20"))
SEED = int(os.environ.get("AIN_PROVER_SEED", "12"))
#: z3's budget for one non-linear query (ms; ``QF_NIA``: products, division by a variable).  A query z3 gives up
#: on is counted and printed, never taken for agreement.  Where we said "unknown" ourselves z3's answer is only a
#: statistic, so it gets a short budget.
Z3_QUERY_MS = int(os.environ.get("AIN_PROVER_Z3_MS", "10000"))
Z3_UNKNOWN_MS = 1500

D_PROOF = "// إثبات: "
_REPORT_PATH = re.compile(r"^  .+?\.عين:(\d+:\d+: .*)$")
_TRAP_LINE = re.compile(r"\.عين:(\d+):\d+: ")


def z3_path() -> str | None:
    found = shutil.which("z3")
    if found:
        return found
    if os.path.isfile("/opt/homebrew/bin/z3"):
        return "/opt/homebrew/bin/z3"
    return None


def stage0_build(entry: str, out_path: str) -> tuple[bool, str]:
    """Compile with stage 0.  ``(succeeded, rendered diagnostics)`` (the gate swaps in a copy of ``$AIN``)."""
    import io

    opts = driver.Options(verb=driver.BUILD, entry=entry, out=out_path)
    buffer = io.StringIO()
    result, image = driver.compile_program(opts, out=buffer)
    text = result.diags.render_all(result.source_map) if len(result.diags) else ""
    if result.diags.has_errors or not image:
        return False, text
    with open(out_path, "wb") as handle:
        handle.write(image)
    return True, text


def verdict_lines(stdout: str) -> list[str]:
    """The prover's report, each contract line without its path and without the counterexample."""
    found: list[str] = []
    for line in stdout.replace("\r\n", "\n").split("\n"):
        if line.startswith("إثبات العقود: "):
            found.append(line)
            continue
        match = _REPORT_PATH.match(line)
        if match:
            text = match.group(1)
            if ": اتكسر — " in text:
                text = text.split(" — ", 1)[0]
            if ": مش معروف (" in text:
                text = text.split(" (", 1)[0]
            found.append(text)
    return found


def expected_lines(path: str) -> list[str]:
    lines: list[str] = []
    with open(path, "r", encoding="utf-8") as handle:
        for raw in handle:
            stripped = raw.strip()
            if not stripped.startswith("//"):
                break
            if stripped.startswith(D_PROOF):
                lines.append(stripped[len(D_PROOF):])
    return lines


class Dump:
    """One dumped VC: our verdict, our model, and the SMT-LIB text."""

    def __init__(self, path: str) -> None:
        self.path = path
        with open(path, "r", encoding="utf-8") as handle:
            self.text = handle.read()
        #: The dump defines a product or a division by a variable with its real meaning (``(* x y)``, ``div``).
        self.nonlinear = "(set-logic QF_NIA)" in self.text
        self.contract = ""
        self.unit = ""
        self.solver = ""
        self.verdict = ""
        self.inputs: list[tuple[str, str]] = []
        self.model: list[tuple[str, str]] = []
        for line in self.text.split("\n"):
            if line.startswith("; عقد: "):
                self.contract = line[len("; عقد: "):]
            elif line.startswith("; الوحدة: "):
                self.unit = line[len("; الوحدة: "):]
            elif line.startswith("; الحلّال: "):
                self.solver = line[len("; الحلّال: "):]
            elif line.startswith("; الحكم: "):
                self.verdict = line[len("; الحكم: "):]
            elif line.startswith("; المدخلات:"):
                for item in line[len("; المدخلات:"):].split():
                    name, _, value = item.partition("=")
                    self.inputs.append((name, value))
            elif line.startswith("; نموذج: "):
                name, value = line[len("; نموذج: "):].split(" ", 1)
                self.model.append((name, value))

    def contract_line(self) -> int:
        match = re.search(r"\.عين:(\d+):\d+ ", self.contract)
        return int(match.group(1)) if match else -1

    def smt_value(self, value: str) -> str:
        if value in ("true", "false"):
            return value
        number = int(value)
        return f"(- {-number})" if number < 0 else str(number)

    def query(self) -> str:
        """The problem for z3; a non-linear one under a timeout (it answers "unknown" instead of hanging)."""
        if not self.nonlinear:
            return self.text
        budget = Z3_UNKNOWN_MS if self.solver == "unknown" else Z3_QUERY_MS
        return f"(set-option :timeout {budget})\n" + self.text

    def pinned(self) -> str:
        """The problem with every variable fixed to our model: z3 must say sat."""
        body = self.text.replace("(check-sat)\n", "")
        pins = "".join(f"(assert (= {name} {self.smt_value(value)}))\n" for name, value in self.model)
        return body + pins + "(check-sat)\n"


def z3_answers(z3: str, problems: list[str]) -> list[str]:
    """z3 on each problem (one process, ``(reset)`` between)."""
    if not problems:
        return []
    text = "\n(reset)\n".join(problems)
    done = subprocess.run([z3, "-in"], input=text, capture_output=True, text=True, timeout=3600)
    # z3 بيكمّل بعد غلط في القراية (وبيقول sat على اللي فضل): أي غلط هنا عيب في الملف اللي كتبناه.
    assert "(error" not in done.stdout, done.stdout[:600]
    return [line.strip() for line in done.stdout.split("\n") if line.strip() in ("sat", "unsat", "unknown")]


def replace_main(source: str, call: str) -> str:
    """The program with its ``ابدأ`` (the last definition) replaced by one that makes ``call``."""
    index = source.rfind("دالة ابدأ() {")
    assert index >= 0, "البرنامج مالوش «ابدأ» في الآخر"
    return source[:index] + "دالة ابدأ() {\n    _ = " + call + "\n}\n"


def literal(value: str) -> str:
    if value == "true":
        return "صح"
    if value == "false":
        return "غلط"
    return value


class ProverCase(unittest.TestCase):
    """Builds ``عين١`` once for the whole module."""

    maxDiff = None
    _exe: str | None = None
    _tmp: tempfile.TemporaryDirectory | None = None
    #: Non-linear dumps we called unsat and z3 answered "unknown" on (its timeout), over the whole run.
    z3_gave_up = 0

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest(f"مفيش {ENTRY}")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-contract-prover-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, entry: str, out_path: str, *flags: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run(
            [self._exe, "ابني", entry, "--مكتبة", LIBRARY, *flags, "--ناتج", out_path],
            capture_output=True, timeout=BUILD_TIMEOUT,
        )

    def build_with_prover(self, entry: str, work: str, tag: str) -> tuple[subprocess.CompletedProcess, list[Dump], str]:
        vcs = os.path.join(work, f"شروط_{tag}")
        os.makedirs(vcs, exist_ok=True)
        exe = os.path.join(work, f"{tag}.exe")
        done = self.build(entry, exe, "--أثبت_العقود", "--اطبع_شروط_smt", vcs)
        dumps = [Dump(os.path.join(vcs, name)) for name in sorted(os.listdir(vcs), key=lambda n: int(n.split(".")[0]))]
        return done, dumps, exe

    def check_dumps_with_z3(self, dumps: list[Dump], label: str, failures: list[str]) -> tuple[int, int]:
        """Our unsat must be z3 unsat; our model must satisfy z3. Returns (checked, unknown-where-z3-decides)."""
        z3 = z3_path()
        if z3 is None:
            return 0, 0
        answers = z3_answers(z3, [d.query() for d in dumps])
        self.assertEqual(len(answers), len(dumps), f"{label}: z3 ما ردّش على كل الشروط")
        with_model = [d for d in dumps if d.solver == "sat"]
        pinned = z3_answers(z3, [d.pinned() for d in with_model])
        undecided = 0
        for dump, answer in zip(dumps, answers):
            if dump.solver == "unsat" and answer == "unknown" and dump.nonlinear:
                # z3 ما حسمش مسألة مش خطية في وقتها: ما اتراجعتش (بتتعد وتتطبع)، ومش موافقة.
                ProverCase.z3_gave_up += 1
                continue
            if dump.solver == "unsat" and answer != "unsat":
                failures.append(f"{label}: {os.path.basename(dump.path)} قلنا اتثبت وz3 قال {answer}")
            if dump.solver == "sat" and answer == "unsat":
                failures.append(f"{label}: {os.path.basename(dump.path)} قلنا ليه حل وz3 قال unsat")
            if dump.solver == "unknown" and answer in ("sat", "unsat"):
                undecided += 1
        for dump, answer in zip(with_model, pinned):
            if answer != "sat":
                failures.append(f"{label}: {os.path.basename(dump.path)} نموذجنا ما بيحققش الصيغة (z3: {answer})")
        return len(dumps), undecided

    def replay(self, source: str, dump: Dump, work: str, tag: str, arity: dict[str, int]) -> str:
        """Run the counterexample.  "" if it stopped at the contract, a reason otherwise, None-like "skip" if not feasible."""
        if any(name.startswith("[") for name, _ in dump.inputs):
            return "skip"
        unit = dump.unit
        if unit not in arity or arity[unit] != len(dump.inputs):
            return "skip"
        call = f"{unit}(" + "، ".join(literal(value) for _, value in dump.inputs) + ")"
        program = os.path.join(work, f"مثال_{tag}.عين")
        with open(program, "w", encoding="utf-8") as handle:
            handle.write(replace_main(source, call))
        exe = os.path.join(work, f"مثال_{tag}.exe")
        done = self.build(program, exe)
        if done.returncode != 0:
            return "skip"
        run = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
        err = run.stderr.decode("utf-8", "replace")
        match = _TRAP_LINE.search(err)
        if run.returncode != 3 or not match or int(match.group(1)) != dump.contract_line():
            return f"المثال {call} ما وقّفش عند العقد (كود {run.returncode}: {err.strip()[:200]})"
        return ""


def function_arities(source: str) -> dict[str, int]:
    """Plain (non-method) functions and how many parameters they take, by the name the prover prints."""
    found: dict[str, int] = {}
    for match in re.finditer(r"^دالة ([^\s(\[]+)(?:\[[^\]]*\])?\(([^)]*)\)", source, re.M):
        params = [p for p in match.group(2).split("،") if p.strip()]
        found[match.group(1)] = len(params)
        found[normalize_name(match.group(1))] = len(params)
    return found


def normalize_name(name: str) -> str:
    """The checker's spelling of a name (hamza forms folded, shadda dropped) — what the report prints."""
    table = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ّ": None})
    return name.translate(table)


class CorpusVerdicts(ProverCase):
    """Every corpus program: the expected verdicts, z3 on every VC, and every refutation replayed."""

    def test_corpus(self) -> None:
        assert self._tmp
        programs = sorted(n for n in os.listdir(CORPUS) if n.endswith(".عين"))
        self.assertGreaterEqual(len(programs), FLOOR, "الحزمة اتصغّرت")
        failures: list[str] = []
        vcs = undecided = replayed = lemmas = 0
        for index, name in enumerate(programs):
            entry = os.path.join(CORPUS, name)
            with open(entry, "r", encoding="utf-8") as handle:
                source = handle.read()
            done, dumps, exe = self.build_with_prover(entry, self._tmp.name, f"م{index}")
            out = done.stdout.decode("utf-8", "replace")
            err = done.stderr.decode("utf-8", "replace")
            if done.returncode != 0:
                failures.append(f"{name}: ما اتبناش: {err[:300]}")
                continue
            got = verdict_lines(out)
            want = expected_lines(entry)
            if got != want:
                failures.append(f"{name}:\n  لقينا {got}\n  مستنيين {want}")
            if can_run():
                expect = Expectations(entry)
                run = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
                if normalize(run.stdout.decode("utf-8", "replace")) != expect.stdout or run.returncode != 0:
                    failures.append(f"{name}: التشغيل: {run.returncode} {run.stdout[:200]!r}")
            checked, missed = self.check_dumps_with_z3(dumps, name, failures)
            vcs += checked
            undecided += missed
            lemmas += sum(1 for dump in dumps if dump.verdict == "لمّة")
            arity = function_arities(source)
            for dump in dumps:
                if dump.verdict != "اتكسر" or not can_run():
                    continue
                why = self.replay(source, dump, self._tmp.name, f"{index}_{os.path.basename(dump.path)}", arity)
                if why == "skip":
                    continue
                replayed += 1
                if why:
                    failures.append(f"{name}: {dump.contract}: {why}")
        print(f"\n[إثبات_العقود] برامج: {len(programs)}، شروط اتراجعت بـz3: {vcs} (منها لمّات: {lemmas})، "
              f"مش معروف وz3 حسمها: {undecided}، z3 ما حسمش: {ProverCase.z3_gave_up}، أمثلة اتشغّلت: {replayed}")
        self.assertGreater(lemmas, 0, "مفيش ولا لمّة اتكتبت للمراجع (المتغيرات المعرّفة)")
        self.assertEqual(failures, [], "\n".join(failures))


class SameImage(ProverCase):
    """The prover only reports: with the flag and without it the image is the same, byte for byte."""

    def test_image_does_not_change(self) -> None:
        assert self._tmp
        for name in ("12_حساب_مش_خطي.عين", "13_نداءات_من_غير_عقد.عين", "14_لفات_بتكتب.عين"):
            entry = os.path.join(CORPUS, name)
            plain = os.path.join(self._tmp.name, "من_غير.exe")
            proved = os.path.join(self._tmp.name, "بالمثبت.exe")
            self.assertEqual(self.build(entry, plain).returncode, 0)
            self.assertEqual(self.build(entry, proved, "--أثبت_العقود").returncode, 0)
            with open(plain, "rb") as one, open(proved, "rb") as two:
                self.assertEqual(one.read(), two.read(), f"{name}: الصورة اتغيّرت بالمثبت")


class ExternalCall(ProverCase):
    """A call that reaches a «بره» function forgets memory: the fact about the global is never called proved.
    (The corpus runs on every host, so the external function lives here, with the host's own library.)"""

    def test_external_call_forgets(self) -> None:
        assert self._tmp
        if sys.platform == "darwin":
            block = 'بره "libSystem" {\n    @اسم("getpid")\n    دالة رقم_العملية(): ص٣٢\n}\n'
        elif sys.platform == "win32":
            block = 'بره "kernel32" {\n    @اسم("GetCurrentProcessId")\n    دالة رقم_العملية(): ط٣٢\n}\n'
        else:
            self.skipTest("مفيش دالة برّانية معروفة للمضيف ده هنا")
        entry = os.path.join(self._tmp.name, "برّاني.عين")
        with open(entry, "w", encoding="utf-8") as handle:
            handle.write(
                block + "\nحط حد: ص٦٤ = ١٠\n\n"
                "دالة اسأل(): ص٦٤ {\n    على مسؤوليتي { رجّع رقم_العملية() زي ص٦٤ }\n}\n\n"
                "دالة ما_بتسألش(): ص٦٤ { ٧ }\n\n"
                "@يتطلب(حد == ١٠)\n@يضمن(النتيجة == ١٠)\n"
                "دالة بعد_برّاني(): ص٦٤ {\n    _ = اسأل()\n    حد\n}\n\n"
                "@يتطلب(حد == ١٠)\n@يضمن(النتيجة == ١٠)\n"
                "دالة من_غير_برّاني(): ص٦٤ {\n    _ = ما_بتسألش()\n    حد\n}\n\n"
                "دالة ابدأ() {\n    حد = ١٠\n    خلي أ = من_غير_برّاني()\n    اطبع(\"{أ} {بعد_برّاني()}\")\n}\n"
            )
        done = self.build(entry, os.path.join(self._tmp.name, "برّاني.exe"), "--أثبت_العقود")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        got = verdict_lines(done.stdout.decode("utf-8", "replace"))
        self.assertIn("15:1: «@يضمن» على «بعد_برّاني»: مش معروف", got)
        self.assertIn("22:1: «@يضمن» على «من_غير_برّاني»: اتثبت", got)
        self.assertIn("الذاكرة بعد نداء دالة برّانية", done.stdout.decode("utf-8", "replace"))


class EffectDeclarations(ProverCase):
    """``@بيكتب(…)``: the declared write set is checked against the effect computed from the body; a set that is
    too small, or a declaration that would have to be trusted for a reason nobody signed (an indirect call, a
    runtime helper, a write through a pointer loaded in safe code), is a compile error under ``--أثبت_العقود``.
    The checker rejects a malformed list in every build."""

    HEAD = (
        "حط عداد: ص٦٤ = ٠\nحط حد: ص٦٤ = ١٠\nحط مؤشر_دالة: دالة(ص٦٤): ص٦٤ = ضعف\n\n"
        "دالة ضعف(س: ص٦٤): ص٦٤ { س +% س }\n\n"
    )
    MAIN = "\nدالة ابدأ() {\n    حط س: ص٦٤ = ٠\n    ف(&س، ٣)\n    اطبع(\"{س} {عداد} {حد}\")\n}\n"

    def prove(self, name: str, function: str, *flags: str) -> subprocess.CompletedProcess:
        assert self._tmp
        entry = os.path.join(self._tmp.name, name + ".عين")
        with open(entry, "w", encoding="utf-8") as handle:
            handle.write(self.HEAD + function + self.MAIN)
        return self.build(entry, os.path.join(self._tmp.name, name + ".exe"), *flags)

    def rejected(self, name: str, function: str, *needles: str, with_prover: bool = True) -> None:
        done = self.prove(name, function, *(["--أثبت_العقود"] if with_prover else []))
        err = done.stderr.decode("utf-8", "replace")
        self.assertNotEqual(done.returncode, 0, f"{name}: اتبنى والمفروض يترفض\n{done.stdout.decode('utf-8', 'replace')}")
        for needle in needles:
            self.assertIn(needle, err, f"{name}: {err}")
        self.assertNotIn("panic", err)

    def test_checked_declaration(self) -> None:
        done = self.prove("صح", "@بيكتب(عداد، *م)\nدالة ف(م: &ص٦٤، ن: ص٦٤) { *م = ن ؛ عداد = ن }\n", "--أثبت_العقود")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertIn("7:1: «@بيكتب» على «ف»: اتفحص", done.stdout.decode("utf-8", "replace"))

    def test_missing_global(self) -> None:
        self.rejected("ناقص_عام", "@بيكتب(*م)\nدالة ف(م: &ص٦٤، ن: ص٦٤) { *م = ن ؛ عداد = ن }\n",
                      ".عين:7:1: خطأ: «ف» بتكتب في «عداد» وهو مش في «@بيكتب» بتاعتها")

    def test_missing_parameter(self) -> None:
        self.rejected("ناقص_معامل", "@بيكتب(عداد)\nدالة ف(م: &ص٦٤، ن: ص٦٤) { *م = ن ؛ عداد = ن }\n",
                      ".عين:7:1: خطأ: «ف» بتكتب في «*م» وهو مش في «@بيكتب» بتاعتها")

    def test_missing_through_a_callee(self) -> None:
        self.rejected("ناقص_نداء",
                      "دالة زوّد(ن: ص٦٤) { حط ي: ص٦٤ = ٠ ؛ طول ما ي < ن { عداد = عداد +% ١ ؛ ي += ١ } }\n\n"
                      "@بيكتب(*م)\nدالة ف(م: &ص٦٤، ن: ص٦٤) { *م = ن ؛ زوّد(ن) }\n",
                      "خطأ: «ف» بتكتب في «عداد» وهو مش في «@بيكتب» بتاعتها")

    def test_missing_on_a_contracted_function(self) -> None:
        """With a contract the body lives in an inner function; the error still names the function as written."""
        self.rejected("ناقص_بعقد",
                      "@يتطلب(ن ≥ ٠)\n@بيكتب(*م)\nدالة ف(م: &ص٦٤، ن: ص٦٤) { *م = ن ؛ عداد = ن }\n",
                      "خطأ: «ف» بتكتب في «عداد» وهو مش في «@بيكتب» بتاعتها")

    def test_indirect_call_is_not_trusted(self) -> None:
        self.rejected("غير_مباشر", "@بيكتب(*م)\nدالة ف(م: &ص٦٤، ن: ص٦٤) { *م = مؤشر_دالة(ن) }\n",
                      "خطأ: «@بيكتب» على «ف» ما ينفعش يتصدّق: فيها نداء غير مباشر")

    def test_runtime_call_is_not_trusted(self) -> None:
        self.rejected("طباعة", "@بيكتب(*م)\nدالة ف(م: &ص٦٤، ن: ص٦٤) { *م = ن ؛ لو ن > ١٠٠ { اطبع(\"{ن}\") } }\n",
                      "خطأ: «@بيكتب» على «ف» ما ينفعش يتصدّق: بتنادي مساعد من بيئة التشغيل")

    def test_undeclared_anywhere_callee_is_not_trusted(self) -> None:
        """The raw write is in a callee that carries no declaration: the caller's declaration cannot cover it."""
        self.rejected("نداء_خام",
                      "دالة خام(ع: مقاس، ن: ص٦٤) { على مسؤوليتي { *(ع زي *ص٦٤) = ن } }\n\n"
                      "@بيكتب(*م)\nدالة ف(م: &ص٦٤، ن: ص٦٤) { *م = ن ؛ خام(٤٠٩٦، ن) }\n",
                      "خطأ: «@بيكتب» على «ف» ما ينفعش يتصدّق: بينادي «خام»")

    def test_trusted_raw_write_is_listed(self) -> None:
        done = self.prove("خام",
                          "دالة عنوان(م: &ص٦٤): مقاس { على مسؤوليتي { رجّع م زي *ثابت ص٦٤ زي مقاس } }\n\n"
                          "@بيكتب(*م)\nدالة ف(م: &ص٦٤، ن: ص٦٤) {\n    خلي ع = عنوان(م)\n"
                          "    على مسؤوليتي { *(ع زي *ص٦٤) = ن }\n}\n", "--أثبت_العقود")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertIn("«@بيكتب» على «ف»: متصدّق من غير فحص (بتكتب من مؤشر خام وفيها «على مسؤوليتي»)",
                      done.stdout.decode("utf-8", "replace"))

    def test_malformed_lists(self) -> None:
        for name, attribute, needle in (
            ("مش_مؤشر", "@بيكتب(*ن)", "«*…» في «@بيكتب» لمعامل مؤشر أو مرجع من معاملات الدالة"),
            ("مش_عام", "@بيكتب(م)", "وسيط «@بيكتب» من غير «*» لازم يبقى متغير عام"),
            ("مش_اسم", "@بيكتب(عداد + ١)", "وسيط «@بيكتب» اسم متغير عام، أو «*معامل» لمعامل مؤشر أو مرجع، أو «*ده»"),
            ("مش_معروف", "@بيكتب(مش_موجود)", "مش عارف الاسم «مش_موجود»"),
        ):
            with self.subTest(name):
                self.rejected(name, attribute + "\nدالة ف(م: &ص٦٤، ن: ص٦٤) { *م = ن }\n", needle, with_prover=False)


class StrictMode(ProverCase):
    """``--عقود_لازم_تتثبت`` with the prover: a contract proved by the prover or the optimizer passes."""

    def test_strict_without_optimizer(self) -> None:
        assert self._tmp
        entry = os.path.join(self._tmp.name, "لازم.عين")
        with open(entry, "w", encoding="utf-8") as handle:
            handle.write(
                "@يضمن(النتيجة ≥ ٠)\n"
                "دالة مطلق(س: ص٦٤): ص٦٤ {\n    لو س < ٠ { رجّع ٠ - س }\n    س\n}\n\n"
                "@يضمن(النتيجة ≥ ٠)\n"
                "دالة مربع(س: ص٣٢): ص٦٤ { ((س زي ع٦٤) * (س زي ع٦٤)) زي ص٦٤ }\n\n"
                "دالة ابدأ() {\n    اطبع(\"{مطلق(-٣)} {مربع(٢)}\")\n}\n"
            )
        out = os.path.join(self._tmp.name, "لازم.exe")
        done = self.build(entry, out, "--أثبت_العقود", "--عقود_لازم_تتثبت")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("خطأ: 1 عقد ما اتثبتش («--عقود_لازم_تتثبت»)", done.stderr.decode("utf-8", "replace"))
        # من غير «مربع» كله بيتثبت فالبناء بيعدّي.
        with open(entry, "w", encoding="utf-8") as handle:
            handle.write(
                "@يضمن(النتيجة ≥ ٠)\n"
                "دالة مطلق(س: ص٦٤): ص٦٤ {\n    لو س < ٠ { رجّع ٠ - س }\n    س\n}\n\n"
                "دالة ابدأ() {\n    اطبع(\"{مطلق(-٣)}\")\n}\n"
            )
        done = self.build(entry, out, "--أثبت_العقود", "--عقود_لازم_تتثبت")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))

    def test_strict_with_optimizer(self) -> None:
        """The optimizer cannot prove `٠ - س ≥ ٠` (its ranges are non-negative); the prover can."""
        assert self._tmp
        entry = os.path.join(self._tmp.name, "لازم_O1.عين")
        with open(entry, "w", encoding="utf-8") as handle:
            handle.write(
                "@يضمن(النتيجة ≥ ٠)\n"
                "دالة مطلق(س: ص٦٤): ص٦٤ {\n    لو س < ٠ { رجّع ٠ - س }\n    س\n}\n\n"
                "دالة ابدأ() {\n    _ = مطلق(-٣)\n}\n"
            )
        out = os.path.join(self._tmp.name, "لازم_O1.exe")
        alone = self.build(entry, out, "-O1", "--عقود_لازم_تتثبت")
        self.assertNotEqual(alone.returncode, 0, "المحسّن لوحده كان المفروض ما يثبتوش")
        both = self.build(entry, out, "-O1", "--أثبت_العقود", "--عقود_لازم_تتثبت")
        self.assertEqual(both.returncode, 0, both.stderr.decode("utf-8", "replace"))
        text = both.stdout.decode("utf-8", "replace")
        self.assertIn("العقود: 0 اتثبت وقت الترجمة، و1 لسه بيتفحص وقت التشغيل", text)
        self.assertIn("إثبات العقود: 1 اتثبت، و0 اتكسر، و0 مش معروف", text)


class RunAndTestVerbs(ProverCase):
    """``--أثبت_العقود`` with ``شغّل`` and ``اختبر`` (they build with fresh options, so the flag has to be carried
    over), and with the build cache on (a cached image must not skip the prover)."""

    PROVED = (
        "@يضمن(النتيجة ≥ ٠)\n"
        "دالة مطلق(س: ص٦٤): ص٦٤ {\n    لو س < ٠ { رجّع ٠ - س }\n    س\n}\n\n"
    )
    #: الضرب الصحيح بقى بيتثبت (المربع مش سالب)؛ العشري لسه مش معروف.
    UNPROVED = (
        "@يضمن(النتيجة ≥ ٠)\n"
        "دالة مربع(س: ص٣٢): ص٦٤ { ((س زي ع٦٤) * (س زي ع٦٤)) زي ص٦٤ }\n\n"
    )

    def verb(self, verb: str, entry: str, *flags: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run([self._exe, verb, entry, "--مكتبة", LIBRARY, *flags], capture_output=True,
                              timeout=BUILD_TIMEOUT)

    def write(self, name: str, text: str) -> str:
        assert self._tmp
        entry = os.path.join(self._tmp.name, name)
        with open(entry, "w", encoding="utf-8") as handle:
            handle.write(text)
        return entry

    def test_run_prints_the_report_then_the_program(self) -> None:
        if not can_run():
            self.skipTest("البرامج مش بتشتغل هنا")
        entry = self.write("شغّل_مثبت.عين", self.PROVED + "دالة ابدأ() {\n    اطبع(\"{مطلق(-٣)}\")\n}\n")
        done = self.verb("شغّل", entry, "--أثبت_العقود")
        out = done.stdout.decode("utf-8", "replace").split("\n")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertEqual(out[0], "إثبات العقود: 1 اتثبت، و0 اتكسر، و0 مش معروف")
        self.assertIn("«@يضمن» على «مطلق»: اتثبت", out[1])
        self.assertEqual(out[2], "3")

    def test_run_refuses_an_unproved_contract(self) -> None:
        if not can_run():
            self.skipTest("البرامج مش بتشتغل هنا")
        entry = self.write("شغّل_لازم.عين",
                           self.PROVED + self.UNPROVED + "دالة ابدأ() {\n    اطبع(\"اشتغل {مطلق(-٣)} {مربع(٢)}\")\n}\n")
        done = self.verb("شغّل", entry, "--أثبت_العقود", "--عقود_لازم_تتثبت")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("خطأ: 1 عقد ما اتثبتش («--عقود_لازم_تتثبت»)", done.stderr.decode("utf-8", "replace"))
        self.assertNotIn("اشتغل", done.stdout.decode("utf-8", "replace"), "البرنامج اشتغل وفيه عقد ما اتثبتش")

    def test_test_verb_prints_the_report(self) -> None:
        if not can_run():
            self.skipTest("البرامج مش بتشتغل هنا")
        entry = self.write("اختبر_مثبت.عين",
                           self.PROVED + "@اختبار\nدالة اختبار_المطلق() {\n    اتأكد(مطلق(-٣) == ٣، \"مطلق\")\n}\n")
        done = self.verb("اختبر", entry, "--أثبت_العقود")
        out = done.stdout.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertIn("إثبات العقود: 1 اتثبت، و0 اتكسر، و0 مش معروف", out)
        self.assertIn("اختبار_المطلق … تمام", out)
        self.assertLess(out.index("إثبات العقود"), out.index("اختبار_المطلق … تمام"))

    def test_cached_build_still_proves(self) -> None:
        """The second build of the same source hits the build cache; the report must still be printed."""
        assert self._tmp
        entry = self.write("مخزن_مثبت.عين", self.PROVED + "دالة ابدأ() {\n    _ = مطلق(-٣)\n}\n")
        exe = os.path.join(self._tmp.name, "مخزن_مثبت.exe")
        for attempt in ("الأول", "التاني"):
            done = self.build(entry, exe, "--أثبت_العقود")
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            self.assertIn("إثبات العقود: 1 اتثبت، و0 اتكسر، و0 مش معروف", done.stdout.decode("utf-8", "replace"),
                          f"البناء {attempt} ما طبعش تقرير المثبت")


# ───────────────────────── الحلّال لوحده ─────────────────────────

BIG = [2 ** 63, 2 ** 64, 2 ** 63 - 1, 2 ** 64 - 1, 2 ** 32, 2 ** 31]


def smt_num(n: int) -> str:
    return f"(- {-n})" if n < 0 else str(n)


def random_formula(rnd: random.Random) -> tuple[list[str], list[str], list[str]]:
    """``(declarations, variables, asserts)`` of one random QF_LIA problem."""
    ints = [f"x{i}" for i in range(rnd.randint(1, 4))]
    bools = [f"p{i}" for i in range(rnd.randint(0, 2))]
    decls = [f"(declare-const {v} Int)" for v in ints] + [f"(declare-const {v} Bool)" for v in bools]
    asserts: list[str] = []
    big = rnd.random() < 0.15
    for v in ints:
        roll = rnd.random()
        if roll < 0.55:
            lo = rnd.randint(-20, 5)
            asserts.append(f"(assert (<= {smt_num(lo)} {v} {smt_num(lo + rnd.randint(0, 30))}))")
        elif roll < 0.7 and big:
            asserts.append(f"(assert (<= 0 {v} {smt_num(rnd.choice(BIG))}))")

    def linear(depth: int = 0) -> str:
        terms = []
        for v in rnd.sample(ints, rnd.randint(1, len(ints))):
            terms.append(f"(* {smt_num(rnd.randint(-5, 5) or 1)} {v})")
        if depth < 1 and rnd.random() < 0.15:
            terms.append(f"(ite {boolean(2)} {linear(depth + 1)} {linear(depth + 1)})")
        constant = rnd.choice(BIG) * rnd.choice([1, -1]) if big and rnd.random() < 0.3 else rnd.randint(-20, 20)
        terms.append(smt_num(constant))
        return "(+ " + " ".join(terms) + ")"

    def boolean(depth: int) -> str:
        if depth >= 3 or rnd.random() < 0.35:
            if bools and rnd.random() < 0.25:
                return rnd.choice(bools)
            op = rnd.choice(["<=", "<", ">=", ">", "=", "distinct"])
            return f"({op} {linear()} {linear()})"
        op = rnd.choice(["and", "or", "not", "=>", "ite", "xor", "="])
        if op == "not":
            return f"(not {boolean(depth + 1)})"
        if op == "ite":
            return f"(ite {boolean(depth + 1)} {boolean(depth + 1)} {boolean(depth + 1)})"
        if op in ("=>", "xor", "="):
            return f"({op} {boolean(depth + 1)} {boolean(depth + 1)})"
        return f"({op} " + " ".join(boolean(depth + 1) for _ in range(rnd.randint(2, 3))) + ")"

    for _ in range(rnd.randint(1, 4)):
        asserts.append(f"(assert {boolean(0)})")
    return decls, ints + bools, asserts


def parse_our_answers(out: str) -> list[tuple[str, dict[str, str]]]:
    answers: list[tuple[str, dict[str, str]]] = []
    lines = out.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line in ("sat", "unsat", "unknown"):
            model: dict[str, str] = {}
            if line == "sat":
                i += 2
                while lines[i].strip() != ")":
                    m = re.match(r"\(define-fun (\S+) \(\) (?:Int|Bool) (.*)\)$", lines[i].strip())
                    assert m, lines[i]
                    model[m.group(1)] = m.group(2)
                    i += 1
            answers.append((line, model))
        i += 1
    return answers


class SolverFuzz(ProverCase):
    """``عين حلّ`` against z3 on random formulas: never unsound."""

    def test_random_formulas(self) -> None:
        assert self._tmp and self._exe
        z3 = z3_path()
        if z3 is None:
            self.skipTest("مفيش z3 يحكم")
        rnd = random.Random(SEED)
        problems = [random_formula(rnd) for _ in range(FUZZ_FORMULAS)]
        texts = ["\n".join(d + a) + "\n(check-sat)" for d, _, a in problems]
        failures: list[str] = []
        unknown = decided = 0
        batch = 200
        for start in range(0, len(texts), batch):
            chunk = texts[start:start + batch]
            path = os.path.join(self._tmp.name, f"فحص_{start}.smt2")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n(reset)\n".join(chunk))
            done = subprocess.run([self._exe, "حلّ", path], capture_output=True, text=True, timeout=1800)
            self.assertEqual(done.returncode, 0, done.stderr[:400])
            ours = parse_our_answers(done.stdout)
            self.assertEqual(len(ours), len(chunk))
            theirs = z3_answers(z3, chunk)
            pinned_idx = [k for k, (r, _) in enumerate(ours) if r == "sat"]
            pinned = []
            for k in pinned_idx:
                decls, names, asserts = problems[start + k]
                model = ours[k][1]
                pins = [f"(assert (= {v} {model[v]}))" for v in names if v in model]
                pinned.append("\n".join(decls + asserts + pins) + "\n(check-sat)")
            pinned_answers = dict(zip(pinned_idx, z3_answers(z3, pinned)))
            for k, ((ours_k, _), theirs_k) in enumerate(zip(ours, theirs)):
                label = f"مسألة {start + k}"
                if ours_k == "unsat" and theirs_k == "sat":
                    failures.append(f"{label}: قلنا unsat وz3 sat\n{chunk[k]}")
                elif ours_k == "sat":
                    if theirs_k == "unsat":
                        failures.append(f"{label}: قلنا sat وz3 unsat")
                    if pinned_answers.get(k) != "sat":
                        failures.append(f"{label}: نموذجنا غلط\n{chunk[k]}")
                elif ours_k == "unknown":
                    unknown += 1
                    if theirs_k in ("sat", "unsat"):
                        decided += 1
        print(f"\n[الحلّال] مسائل: {len(texts)}، مش معروف: {unknown} (z3 حسم {decided})، غلط: {len(failures)}")
        self.assertEqual(failures, [], "\n".join(failures[:5]))


# ───────────────────────── برامج عشوائية ─────────────────────────

PARAM_TYPES = [("ص٨", -128, 127), ("ط٨", 0, 255), ("منطقي", 0, 1)]


class RandomProgram:
    """One random function with contracts, and a ``ابدأ`` that calls it on its whole input domain."""

    def __init__(self, rnd: random.Random, index: int) -> None:
        self.rnd = rnd
        self.name = f"د{index}"
        count = rnd.randint(1, 2)
        names = ["أ", "ب"][:count]
        self.params = [(n, rnd.choice(PARAM_TYPES)) for n in names]
        self.ints = [n for n, t in self.params if t[0] != "منطقي"]
        self.bools = [n for n, t in self.params if t[0] == "منطقي"]
        self.locals: list[str] = []
        # دوال مساعدة بعقودها (س: ص٣٢): الدالة بتناديها، فشروطها أهداف عند النداء وضماناتها فروض بعده.
        self.helpers: list[str] = []
        self.helper_sources: list[str] = []
        self.calls_allowed = True
        for k in range(rnd.randint(0, 2)):
            self.add_helper(f"{self.name}_م{k}")
        # متغير عام، ودوال من غير عقود بتقراه وبتكتبه وبتكتب من مؤشر: الصغيرة بتتضمّن، واللي فيها لفّة بأثرها.
        self.global_name = f"ع_{self.name}"
        self.plain: list[str] = []
        self.pointer_writers: list[str] = []
        self.pointer_locals: list[str] = []
        self.with_memory = rnd.random() < 0.6
        if self.with_memory:
            self.add_plain_helpers()

    def add_plain_helpers(self) -> None:
        rnd = self.rnd
        g = self.global_name
        n = self.name
        loop = "حط ي: ص٣٢ = ٠ ؛ طول ما ي < (س & ٣) { ي += ١ }"
        sources = [
            # قارئة صغيرة، وقارئة بلفّة (ما بتكتبش حاجة).
            (f"{n}_قارئ", f"دالة {n}_قارئ(س: ص٣٢): ص٣٢ {{ (س & ١٥) + {g} }}"),
            (f"{n}_قارئ_لفة", f"دالة {n}_قارئ_لفة(س: ص٣٢): ص٣٢ {{ {loop} ؛ ي + ({g} & ٧) }}"),
            # كاتبة صغيرة، وكاتبة بلفّة (في العام).
            (f"{n}_كاتب", f"دالة {n}_كاتب(س: ص٣٢): ص٣٢ {{ {g} = س & ٧ ؛ س & ٣١ }}"),
            (f"{n}_كاتب_لفة", f"دالة {n}_كاتب_لفة(س: ص٣٢): ص٣٢ {{ {loop} ؛ {g} = ({g} + ي) & ١٥ ؛ ي }}"),
            # تعاود بيكتب في العام.
            (f"{n}_تعاود", f"دالة {n}_تعاود(س: ص٣٢): ص٣٢ {{ لو (س & ٣) == ٠ {{ رجّع ٠ }} ؛ {g} = ({g} + ١) & ١٥ ؛ "
                           f"{n}_تعاود((س & ٣) - ١) + ١ }}"),
        ]
        # `@بيكتب` على نصهم، وهو صح بالبناء: القارئة ولا حاجة، والكاتبة العام.
        declared = {f"{n}_قارئ": "@بيكتب()", f"{n}_قارئ_لفة": "@بيكتب()", f"{n}_كاتب": f"@بيكتب({g})",
                    f"{n}_كاتب_لفة": f"@بيكتب({g})", f"{n}_تعاود": f"@بيكتب({g})", f"{n}_من_مؤشر": "@بيكتب(*م)",
                    f"{n}_من_مؤشر_لفة": "@بيكتب(*م)", f"{n}_يقرا_مؤشر": f"@بيكتب({g})"}
        self.declared = declared
        for name, text in rnd.sample(sources, rnd.randint(1, len(sources))):
            self.plain.append(name)
            if rnd.random() < 0.5:
                text = declared[name] + "\n" + text
            self.helper_sources.append(text + "\n")
        # صافية بلفّة (ما بتتضمّنش) بتقرا العام: ناتجها بيفضل بعد كتابة برّه العام بس.
        self.pure = ""
        if rnd.random() < 0.5:
            self.pure = f"{n}_صافي"
            self.helper_sources.append(f"@صافي\nدالة {n}_صافي(س: ص٣٢): ص٣٢ {{ {loop} ؛ (س & ٧) + ({g} & ٧) + ي - ي }}\n")
        writers = [
            (f"{n}_من_مؤشر", f"دالة {n}_من_مؤشر(م: &ص٣٢، س: ص٣٢) {{ *م = س & ٣ }}"),
            (f"{n}_من_مؤشر_لفة", f"دالة {n}_من_مؤشر_لفة(م: &ص٣٢، س: ص٣٢) {{ {loop} ؛ *م = (*م + ي) & ٧ }}"),
            (f"{n}_يقرا_مؤشر", f"دالة {n}_يقرا_مؤشر(م: &ثابت ص٣٢، س: ص٣٢) {{ {loop} ؛ لو *م > ١٠٠٠٠٠٠ {{ {g} = ٠ }} }}"),
        ]
        for name, text in rnd.sample(writers, rnd.randint(1, len(writers))):
            self.pointer_writers.append(name)
            if rnd.random() < 0.5:
                text = self.declared[name] + "\n" + text
            self.helper_sources.append(text + "\n")

    def add_helper(self, name: str) -> None:
        rnd = self.rnd
        c = rnd.randint(-10, 10)
        body = rnd.choice([
            f"س * {rnd.choice([2, 3, -1])} + {c}",
            f"س / {rnd.choice([2, 3, -4])}",
            f"لو س < {c} {{ {c} - س }} والا {{ س - {c} }}",
            f"(س & ٦٣) + {c}",
            f"(((س زي ط٨) +% {abs(c)}) زي ص٣٢)",
        ])
        header = []
        if rnd.random() < 0.5:
            header.append(f"@يتطلب(س {rnd.choice(['≥', '≤', '>', '<'])} {rnd.randint(-100, 100)})")
        op = rnd.choice(["≥", "≤", ">", "<", "≠"])
        side = rnd.choice(["س", "٠", str(rnd.randint(-50, 50)), f"س + {c}"])
        header.append(f"@يضمن(النتيجة {op} {side})")
        self.helper_sources.append("\n".join(header + [f"دالة {name}(س: ص٣٢): ص٣٢ {{ {body} }}", ""]))
        self.helpers.append(name)

    def atom(self) -> str:
        pool = [f"({n} زي ص٣٢)" for n in self.ints] + self.locals
        if self.with_memory and self.calls_allowed and self.rnd.random() < 0.15:
            return self.global_name
        if pool and self.rnd.random() < 0.8:
            return self.rnd.choice(pool)
        # الثابت بنوعه: الزحف ما بينزّلش النوع المستني لثابت من غير نوع.
        return f"({self.rnd.randint(-20, 20)} زي ص٣٢)"

    def expr(self, depth: int = 0) -> str:
        r = self.rnd.random()
        if depth >= 2 or r < 0.3:
            return self.atom()
        a = self.expr(depth + 1)
        choice = self.rnd.randint(0, 13)
        if choice >= 12:
            choice = 12
        if choice <= 2:
            return f"({a} {self.rnd.choice(['+', '-'])} {self.expr(depth + 1)})"
        if choice == 3:
            return f"({a} * {self.rnd.choice([-3, -2, 2, 3])})"
        if choice == 4:
            return f"({a} / {self.rnd.choice([1, 2, 3, 5, -2])})"
        if choice == 5:
            return f"({a} % {self.rnd.choice([2, 3, 7])})"
        if choice == 6:
            return f"({a} & {self.rnd.choice([1, 7, 15, 255])})"
        if choice == 7:
            return f"({a} >> {self.rnd.choice([1, 2])})"
        if choice == 8:
            return f"(لو {self.cond(depth + 1)} {{ {a} }} والا {{ {self.expr(depth + 1)} }})"
        if choice == 9:
            # «زي» بيقص من غير فخ (٠٤ §٣).
            return f"(({a} زي {self.rnd.choice(['ط٨', 'ص٨'])}) زي ص٣٢)"
        if choice == 10:
            op = self.rnd.choice(["+%", "-%", "*%"])
            return f"((({a} زي ط٨) {op} ({self.expr(depth + 1)} زي ط٨)) زي ص٣٢)"
        if choice == 11 and self.helpers and self.calls_allowed:
            return f"{self.rnd.choice(self.helpers)}({a})"
        if choice == 12:
            return self.nonlinear(a, depth)
        return a

    def nonlinear(self, a: str, depth: int) -> str:
        """Two unknowns under ``*``, ``/``, ``%``, a shift, a bit operation; a mask that is not ``2^k - 1``; a call
        to a function without a contract."""
        rnd = self.rnd
        b = self.expr(depth + 1)
        kind = rnd.randint(0, 11)
        if kind == 0:
            return f"({a} * {b})"
        if kind == 1:
            return f"({a} *% {b})"
        if kind == 2:
            # القاسم مش صفر (غير كده الفخ بيوقّف اللف على المدخلات بدري)، وساعات أي حاجة.
            return f"({a} / {rnd.choice([f'(({b} & ٧) + ١)', f'({b} | ١)', b])})"
        if kind == 3:
            return f"({a} % {rnd.choice([f'(({b} & ٧) + ١)', f'({b} | ١)', b])})"
        if kind == 4:
            return f"({a} >> (({b} & {rnd.choice(['٣', '٧', '٣١'])}) زي ط٣٢))"
        if kind == 5:
            return f"({a} << (({b} & {rnd.choice(['١', '٣', '٣١'])}) زي ط٣٢))"
        if kind == 6:
            return f"({a} {rnd.choice(['&', '|', '^'])} {b})"
        if kind == 7:
            return f"({a} {rnd.choice(['&', '|', '^'])} {rnd.choice(['~٧', '٢٤٠', '0x0FF0', '٥', '-٨'])})"
        if kind == 8:
            return f"((({a} زي ط٨) * ({b} زي ط٨)) زي ص٣٢)" if rnd.random() < 0.5 else f"(({a} & ١٥) * ({b} & ١٥))"
        if self.plain and self.calls_allowed:
            return f"{rnd.choice(self.plain)}({a})"
        return f"(({a} & ٧) * {b})"

    def cond(self, depth: int = 0) -> str:
        r = self.rnd.random()
        if self.bools and r < 0.15:
            return self.rnd.choice(self.bools)
        if depth < 2 and r < 0.3:
            return f"({self.cond(depth + 1)} {self.rnd.choice(['و', 'أو'])} {self.cond(depth + 1)})"
        if depth < 2 and r < 0.35:
            return f"مش ({self.cond(depth + 1)})"
        op = self.rnd.choice(["<", "≤", ">", "≥", "==", "≠"])
        return f"{self.expr(depth + 1)} {op} {self.expr(depth + 1)}"

    def source(self) -> str:
        rnd = self.rnd
        # الشرط الأول (قبل المحليات ومن غير نداءات): بيتقري في «ابدأ» بنفس الأسامي.
        self.calls_allowed = False
        self.pre = self.cond(1) if rnd.random() < 0.4 else ""
        self.calls_allowed = True
        body: list[str] = []
        for k in range(rnd.randint(1, 3)):
            v = f"م{k}"
            body.append(f"    حط {v}: ص٣٢ = {self.expr()}")
            self.locals.append(v)
            if self.with_memory:
                self.memory_statements(body, k)
            roll = rnd.random()
            if roll < 0.3:
                body.append(f"    لو {self.cond()} {{ {v} = {self.expr()} }}")
            elif roll < 0.45:
                body.append(f"    لو {self.cond()} {{ رجّع {self.expr()} }}")
            elif roll < 0.75:
                bound = rnd.choice(["٣", "٧", "١٠"] + [f"(({n} زي ص٣٢) & ٧)" for n in self.ints])
                body.append(f"    حط ي{k}: ص٣٢ = ٠")
                self.locals.append(f"ي{k}")
                if rnd.random() < 0.7:
                    inv = rnd.choice([
                        f"ي{k} ≥ ٠", f"ي{k} ≤ {bound}", f"ي{k} ≥ ٠ و ي{k} ≤ {bound}", self.cond(1),
                    ])
                    body.append(f"    @ثابت_اللفة({inv})")
                step = self.expr(1)
                body.append(f"    طول ما ي{k} < {bound} {{")
                exit_roll = rnd.random()
                if exit_roll < 0.15:
                    body.append(f"        لو {self.cond(1)} {{ اخرج }}")
                elif exit_roll < 0.3:
                    body.append(f"        لو {self.cond(1)} {{ ي{k} += ١ ؛ كمّل }}")
                body.append(f"        {v} = {v} + (({step}) & ٣١)")
                if self.with_memory and rnd.random() < 0.3:
                    # اللفّة بتكتب: في العام، أو في محلي عنوانه متاخد.
                    targets = [self.global_name] + [name for name in self.locals if name.startswith("ن")]
                    target = rnd.choice(targets)
                    body.append(f"        {target} = ({target} + ١) & ١٥")
                body.append(f"        ي{k} += ١")
                body.append("    }")
        result = self.expr()
        frame_result = self.memory_result() if self.with_memory and rnd.random() < 0.45 else ""
        if frame_result:
            result = frame_result
        header: list[str] = []
        if self.pre:
            header.append(f"@يتطلب({self.pre})")
        for _ in range(rnd.randint(1, 2)):
            post = f"النتيجة {rnd.choice(['<', '≤', '>', '≥', '==', '≠'])} {self.post_side()}"
            if frame_result and rnd.random() < 0.7:
                post = f"النتيجة {rnd.choice(['==', '==', '≥', '≤'])} ٠"
            header.append(f"@يضمن({post})")
        params = "، ".join(f"{n}: {t[0]}" for n, t in self.params)
        lines = header + [f"دالة {self.name}({params}): ص٣٢ {{"] + body + [f"    {result}", "}", ""]
        globals_ = [f"حط {self.global_name}: ص٣٢ = ٠", ""] if self.with_memory else []
        return "\n".join(globals_ + self.helper_sources + lines)

    def memory_statements(self, body: list[str], k: int) -> None:
        """A snapshot of the global or of a local, then writes and calls that may or may not touch it: a result
        like ``ع - ق`` is zero exactly when nothing wrote in between."""
        rnd = self.rnd
        g = self.global_name
        if rnd.random() < 0.5:
            body.append(f"    خلي ق{k} = {g}")
            self.locals.append(f"ق{k}")
        if rnd.random() < 0.3:
            body.append(f"    {g} = ({self.expr(1)}) & ١٥")
        if self.pointer_writers and rnd.random() < 0.6:
            # محلي عنوانه بيتاخد، ونسخة منه قبل النداء.
            body.append(f"    حط ن{k}: ص٣٢ = ({self.expr(1)}) & ٧")
            body.append(f"    خلي ل{k} = ن{k}")
            target = rnd.choice([f"&ن{k}", f"&ن{k}", f"&{g}"])
            body.append(f"    {rnd.choice(self.pointer_writers)}({target}، {self.expr(1)})")
            self.locals += [f"ن{k}", f"ل{k}"]
        if self.pure and rnd.random() < 0.6:
            # نسخة من ناتج الصافية بوسيط ثابت، قبل اللي جاي من كتابات ونداءات.
            body.insert(len(body) - rnd.randint(0, min(2, len(body))), f"    خلي ص{k} = {self.pure}({k + 1})")
            self.locals.append(f"ص{k}")
        if self.plain and rnd.random() < 0.5:
            body.append(f"    _ = {rnd.choice(self.plain)}({self.expr(1)})")

    def memory_result(self) -> str:
        """Differences between a value and its snapshot (the facts the frame of a call keeps or loses)."""
        pairs = [(f"ن{k}", f"ل{k}") for k in range(3) if f"ل{k}" in self.locals]
        pairs += [(self.global_name, f"ق{k}") for k in range(3) if f"ق{k}" in self.locals]
        pairs += [(f"{self.pure}({k + 1})", f"ص{k}") for k in range(3) if f"ص{k}" in self.locals]
        if not pairs:
            return ""
        a, b = self.rnd.choice(pairs)
        return f"({a} - {b})"

    def post_side(self) -> str:
        pool = [f"({n} زي ص٣٢)" for n in self.ints] + [str(self.rnd.randint(-50, 300))]
        side = self.rnd.choice(pool)
        if self.rnd.random() < 0.4:
            side = f"{side} + {self.rnd.randint(-20, 20)}"
        return side

    def main(self) -> str:
        """Every input: nested loops over each parameter's whole domain."""
        lines = ["دالة ابدأ() {"]
        indent = "    "
        closes: list[str] = []
        for n, (t, lo, hi) in self.params:
            if t == "منطقي":
                lines.append(f"{indent}لكل {n} في [غلط، صح] {{")
                closes.append(f"{indent}}}")
                indent += "    "
                continue
            lines.append(f"{indent}حط {n}: {t} = {lo}")
            lines.append(f"{indent}لف {{")
            closes.append(f"{indent}}}")
            closes.append(f"{indent}    لو {n} == {hi} {{ اخرج }}\n{indent}    {n} += ١")
            indent += "    "
        call = f"{self.name}(" + "، ".join(n for n, _ in self.params) + ")"
        if self.pre:
            lines.append(f"{indent}لو {self.pre} {{ _ = {call} }}")
        else:
            lines.append(f"{indent}_ = {call}")
        for close in reversed(closes):
            lines.append(close)
        lines.append("}")
        return "\n".join(lines) + "\n"


class RandomPrograms(ProverCase):
    """Random functions, exhaustively executed: a proved contract never stops the program."""

    def test_random_programs(self) -> None:
        assert self._tmp
        if not can_run():
            self.skipTest("البرامج مش بتشتغل هنا")
        rnd = random.Random(SEED * 7919)
        failures: list[str] = []
        stats = {"اتثبت": 0, "اتكسر": 0, "مش معروف": 0}
        built = replayed = 0
        for index in range(FUZZ_PROGRAMS):
            program = RandomProgram(rnd, index)
            source = program.source() + "\n" + program.main()
            entry = os.path.join(self._tmp.name, f"عشوائي_{index}.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            done, dumps, exe = self.build_with_prover(entry, self._tmp.name, f"ع{index}")
            if done.returncode != 0:
                # برنامج عشوائي ممكن ما يترجمش (نوع مش مظبوط): ده عيب في المولّد، مش في المثبت — إلا `@بيكتب`:
                # إعلانات المولّد صح بالبناء، فرفضها عيب في فحص الأثر.
                if "«@بيكتب»" in done.stderr.decode("utf-8", "replace"):
                    failures.append(f"عشوائي_{index}: إعلان صح اترفض:\n{source}\n{done.stderr.decode('utf-8', 'replace')[:300]}")
                continue
            built += 1
            out = done.stdout.decode("utf-8", "replace")
            verdicts: dict[int, str] = {}
            for line in out.split("\n"):
                m = re.match(r"^  .+?\.عين:(\d+):\d+: .*?: (اتثبت|اتكسر|مش معروف)", line)
                if m:
                    verdicts[int(m.group(1))] = m.group(2)
                    stats[m.group(2)] += 1
            run = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
            err = run.stderr.decode("utf-8", "replace")
            stopped = _TRAP_LINE.search(err) if run.returncode == 3 else None
            if stopped:
                line = int(stopped.group(1))
                if verdicts.get(line) == "اتثبت":
                    failures.append(f"عشوائي_{index}: العقد في السطر {line} «اتثبت» ووقّف البرنامج:\n{source}\n{err}")
            elif run.returncode not in (0, 3):
                failures.append(f"عشوائي_{index}: التشغيل خرج بـ{run.returncode}: {err[:200]}")
            self.check_dumps_with_z3(dumps, f"عشوائي_{index}", failures)
            arity = function_arities(source)
            for dump in dumps:
                if dump.verdict != "اتكسر":
                    continue
                why = self.replay(source, dump, self._tmp.name, f"ع{index}_{os.path.basename(dump.path)}", arity)
                if why == "skip":
                    continue
                replayed += 1
                if why:
                    failures.append(f"عشوائي_{index}: {dump.contract}: {why}\n{source}")
        print(f"\n[برامج عشوائية] اتبنت: {built} من {FUZZ_PROGRAMS}، الأحكام: {stats}، أمثلة اتشغّلت: {replayed}")
        self.assertGreater(built, FUZZ_PROGRAMS // 2, "المولّد العشوائي بيطلّع برامج مش بتترجم كتير")
        self.assertEqual(failures, [], "\n".join(failures[:3]))


# ───────────────────────── الحدود المضبوطة للحساب اللي مش خطي ─────────────────────────


def wrap32(n: int) -> int:
    """``n`` as a ``ص٣٢`` (two's complement)."""
    n &= 0xFFFFFFFF
    return n - 0x100000000 if n >= 0x80000000 else n


class ExactTerm:
    """A random ``ص٣٢`` expression over one 8-bit parameter, with its value computed here too.

    Only operations whose meaning needs no oracle: a constant offset, masks with any constant (``&``, ``|``,
    ``^``), shifts right by a constant or by a masked amount, a product or a wrapping product of two masked
    values, a quotient and a remainder by a masked value plus one.  Every intermediate fits ``ص٣٢`` (the
    language would trap otherwise), so Python's integers and the program agree."""

    MASKS = [1, 3, 5, 7, 12, 15, 0x30, 0xF0, 0x0FF0, 255, -8, -16, -256, 0x7FFFFFF0]

    def __init__(self, rnd: random.Random) -> None:
        self.rnd = rnd

    def build(self, depth: int = 0) -> tuple[str, "callable[[int], int]"]:
        rnd = self.rnd
        if depth >= 3 or rnd.random() < 0.25:
            if rnd.random() < 0.75:
                return "(أ زي ص٣٢)", lambda a: a
            c = rnd.randint(-40, 40)
            return f"({c} زي ص٣٢)", lambda a, c=c: c
        text, value = self.build(depth + 1)
        kind = rnd.randint(0, 9)
        if kind == 0:
            c = rnd.randint(-100, 100)
            return f"({text} + {c})", lambda a, v=value, c=c: v(a) + c
        if kind <= 3:
            m = rnd.choice(self.MASKS)
            op = ["&", "|", "^"][kind - 1]
            fn = {"&": lambda x, y: x & y, "|": lambda x, y: x | y, "^": lambda x, y: x ^ y}[op]
            return f"({text} {op} {m})", lambda a, v=value, m=m, fn=fn: wrap32(fn(v(a), m))
        if kind == 4:
            k = rnd.randint(1, 6)
            return f"({text} >> {k})", lambda a, v=value, k=k: v(a) >> k
        other, other_value = self.build(depth + 1)
        if kind == 5:
            m = rnd.choice([3, 7])
            return (f"({text} >> (({other} & {m}) زي ط٣٢))",
                    lambda a, v=value, w=other_value, m=m: v(a) >> (w(a) & m))
        if kind == 6:
            return (f"(({text} & ٦٣) * ({other} & ٣١))", lambda a, v=value, w=other_value: (v(a) & 63) * (w(a) & 31))
        if kind == 7:
            return (f"((({text} زي ط٨) *% ({other} زي ط٨)) زي ص٣٢)",
                    lambda a, v=value, w=other_value: ((v(a) & 255) * (w(a) & 255)) & 255)
        if kind == 8:
            # البتر ناحية الصفر (مش أرضية بايثون).
            def quotient(a: int, v=value, w=other_value) -> int:
                n, d = v(a), (w(a) & 7) + 1
                return abs(n) // d if n >= 0 else -(abs(n) // d)
            return f"({text} / (({other} & ٧) + ١))", quotient

        def remainder(a: int, v=value, w=other_value) -> int:
            n, d = v(a), (w(a) & 7) + 1
            return abs(n) % d if n >= 0 else -(abs(n) % d)
        return f"({text} % (({other} & ٧) + ١))", remainder


class ExactBounds(ProverCase):
    """The non-linear and bitwise terms against their exact range: random expressions over a ``ص٨`` or ``ط٨``
    parameter, each under ``@يضمن(lo ≤ النتيجة ≤ hi)`` with the true minimum and maximum over the whole domain
    (computed here).  Such a contract is never refuted — a refutation is replayed and would not stop — and the
    same contract tightened by one must never be called proved: ``ابدأ`` runs every input and it stops there."""

    def test_exact_bounds(self) -> None:
        assert self._tmp
        if not can_run():
            self.skipTest("البرامج مش بتشتغل هنا")
        rnd = random.Random(SEED * 104729)
        failures: list[str] = []
        stats = {"اتثبت": 0, "اتكسر": 0, "مش معروف": 0}
        tight_proved = tight_total = 0
        for index in range(FUZZ_EXACT):
            signed = rnd.random() < 0.5
            kind, lo_in, hi_in = ("ص٨", -128, 127) if signed else ("ط٨", 0, 255)
            lines: list[str] = []
            true_lines: set[int] = set()
            false_line = 0
            names: list[str] = []
            for k in range(5):
                text, value = ExactTerm(rnd).build()
                values = [value(a) for a in range(lo_in, hi_in + 1)]
                lo, hi = min(values), max(values)
                if any(not -2 ** 31 <= v < 2 ** 31 for v in values):
                    continue
                last = k == 4
                if last and hi > lo:
                    # الأخير غلط بواحد: لازم يوقّف، وما يتقالش «اتثبت».
                    bound = f"النتيجة ≥ {lo} و النتيجة ≤ {hi - 1}" if rnd.random() < 0.5 else f"النتيجة ≥ {lo + 1} و النتيجة ≤ {hi}"
                    false_line = len(lines) + 1
                else:
                    bound = f"النتيجة ≥ {lo} و النتيجة ≤ {hi}"
                    true_lines.add(len(lines) + 1)
                name = f"ح{index}_{k}"
                names.append(name)
                lines += [f"@يضمن({bound})", f"دالة {name}(أ: {kind}): ص٣٢ {{ {text} }}", ""]
            if not names:
                continue
            lines += ["دالة ابدأ() {"]
            for name in names:
                lines += [f"    حط أ_{name}: {kind} = {lo_in}", "    لف {", f"        _ = {name}(أ_{name})",
                          f"        لو أ_{name} == {hi_in} {{ اخرج }}", f"        أ_{name} += ١", "    }"]
            lines += ["}", ""]
            source = "\n".join(lines)
            entry = os.path.join(self._tmp.name, f"مضبوط_{index}.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            done, dumps, exe = self.build_with_prover(entry, self._tmp.name, f"ض{index}")
            if done.returncode != 0:
                failures.append(f"مضبوط_{index}: ما اتبناش:\n{source}\n{done.stderr.decode('utf-8', 'replace')[:300]}")
                continue
            verdicts: dict[int, str] = {}
            for line in done.stdout.decode("utf-8", "replace").split("\n"):
                m = re.match(r"^  .+?\.عين:(\d+):\d+: .*?: (اتثبت|اتكسر|مش معروف)", line)
                if m:
                    verdicts[int(m.group(1))] = m.group(2)
                    stats[m.group(2)] += 1
            for line in true_lines:
                tight_total += 1
                if verdicts.get(line) == "اتثبت":
                    tight_proved += 1
                if verdicts.get(line) == "اتكسر":
                    failures.append(f"مضبوط_{index}: العقد الصح في السطر {line} «اتكسر»:\n{source}")
            if false_line and verdicts.get(false_line) == "اتثبت":
                failures.append(f"مضبوط_{index}: العقد الغلط في السطر {false_line} «اتثبت»:\n{source}")
            run = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
            err = run.stderr.decode("utf-8", "replace")
            stopped = _TRAP_LINE.search(err) if run.returncode == 3 else None
            if false_line:
                if not stopped or int(stopped.group(1)) != false_line:
                    failures.append(f"مضبوط_{index}: المفروض يقف عند السطر {false_line} (كود {run.returncode}: {err[:200]})\n{source}")
            elif run.returncode != 0:
                failures.append(f"مضبوط_{index}: حدود بايثون والبرنامج مش زي بعض (كود {run.returncode}: {err[:200]})\n{source}")
            self.check_dumps_with_z3(dumps, f"مضبوط_{index}", failures)
        print(f"\n[حدود مضبوطة] برامج: {FUZZ_EXACT}، الأحكام: {stats}، الحدود الصح اللي اتثبتت: {tight_proved} من {tight_total}")
        self.assertEqual(failures, [], "\n".join(failures[:3]))


# ───────────────────────── أنواع عشوائية بثوابت ─────────────────────────

#: الثوابت: (النص بعين على «ده.أ» و«ده.ب»، ونفس الشرط ببايثون).
INVARIANTS = [
    ("ده.أ ≤ ده.ب", lambda a, b: a <= b),
    ("ده.أ ≥ ٠ و ده.ب ≥ ده.أ", lambda a, b: a >= 0 and b >= a),
    ("ده.أ ≥ ٠ و ده.أ ≤ ٥", lambda a, b: 0 <= a <= 5),
    ("ده.أ + ده.ب ≤ ٦", lambda a, b: a + b <= 6),
    ("ده.ب > ٠", lambda a, b: b > 0),
    ("ده.أ ≥ ٠ و ده.ب ≥ ٠ و ده.أ + ده.ب ≤ ٨", lambda a, b: a >= 0 and b >= 0 and a + b <= 8),
    ("ده.أ ≠ ده.ب أو ده.أ == ٠", lambda a, b: a != b or a == 0),
]

#: جمل بتغيّر الحقول («س»: ص٣٢ معامل الدالة): بعضها بيحفظ ثوابت وبعضها بيكسرها.
MUTATIONS = [
    "لو ده.أ < ده.ب {{ ده.أ += ١ }}",
    "لو ده.أ > ٠ {{ ده.أ -= ١ }}",
    "ده.ب = ده.ب + (س & ٣)",
    "ده.أ = س",
    "ده.ب = ده.أ",
    "ده.أ = ٠",
    "ده.ب -= ١",
    "لو ده.أ + ده.ب < ٦ {{ ده.ب += ١ }}",
    "لو س ≥ ٠ و س ≤ ٥ {{ ده.أ = س }}",
    "ده.أ = ده.ب - (س & ١)",
    "لو ده.ب > ١ {{ ده.ب -= ١ }}",
]

#: دوال القراية: (ضمان على «النتيجة»، الجسم).
GETTERS = [
    ("النتيجة ≥ ٠", "ده.ب - ده.أ"),
    ("النتيجة ≥ ٠", "ده.أ"),
    ("النتيجة ≤ ٥", "ده.أ"),
    ("النتيجة ≤ ٦", "ده.أ + ده.ب"),
    ("النتيجة > ٠", "ده.ب"),
    ("النتيجة ≤ ٨", "ده.أ + ده.ب"),
    ("النتيجة ≥ ده.أ", "ده.ب"),
    ("النتيجة ≠ ٠", "ده.ب * ٢ + ١"),
    ("النتيجة ≥ ٠", "ده.ب"),
    ("النتيجة == ده.أ أو النتيجة == ده.ب", "لو ده.أ > ده.ب {{ ده.أ }} والا {{ ده.ب }}"),
]

DOMAIN = list(range(-2, 7))


class RandomType:
    """One struct with an invariant, its methods, and a ``ابدأ`` that drives every object of the domain."""

    def __init__(self, rnd: random.Random, index: int) -> None:
        self.rnd = rnd
        self.name = f"ن{index}"
        self.inv_text, self.inv = rnd.choice(INVARIANTS)
        self.second = rnd.choice(INVARIANTS) if rnd.random() < 0.25 else None
        self.global_object = rnd.random() < 0.35
        self.holes = {h for h in ("برّه", "في_النص", "عام", "مرجع", "كلها") if rnd.random() < 0.25}
        if "عام" in self.holes or ("مرجع" in self.holes and rnd.random() < 0.6):
            self.global_object = True
        self.getters = rnd.sample(GETTERS, rnd.randint(1, 3))
        self.mutators = [rnd.sample(MUTATIONS, rnd.randint(1, 2)) for _ in range(rnd.randint(1, 3))]
        self.trait = rnd.random() < 0.4

    def holds(self, a: int, b: int) -> bool:
        return self.inv(a, b) and (self.second is None or self.second[1](a, b))

    def source(self) -> str:
        rnd = self.rnd
        n = self.name
        valid = [(a, b) for a in DOMAIN for b in DOMAIN if self.holds(a, b)]
        self.valid = valid
        lines: list[str] = []
        if self.trait:
            lines += [f"صفة بيتهز_{n} {{", "    دالة هز(&ده، س: ص٣٢)", "}", ""]
        lines.append(f"@ثابت_النوع({self.inv_text})")
        if self.second is not None:
            lines.append(f"@ثابت_النوع({self.second[0]})")
        lines += [f"نوع {n} {{", "    أ: ص٣٢", "    ب: ص٣٢", "}", ""]
        if "كلها" in self.holes:
            lines += [f"دالة خد_{n}(م: &{n}): ص٣٢ {{ م.ق٠() }}", ""]
        if self.global_object and valid:
            a, b = rnd.choice(valid)
            lines += [f"حط عام_{n}: {n} = {n} {{ أ: {a}، ب: {b} }}", ""]
            lines += [f"دالة المس_{n}(): ص٣٢ {{ عام_{n}.ق٠() }}", ""]
        if "مرجع" in self.holes:
            # اللي معاه مرجع لحقل بيكتب فيه — ولو القيمة عامة بينادي دالة من دوال النوع عليها والحقل لسه متلخبط.
            touch = f" ؛ _ = المس_{n}()" if self.global_object and valid else ""
            lines += [f"دالة اكتب_{n}(م: &ص٣٢، س: ص٣٢) {{ *م = س{touch} }}", ""]
        lines.append(f"طبّق على {n} {{")
        for k, (post, body) in enumerate(self.getters):
            lines.append(f"    @يضمن({post})")
            receiver = "ده" if rnd.random() < 0.2 else "&ثابت ده"
            lines.append(f"    دالة ق{to_arabic(k)}({receiver}): ص٣٢ {{ {body.format()} }}")
            lines.append("")
        for k, steps in enumerate(self.mutators):
            lines.append(f"    دالة غ{to_arabic(k)}(&ده، س: ص٣٢) {{")
            body = [step.format() for step in steps]
            # ثغرة «في النص»: نداء والحقول متلخبطة — على «ده» أو على العام اللي هو نفس القيمة.
            if "في_النص" in self.holes and rnd.random() < 0.7:
                at = rnd.randint(0, len(body))
                body[at:at] = ["خلي قديمة = ده.أ", "ده.أ = س", "خلي _ق = ده.ق٠()", "ده.أ = قديمة"]
            if "عام" in self.holes and self.global_object and valid and rnd.random() < 0.7:
                at = rnd.randint(0, len(body))
                body[at:at] = ["خلي قديمة٢ = ده.ب", "ده.ب = س", f"خلي _ع = المس_{n}()", "ده.ب = قديمة٢"]
            if "مرجع" in self.holes and rnd.random() < 0.7:
                at = rnd.randint(0, len(body))
                body[at:at] = ["خلي قديمة٣ = ده.أ", f"اكتب_{n}(&ده.أ، س)", "ده.أ = قديمة٣"]
            if "كلها" in self.holes and rnd.random() < 0.7:
                at = rnd.randint(0, len(body))
                if rnd.random() < 0.5:
                    body.insert(at, f"_ = خد_{n}(ده)")
                else:
                    # نسخة من «ده» والحقول متلخبطة: قيمة من النوع مكسورة ومحدش فحصها.
                    body[at:at] = ["خلي قديمة٤ = ده.ب", "ده.ب = س", "خلي نسخة = *ده", "ده.ب = قديمة٤", "_ = نسخة.ق٠()"]
            lines += [f"        {step}" for step in body]
            lines += ["    }", ""]
        lines += ["}", ""]
        if self.trait:
            step = rnd.choice(MUTATIONS).format()
            lines += [f"طبّق بيتهز_{n} على {n} {{", f"    دالة هز(&ده، س: ص٣٢) {{ {step} }}", "}", ""]
        return "\n".join(lines)

    def main(self) -> str:
        n = self.name
        calls: list[str] = []
        target = f"عام_{n}" if self.global_object and self.valid else "م"
        # ترتيب عشوائي: دالة القراية اللي بتتنادى قبل أي دالة بتغيّر هي اللي بتشوف الكتابة من برّه.
        for k in range(len(self.mutators)):
            calls.append(f"{target}.غ{to_arabic(k)}(س)")
        if self.trait:
            calls.append(f"{target}.هز(س)")
        for k in range(len(self.getters)):
            calls.append(f"_ = {target}.ق{to_arabic(k)}()")
            calls.append(f"_ = {target}.ق{to_arabic(k)}()")
        self.rnd.shuffle(calls)
        lo, hi = DOMAIN[0], DOMAIN[-1]
        out = ["دالة ابدأ() {"]
        if target == "م":
            out += [f"    حط أ: ص٣٢ = {lo}", "    لف {", f"        حط ب: ص٣٢ = {lo}", "        لف {",
                    f"            حط س: ص٣٢ = {lo}", "            لف {",
                    f"                لو {self.cond('أ', 'ب')} {{",
                    f"                    حط م = {n} {{ أ: أ، ب: ب }}"]
            if "برّه" in self.holes:
                out.append("                    م.أ = س")
            out += [f"                    {c}" for c in calls]
            out += ["                }", f"                لو س == {hi} {{ اخرج }}", "                س += ١", "            }",
                    f"            لو ب == {hi} {{ اخرج }}", "            ب += ١", "        }",
                    f"        لو أ == {hi} {{ اخرج }}", "        أ += ١", "    }"]
        else:
            out += [f"    حط س: ص٣٢ = {lo}", "    لف {"]
            if "برّه" in self.holes:
                out.append(f"        {target}.أ = س")
            out += [f"        {c}" for c in calls]
            out += [f"        لو س == {hi} {{ اخرج }}", "        س += ١", "    }"]
        out.append("}")
        return "\n".join(out) + "\n"

    def cond(self, a: str, b: str) -> str:
        text = self.inv_text
        if self.second is not None:
            text = f"({text}) و ({self.second[0]})"
        return text.replace("ده.أ", a).replace("ده.ب", b)


def to_arabic(number: int) -> str:
    return str(number).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


_VERDICT = re.compile(r"^  .+?\.عين:(\d+):\d+: («[^»]+») على «([^»]+)»: (اتثبت|اتكسر|مش معروف)")
_ASSUMED = re.compile(r"^  .+?\.عين:\d+:\d+: «@ثابت_النوع» لـ«[^»]+»: (مفروض|مش مفروض)")
_STOP_AFTER = re.compile(r"اتكسر بعد «([^»]+)»$")
_STOP_ON = re.compile(r"«(@[^»]+)» على «([^»]+)» اتكسر$")


class RandomTypes(ProverCase):
    """Random types with invariants, exhaustively driven: a proved contract never stops the program."""

    def test_random_types(self) -> None:
        assert self._tmp
        if not can_run():
            self.skipTest("البرامج مش بتشتغل هنا")
        rnd = random.Random(SEED * 104729)
        failures: list[str] = []
        stats = {"اتثبت": 0, "اتكسر": 0, "مش معروف": 0}
        assumed = {"مفروض": 0, "مش مفروض": 0}
        built = stopped_runs = vcs = 0
        for index in range(FUZZ_TYPES):
            program = RandomType(rnd, index)
            source = program.source() + "\n" + program.main()
            entry = os.path.join(self._tmp.name, f"نوع_{index}.عين")
            with open(entry, "w", encoding="utf-8") as handle:
                handle.write(source)
            done, dumps, exe = self.build_with_prover(entry, self._tmp.name, f"ن{index}")
            if done.returncode != 0:
                err = done.stderr.decode("utf-8", "replace")
                # القيمة العامة ممكن تبقى مكسورة بثابت تاني ما اتحسبش هنا — غير كده ده عيب في المولّد.
                failures.append(f"نوع_{index}: ما اتبناش:\n{err[:400]}\n{source}")
                continue
            built += 1
            out = done.stdout.decode("utf-8", "replace")
            verdicts: dict[tuple[int, str], str] = {}
            for line in out.split("\n"):
                m = _VERDICT.match(line)
                if m:
                    verdicts[(int(m.group(1)), m.group(3))] = m.group(4)
                    stats[m.group(4)] += 1
                m = _ASSUMED.match(line)
                if m:
                    assumed[m.group(1)] += 1
            run = subprocess.run([exe], capture_output=True, timeout=RUN_TIMEOUT)
            err = run.stderr.decode("utf-8", "replace").strip()
            stopped = _TRAP_LINE.search(err) if run.returncode == 3 else None
            if stopped:
                stopped_runs += 1
                line = int(stopped.group(1))
                after = _STOP_AFTER.search(err)
                on = _STOP_ON.search(err)
                names = [after.group(1)] if after else ([on.group(2)] if on else [program.name])
                # الاسم في التقرير متسوّي (الهمزات)؛ هنا الأسامي من غير همزات فهي هي.
                for name in names:
                    if verdicts.get((line, name)) == "اتثبت":
                        failures.append(f"نوع_{index}: «{name}» في السطر {line} «اتثبت» ووقّف البرنامج:\n{source}\n{err}\n{out}")
                if not any((line, name) in verdicts for name in names):
                    failures.append(f"نوع_{index}: الوقفة مالهاش سطر في التقرير: {err}\n{out}")
            elif run.returncode not in (0, 3):
                failures.append(f"نوع_{index}: التشغيل خرج بـ{run.returncode}: {err[:200]}\n{source}")
            checked, _ = self.check_dumps_with_z3(dumps, f"نوع_{index}", failures)
            vcs += checked
        print(f"\n[أنواع عشوائية] اتبنت: {built} من {FUZZ_TYPES}، وقفت: {stopped_runs}، الأحكام: {stats}، "
              f"الثابت: {assumed}، شروط بـz3: {vcs}")
        self.assertEqual(failures, [], "\n".join(failures[:3]))
        self.assertGreater(assumed["مفروض"], 0, "ولا نوع اتفرض ثابته: الحَكَم مش بيختبر الفرض")
        self.assertGreater(assumed["مش مفروض"], 0, "ولا نوع اتفتح: الحَكَم مش بيختبر الثغرات")


if __name__ == "__main__":
    unittest.main()
