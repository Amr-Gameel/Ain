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
from .tokens import normalize_identifier

__all__ = [
    "LIBRARY_DIR_NAME",
    "LIBRARY_ENV_VAR",
    "PACKAGE_FILE",
    "SOURCE_EXTENSIONS",
    "library_root",
    "package_root",
    "is_library_path",
    "load_prelude",
    "load_modules",
    "module_file",
    "module_path_for",
]

#: The directory the shipped library lives in, beside ``ain0.py``.
LIBRARY_DIR_NAME = "مكتبة٠"

#: Part 4 §18: the package manifest.  The package root is the nearest ancestor
#: directory of the root file that holds one.
PACKAGE_FILE = "عين.حزمة"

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


def package_root(entry_path: str) -> str:
    """The package root of ``entry_path`` (Part 4 §18).

    The nearest ancestor directory of the root file that contains a
    ``عين.حزمة`` manifest; when there is none, the root file's own directory.
    That is what lets a program in ``مترجم/اختبارات/`` say ``هات رموز`` and
    reach ``مترجم/رموز.عين``.
    """
    own = os.path.dirname(os.path.abspath(entry_path))
    current = own
    while True:
        if os.path.isfile(os.path.join(current, PACKAGE_FILE)):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return own
        current = parent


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


def _parse_one(path: str, module_path: str, source_map: SourceMap, diags: DiagnosticBag,
               display: str = "") -> ast.Module | None:
    """Read, lex and parse one file; ``None`` when it cannot even be read."""
    try:
        source = source_map.load(path, module_path)
    except (OSError, UnicodeDecodeError) as error:
        diags.error(f"مش قادر أقرا الملف {diag.quote(path)}: {error}", None, code="read-error")
        return None
    source.display = display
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
        module_path = module_path_for(root, path)
        parsed = _parse_one(path, module_path, source_map, diags,
                            SourceMap.display_for(path, root, "مكتبة"))
        if parsed is not None:
            modules.append(parsed)
    return modules


def module_path_for(root: str, path: str) -> str:
    """The module path of ``path`` with every segment **folded** (Part 2 §2.1).

    A module path is a run of identifiers, and ``هات أدوات`` reaches the checker
    already folded to ``ادوات``; a module whose file is spelled ``أدوات.عين``
    must therefore register under the same folded key or nothing can import it.
    """
    dotted = SourceMap.module_path_for(root, path)
    return ".".join(normalize_identifier(part) for part in dotted.split("."))


def _folded_child(directory: str, segment: str, want_dir: bool) -> str | None:
    """The entry of ``directory`` whose **folded** name is ``segment``.

    A module path segment is an identifier, so ``هات أدوات`` arrives folded to
    ``ادوات`` (Part 2 §2.1) while the file on disk is still spelled ``أدوات.عين``.
    Comparing raw names would make such a module unreachable, so the exact match
    is tried first and this scan is the fallback.
    """
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return None
    for name in names:
        path = os.path.join(directory, name)
        if want_dir:
            if os.path.isdir(path) and normalize_identifier(name) == segment:
                return path
            continue
        stem, extension = os.path.splitext(name)
        if (
            extension in SOURCE_EXTENSIONS
            and os.path.isfile(path)
            and normalize_identifier(stem) == segment
        ):
            return path
    return None


def _folded_module_file(root: str, parts: list[str]) -> str | None:
    """``module_file`` again, matching every segment by its folded key."""
    directory = root
    for segment in parts[:-1]:
        found = _folded_child(directory, segment, want_dir=True)
        if found is None:
            return None
        directory = found
    last = parts[-1]
    found = _folded_child(directory, last, want_dir=False)
    if found is not None:
        return found
    sub = _folded_child(directory, last, want_dir=True)     # أ/ب/ب.عين
    if sub is not None:
        return _folded_child(sub, last, want_dir=False)
    return None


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
    return _folded_module_file(root, parts)


def load_modules(
    entry_path: str,
    *,
    root: str = "",
    source_map: SourceMap | None = None,
    diags: DiagnosticBag | None = None,
    with_prelude: bool = True,
) -> tuple[list[ast.Module], SourceMap, DiagnosticBag]:
    """Parse ``entry_path`` and everything it reaches through ``هات``.

    ``root`` is the package root (default: :func:`package_root` of the entry
    file, Part 4 §18).  The prelude is loaded first when ``with_prelude`` is true, so
    the returned list is in the order :func:`ain.check.check` wants: library
    modules, then user modules (the entry module first, then breadth-first over
    its ``هات``).  ``check`` finds the entry function by name, not by position.

    Unresolved paths are left to the checker, which reports them with a span;
    this function only stops looking.
    """
    smap = source_map if source_map is not None else SourceMap()
    bag = diags if diags is not None else DiagnosticBag()
    root_dir = os.path.abspath(root) if root else package_root(entry_path)

    modules: list[ast.Module] = load_prelude(smap, bag) if with_prelude else []
    seen = {module.path for module in modules}

    entry_module_path = module_path_for(root_dir, entry_path)
    user: list[ast.Module] = []
    queue: list[tuple[str, str]] = [(os.path.abspath(entry_path), entry_module_path)]
    while queue:
        path, dotted = queue.pop(0)
        if dotted in seen:
            continue
        seen.add(dotted)
        parsed = _parse_one(path, dotted, smap, bag, SourceMap.display_for(path, root_dir))
        if parsed is None:
            continue
        user.append(parsed)
        for imported in parsed.imports:
            target = imported.dotted
            if target in seen:
                continue
            found = module_file(root_dir, target)
            if found is not None:
                queue.append((found, target))
    return modules + user, smap, bag
