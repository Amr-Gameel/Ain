"""The عين-٠ command line: module discovery, the pipeline, and the dumps.

ARCHITECTURE §12::

    py -3.14 bootstrap/ain0.py ابني ملف.عين -o out.exe
    py -3.14 bootstrap/ain0.py شغّل ملف.عين [-- وسيطات البرنامج]
    py -3.14 bootstrap/ain0.py افحص ملف.عين

Exit codes: 0 on success, 1 on a compile error, 2 on a bad command line.  A
``شغّل`` forwards the compiled program's own exit code.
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

__all__ = ["Options", "main", "build", "run", "check_only", "compile_program"]

BUILD = "build"
RUN = "run"
CHECK = "check"

#: Verb spellings; the Arabic ones are the real names (ARCHITECTURE §12).
VERBS = {
    "ابني": BUILD,
    "build": BUILD,
    "شغّل": RUN,
    "شغل": RUN,
    "run": RUN,
    "افحص": CHECK,
    "check": CHECK,
}

USAGE = """\
الاستعمال:
  عين٠ ابني ملف.عين [-o out.exe]
  عين٠ شغّل ملف.عين [-- وسيطات البرنامج]
  عين٠ افحص ملف.عين

الخيارات: -o/--out، -I/--جذر، --dump-tokens، --dump-ast، --dump-ir،
          --dump-asm، --بدون_نظام، --no-prelude، --image-base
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
    verb = VERBS.get(items[0])
    if verb is None:
        raise Usage(f"أمر مش معروف: {items[0]}")
    opts.verb = verb
    index = 1
    while index < len(items):
        item = items[index]
        if item == "--":
            opts.args = items[index + 1 :]
            break
        if item in ("-o", "--out"):
            index += 1
            if index >= len(items):
                raise Usage("-o محتاج مسار")
            opts.out = items[index]
        elif item in ("-I", "--جذر", "--root"):
            index += 1
            if index >= len(items):
                raise Usage("-I محتاج مجلد")
            opts.root = items[index]
        elif item == "--dump-tokens":
            opts.dump_tokens = True
        elif item == "--dump-ast":
            opts.dump_ast = True
        elif item == "--dump-ir":
            opts.dump_ir = True
        elif item == "--dump-asm":
            opts.dump_asm = True
        elif item in ("--بدون_نظام", "--freestanding"):
            opts.freestanding = True
        elif item == "--no-prelude":
            opts.no_prelude = True
        elif item == "--image-base":
            index += 1
            if index >= len(items):
                raise Usage("--image-base محتاج رقم")
            opts.image_base = int(items[index], 0)
        elif item.startswith("-") and item != "-":
            raise Usage(f"خيار مش معروف: {item}")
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
    root = os.path.abspath(
        opts.root or os.path.dirname(os.path.abspath(opts.entry))
    )
    if opts.dump_tokens:
        # tokens are per file; dump the entry file only, which is what the flag
        # is for (ARCHITECTURE §12: "one token per line")
        try:
            source = source_map.load(opts.entry, SourceMap.module_path_for(root, opts.entry))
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
    entry_module = SourceMap.module_path_for(root, opts.entry)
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
        print(f"{problem}\n\n{USAGE}", file=sys.stderr)
        return 2
    except ValueError as problem:
        print(f"{problem}\n\n{USAGE}", file=sys.stderr)
        return 2
    if opts.verb == CHECK:
        return check_only(opts)
    if opts.verb == RUN:
        return run(opts)
    return build(opts)
