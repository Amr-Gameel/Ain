"""The عين-٠ command line: module discovery, the pipeline, and the dumps.

ARCHITECTURE §12::

    py -3.14 bootstrap/ain0.py ابني ملف.عين --ناتج out.exe
    py -3.14 bootstrap/ain0.py شغّل ملف.عين [-- وسيطات البرنامج]
    py -3.14 bootstrap/ain0.py افحص ملف.عين
    py -3.14 bootstrap/ain0.py مساعدة

Exit codes: 0 on success (an explicit help request included), 1 on a compile
error, 2 on a bad command line.  A ``شغّل`` forwards the compiled program's own
exit code.

Naming of verbs and options (docs/سياسة-اللغة.md §3, Part 1 §6)
---------------------------------------------------------------
Every verb and every option has an Egyptian Arabic *primary* name; the older
English spellings stay accepted as hidden aliases so scripts already written
keep working, but only the Arabic names are printed by ``مساعدة``.

Word separator inside a flag name: ``_``, never ``-``.  Three reasons:

* Part 1 §6 makes ``_`` *the* word separator of the language ("Words are
  separated by ``_``"), and ``--بدون_نظام`` already shipped that way;
* ``-`` is the option lead-in itself, so ``--من-غير-مكتبة`` gives a reader four
  dashes with two different jobs, and in an RTL run the interior ones sit at the
  visual end of the run, far from the ``--`` that started it;
* ``_`` joins the words into one visual token in a bidi terminal, which is what
  a flag *is*.

A hyphen is still **accepted** everywhere a ``_`` is written (:func:`_fold`
rewrites it), because refusing over a separator would be the same hostility
Part 1 §5.5 rejects for hamza -- and that is also what keeps ``--dump-ast``
working.  Flag and verb spellings are folded with
:func:`ain.tokens.normalize_identifier`, exactly like identifiers, so
``--اساس_الصوره`` and ``--أساس_الصورة`` are the same flag and ``شغل`` is ``شغّل``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from . import ast
from . import codegen
from . import diagnostics as diag
from . import prelude
from .check import check
from .diagnostics import CompileError, DiagnosticBag
from .lexer import lex
from .program import Program
from .source import SourceMap
from .tokens import normalize_identifier

__all__ = [
    "Options",
    "main",
    "build",
    "run",
    "check_only",
    "compile_program",
    "help_text",
]

BUILD = "build"
RUN = "run"
CHECK = "check"
HELP = "help"

#: The tool's own name as it is spoken and as the help screen prints it.
TOOL_NAME = "عين٠"


def _fold(word: str) -> str:
    """The lookup key of a verb or an option spelling.

    The identifier fold of Part 2 §2.1 (hamza carriers, ``ى``, tashkeel, tatweel,
    Arabic-Indic digits) plus one command-line-only rule: ``-`` inside a name is
    the same as ``_``, so ``--اطبع-الشجرة`` and ``--اطبع_الشجرة`` are one flag and
    the old ``--dump-ast`` still resolves.  The leading dashes fold with the rest;
    they are part of the key, so ``-ناتج`` stays an error.
    """
    return normalize_identifier(word).replace("-", "_")


# --------------------------------------------------------------------------- #
# The verb and option tables                                                   #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Verb:
    """One command word: its Egyptian name, its hidden aliases, its one line."""

    kind: str
    primary: str
    aliases: tuple[str, ...] = ()
    help: str = ""

    @property
    def names(self) -> tuple[str, ...]:
        return (self.primary, *self.aliases)


#: The command words.  Arabic first: it is the real name (ARCHITECTURE §12).
VERB_TABLE: tuple[Verb, ...] = (
    Verb(BUILD, "ابني", ("build",), "يترجم الملف ويكتب البرنامج على القرص"),
    Verb(RUN, "شغّل", ("run",), "يترجمه في مكان مؤقت ويشغّله على طول"),
    Verb(CHECK, "افحص", ("check",), "يفحص بس، من غير ما يكتب برنامج"),
    Verb(HELP, "مساعدة", ("ساعدني", "help"), "يوريك الشاشة دي"),
)

#: Backwards-compatible flat mapping ``spelling -> kind``.
VERBS = {name: verb.kind for verb in VERB_TABLE for name in verb.names}

_VERB_BY_KEY = {_fold(name): verb for verb in VERB_TABLE for name in verb.names}


@dataclass(frozen=True)
class Option:
    """One command-line option.

    ``dest``     the :class:`Options` attribute it sets (``"help"`` is the one
                 option that sets no attribute -- it switches the verb).
    ``primary``  the Egyptian name, the only long one the help screen prints.
    ``short``    the one-letter Egyptian form, printed next to the primary.
    ``aliases``  hidden spellings: the old English names, and the Egyptian
                 variants that read well but are not the canonical one.
    ``takes``    the Egyptian word for the argument it eats, ``""`` for a switch.
    """

    dest: str
    primary: str
    short: str = ""
    aliases: tuple[str, ...] = ()
    takes: str = ""
    help: str = ""

    @property
    def names(self) -> tuple[str, ...]:
        short = (self.short,) if self.short else ()
        return (self.primary, *short, *self.aliases)


#: Every option, in the order the help screen lists them.
#:
#: Word choices worth their ink:
#:   * «ناتج» not «مخرج» -- in Cairo a «مخرج» is a film director or a fire exit;
#:     «الناتج» is what an Egyptian calls the thing that came out of the work.
#:     «--لـ» is kept as an alias because «ابني أهلا.عين لـ أهلا.exe» is exactly
#:     how the sentence is spoken.
#:   * «اطبع_…» -- Part 1 §6 wants imperatives, and «اطبع» is what you say to a
#:     machine you want output from; «افرغ»/«ارمي» (a literal "dump") would read
#:     as throwing the data away.
#:   * «من_غير_…» not «بدون_…» -- «بدون» is the MSA word; a Cairene says «من غير».
#:     «--بدون_نظام» shipped already, so it stays as an alias forever.
OPTION_TABLE: tuple[Option, ...] = (
    Option(
        "out",
        "--ناتج",
        "-ن",
        # «--لـ» folds to «--ل» (the tatweel goes, Part 2 §2.1 step 2), so both
        # spellings resolve from the one entry.
        ("--الناتج", "--لـ", "-o", "--out"),
        "مسار",
        "مكان البرنامج اللي هيتكتب (الافتراضي: نفس اسم الملف بامتداد ‎.exe‎)",
    ),
    Option(
        "root",
        "--جذر",
        "-ج",
        ("--الجذر", "-I", "--root"),
        "مجلد",
        "جذر الوحدات اللي «هات» بتدوّر جواه (الافتراضي: أقرب مجلد فيه «عين.حزمة»، "
        "والا مجلد الملف نفسه)",
    ),
    Option(
        "dump_tokens",
        "--اطبع_الرموز",
        "",
        ("--اطبع_الوحدات", "--dump-tokens"),
        "",
        "يطبع رموز الملف، رمز في كل سطر، وبس",
    ),
    Option(
        "dump_ast",
        "--اطبع_الشجرة",
        "",
        ("--dump-ast",),
        "",
        "يطبع شجرة البرنامج بعد التحليل، وبس",
    ),
    Option(
        "dump_ir",
        "--اطبع_الوسيط",
        "",
        ("--dump-ir",),
        "",
        "يطبع التمثيل الوسيط: الدوال والعمومي والنصوص والفخاخ",
    ),
    Option(
        "dump_asm",
        "--اطبع_المجمع",
        "",
        ("--اطبع_الأسمبلي", "--dump-asm"),
        "",
        "يطبع كود الآلة مفكوك، قسم قسم",
    ),
    Option(
        "no_prelude",
        "--من_غير_مكتبة",
        "",
        ("--بدون_مكتبة", "--no-prelude"),
        "",
        "ما يحمّلش مكتبة عين-٠، الملف بس",
    ),
    Option(
        "freestanding",
        "--من_غير_نظام",
        "",
        ("--بدون_نظام", "--freestanding"),
        "",
        "ترجمة من غير نظام تشغيل تحتك (freestanding)، للنواة والسواقات",
    ),
    Option(
        "image_base",
        "--أساس_الصورة",
        "",
        ("--image-base",),
        "رقم",
        "عنوان أساس صورة الـPE، مثلا 0x140000000",
    ),
    Option(
        "help",
        "--مساعدة",
        "-م",
        ("--ساعدني", "--help", "-h"),
        "",
        "يوريك الشاشة دي ويخرج",
    ),
)

_OPTION_BY_KEY = {_fold(name): option for option in OPTION_TABLE for name in option.names}

#: Folded keys of every help *flag*, so ``ain0.py --مساعدة`` works with no verb.
_HELP_KEYS = frozenset(
    _fold(name)
    for option in OPTION_TABLE
    if option.dest == "help"
    for name in option.names
)


# --------------------------------------------------------------------------- #
# The help screen and the short usage line                                     #
# --------------------------------------------------------------------------- #


def _verb_lines() -> List[str]:
    width = max(len(verb.primary) for verb in VERB_TABLE)
    return [f"  {verb.primary.ljust(width)}    {verb.help}" for verb in VERB_TABLE]


def _option_lines() -> List[str]:
    """Two lines per option: the names, then the sentence.

    Deliberately not a padded two-column table: in a bidi terminal the padding
    between an Arabic flag name and an Arabic description lands wherever the
    terminal's bidi pass decides, and the column stops being a column.
    """
    lines: List[str] = []
    for option in OPTION_TABLE:
        head = option.primary
        if option.takes:
            head += f" <{option.takes}>"
        if option.short:
            head += f"، {option.short}"
        lines.append(f"  {head}")
        lines.append(f"      {option.help}")
    return lines


def help_text() -> str:
    """The full Egyptian help screen (``مساعدة`` / ``--مساعدة``)."""
    lines = [
        f"{TOOL_NAME} — مترجم المرحلة صفر للغة عين.",
        "بياخد ملف ‎.عين‎ ويطلّعه برنامج arm64 لويندوز، من غير أي أدوات تانية.",
        "",
        "الاستعمال:",
        f"  {TOOL_NAME} <أمر> <ملف.عين> [خيارات] [-- وسيطات البرنامج]",
        "",
        "الأوامر:",
        *_verb_lines(),
        "",
        "الخيارات:",
        *_option_lines(),
        "",
        "أمثلة:",
        f"  {TOOL_NAME} ابني أهلا.عين --ناتج أهلا.exe",
        "      يترجم أهلا.عين ويكتب أهلا.exe جنبه",
        f"  {TOOL_NAME} شغّل أهلا.عين -- سلام يا دنيا",
        "      يترجمه ويشغّله، واللي بعد «--» بيروح للبرنامج نفسه («نظام.وسيطات»)",
        f"  {TOOL_NAME} افحص أهلا.عين --اطبع_الشجرة",
        "      يفحص من غير ما يكتب حاجة، ويوريك الشجرة",
        "",
        "ملاحظات:",
        "  • الكلمات جوه اسم الخيار بتتوصل بـ«_»، والشرطة «-» مقبولة برضه.",
        "  • الأسماء الإنجليزية القديمة لسه شغالة كمرادفات، بس العربي هو الأصل.",
        "  • بيتنادى دلوقتي كده: ‎py -3.14 bootstrap/ain0.py‎",
        "",
        "أكواد الخروج: ٠ تمام، ١ فيه غلط في الكود، ٢ سطر الأوامر مش مظبوط.",
    ]
    return "\n".join(lines)


#: The short reminder printed under a usage error; the long screen is ``مساعدة``.
USAGE = f"""\
الاستعمال:
  {TOOL_NAME} ابني ملف.عين [--ناتج برنامج.exe]
  {TOOL_NAME} شغّل ملف.عين [-- وسيطات البرنامج]
  {TOOL_NAME} افحص ملف.عين

اكتب «{TOOL_NAME} مساعدة» تشوف كل الأوامر والخيارات.
"""


@dataclass
class Options:
    """Everything the command line can say."""

    verb: str = BUILD
    entry: str = ""
    out: str = ""
    root: str = ""
    dump_tokens: bool = False
    dump_ast: bool = False
    dump_ir: bool = False
    dump_asm: bool = False
    freestanding: bool = False
    no_prelude: bool = False
    image_base: int = 0
    args: List[str] = field(default_factory=list)

    @property
    def any_dump(self) -> bool:
        return self.dump_tokens or self.dump_ast or self.dump_ir or self.dump_asm


class Usage(Exception):
    """A bad command line (exit code 2)."""


# --------------------------------------------------------------------------- #
# Argument parsing                                                             #
# --------------------------------------------------------------------------- #


def parse_args(argv: Sequence[str]) -> Options:
    opts = Options()
    items = list(argv)
    if not items:
        raise Usage("مفيش أمر")
    head = _fold(items[0])
    if head in _HELP_KEYS:
        opts.verb = HELP
        return opts
    verb = _VERB_BY_KEY.get(head)
    if verb is None:
        raise Usage(f"أمر مش معروف: {diag.quote(items[0])}")
    opts.verb = verb.kind
    if verb.kind == HELP:
        return opts
    index = 1
    while index < len(items):
        item = items[index]
        if item == "--":
            opts.args = items[index + 1 :]
            break
        if item.startswith("-") and item != "-":
            option = _OPTION_BY_KEY.get(_fold(item))
            if option is None:
                raise Usage(f"خيار مش معروف: {diag.quote(item)}")
            if option.dest == "help":
                opts.verb = HELP
                return opts
            if not option.takes:
                setattr(opts, option.dest, True)
            else:
                index += 1
                if index >= len(items):
                    raise Usage(f"{diag.quote(option.primary)} عايز {option.takes}")
                value = items[index]
                if option.dest == "image_base":
                    try:
                        opts.image_base = int(value, 0)
                    except ValueError:
                        raise Usage(
                            f"{diag.quote(option.primary)} عايز رقم، "
                            f"و{diag.quote(value)} مش رقم"
                        ) from None
                else:
                    setattr(opts, option.dest, value)
        elif not opts.entry:
            opts.entry = item
        else:
            opts.args.append(item)
        index += 1
    if not opts.entry:
        raise Usage("مفيش ملف")
    return opts


# --------------------------------------------------------------------------- #
# The pipeline                                                                 #
# --------------------------------------------------------------------------- #


@dataclass
class Compilation:
    """What one front-end run produced."""

    modules: List[ast.Module]
    source_map: SourceMap
    diags: DiagnosticBag
    program: Optional[Program] = None


def front_end(opts: Options, out=None) -> Compilation:
    """Discover, lex, parse and check; honours ``--dump-tokens``/``--dump-ast``."""
    stream = out if out is not None else sys.stdout
    source_map = SourceMap()
    diags = DiagnosticBag()
    # Part 4 §18: the package root is the nearest ancestor of the entry file
    # holding a «عين.حزمة», and only failing that the entry file's own
    # directory.  ``-I`` overrides the search.
    root = (
        os.path.abspath(opts.root)
        if opts.root
        else prelude.package_root(opts.entry)
    )
    if opts.dump_tokens:
        # tokens are per file; dump the entry file only, which is what the flag
        # is for (ARCHITECTURE §12: "one token per line")
        try:
            source = source_map.load(opts.entry, prelude.module_path_for(root, opts.entry))
        except (OSError, UnicodeDecodeError) as error:
            diags.error(
                f"مش قادر أقرا الملف {diag.quote(opts.entry)}: {error}", None, code="read-error"
            )
            return Compilation([], source_map, diags)
        for token in lex(source, diags):
            line, column = source.line_col(token.span.start)
            print(
                f"{token.kind.name}\t{token.text!r}\t{token.value!r}\t"
                f"{source.path}:{line}:{column}",
                file=stream,
            )
        return Compilation([], source_map, diags)

    modules, source_map, diags = prelude.load_modules(
        opts.entry,
        root=root,
        source_map=source_map,
        diags=diags,
        with_prelude=not opts.no_prelude,
    )
    if opts.dump_ast:
        for module in modules:
            print(ast.dump(module), file=stream)
        return Compilation(modules, source_map, diags)
    if diags.has_errors:
        return Compilation(modules, source_map, diags)
    entry_module = prelude.module_path_for(root, opts.entry)
    try:
        program = check(
            modules,
            diags,
            source_map=source_map,
            freestanding=opts.freestanding,
            root=entry_module,
        )
    except CompileError as error:
        diags.add(error.diagnostic)
        return Compilation(modules, source_map, diags)
    return Compilation(modules, source_map, diags, program)


def compile_program(opts: Options, out=None) -> tuple[Compilation, bytes]:
    """Front end plus code generation; returns the image (empty on failure)."""
    stream = out if out is not None else sys.stdout
    result = front_end(opts, out=stream)
    if result.program is None or result.diags.has_errors:
        return result, b""
    if opts.dump_ir:
        print(dump_ir(result.program), file=stream)
        if not opts.dump_asm and opts.verb == CHECK:
            return result, b""
    parts = codegen.emit_image_parts(result.program, result.diags)
    if result.diags.has_errors:
        return result, b""
    if opts.dump_asm:
        print(dump_asm(parts), file=stream)
        if opts.verb == CHECK:
            return result, b""
    kwargs = {}
    if opts.image_base:
        kwargs["image_base"] = opts.image_base
    from .backend.arm64.asm import apply_fixup
    from .backend import pe

    try:
        image = pe.link_pe(
            machine="arm64",
            sections=parts.sections,
            symbols=parts.symbols,
            imports=parts.imports,
            entry_symbol=parts.entry_symbol,
            fixups=parts.fixups,
            apply_fixup=apply_fixup,
            **kwargs,
        )
    except pe.LinkError as problem:
        # ARCHITECTURE §1: a stage records the problem; a link failure is an
        # internal one, but it still reaches the reader as a diagnostic.
        result.diags.add(diag.link_failed(str(problem)))
        return result, b""
    return result, image


# --------------------------------------------------------------------------- #
# Dumps                                                                        #
# --------------------------------------------------------------------------- #


def dump_ir(program: Program) -> str:
    lines: List[str] = []
    lines.append("; دوال")
    for fn in program.functions:
        mark = " @مدمج" if fn.is_builtin else ""
        lines.append(f"  {fn.symbol}: {fn.sig.key()}{mark}")
        for slot in fn.locals:
            kind = "معامل" if slot.is_param else ("مؤقت" if slot.is_temp else "محلي")
            lines.append(f"      {kind} {slot.index} {slot.name}: {slot.ty.key()}")
    lines.append("; عمومي")
    for var in program.globals:
        lines.append(f"  {var.symbol}: {var.ty.key()} في {var.section}")
    lines.append("; بره")
    for extern in program.externs:
        lines.append(f"  {extern.symbol} = {extern.dll}!{extern.link_name}")
    lines.append("; نصوص")
    for entry in program.strings:
        lines.append(f"  {entry.string_id}: {entry.symbol} = {entry.data!r}")
    lines.append("; فخاخ")
    for site in program.traps.sites:
        lines.append(f"  {site.trap_id}: {site.kind.name}")
    if program.entry is not None:
        lines.append(f"; المدخل {program.entry.symbol} ({program.entry_kind.name})")
    return "\n".join(lines)


def _decoder():
    """``tests/arm64_decoder.py`` -- the independent oracle used for listings."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tests = os.path.join(here, "tests")
    if tests not in sys.path:
        sys.path.insert(0, tests)
    try:
        import arm64_decoder  # type: ignore
    except Exception:  # pragma: no cover - the dump degrades to hex
        return None
    return arm64_decoder


def dump_asm(parts: "codegen.ImageParts") -> str:
    decoder = _decoder()
    lines: List[str] = []
    by_section: dict[int, list[tuple[int, str]]] = {}
    for symbol, (index, offset) in parts.symbols.items():
        by_section.setdefault(index, []).append((offset, symbol))
    fixups_at: dict[tuple[int, int], list[str]] = {}
    for fixup in parts.fixups:
        fixups_at.setdefault((fixup.section_index, fixup.offset), []).append(
            f"{fixup.kind} {fixup.symbol}{'+%d' % fixup.addend if fixup.addend else ''}"
        )
    for index, section in enumerate(parts.sections):
        lines.append(f"=== {section.name} ({len(section.data)} بايت) ===")
        labels = dict(by_section.get(index, []))
        data = bytes(section.data)
        if section.name == ".text" and decoder is not None:
            for offset in range(0, len(data) - 3, 4):
                for name in sorted(n for o, n in by_section.get(index, []) if o == offset):
                    lines.append(f"{name}:")
                word = int.from_bytes(data[offset : offset + 4], "little")
                try:
                    text = decoder.disasm(word)
                except Exception:  # pragma: no cover - unknown encoding
                    text = f".word {word:#010x}"
                note = fixups_at.get((index, offset))
                suffix = f"    ; {', '.join(note)}" if note else ""
                lines.append(f"  {offset:#08x}  {word:08x}  {text}{suffix}")
        else:
            for offset in range(0, len(data), 16):
                for name in sorted(n for o, n in by_section.get(index, []) if offset <= o < offset + 16):
                    lines.append(f"{name}:")
                chunk = data[offset : offset + 16]
                lines.append(f"  {offset:#08x}  {chunk.hex(' ')}")
        del labels
    lines.append(f"=== المدخل: {parts.entry_symbol} ===")
    for dll, functions in parts.imports.items():
        lines.append(f"=== {dll}: {', '.join(functions)} ===")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Verbs                                                                        #
# --------------------------------------------------------------------------- #


def _report(result: Compilation, err=None) -> int:
    stream = err if err is not None else sys.stderr
    if len(result.diags):
        text = result.diags.render_all(result.source_map)
        if text:
            print(text, file=stream)
    return 1 if result.diags.has_errors else 0


def check_only(opts: Options, out=None, err=None) -> int:
    if opts.dump_ir or opts.dump_asm:
        result, _ = compile_program(opts, out=out)
    else:
        result = front_end(opts, out=out)
    return _report(result, err)


def build(opts: Options, out=None, err=None) -> int:
    result, image = compile_program(opts, out=out)
    status = _report(result, err)
    if status:
        return status
    if not image:
        return 0 if opts.any_dump else 1
    path = opts.out or os.path.splitext(os.path.abspath(opts.entry))[0] + ".exe"
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(image)
    return 0


def run(opts: Options, out=None, err=None) -> int:
    with tempfile.TemporaryDirectory(prefix="ain0-") as directory:
        stem = os.path.splitext(os.path.basename(opts.entry))[0]
        exe = os.path.join(directory, f"{stem}.exe")
        sub = Options(**{**opts.__dict__, "out": exe, "verb": BUILD})
        status = build(sub, out=out, err=err)
        if status:
            return status
        if opts.any_dump:
            return 0
        completed = subprocess.run([exe, *opts.args])
        return completed.returncode


def main(argv: List[str]) -> int:
    try:
        opts = parse_args(argv)
    except Usage as problem:
        # A usage error is not a help request: it goes to stderr and exits 2.
        print(f"{problem}\n\n{USAGE}", file=sys.stderr)
        return 2
    except ValueError as problem:  # pragma: no cover - defensive
        print(f"{problem}\n\n{USAGE}", file=sys.stderr)
        return 2
    if opts.verb == HELP:
        # An asked-for help screen is the answer, not an error: stdout, exit 0.
        print(help_text())
        return 0
    if opts.verb == CHECK:
        return check_only(opts)
    if opts.verb == RUN:
        return run(opts)
    return build(opts)
