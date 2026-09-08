"""Loading the عين-٠ library and the module tree it sits under (Part 4 §18).

The stage-0 library is ordinary عين-٠ source in ``مكتبة٠/`` beside ``ain0.py``,
or wherever the environment variable ``عين_مكتبة`` points.  :func:`load_prelude`
lexes and parses every ``**/*.عين`` file there and hands the modules to
:func:`ain.check.check`, which collects them **before** any user module and puts
the names of :data:`ain.types.PRELUDE_NAMES` into every module's universe scope.

:func:`load_modules` is the same walk for a user program: it starts at the entry
file and follows ``هات`` transitively, so the checker (and the tests) can be
handed the whole set in one list.  The driver owns discovery per
ARCHITECTURE §1; this function is the shared implementation of the *resolution
rule* it needs, and is deliberately dumb about everything else.
"""

from __future__ import annotations

import os

from . import ast
from . import diagnostics as diag
from .diagnostics import DiagnosticBag
from .lexer import lex
from .parser import parse
from .source import SourceMap

__all__ = [
    "LIBRARY_DIR_NAME",
    "LIBRARY_ENV_VAR",
    "SOURCE_EXTENSIONS",
    "library_root",
    "is_library_path",
    "load_prelude",
    "load_modules",
    "module_file",
]

#: The directory the shipped library lives in, beside ``ain0.py``.
LIBRARY_DIR_NAME = "مكتبة٠"

#: Part 4 §18: an override for the library location.
LIBRARY_ENV_VAR = "عين_مكتبة"

#: Both spellings of the source extension are accepted (Part 1).
SOURCE_EXTENSIONS = (".عين", ".ain")


def library_root() -> str:
    """Absolute path of the عين-٠ library directory."""
    override = os.environ.get(LIBRARY_ENV_VAR)
    if override:
        return os.path.abspath(override)
    here = os.path.dirname(os.path.abspath(__file__))          # …/bootstrap/ain
    return os.path.join(os.path.dirname(here), LIBRARY_DIR_NAME)


def is_library_path(path: str) -> bool:
    """Is ``path`` a file of the shipped library?  (``@مدمج`` is legal only there.)"""
    try:
        root = os.path.abspath(library_root())
        target = os.path.abspath(path)
    except OSError:  # pragma: no cover - defensive
        return False
    return os.path.normcase(target).startswith(os.path.normcase(root) + os.sep)


def _source_files(root: str) -> list[str]:
    """Every ``.عين``/``.ain`` file under ``root``, in a stable order."""
    found: list[str] = []
    for directory, subdirs, names in os.walk(root):
        subdirs.sort()
        for name in sorted(names):
            if name.endswith(SOURCE_EXTENSIONS):
                found.append(os.path.join(directory, name))
    return found


def _parse_one(path: str, module_path: str, source_map: SourceMap, diags: DiagnosticBag) -> ast.Module | None:
    """Read, lex and parse one file; ``None`` when it cannot even be read."""
    try:
        source = source_map.load(path, module_path)
    except (OSError, UnicodeDecodeError) as error:
        diags.error(f"مش قادر أقرا الملف {diag.quote(path)}: {error}", None, code="read-error")
        return None
    tokens = lex(source, diags)
    return parse(tokens, source, diags)


def load_prelude(source_map: SourceMap, diags: DiagnosticBag) -> list[ast.Module]:
    """Lex+parse every ``مكتبة٠/**/*.عين`` file and return its Modules.

    The library lives in ``مكتبة٠/`` beside ``ain0.py``, or wherever the
    environment variable ``عين_مكتبة`` points (Part 4 §18).
    """
    root = library_root()
    if not os.path.isdir(root):
        diags.error(
            f"مفيش مكتبة عين-٠ في {diag.quote(root)}",
            None,
            code="missing-library",
        )
        return []
    modules: list[ast.Module] = []
    for path in _source_files(root):
        module_path = SourceMap.module_path_for(root, path)
        parsed = _parse_one(path, module_path, source_map, diags)
        if parsed is not None:
            modules.append(parsed)
    return modules


def module_file(root: str, dotted: str) -> str | None:
    """``أ.ب`` -> ``root/أ/ب.عين`` or ``root/أ/ب/ب.عين`` (Part 4 §18), or ``None``."""
    parts = dotted.split(".")
    base = os.path.join(root, *parts)
    for extension in SOURCE_EXTENSIONS:
        candidate = base + extension
        if os.path.isfile(candidate):
            return candidate
    for extension in SOURCE_EXTENSIONS:
        candidate = os.path.join(base, parts[-1] + extension)
        if os.path.isfile(candidate):
            return candidate
    return None


def load_modules(
    entry_path: str,
    *,
    root: str = "",
    source_map: SourceMap | None = None,
    diags: DiagnosticBag | None = None,
    with_prelude: bool = True,
) -> tuple[list[ast.Module], SourceMap, DiagnosticBag]:
    """Parse ``entry_path`` and everything it reaches through ``هات``.

    ``root`` is the package root (default: the entry file's own directory,
    Part 4 §18).  The prelude is loaded first when ``with_prelude`` is true, so
    the returned list is in the order :func:`ain.check.check` wants: library
    modules, then user modules (the entry module first, then breadth-first over
    its ``هات``).  ``check`` finds the entry function by name, not by position.

    Unresolved paths are left to the checker, which reports them with a span;
    this function only stops looking.
    """
    smap = source_map if source_map is not None else SourceMap()
    bag = diags if diags is not None else DiagnosticBag()
    package_root = os.path.abspath(root or os.path.dirname(os.path.abspath(entry_path)))

    modules: list[ast.Module] = load_prelude(smap, bag) if with_prelude else []
    seen = {module.path for module in modules}

    entry_module_path = SourceMap.module_path_for(package_root, entry_path)
    user: list[ast.Module] = []
    queue: list[tuple[str, str]] = [(os.path.abspath(entry_path), entry_module_path)]
    while queue:
        path, dotted = queue.pop(0)
        if dotted in seen:
            continue
        seen.add(dotted)
        parsed = _parse_one(path, dotted, smap, bag)
        if parsed is None:
            continue
        user.append(parsed)
        for imported in parsed.imports:
            target = imported.dotted
            if target in seen:
                continue
            found = module_file(package_root, target)
            if found is not None:
                queue.append((found, target))
    return modules + user, smap, bag
