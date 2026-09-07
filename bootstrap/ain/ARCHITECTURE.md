# عين-٠ — stage-0 compiler architecture

**Audience:** the engineers implementing the lexer, the parser, the checker, the
code generator and the driver **in parallel**. This document is the contract
between them. The shared data model (`source.py`, `diagnostics.py`, `tokens.py`,
`ast.py`, `types.py`, `program.py`) is already written and is the only thing any
two stages may share; everything else in this file is a promise about behaviour.

**Rule of thumb:** if two stages need to agree on something and it is not in this
document or in a docstring of the shared model, it is not agreed. Say so on the
thread rather than inventing it.

Specification references are to `docs/spec/0N-*.md`. Where the specification
contradicts itself, §14 records which text was followed and why.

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
    """Lex+parse every bootstrap/prelude/*.عين file and return its Modules."""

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
   `NEWLINE` immediately before `EOF`. Use `tokens.CONTINUES_LINE` and
   `tokens.CONTINUES_PREVIOUS_LINE`; keep the bracket *stack* of rule 1 yourself
   (a `{` opened inside `(`/`[` restores statement mode until its `}`).
6. `طول ما` becomes one `WHILE` token and `على مسؤوليتي` one `UNSAFE` token when
   the two words are adjacent on one line (Part 2 §7). `طول` and `على` alone stay
   `IDENT`.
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
   tuples, `خام"…"`, `"""…"""`, `ب"…"`, named/default arguments, generic bounds)
   are parsed where the grammar allows it and reported with
   `diagnostics.stage1_feature` / `not_in_subset`, so the message is precise
   instead of "unexpected token".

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
5. **Check bodies, starting from the roots.** The roots are `ابدأ` and every
   `@تصدير` function. Checking a body discovers calls; each call to a concrete
   function queues that function, each call to a generic function queues an
   *instantiation* (§5). Work until the queue is empty. **Nothing uninstantiated
   is emitted** — a generic function nobody calls produces no code, and neither
   does an unreachable non-generic one.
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
| `.text` | the entry stub, every `FnInstance`, the trap stub, the three `ذاكرة` loops | `pe.TEXT` |
| `.rdata` | the string table, float constants, the trap message table, immutable globals | `pe.RDATA` |
| `.data` | mutable globals | `pe.DATA` |

`.idata` is synthesised by `pe.link` from `Program.imports()`; never build it by
hand. Each imported function is reached through the linker-defined
`__imp_<link name>` symbol with `adrp x16, __imp_F` / `ldr x16, [x16, :lo12:F]`
/ `blr x16` — that is `Assembler.adrp_sym` plus
`Assembler.ldr_lo12_sym(..., size=8)`.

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
| `@تخطيط(سي\|عين\|شفاف)` | `types.LayoutAttrs.layout` |
| `@مضغوط` `@مضغوط(ن)` | `LayoutAttrs.packed` (+ `align`) |
| `@محاذاة(ن)` | `LayoutAttrs.align`, `FieldInfo.align_override`, `LocalSlot.align_override`, `GlobalVar` alignment |
| `@تمثيل(ط٨)` | `LayoutAttrs.repr_int` (tag width) |
| `@اسم("WriteFile")` | `ExternFn.link_name`, `FnInstance.export_name` |
| `@تصدير` | `FnInstance.is_export` / `GlobalVar.is_export` |
| `@آمن` | `ExternFn.is_safe` |
| `@مش_بترجع` | `FnInstance.no_return` / `ExternFn.no_return`; the call site's type becomes `types.NEVER` |
| `@نداء(سي\|عين)` | `types.FnType.convention` (they are the same in year one) |
| `@بدون_فحص` | a boolean the checker carries while walking; where it is on, no `TrapSite` is allocated (§7) |
| `@قسم(".data.boot")` | `FnInstance.section` / `GlobalVar.section` |

Everything else (`@اشتق`, `@ضمّن`, `@اختبار`, `@محلي_للخيط`, `@نداء(مقاطعة)`,
`@نداء(نواة)`, `@بدون_مقدمة`, `@تجميع`) is stage 1: the checker reports
`stage1_feature` and ignores it.

**Intrinsics** (`@اسم(…)` in expression position) are checked and lowered
individually. The عين-٠ set, in the revised Part 2 §9.5 spelling:

```
@حجم  @محاذاة  @إزاحة        compile-time constants; first argument is a type
@فسّر(ت، س)                   bitcast, same size
@ضيّق(ت، س)                   checked narrowing, traps
@مش_مهيأ                      no store at all
@فخ()                         trap; diverging type
@جمع_بفيض @طرح_بفيض @ضرب_بفيض  (قيمة، فاض: منطقي)
@اقرا_متقلب  @اكتب_متقلب       volatile load/store, unsafe
@هاش(س)                       the compiler's hash, for قاموس keys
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
  (Part 4 §8). Explicit instantiation (`أكبر[ص٦٤](أ، ب)`, `قايمة[نص].جديدة(مخ)`)
  skips inference. An untyped literal argument binds a type variable to its
  default (`ص٦٤`/`ع٦٤`) and still matches a variable another argument has
  already pinned — see `types.unify`.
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
on رجّع:                   emit every frame reversed, innermost first,
                          non-errdefer only, up to the function frame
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
| `Binary` `+ - * / % << >>` on integers | `OVERFLOW`, `DIVIDE_BY_ZERO`, `SHIFT_OUT_OF_RANGE` |
| `Index`, `SliceExpr` | `INDEX_OUT_OF_BOUNDS`, `SLICE_OUT_OF_RANGE` |
| `Call` to `أكيد` | `UNWRAP_NONE` / `UNWRAP_ERROR` |
| `Call` to `اتأكد` / `وقّف` | `ASSERT` / `PANIC` |
| `Cast` float→int, `@ضيّق` | `FLOAT_TO_INT`, `NARROW` |
| `@فخ()` | `UNREACHABLE` |

`resolved is None` on such a node means **emit no check** — that is how
`@بدون_فحص` and compile-time-proved-safe indices are expressed. A constant index
that is out of range is a compile error instead (Part 5 §16), not a trap.

The code generator emits, at each site:

```
    mov  w0, #<trap_id>
    bl   عين.وقف           ; TRAP_STUB_SYMBOL
    brk  #0xF000           ; TRAP_BRK_IMM, unreachable backstop
```

and emits the stub itself plus a `.rdata` table of message pointers. The message
for site *i* is `program.strings[site.message_string_id]`, which the checker
built as `path:line:col: reason`.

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
    specification (the only one عين-٠ accepts, Part 6 §2.1).

  The code generator turns each op into a write into a fixed stack buffer and
  ends with one `WriteFile`; nothing allocates (Part 4 §12). It emits one
  formatting helper per value type it actually sees:
  `عين.اطبع_عدد`, `عين.اطبع_عدد_١٦`, `عين.اطبع_نص`, `عين.اطبع_حرف`,
  `عين.اطبع_منطقي`, `عين.اطبع_مؤشر`.
* `اطبع` / `اكتب` / `اطبع_خطأ` are compiler-known (§9): the checker rewrites the
  call into the same `list[FormatOp]`, appending a `WritePiece` of `"\n"` for
  `اطبع` and `اطبع_خطأ`, and records which handle to write to.

---

## 9. The prelude: what is source, what is compiler-known

The split rule: **anything expressible in عين-٠ is written in عين-٠**; the
compiler knows only what the language cannot yet say.

### 9.1 Written in `bootstrap/prelude/*.عين`

Ordinary عين-٠ source, lexed and parsed like any other module, loaded by
`ain/prelude.py` before user code and always in scope (Part 4 §18).

| File | Module | Contents |
|---|---|---|
| `نواة.عين` | *(prelude root)* | `نتيجة[ت، غ]`, `مشكلة_ذاكرة`, `وقّف`, `اتأكد` |
| `ذاكرة.عين` | `ذاكرة` | `مخصص` (the concrete struct of three function pointers), `احجز[ت] احجز_واحد[ت] كبّر[ت] سيب[ت] سيب_واحد[ت]`, `ساحة`, `صفحات`, `شريحة_من`, and the `@مدمج` declarations of `انسخ`/`املا`/`قارن`/`صفّر` |
| `نص.عين` | `نص` helpers | `يساوي قارن دوّر يبدأ_ب ينتهي_ب موجود نضّف اقسم_مرة سطور حروف بايتات من_بايتات`, `ص٦٤.من_نص`, `مسودة` |
| `قايمة.عين` | `قايمة` | `قايمة[ت]` |
| `قاموس.عين` | `قاموس` | `قاموس[م، ق]` (FNV-1a over `@هاش`, open addressing) |
| `نظام/ويندوز.عين` | `نظام.ويندوز` | the `بره "kernel32"` block and the UTF-8 ↔ UTF-16 codec |
| `نظام/ملفات.عين` | `نظام.ملفات` | `افتح اعمل موجود امسح اقرا_كله اكتب_كله`, `ملف`, `مشكلة_ملف` |
| `نظام.عين` | `نظام` | `مخصص_عام`, `وسائط`, `اطلع`, the standard handles |

### 9.2 Compiler-known

Implemented in the checker and the code generator. They are **not** declared in
the prelude source unless the table says otherwise.

| Form | Why the compiler must do it | Where |
|---|---|---|
| `اطبع` `اكتب` `اطبع_خطأ` | their argument is `أي مطبوع`, and عين-٠ has no traits; interpolation is a compile-time lowering anyway | checker → `FormatOp`s (§8) |
| `أكيد(س)` | generic over `ت؟` **and** `ت والا غ` with a trap carrying the source location | checker → `TrapSite` |
| `فيه(س)` / `مفيش` / `تمام(س)` / `مشكلة(غ)` | the constructors of the built-in `OptionalType` / `ResultType`, whose layout is fixed by `types.py`, not by a declaration | checker |
| `ق[ي]` on `قايمة[ت]` | there is no `فهرسة` trait in عين-٠ (Part 6 §2.10) | checker → bounds-checked load |
| `لكل (م، ق) في قاموس` | there is no `مكرر` protocol and no tuple type in عين-٠ | checker → index loop over the table |
| `==` and `<` on `نص` | byte comparison, no `متساوي`/`مقارن` traits | checker → `ذاكرة.قارن` |
| `@هاش(س)` | `قاموس` keys, no `هاش` trait | checker |
| `ذاكرة.انسخ` `.املا` `.قارن` `.صفّر` | there is no C library to call | **declared** in `ذاكرة.عين` with `@مدمج` and no body; codegen emits arm64 byte loops |
| `وقّف` `اتأكد` | declared in `نواة.عين`; their bodies call `نظام.اطلع` after writing, but the *trap message* and location come from the compiler | both |

`@مدمج` ("built-in") is a **stage-0-internal attribute**, accepted only on a
declaration inside `bootstrap/prelude/`. It marks a function whose body the code
generator supplies. It is not part of the language and must never appear in user
code; the checker rejects it elsewhere. *(This is a stage-0 design decision, not
a specification requirement — see §14.)*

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
| `فاضي والا غ` | `RESULT` | call `ابدأ`; on `مشكلة`, print the error and `ExitProcess(1)`; else `ExitProcess(0)` |

The code generator emits the stub in `.text`; it is the image's
`entry_symbol`. There is no CRT on any target. `--بدون_نظام` sets
`Program.freestanding` and emits no stub at all; the kernel names its own entry
with `@تصدير @اسم("_start")`.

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

Whole-compiler tests live in `bootstrap/tests/programs/NAME.عين`. Each file
carries its expectations in a header of `//` comments, before the first
declaration:

```
// يطلع: أهلا يا دنيا
// يطلع: 42
// كود: 0

دالة ابدأ() {
    اطبع("أهلا يا دنيا")
    اطبع("{٤٢}")
}
```

| Header | Meaning |
|---|---|
| `// يطلع: <line>` | one expected stdout line, in order; repeat for more. Omit entirely to mean "no output". |
| `// كود: <n>` | expected process exit code (default `0`) |
| `// خطأ: <code>` | the program must **fail to compile** with this `Diagnostic.code`; repeat for more. Mutually exclusive with `يطلع`/`كود`. |
| `// تخطى: <سبب>` | skip this test, with a reason |

`bootstrap/tests/test_programs.py` discovers every `.عين` file in that directory
and generates one `unittest` case per file. Each case:

1. compiles the file to a temp directory with the real driver;
2. for a `// خطأ:` test, asserts the compile failed with exactly those codes and
   stops;
3. otherwise asserts the compile succeeded, runs the `.exe` with a timeout,
   compares stdout line by line (CRLF normalized, trailing blank lines ignored)
   and compares the exit code.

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
py -3.14 bootstrap/ain0.py شغّل ملف.عين [-- وسائط البرنامج]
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
| `--no-prelude` | do not load `bootstrap/prelude` (compiler tests only) |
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

## 14. Spec gaps, contradictions and the decisions taken

`docs/spec/02-lexical.md` was revised after Parts 1 and 3–7 were written, so
several cross-references are now stale. **Where the lexical chapter disagrees
with an older chapter about a lexical matter, the lexical chapter was
followed.** Every item below needs a decision from the specification owner; the
column says what stage 0 does today.

| # | Where | Problem | What stage 0 does |
|---|---|---|---|
| 1 | 02 §9.1 vs 03 §1, 04 §18, 05 §18/§20, 06 §2.3, 07 | Public visibility is `عام` in the revised Part 2; every other chapter still says `للكل`. | `TokenKind.KW_3AAM` = `عام`; `للكل` is an ordinary identifier. `ast.Visibility`. **Parts 3–7 need a sweep.** |
| 2 | 02 §7 vs 03 §1/§4 | `على مسؤوليتي` is now one `UNSAFE` token, but the grammar still writes it as `"على" "مسؤوليتي"` in `fn_decl` and `primary`. | One `TokenKind.UNSAFE`. Grammar needs updating. |
| 3 | 02 §2.2 | «41 keywords (39 reserved words plus the two contextual keywords `طول ما` and `على`)». Enumerating §9 gives 38 plain words + `على` + `طول ما` + `على مسؤوليتي` = 41 only if the merged `UNSAFE` counts and `مسؤوليتي` does not count separately. | 41 `TokenKind` keyword kinds exactly as enumerated. The prose arithmetic should be restated. |
| 4 | 02 §2.2 | Does a bare `مسؤوليتي` (not preceded by `على`) remain reserved? The revised §2.2 lists only `طول`, `على` and `مشكلة` as contextual and does not say. | Reserved: `tokens.RESERVED_NON_KEYWORDS`, so `حط مسؤوليتي = ٥` is an error with a clear message. **Confirm.** |
| 5 | 02 §6/§9.2 vs 03 §6 | `مش` now "binds just below the comparisons" so `مش س == ص` negates the comparison; Part 3 §6 still lists `مش` at level 2 with `- ~ & *`, and `unary_expr` still produces it. | `ast.NOT_PRECEDENCE = 25` (below `==`, above `و`). `UnaryOp.NOT` is still the node. **Part 3 §6 and `unary_expr` need updating.** |
| 6 | 02 §9.5 vs 04 §2/§15/§16/§17, 05 §15, 06 §2.9 | Intrinsics and attributes were renamed: `@اقلب`→`@فسّر`, `@غير_مهيأ`→`@مش_مهيأ`, `@توقف()`→`@فخ()`, `@بلا_فحص`→`@بدون_فحص`, `@مش_بيرجع`→`@مش_بترجع`. The older chapters use the old names throughout. | The new names (§4 above). Old names are not accepted. **Parts 4–6 need a sweep.** |
| 7 | 02 §1 vs 01 §5.3 | Extended Arabic-Indic digits `۰–۹`: Part 1 still says a literal may use them; the revised Part 2 rejects them everywhere outside string literals with a fix-it. | Rejected. `DigitScript.EXTENDED_ARABIC_INDIC` exists only so the lexer can name what it found. |
| 8 | 02 §1 vs the old §2.1 | ZWNJ/ZWJ were "stripped inside an identifier"; they are now whitespace and a token separator (`خلي‌س` is two tokens). | Whitespace. They are not in `ID_MARKS` and `normalize_identifier` never sees them. |
| 9 | 02 §4 vs 06 §2.1 | `ب"…"` (`BSTRING`, `[]ثابت بايت`) is new and Part 6's IN/NOT lists do not mention it. | `TokenKind.BSTRING` exists so the lexer is complete; the checker reports `not_in_subset`. **Confirm whether عين-٠ should accept it** — the compiler's own PE writer would like it. |
| 10 | 04 §16 vs 06 §5 | A tagged union's tag: §16 says the smallest fitting integer by default and `ط٣٢` under `@تخطيط(سي)`, while also saying "default struct layout is C layout" — which would make every union's tag `ط٣٢`. §5 of Part 6 says `ط٨` unless `@تمثيل`. | `LayoutAttrs.layout is None` (nothing written) → smallest fitting integer, i.e. `ط٨`; `layout == "سي"` (written out) → `ط٣٢`. Structs are unaffected. **Confirm.** |
| 11 | 06 §2.5 vs §2.10 | `لكل (م، ق) في قاموس` needs a pair binding, but tuples are explicitly out of عين-٠. | `ast.ForEach.is_pair` binds the two names directly; no tuple type is created. |
| 12 | 04 §19 vs 06 | `ابدأ` may return `فاضي والا غ`, and the stub "prints the error through `مطبوع`" — but عين-٠ has no traits. | The stub prints the variant name of a payload-less error and the compiler-known formatting of an integer/`نص` payload; anything else is a checker error. **Needs a ruling.** |
| 13 | 02 §2.1 step 4 + §2.2 | `على` folds to `علي`, the commonest Egyptian given name. The revision resolves this by making `على` contextual. | `على`/`علي` are **not** reserved: `keyword_lookup` returns `None` and `is_reserved` is false. The lexer merges only `على مسؤوليتي`; the parser recognizes the `طبّق … على نوع` header by key. **Part 3 §1's `impl_decl` should say so.** |
| 14 | 02 §2 | `IdStart` (after folding) excludes U+0621 `ء` and U+0640, which is right, but the *raw* scan must accept them — the older text's `IdStart` table made `رجّع` unscannable because U+0651 was in neither class. The revision fixes this with `IdRaw`. | `is_id_raw` for scanning, `is_id_start`/`is_id_continue`/`is_valid_identifier` for judging the fold. Resolved. |
| 15 | 07 §6 / 06 §4 | `مخصص` is "a concrete struct" in عين-٠ but Part 7 writes it as a `صفة` with generic helper methods; the two shapes differ in how `احجز[ت]` dispatches. | The concrete struct of Part 6 §4, with the generic helpers as inherent methods in `طبّق على مخصص`. |
| 16 | 06 §2.9 | `@هاش` is listed as عين-٠ in the revised Part 2 §9.5 but is absent from Part 6's intrinsic list. | Implemented; `قاموس` needs it. **Add it to Part 6 §2.9.** |
| 17 | — | Nothing in the specification names the built-in attribute for a compiler-supplied body (`ذاكرة.انسخ` and friends). | `@مدمج`, accepted only inside `bootstrap/prelude/` (§9.2). A stage-0 invention; rename freely. |
| 18 | 02 §4 | `\{` was removed from the escape list in favour of doubling (`{{`, `}}`), but Part 2 §4's own prose in the older text listed `\{ \}`. | Doubling only. `tokens.SIMPLE_ESCAPES` has no brace entry. |
