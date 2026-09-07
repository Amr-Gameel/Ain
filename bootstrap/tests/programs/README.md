# Golden programs

Whole-compiler tests. `bootstrap/tests/test_programs.py` discovers everything in
this directory, compiles it with the real driver, runs the resulting `.exe` and
compares stdout and the exit code against the expectations written in the file
itself (ARCHITECTURE.md §11.2). The same suite is required to run unchanged
against stage 1 and stage 2 (Part 6 §7), so the header format below is part of
the deliverable, not a stage-0 convenience.

Nothing here may use a feature outside **عين-٠** (Part 6 §2). In particular: no
`صفة`/`أي`/`اتحاد`/`ياخد`, no tuples, no capturing closures, no named or default
arguments, no `خام"…"` or `"""…"""`, no float *formatting* (floats may be
computed, but must be converted to an integer with `زي` before printing), and
interpolation is limited to `{تعبير}` and `{تعبير:x}` over integers, `نص`,
`حرف`, `منطقي` and pointers.

## File format

One test is one file `NN_name.عين`: a two-digit number, an underscore, a short
Latin slug. UTF-8, **LF** line endings, **no BOM**. The header comes first, then
the program:

```
//! وصف قصير للاختبار بالمصري
//! (سطر تاني اختياري لأي افتراض اتاخد عن توقيع من المكتبة)
// يطلع: أهلا يا دنيا
// يطلع: 42
// كود: 3

دالة ابدأ() { … }
```

| Header line | Meaning |
|---|---|
| `//!` | doc comment for the module — one or two lines saying what the test covers. Record here any assumption taken where Part 7 or ARCHITECTURE.md is ambiguous about a signature. |
| `// يطلع: <سطر>` | one expected stdout line, in order. Repeat for more lines. Omit entirely to mean "no output". |
| `// كود: <n>` | expected process exit code. **Omit the line when the code is 0.** |
| `// كود: يوقّف` | the program is expected to trap (overflow, divide by zero, out-of-bounds, `أكيد(مفيش)`, `اتأكد` with a false condition, `وقّف`, `@فخ()`). See below. |
| `// خطأ: <code>` | the program must *fail to compile* with this `Diagnostic.code`; repeat for more. Mutually exclusive with `يطلع`/`كود`. |
| `// تخطى: <سبب>` | skip this test, with a reason. |

### `// يطلع:` is exact

The runner splits stdout on `"\n"` and compares line by line, in order. The text
after `// يطلع: ` (colon, one space) **is** the expected line — no trimming, no
normalization beyond CRLF. Consequences:

* An empty expected line is written as `// يطلع:` with nothing after the colon
  and one space.
* `اطبع(س)` appends `"\n"`; `اكتب(س)` does not. A line built with several
  `اكتب` calls is closed by the next `اطبع`, and the program's output must end
  with a newline.
* **Avoid trailing whitespace in an expected line** — editors and diff tools eat
  it. When a loop prints `"{ع} "` per item, close the line with a visible token
  (`اطبع("|")` or `اطبع("تم")`) instead of ending on the space.
* Printed numbers are always **Western digits**: the `:ع` format specification
  does not exist in عين-٠. `منطقي` prints as `صح`/`غلط`.

### `// كود: يوقّف`

A trap writes `ملف.عين:سطر:عمود: السبب` to stderr and exits with **3**
(Part 4 §2.1). Line and column numbers are brittle in a golden file, so a
trapping test asserts only that the exit code is non-zero and that the
`// يطلع:` lines printed *before* the trap match. Nothing is unwound and no
`بعدين` runs, so put every `اطبع` you expect to see before the trapping
statement.

## Multi-file tests

A test that needs more than one module lives in a **directory**
`NN_name/` with `main.عين` as the entry point and its helper modules beside it
(or under subdirectories, which become module path segments — Part 4 §18):

```
18_modules/
    main.عين            ← the entry: holds the //! and // يطلع: header
    هندسة/أشكال.عين     ← module هندسة.أشكال, imported as «هات هندسة.أشكال»
```

The runner names the case after the directory and compiles `main.عين`; the
package root is the directory itself. The header goes in `main.عين` only.

## Digits policy

Both digit scripts must be exercised, so **tests alternate**: one test writes its
literals in Arabic-Indic digits `٠–٩`, the next in Western `0–9`. A test whose
subject *is* the lexer (03, 06) deliberately mixes both scripts across different
literals in the same file.

Hard rules (Part 2 §3):

* **Never mix scripts inside one literal.** `١٢3` is a lexical error and
  `١٫٥e10` is too — the exponent's digits must match the mantissa's.
* `0x` / `0b` / `0o` literals are **always ASCII**, prefix and digits alike, so
  they read the same in either kind of file.
* `_` may separate digits anywhere inside a literal: `١_٠٠٠_٠٠٠`, `0xFF_FF`.
* Extended Arabic-Indic digits `۰–۹` (U+06F0–U+06F9) are rejected outside string
  literals; they must not appear in a test except as string content.
* Arabic-Indic digits inside an *identifier* fold to ASCII (Part 2 §2.1 step 7),
  so `ص٣٢` and `ص32` name the same type. Prefer the Arabic spelling everywhere.

## Style

* 10–60 lines per file, one feature per file.
* Use Egyptian-Arabic identifiers and string values so the Unicode paths are
  exercised; keep Latin text inside string literals.
* Compute expected output **by hand** and leave the arithmetic in a `//` comment
  whenever it is not obvious.
* Output must be deterministic: no addresses, no timings, no allocator
  statistics.
* Canonical keyword spellings only (`رجّع`, `كمّل`, `طبّق`), canonical separators
  `،` and `؛`, and the canonical comparison glyphs `≤ ≥ ≠`.
