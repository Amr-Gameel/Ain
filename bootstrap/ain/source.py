"""Source files, source positions and the file registry for the عين-٠ compiler.

Everything downstream (lexer, parser, checker, codegen, driver) refers to a
position in the program as a :class:`Span`: a *half-open* range of **character**
offsets into one :class:`SourceFile`'s ``text``.

Offset unit
-----------
Offsets are indices into the Python ``str`` held by :attr:`SourceFile.text`,
i.e. **Unicode code points**, not UTF-8 bytes.  This is the only unit the
stage-0 compiler ever uses: the lexer scans a ``str``, so ``text[span.start:
span.end]`` is always the exact source snippet a token or node came from, with
no encoding round trip.  (The specification's "logical order" is simply the
order of that string; the compiler never looks at glyph positions -- Part 1
§5.1.)

Line and column
---------------
Lines and columns are **1-based**, and a column counts characters, not display
cells and not bytes.  A line ends at ``\\n``; a preceding ``\\r`` belongs to the
line (:meth:`SourceFile.line_text` strips it).

Byte offsets
------------
:meth:`SourceFile.byte_offset` converts a character offset to a UTF-8 byte
offset for the rare consumer that needs one (editor protocols).  Nothing in the
compiler uses it.

Typical use::

    smap = SourceMap()
    src = smap.load("أهلا.عين")           # or smap.add(path, text)
    span = Span(src.file_id, 0, 5)
    print(smap.location(span))            # ('أهلا.عين', 1, 1)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Iterator

__all__ = [
    "Span",
    "SourceFile",
    "SourceMap",
    "BOM",
    "compute_line_starts",
]

#: Byte-order mark / zero-width no-break space.  Part 2 §1: an initial BOM is
#: skipped.  :meth:`SourceMap.load` strips it so that offset 0 is the first real
#: character; the lexer should still tolerate one defensively.
BOM = "﻿"


def compute_line_starts(text: str) -> tuple[int, ...]:
    """Character offsets at which each line of ``text`` starts (line 1 first)."""
    starts = [0]
    index = text.find("\n")
    while index >= 0:
        starts.append(index + 1)
        index = text.find("\n", index + 1)
    return tuple(starts)


# --------------------------------------------------------------------------- #
# Span                                                                         #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, order=True)
class Span:
    """A half-open range ``[start, end)`` of character offsets in one file.

    ``file_id`` indexes into a :class:`SourceMap`.  An empty span
    (``start == end``) is legal and points *between* two characters; the
    renderer draws a single caret there.

    Spans are frozen, hashable and comparable, so they can be dict keys and can
    be sorted (diagnostics are emitted in source order).
    """

    file_id: int
    start: int
    end: int

    def __post_init__(self) -> None:
        if self.start > self.end:
            raise ValueError(f"span start {self.start} is after end {self.end}")

    # -- construction ------------------------------------------------------ #

    @staticmethod
    def point(file_id: int, offset: int) -> Span:
        """An empty span at ``offset`` (used for "expected X here" errors)."""
        return Span(file_id, offset, offset)

    def to(self, other: Span) -> Span:
        """The span covering ``self`` and ``other`` (both must be in one file).

        This is how the parser builds a node's span: ``first.span.to(last.span)``.
        """
        if self.file_id != other.file_id:
            raise ValueError("cannot join spans from different files")
        return Span(self.file_id, min(self.start, other.start), max(self.end, other.end))

    def at_start(self) -> Span:
        """An empty span at this span's start."""
        return Span(self.file_id, self.start, self.start)

    def at_end(self) -> Span:
        """An empty span just past this span's last character."""
        return Span(self.file_id, self.end, self.end)

    def slice(self, count: int) -> Span:
        """The first ``count`` characters of this span (clamped)."""
        return Span(self.file_id, self.start, min(self.end, self.start + max(count, 0)))

    # -- queries ----------------------------------------------------------- #

    @property
    def length(self) -> int:
        return self.end - self.start

    def __len__(self) -> int:
        return self.end - self.start

    def contains(self, offset: int) -> bool:
        return self.start <= offset < self.end

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Span(#{self.file_id}, {self.start}..{self.end})"


def join_spans(spans: list[Span] | tuple[Span, ...]) -> Span:
    """Cover every span in ``spans`` (which must be non-empty and one file)."""
    it = iter(spans)
    try:
        result = next(it)
    except StopIteration:  # pragma: no cover - caller error
        raise ValueError("join_spans() needs at least one span") from None
    for span in it:
        result = result.to(span)
    return result


__all__.append("join_spans")


# --------------------------------------------------------------------------- #
# SourceFile                                                                   #
# --------------------------------------------------------------------------- #


@dataclass
class SourceFile:
    """One ``.عين`` source file, kept in memory for the whole compilation.

    ``path``        the path as the user wrote it (used verbatim in diagnostics).
    ``text``        the decoded contents, BOM already stripped.
    ``file_id``     index in the owning :class:`SourceMap` (0 when standalone).
    ``module_path`` the dotted module path (Part 4 §18), e.g. ``"نظام.ملفات"``;
                    filled in by the driver, empty for a standalone file.
    ``line_starts`` character offset of the start of each line, computed once.
    ``display``     the name written into images (trap messages), relative to the
                    file's root -- empty means ``path`` (ق-٣٢).
    """

    path: str
    text: str
    file_id: int = 0
    module_path: str = ""
    display: str = ""
    line_starts: tuple[int, ...] = field(default=(), repr=False)

    def __post_init__(self) -> None:
        if not self.line_starts:
            self.line_starts = compute_line_starts(self.text)

    # -- offsets ----------------------------------------------------------- #

    @property
    def line_count(self) -> int:
        return len(self.line_starts)

    def line_index(self, offset: int) -> int:
        """0-based index of the line containing ``offset`` (binary search)."""
        offset = max(0, min(offset, len(self.text)))
        low, high = 0, len(self.line_starts) - 1
        while low < high:
            mid = (low + high + 1) // 2
            if self.line_starts[mid] <= offset:
                low = mid
            else:
                high = mid - 1
        return low

    def line_col(self, offset: int) -> tuple[int, int]:
        """``(line, column)``, both 1-based; the column counts characters."""
        index = self.line_index(offset)
        offset = max(0, min(offset, len(self.text)))
        return index + 1, offset - self.line_starts[index] + 1

    def offset_of(self, line: int, column: int = 1) -> int:
        """Inverse of :meth:`line_col` (1-based line and column)."""
        if not 1 <= line <= self.line_count:
            raise ValueError(f"{self.path}: line {line} is out of range")
        return self.line_starts[line - 1] + (column - 1)

    def line_range(self, line: int) -> tuple[int, int]:
        """``(start, end)`` character offsets of a 1-based line, ``\\n`` excluded."""
        start = self.line_starts[line - 1]
        end = self.line_starts[line] - 1 if line < self.line_count else len(self.text)
        if end > start and self.text[end - 1] == "\r":
            end -= 1
        return start, end

    def line_text(self, line: int) -> str:
        """The text of a 1-based line without its terminator."""
        start, end = self.line_range(line)
        return self.text[start:end]

    def text_of(self, span: Span) -> str:
        """The exact source snippet a span covers."""
        return self.text[span.start : span.end]

    def span_of_line(self, line: int) -> Span:
        start, end = self.line_range(line)
        return Span(self.file_id, start, end)

    def whole_span(self) -> Span:
        return Span(self.file_id, 0, len(self.text))

    def byte_offset(self, offset: int) -> int:
        """UTF-8 byte offset of a character offset (for editor protocols only)."""
        return len(self.text[:offset].encode("utf-8"))

    def __len__(self) -> int:
        return len(self.text)


# --------------------------------------------------------------------------- #
# SourceMap                                                                    #
# --------------------------------------------------------------------------- #


class SourceMap:
    """Registry mapping ``file_id`` -> :class:`SourceFile`.

    The driver owns exactly one instance and hands it to every stage; a
    :class:`Span` is meaningless without it.  Ids are assigned in registration
    order starting at 0 and never reused.
    """

    def __init__(self) -> None:
        self._files: list[SourceFile] = []
        self._by_path: dict[str, SourceFile] = {}

    # -- registration ------------------------------------------------------ #

    def add(self, path: str, text: str, module_path: str = "") -> SourceFile:
        """Register in-memory source text and return its :class:`SourceFile`.

        A leading BOM is stripped so offset 0 is the first real character.
        Registering the same ``path`` twice returns the existing file only when
        the text is identical; otherwise it is a fresh id (used by tests).
        """
        if text.startswith(BOM):
            text = text[1:]
        existing = self._by_path.get(path)
        if existing is not None and existing.text == text:
            return existing
        src = SourceFile(path=path, text=text, file_id=len(self._files), module_path=module_path)
        self._files.append(src)
        self._by_path[path] = src
        return src

    def load(self, path: str, module_path: str = "", encoding: str = "utf-8") -> SourceFile:
        """Read a file from disk (UTF-8, BOM stripped) and register it.

        Invalid UTF-8 raises :class:`UnicodeDecodeError`; the driver turns that
        into a diagnostic (Part 2 §1).
        """
        with open(path, "rb") as handle:
            raw = handle.read()
        text = raw.decode(encoding)
        if not module_path:
            module_path = ""
        return self.add(path, text, module_path)

    # -- lookup ------------------------------------------------------------ #

    def file(self, file_id: int) -> SourceFile:
        return self._files[file_id]

    def __getitem__(self, file_id: int) -> SourceFile:
        return self._files[file_id]

    def __len__(self) -> int:
        return len(self._files)

    def __iter__(self) -> Iterator[SourceFile]:
        return iter(self._files)

    @property
    def files(self) -> tuple[SourceFile, ...]:
        return tuple(self._files)

    def by_path(self, path: str) -> SourceFile | None:
        return self._by_path.get(path)

    def by_module(self, module_path: str) -> SourceFile | None:
        for src in self._files:
            if src.module_path == module_path:
                return src
        return None

    # -- span helpers ------------------------------------------------------ #

    def file_of(self, span: Span) -> SourceFile:
        return self._files[span.file_id]

    def text_of(self, span: Span) -> str:
        return self._files[span.file_id].text_of(span)

    def line_col(self, span: Span) -> tuple[int, int]:
        return self._files[span.file_id].line_col(span.start)

    def location(self, span: Span) -> tuple[str, int, int]:
        """``(path, line, column)`` of a span's start -- the diagnostic header."""
        src = self._files[span.file_id]
        line, column = src.line_col(span.start)
        return src.path, line, column

    def format_trap_location(self, span: Span | None) -> str:
        """``display:line:col`` -- the location written into an image (ق-٣٢)."""
        if span is None:
            return "<مفيش موضع>"
        src = self._files[span.file_id]
        line, column = src.line_col(span.start)
        return f"{src.display or src.path}:{line}:{column}"

    @staticmethod
    def display_for(path: str, root: str, prefix: str = "") -> str:
        """``prefix/`` plus ``path`` relative to ``root`` with ``/``; the bare file name
        when it is not under ``root`` (ق-٣٢, ``عرض_نسبي`` in stage 1 letter for letter)."""
        rest = os.path.basename(path)
        if root:
            full, base = os.path.abspath(path), os.path.abspath(root)
            if full.startswith(base.rstrip("/\\") + os.sep):
                rest = full[len(base.rstrip("/\\")) + 1:]
        rest = rest.replace("\\", "/")
        return f"{prefix}/{rest}" if prefix else rest

    def format_location(self, span: Span | None) -> str:
        """``path:line:col`` (or ``"<مفيش موضع>"`` for ``None``)."""
        if span is None:
            return "<مفيش موضع>"
        path, line, column = self.location(span)
        return f"{path}:{line}:{column}"

    # -- convenience for the driver ---------------------------------------- #

    @staticmethod
    def module_path_for(root: str, path: str) -> str:
        """Module path of ``path`` relative to package root ``root`` (Part 4 §18).

        ``نظام/ملفات.عين`` under root ``.`` becomes ``نظام.ملفات``.  Both the
        ``.عين`` and the ``.ain`` extension are accepted (Part 1).
        """
        rel = os.path.relpath(os.path.abspath(path), os.path.abspath(root))
        stem, ext = os.path.splitext(rel)
        if ext not in (".عين", ".ain"):
            stem = rel
        parts = [p for p in stem.replace("\\", "/").split("/") if p not in ("", ".")]
        return ".".join(parts)
