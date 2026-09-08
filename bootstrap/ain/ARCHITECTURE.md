# عين-٠ — stage-0 compiler architecture

**Audience:** the engineers implementing the lexer, the parser, the checker, the
code generator and the driver **in parallel**. This document is the contract
between them. The shared data model (`source.py`, `diagnostics.py`, `tokens.py`,
`ast.py`, `types.py`, `program.py`) is already written and is the only thing any
two stages may share; everything else in this file is a promise about behaviour.

**Rule of thumb:** if two stages need to agree on something and it is not in this
document or in a docstring of the shared model, it is not agreed. Say so on the
thread rather than inventing it.

Specification references are to `docs/spec/0N-*.md`, which is **the authority**.
Every question that was open while the specification was being revised has been
ruled on and written back into the relevant chapter; §14 is the index of those
rulings, so a reader can go from "why is it like this?" to the paragraph that
says so.

---

## 1. Pipeline

```
                 ┌──────────────┐
   .عين files →  │  driver      │  ain0.py / ain/driver.py
                 │  (module     │  discovers modules from هات, owns SourceMap,
                 │   discovery) │  DiagnosticBag, CLI flags
                 └──────┬───────┘
                        │ SourceFile
                 ┌──────▼───────┐
                 │  lexer       │  ain/lexer.py
                 └──────┬───────┘
                        │ list[Token]                     --dump-tokens
                 ┌──────▼───────┐
                 │  parser      │  ain/parser.py
                 └──────┬───────┘
                        │ ast.Module (one per file)       --dump-ast
                 ┌──────▼───────┐
                 │  checker     │  ain/check.py
                 │  = resolve   │  two passes over all modules, local
                 │  + typecheck │  inference, monomorphization, const folding
                 │  + monomorph │
                 └──────┬───────┘
                        │ program.Program                 --dump-ir
                 ┌──────▼───────┐
                 │  codegen     │  ain/codegen.py  (arm64 stack machine)
                 │   arm64      │  over ain/backend/arm64/{encoder,asm}.py
                 └──────┬───────┘
                        │ sections + symbols + imports + fixups   --dump-asm
                 ┌──────▼───────┐
                 │  PE writer   │  ain/backend/pe.py  (already written)
                 └──────┬───────┘
                        │ bytes
                     out.exe
```

Every stage takes a `DiagnosticBag` and **records** problems rather than raising,
so one run reports many errors. A stage raises `CompileError` only when it cannot
produce a well-formed result; the driver renders the carried diagnostic and exits
non-zero. The driver stops the pipeline after any stage that left errors in the
bag.

---

## 2. Modules and public signatures

| File | Owner | Public API |
|---|---|---|
| `ain/source.py` | shared ✔ | `Span`, `SourceFile`, `SourceMap` |
| `ain/diagnostics.py` | shared ✔ | `Diagnostic`, `DiagnosticBag`, `CompileError`, `render`, the message set |
| `ain/tokens.py` | shared ✔ | `TokenKind`, `Token`, `KEYWORDS`, `normalize_identifier`, `keyword_lookup`, the character tables |
| `ain/ast.py` | shared ✔ | the node classes, `walk`, `children`, `dump` |
| `ain/types.py` | shared ✔ | the semantic types, `layout`, `type_key`, `mangle`, `unify` |
| `ain/program.py` | shared ✔ | `Program`, `FnInstance`, `GlobalVar`, `ExternFn`, `StringTable`, `TrapTable` |
| `ain/lexer.py` | **A** | `lex`, `lex_fragment` |
| `ain/parser.py` | **B** | `parse`, `parse_expr_fragment` |
| `ain/check.py` | **C** | `check` (may split internally into `resolve.py`, `consteval.py`, `mono.py`) |
| `ain/codegen.py` | **D** | `generate`, `emit_image_parts` |
| `ain/prelude.py` | **C** | `load_prelude` |
| `ain/driver.py`, `ain0.py` | **E** | `main`, `build`, `run` |

```python
# ain/lexer.py ------------------------------------------------------------
def lex(source: SourceFile, diags: DiagnosticBag) -> list[Token]: ...

def lex_fragment(text: str, origin: Span, diags: DiagnosticBag) -> list[Token]:
    """Lex an interpolation hole. `origin` is the hole's span in the real file;
    every produced token's span points into that file, not into `text`."""

# ain/parser.py -----------------------------------------------------------
def parse(tokens: list[Token], source: SourceFile, diags: DiagnosticBag) -> ast.Module: ...
def parse_expr_fragment(tokens: list[Token], diags: DiagnosticBag) -> ast.Expr: ...

# ain/check.py ------------------------------------------------------------
def check(modules: list[ast.Module],
          diags: DiagnosticBag,
          *,
          source_map: SourceMap,
          entry: str = "ابدأ",
          freestanding: bool = False) -> Program: ...

# ain/prelude.py ----------------------------------------------------------
def load_prelude(source_map: SourceMap, diags: DiagnosticBag) -> list[ast.Module]:
    """Lex+parse every مكتبة٠/**/*.عين file and return its Modules.

    The library lives in `مكتبة٠/` beside `ain0.py`, or wherever the
    environment variable `عين_مكتبة` points (Part 4 §18)."""

# ain/codegen.py ----------------------------------------------------------
def generate(program: Program, diags: DiagnosticBag) -> bytes:
    """The finished PE image."""

def emit_image_parts(program: Program, diags: DiagnosticBag) -> ImageParts:
    """(sections, symbols, imports, fixups, entry_symbol) — what `generate`
    hands to `pe.link_pe`. Exposed so tests can inspect an image without
    linking it, and so --dump-asm can print a listing."""

# ain/driver.py -----------------------------------------------------------
def main(argv: list[str]) -> int: ...
def build(root: str, entry_path: str, out_path: str, opts: Options) -> int: ...
```

`emit_image_parts` returns a small dataclass that codegen defines:

```python
@dataclass
class ImageParts:
    sections: list[pe.Section]          # .text, .rdata, .data (in that order)
    symbols: dict[str, tuple[int, int]] # name -> (section index, offset)
    imports: dict[str, list[str]]       # from Program.imports()
    fixups: list[asm.Fixup]             # section_index already set
    entry_symbol: str
    listing: str = ""                   # for --dump-asm
```

---

## 3. Stage contracts

### 3.1 Lexer

Implements Part 2 in full. Input one `SourceFile`, output a token list.

**Guarantees**

1. The list ends with exactly one `EOF` token whose span is empty at
   `len(text)`.
2. Spans are non-decreasing and inside the file. `text[span.start:span.end]` is
   exactly the token's source, prefix included (`سي"`, `ب'`, and both words of
   `WHILE` / `UNSAFE`).
3. `Token.text` is the **original spelling**; `Token.value` is the decoded value
   (`IDENT.value` is the folded key, so no stage re-normalizes).
4. Whitespace, comments (`//`, `///`, `//!`, nested `/* */`) and a leading `#!`
   line produce no tokens. There is no doc-comment token in stage 0; `///` text
   is dropped.
5. `NEWLINE` appears **only** where a statement may end (Part 2 §8). Never two in
   a row; a run of blank or comment-only lines yields at most one. At most one
   `NEWLINE` immediately before `EOF`. The rule is three clauses and the tables
   are two of them:
   * **rule 1 is a bracket _stack_ you keep yourself** — inside an unclosed `(`
     or `[` a newline is plain whitespace, and a `{` opened inside one *restores*
     statement mode until its matching `}`, so a multi-line closure, `شوف`, `لو`
     or `على مسؤوليتي` block written inside an argument list still terminates its
     statements. One stack, pushed on every opening bracket, popped on every
     closing one; "are we in statement mode?" is "is the innermost open bracket
     a `{`, or is the stack empty?";
   * **rule 2** is `tokens.CONTINUES_LINE` on the last token of the line;
   * **rule 3** is `tokens.CONTINUES_PREVIOUS_LINE` on the first token of the
     next non-blank, non-comment line — exactly `.`, `والا`, `يبقى`, `)`, `]`,
     `}`, and deliberately *not* `..`/`..=`.
6. `طول ما` becomes one `WHILE` token and `على مسؤوليتي` one `UNSAFE` token when
   the two words are adjacent on one line (Part 2 §7). `طول` and `على` alone stay
   `IDENT`; a bare `مسؤوليتي` is `reserved_word` (Part 2 §2.2).
7. `ISTRING.value` is `list[str | InterpHole]` in source order. The lexer does
   **not** parse the holes; it records `expr_source`, `format_spec` and a span
   **into the original file**. Depth counting over `( [ {`, skipping nested
   literals whole (Part 2 §4.1).
8. Errors are recorded and the lexer keeps going: it emits a best-guess token
   (an `IDENT` for a reserved word, an `INT` of value 0 for a broken number) so
   the parser still sees a plausible stream.

**Uses from the shared model:** `PUNCTUATION_BY_LENGTH` (maximal munch),
`keyword_lookup(normalize_identifier(raw))`, `is_id_raw` / `is_valid_identifier`,
`WHITESPACE`, `REJECTED_EVERYWHERE`, `REJECTED_OUTSIDE_LITERALS`,
`digit_script`, `SIMPLE_ESCAPES`, `RESERVED_NON_KEYWORDS`, `is_reserved`.

### 3.2 Parser

Recursive descent with a Pratt loop for expressions (Part 3 §7). Input a token
list, output one `ast.Module`.

**Guarantees**

1. Always returns a `Module`, even after errors: on a parse error it records a
   diagnostic and resynchronizes to the next `NEWLINE`/`؛` at the current bracket
   depth, or to the next `}`. A construct it could not parse is simply absent
   from the tree — **there are no error nodes**.
2. Every node's `span` covers all of its source text, attributes and leading
   keyword included.
3. Every `name: str` is the folded key. `name_span` points at the identifier
   token, so a diagnostic can print the original spelling with
   `source_map.text_of(node.name_span)`.
4. No name resolution, no types, no constant folding. `ty` and `resolved` are
   left `None` everywhere.
5. The provisional nodes are produced exactly as documented in `ast.py`:
   `base [ … ]` is always an `Index`; a bare unqualified identifier pattern is
   always a `BindingPat`.
6. `والا رجّع …` / `والا اخرج …` / `والا كمّل` are desugared into
   `OrElse(rhs=Block([Return|Break|Continue]))` (Part 3 §4). `لو فيه س` is
   expanded to `BindCond([س], Ident(س), implicit_rebind=True)`.
7. `لحد ما` is **not** desugared here — it stays an `Until` node so diagnostics
   can name it. The checker or codegen lowers it to `طول ما مش`.
8. Interpolation holes are parsed with `parse_expr_fragment` over
   `lex_fragment(hole.expr_source, hole.span, diags)`, giving `InterpPart.expr`.
9. Constructs that parse but are outside عين-٠ (`صفة`, `أي`, `اتحاد`, `ياخد`,
   tuples, `خام"…"`, `"""…"""`, named/default arguments, generic bounds,
   `@مضغوط`, `@تصدير`) are parsed where the grammar allows it and reported with
   `diagnostics.stage1_feature` / `not_in_subset`, so the message is precise
   instead of "unexpected token". `سي"…"` and **`ب"…"` are in the subset**
   (Part 6 §2.1) and produce `CStringLit` / `ByteStringLit` nodes.

**Context flags** (Part 3 §7): `nostruct` for conditions and `شوف` scrutinees;
the loop-label stack for `اخرج`/`كمّل`; the type-or-expression routine inside
`[ … ]`.

**The two passes of Part 3 §7.1** are realized in the checker, not here: parsing
needs no names (the one ambiguity, `اسم[…]`, is deferred to the checker by
design), so `parse` is a single pass over the tokens and `check` collects every
module's declarations before it looks at any body. The observable property is
the one the specification asks for — declarations in any order, cycles between
types and functions legal.

### 3.3 Checker

`check(modules, diags, source_map=…)` does resolution, type checking, constant
folding and monomorphization, and returns a `Program`.

**Order of work**

1. **Collect.** Walk every module's `decls` and build the module symbol tables:
   types, functions, constants, globals, extern items. Report duplicates. No
   bodies are looked at. The prelude modules are collected first and their public
   names are injected into every module's universe scope (Part 4 §18).
2. **Resolve imports.** `هات`, `هات … باسم`, `هات من … { … }`. Unresolved module
   paths are reported here.
3. **Lay out types.** Resolve every field and variant type expression, then run
   `types.compute_struct_layout` / `compute_union_layout`. Recursive types are
   legal through pointers: create the `StructType`/`UnionType` shell, register
   it, then lay out; `laid_out` guards a premature `layout()` call.
4. **Fold constants.** `ثابت`, global initializers, array lengths, tag values,
   `@حجم`/`@محاذاة`/`@إزاحة`. Cycles are an error (Part 4 §14).
5. **Check bodies, starting from the roots.** The root is `ابدأ` — or, in a
   `--بدون_نظام` build, the one `@تصدير @اسم("_start")` function that replaces
   it (Part 6 §3: that is the only `@تصدير` عين-٠ accepts). Checking a body
   discovers calls; each call to a concrete function queues that function, each
   call to a generic function queues an *instantiation* (§5). Work until the
   queue is empty. **Nothing uninstantiated is emitted** — a generic function
   nobody calls produces no code, and neither does an unreachable non-generic
   one.
6. **Emit the `Program`.**

**Guarantees** — the invariants listed on `program.Program`, plus:

* every reachable `Expr.ty` is set, contains no `TypeVar` and no untyped literal
  type (`types.is_untyped(t)` is false everywhere);
* every `Ident`, `Field`, `Call`, `StructLit`, `VariantPat`, `BindingPat` and
  `Intrinsic` has `resolved` set;
* every node that must trap at run time carries a `TrapSite` in `resolved`
  (§7); a node with `resolved is None` is emitted unchecked;
* every `InterpolatedString.lowered` is a `list[FormatOp]`;
* every `Index` that was really a generic instantiation has been replaced by a
  `GenericInstance` in the tree the `Program` carries.

**Type inference** is local and bidirectional, one forward pass per body
(Part 4 §1.4). No inference crosses a function boundary. An expression is checked
against an *expected type* when there is one (`خلي س: ت = …`, an argument, a
`رجّع`), and otherwise infers bottom-up; untyped literals adopt the expected type
and default to `ص٦٤`/`ع٦٤`.

**`لكل` is resolved here, structurally** (Part 4 §10, Part 6 §2.10), in this
order, and lowered to a `While` before the code generator sees it:

| `لكل ع في …` over | Lowering |
|---|---|
| a range `أ..ب` / `أ..=ب` | index loop over the unified bound type |
| `[ن]ت`, `[]ت`, `[]ثابت ت` | pointer + length; `&ع` binds the address instead of a copy |
| `قايمة[ت]` or `&قايمة[ت]` | rewritten to `لكل … في ق.شريحة()` and then the slice row (Part 4 §10 *Decision*); tried **before** the `بعده` row |
| `قاموس[م، ق]`, and only with the pair form `لكل (م، ق) في …` | a scan of the table, binding key and value directly — **no tuple type is created**, and the pair form over anything else is `pair_binding_needs_map` |
| any struct value with a method `بعده(&ده): ت؟` | `حط لف_ = تعبير؛ طول ما فيه ع = لف_.بعده() { … }` — this is what makes `نص.حروف()` and `نص.سطور()` loop without a `لفّاف` trait |
| anything else | `no_iterator` |

The `ع، ي` form adds a `مقاس` counter in every one of those cases (value first,
index second).

### 3.4 Code generator

`generate(program, diags) -> bytes`. Consumes **only** the `Program` — it never
looks at a `SourceMap`, a module, or a declaration that is not reachable from
`Program`. The single exception is `TrapSite.message_string_id`, which the
checker has already interned.

A naive stack machine per Part 6 §5: every expression leaves its value in `x0`
(`d0` for `ع٦٤`, `x0:x1` for a two-word value), every local has a fixed frame
slot, temporaries live in frame slots, there is no register allocation.

**Sections**

| Section | Contents | Characteristics |
|---|---|---|
| `.text` | the entry stub, every `FnInstance`, `__ain_trap`, the `@مدمج` bodies (`ذاكرة.انسخ/املا/قارن/صفّر`, `رياضيات.جذر`) | `pe.TEXT` |
| `.rdata` | the string table, float constants, the trap message table, immutable globals | `pe.RDATA` |
| `.data` | mutable globals | `pe.DATA` |

`.idata` and `.reloc` are synthesised by the linker and are never in this list.

`.idata` is synthesised by `pe.link` from `Program.imports()`; never build it by
hand. Each imported function is reached through the linker-defined
`__imp_<link name>` symbol with `adrp x16, __imp_F` / `ldr x16, [x16, :lo12:F]`
/ `blr x16` — that is `Assembler.adrp_sym` plus
`Assembler.ldr_lo12_sym(..., size=8)`.

**Images are relocatable (Part 6 §5.1).** Windows 11 arm64 refuses to load an
image that is not, so `pe.py` clears `RELOCS_STRIPPED` and sets `DYNAMIC_BASE`;
`--image-base` is a preference, never a promise. Two consequences for codegen:

* **every address in code is PC-relative** — `bl`, `b.cond`, `adrp`+`add`,
  `adrp`+`ldr :lo12:`. That is already the whole of the lowering table, so no
  instruction ever needs a base relocation;
* **an absolute 64-bit pointer in data does.** A `.rdata`/`.data` word holding
  the address of something in the image — the pointer half of a global `نص`
  or `ب"…"` constant (`ConstStr`), a `ConstFnPtr`, an entry of the trap message
  table — is left **zero** by the code generator and recorded as a relocation.
  Prefer `Assembler.emit_abs64_sym(symbol, addend=0)` (alias `emit_u64_sym`),
  which emits the eight zero bytes and the fixup together and enforces 8-byte
  alignment; appending `pe.Fixup(section_index=…, offset=…, kind=pe.DIR64,
  symbol="…", addend=0)` by hand to the `fixups` list handed to `pe.link_pe`
  remains supported and equivalent. `pe.link` resolves `DIR64`
  itself (`apply_fixup` is never called for it), stores `ImageBase + RVA`, and
  synthesises the `.reloc` section and data directory 5. Never bake an absolute
  address any other way.

**Symbols** are the mangled Arabic names (`types.mangle`). They are dictionary
keys inside `pe.link` and never appear in the image, so they need no ASCII form —
except an `@تصدير` name, which goes through `types.ascii_symbol`.

One `asm.Assembler` per section; `Assembler.fixups` and
`Assembler.symbols_defined` feed `pe.link_pe(..., apply_fixup=asm.apply_fixup)`
after each offset is biased by that section's index.

---

## 4. How attributes flow

The parser attaches `ast.Attribute` nodes to declarations, fields, `خلي`/`حط`
statements and blocks, and never interprets them. The checker interprets them
once and writes the result into the semantic model; **codegen never reads an
`Attribute`**.

| Attribute | Consumed by the checker into |
|---|---|
| `@تخطيط(سي\|عين\|شفاف)` | `types.LayoutAttrs.layout`. On a **tagged union** the difference between "not written" and `سي` is real: unwritten → the smallest fitting tag (`ط٨`), `سي` → a C-visible `ط٣٢` (Part 4 §16, "Decision (stage 0)") |
| `@محاذاة(ن)` | `LayoutAttrs.align`, `FieldInfo.align_override`, `LocalSlot.align_override`, `GlobalVar` alignment |
| `@تمثيل(ط٨)` | `LayoutAttrs.repr_int` (tag width) |
| `@اسم("WriteFile")` | `ExternFn.link_name`, `FnInstance.export_name` |
| `@آمن` | `ExternFn.is_safe` |
| `@مش_بترجع` | `FnInstance.no_return` / `ExternFn.no_return`; the call site's type becomes `types.NEVER` |
| `@نداء(سي\|عين)` | `types.FnType.convention` (they are the same in year one) |
| `@بدون_فحص` | a boolean the checker carries while walking; where it is on, no `TrapSite` is allocated (§7) |
| `@مدمج` | `FnDecl` with no body whose code the generator supplies (§9.2). Accepted **only** inside the shipped library; anywhere else, `builtin_body_not_allowed` |

Everything else is stage 1: the checker reports `stage1_feature` and ignores it —
`@اشتق`, `@ضمّن`, `@اختبار`, `@محلي_للخيط`, `@قسم`, `@نداء(مقاطعة)`,
`@نداء(نواة)`, `@بدون_مقدمة`, `@تجميع`, `@حاجز`, and, per Part 6 §3,
**`@مضغوط` and `@تصدير`**. `LayoutAttrs.packed`, `FnInstance.is_export`,
`GlobalVar.is_export` and `.section` stay in the model because stage 1 needs
them, and because `@تصدير` has exactly one عين-٠ use: the
`@تصدير @اسم("_start")` entry of a `--بدون_نظام` build, where it only names the
image's entry symbol (no export directory is emitted).

**Intrinsics** (`@اسم(…)` in expression position) are checked and lowered
individually. The عين-٠ set, in the revised Part 2 §9.5 spelling:

```
@حجم  @محاذاة  @إزاحة        compile-time constants; first argument is a type
@فسّر(ت، س)                   bitcast, same size
@ضيّق(ت، س)                   checked narrowing, traps
@مش_مهيأ                      no store at all
@فخ()                         trap; diverging type
@جمع_بفيض @طرح_بفيض @ضرب_بفيض  فيض[ت] — {قيمة، فاض} (there are no tuples)
@اقرا_متقلب  @اكتب_متقلب       volatile load/store, unsafe
@هاش(س)                       the compiler's hash, for قاموس keys
@عدّ_أصفار_البداية @عدّ_أصفار_النهاية @عدّ_الواحدات        clz, ctz, popcount
@لف_شمال @لف_يمين @اقلب_بايتات @ضرب_عالي                  ror, rev, smulh/umulh
```

The first argument of `@حجم`, `@محاذاة`, `@إزاحة`, `@فسّر` and `@ضيّق` is a **type**
written as an expression; the checker reinterprets it exactly as it reinterprets
`Index` (Part 2 §9.5, Part 3 §7.3).

---

## 5. Generics and monomorphization

Monomorphization only, one native copy per instantiation, deduplicated by mangled
name (Part 4 §8). عين-٠ has **no bounds**: a generic body is re-checked per
instantiation and errors point at the instantiation site (Part 6 §2.4).

**Where substitution happens.** Only in the checker, and only at the moment an
instantiation is created:

```python
def instantiate(decl: ast.FnDecl, targs: tuple[Type, ...]) -> FnInstance:
    symbol = types.mangle(decl_module, decl.name, targs)
    if symbol in self.instances:            # the deduplication table
        return self.instances[symbol]
    subst = {p.name: a for p, a in zip(decl.generics, targs)}
    inst = FnInstance(symbol=symbol, ..., type_args=targs, sig=substituted_sig)
    self.instances[symbol] = inst           # register BEFORE checking: recursion
    inst.body = copy.deepcopy(decl.body)    # a private copy, see below
    self.queue.append((inst, subst))
    return inst
```

* **The body is deep-copied per instantiation.** Two instantiations of one
  generic must annotate the same nodes with different types, so they cannot
  share a subtree. `copy.deepcopy(decl.body)` before checking is the whole
  mechanism — cheap enough for stage 0, and it is why annotating the AST in
  place is sound.
* **Register before checking**, so a recursive generic terminates.
* **Argument inference** is `types.unify` over the outermost structure of the
  declared parameter types against the inferred argument types, left to right
  (Part 4 §8). Explicit instantiation (`أكبر[ص٦٤](أ، ب)`, `قايمة[نص].جديد(مخ)` —
  every constructor in the library is `جديد`, Part 1 §6) skips inference. An
  untyped literal argument binds a type variable to its default (`ص٦٤`/`ع٦٤`)
  and still matches a variable another argument has already pinned — see
  `types.unify`.
* **Operations on a type parameter.** عين-٠ has no bounds, so inside a generic
  body `== ≠ < > ≤ ≥` on a value of type `ت` and `@هاش(س)` with `س: ت` are
  *accepted*, and each instantiation resolves them to the primitive, `حرف`,
  `منطقي`, `نص` (bytes), pointer or payload-less-union operation. An
  instantiation with any other type argument is
  `no_operator_for_type_argument` **at the instantiation site**, verbatim
  «`نقطة` مفيهاش `==` في عين-٠» (Part 4 §8, Part 6 §2.4). This is exactly what
  `قاموس[م، ق]`, `قايمة.موجود` and `قايمة.رتّب_ب` need; stage 1 replaces it with
  the `متساوي`/`مقارن`/`هاش` bounds.
* **Generic types** work the same way: `types.substitute` produces an unlaid
  shell whose `key()` is the instantiation cache key; the checker turns that key
  into a laid-out `StructType`/`UnionType` and appends it to `Program.types`.
* **Naming.** `types.mangle(module, name, targs)` → `مسار.اسم$arg$arg`, where each
  `arg` is `types.type_key`. Bracket-delimited keys make nesting unambiguous
  (`م.ف$قايمة[نص]` is never confused with `م.ف$قايمة$نص`).
* **Methods.** `س.م(أ)` is rewritten by the checker to `النوع.م(&س أو س، أ)`
  (Part 3 §7.10), taking the address automatically for a `&ده` receiver. The
  `Call` node keeps its shape; the resolution goes in `Call.resolved`.

---

## 6. `بعدين` (defer)

`Defer` is an ordinary statement inside a `Block`, in source order, with
`is_errdefer` distinguishing `بعدين لو مشكلة`. There is **no runtime list and no
landing pad** (Part 4 §13.1): the code generator copies the deferred body inline
before every exit.

The code generator keeps a stack while it walks a function:

```
frames: list[list[Defer]]        # one entry per open block, innermost last

on entering a Block:      frames.push([])
on a Defer statement:     frames[-1].append(defer)      # no code emitted here
on reaching the end of a Block (fall-through):
                          emit frames[-1] reversed, non-errdefer only
                          frames.pop()
on رجّع:                   emit every frame reversed, innermost first, up to
                          the function frame. In a function returning
                          «ت والا غ» whose frames hold a «بعدين لو مشكلة»,
                          the value is parked in ret_slot first and its **tag
                          is tested at run time** (Part 4 §20): tag 1 replays
                          errdefer and plain bodies interleaved, tag 0 replays
                          the plain ones only. Two inline copies, one branch.
on اخرج / كمّل:            emit every frame reversed down to (and including)
                          the loop body's frame
on the مشكلة exit of ؟:    emit every frame reversed, **both** errdefer and
                          plain defers, then return the مشكلة value
```

Rules the checker enforces so the above is sound:

* a deferred body may not `رجّع` (Part 4 §13.1);
* `بعدين` inside a loop body belongs to that body and runs at the end of every
  iteration (Part 5 §14);
* traps (`أكيد`, bounds, overflow, `وقّف`) abort immediately and run **no**
  deferred statements (Part 4 §20).

Because the deferred body is copied, a `بعدين` in a hot loop costs code size —
accepted for stage 0.

---

## 7. Traps

Every operation that can fail at run time gets a `TrapSite` from
`Program.traps`, allocated by the **checker** and stored in the node's
`resolved`:

| Node | `TrapKind` |
|---|---|
| `Binary` `+ - *` and prefix `-` on integers | `OVERFLOW` |
| `Binary` `/ %` | `DIVIDE_BY_ZERO`, `DIVIDE_OVERFLOW` (`MIN / -1`) — both survive `@بدون_فحص` (Part 4 §2) |
| `Binary` `<< >>` | `SHIFT_OUT_OF_RANGE` — the **count** only (≥ width); bits shifted out are never checked (Part 4 §2 *Decision*) |
| `Index`, `SliceExpr` | `INDEX_OUT_OF_BOUNDS`, `SLICE_OUT_OF_RANGE` |
| `Call` to `أكيد` | `UNWRAP_NONE` / `UNWRAP_ERROR` |
| `Call` to `اتأكد` / `وقّف` | `ASSERT` / `PANIC` |
| `Cast` float→int, `@ضيّق`, `ن زي حرف` | `FLOAT_TO_INT`, `NARROW`, `INT_TO_CHAR` |
| `Match` exhaustive only through a guard | `NO_MATCH` — a **backstop**: the checker rejects a `شوف` that is exhaustive only through guards, so a chain that reaches the fall-through always has an unguarded catch-all before it and the site is currently unreachable. It is allocated and emitted anyway, so a future relaxation of the exhaustiveness rule cannot fall off the end of a match |
| a null `*ت؟` where a value was required | `NULL_POINTER` |
| `@فخ()` | `UNREACHABLE` |

`resolved is None` on such a node means **emit no check** — that is how
`@بدون_فحص` and compile-time-proved-safe indices are expressed. A constant index
that is out of range is a compile error instead (Part 5 §16), not a trap.

The code generator emits, at each site, exactly two instructions:

```
    mov  w0, #<trap_id>
    bl   __ain_trap        ; TRAP_STUB_SYMBOL
```

There is no backstop after the `bl`: the routine never returns.

It also emits the routine itself — one copy per program, ~40 instructions,
Part 4 §2.1 — and a `.rdata` table of message pointers indexed by `trap_id`.
The routine:

1. loads message *i*, where the text is
   `program.strings[site.message_string_id]`, which the checker interned as
   `path:line:col: reason` in UTF-8, and writes it plus a newline to the
   standard error handle;
2. calls `IsDebuggerPresent()` and, **only** if it returns non-zero, executes
   `brk #0xA1A` (`TRAP_BRK_IMM`) so a debugger stops at the faulting site; the
   immediate is outside the `0xF000`–`0xF0FF` range Windows reserves for
   `__debugbreak` and `__fastfail`;
3. calls `ExitProcess(3)` — `TRAP_EXIT_CODE`, the exit code of *every* trap and
   of `وقّف`.

Nothing is unwound and no `بعدين` runs (Part 4 §20). In a `--بدون_نظام` build
the routine calls the panic hook installed with `نظام.عند_الوقف` and, if none is
installed, spins on `brk`/`wfi`.

---

## 8. Strings and interpolation

* A `StringLit` interns its UTF-8 bytes with `Program.strings.intern`; the value
  is `{ptr, len}` — a `.rdata` pointer plus a length (`نص` is 16 bytes,
  Part 4 §1.1). Identical literals share one blob.
* A `CStringLit` uses `intern_c` (UTF-8 plus a NUL) and its value is the pointer
  alone (`*ثابت بايت`).
* An `InterpolatedString` is **lowered by the checker**, never by codegen. The
  checker walks `parts` and produces `InterpolatedString.lowered`, a
  `list[FormatOp]`:

  * a literal `str` piece → `WritePiece(string_id, length)`;
  * an `InterpPart` → `WriteValue(expr, ty, radix, upper, arabic)`, where `ty` is
    the already-checked type of `expr` and `radix` is 10, or 16 for the `x`
    specification (the only one عين-٠ accepts, Part 6 §2.1). A **pointer**
    defaults to radix 16 and the checker puts a `WritePiece("0x")` in front of
    it, so Part 6 §2.10's `0x` plus lowercase hex is a lowering and not a new
    runtime routine; `{م:x}` on a pointer asks for the same thing and is
    accepted. `ty` may be any
    integer type — `مقاس` and `فرق` included — `نص`, `حرف`, `منطقي` or a
    pointer; anything else is a checker error (Part 6 §2.10 *Decision*). With
    radix 16 a negative signed value prints the two's-complement bits of its
    own width (`-١ زي ص٨` → `ff`).

  An `InterpolatedString` is legal **only** as the direct argument of `اطبع`,
  `اكتب` or `اطبع_خطأ` (Part 2 §4.1 *Decision*); the checker rejects it in every
  other position, so codegen never meets a `WriteValue` outside those calls.

  The code generator turns each op into a write into a fixed stack buffer and
  ends with one `WriteFile`; nothing allocates (Part 4 §12). It emits one
  formatting helper per value type it actually sees:
  `عين.اطبع_عدد`, `عين.اطبع_عدد_١٦`, `عين.اطبع_نص`, `عين.اطبع_حرف`,
  `عين.اطبع_منطقي` (a pointer reuses `عين.اطبع_عدد_١٦` behind the
  checker's `0x` piece, so there is no separate `عين.اطبع_مؤشر`).
* `اطبع` / `اكتب` / `اطبع_خطأ` are compiler-known (§9): the checker rewrites the
  call into the same `list[FormatOp]`, appending a `WritePiece` of `"\n"` for
  `اطبع` and `اطبع_خطأ`, and records which handle to write to.

---

## 9. The prelude: what is source, what is compiler-known

The split rule: **anything expressible in عين-٠ is written in عين-٠**; the
compiler knows only what the language cannot yet say.

### 9.1 Written in `bootstrap/مكتبة٠/*.عين`

Ordinary عين-٠ source, lexed and parsed like any other module, loaded by
`ain/prelude.py` before user code and always in scope (Part 4 §18).

| File | Module | Contents |
|---|---|---|
| `نواة.عين` | *(prelude root)* | `نتيجة[ت، غ]`, `مشكلة_ذاكرة`, `فيض[ت]`, `وقّف`, `اتأكد` |
| `ذاكرة.عين` | `ذاكرة` | `مخصص` (the concrete struct: `سياق: *فاضي` plus the three function pointers `احجز_خام`/`كبّر_خام`/`سيب_خام`), the generic helpers `احجز[ت] احجز_واحد[ت] كبّر[ت] سيب[ت] سيب_واحد[ت]` as inherent methods that call those fields, `ساحة` (`جديد(أساس: &مخصص): ساحة`, `مخصص(&ده): مخصص` by value, `سيب_الكل`), `صفحات` (a `عام حط` global of type `مخصص`), `شريحة_من`, and the `@مدمج` declarations of `انسخ`/`املا`/`قارن`/`صفّر` (`قارن` returns `أ[ي] - ب[ي]` at the first difference, Part 7 §6) |
| `نص.عين` | `نص` helpers | `يساوي قارن دوّر يبدأ_ب ينتهي_ب موجود قلّم اقسم_مرة سطور حروف حرف_عند بايتات من_بايتات يونيكود١٦ من_يونيكود١٦`, `زوج_نص`, `لفّاف_حروف`, `لفّاف_سطور`, `حرف.طول_بالبايت`, `حرف.من_رقم`, `ص٦٤.من_نص`, `مسودة` |
| `قايمة.عين` | `قايمة` | `قايمة[ت]`: `جديد ضيف شيل دخّل شيل_من شريحة فضّي سيب موجود دوّر رتّب_ب` with `عام(قراءة) طول` and `عام(قراءة) سعة` |
| `قاموس.عين` | `قاموس` | `قاموس[م، ق]` (FNV-1a over `@هاش`, open addressing) |
| `رياضيات.عين` | `رياضيات` | the `@مدمج` `جذر` (one `fsqrt`), `مطلق أكبر أصغر` |
| `نظام/ويندوز.عين` | `نظام.ويندوز` | the `بره "kernel32"` block (including `IsDebuggerPresent`, `GetConsoleMode` and `WriteConsoleW`) and the UTF-8 ↔ UTF-16 codec |
| `نظام/ملفات.عين` | `نظام.ملفات` | `افتح اعمل موجود امسح اقرا_كله اكتب_كله`, `ملف`, `مشكلة_ملف` |
| `نظام.عين` | `نظام` | `مخصص_عمومي` (a `عام حط` global of type `مخصص`; `عمومي`, not `عام` — that is the visibility keyword), `وسيطات` (element 0 is the program path, Part 7 §8), `اطلع`, the standard handles |

`types.PRELUDE_NAMES` is the authoritative list of what these files put into
every module's universe scope (Part 2 §9.4). `ترتيب` and `مدى[ت]` are in it and
map to `stage1_feature`, so naming one says "that is stage 1" instead of "I do
not know that name".

Two library facts the checker and the code generator both depend on:

* **`مخصص` is a concrete struct in عين-٠, not a `صفة`** (Part 6 §4, Part 7 §6),
  and containers hold `&مخصص`. `ده.احجز_خام(…)` is a *field* of function-pointer
  type being called, which by Part 3 §7.10 wins over a method of the same name.
* **every constructor is `جديد`** (Part 1 §6), so generic code can name one
  associated function: `قايمة[ت].جديد(مخ)`, `مسودة.جديد(مخ)`.

### 9.2 Compiler-known

Implemented in the checker and the code generator. They are **not** declared in
the library source unless the table says otherwise.

| Form | Why the compiler must do it | Where |
|---|---|---|
| `اطبع` `اكتب` `اطبع_خطأ` | each takes **exactly one `نص`**, literal or interpolated (Part 6 §2.10): the full signature is `أي مطبوع`, and عين-٠ has no traits; interpolation is a compile-time lowering anyway | checker → `FormatOp`s (§8) |
| `أكيد(س)` | generic over `ت؟` **and** `ت والا غ` with a trap carrying the source location | checker → `TrapSite` |
| `فيه(س)` / `مفيش` / `تمام(س)` / `مشكلة(غ)` | the constructors of the built-in `OptionalType` / `ResultType`, whose layout is fixed by `types.py`, not by a declaration | checker |
| `ق[ي]` on `قايمة[ت]` | there is no `فهرسة` trait in عين-٠ (Part 6 §2.10 *Decision*); a **place** of type `ت` — load, store (`ق[ي] = …`, `+=`), `&ق[ي]`, `ق[ي].حقل`, receiver — bounds-checked against the `عام(قراءة)` field `.طول`; mutation needs a mutable list like an array element | checker → bounds-checked place (element address = `مؤشر + ي * @حجم(ت)`) |
| `لكل ع في قايمة[ت]` | sugar for `لكل ع في ق.شريحة()` (Part 4 §10 *Decision*) | checker → the slice loop |
| `لكل (م، ق) في قاموس` | no `لفّاف` trait and no tuple type in عين-٠; the pair form binds key and value directly (§3.3) | checker → scan of the table |
| `لكل ع في س` where `س` has `بعده(&ده): ت؟` | the structural iterator rule of Part 4 §10 | checker → `طول ما فيه` |
| `==` and `<` on `نص` | byte comparison, no `متساوي`/`مقارن` traits | checker → `ذاكرة.قارن` |
| `@هاش(س)` | `قاموس` keys, no `هاش` trait | checker |
| `ذاكرة.انسخ` `.املا` `.قارن` `.صفّر`, `رياضيات.جذر` | there is no C library to call | **declared** in the library with `@مدمج` and no body; codegen emits the arm64 loops / `fsqrt` |
| `وقّف` `اتأكد` | declared in `نواة.عين`; the *trap message* and location come from the compiler | both |

`@مدمج` ("built in") marks a body-less declaration whose machine code the code
generator supplies. Part 6 §2.9 now names it, so it is spec, not a local
invention — but it is still not part of the *language*: it is accepted only on a
declaration inside the shipped library directory and is
`builtin_body_not_allowed` anywhere else. Declaring these functions instead of
hard-coding their names in the checker is what lets the golden test on the
library's own signatures catch a drift between library and compiler.

`نتيجة[ت، غ]` is declared in `نواة.عين` so that `شوف` can name `تمام`/`مشكلة`, but
the checker maps it onto `types.ResultType`, whose layout `types.py` fixes
(tag 0 = `تمام`, tag 1 = `مشكلة`). The same holds for `ت؟` and `OptionalType`.
This keeps the code generator's lowering table (Part 6 §5) literally true.

---

## 10. Entry point and process model

The checker finds `دالة ابدأ()` and records `Program.entry` plus
`Program.entry_kind` (Part 4 §19):

| Return type | `EntryKind` | Stub behaviour |
|---|---|---|
| `فاضي` | `UNIT` | call `ابدأ`, `ExitProcess(0)` |
| `ص٣٢` | `EXIT_CODE` | call `ابدأ`, `ExitProcess(x0)` |
| `فاضي والا غ` | `RESULT` | call `ابدأ`; on `مشكلة`, print the error to standard error and `ExitProcess(1)`; else `ExitProcess(0)` |

Anything else is `bad_entry_signature`.

**What `RESULT` may carry.** عين-٠ has no `مطبوع`, so Part 4 §19 restricts the
`غ` to `نص` or a prelude error type; `program.ENTRY_ERROR_TYPES` is the list and
`Program.entry_error_ty` is where the checker records which one it found (a
`Program` invariant checks both). The stub prints one line and no more:

* `نص` — the text itself;
* a prelude error union — the variant name (`خلصت`, `مش_موجود`, …) and, when the
  variant carries a payload, `(` the payload formatted by the عين-٠ interpolation
  rules `)`, so `مشكلة_ملف.نظام(٢)` prints `نظام(2)`.

Any other `غ` is `bad_entry_error_type` at the signature — never a silent exit 1.

The code generator emits the stub in `.text`; it is the image's `entry_symbol`.
There is no CRT on any target. `--بدون_نظام` sets `Program.freestanding` and
emits no stub at all; the kernel names its own entry with
`@تصدير @اسم("_start")`, which is the single place عين-٠ accepts `@تصدير` (§4).

---

## 11. Test strategy

### 11.1 Unit tests (already running)

`bootstrap/tests/test_tokens.py` and `test_model.py` pin the shared model —
normalization, keyword lookup, the character tables, every layout number the
specification states out loud, mangling and unification. Add to them rather than
starting new files for the same modules.

Each stage gets its own file: `test_lexer.py`, `test_parser.py`,
`test_checker.py`, `test_codegen.py`. The parser's tests are **golden
S-expressions**: parse a snippet, compare `ast.dump(module)` against an expected
string in the test. `dump` omits spans and default-valued fields, so a golden
changes only when the tree's shape or a meaningful value changes.

### 11.2 Golden programs

Whole-compiler tests live in `bootstrap/tests/programs/`, one test per file
(`NN_name.عين`) or, when a test needs several modules, per directory whose entry
point is `NN_name/main.عين`. **`bootstrap/tests/programs/README.md` is the
format's home**; this section is the summary and the two must agree.

Each entry file carries its expectations in a header before the first
declaration: a `//!` line saying what the test is for (an ordinary module doc
comment, Part 2 §5) and then `//` directives.

```
//! الفهرسة بره الحدود بتوقّف البرنامج
// يطلع: أهلا يا دنيا
// كود: يوقّف
```

| Header | Meaning |
|---|---|
| `//! <وصف>` | description. Required; one or more lines, the first is the test's name in the report. |
| `// يطلع: <line>` | one expected stdout line, in order; repeat for more. Omit entirely to mean "no output". The text after `// يطلع: ` (one space) is taken verbatim — trailing spaces and tabs are significant. |
| `// كود: <n>` | expected process exit code (default `0`) |
| `// كود: يوقّف` | the program must **trap**: exit code 3 (`program.TRAP_EXIT_CODE`) and a `path:line:col: reason` line on stderr; the `يطلع` lines are what was printed *before* the trap (writes are unbuffered, so they are all there) |
| `// يطلع_خطأ: <line>` | one expected stderr line |
| `// خطأ: <code>` | the program must **fail to compile** with this `Diagnostic.code`; repeat for more. Mutually exclusive with `يطلع`/`كود`. |
| `// تخطى: <سبب>` | skip this test, with a reason |

Any other `//` line before the first declaration is an ordinary comment and is
ignored by the runner; a directive is recognized by its exact prefix.

`bootstrap/tests/test_programs.py` discovers every `.عين` file directly in that
directory and every `NN_name/main.عين`, plus everything in the
`adversarial/` sub-directory (under test names prefixed `adversarial_`), and
generates one `unittest` case per test. `adversarial/` holds programs written to
*break* the compiler rather than to show it off — `tests/programs/adversarial/README.md`
is its home, and `tests/run_adversarial.py` runs just that directory with one
line per program. Each case:

1. compiles the entry file to a temp directory with the real driver (a directory
   test's own directory is its package root, so `هات` resolves inside it);
2. for a `// خطأ:` test, asserts the compile failed with exactly those codes and
   stops;
3. otherwise asserts the compile succeeded, runs the `.exe` with a timeout,
   compares stdout line by line (CRLF normalized, trailing blank lines ignored),
   compares stderr against `يطلع_خطأ`, and compares the exit code.

Output is redirected, so the library takes the `WriteFile` path and not the
`GetConsoleMode` → `WriteConsoleW` console path (Part 6 §4) — which is what makes
the comparison byte-exact.

Running the executable requires a Windows arm64 host. The runner detects that
with `platform.machine()` and, elsewhere, still compiles every program and skips
only the execution step — a broken code generator is caught by the PE inspector
and the decoder in `tests/` even on a non-arm64 machine.

The corpus starts from the `[عين-٠]` snippets of Part 5 and grows to about 200
programs. Part 6 §7 requires the same suite to run against stage 1 and stage 2,
so the header format is part of the deliverable, not a stage-0 convenience.

---

## 12. CLI

```
py -3.14 bootstrap/ain0.py ابني ملف.عين -o out.exe
py -3.14 bootstrap/ain0.py شغّل ملف.عين [-- وسيطات البرنامج]
py -3.14 bootstrap/ain0.py افحص ملف.عين
```

| Verb | ASCII alias | Meaning |
|---|---|---|
| `ابني` | `build` | compile to an executable |
| `شغّل` | `run` | compile to a temp file, run it, forward its exit code |
| `افحص` | `check` | front end only, no output file |

| Flag | Meaning |
|---|---|
| `-o PATH`, `--out PATH` | output path (default: the entry file's stem plus `.exe`) |
| `-I DIR`, `--جذر DIR` | package root for module resolution (default: the entry file's directory) |
| `--dump-tokens` | one token per line: kind, spelling, value, `path:line:col` |
| `--dump-ast` | `ast.dump` of every module |
| `--dump-ir` | the `Program`: functions with signatures, globals, strings, externs |
| `--dump-asm` | a disassembly-style listing of every section with symbols and fixups |
| `--بدون_نظام` | freestanding: no entry stub, no prelude `نظام` |
| `--no-prelude` | do not load `مكتبة٠/` (compiler tests only) |
| `--image-base N` | override `pe.DEFAULT_IMAGE_BASE` |

A `--dump-*` flag prints and, unless combined with `ابني`, stops the pipeline
after that stage. Diagnostics always go to stderr, output to stdout. The exit
code is 0 on success, 1 on a compile error, 2 on a bad command line.

---

## 13. Conventions for everyone

* Python 3.11 **and** 3.14, standard library only. `from __future__ import
  annotations` at the top of every file. Type hints everywhere. Dataclasses over
  hand-written `__init__`.
* Never re-normalize a name: `Token.value` and every AST `name` are already
  folded.
* Never compare `Token.text`; compare `Token.kind`, or `Token.key` for an
  identifier.
* Never write a diagnostic message inline. Add a helper to `diagnostics.py` with
  a stable `code` so tests can assert on it without matching Arabic text.
* Never add a field to a shared dataclass without saying so on the thread — the
  other four stages construct these objects.
* Arabic identifiers in Python code are fine for compiler-emitted **symbols**
  (they are dict keys), but Python-level names stay ASCII.
* No `print`. The driver owns stdout; everything else takes a `DiagnosticBag`.

---

## 14. Rulings

Every question that was open while Parts 1–7 were being revised has been decided
**and written into the specification**, so this section is an index, not a second
authority. "Where" is the paragraph to read; a *Decision (stage 0)* marker in a
chapter means the specification was silent and the ruling was added to it.

| # | Item | Ruling | Where it is written |
|---|---|---|---|
| 1 | Public visibility | `عام`, with `عام(قراءة)` on fields and `حط` globals = readable everywhere, writable only in the declaring module. `للكل` is an ordinary identifier. | 02 §9.1, 03 §1 `vis`, 04 §5/§18, 07 §4 — `ast.Visibility` |
| 2 | `على مسؤوليتي` | One merged `UNSAFE` token produced by the lexer; the grammar spells it `UNSAFE` in `fn_decl` and `primary`. | 02 §7, 03 §3 notation + §1 + §4 |
| 3 | Keyword count | 41 = 38 plain reserved words + the merged `على مسؤوليتي` (39 reserved) + the two contextual keywords `طول ما` and `على`. | 02 §2.2 *Decision*, §9 — `tokens.TokenKind` |
| 4 | Bare `مسؤوليتي` | **Reserved** on its own, in all three folded spellings, so `حط مسؤوليتي = ٥` is `reserved_word`. | 02 §2.2 *Decision* — `RESERVED_NON_KEYWORDS` |
| 5 | `مش` precedence | Prefix operator at **level 12**, parsed by `not_expr`, below the comparisons: `مش س == ص` is `مش (س == ص)`. | 03 §4, §6 level 12, §7.12, §8 — `ast.SPEC_LEVEL` |
| 6 | Intrinsic / attribute names | `@فسّر @مش_مهيأ @فخ() @بدون_فحص @مش_بترجع`; the old spellings are not accepted anywhere. | 02 §9.5, and Parts 4–6 throughout |
| 7 | Extended Arabic-Indic digits `۰–۹` | Rejected outside strings and comments, with the fix-it «أرقام فارسية: استخدم ٠–٩ أو 0–9». | 01 §5.3, 02 §1 — `persian_digits` |
| 8 | ZWNJ / ZWJ | Whitespace and a token separator: `خلي‌س` is two tokens. | 02 §1 — `tokens.WHITESPACE` |
| 9 | `ب"…"` byte strings | **In عين-٠** — the PE writer needs them. `[]ثابت بايت`, `\xNN` allowed, no NUL, no interpolation. | 02 §4, 06 §2.1 — `ast.ByteStringLit` |
| 10 | Tagged-union tag width | Unannotated → the smallest fitting integer (`ط٨` in practice); `@تخطيط(سي)` written out → `ط٣٢`; `@تمثيل(…)` forces; a negative explicit tag makes it signed. The C-layout default for *structs* never widens a union tag. `ت؟`/`ت والا غ` are always `ط٨`. | 04 §6 and §16 *Decision*, 06 §5 — `compute_union_layout` |
| 11 | `لكل (م، ق) في قاموس` | A **binding form, not a tuple**: key and value are bound directly, no tuple type exists, and the form is accepted only over a `قاموس`. | 06 §2.10 *Decision* — `ForEach.is_pair` |
| 12 | `ابدأ(): فاضي والا غ` | `غ` must be `نص`, `مشكلة_ذاكرة` or `مشكلة_ملف`; the stub prints one line — the text, or the variant name plus `(payload)` — then exits 1. Anything else is `bad_entry_error_type`. | 04 §19 *Decision* — `ENTRY_ERROR_TYPES`, `Program.entry_error_ty` |
| 13 | Contextual `على` | Not reserved, so `علي` stays a name. Keyword only in the `على مسؤوليتي` merge and in the `طبّق … على نوع` header. | 02 §2.2, 03 §3 notation + §7.11 + §8 |
| 14 | Identifier scanning | `IdRaw` for the raw run (hamza, tatweel, marks, presentation forms, `٠–٩` included), then the seven-step fold, then `IdStart IdCont*`. | 02 §2, §2.1 — `is_id_raw` / `is_valid_identifier` |
| 15 | `مخصص` in عين-٠ | A **concrete struct** `{سياق، احجز_خام، كبّر_خام، سيب_خام}` with the generic helpers as inherent methods; containers hold `&مخصص`. Constructors are `جديد`; the general-purpose allocator is `نظام.مخصص_عمومي`; argv is `نظام.وسيطات`. | 06 §4, 07 §6, 01 §6 — §9.1 above |
| 16 | `@هاش` | In عين-٠: the compiler's hash of an integer, `حرف`, `منطقي`, `نص`, pointer or payload-less union. | 02 §9.5, 06 §2.9 |
| 17 | Compiler-supplied bodies | Named `@مدمج`: a body-less declaration in the shipped library whose code the generator emits (`ذاكرة.انسخ/املا/قارن/صفّر`, `رياضيات.جذر`). An error anywhere else. | 06 §2.9 *Decision* — `builtin_body_not_allowed` |
| 18 | Brace escapes | Doubling only (`{{`, `}}`); there is no `\{`. | 02 §4 — `SIMPLE_ESCAPES` |
| 19 | Newline rule | A bracket **stack**: a `{` opened inside `(`/`[` restores statement mode until its `}`. Rule 3 is exactly `.`, `والا`, `يبقى`, `)`, `]`, `}`. | 02 §8, 03 §7.7 — `CONTINUES_PREVIOUS_LINE` |
| 20 | `لكل` over a struct | Accepted structurally for any value with `بعده(&ده): ت؟`, desugared to `طول ما فيه`; that is how `نص.حروف()`/`.سطور()` loop without traits. Otherwise `no_iterator`. | 04 §10, 06 §2.10 — §3.3 above |
| 21 | `اطبع`/`اكتب`/`اطبع_خطأ` | Compiler-known, each taking exactly one `نص`, literal or interpolated; `{س}` covers integers, `نص`, `حرف`, `منطقي` and pointers. | 06 §2.10, 07 §1 — §8 above |
| 22 | Traps | One routine `__ain_trap`, message index in `w0`, `path:line:col: reason` to stderr, `brk #0xA1A` **only** under `IsDebuggerPresent()`, then `ExitProcess(3)`. Exit code 3 for every trap. | 04 §2.1, 06 §5 — `TRAP_STUB_SYMBOL`, `TRAP_BRK_IMM`, `TRAP_EXIT_CODE` |
| 23 | `@مضغوط` / `@تصدير` | Out of عين-٠ (`stage1_feature`), with one exception: `@تصدير @اسم("_start")` on the entry of a `--بدون_نظام` build. | 06 §3 *Decision*, 04 §19 |
| 24 | Prelude contents | `فيض[ت]`, `رياضيات.جذر`, `قايمة.رتّب_ب`, `نص.حرف_عند`, `زوج_نص`, `لفّاف_حروف`/`لفّاف_سطور`, `IsDebuggerPresent` are in عين-٠; `ترتيب` and `مدى[ت]` are pre-declared but stage 1. | 02 §9.4 *Decision*, 06 §4, 07 §1 — `types.PRELUDE_NAMES` |
| 25 | Console output | `GetConsoleMode` + `WriteConsoleW` are in the عين-٠ Windows bindings: a console handle gets UTF-16 through `WriteConsoleW`, everything else gets the UTF-8 bytes through `WriteFile`. Without this Arabic does not print on a Windows console. | 06 §4 *Decision*, 07 §7 |
| 26 | Operators on a type parameter | `== ≠ < > ≤ ≥` and `@هاش` are legal in a generic body and resolved per instantiation; a bad instantiation is `no_operator_for_type_argument` at the **instantiation site**. | 04 §8, 06 §2.4 — §5 above |
| 27 | Relocations (erratum) | Stage 0 emits **ASLR-capable** images: `RELOCS_STRIPPED` clear, `DYNAMIC_BASE` set, `.reloc` synthesised from `DIR64` fixups. Code is PC-relative; an absolute pointer in data is emitted with `Assembler.emit_abs64_sym(symbol, addend)` (or an equivalent hand-built `pe.Fixup(kind=pe.DIR64, …)`) and written by the linker. | 06 §5.1 (corrected), roadmap D-1 — §3.4 above |
| 28 | `نص؟` | Uses the all-zero niche like a slice or a pointer, because a `نص`'s pointer is never null (the dangling-alignment rule). | 04 §1.2, §12, 05 §11 — `is_pointer_like` |
| 29 | `\u{…}` in strings | The braces belong to the escape; `"\u{0639}ين"` is a plain `STRING`. Only a `{` that survives escape processing opens a hole. | 02 §4 *Decision* |
| 30 | `لو` inside a hole | Only the first-character rule exists: a hole may not *begin* with `{`. `{لو … { } والا { }}` is legal; the parentheses are optional (the formatter writes them). | 02 §4.1 *Decision* |
| 31 | Where an `ISTRING` may appear | Only as the direct argument of `اطبع`/`اكتب`/`اطبع_خطأ`; anywhere else (binding, `رجّع`, other call, nested hole) is a checker error. The argument may otherwise be any `نص`-typed expression. | 02 §4.1, 06 §2.10 *Decision* — §8 above |
| 32 | Untyped globals | A top-level `خلي`/`حط`/`ثابت` may omit `: type`; it takes its constant initializer's type by the local-`خلي` rules (literals default to `ص٦٤`/`ع٦٤`). | 04 §1.4 *Decision*, 03 §1 |
| 33 | Shift traps | The count check (≥ width) is the only shift trap; bits shifted out are dropped silently. `@بدون_فحص` masks the count. | 04 §2 *Decision*, 06 §5 — §7 above |
| 34 | Printable types in `{س}` | Every integer type including `مقاس`/`فرق`, `نص`, `حرف`, `منطقي`, pointers. `:x` on a negative signed value prints its own-width two's-complement bits. | 06 §2.10 *Decision* — §8 above |
| 35 | Golden expected output | Exact, trailing whitespace significant; `// كود: يوقّف` compares the lines printed before the trap; multiple `//!` lines allowed. | 05 preamble, `tests/programs/README.md` — §11.2 above |
| 36 | `نظام.وسيطات` | Whole `CommandLineToArgvW` split: element 0 is the program, no arguments → `.طول == ١`. `مخ.سيب(كلها)` frees the slice; the text buffer is a one-time allocation. | 07 §8 *Decision* |
| 37 | Stage-1 library items | `صندوق[ت]`, `ذاكرة.مخزن`, `ذاكرة.مراقب`, `نص.اقسم` are stage 1; `اقسم_مرة` (returning `زوج_نص؟`, fields `الأول`/`التاني` normative) is the عين-٠ form. | 06 §4 *Decision*, 07 §3, §6 |
| 38 | `ق[ي]` on `قايمة[ت]` | A compiler-known **place** of type `ت`: read, assign, `&`, field access and receiver; bounds-checked against `.طول`; mutation needs a mutable list. No ranges in the brackets. | 06 §2.10 *Decision*, 07 §4 — §9.2 above |
| 39 | `لكل` over `قايمة[ت]` | Sugar for `لكل … في ق.شريحة()`, all three bind forms, tried before the `بعده` rule. | 04 §10 *Decision*, 06 §2.10, 07 §4 — §3.3 above |
| 40 | Ready allocators | `نظام.مخصص_عمومي` and `ذاكرة.صفحات` are `عام حط` globals of type `مخصص`, used as `&…`. `ساحة.جديد(أساس: &مخصص): ساحة`; `ساحة.مخصص(&ده): مخصص` **by value**; `سيب_الكل(&ده)`. | 06 §4 *Decision*, 07 §6 |
| 41 | `ذاكرة.قارن` | memcmp with a normative value: 0 on equality, else `أ[ي] - ب[ي]` (unsigned bytes, as `ص٣٢`) at the first difference. | 07 §6 *Decision* |
| 42 | Implicit pointer conversions compose | Any chain of 04 §3 items 1–4 is one implicit step: `&ت → *ت؟`, `&ت → *ثابت ت`, `[ن]ت → []ثابت ت`. | 04 §3 *Decision* |
| 43 | `ابدأ(): فاضي والا غ` | Confirmed as ruling 12 — `غ` ∈ {`نص`, `مشكلة_ذاكرة`, `مشكلة_ملف`}; a user error type keeps a plain `ابدأ` and handles it itself. | 04 §19 |
