# عين — Part 2: Lexical Structure

The lexer operates on logical-order UTF-8 and produces tokens: identifiers, keywords, literals, punctuation/operators, and statement-terminating newlines. It never inspects glyph positions.

## 1. Source text

- Encoding UTF-8; an initial BOM (U+FEFF) is skipped. Any other invalid UTF-8 is a lexical error.
- A `#!` on the very first line is ignored (scripts run through `عين شغّل`).
- Newline (LF, or CRLF) is a token `NL` that may terminate a statement (§8).
- Every invisible, spacing or combining code point the lexer may meet has exactly one treatment, given in the table below. "Content" means the code point is kept verbatim inside a string, character or byte literal. Inside a comment everything is content too, except the **rejected everywhere** row.

| Code point(s) | Outside literals | Inside literals |
|---|---|---|
| U+0009, U+000A, U+000D, U+0020, U+00A0, U+2000–U+200A, U+202F (narrow no-break space), U+205F, U+3000 | whitespace | content |
| U+200E LRM, U+200F RLM | whitespace (the formatter emits an RLM at the start of a line that begins with a Latin token) | content, with a lint warning — write `\u{200F}` to say you mean it (two strings that render identically must not compare unequal by accident) |
| U+200C ZWNJ, U+200D ZWJ | whitespace: a token separator, never part of an identifier (`خلي‌س` is `خلي` `س`, not the identifier `خليس`) | content |
| U+2060 word joiner, U+00AD soft hyphen, U+FEFF anywhere but offset 0 | rejected | content |
| U+202A–U+202E (embeddings/overrides), U+2066–U+2069 (isolates), U+061C (Arabic letter mark) | **rejected everywhere**, comments and literals included (Trojan Source); a string that needs one uses `\u{202E}` | — |
| U+FD3E, U+FD3F (ornate parentheses) | rejected | content |
| U+0640 tatweel | stripped inside an identifier (§2.1); rejected between tokens | content |
| Arabic combining marks of category Mn in U+064B–U+065F, U+0670, U+06D6–U+06ED | stripped inside an identifier (§2.1); rejected between tokens | content |
| U+06DD, U+06DE, U+06E9 (Quranic symbols) | rejected | content |
| U+06F0–U+06F9 (Extended Arabic-Indic digits) | rejected, with the fix-it «أرقام فارسية: استخدم ٠–٩ أو 0–9» | content |

## 2. Identifiers and normalization

**Scanning.** At a code point of class `IdRaw` the lexer takes the longest run of `IdRaw` code points as one raw token, applies the fold of §2.1, and then classifies the folded text as a keyword or an identifier.

| Class | Code points |
|---|---|
| `IdRaw` (raw scan) | `IdStart` ∪ `IdCont` ∪ hamza U+0621 ∪ tatweel U+0640 ∪ the Mn combining marks of §1 ∪ Arabic Presentation Forms U+FB50–U+FDFF, U+FE70–U+FEFE ∪ Arabic-Indic digits U+0660–U+0669 |
| `IdStart` (after folding) | Arabic letters U+0622–U+063A, U+0641–U+064A, U+066E–U+066F, U+0671–U+06D3, U+06FA–U+06FF, Arabic Supplement U+0750–U+077F; Latin `A–Z a–z`; `_` |
| `IdCont` (after folding) | `IdStart` plus ASCII digits `0–9` |

An identifier is a raw token whose folded form matches `IdStart IdCont*`. A raw token whose folded form is empty (`ـــ`, a lone `ء`) or starts with a digit is a lexical error («اسم فاضي بعد التطبيع»). `_` alone is not an identifier; it is the wildcard/discard token. A raw token that begins with a decimal digit is scanned as a numeric literal instead (§3).

### 2.1 Normalization table

Applied to every identifier **and** to every keyword before lookup. The compiler stores the first-seen spelling of each identifier for diagnostics; all comparisons use the folded key.

| Step | Rule | Why |
|---|---|---|
| 1 | Arabic Presentation Forms-A/B (U+FB50–U+FDFF, U+FE70–U+FEFE) are decomposed to their base letters. No other compatibility normalization (no general NFKC). | Copy-paste from PDFs and old documents produces presentation forms. General NFKC touches ligatures and symbols in surprising ways, so the fold is a fixed, documented table instead. |
| 2 | Strip the combining marks U+064B–U+065F (tashkeel, including the combining hamza/madda U+0653–U+0655 and the marks U+0656–U+065F), U+0670 (superscript alef), the Mn marks in U+06D6–U+06ED, and tatweel U+0640. | Egyptians never type diacritics consistently. `رجّع` and `رجع` are the same token; the shadda in the canonical spelling is documentation, not data. |
| 3 | Hamza carriers: `أ إ آ ٱ → ا`; `ؤ → و`; `ئ → ي`; a standalone `ء` (U+0621) is dropped. | `انا/أنا`, `اكتب/أكتب`, `قائمة/قايمة` are the same word. |
| 4 | `ى` (alef maqṣūra) → `ي` in every position. | Cairo keyboards and habit write final `ي` as `ى` (`على/علي`). |
| 5 | Persian/Urdu forms `ک → ك`, `ی → ي`, `ھ → ه`. `گ پ چ ژ ڤ` are kept as distinct letters (loanwords: `ڤولت`). | Non-Egyptian keyboards and IMEs. |
| 6 | `ة` and `ه` stay **distinct** in identifiers. For keyword lookup only, a final `ه` is also tried as `ة` (so `داله` finds `دالة` and `صفه` finds `صفة`) and a final `ة` as `ه` (so `برة` finds `بره` and `فية` finds `فيه`). The compiler warns when two identifiers in one scope differ only by `ة/ه`. | Folding merges different words (`فتحة/فتحه`, `ملفة/ملفه`). Keyword lookup can afford to be forgiving because only `دالة` and `صفة` end in `ة` and only `بره` and `فيه` end in `ه`. Prelude names are ordinary identifiers and get no such forgiveness: `قايمه` is not `قايمة` (the same-scope `ة/ه` warning catches the typo). |
| 7 | Arabic-Indic digits `٠–٩` (U+0660–U+0669) → `0–9` **inside identifiers**. | `ص٣٢` and `ص32` are the same type name. |

*Decision (stage 1):* **the limits of step 1.** "decompose to their base letters" is a general sentence; what is guaranteed is exactly this: the whole of presentation-forms block B (U+FE70–U+FEFC), and the **isolated-letter** forms of block A (U+FB50–U+FBFF). The composed ligatures in U+FD00–U+FDFF — `ﷲ` and friends — decompose to more than one letter and can yield text that is not a valid name, so they are left as they are. Any implementation must decompose the first range exactly; anything beyond that is optional and enters the name unchanged.

*Decision (stage 0):* **step 7 governs the built-in type table.** "`ص٣٢` and `ص32` are the same type name" is not just a note about identifiers: it means the **built-in type table must be keyed by the folded key, not by the spelling**. The difference shows up on the first line of code that looks a type up, and an implementation keyed by spelling will not find `ص٣٢` written with Arabic-Indic digits.

Keywords whose folded form differs from the canonical spelling: `رجّع → رجع`, `كمّل → كمل`, `طبّق → طبق`, `يبقى → يبقي`, `والا` (from `وإلا`), `أو → او`, `أي → اي`, `على → علي`. `مسؤوليتي` has three folded keys, all of which the lexer accepts as the keyword: `مسووليتي` (from `مسؤوليتي`), `مسيوليتي` (from `مسئوليتي`) and `مسوليتي`. The formatter always writes the canonical spelling.

When an identifier folds to the key of a keyword, the diagnostic names the keyword and suggests a trailing underscore: «`او` كلمة محجوزة (`أو`)؛ استخدم `او_`». `عين افحص` warns on the single-letter identifiers `ا`/`أ` (they are one name, and at code size indistinguishable from `١` and `|`).

Latin identifiers are case-sensitive. Mixing scripts inside one identifier (`buf_مؤقت`) is legal; the linter warns.

### 2.2 Reserved words

The 41 keywords in §9 (39 reserved words plus the two contextual keywords `طول ما` and `على`) cannot be used as identifiers anywhere — not as variables, fields, parameters, methods or labels; the core library's own signatures are compiled as part of the golden tests so that no library parameter is ever named `من` or `لحد`. Three words are *contextual*:

- `طول` is the `while` keyword only when immediately followed by `ما` on the same line (the lexer merges the pair into one `WHILE` token), so `.طول` and `خلي طول = ٥` remain legal.
- `على` is a keyword only in two places: immediately followed by `مسؤوليتي` on the same line (the lexer merges the pair into one `UNSAFE` token, exactly like `طول ما`), and as the word that introduces the target type in a `طبّق` header (`طبّق [صفة] على نوع`), where the parser recognizes it. Everywhere else it is an ordinary identifier, so `علي` — the commonest Egyptian given name, which folds to the same key — is a legal variable and field name.
- `مشكلة` is an ordinary prelude name that the parser recognizes only in the fixed sequence `بعدين لو مشكلة` (Part 3 §3).

The spelling aliases `ولا` (→ `والا`), `مافيش` (→ `مفيش`) and `برا` (→ `بره`) are reserved as well; the formatter rewrites them to the canonical spelling. Built-in type names (`ص٣٢`, `نص`, …) and prelude names (`اطبع`, `قايمة`, …) are ordinary identifiers pre-declared in the universe scope and may be shadowed.

*Decision (stage 0):* the second half of `على مسؤوليتي` is **reserved on its own**. `على` is contextual and `علي` stays a name, but a bare `مسؤوليتي` — in all three folded spellings `مسووليتي`/`مسيوليتي`/`مسوليتي` — may not be an identifier, so `حط مسؤوليتي = ٥` is «`مسؤوليتي` كلمة محجوزة (`على مسؤوليتي`)؛ استخدم `مسؤوليتي_`» instead of a confusing parse error. That is why the count in this section reads *39 reserved words* (the 38 plain words plus the merged `على مسؤوليتي`) *plus the two contextual keywords* `طول ما` and `على` = 41.

## 3. Numeric literals

```
INT    = DEC | HEX | BIN | OCT
DEC    = DIGITS                         (* one digit script per literal; "_" allowed between digits *)
HEX    = "0x" ASCII_HEX { ASCII_HEX | "_" }
BIN    = "0b" ("0"|"1") { "0"|"1"|"_" }
OCT    = "0o" ("0".."7") { "0".."7"|"_" }
FLOAT  = DIGITS ( "." | "٫" ) DIGITS [ EXP ] | DIGITS EXP
EXP    = ("e"|"E") ["+"|"-"] DIGITS
```

- `DIGITS` is one or more digits from a single script: Western `0–9` or Arabic-Indic `٠–٩` (Part 1 §5.3). One literal uses one script throughout, exponent digits included (`١٫٥e١٠`, `1.5e10`; `١٫٥e10` is an error). Extended Arabic-Indic digits are rejected (§1).
- `٫` (U+066B) is accepted only between two Arabic-Indic digits; `.` is accepted with either script. A `٫` or `.` that is not followed by a digit is not part of the literal: `١..٣` lexes as `١` `..` `٣`, and `١٫` followed by anything else is the lexical error «بعد `٫` لازم رقم — قصدك `،`؟».
- **Token priority.** At a decimal digit the lexer always tries a numeric literal first, longest match, so `0x1F` is one `HEX` token (never `0` then the identifier `x1F`) and `1.5e10` is one `FLOAT` (never `1.5` then `e10`). A digit immediately followed by an identifier character that cannot continue the literal (`١٢س`) is an error, not two tokens.
- **After `.`** — when the previous token is the member-access `.`, the lexer produces a bare `INT` and never a `FLOAT`, so `زوج.٠.١` (element 1 of element 0) is `زوج` `.` `٠` `.` `١`.
- The `0x`/`0b`/`0o` prefixes and hex digits `a–f`/`A–F` are ASCII only.
- Literals have no type suffix. An integer literal is an *untyped integer*: it adopts the type demanded by context and defaults to `ص٦٤`; it must fit the adopted type (`خلي س: ط٨ = ٣٠٠` is a compile error). A float literal adopts `ع٣٢` or `ع٦٤` from context, defaulting to `ع٦٤`.
- A leading `-` is the unary minus operator, not part of the literal. A `-` applied directly to an untyped literal is folded before the range check, so `-٩٢٢٣٣٧٢٠٣٦٨٥٤٧٧٥٨٠٨` is a valid `ص٦٤` (its MIN) although the positive literal alone would not fit.

Examples: `٤٢` `42` `١_٠٠٠_٠٠٠` `0xFF_FF` `0b1010` `٣٫١٤` `3.14` `1.5e10` `١٫٥e١٠`.

*Decision (stage 1, tightened 2026-10-13):* **a float literal is correctly rounded.** Its value is the `ع٦٤` nearest to the decimal number **exactly as written** (every digit and the exponent), ties to even; anything above every `ع٦٤` is infinity, anything below half the smallest subnormal is zero. So `1.7976931348623157e308`, `0.1`, `1.5e300`, `4503599627370495.5` and `123456789012345678901234567890.0` all produce exactly the bits `strtod` produces — no digit is dropped or rounded along the way: the lexer computes with a big integer (a `numerator / denominator` fraction and long division), not by multiplying by a power of ten in floating point (which was off by an ulp for more than half of the literals with many digits or a large exponent). When the context types the literal `ع٣٢` (a binding, parameter or field of type `ع٣٢`, or `… زي ع٣٢` applied to the literal itself) its value is the `ع٣٢` nearest to the written number **directly** — one rounding from the decimal, not decimal → `ع٦٤` → `ع٣٢` (rounding twice is wrong when the `ع٦٤` lands exactly halfway between two `ع٣٢` values). Without this rule every implementation invents its own behaviour and the same source yields different values. (Stage 0 uses Python's `float()` for `ع٦٤` — the same value — and narrows to `ع٣٢` with a second rounding.)

## 4. Character, byte and string literals

| Form | Token | Type | Notes |
|---|---|---|---|
| `'ح'` | `CHAR` | `حرف` | one Unicode scalar value |
| `ب'a'` | `BYTE` | `بايت` | one ASCII character or one escape (`ب'\n'`, `ب'\xFF'`) |
| `"…"` | `STRING` / `ISTRING` | `نص` | UTF-8, no raw newlines; escapes active; interpolation active (§4.1) |
| `خام"…"` | `STRING` | `نص` | raw: no escapes, no interpolation (`خام"C:\Users\منى"`) |
| `"""` … `"""` | `STRING` / `ISTRING` | `نص` | multi-line; see the three rules below; escapes and interpolation active |
| `سي"…"` | `CSTRING` | `*ثابت بايت` | NUL-terminated for FFI; escapes active (including `\xNN`); no interpolation |
| `ب"…"` | `BSTRING` | `[]ثابت بايت` | byte string with static lifetime; escapes active (including `\xNN`); no interpolation; the bytes need not be valid UTF-8 |

Escapes: `\n \t \r \0 \\ \" \' \u{06D2}` (`\u{…}` takes 1–6 ASCII hex digits and encodes as UTF-8) and, only inside `ب'…'`, `سي"…"` and `ب"…"`, the raw byte `\xNN` (two ASCII hex digits). `\xNN` is rejected inside `"…"`, which must stay valid UTF-8. Braces are escaped by doubling (`{{` `}}`); there is no `\{`. And an example, because this is the first thing anyone printing code runs into: `اطبع("الهيكل {{ س: {س} }}")` with `س = ٣` prints `الهيكل { س: 3 }`. A **raw** control character (U+0000–U+001F except tab and line ends, and U+007F) is rejected inside `"…"`, `"""…"""`, `ب"…"` and `سي"…"` (2026-09-21, ط-٨): it does not show in an editor and usually came from a paste -- write it as an escape (`\0`, `\u{1B}`, `\xNN`). `خام"…"` stays verbatim.

**`STRING` versus `ISTRING`.** A `"…"` or `"""…"""` literal containing no unescaped `{` is a `STRING`; one containing at least one interpolation is an `ISTRING`. Only `STRING` may appear in a pattern, an attribute argument, or after `بره`; an `ISTRING` there is rejected with «النص ده فيه {…}، ومش مسموح هنا».

*Decision (stage 0):* the braces of a `\u{…}` escape belong to the escape, not to interpolation: the lexer consumes `\u{`, the hex digits and `}` as one unit before it looks for `{`, so `"\u{0639}ين"` is a plain `STRING` whose value is `عين`, and `{{`/`}}` are likewise consumed as escapes. Only a `{` that survives escape processing opens an interpolation hole.

**Multi-line strings.** For `"""` … `"""`: (1) a newline immediately after the opening `"""` is dropped; (2) the indentation of the line that holds the closing `"""` is the reference — that many leading whitespace characters are removed from every inner line, and a line with less indentation is an error; (3) the newline before the closing `"""` is kept. So

```
    خلي طويل = """
        سطر أول
        سطر تاني
        """
```

is `"سطر أول\nسطر تاني\n"`. A `{…}` interpolation inside a multi-line string may not span lines.

### 4.1 Interpolation

Inside `"…"` and `"""…"""`, `{تعبير}` inserts a value and `{تعبير:مواصفة}` inserts it with a format specification; `{{` and `}}` are literal braces. The lexer emits an `ISTRING` token holding the literal pieces and the source text of each expression, which the parser re-lexes and parses as ordinary expressions (they may contain nested strings, calls and `؟`). An error inside a hole carries a note saying that `{` opens an expression in **any** string and that a literal brace is `{{` (ط-١٥).

**Finding the end of the expression and the format specification.** Starting after the opening `{`, the lexer scans forward keeping a depth count of `(` `[` `{` (decremented by `)` `]` `}`) and skipping over nested string, character and byte literals entirely (their contents never count). The expression ends at the first `}` at depth zero; the format specification, if any, begins at the first `:` at depth zero. So `{ف(اسم: ٣)}` has no specification, `{س زي ط٣٢:٠٤X}` and `{ف("أ:ب")}` do what they look like, and a cast to a function-pointer type must be parenthesized because its `:` sits at depth zero: `{(م زي دالة(): فاضي)}`. An interpolation expression may not begin with `{` (that is a literal brace), so a bare block must be parenthesized: `{({ خلي ت = س * ٢؛ ت })}`. *Decision (stage 0):* that first-character rule is the **only** restriction — a `لو`, `شوف` or `لف` expression begins with a keyword, not with `{`, so `{لو س { أ } والا { ب }}` is legal as written; the depth count of the previous paragraph carries the scanner over the branch braces. The parentheses in `{(لو س { أ } والا { ب })}` are optional and are what the formatter writes.

The format specification `مواصفة` is `[fill][align][width][.precision][radix][ع]`:

| Item | Meaning |
|---|---|
| `٠` / `0` fill, then width: `{س:٠٤}` | zero-pad to width 4 |
| `<` `>` `^` then width: `{س:>٦}` | align left / right / centre in the field (logical order) |
| `.٢` | 2 fraction digits for floats (rounded to nearest, ties to even, on the exact binary value — the same digits as C's `printf("%.2f")`) |
| `x` `X` `b` `o` | hexadecimal (lower/upper), binary, octal for integers |
| `ع` | render digits as Arabic-Indic `٠–٩`. Without it digits come out Latin `0–9`, even when the expression itself is written with Arabic digits: `اطبع("{٢ + ٢}")` prints `4` and `{٢ + ٢:ع}` prints `٤` -- output is often read by other programs, so the default is the one everything understands (ط-١٣) |

*Decision (stage 1):* **how a float is rendered.** The table above defines `.ن` and `ع` and nothing else; this is what fixes the rest:

- **The default form `{س}`** is plain decimal when the decimal exponent falls in `[-٤، ١٦)`, and scientific otherwise. So `5.0`, `0.0001` and `1000000000000000.0` are decimal, and `1e-05`, `1e+16`, `1.7976931348623157e+308` and `5e-324` are scientific. The bounds are deliberate: they are exactly the bounds of Python's `repr`, which makes a comparison against any other implementation a string-for-string comparison with no "acceptable rounding".
- **The decimal form always has at least one digit after the point** (`5.0`, not `5`), so a float stays distinguishable from an integer in the output.
- **The scientific form always writes the exponent with a sign and at least two digits**: `e+16`, `e-05`, `e+308`.
- **The digits are the shortest representation that round-trips** (the Dragon4 rule): the fewest decimal digits such that reading them back gives exactly the same `ع٦٤`.
- **The special values are written in Arabic**: `لانهاية`, `-لانهاية` and `مش رقم`, on the same rule that gives `صح`/`غلط`. `مش رقم` is two words on purpose: no parse produces it, so it need not be one word. (`ع٦٤.من_نص` reads them exactly as they are written — Part 7 §3.)
- **The `ع` flag converts the decimal separator too, not only the digits**: `{إجمالي:.٢ع}` yields `٤٢٧٧٫٥٧` with `٫` (U+066B), not `.`. The minus sign stays ASCII `-` and the exponent letter stays `e`. `ع` together with `x` is a diagnostic (`arabic-with-hex`), because the digits `a`–`f` have no Arabic-Indic forms.
- **`.ن` is accepted from `٠` to `٩٩٩`**; beyond that it is a diagnostic (`precision-too-large`). The limit exists because the formatting buffer lives on the stack and its size must be known at compile time; in practice `١٠٧٤` is the last possibly-non-zero digit of any `ع٦٤`, so 999 is generous.

Interpolation is lowered at compile time into builder calls through each argument's `مطبوع` implementation (Part 4 §12); it never allocates on its own. In عين-٠ only `{تعبير}` and `{تعبير:x}` are supported, for integers (every integer type, `مقاس` and `فرق` included), `نص`, `حرف`, `منطقي` and pointers. *Decision (stage 0):* in عين-٠ an `ISTRING` is accepted **only as the direct argument of `اطبع`, `اكتب` or `اطبع_خطأ`** (Part 6 §2.10), because its lowering writes straight into that call's output buffer and there is no `مسودة`-backed lowering to bind the result to a `نص`; an `ISTRING` anywhere else — a `خلي` initializer, a `رجّع`, an argument of any other call, or nested inside another interpolation hole — is «الاستيفاء في عين-٠ بس جوه `اطبع`/`اكتب`/`اطبع_خطأ`». Build such a string with `مسودة` instead. Plain `STRING` literals nested inside a hole (`{ف("أ")}`) are of course fine.

*Decision (stage 0):* **`اطبع` gathers every piece before it writes a byte.** Each literal chunk and each interpolated value is turned into a `{pointer, length}` pair **before** any write happens, and the write then happens once. So a trap in the middle of evaluating an interpolated value **does not** print a half line. This is observable behaviour — exit-code tests depend on it — not an implementation detail.

## 5. Comments

- `//` to end of line; `///` documents the following declaration; `//!` documents the enclosing file (module).
- `/* … */` block comments nest.
- `#` is **not** a comment character.

## 6. Punctuation and operators

Tokens, in logical order. Where an Arabic form is canonical, the ASCII form is accepted and the formatter rewrites it.

| Token(s) | Role |
|---|---|
| `،` (`,`) `؛` (`;`) `؟` (`?`) `:` `.` `..` `..=` `=` `@` `_` `\|` | separators, optional/propagate, annotation, member, range, assignment, attribute/builtin, wildcard, pattern alternative / catch binding |
| `( ) [ ] { }` | grouping, index/generics/arrays, blocks |
| `+ - * / %` | arithmetic (trap on overflow) |
| `+% -% *%` | wrapping arithmetic |
| `+\| -\| *\|` | saturating arithmetic |
| `& \| ^ ~ << >>` | bitwise |
| `== ≠ (!=) < > ≤ (<=) ≥ (>=)` | comparison |
| `= += -= *= /= %= &= \|= ^= <<= >>=` | assignment (statements only) |
| `&` `*` (prefix) | address-of, dereference |
| `...` | C varargs marker in `بره` declarations |

Word operators: `و` `أو` `مش` (logical; `مش` binds just below the comparisons, so `مش س == ص` negates the whole comparison — Part 3 §6), `زي` (cast), `والا` (or-else), `يبقى` (arm). `&&`, `||` and `!` are **not** accepted as aliases (`!` appears only inside `!=`).

**`و` must be whitespace-separated.** Every Egyptian writes `و` attached to the next word (`وبعدين`, `ولو`), and the lexer cannot know that `وص` in `س وص` means `و ص` rather than a name. The rules that soften this: the parser, on meeting an identifier that begins with `و` where no expression may start (`لو أ وب {`), reports «قصدك `أ و ب`؟»; the checker gives the same hint when `وX` does not resolve but `X` does, or when `وX` resolves to something that is not `منطقي` in a boolean position; and the formatter rewrites `وX` to `و X` whenever `X` resolves and `وX` does not. Tutorial material should warn about the habit in its first chapter.

## 7. Multi-word keywords

The lexer merges `طول ما` into one `WHILE` token and `على مسؤوليتي` into one `UNSAFE` token (any whitespace between the words, same line). All other multi-word forms (`لحد ما`, `والا لو`, `بعدين لو مشكلة`, `لو فيه`, `طول ما فيه`, `هات من`) are sequences of tokens recognized by the parser.

## 8. Statement termination

Statements are newline-terminated. A `NL` token ends the current statement **unless**:

1. the innermost unclosed bracket is `(` or `[` — newlines there are plain whitespace. The lexer keeps a *stack* of open brackets: a `{` opened inside a `(` or `[` restores statement mode until its matching `}`, so a multi-line closure, `شوف`, `لو` or `على مسؤوليتي` block written inside an argument list keeps its statement terminators; or
2. the last token on the line is a binary operator (symbolic, or one of the words `و أو زي والا`), a prefix `مش`, `،`, `=` (or a compound assignment), `:`, `يبقى`, `|`, or an opening bracket; or
3. the next non-blank, non-comment line starts with `.` (method chain), `والا`, `يبقى`, or a closing bracket `)` `]` `}`.

*Decision (stage 0):* **rule 2 is a closed list, not a description.** "a binary operator" makes the reader guess, and two implementations guessed differently. These are the 46 tokens, complete:

- **arithmetic:** `+` `-` `*` `/` `%`, `+%` `-%` `*%`, `+|` `-|` `*|`;
- **binary bitwise:** `&` `|` `^` `<<` `>>` — and **`~` is not one of them**, because it is a unary prefix, not a binary operator;
- **comparison:** `==` `≠` `<` `>` `≤` `≥`;
- **assignment:** `=` `+=` `-=` `*=` `/=` `%=` `&=` `|=` `^=` `<<=` `>>=`;
- **word operators:** `و` `أو` `مش` `زي` `والا` `يبقى`;
- **separators:** `،` `:` `..` `..=`;
- **opening brackets:** `(` `[` `{`.

Rule 3's list is six: `.`, `والا`, `يبقى`, `)`, `]`, `}`. A token in neither list never extends a line nor continues the previous one.

A run of blank and comment-only lines produces at most one `NL`. Rule 3 suppresses the `NL` before a closing bracket precisely because the grammar (Part 3) lets the last item of every bracketed list go unterminated; a `؛` before `}` is therefore never needed. `؛` separates two statements on one line; a trailing `؛` is a lint warning. Because a line starting with `-`, `*` or `&` never continues the previous line, prefix operators at line start are never ambiguous with binary ones.

## 9. The keyword table

Transliteration uses Egyptian pronunciation (ج = g, ق = ʾ, ث = s/t as Egyptians say it). "Rejected" names the alternatives the panel considered, with the reason.

**A practical note on names.** The words `و`, `في`, `من`, `نوع`, `ده`, `بره`, `ثابت`, `فيه`, `لحد`, `اتحاد` and `شوف` are all **very** natural variable and field names in Arabic code, and everyone writing a compiler, a disassembler or a formatter will collide with them. The diagnostic is good and suggests a trailing underscore (`من_`), but that underscore is ugly in code that will be read a lot — a real Egyptian synonym is better. What the stage-1 compiler chose, as examples: `مصدرها` for `من`, `نوعه` for `نوع`, `أوله`/`آخره` for range bounds, `الاتحاد` for `اتحاد`, `تعريف_بره` for `بره`, and `علامة_الشوف` for `شوف`.

### 9.1 Declarations and bindings

| Keyword | Translit. | Literal meaning | Programming meaning | Rationale / rejected |
|---|---|---|---|---|
| `خلي` | khalli | "let it be" | immutable binding: `خلي س = ٥` | The unmarked short word must be the safe default, and "خلّي س يساوي خمسة" is how a Cairene dictates code. Rejected: `ثابت` for runtime locals (linguist proposal — inverted the modern default), MSA `ليكن`/`دع`. |
| `حط` | ḥoṭṭ | "put" | mutable binding for locals and globals (`حط عداد = ٠`), mutable parameter copy (`حط ن: ص٣٢`), mutable by-value receiver (`حط ده`) | "Put a value in a slot" implies you can put again. Rejected: `متغير` (a noun, not speech), `خلي` for mutable. |
| `ثابت` | sābet | "fixed" | compile-time constant (`ثابت حد = ١٠٢٤`); read-only qualifier after `*`, `&`, `[]` (`*ثابت ت`) | "ده ثابت" for anything that never changes; `*ثابت ت` mirrors C's `const T*` for the C++ audience. Rejected: `&حط ت` (modern — unreadable aloud), `ثابت` for runtime locals. |
| `دالة` | dāla | "function" | function declaration, closure literal, function-pointer type | The one MSA noun every Egyptian engineer says aloud. Rejected: `وظيفة` ("job"). |
| `رجّع` | raggaʿ | "give it back" | `return` | The Egyptian causative for returning a value; `رجع` compiles (shadda stripped). Rejected: `أعد`, `ارجع` (intransitive "go back"). |
| `نوع` | nōʿ | "kind / type" | introduces every nominal type: struct `نوع نقطة { … }`, tagged union `نوع شكل { يا … }`, alias `نوع بايت = ط٨`, associated type `نوع عنصر` in a trait | One keyword for all nominal types keeps the language small; the body shape says which kind. Rejected: `هيكل` ("skeleton", formal), `شكل` (collides with the commonest identifier, the proposals' own samples had to rename their shape enum), `اختيار` (reads as "optional", confusable with `ت؟`), `تعداد` (MSA calque). |
| `يا` | ya | "either … or …" (vocative) | variant marker inside a `نوع` body: `يا دايرة(نق: ع٦٤) يا مربع` | "يا دايرة يا مربع" is literally how Egyptians enumerate alternatives; it is a one-token peek for the parser and lets variants sit on one line with no separators. Nobody names a variable `يا`. |
| `اتحاد` | ettiḥād | "union" | untagged C union; reading a field needs `على مسؤوليتي` | The CS term Egyptian students actually say for `union`. Rejected: `خليط` ("mixture", unfamiliar in this sense). |
| `صفة` | ṣifa | "quality / trait" | trait (interface with default methods and associated types) | "ليها صفة إنها تتطبع". Rejected: `واجهة` ("façade"), `سمة`. |
| `طبّق` | ṭabbaʾ | "apply" | impl block: `طبّق مطبوع على نقطة { }`; inherent methods `طبّق على نقطة { }` | "طبّق القاعدة على الحالة دي". `على` always precedes the target type, so the grammar is uniform. Rejected: `نفّذ` ("execute"), `لـ` (needs a tatweel token). |
| `على` (contextual) | ʿala | "on" | target of `طبّق`; first half of `على مسؤوليتي` | Plain preposition. Contextual (§2.2) so that the name `علي`, which folds to the same key, stays usable. |
| `عام` | ʿāmm | "public / general" | public visibility (default is private to the module): `عام دالة …`, `عام نوع …`, `عام س: ص٣٢`; `عام(قراءة)` on a field or global = readable everywhere, writable only in its module | "الدالة دي عامة" is the everyday word for public (`قطاع عام`, `مكان عام`); Egyptians say `سنة` for year, so the MSA "year" reading never comes up. Rejected: `للكل` (one lam away from `لكل`, and both words open lines in the same file), `خاص` (unneeded — private is the default), `ظاهر` ("visible" — less standard). Library names keep `عام` out of the way by using `عمومي` for "general" (`مخصص_عمومي`). |
| `هات` | hāt | "bring it" | import: `هات نظام.ملفات`، `هات نظام.ملفات باسم ملفات`، `هات من نظام.ملفات { افتح، اقفل }` | The most Egyptian imperative there is. Rejected: `استورد` (import goods). |
| `من` | men | "from" | selective import `هات من … { … }` | Plain preposition. Reserved everywhere, which is why the conversion trait is `جاي_من` and no library parameter is called `من`. |
| `باسم` | b-esm | "under the name" | import alias | Rejected: `زي` (already the cast), `كـ` (tatweel). |
| `بره` | barra | "outside" | extern block: `بره "kernel32" { … }` | "الدالة دي جاية من بره". The common spelling `برا` is accepted and rewritten. Rejected: `خارجي` (MSA), `من بره` (two words for no gain). |
| `على مسؤوليتي` | ʿala masʾoleyti | "on my own responsibility" | unsafe block / unsafe function; one `UNSAFE` token | Exactly the phrase an Egyptian says before doing something risky; long and rare on purpose. Rejected: `خطر` ("danger" — a warning label, not a promise), `غير آمن`. |
| `بعدين` | baʿdēn | "later" | defer: `بعدين ملف.اقفل()`; `بعدين لو مشكلة …` = errdefer | One word, the most iconic Egyptian word in the table, learned in one sentence like Go's `defer`. Rejected: `في الآخر` (two words, reserves `الآخر`), `أجّل`. |

### 9.2 Control flow

| Keyword | Translit. | Literal meaning | Programming meaning | Rationale / rejected |
|---|---|---|---|---|
| `لو` | law | "if" | `لو شرط { }`; `لو فيه س = تعبير { }` unwraps an optional or result | The Egyptian conditional. Rejected: `إذا`, `إن`. |
| `والا` | walla | "or else" | `else`; `والا لو` = else-if; the or-else operator on optionals and results: `س والا ٠`, `س والا { … }`, `ف() والا \|غ\| { … }` | One "otherwise" for `if`, optionals and results reads exactly like speech ("لو مفيش، والا صفر"). Canonical spelling `والا`; `وإلا` folds to it; `ولا` is accepted as an alias and rewritten by the formatter (after `}` or an expression it cannot mean "nor"). Rejected: `بدل` (systems — "س بدل ٠" says x replaces 0, backwards), `غير كده`. |
| `طول ما` | ṭūl ma | "as long as" | while loop; `طول ما فيه ع = تعبير { }` while-let | "طول ما فيه سطور اقرا" is pure Cairo; the lexer merges the two words only when adjacent, so `.طول` stays the length field. Rejected: `طالما` (understood but formal), `بينما` (means "whereas"). |
| `لحد ما` | leḥadd ma | "until" | until loop: runs while the condition is false | "استنى لحد ما يخلص". Rejected: `حتى` (also "even"). |
| `ما` | ma | (particle) | reserved for `طول ما` / `لحد ما` only | — |
| `لف` | leff | "go around" | infinite loop; may yield a value with `اخرج قيمة` | "لف تاني". Rejected: `كرر` (MSA "repeat"). |
| `لكل` | le-koll | "for each" | `لكل ع في تعبير { }`; with index `لكل ع، ي في س`; by reference `لكل &ع في س` | "لكل واحد في القايمة". Rejected: `لأجل`, `من … لحد` range sugar (one way to write a range). |
| `في` | fi | "in" | in `لكل … في` | Plain preposition. |
| `اخرج` | okhrog | "get out" | `break`; `اخرج اسم` to a labeled loop; `اخرج قيمة` from `لف` | "اخرج من اللفة" is precise. Rejected: `خلاص` (ambiguous between break, return and halt when spoken), `اكسر` (calque of *break*). |
| `كمّل` | kammel | "keep going" | `continue`; `كمّل اسم` | "كمّل، متقفش". Rejected: `استمر`. |
| `شوف` | shūf | "look at" | `match`: `شوف قيمة { نمط يبقى تعبير … }` | "شوف القيمة دي إيه". Rejected: `بص على` (two words), `طابق`. |
| `يبقى` | yebʾa | "then it is" | separates a pattern (and optional `لو` guard) from its arm | "لو دايرة يبقى مساحتها…" is the Egyptian consequence particle; no arrow token, no bidi trouble. Rejected: `=>`. |
| `فيه` | fīh | "there is" | `لو فيه` / `طول ما فيه` binding; pattern and constructor `فيه(س)` | "لو فيه نتيجة استخدمها". Rejected: `بعض(س)` (Rust calque), `لو خلي`. |
| `مفيش` | mafīsh | "there is none" | the none value of an optional; the null of `*ت؟` | The most famous Egyptian word. The equally common spelling `مافيش` is accepted and rewritten. Rejected: `فاضي` for none (systems — kept for void), `لا شيء`, `عدم`. |
| `و` / `أو` / `مش` | we / aw / mesh | and / or / not | short-circuit logical operators; `مش` negates a whole comparison (`مش س == ص`) | `مش` is the Egyptian negator, and in speech it comes before the whole comparison, so it binds below `==` (Part 3 §6). Rejected: `ليس`, `لا`, `!`, `&&`/`\|\|` aliases. |
| `زي` | zayy | "like" | cast: `س زي ص٦٤`, `م زي *بايت` | "اتعامل معاه زي رقم"; gender-invariant, one syllable. A result type after `زي` needs parentheses: `س زي (ت والا غ)` (Part 3 §2). Rejected: `كأنه` (needs `كأنها` for feminine types), `كـ`. |

### 9.3 Values and types

| Keyword | Translit. | Literal meaning | Programming meaning | Rationale / rejected |
|---|---|---|---|---|
| `صح` / `غلط` | ṣaḥḥ / ghalaṭ | right / wrong | `true` / `false`; also patterns in `شوف` | "صح ولا غلط؟". Rejected: `صحيح`/`خطأ`. `غلط` is never used as an error noun (that is `مشكلة`). |
| `ده` | da | "this" | the receiver in methods (`ده`, `&ده`, `حط ده`) and the `Self` type in type position | Egyptians say ده/دي about an object, never `أنا` ("I"). One spelling: `دي` is not a keyword; diagnostics choose ده/دي by the type name's gender. Rejected: `أنا`, `هذا`, `ذات`, `نفسي`. |
| `أي` | ayy | "any" | trait object `&أي مطبوع`; opaque return type `أي لفّاف`; in parameter position sugar for an anonymous bounded type parameter (`اطبع(س: أي مطبوع)`) | "أي حاجة مطبوعة" = any printable thing. Rejected: `*ديناميكي`, `&اتحاد` (reads as union). |
| `ياخد` | yākhod | "takes (with it)" | closure by-value capture list: `دالة() ياخد(ع) { … }` (stage 1) | "الدالة بتاخد ع معاها". Rejected: `يخطف` ("snatch"), `اتحرك` (calque of *move*). |
| `_` | — | — | wildcard pattern, discard binding, discard assignment `_ = ف()` | The only default arm; `غير كده` was dropped so `كده` stays a free identifier. |

### 9.4 Built-in type names (universe scope, shadowable, not keywords)

| Name | Meaning | Mnemonic |
|---|---|---|
| `ص٨ ص١٦ ص٣٢ ص٦٤` | signed integers | ص = صحيح, the school word for integer |
| `ط٨ ط١٦ ط٣٢ ط٦٤` | unsigned integers | ط = طبيعي, natural number (never `موجب`, which means "positive") |
| `مقاس` / `فرق` | `usize` / `isize` (pointer-sized) | "measure" / "difference" (`حجم` is kept for byte sizes: `@حجم(ت)`) |
| `ع٣٢ ع٦٤` | IEEE 754 floats | ع = عشري, decimal |
| `بايت` | alias of `ط٨` | loanword every Egyptian uses |
| `منطقي` | bool (1 byte) | "logical" |
| `حرف` | Unicode scalar value (32-bit) | "letter" |
| `نص` | immutable UTF-8 string slice (`*ثابت بايت` + `مقاس`) | "text" |
| `فاضي` | void / unit type; its single value is `()` | "empty" — "بترجع فاضي" |

`ص١٢٨` and `ط١٢٨` are reserved names for stage 1.

Prelude names (not keywords, shadowable): `اطبع اكتب اطبع_خطأ وقّف اتأكد أكيد نتيجة تمام مشكلة مشكلة_ذاكرة فيض ترتيب مدى قايمة قاموس مسودة مخصص نظام ذاكرة` (Part 7 §1 is the full table). *Decision (stage 0):* the list above is the complete universe scope beside the built-in type names; `مشكلة_ذاكرة` and `فيض[ت]` are in عين-٠, while `ترتيب` and `مدى[ت]` are pre-declared but only usable from stage 1 — naming one in عين-٠ is «ده من المرحلة ١», not «مش عارف الاسم».

### 9.5 Attributes and intrinsics (`@`, not keywords)

One sigil. Before a declaration, a field or a `خلي`/`حط` statement `@اسم(…)` is an attribute; in expression position it is a compiler intrinsic; `@بدون_فحص { … }` is an attributed block. Negated names use the Egyptian negators `مش` and `بدون`, never MSA `بلا`/`غير`.

| Attribute | Meaning |
|---|---|
| `@تخطيط(سي)` `@تخطيط(عين)` `@تخطيط(شفاف)` | C layout (the default; on a tagged union forces `struct { tag; union }`), compiler-reordered layout, single-field newtype |
| `@مضغوط` `@مضغوط(ن)` `@محاذاة(ن)` `@تمثيل(ط٨)` | packed (alignment 1) / packed to a maximum alignment of `ن`, alignment (types, fields, globals and locals), tag width of a payload-less union |
| `@نداء(سي)` `@نداء(عين)` `@نداء(مقاطعة)` `@نداء(نواة)` `@بدون_مقدمة` | calling conventions (also on function-pointer types); interrupt handler; naked |
| `@اسم("WriteFile")` `@تصدير` `@آمن` `@قسم(".data.boot")` `@محلي_للخيط` | link name, PE export, safe-to-call extern, section, thread-local (Part 4 §17) |
| `@بيستنى` | a library function that may sleep; no interrupt handler may reach it (Part 4 §21.2, library-only) |
| `@بدون_فحص` `@ضمّن` `@اختبار` `@اشتق(مطبوع، متساوي، نسخ)` `@نسخ` | wrapping arithmetic (function, block or statement), inline, test, derive, cheap-to-copy marker |
| `@مش_بترجع` | the function never returns (`ExitProcess`, panic hooks); its call has the diverging type. Feminine, because it always describes a `دالة` |
| `@على(ويندوز)` `@على(أرم٦٤، لينكس)` `@على(_)` | before an `هات` line in a surface module: the alternative for this target; on a function definition: a per-target body (part 4 §23). Arguments are target vocabulary names joined by "and"; `_` means "any other target". Gender-neutral, so it sits on both `هات` and `دالة` |

| Intrinsic | Meaning |
|---|---|
| `@حجم(ت)` `@محاذاة(ت)` `@إزاحة(نوع، حقل)` | sizeof, alignof, offsetof (compile-time constants) |
| `@فسّر(ت، س)` `@ضيّق(ت، س)` | bitcast ("interpret as"; same size, see Part 4 §15), checked integer narrowing (traps) |
| `@جمع_بفيض(أ، ب)` `@طرح_بفيض(أ، ب)` `@ضرب_بفيض(أ، ب)` | add / subtract / multiply returning `(قيمة، فاض: منطقي)` |
| `@مش_مهيأ` `@فخ()` | explicit uninitialized value (untyped, adopts the context type); trap (diverging type) |
| `@هاش(س)` | the compiler's hash of an integer, `حرف`, `منطقي`, `نص`, pointer or payload-less union (عين-٠; the `هاش` trait from stage 1) |
| `@بيتنضف(ت)` | constant `منطقي`: does the type implement `تنضيف`? (in a generic body, evaluated per instantiation; Part 4 §13.2) |
| `@نضّف(م)` | runs `نضّف` on `*م` if its type implements `تنضيف`, and nothing otherwise — for generic containers, inside `على مسؤوليتي` |
| `@لازم(شرط، "رسالة")` | the condition is a **compile-time constant**; if it is false the program is refused with that message (static assert); no run-time code |
| `@عدّ_أصفار_البداية(س)` `@عدّ_أصفار_النهاية(س)` `@عدّ_الواحدات(س)` | count leading zeros, count trailing zeros, popcount — all integer widths, one arm64 instruction each |
| `@لف_شمال(س، ن)` `@لف_يمين(س، ن)` `@اقلب_بايتات(س)` `@ضرب_عالي(أ، ب)` | rotate left / right, byte swap, high half of the full product |
| `@اقرا_متقلب(م)` `@اكتب_متقلب(م، ق)` `@اقرا_مش_محاذي(م)` `@اكتب_مش_محاذي(م، ق)` | volatile load/store; unaligned load/store |
| `@مش_مدعوم("…")` | refusal by name: its type is `أبدا` and its argument a plain (non-interpolated) string literal; an error when selected code reaches it, silent otherwise (part 4 §23.3) |
| `@تجميع("…"، مخرجات: […]، مدخلات: […]، يبوظ: […])` `@حاجز(نوع)` | inline assembly, memory fence (stage 1; Part 4 §15) |
| `@ذرّي_اقرا(م، ترتيب)` `@ذرّي_اكتب(م، ق، ترتيب)` `@ذرّي_زوّد(م، ن، ترتيب)` `@ذرّي_بدّل(م، ق، ترتيب)` `@ذرّي_بدّل_لو(م، قديم، جديد، ترتيب)` | atomics (stage 1; Part 4 §21.1) |

`@مدمج` (part 6 §2.9) has a second use in the standard library: on an `عام ثابت` **without a value** and with its type written, whose value the compiler fills by name from the target descriptor (module `هدف`, part 7 §11). The keyword count is unchanged (41).

**Type positions.** The first argument of `@حجم`, `@محاذاة`, `@إزاحة`, `@فسّر` and `@ضيّق` is a type (parsed by the type-or-expression routine of Part 3 §7.3, so `@حجم([٣][٣]ص٣٢)` and `@حجم(*ثابت بايت)` are fine); the second argument of `@إزاحة` is a field name; every other argument is an expression.
