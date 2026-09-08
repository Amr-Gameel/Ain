# عين — Language Specification, Part 1: Overview

**Working name:** عين (ʿAyn — "eye", "spring", the letter ع). **Extension:** `.عين` (the ASCII alias `.ain` is accepted by all tools). **Status:** final draft specification, year-one language plus the bootstrap subset عين-٠.

This document set is written in English so that the design can be reviewed by non-Arabic-speaking systems engineers; all code is in Arabic script, exactly as it is written in the language. Read the code right-to-left. Where a code line mixes Latin (a Windows symbol name, a hex constant) the *logical* order — the order the characters are typed — is what the compiler sees; see §5.

---

## 1. Philosophy

1. **اقرا الكود بصوت عالي — read the code aloud.** Every keyword is a fragment of Cairo speech. `لو س > ٥ { … } والا { … }` is exactly what an Egyptian engineer says at the whiteboard. Modern Standard Arabic appears only where Egyptians themselves say the MSA noun (`دالة`, `نوع`, `نص`). The acceptance test for any keyword: *would a Cairene say this sentence to a colleague over the phone while explaining the code?*
2. **مفيش حاجة مستخبية — nothing hidden.** No garbage collector, no reference counting, no exceptions, no hidden allocation, no hidden copies of anything bigger than a register pair, no destructor calls the programmer did not write. Every allocation names its allocator. A kernel author can predict the machine code from the source.
3. **الغلط يبان بدري — errors surface early, and mean the same thing everywhere.** Integer overflow, division by zero, out-of-bounds, null unwrap and non-exhaustive `شوف` are compile errors when knowable and traps when not — in *every* build mode. Undefined behaviour exists only inside `على مسؤوليتي` ("on my own responsibility"), and the language says so in the keyword.
4. **اللغة صغيرة والمكتبة كبيرة — small core, generous library.** 41 keywords. Iteration, strings, containers and formatting are library code written in عين; the compiler knows only the handful of forms the bootstrap needs.
5. **من اليمين للشمال من غير ما تفكر — RTL is the native direction, not a skin.** Digits, brackets, punctuation and operators were chosen so that a bidi-correct editor renders the code with no surprises: there is no arrow token anywhere, comparisons are single code points, generics use `[ ]`, and Latin symbol names live inside string literals.

## 2. Goals

- A **foundational systems language**: OS kernels, drivers, runtimes, compilers. Native machine code for arm64 and x64; Windows first, then Linux and macOS. No VM, no runtime beyond a few hundred lines of entry code, freestanding builds for kernels.
- **Modern surface just short of an interpreted language**: local type inference, algebraic data types with exhaustive pattern matching, monomorphized generics with trait bounds, optionals, errors as values with payloads, closures, `بعدين` (defer), slices, iterators, modules, string interpolation, named arguments.
- **A C++ replacement, not a C++ replica**: value semantics, no class hierarchies, no exceptions, no copy constructors, traits instead of virtual functions, explicit allocators instead of global `new`.
- **Self-hosting from the first year**: a strict subset عين-٠ (Part 6) is small enough for a ~6k-line Python compiler that emits arm64 Windows PE files directly, and expressive enough to write the reference compiler in.

## 3. Non-goals

- Garbage collection, automatic reference counting, or a runtime scheduler — never.
- A full borrow checker in year one (an additive local checker is planned; Part 4 §9).
- Runtime type information, `dynamic_cast`, class inheritance, function overloading, macros, variadic generics, specialization, higher-kinded types.
- Compatibility with Arabic-script languages other than Egyptian for keywords. Identifiers may be any Arabic (or Latin) word.
- Bidi-perfect rendering in editors that do not implement the Unicode Bidirectional Algorithm. The formatter and the VS Code extension are part of the deliverable precisely because most editors get this wrong.

## 4. How the design was chosen

Three proposals (linguist-first, systems-first, modern-ergonomics-first) and a lead sketch were scored by a three-judge panel. The linguist proposal won on aggregate and is the backbone for keywords and RTL discipline; the systems proposal supplies the bootstrap subset, layout and ABI; the modern proposal supplies the year-two ownership plan, traits, iterators and the string-interpolation lowering. Every place where the judges disagreed is decided in Part 2 (keyword table, "rationale" column) or Part 4, with the reason recorded.

The guiding rule for ties: **one keyword per construct.** The only accepted spelling aliases are `ولا` → `والا`, `مافيش` → `مفيش` and `برا` → `بره` (Part 2 §2.2) — the three keywords Egyptians spell two ways with different letters, not different diacritics; every other orthographic variance is absorbed by the normalization table (§5.5), not by synonyms.

## 5. The RTL and Unicode story

### 5.1 Logical order is the truth

A source file is UTF-8 (an initial BOM is ignored). The compiler reads bytes in logical (typing) order and never looks at glyph positions. Every line of a `.عين` file is an RTL paragraph; how it *looks* is the editor's job. All grammar in Part 3 is stated in logical order: "the return type follows the colon" means it is typed after the colon, which in a correct RTL rendering appears to its left.

### 5.2 Bidi mirroring and why the symbol set looks like this

Unicode mirrors the glyphs of paired characters inside RTL runs: `( ) [ ] { } < > ≤ ≥`. You type an *opening* bracket and see an opening bracket facing the reading direction; nested brackets nest correctly. The consequences drove four decisions:

| Problem | Decision |
|---|---|
| `>=` renders as `=<` in an RTL run (`>` mirrors, `=` does not); `!=` renders as `=!`. | Canonical comparison operators are the single code points `≤ ≥ ≠`. The ASCII digraphs `<= >= !=` are accepted and rewritten by the formatter. `== < >` are unchanged. |
| `->` and `=>` render as `-<` / `=<` in renderers that mirror and as arrows pointing the wrong way in those that do not. | There is **no arrow token** in the grammar. Return types follow a colon (`دالة ف(س: ص٣٢): ص٣٢`); match arms use the spoken particle `يبقى`; closures are written `دالة(س) = س * ٢`. |
| Nested `< >` generics inside RTL text with Latin FFI names is the worst rendering case, and `أ < ب > (ج)` is a genuine parse ambiguity. | Generics use `[ ]`: `قايمة[نص]`, `دالة أكبر[ت: مقارن](أ: ت، ب: ت): ت`. `<` and `>` are comparison only. |
| A line that starts with a Latin token (`@اسم("WriteFile")`, `0x1F`) is rendered LTR by naive editors. | The formatter emits one RLM (U+200F) at the start of such lines; `@اسم("…")` keeps every Latin symbol name inside a string literal so the identifier on the line stays Arabic. |

Prefix type sigils (`[]ت`, `[٨]ت`, `*ت`, `&ت`) are typed before the type name and therefore appear to its right in RTL, reading naturally as "a slice of ت", "a pointer to ت". The postfix `؟` (U+061F, an Arabic-script character of bidi class AL) stays glued to the type in the RTL run: `عدد؟`, `*ملف؟`.

### 5.3 Digits

- Integer and float literals may use Western digits `0–9` or Arabic-Indic digits `٠–٩` (U+0660–U+0669) — the two scripts an Egyptian keyboard produces. A single literal never mixes scripts (`١٢3` is an error — it is always a typo). The Extended Arabic-Indic block `۰–۹` (U+06F0–U+06F9, Persian/Urdu) is rejected outside strings and comments with a fix-it: it has a different bidi class (EN) from `٠–٩` (AN), so a signed literal would render differently depending on which "Arabic" digits were typed, and no Egyptian keyboard emits it.
- Digits render left-to-right inside RTL text, which is what every Egyptian newspaper reader expects: the most significant digit is typed first and appears leftmost. The unary `-` is a separate token; the VS Code extension isolates each token, so `-١٢` and `-12` render alike there. Other editors may place the sign on either side of the run — an editor problem the tooling budget (§5.7) exists for.
- Decimal separator: `.` with either script, or `٫` (U+066B) between Arabic-Indic digits. Grouping: `_` only. The Arabic thousands separator `٬` (U+066C) is **rejected** because it is visually identical to the argument separator `،`.
  *Decision:* `٫` is kept although it is nearly as confusable with `،` as `٬` is, because `٣٫١٤` is how Egyptian schoolbooks print a decimal and refusing it would be the "hostile" behaviour §5.5 rejects. The mitigations: a `٫` must be immediately followed by a digit (the diagnostic asks «قصدك `،`؟»), the formatter always writes a space after `،`, and `عين افحص` warns on a `٫` inside an argument list that is not surrounded by digits.
- Radix prefixes are ASCII only: `0x1F`, `0b1010`, `0o17`, with ASCII digits after them (an RTL run containing `0x` followed by Arabic-Indic digits is unreadable).
- The formatter never rewrites digit script; a project lint may.

### 5.4 Punctuation

Arabic forms are canonical, ASCII forms are accepted (keyboard layouts differ), and the formatter rewrites to the Arabic forms:

| Role | Canonical | Accepted |
|---|---|---|
| separator (arguments, fields, arms, patterns) | `،` U+060C | `,` |
| statement separator on one line | `؛` U+061B | `;` |
| optional type / propagate | `؟` U+061F | `?` |
| comparisons | `≤ ≥ ≠` | `<= >= !=` |

`:` `.` `..` `..=` `=` `@` `_` and the brackets are ASCII and bidi-neutral.

### 5.5 Normalization (summary; the full table is Part 2 §2)

Egyptian orthography is not standardized: `رجّع/رجع`, `أكتب/اكتب`, `على/علي`, `قائمة/قايمة`, `مسؤوليتي/مسئوليتي` are the same word on different days. Refusing to compile over a hamza is hostile, so identifiers **and keywords** are looked up after a fixed, documented fold: strip tashkeel and tatweel, fold hamza carriers (`أ إ آ ٱ → ا`, `ؤ → و`, `ئ → ي`, standalone `ء` dropped), `ى → ي`, Persian `ک ی ھ → ك ي ه`, decompose Arabic Presentation Forms, and fold Arabic-Indic digits to ASCII inside identifiers. `ة` and `ه` stay **distinct** in identifiers (folding them merges different words); the keyword table accepts `داله` for `دالة` and `صفه` for `صفة`. Because `على` and the given name `علي` fold to the same key, `على` is a *contextual* keyword (Part 2 §2.2) and `علي` is a legal name. The compiler keeps the first-seen spelling of every identifier for diagnostics; `عين نسّق` (the formatter) flags non-canonical spellings.

### 5.6 Bidi control characters (Trojan Source)

U+200E/U+200F (LRM/RLM) are whitespace outside string literals. The explicit embeddings, overrides and isolates U+202A–U+202E and U+2066–U+2069 are **rejected everywhere in a source file** — including comments and string literals, which is where Trojan-Source attacks live. A string that genuinely needs one uses the escape `\u{202E}`.

### 5.7 Editor and tooling commitments

Every proposal named editor support as adoption risk number one, and it is not a compiler problem, so it is budgeted separately and ships with stage 1:

- `عين نسّق` — the formatter ("format", as every Egyptian office says `نسّق الملف`): canonical punctuation, `≤ ≥ ≠`, canonical keyword spelling (with shadda on `رجّع كمّل طبّق`, and `والا مفيش بره` for their aliases), a space after every `،`, one extern parameter per line, RLM on Latin-leading lines, removal of stray bidi marks, and `و X` for an attached `وX` that names nothing.
- A VS Code extension that renders `.عين` files as RTL paragraphs with per-token isolates and mirrored brackets; the language server renders diagnostics in logical order wrapped in U+2066–U+2069 isolates.
- Compiler diagnostics are Egyptian: `ناقصك: مثلث، نقطة` ("you are missing: triangle, point"). That comma is a **rule**, not an illustration — it and the rest of the message-shape rules are in Part 4 §22.1. The pronoun `ده/دي` in messages is chosen from a small gender table of type-name endings; `دي` is never a keyword.

*Decision (stage 1):* the formatter has been written, and these are the rules that were decided while writing it. All of them are measured off the repository, not invented:

- **Four spaces per level, and one level per line no matter how many brackets open.** `ده.القايمة.ضيف(حاجة {` gives one level, not two.
- **A line that continues the previous statement (Part 2 §8) keeps its original indent** — continuation alignment is the author's call, and no single rule reproduces every shape already in the tree. **And a bracket that opens on a continuation line takes the level of the statement's first line**, otherwise a two-line function header adds a level to the whole body.
- **A trailing comment stays in its original column** — aligned comment columns are a deliberate style.
- **Line endings are preserved**: a CRLF file stays CRLF.
- **An `RLM` is inserted at the start of any line whose first strong character is Latin** — "strong" means bidi class L versus R and AL; brackets, digits, spaces, `@` and the backtick are all neutral, so `@اسم("WriteFile")` gets **no** mark (its first strong character is the `ا` of `اسم`) while a doc comment opening with a Latin name does. The mark itself counts as **zero width** in all column and indent arithmetic.
- **The spacing rules are extracted, not invented** (613 adjacent token pairs across the repository, 599 of them unanimous). The four genuinely contested pairs became four rules: a `|` right after `والا` opens an error binding and stays attached, otherwise it takes spaces; `؛` takes spaces as a statement separator but none before it in an array repeat count (`[٠؛ ٨]`); a `]` that closes a **type prefix** (`[]بايت`) attaches to the type, an indexing `]` does not; and the space goes **after** `،`, never before.
- **Token-gluing guard:** when the spacing rule says "no space" but the two tokens would glue into one longer token (`.` and `..` → `...`), the formatter inserts a space anyway. The formatter never changes the token stream.
- **`و X` is split very conservatively:** only when the token is an identifier whose original spelling starts with `و`, **and** the previous token on the line ends a value, **and** `وX` is bound nowhere in the file, **and** `X` is bound somewhere in it. The real rule needs name resolution and the formatter is not a checker, so the approximation is deliberately biased towards splitting less.
- **`بره` declarations get one parameter per line** when there are two or more; a trailing comma is left exactly as found (adding or removing one changes the token stream), and `)` moves to its own line only when the source already had a trailing comma.

*And what the formatter deliberately does not do:* flag non-canonical (Classical) spelling (§5.5, §6) — "flag" means warn, and that belongs in `عين افحص`, not in a rewriter, because `راس`/`رأس` are **identifiers** and rewriting an identifier needs name resolution; align `:` or `=` into columns (the repository does not, and the spec does not ask); wrap long lines (that needs a syntax tree, not a token stream); and format **inside** interpolation holes (`"{س+١}"` is left alone — an interpolated string is one token).

## 6. Naming conventions

- Words are separated by `_`. Arabic has no letter case, so there is no camelCase and no ALL_CAPS for constants.
- Types are nouns (`قايمة`, `قاموس`, `ملف`); functions are Egyptian imperatives (`ضيف`, `شيل`, `افتح`); predicates are present-tense verbs or adjectives (`يبدأ_ب`, `موجود`, `مفيش_فيه`); error types are `مشكلة_…`; generic parameters are single letters (`ت` type, `غ` error, `م` key, `ق` value).
- The canonical spelling is the Egyptian one, hamza and all: `راس` (not `رأس`), `اقرا` (not `اقرأ`), `املا`, `يبدأ_ب` (no tatweel — the fold strips it anyway). The formatter flags the MSA spellings as non-canonical.
- Library names are gender-invariant labels, not adjectives that agree: the constructor of every type is `جديد` (`قايمة[ت].جديد(مخ)`, `مسودة.جديد(مخ)`, `نقطة.جديد(…)`), never `جديدة`, so generic code can name one associated function.
- Never `get_`/`set_` prefixes; a field is read as a field. A word that the language already uses is never reused for something else: `نضّف` is the destructor hook only (trimming is `قلّم`), `فاضي` is the unit type only, `اجمع` is `+` only (folding is `راكم`).
- Parameter and field names are identifiers and are checked against the keyword table like any other (so `من`, `لحد`, `في` are never parameter names — the core library's signatures are part of the golden tests).
- Latin identifiers are legal (case-sensitive) but reserved by convention for FFI; the preferred style is an Arabic name with `@اسم("WriteFile")`.

## 7. Document map

| Part | Contents |
|---|---|
| 02-lexical.md | Identifiers, normalization table, literals, comments, operators, statement termination, the complete keyword table |
| 03-grammar.md | EBNF, precedence, parsing notes, how ambiguities are avoided |
| 04-semantics.md | Types, integers, conversions, memory model, defer, unsafe, layout and ABI, FFI, modules, entry point, evaluation order |
| 05-samples.md | One complete snippet per feature, with expected output |
| 06-bootstrap-subset.md | The exact عين-٠ subset and its machine-code lowering |
| 07-stdlib-core.md | Egyptian names and signatures of the core library |
