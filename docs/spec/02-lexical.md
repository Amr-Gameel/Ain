# عين — Part 2: Lexical Structure

The lexer operates on logical-order UTF-8 and produces tokens: identifiers, keywords, literals, punctuation/operators, and statement-terminating newlines. It never inspects glyph positions.

## 1. Source text

- Encoding UTF-8; an initial BOM (U+FEFF) is skipped. Any other invalid UTF-8 is a lexical error.
- A `#!` on the very first line is ignored (scripts run through `عين شغّل`).
- Whitespace: space, tab, CR, LF, U+00A0, and — outside string literals — the bidi marks U+200E (LRM) and U+200F (RLM). The formatter may emit an RLM at the start of a line that begins with a Latin token.
- **Rejected anywhere** (source, comments, strings): U+202A–U+202E (embeddings/overrides), U+2066–U+2069 (isolates), U+061C (Arabic letter mark). Use `\u{202E}` inside a string if you really need one.
- Newline (LF, or CRLF) is a token `NL` that may terminate a statement (§8).

## 2. Identifiers and normalization

An identifier is `IdStart IdCont*` after normalization (§2.1):

| Class | Code points |
|---|---|
| `IdStart` | Arabic letters U+0620–U+064A, U+066E–U+06D3, U+06FA–U+06FF, Arabic Supplement U+0750–U+077F; Latin `A–Z a–z`; `_` |
| `IdCont` | `IdStart` plus digits (any of the three scripts; folded to ASCII, §2.1 step 7) |

`_` alone is not an identifier; it is the wildcard/discard token.

### 2.1 Normalization table

Applied to every identifier **and** to every keyword before lookup. The compiler stores the first-seen spelling of each identifier for diagnostics; all comparisons use the folded key.

| Step | Rule | Why |
|---|---|---|
| 1 | Arabic Presentation Forms-A/B (U+FB50–U+FDFF, U+FE70–U+FEFF) are decomposed to their base letters. No other compatibility normalization (no general NFKC). | Copy-paste from PDFs and old documents produces presentation forms. General NFKC touches ligatures and symbols in surprising ways, so the fold is a fixed, documented table instead. |
| 2 | Strip tashkeel U+064B–U+0652, U+0653–U+0655, U+0670; tatweel U+0640; ZWNJ U+200C and ZWJ U+200D. | Egyptians never type diacritics consistently. `رجّع` and `رجع` are the same token; the shadda in the canonical spelling is documentation, not data. |
| 3 | Hamza carriers: `أ إ آ ٱ → ا`; `ؤ → و`; `ئ → ي`; a standalone `ء` is dropped. | `انا/أنا`, `اكتب/أكتب`, `قائمة/قايمة` are the same word. |
| 4 | `ى` (alef maqṣūra) → `ي` in every position. | Cairo keyboards and habit write final `ي` as `ى` (`على/علي`). |
| 5 | Persian/Urdu forms `ک → ك`, `ی → ي`, `ھ → ه`. `گ پ چ ژ ڤ` are kept as distinct letters (loanwords: `ڤولت`). | Non-Egyptian keyboards and IMEs. |
| 6 | `ة` and `ه` stay **distinct** in identifiers. For keyword lookup only, a final `ة` is also tried as `ه` (so `داله` finds `دالة`). The compiler warns when two identifiers in one scope differ only by `ة/ه`. | Folding merges different words (`فتحة/فتحه`, `ملفة/ملفه`). Keyword lookup is forgiving because `دالة` is the one keyword ending in `ة`. |
| 7 | Digits `٠–٩` (U+0660–U+0669) and `۰–۹` (U+06F0–U+06F9) → `0–9` **inside identifiers**. | `ص٣٢` and `ص32` are the same type name. |

Keywords whose folded form differs from the canonical spelling: `رجّع → رجع`, `كمّل → كمل`, `طبّق → طبق`, `يبقى → يبقي`, `والا` (from `وإلا`), `أو → او`, `أي → اي`, `مسؤوليتي → مسوليتي` (the lexer also accepts the folded forms of `مسئوليتي` and `مسوليتي`). The formatter always writes the canonical spelling.

Latin identifiers are case-sensitive. Mixing scripts inside one identifier (`buf_مؤقت`) is legal; the linter warns.

### 2.2 Reserved words

The 41 keywords in §9 (40 reserved words plus the contextual `طول ما`) cannot be used as identifiers anywhere — not as variables, fields, methods or labels. Two words are *contextual* (reserved only in one position): `طول` is the `while` keyword only when immediately followed by `ما`, so `.طول` and `خلي طول = ٥` remain legal; `مشكلة` is an ordinary prelude name that the parser recognizes after `بعدين لو`. Built-in type names (`ص٣٢`, `نص`, …) and prelude names (`اطبع`, `قايمة`, …) are ordinary identifiers pre-declared in the universe scope and may be shadowed.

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

- `DIGITS` is one or more digits from a single script (Part 1 §5.3); mixing scripts in one literal is an error.
- The `0x`/`0b`/`0o` prefixes and hex digits `a–f`/`A–F` are ASCII only.
- Literals have no type suffix. An integer literal is an *untyped integer*: it adopts the type demanded by context and defaults to `ص٦٤`; it must fit the adopted type (`خلي س: ط٨ = ٣٠٠` is a compile error). A float literal adopts `ع٣٢` or `ع٦٤` from context, defaulting to `ع٦٤`.
- A leading `-` is the unary minus operator, not part of the literal; `-٥` and `-5` both render with the minus before the digits in reading order.

Examples: `٤٢` `42` `١_٠٠٠_٠٠٠` `0xFF_FF` `0b1010` `٣٫١٤` `3.14` `1.5e10` `١٫٥e١٠`.

## 4. Character, byte and string literals

| Form | Type | Notes |
|---|---|---|
| `'ح'` | `حرف` | one Unicode scalar value |
| `ب'a'` | `بايت` | one ASCII character; `ب'\n'` allowed |
| `"…"` | `نص` | UTF-8, may span no newlines; escapes and interpolation active |
| `خام"…"` | `نص` | raw: no escapes, no interpolation (`خام"C:\Users\منى"`) |
| `"""` … `"""` | `نص` | multi-line; the common leading indentation of the inner lines is stripped; escapes and interpolation active |
| `سي"…"` | `*ثابت بايت` | NUL-terminated for FFI; escapes active; no interpolation |

Escapes: `\n \t \r \0 \\ \" \' \{ \} \u{06D2}` (`\u{…}` takes 1–6 ASCII hex digits).

### 4.1 Interpolation

Inside `"…"` and `"""…"""`, `{تعبير}` inserts a value and `{تعبير:مواصفة}` inserts it with a format specification; `{{` and `}}` are literal braces. The lexer emits an `ISTRING` token holding the literal pieces and the source text of each expression, which the parser re-lexes and parses as ordinary expressions (they may contain nested strings, calls and `؟`). The format specification begins at the first `:` at bracket depth zero inside the braces, so `{ف(اسم: ٣)}` has no specification and `{س زي ط٣٢:٠٤X}` does. The format specification `مواصفة` is `[fill][align][width][.precision][radix][ع]`:

| Item | Meaning |
|---|---|
| `٠` / `0` fill, then width: `{س:٠٤}` | zero-pad to width 4 |
| `<` `>` `^` then width: `{س:>٦}` | align left / right / centre in the field (logical order) |
| `.٢` | 2 fraction digits for floats |
| `x` `X` `b` `o` | hexadecimal (lower/upper), binary, octal for integers |
| `ع` | render digits as Arabic-Indic `٠–٩` |

Interpolation is lowered at compile time into builder calls through each argument's `مطبوع` implementation (Part 4 §12); it never allocates on its own. In عين-٠ only `{تعبير}` and `{تعبير:x}` are supported, for integers, `نص`, `حرف`, `منطقي` and pointers.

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

Word operators: `و` `أو` `مش` (logical), `زي` (cast), `والا` (or-else), `يبقى` (arm). `و` must be whitespace-separated: `س وص` lexes as the identifier `وص`, and the checker's "unknown identifier" error suggests `و ص`. `&&`, `||` and `!` are **not** accepted as aliases (`!` appears only inside `!=`).

## 7. Multi-word keywords

The lexer merges `طول ما` into one `WHILE` token (any whitespace between the words, same line). All other multi-word forms (`لحد ما`, `على مسؤوليتي`, `والا لو`, `بعدين لو مشكلة`, `لو فيه`, `طول ما فيه`, `هات من`) are sequences of reserved tokens recognized by the parser.

## 8. Statement termination

Statements are newline-terminated. A `NL` token ends the current statement **unless**:

1. the lexer is inside an unclosed `(` or `[` (not `{`) — newlines there are plain whitespace; or
2. the last token on the line is a binary operator, `،`, `=` (or a compound assignment), `:`, `زي`, `والا`, `يبقى`, or an opening bracket; or
3. the next non-blank, non-comment line starts with `.` (method chain), `والا`, `يبقى`, or a closing bracket.

`؛` separates two statements on one line; a trailing `؛` is a lint warning. Because a line starting with `-`, `*` or `&` never continues the previous line, prefix operators at line start are never ambiguous with binary ones.

## 9. The keyword table

Transliteration uses Egyptian pronunciation (ج = g, ق = ʾ, ث = t/s as Egyptians say it). "Rejected" names the alternatives the panel considered, with the reason.

### 9.1 Declarations and bindings

| Keyword | Translit. | Literal meaning | Programming meaning | Rationale / rejected |
|---|---|---|---|---|
| `خلي` | khalli | "let it be" | immutable binding: `خلي س = ٥` | The unmarked short word must be the safe default, and "خلّي س يساوي خمسة" is how a Cairene dictates code. Rejected: `ثابت` for runtime locals (linguist proposal — inverted the modern default), MSA `ليكن`/`دع`. |
| `حط` | ḥoṭṭ | "put" | mutable binding for locals and globals (`حط عداد = ٠`), mutable parameter copy (`حط ن: ص٣٢`), mutable by-value receiver (`حط ده`) | "Put a value in a slot" implies you can put again. Rejected: `متغير` (a noun, not speech), `خلي` for mutable. |
| `ثابت` | thābet | "fixed" | compile-time constant (`ثابت حد = ١٠٢٤`); read-only qualifier after `*`, `&`, `[]` (`*ثابت ت`) | "ده ثابت" for anything that never changes; `*ثابت ت` mirrors C's `const T*` for the C++ audience. Rejected: `&حط ت` (modern — unreadable aloud), `ثابت` for runtime locals. |
| `دالة` | dāla | "function" | function declaration, closure literal, function-pointer type | The one MSA noun every Egyptian engineer says aloud. Rejected: `وظيفة` ("job"). |
| `رجّع` | raggaʿ | "give it back" | `return` | The Egyptian causative for returning a value; `رجع` compiles (shadda stripped). Rejected: `أعد`, `ارجع` (intransitive "go back"). |
| `نوع` | nōʿ | "kind / type" | introduces every nominal type: struct `نوع نقطة { … }`, tagged union `نوع شكل { يا … }`, alias `نوع بايت = ط٨`, associated type `نوع عنصر` in a trait | One keyword for all nominal types keeps the language small; the body shape says which kind. Rejected: `هيكل` ("skeleton", formal), `شكل` (collides with the commonest identifier, the proposals' own samples had to rename their shape enum), `اختيار` (reads as "optional", confusable with `ت؟`), `تعداد` (MSA calque). |
| `يا` | ya | "either … or …" (vocative) | variant marker inside a `نوع` body: `يا دايرة(نق: ع٦٤) يا مربع` | "يا دايرة يا مربع" is literally how Egyptians enumerate alternatives; it is a one-token peek for the parser and lets variants sit on one line with no separators. Nobody names a variable `يا`. |
| `اتحاد` | ittiḥād | "union" | untagged C union; reading a field needs `على مسؤوليتي` | The CS term Egyptian students actually say for `union`. Rejected: `خليط` ("mixture", unfamiliar in this sense). |
| `صفة` | ṣifa | "quality / trait" | trait (interface with default methods and associated types) | "ليها صفة إنها تتطبع". Rejected: `واجهة` ("façade"), `سمة`. |
| `طبّق` | ṭabbaʾ | "apply" | impl block: `طبّق مطبوع على نقطة { }`; inherent methods `طبّق على نقطة { }` | "طبّق القاعدة على الحالة دي". `على` always precedes the target type, so the grammar is uniform. Rejected: `نفّذ` ("execute"), `لـ` (needs a tatweel token). |
| `على` | ʿala | "on" | target of `طبّق`; part of `على مسؤوليتي` | Plain preposition. |
| `للكل` | lel-koll | "for everyone" | public visibility (default is private to the module) | "ده للكل". Rejected: `عام` (also means "year"), `خاص` (unneeded — private is the default). |
| `هات` | hāt | "bring it" | import: `هات نظام.ملفات`، `هات نظام.ملفات باسم ملفات`، `هات من نظام.ملفات { افتح، اقفل }` | The most Egyptian imperative there is. Rejected: `استورد` (import goods). |
| `من` | men | "from" | selective import `هات من … { … }` | Plain preposition. |
| `باسم` | b-esm | "under the name" | import alias | Rejected: `زي` (already the cast), `كـ` (tatweel). |
| `بره` | barra | "outside" | extern block: `بره "kernel32" { … }` | "الدالة دي جاية من بره". Rejected: `خارجي` (MSA), `من بره` (two words for no gain). |
| `على مسؤوليتي` | ʿala masʾoleyti | "on my own responsibility" | unsafe block / unsafe function | Exactly the phrase an Egyptian says before doing something risky; long and rare on purpose. Rejected: `خطر` ("danger" — a warning label, not a promise), `غير آمن`. |
| `بعدين` | baʿdēn | "later" | defer: `بعدين ملف.اقفل()`; `بعدين لو مشكلة …` = errdefer | One word, the most iconic Egyptian word in the table, learned in one sentence like Go's `defer`. Rejected: `في الآخر` (two words, reserves `الآخر`), `أجّل`. |

### 9.2 Control flow

| Keyword | Translit. | Literal meaning | Programming meaning | Rationale / rejected |
|---|---|---|---|---|
| `لو` | law | "if" | `لو شرط { }`; `لو فيه س = تعبير { }` unwraps an optional or result | The Egyptian conditional. Rejected: `إذا`, `إن`. |
| `والا` | walla | "or else" | `else`; `والا لو` = else-if; the or-else operator on optionals and results: `س والا ٠`, `س والا { … }`, `ف() والا \|غ\| { … }` | One "otherwise" for `if`, optionals and results reads exactly like speech ("لو مفيش، والا صفر"). Canonical spelling `والا`; `وإلا` folds to it; `ولا` is accepted as an alias and rewritten by the formatter (after `}` or an expression it cannot mean "nor"). Rejected: `بدل` (systems — "س بدل ٠" says x replaces 0, backwards), `غير كده`. |
| `طول ما` | ṭūl ma | "as long as" | while loop; `طول ما فيه ع = تعبير { }` while-let | "طول ما فيه سطور اقرا" is pure Cairo; the lexer merges the two words only when adjacent, so `.طول` stays the length field. Rejected: `طالما` (understood but formal), `بينما` (means "whereas"). |
| `لحد ما` | laḥad ma | "until" | until loop: runs while the condition is false | "استنى لحد ما يخلص". Rejected: `حتى` (also "even"). |
| `ما` | ma | (particle) | reserved for `طول ما` / `لحد ما` only | — |
| `لف` | leff | "go around" | infinite loop; may yield a value with `اخرج قيمة` | "لف تاني". Rejected: `كرر` (MSA "repeat"). |
| `لكل` | le-koll | "for each" | `لكل ع في تعبير { }`; with index `لكل ع، ي في س`; by reference `لكل &ع في س` | "لكل واحد في القايمة". Rejected: `لأجل`, `من … لحد` range sugar (one way to write a range). |
| `في` | fi | "in" | in `لكل … في` | Plain preposition. |
| `اخرج` | okhrog | "get out" | `break`; `اخرج اسم` to a labeled loop; `اخرج قيمة` from `لف` | "اخرج من اللفة" is precise. Rejected: `خلاص` (ambiguous between break, return and halt when spoken), `اكسر` (calque of *break*). |
| `كمّل` | kammel | "keep going" | `continue`; `كمّل اسم` | "كمّل، متقفش". Rejected: `استمر`. |
| `شوف` | shūf | "look at" | `match`: `شوف قيمة { نمط يبقى تعبير … }` | "شوف القيمة دي إيه". Rejected: `بص على` (two words, reserves `على` in expression position), `طابق`. |
| `يبقى` | yebʾa | "then it is" | separates a pattern (and optional `لو` guard) from its arm | "لو دايرة يبقى مساحتها…" is the Egyptian consequence particle; no arrow token, no bidi trouble. Rejected: `=>`. |
| `فيه` | fīh | "there is" | `لو فيه` / `طول ما فيه` binding; pattern and constructor `فيه(س)` | "لو فيه نتيجة استخدمها". Rejected: `بعض(س)` (Rust calque), `لو خلي`. |
| `مفيش` | mafīsh | "there is none" | the none value of an optional; the null of `*ت؟` | The most famous Egyptian word. Rejected: `فاضي` for none (systems — kept for void), `لا شيء`, `عدم`. |
| `و` / `أو` / `مش` | we / aw / mesh | and / or / not | short-circuit logical operators | `مش` is the Egyptian negator. Rejected: `ليس`, `لا`, `!`, `&&`/`\|\|` aliases. |
| `زي` | zayy | "like" | cast: `س زي ص٦٤`, `م زي *بايت` | "اتعامل معاه زي رقم"; gender-invariant, one syllable. Rejected: `كأنه` (needs `كأنها` for feminine types), `كـ`. |

### 9.3 Values and types

| Keyword | Translit. | Literal meaning | Programming meaning | Rationale / rejected |
|---|---|---|---|---|
| `صح` / `غلط` | ṣaḥḥ / ghalaṭ | right / wrong | `true` / `false` | "صح ولا غلط؟". Rejected: `صحيح`/`خطأ`. `غلط` is never used as an error noun (that is `مشكلة`). |
| `ده` | da | "this" | the receiver in methods (`ده`, `&ده`, `حط ده`) and the `Self` type in type position | Egyptians say ده/دي about an object, never `أنا` ("I"). One spelling: `دي` is not a keyword; diagnostics choose ده/دي by the type name's gender. Rejected: `أنا`, `هذا`, `ذات`, `نفسي`. |
| `أي` | ayy | "any" | trait object `&أي مطبوع`; opaque return type `أي مكرر` | "أي حاجة مطبوعة" = any printable thing. Rejected: `*ديناميكي`, `&اتحاد` (reads as union). |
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

Prelude names (not keywords, shadowable): `اطبع اكتب اطبع_خطأ وقّف اتأكد أكيد نتيجة تمام مشكلة قايمة قاموس مسودة مخصص نظام ذاكرة`.

### 9.5 Attributes and intrinsics (`@`, not keywords)

One sigil. Before a declaration or field `@اسم(…)` is an attribute; in expression position it is a compiler intrinsic.

| Attribute | Meaning |
|---|---|
| `@تخطيط(سي)` `@تخطيط(عين)` `@تخطيط(شفاف)` | C layout (the default; on a tagged union forces `struct { tag; union }`), compiler-reordered layout, single-field newtype |
| `@مضغوط` `@محاذاة(ن)` `@تمثيل(ط٨)` | packed, alignment, tag width of a payload-less union |
| `@نداء(سي)` `@نداء(عين)` `@نداء(مقاطعة)` `@نداء(نواة)` `@بدون_مقدمة` | calling conventions; interrupt handler; naked |
| `@اسم("WriteFile")` `@تصدير` `@آمن` `@قسم(".data.boot")` `@محلي_للخيط` | link name, PE export, safe-to-call extern, section, thread-local |
| `@بلا_فحص` `@ضمّن` `@اختبار` `@اشتق(مطبوع، متساوي، نسخ)` `@نسخ` | wrapping arithmetic, inline, test, derive, cheap-to-copy marker |
| `@مش_بيرجع` | the function never returns (`ExitProcess`, panic hooks); its call has the diverging type |

| Intrinsic | Meaning |
|---|---|
| `@حجم(ت)` `@محاذاة(ت)` `@إزاحة(نوع، حقل)` | sizeof, alignof, offsetof (compile-time constants) |
| `@اقلب(ت، س)` `@ضيّق(ت، س)` `@جمع_بفيض(أ، ب)` | bitcast, checked narrowing (traps), add returning `(قيمة، فاض)` |
| `@غير_مهيأ` `@توقف()` | explicit uninitialized value; trap |
| `@اقرا_متقلب(م)` `@اكتب_متقلب(م، ق)` `@تجميع("…")` | volatile load/store, inline assembly (stage 1) |
| `@ذرّي_زوّد(م، ن)` … | atomics (year two) |
