# عين — Part 7: Core Library

Egyptian names and signatures for the core library. Signatures use the full language; the عين-٠ library (Part 6 §4) provides the subset marked **[٠]** with `&مخصص` (a concrete struct) wherever `&أي مخصص` appears below.

Naming rules: functions are Egyptian imperatives (`ضيف`, `شيل`, `افتح`); predicates are present-tense verbs or adjectives (`يبدأ_ب`, `موجود`, `مفيش_فيه`); types are nouns (`قايمة`, `قاموس`, `ملف`); errors are `مشكلة_…`; no `get_`/`set_`; words separated by `_`. **Constructors are always `جديد`** — a gender-invariant label, not an adjective that agrees with the noun (`قايمة[ت].جديد`, `مسودة.جديد`, `قناة[ت].جديد`), so a caller never has to know the type's gender and generic code can name one associated function. Library names never collide with keywords, in parameter position too (`ضيف` not `حط`, `موجود` not `فيه`, `جيب` not `هات`, `مصدر`/`هدف` not `من`/`إلى`, `بداية`/`نهاية` not `من`/`لحد`); every signature in this part is compiled as a golden test. One word, one meaning: `نضّف` is the destructor hook only (trim is `قلّم`), `اجمع` is `+` only (fold is `راكم`), `فاضي` is the unit type only, `اقلب` is reverse only (bitcast is `@فسّر`, swap is `بدّل`).

## 1. Prelude (imported into every module)

| Name | Signature | Reads as |
|---|---|---|
| `اطبع` [٠] | `اطبع(س: أي مطبوع)` — prints with a newline; `اطبع("{س}")` interpolates (`أي مطبوع` in a parameter is an anonymous bound, Part 4 §7; in عين-٠ the function is compiler-known and takes one `نص`) | "print" |
| `اكتب` [٠] | `اكتب(س: أي مطبوع)` — no newline | "write" |
| `اطبع_خطأ` [٠] | to standard error, with newline | "print an error message" |
| `وقّف` [٠] | `وقّف(رسالة: نص)` — prints `file:line:col: message` to standard error and exits with code 3 through the trap routine (or calls the panic hook); type diverges | "stop it" |
| `اتأكد` [٠] | `اتأكد(شرط: منطقي، رسالة: نص)` — traps when false, in every build | "make sure" |
| `أكيد` [٠] | `أكيد(س: ت؟): ت`, `أكيد(س: ت والا غ): ت` — unwraps or traps (compiler-known) | "surely" |
| `نتيجة[ت، غ]` [٠] | `نوع { يا تمام(ت) يا مشكلة(غ) }`; `ت والا غ` is its sugar; tag 0 = `تمام` | "result: ok / problem" |
| `ترتيب` | `نوع { يا أصغر يا مساوي يا أكبر }`; `ترتيب.قارن(أ، ب)` for primitives | "ordering" |
| `مشكلة_ذاكرة` [٠] | `نوع { يا خلصت }` | "memory ran out" |
| `فيض[ت]` [٠] | `نوع { عام قيمة: ت ، عام فاض: منطقي }` — what `@جمع_بفيض` and friends return in عين-٠ (a tuple from stage 1) | "overflow" |
| `مدى[ت]` | the value of `أ..ب` / `أ..=ب` outside index and `لكل` position (stage 1) | "range" |
| `قايمة`, `قاموس`, `مسودة`, `مخصص` | see §4, §5, §3, §6 | |
| `ملك`, `املك`, `يتساب` | see §5.1 | "own" |
| modules `نظام`, `ذاكرة` | see §6, §8 | |

## 2. Core traits (`صفة`)

| Trait | Members | Used by |
|---|---|---|
| `مطبوع` | `دالة اطبع_في(ده، م: &مسودة)`; defaults `نص_منه(ده، مخ): نص_مملوك والا مشكلة_ذاكرة` and `اطبع_زي_الكود(ده، م: &مسودة)` | interpolation, `اطبع`; derivable |
| `متساوي` | `دالة يساوي(ده، تاني: &ثابت ده): منطقي` | `==` `≠`; derivable |
| `مقارن: متساوي` | `دالة قارن(ده، تاني: &ثابت ده): ترتيب`; defaults `أكبر_من`, `أصغر_من` | `< > ≤ ≥`, `رتّب`; derivable |
| `هاش` | `دالة هاش(ده، ه: &هاشر)` | `قاموس` keys; derivable |
| `نسخ` | marker (no members): the bitwise copy *is* the copy — plain data with no owner | `@اشتق(نسخ)`, bounds |
| `جمع` `طرح` `ضرب` `قسمة` `باقي` | `دالة اجمع(ده، تاني: ده): ده`; likewise `اطرح`, `اضرب`, `اقسم`, `باقي` | `+ - * / %` on user types, and `+= -= *= /= %=` |
| `فهرسة[م]` | `نوع ناتج`; `دالة عند(&ثابت ده، م: م): &ثابت ناتج`; `عند_متغير(&ده، م: م): &ناتج` | `س[ي]` |
| `لفّاف` | `نوع عنصر`; `دالة بعده(&ده): عنصر؟`; adapters `حوّل صفّي راكم لمّ عدّ أول آخر مرقّم بخطوة` ("the thing that loops" — pairs with `لف`; `مكرر` was dropped because without tashkeel it reads as "duplicated"; `راكم` = fold, so `اجمع` stays the `+` method) | `لكل` |
| `جاي_من[غ]` | `دالة جاي_من(غ: غ): ده` — "coming from" (`من` alone is reserved) | `؟` error widening |
| `تنضيف` | `دالة نضّف(&ده)` | compiler-inserted at scope exit, and a value of the type moves instead of copying (Part 4 §13.2, 2026-09-16) |
| `مخصص` | §6 | every container |

Prelude implementations: all integers, floats, `منطقي`, `حرف`, `نص` and pointers implement `مطبوع`, `متساوي`, `هاش`; numbers and `نص` implement `مقارن`; numbers implement the arithmetic traits.

*Decision (stage 1), implemented 2026-10-13:* **`نسخ` is a checked promise, not a lint switch.** The row used to say "cheap bitwise copy without a lint"; the lint it referred to (silently copying a type that has `سيب`/`نضّف`, Part 4 §13.1 rule 5) became the linear-move rule of §13.2 — an owning type *moves* — so there is nothing left to silence. What remains is the promise itself, and the compiler checks it: `طبّق نسخ على ن { }` (written by hand or by `@اشتق(نسخ)`, which writes `طبّق[ت: نسخ] نسخ على ن[ت] { }` for a generic type) is refused when `ن` implements `تنضيف` (`copy-of-owned-type`) or when a field — or a variant's payload — has a type that is not `نسخ` (`copy-field-not-copy`, pointing at that field; Part 4 §7). Built-in types whose copy is their bits are `نسخ` with no impl — numbers, `منطقي`, `حرف`, `نص`, pointers, references, slices, function pointers — and so are arrays, optionals, results and tuples of `نسخ` types; a capturing closure is not. A generic type is judged **per instantiation** (`علبة[لون]` is `نسخ` only if `لون` is), so its declaration is not checked and the refusal comes from the bound `[ت: نسخ]` at the use, naming the type inside that blocks it. There is no `انسخ` method and no allocator parameter: a deep copy that allocates is an ordinary method a type writes for itself.

*Decision (stage 1), implemented 2026-10-13:* **an operator on a user type is a call, bound at check time.** When the left operand of `+ - * / %` is a struct or a union whose type implements the operator's trait, the checker rewrites the node **in place** into the call `أ.اجمع(ب)` (`اطرح`, `اضرب`, `اقسم`, `باقي`) and checks it as any method call: the right operand is checked against `تاني`, an owned (`تنضيف`) operand moves into the call, and no backend knows an operator was involved. Precedence and associativity are the operator's. Built-in numeric types never go through the trait — their operators stay machine instructions with their own overflow and division traps (existing images are byte-identical) — and their impls in `صفات` exist only so that a bound `[ت: جمع]` accepts them; overflow in a user impl is the impl's business. The dispatch is on the **left** operand only (`٥ + متجه` is a type error), the wrapping and saturating forms (`+%`, `+|`, …), the bitwise operators and unary `-` have no trait, and a type without the trait keeps the old diagnostic (`type-mismatch`: expected a number). **`س += ص`** on such a type is `س = س + ص`: the target must be a *simple place* — a name, a field, or an index whose index is a name or a literal — because it is written twice in the tree and a call inside it would run twice (`compound-assignment-needs-simple-place` otherwise; Part 4 §20 "reads the place once" is kept by refusing the places where it would not hold). With `bootstrap/مكتبة٠` the traits do not exist and nothing binds.

*Decision (stage 1), implemented 2026-10-13:* **`فهرسة` takes its receiver by reference, and `عند` returns a read-only reference.** The row above used to read `عند(ده، م): &ناتج`; that signature cannot be implemented by a type that stores its elements inline (a by-value `ده` is a local copy, and a reference into it may not be returned — Part 4 §13.1 rule 3), and it handed out a writable reference through an immutable container. So `عند(&ثابت ده، م: م): &ثابت ناتج` and `عند_متغير(&ده، م: م): &ناتج`. **`س[ي]` is a place of type `ناتج`**: the checker rewrites it in place into `*س.عند(ي)` — a dereference over an ordinary call — and, when the place is then *written* (an assignment or compound assignment to it or to a field inside it, `&س[ي]` on a mutable `س`, a `&ده` receiver, `لكل &`), retargets that one call to `عند_متغير`; so a read never calls `عند_متغير`, the index expression is evaluated once, and writing through an immutable `س` is the ordinary `immutable-assignment`. The index is checked against `م` (an untyped literal takes that type). Limits: the indexed value must be a place or a reference (`ف()[ي]` on a temporary is `index-of-temporary` — bind it first); bounds checking is the impl's (a slice or array inside it traps as usual); **one `فهرسة` impl per type** for now (the associated type `ناتج` is keyed by trait and type, not by `م`), and `م` must be a named or built-in type, as for `جاي_من[غ]`; the two methods are not callable by name (`س.عند(ي)`), only through `س[ي]`. `قايمة`, slices and arrays keep their built-in indexing.

*Decision (stage 1), implemented:* **the `لفّاف` adapters take `ده` by value**, so they work on a copy and the source iterator survives (`نطّ(&ده، ن)` is the exception: moving the original is its job). Every adapter in the table exists. The last three are lazy like `حوّل`/`صفّي` (types `لفّاف_أول[ل، أ]`, `لفّاف_مرقّم[ل، أ]`, `لفّاف_بخطوة[ل، أ]`): **`أول(ن: مقاس)`** yields the first `ن` elements and stops without pulling one more from the source (the first element alone is `بعده()` itself); **`مرقّم()`** yields the pair `(مقاس، عنصر)`, counting from zero; **`بخطوة(خ: مقاس)`** yields the first element and then every `خ`-th, and a zero step traps. (`لكل (ي، ع) في …` is still dictionary-only, so the pair is taken apart with `ز.٠` and `ز.١`.)

*Decision (stage 1), implemented:* **`مطبوع.اطبع_زي_الكود` is what `@اشتق(مطبوع)` calls on the values inside.** Part 4 §7 says a derived print writes the value the way the source writes it, and that `نص` and `حرف` are wrapped in quotes and escaped. That part is **not** a syntactic check on the field's declared type inside the derive: the derive writes **one** impl for a generic type (`طبّق[ت: مطبوع] مطبوع على علبة[ت]`), and "is `ت` a string?" has a different answer per instantiation -- so static dispatch on the trait is the only place that can answer it. Hence `مطبوع` carries a default `اطبع_زي_الكود(ده، م: &مسودة)` whose body is `ده.اطبع_في(م)`, overridden by `نص` and `حرف` **only**. A hand-written impl is unaffected: it defines `اطبع_في` and inherits the default.

*Decision (stage 1):* **every built-in impl must live in the trait's own module.** `ص٦٤`, `نص` and their siblings have no defining module, so the orphan rule (Part 4 §7) makes the module of **`مطبوع`** itself the only place that can write `طبّق مطبوع على ص٦٤`. This is not an aesthetic choice: it determines the whole shape of the library — one file holding the core traits **and every one of their built-in impls**, with the `قايمة`, `قاموس`, `مسودة` and iterator impls next to their types because the type is local there. The same rule forbids registering the same (type, name) twice, so `نص.يساوي` is written **inside the `متساوي` impl**, not as an inherent method beside it (Part 4 §7.1).

*Decision (stage 1), implemented:* **the impl key must carry the trait's arguments.** `جاي_من[غ]` is a **generic** trait, so it needs one impl per `غ` on the same type (`طبّق جاي_من[مشكلة_ملف] على مشكلة_إعدادات` **and** `طبّق جاي_من[مشكلة_ذاكرة] على مشكلة_إعدادات`). With a (trait, type) key the second is a "duplicate impl" and the trait is unusable in practice. The key was widened in stage 1 together with error widening in `؟` (Part 4 §4), so `طبّق جاي_من[غ] على ت` now works once per `غ`; the library still ships no implementations of it because no conversion between the prelude's own error types is worth having.

## 3. Strings

`نص` is an immutable UTF-8 view (`مؤشر: *ثابت بايت`, `طول: مقاس`). `نص_مملوك` owns its bytes and an allocator. Methods on `نص` (also callable on `نص_مملوك` through `.نص()`):

| Method | Signature | Reads as |
|---|---|---|
| `.طول` [٠] | field, bytes, O(1) | "length" |
| `.مؤشر` [٠] | field, `*ثابت بايت` | "pointer" |
| `.بايتات()` [٠] | `[]ثابت بايت` | "bytes" |
| `.عدد_الحروف()` | `مقاس`, O(n), lenient decoding (U+FFFD per invalid byte) | "number of letters" |
| `.حروف()` [٠] | `لفّاف_حروف` — a struct with `بعده(&ده): حرف؟` (implements `لفّاف` from stage 1; عين-٠'s `لكل` accepts it structurally) | "letters" |
| `.سطور()` [٠] | `لفّاف_سطور` — `بعده(&ده): نص؟`, split on `\n` (and `\r\n`) | "lines" |
| `.حرف_عند(ي)` [٠] | `حرف؟` — decodes the scalar that starts at byte `ي` (`مفيش` when out of range or invalid); with `حرف.طول_بالبايت(ده): مقاس` (1–4) this is the hand-written lexer's loop | "the letter at" |
| `.يساوي(س)` / `==` [٠] | byte equality | "equals" |
| `.قارن(س)` [٠] | `ترتيب`, byte order | "compare" |
| `.يبدأ_ب(س)` `.ينتهي_ب(س)` [٠] | `منطقي` | "starts / ends with" |
| `.موجود(س)` [٠] | `منطقي` — substring present | "is present" |
| `.دوّر(س)` [٠] | `مقاس؟` — byte index of the first occurrence | "search for" |
| `.قلّم()` [٠] | trims ASCII and Arabic whitespace, returns a sub-view (`قلّم` = trim, as in `قلّم ضوافره`; `نضّف` is the destructor hook) | "trim" |
| `.اقسم(فاصل)` | iterator of `نص` — **stage 1**; in عين-٠ loop with `اقسم_مرة` and a `مفيش` arm (Part 5 §12's عين-٠ variant) | "divide" |
| `.اقسم_مرة(فاصل)` [٠] | `(نص، نص)؟` — in عين-٠ returns `زوج_نص؟`: the text before the first occurrence of `فاصل` and the text after it, `مفيش` when `فاصل` does not occur (or is empty) | "divide once" |

*Decision (stage 0):* `زوج_نص` is a normative عين-٠ prelude type, field names included — the golden tests read `ز.الأول` and `ز.التاني`:

```
عام نوع زوج_نص { عام الأول: نص ، عام التاني: نص }
```
| `.قص(بداية، نهاية)` | `نص؟` — byte range validated to char boundaries | "cut" |
| `.بدّل(قديم، جديد، مخ)` | `نص_مملوك والا مشكلة_ذاكرة` — every occurrence of `قديم` becomes `جديد`, left to right, non-overlapping; an empty `قديم` gives an unchanged copy | "swap" |
| `.كبّر(مخ)` `.صغّر(مخ)` | Latin case only | "upper / lower" |
| `.نسخة_سي(مخ)` | `*ثابت بايت والا مشكلة_ذاكرة` — NUL-terminated copy: `.طول + ١` bytes from `مخ`, freed by the caller with `مخ.سيب_خام(م، .طول + ١، ١)` | "C copy" |
| `.يونيكود١٦(مخ)` [٠] | `[]ط١٦ والا مشكلة_ذاكرة` — UTF-16 with NUL, for Win32 | |
| `نص.من_بايتات(ش)` [٠] | `نص؟` — validates UTF-8 | |
| `نص.من_يونيكود١٦(ش، مخ)` [٠] | `نص_مملوك والا مشكلة_ذاكرة` | |
| `نص.لزّق(أجزاء: []ثابت نص، فاصل، مخ)` | `نص_مملوك والا مشكلة_ذاكرة` | "glue" |
| `ص٦٤.من_نص(س)` [٠], `ط٦٤.من_نص`, `ع٦٤.من_نص` | `ت؟` (decimal, `0x`, Western or Arabic-Indic digits). `ط٦٤` accepts `+` and not `-`, and gives `مفيش` on overflow. `ع٦٤`: digits with one optional separator (`.` or `٫`) and an optional `e`/`E` exponent, or `0x` and an integer — and the result is **correctly rounded** (*Decision* below) | |
| `حرف.من_رقم(ن: ط٣٢)` [٠] | `حرف؟` — `مفيش` for surrogates and values above U+10FFFF (the cast `ن زي حرف` traps instead) | |

`مسودة` (builder) [٠]: `مسودة.جديد(مخ: &أي مخصص): مسودة`; `.ضيف(س: نص)`, `.ضيف_حرف(ح)`, `.ضيف_رقم(ن: ص٦٤)`, `.ضيف_بايتات(ش)` — appends never fail; an allocation failure is remembered and reported by `.نص(): نص والا مشكلة_ذاكرة` (a view) or `.اقفل(): نص_مملوك والا مشكلة_ذاكرة` (transfers ownership); `.طول`, `.فضّي()`, `.سيب()`.

*Decision (stage 0):* **`مسودة.نص()` is a view, not a copy — and it lives only as long as the draft does.** The returned `نص` points into the draft's own bytes, so the moment you write to the draft again (`ضيف`, `فضّي`, anything that grows the buffer) the string you are holding is **stale**, and dangling if the buffer moved. Code that needs a string of its own uses `.اقفل()`, which transfers ownership. This sentence lived only in a comment in the library, and the stage-1 compiler fell into it **three times** (the canonical key, diagnostic messages, method-table keys) — the fix each time was two drafts, one for the line and one for the output.

*Decision (stage 0):* **appending to a `مسودة` is amortized O(1).** The buffer doubles, so building a string with `n` appends costs O(n), not O(n²). This is not an optional optimization: a `ضيف_بايتات` that copies the whole buffer every time turns the parser into O(n²) on a large file, which happened and was fixed.

`نص_مملوك`: `.نص()`, `.طول`, `.سيب()`; implements `مطبوع`, `متساوي`, `هاش`, and `تنضيف` later (not yet: library types keep `سيب` + `بعدين`, Part 4 §13.2). `نص.طول` and `نص.مؤشر` are compiler-known read-only fields; an empty `نص` (including `""`) has a non-null pointer (Part 4 §12).

*Decision (stage 1):* **`نص.يساوي` and `نص.قارن` *are* the `متساوي` and `مقارن` impls.** Their signatures are `يساوي(ده، تاني: &ثابت نص): منطقي` and `قارن(ده، تاني: &ثابت نص): ترتيب` — with the argument type written out, because generic code `[ت: متساوي]` calls them the same way for every type. And a consequence of `&ثابت ده` at the call site: `س.يساوي(&"أ")` is **rejected** (a string literal is not an lvalue); write `س == "أ"` (the shorthand for the same function), or bind the string to a variable first.

*Decision (stage 0):* **`ص٦٤.من_نص` cannot read `ص٦٤`'s minimum.** It accumulates digits in an `ص٦٤` and negates at the end, and `٩٢٢٣٣٧٢٠٣٦٨٥٤٧٧٥٨٠٨` overflows before the negation — so `"-9223372036854775808"` returns `مفيش`. This is a real limit that every assembler and every file reader meets; the workaround is to accumulate in `ط٦٤` (which holds the value) and then `@فسّر` the bits.

*Decision (stage 1), implemented:* **`ع٦٤.من_نص` is correctly rounded, and reads everything printing writes.** The result is the `ع٦٤` nearest to the **exact** written value, ties to even — the bits C's `strtod` and Python's `float()` give for every string, however many digits it has; so every value printed with `{س}` reads back to the same bits. The syntax: an optional sign, digits (Western or Arabic-Indic) with one optional separator — `.` or `٫` (U+066B, what `:ع` writes) — and at least one digit (`.5` and `5.` are accepted), and an optional `e`/`E` exponent with its optional sign; or `0x` and a hexadecimal **integer** (no hexadecimal fraction). The three names are read exactly as they are printed: `لانهاية`, `-لانهاية` (and `+لانهاية`) and `مش رقم` — any other spelling (`inf`, `nan`) is `مفيش`. A value larger than every `ع٦٤` returns `لانهاية` with its sign, and one below half the smallest subnormal returns a signed zero (not `مفيش`: the value was read, rounding took it there — unlike `ص٦٤.من_نص`, whose overflow is `مفيش`, because integers have no infinity). Whitespace, underscores and anything after the number give `مفيش`. Nothing is allocated: the arithmetic is big integers on the stack (about a kilobyte), and up to 15 digits with a decimal exponent within ±22 it is a single multiplication or division.

Default formatting (`مطبوع` of primitives): integers in Western digits; floats as the shortest round-trip representation always with a fraction (`1.0`, `2.5`), switching to scientific outside the range `[-٤، ١٦)` and printing the special values as `لانهاية`, `-لانهاية` and `مش رقم` (Part 2 §4.1 has the rules in full); with `.ن` precision, the exact binary value rounded to nearest, ties to even (the digits C's `printf("%.nf")` prints, so golden files agree with C, Rust and Python); `منطقي` as `صح`/`غلط`; `حرف` as itself; pointers as `0x…`; `مفيش` as `مفيش`; optionals and results as their payload. `:ع` switches any number to Arabic-Indic digits **and the decimal separator too** (`٫`, U+066B); the minus sign stays ASCII `-`.

## 4. Lists: `قايمة[ت]` [٠]

| Method | Signature | Reads as |
|---|---|---|
| `قايمة[ت].جديد(مخ)` | `قايمة[ت]` | "new" |
| `.ضيف(ع)` | `فاضي والا مشكلة_ذاكرة` | "add" |
| `.ضيف_شريحة(ش: []ثابت ت)` | `فاضي والا مشكلة_ذاكرة` — one allocation and one byte copy; `ش` may come from the list itself; an owned element (`تنضيف`) traps | "add slice" |
| `قايمة[ت].من_مخزن(ش، ن، مخ)` | `قايمة[ت]` owning `ش` (allocated from `مخ`) with length `ن` ≤ `ش.طول` and capacity `ش.طول`, no copy | "from storage" |
| `.شيل()` | `ت؟` — pops the last | "take off" |
| `.دخّل(ي، ع)` | `فاضي والا مشكلة_ذاكرة` | "put in at" |
| `.شيل_من(ي)` | `ت` — removes at index, shifts | "take off from" |
| `.طول` `.سعة` | `عام(قراءة)` fields: readable everywhere, written only by `قايمة` itself | "length", "capacity" |
| `ق[ي]` | `&ت` via `فهرسة` from stage 1; **in عين-٠ a compiler-known place of type `ت`** — read, assign, `&`, `.حقل` and method receiver all work, bounds-checked against `.طول`, mutation needs a mutable list (Part 6 §2.10 *Decision*) | |
| `.شريحة()` | `[]ت` over the live elements | "slice" |
| `.موجود(ع)` `.دوّر(ع)` [٠] | `منطقي`, `مقاس؟` (`متساوي`; in عين-٠ the per-instantiation `==`) | |
| `.رتّب()` | in place (`مقارن`) | "arrange" |
| `.رتّب_ب(ف: دالة(&ثابت ت، &ثابت ت): ص٣٢)` [٠] | in place with a comparator (negative / zero / positive); stable | "arrange by" |
| `.اقلب()` | in place | "flip" |
| `.فضّي()` | length 0, keeps capacity; owned elements (`تنضيف`) are cleaned | "empty it" |
| `.احجز_سعة(ن)` | `فاضي والا مشكلة_ذاكرة` | "reserve" |
| `.سيب()` | cleans owned elements and frees storage; a second call does nothing | "let go" |
| `.لفّاف()` | iterator of `ت`; `لكل ع، ي في ق` gives indices. In عين-٠ `لكل ع في ق` (all three bind forms) is compiler-known sugar for `لكل ع في ق.شريحة()` (Part 4 §10 *Decision*) | |

`قايمة[ت]` is exactly Part 5 §20. `مجموعة[ت]` (hash set) and `طابور[ت]` (ring-buffer queue) follow the same vocabulary, `جديد` included — both are in the prelude:

| Type | Functions |
|---|---|
| `مجموعة[ت]` | `جديد(مخ)`; `.ضيف(ع): فاضي والا مشكلة_ذاكرة` (a duplicate adds nothing) `.موجود(ع): منطقي` `.شيل(ع): منطقي` (was it there?) `.طول` `.فضّي()` `.سيب()` `.لفّاف()` — a `قاموس[ت، منطقي]` inside, so the element rules are the dictionary key rules (§5) and the order is slot order; prints as `{أ، ب}` |
| `طابور[ت]` | `جديد(مخ)`; `.ضيف(ع)` at the back and `.شيل(): ت؟` from the front (first in, first out), `.ضيف_قدّام(ع)` and `.شيل_من_ورا(): ت؟` for the other end — all four amortized O(1); `.أول(): ت؟` `.آخر(): ت؟` `.عند(ي): ت؟` without removing (an owned element is refused there at compile time); `.طول` `.سعة` `.احجز_سعة(ن)` `.فضّي()` `.سيب()` `.لفّاف()` — owned elements are cleaned by `فضّي`/`سيب` as in `قايمة`; prints as `[أ، ب]` front to back |

*Decision (stage 1):* **`قايمة.رتّب()` is not stable.** An in-place heap sort over `مقارن.قارن`: O(n log n) worst case and no allocation, and equal elements may swap. The stable one is `رتّب_ب` (insertion, O(n²)).

*Decision (stage 0):* **`.شريحة()` on an empty list returns a zero-length slice, not a trap.** A list that has never allocated (its storage pointer is `مفيش`) yields the slice `{dangling pointer, 0}` under the rules of Part 4 §12 — the pointer is non-null, and the slice can be passed, iterated and copied normally. That is what lets `ضيف_شريحة(د.الأقسام[ي].البيانات.شريحة())` work with no guard on the empty section.

## 5. Maps: `قاموس[م، ق]` [٠]

Open addressing with linear probing; keys need `هاش + متساوي` — a type that implements them (such as `نص_مملوك`) is hashed by `@هاش` through `هاشه()` and compared by `==` through `يساوي`. A map that owns its keys is queried without a copy through `جيب_بـ`: `صفة مفتاح_بديل { نوع البديل ; دالة زي_مفتاح(&ثابت ده، تاني: البديل): منطقي }`, and `نص_مملوك`'s borrowed form is `نص`; the promise is that keys `زي_مفتاح` calls equal have equal `هاشه()` (O-5, 2026-09-16). (in عين-٠ the body uses `@هاش(م)` and `==` on the type parameter, which resolve per instantiation for `نص`, integers, `حرف`, pointers and payload-less unions — Part 6 §2.4).

| Method | Signature | Reads as |
|---|---|---|
| `قاموس[م، ق].جديد(مخ)` | `قاموس[م، ق]` | |
| `.ضيف(م، ق)` | `فاضي والا مشكلة_ذاكرة` — inserts or replaces | "add" |
| `.جيب(م)` | `ق؟` | "fetch" |
| `.جيب_مرجع(م)` | `&ق؟` | |
| `.شيل(م)` | `ق؟` — removes | "take off" |
| `.موجود(م)` | `منطقي` | "is present" |
| `.جيب_بـ(ك)` `.موجود_بـ(ك)` | `ق؟` / `منطقي` — by a **borrowed** key when `م: مفتاح_بديل` and `م.البديل == ك` | "fetch by" |
| `.شيل_بـ(ك)` | `(م، ق)؟` — also returns the stored key so its owner can free it | |
| `.طول` | field | |
| `.فضّي()` `.سيب()` | owned values are cleaned (and so is the value `ضيف` replaces). `جيب`/`جيب_بـ` refuse an owned value at compile time (use `جيب_مرجع`), and an owned key is refused | |
| `.لفّاف()` | iterator of `(م، ق)`; `لكل (م، ق) في قاموس` (compiler-known in عين-٠) | |

### 5.1 `ملك[ت]`: a container that frees itself

`حط ق = املك(قايمة[ت].جديد(مخ))` — `ملك[ت: يتساب]` has one field, `هو`, and implements `تنضيف` by calling `هو.اتساب()`, so the container is freed at the end of its owner's scope together with its owned elements (Part 4 §13.2). `يتساب { دالة اتساب(&ده) }` is implemented by `قايمة`, `قاموس`, `مسودة` and `نص_مملوك`, whose `سيب` is safe to call twice. Opt-in: containers without `ملك` keep `سيب` + `بعدين`.

## 6. Memory: `ذاكرة` and allocators

```
صفة مخصص: مشترك {
    دالة احجز_خام(&ده، بايتات: مقاس، محاذاة: مقاس): *بايت والا مشكلة_ذاكرة
    دالة كبّر_خام(&ده، قديم: *بايت، حجم_قديم: مقاس، حجم_جديد: مقاس، محاذاة: مقاس): *بايت والا مشكلة_ذاكرة
    دالة سيب_خام(&ده، م: *بايت، بايتات: مقاس، محاذاة: مقاس)
    // مساعدات نوعية بتعريف افتراضي فوق الخام — مش في الـ vtable، وبتتنادى على &أي مخصص كمان
    دالة احجز[ت](&ده، ن: مقاس): []ت والا مشكلة_ذاكرة
    دالة احجز_واحد[ت](&ده): *ت والا مشكلة_ذاكرة
    دالة كبّر[ت](&ده، ش: []ت، ن: مقاس): []ت والا مشكلة_ذاكرة
    دالة سيب[ت](&ده، ش: []ت)
    دالة سيب_واحد[ت](&ده، م: *ت)
}
```
The three `_خام` methods are the required, object-safe ones and form the vtable; the generic helpers are default methods instantiated at each call site over them, which is why `&أي مخصص` can call `احجز[ت]` (Part 4 §7). In عين-٠ `مخصص` is a concrete struct `{ سياق: *فاضي، احجز_خام: دالة(…)، كبّر_خام: دالة(…)، سيب_خام: دالة(…) }` with the same helper methods, calling its fields as `ده.احجز_خام(…)`; containers hold `&مخصص`.

**`مخصص: مشترك`** (D-31, Part 4 §21.2 M2): any allocator may be called from more than one thread, so every implementor must satisfy `مشترك` -- structurally, or by a `على مسؤوليتي طبّق مشترك على …` promise in its own module -- and the requirement is checked at the `طبّق` itself (`parent-marker-missing`). `نظام.مخصص_عمومي` guards its free lists with one lock word taken only after the first thread starts (before that, one byte and a branch per allocation); `ساحة` promises `مبعوت` and `مشترك` under a written contract: **one user at a time** -- handed between threads, never shared.

| Item | Meaning |
|---|---|
| `نظام.مخصص_عمومي` [٠] (thread-safe: a lock word after the first thread) | `عام حط مخصص_عمومي: مخصص` — a ready general-purpose allocator: size classes over `ذاكرة.صفحات` (`عمومي` = general-purpose, as in `دكتور عمومي`; `عام` is the visibility keyword). Use it as `&نظام.مخصص_عمومي` |
| `ذاكرة.صفحات` [٠] | `عام حط صفحات: مخصص` — a ready allocator over raw OS pages: `احجز_خام` is one `VirtualAlloc` of the size rounded up to 4 KiB (page-aligned, so any `محاذاة` ≤ 4096 is honoured), `سيب_خام` is `VirtualFree`, `كبّر_خام` allocates, copies and frees. Use it as `&ذاكرة.صفحات` |
| `ذاكرة.ساحة` [٠] | arena/bump allocator: `ساحة.جديد(أساس: &مخصص): ساحة` (chunks come from `أساس`), `.مخصص(&ده): مخصص` — **returned by value**, a `مخصص` whose `سياق` points at the arena, so the caller writes `حط مخ = الساحة.مخصص()` and passes `&مخ`; the arena must outlive every such value (a stored reference, Part 4 §13.1 rule 3); `.سيب_الكل(&ده)` frees everything at once (its `سيب_خام` is a no-op); the stage-1 compiler uses one arena per phase |
| `ذاكرة.مخزن` | bump allocator over a `[]بايت` with nothing underneath it: `مخزن.على(بايتات: []بايت): مخزن`, `.ابدأ_من_جديد(&ده)` frees everything at once, `.المستعمل(): مقاس` and `.السعة(): مقاس`. Freeing returns only the most recent allocation (like the arena); the rest goes with the whole buffer. **One user at a time** — it is handed between threads, not shared |
| `ذاكرة.مراقب` | debug allocator over any allocator: `مراقب.جديد(أساس: &أي مخصص): مراقب`; `.تسريبات(): مقاس` prints every live allocation (its number and size) to stderr and returns the count, `.عدد_الأحياء(): مقاس`, and `.اقفل(): مقاس` closes it and returns the leaks. The quarantine holds the last 64 blocks poisoned with `0xAA`, so double free, free with the wrong size and use-after-free are traps named as such. Its contract is **one user at a time**: the owner is the thread that created it (`مضيف_رقم_الخيط`), and any other thread traps |
| `ذاكرة.انسخ(هدف: *بايت، مصدر: *ثابت بايت، ن: مقاس)` [٠] | memcpy (compiler-known loop in stage 0) |
| `ذاكرة.املا(م: *بايت، قيمة: بايت، ن: مقاس)` [٠] | memset |
| `ذاكرة.صفّر(م: *بايت، ن: مقاس)` [٠] | zero |
| `ذاكرة.قارن(أ: *ثابت بايت، ب: *ثابت بايت، ن: مقاس): ص٣٢` [٠] | memcmp. *Decision (stage 0):* the result is normative, not just its sign: `0` when the `ن` bytes are equal (so always for `ن == ٠`); otherwise `(أ[ي] زي ص٣٢) - (ب[ي] زي ص٣٢)` for the first index `ي` where the bytes differ, the bytes read as unsigned — negative when `أ` sorts first, positive when `ب` does |
| `ذاكرة.شريحة_من(م: *ت، ن: مقاس): []ت` [٠] | `على مسؤوليتي دالة` — pointer + length → slice; `ن == ٠` yields the dangling empty slice; `م` is a non-null `*ت` by type |
| `صندوق[ت]` | single-owner heap box (in the prelude): `صندوق[ت].جديد(مخ، قيمة): صندوق[ت] والا مشكلة_ذاكرة`, `.قيمة(): &ت` and `.قراية(): &ثابت ت` (a trap after the box is freed), `.طلّع(): ت` (moves the value out and returns its storage), `.سيب()` (cleans an owned value; the second call does nothing). Implements `يتساب` (so `املك(صندوق…)` frees it by itself) and `مطبوع` — **stage 1** (Part 6 §4 does not ship it; عين-٠ code allocates with `احجز_واحد[ت]`) |
| `عداد_مرجعي[ت]` and `عداد_مرجعي_ذرّي[ت]` | a heap value with several owners, by **explicit** reference counting over `تنضيف` (in the prelude): `جديد(مخ، قيمة): ده والا مشكلة_ذاكرة` (count 1), `.شارك(): ده` (one more owner), `.قيمة(): &ثابت ت` (read-only), `.العدد(): مقاس`, `.نفس(&تاني): منطقي`. They implement `تنضيف` like `ملك[ت]`: the value moves and is never copied, `نضّف` at the end of each owner's scope decrements, and the last one cleans the value (if owned) and frees the block. No weak references (a cycle is never freed); `مطبوع` when `ت: مطبوع` (prints the inner value; interpolating `{ع}` is a borrow and leaves the count alone — Part 4 §13.2). **Threads:** `عداد_مرجعي` counts in a plain word and holds a raw pointer, so it is neither `مبعوت` nor `مشترك`, and a reference to it for a crew child is refused at compile time; the atomic twin counts in a `ذرّي[مقاس]` (relaxed increment; release decrement followed by an acquire load before freeing) and is `مبعوت` and `مشترك` when `ت: مبعوت + مشترك`. A child takes its owner with `شارك()` from a captured reference (C2), because a closure cannot capture by value a value that is cleaned up |

## 7. Files: `نظام.ملفات` [٠]

```
نوع مشكلة_ملف { يا مش_موجود يا ممنوع يا مسار_بايظ يا نظام(كود: ط٣٢) }
```
(`مش_موجود` carries no path — the caller passed it; `نظام` carries the OS error code; a broken pipe or a disconnected device surfaces as `نظام(كود)`. Part 4 §4 quotes this definition.)

| Function | Signature | Reads as |
|---|---|---|
| `ملفات.افتح(مسار: نص)` | `ملف والا مشكلة_ملف` — read | "open" |
| `ملفات.اعمل(مسار)` | `ملف والا مشكلة_ملف` — create/truncate for writing | "make" |
| `ملفات.افتح_للكتابة(مسار)` | `ملف والا مشكلة_ملف` — append: an existing file is kept, a missing one is created. It is `افتح_للتعديل` plus `روح_ل(حجم)`, so the position is fixed once at open (not `O_APPEND`) | "open for writing" |
| `ملفات.موجود(مسار)` | `منطقي` | "exists" |
| `ملفات.امسح(مسار)` | `فاضي والا مشكلة_ملف` | "erase" |
| `ملفات.امسح_مجلد(مسار)` | `فاضي والا مشكلة_ملف` — removes an **empty** directory; a non-empty one is refused, a missing one is "not found" (Owais ق-٣٤) | "erase folder" |
| `ملفات.اقرا_كله(مسار، مخ)` | `[]بايت والا مشكلة_ملف` | "read all of it" |
| `ملفات.اكتب_كله(مسار، بيانات: []ثابت بايت)` | `فاضي والا مشكلة_ملف` | |
| `ملفات.اقرا_مجلد(path, alloc, target: &قايمة[عنصر_مجلد])` | `فاضي والا مشكلة_ملف` -- appends the directory's entries to `target`, `عنصر_مجلد { الاسم: نص_مملوك، مجلد: منطقي }`, **sorted by bytes** (the same result on every system), without `.` and `..`; a link to a directory counts as a directory, and each name is released with `.الاسم.سيب()` (ط-١٠) | "read directory" |
| `ملف.اقرا(&ده، مخزن: []بايت)` | `مقاس والا مشكلة_ملف` — 0 at end | "read" |
| `ملف.اكتب(&ده، بيانات: []ثابت بايت)` | `مقاس والا مشكلة_ملف` | "write" |
| `ملف.حجم(ده)` | `ط٦٤ والا مشكلة_ملف` | "size" |
| `ملف.روح_ل(&ده، موضع: ط٦٤)` | seek to that byte from the start of the file; never fails (*Decision* below), and `ملف.موضع: ط٦٤؟` is readable | "go to" |
| `ملف.اقفل(&ده)` | | "close" |
| `نظام.إدخال` `نظام.إخراج` `نظام.أخطاء` [٠] | the standard handles as `ملف` (input / output / the error *stream*, plural so it never reads as one `مشكلة`; `دخل` means income and `خرج` is a past-tense verb) | |
| `نظام.اقرا_سطر(مخ)` | `نص_مملوك؟ والا مشكلة_ملف` from stdin — the line without its final `\n` or `\r\n` (a lone `\r` belongs to the line), a last line with no terminator is returned like any other, and `مفيش` when input ends. It reads byte by byte with no buffer of its own (what follows the line stays in the input), and returns the bytes as they are, without UTF-8 validation | "read a line" |

*Decision (stage 1):* **the position `روح_ل` sets lives in `ملف` itself, not in the operating system.** `ملف` has a third field, `عام(قراءة) موضع: ط٦٤؟`; `مفيش` (what `افتح`/`اعمل` return) means `اقرا`/`اكتب` follow the system's position exactly as before. After `روح_ل` both work from that position and advance it, over the surface's `اقرا_عند`/`اكتب_عند` — so there is no new element in `نظام.مضيف`, the function works on every system that has files (Windows, Linux, macOS, WASI, Owais), and it cannot fail because it makes no system call: a position past the end reads zero (end of file) and writing there grows the file, and a handle with no positions (a pipe, a console) reports its error from the first `اقرا`/`اكتب` afterwards. The price: code that builds a `ملف` with a struct literal writes `موضع: مفيش`, and the system's own position does not move (a program inheriting the handle does not see it).

Paths are `نص` (UTF-8); the Windows layer converts to UTF-16 internally. `مشكلة_ملف` and `مشكلة_ذاكرة` implement `مطبوع` and `متساوي`, so user error types that wrap them can be `@اشتق(مطبوع)`.

The three standard handles are the one place the Windows layer looks at *what* it is writing to: `ملف.اكتب` on a handle for which `GetConsoleMode` succeeds converts the bytes to UTF-16 and calls `WriteConsoleW`, so Arabic prints correctly in a console whatever the code page; on any other handle (a file, a pipe, a redirect) the UTF-8 bytes go out unchanged through `WriteFile`, so redirected output is byte-comparable in the golden tests (Part 6 §4).

*Decision (stage 1):* **reading is the mirror of writing, and it is still missing.** The "UTF-8 bytes" guarantee on input covers **redirected** input only. Reading from a **console** goes through `ReadFile`, which returns bytes in the console's code page rather than UTF-8 — so Arabic typed at the keyboard comes back corrupted. The correct path is `ReadConsoleW` plus a UTF-16 → UTF-8 converter on the handle for which `GetConsoleMode` succeeds, exactly mirroring the write path, and it is **deferred**. Written here so the guarantee is understood at its limits.

*A note on testing both paths:* any ordinary test (output on a pipe) exercises the `WriteFile` path only, and the `WriteConsoleW` path stays uncovered. The one method that worked for exercising it is a pseudo-console, and with it comes the trap that `STARTF_USESTDHANDLES` cancels the console attachment. That is worth writing down so nobody rediscovers it.

## 8. Operating system, time, math

| Function | Signature | Reads as |
|---|---|---|
| `نظام.وسيطات(مخ)` [٠] | `[]نص والا مشكلة_ذاكرة` — argv (UTF-16 → UTF-8 on Windows); `وسيط` is the CS word for an argument, `وسائط` would read as "media". *Decision (stage 0):* the slice is the **whole** command line as `CommandLineToArgvW` splits it: element `٠` is the program's own path and the user's arguments start at `١`, so a program run with no arguments sees `.طول == ١`. The `[]نص` itself is one allocation from `مخ` and is released with `مخ.سيب(كلها)`; the UTF-8 text the strings point into is converted once, on the first call, into a buffer that lives for the rest of the process (a documented one-time allocation, at most the command line's size), so the strings stay valid after the slice is freed | "arguments" |
| `نظام.بيئة(اسم: نص)` | `نص؟` -- the environment is read once and lives until the process ends; the name is case-insensitive on Windows and exact elsewhere, and always "none" without an OS (ط-٢) | "environment" |
| `نظام.مجلد_مؤقت()` | `نص` with no trailing separator: `GetTempPathW` on Windows, `TMPDIR` or `/tmp` on Linux | "temp directory" |
| `نظام.اطلع(كود: ص٣٢)` [٠] | exits immediately; diverges | "leave" |
| `نظام.عند_الوقف(ف: دالة(نص))` | installs the panic hook: the trap routine calls `ف` with the message (`file:line:col: reason`) before writing its line and exiting with 3 -- on native Linux, macOS and Windows, through C, and on the native 32-bit rows and their boards; freestanding on arm64 the trap calls it, then the kernel's `__ain_panic_hook` slot, then spins. `ريسك٦٤`, `واسم٣٢` and freestanding `x64` refuse it by name. `وقّف`/`اتأكد` with a message **go through the hook like any trap** (2026-10-13): the hook receives the whole line (`file:line:col: message`, interpolated values rendered) before it is written to the error stream, and the exit code is 3 -- on every target with an output device (the three operating systems, the C path and the boards); what the hook sees is cut at 384 bytes (4096 through C) while the written line is complete. Without an output device the message must be a constant string and is delivered from the trap table as before | "on halt" |
| `نظام.عند_الطباعة(ف: دالة(ط٣٢، []ثابت بايت))` | installs the output hook of a freestanding build: everything `اطبع`/`اكتب`/`اطبع_خطأ` and the trap line write afterwards goes to `ف` with the channel (1 output, 2 error -- the `__ain_write` contract) and the bytes. Before it is installed a board writes to its descriptor's `جهاز_الخرج` and an image with no device drops the bytes. On a hosted target it is refused by name at build time | "on print" |
| `نظام.شغّل(path, args: []ثابت نص, alloc)` | `ص٣٢ والا ط٣٢` -- runs a program, waits for it to finish, returns its exit code (ق-١٤). The environment and standard handles are inherited; the error is the OS code | "run" |
| `نظام.شغّل_بمهلة(path, args, timeout_ms: ط٣٢, alloc)` | `ص٣٢؟ والا ط٣٢` -- like `شغّل`, but a program that does not finish in time is **killed** (`TerminateProcess` / `SIGKILL`); the call returns only once it is really dead, with "none" (ق-١٨). "None" means the kill is what stopped it: a program that managed to finish on its own returns its code. Only the program itself is killed, not what it started | "run with a timeout" |
| `نظام.شغّل_وامسك(path, args, out: &قايمة[بايت], timeout_ms: ط٣٢, alloc)` | `ص٣٢؟ والا ط٣٢` -- runs a program and captures stdout and stderr **together** (one pipe, in order) into `out` until it finishes, returning its exit code; on timeout it is killed and the result is "none", keeping what was captured (ط-١١). 0xFFFFFFFF means no timeout | "run and capture" |
| `نظام.ابدأ_عملية(path, args, alloc)` | `عملية والا ط٣٢` -- does not wait; `عملية` has `.اقرا_المتاح(&out): منطقي والا ط٣٢` (non-blocking, true once output ends), `.استنى(timeout_ms)`, `.اقتل()` and `.اقفل(): ص٣٢` (waits and closes the handles, once). No console window on Windows (`CREATE_NO_WINDOW`); `pipe2` and `ppoll` on Linux | "start process" |
| `نظام.شبكة.اتصل(address: ط٣٢, port: ط١٦)` | `مقبس والا ط٣٢` -- a TCP client socket over numeric IPv4 (ق-١٧); `شبكة.عنوان(a, b, c, d)` builds the address, and the socket has `.اكتب(data)` `.اقرا(buffer)` `.اقرا_بمهلة(buffer, timeout_ms): مقاس؟ والا ط٣٢` ("none" when nothing arrived in time) `.اقفل()`. No DNS | "connect" |
| `نظام.شبكة.استمع(address, port)` | `مستمع والا ط٣٢` -- a TCP server (Awwam ط-٢): `.اقبل(): مقبس والا ط٣٢`, `.المنفذ()`, `.اقفل()`; port 0 lets the OS pick | "listen" |
| `نظام.شبكة.افتح_udp(address, port)` | `مقبس_udp والا ط٣٢` -- UDP (ط-١): `.ابعت_لـ(address, port, data)`, `.استقبل(buffer, timeout_ms): رسالة؟ والا ط٣٢` (count, sender address and port), `.المنفذ()`, `.اقفل()` | "open UDP" |
| `نظام.شبكة.اتصل٦` `استمع٦` `افتح_udp٦` (address: `عنوان٦`, port) | IPv6 (Awwam ط-١٠): `عنوان٦ { بايتات: [١٦]بايت, نطاق: ط٣٢ }` (network order, and the interface number for link-local addresses); `شبكة.محلي٦()` is `::1`, `شبكة.أي٦()` is `::`, `شبكة.حلل_عنوان٦(text): عنوان٦؟` reads RFC 4291 text (`::` compression, a dotted IPv4 tail, a numeric `%scope`). The sockets are the same types; UDP adds `.ابعت_لـ٦(address, port, data)` and `.استقبل٦(buffer, timeout_ms): رسالة٦؟`. Listening on `أي٦()` also takes IPv4 on Linux and macOS but not on Windows — each system's default | "connect 6" |
| `نظام.عشوائي(buffer: []بايت)` | `فاضي والا ط٣٢` -- fills the buffer from the OS cryptographic generator (ط-٣): `getrandom`, `getentropy`, `BCryptGenRandom` | "random" |
| `وقت.دلوقتي_نانو()` | `ص٦٤` — monotonic nanoseconds, on every host (ق-٢١) | "now in nanoseconds" |
| `وقت.دلوقتي_يونكس()`, `وقت.دلوقتي_يونكس_نانو()` | `ص٦٤` — wall-clock seconds / nanoseconds since 1970-01-01 UTC (Awwam ط-٩); jumps if the machine's clock is set, so measure durations with the monotonic clock | "now, Unix" |
| `وقت.تاريخ_من_يونكس(ثواني)`, `وقت.يونكس_من_تاريخ(ت)` | `تاريخ { سنة شهر يوم ساعة دقيقة ثانية }` and back — proleptic Gregorian UTC, exact for negative years | "date from Unix" |
| `وقت.نام(نانو: ص٦٤)`, `وقت.نام_لحد(موعد: ص٦٤)` | sleep for a duration, or until an absolute point on the same clock; never returns early | "sleep", "sleep until" |
| `وقت.الساعة()` | `تاريخ` — the UTC wall clock now (`تاريخ_من_يونكس(دلوقتي_يونكس())`) | "the clock" |
| `رياضيات.جذر` [٠] `مطلق` [٠] `أكبر` [٠] `أصغر` [٠] `قوة` `قرّب` `أرضية` `سقف` | on `ع٦٤`/`ع٣٢` (and integers where meaningful); the module is `رياضيات` — `رياضة` means sports to every modern Egyptian. What exists, on `ع٦٤`: `أرضية(س)`, `سقف(س)` and `قرّب(س)` return `ع٦٤` (ties in `قرّب` go **away from zero**, C's `round`; a zero keeps its sign, infinities and NaN pass through) — computed on the bits of the value, so every row gives the same result; `قوة(أساس: ع٦٤، أس: ص٦٤): ع٦٤` takes an **integer** exponent by repeated squaring (`x⁰ = 1`; exact when the power is exactly representable, within a few units in the last place otherwise; a fractional exponent waits for logarithm and exponential); and `قوة_صحيحة(أساس: ص٦٤، أس: ط٣٢): ص٦٤؟` (`مفيش` on overflow) | sqrt, abs, max, min, pow, round, floor, ceil |
| `عشوائي.جديد(بذرة: ط٦٤): مولّد`, `.رقم(): ط٦٤`, `.بين(بداية: ص٦٤، نهاية: ص٦٤): ص٦٤` | the seeded pseudo-random generator, module `عشوائي` (`هات عشوائي`): **xoshiro256\*\*** with the 64-bit seed expanded to the 256-bit state by **SplitMix64**, so a seed gives the same sequence on every row (not for cryptography — that is `نظام.عشوائي`). `.رقم()` is the next 64 bits; `.بين` draws from the half-open `[بداية، نهاية)` without bias (a draw below `(2⁶⁴ − n) % n` is thrown away), and an empty range traps. The state is plain data: a copy is an independent generator continuing from the same point. No allocation, no system call. *Decision (2026-10-13):* this row used to read `.في(أ..ب)`; `في` is a keyword, which the naming rule at the top of this part forbids as a library name, and `أ..ب` is not a value until `مدى[ت]` exists (§1) — hence `بين` with two bounds | "random" |

## 9. Threads and synchronization: `ذرّيات`, `معدن`, `خيوط`

Three modules; the language itself has five intrinsics, three markers and one rule (Part 4 §21): **`ذرّيات`** is loaded in every build and needs no OS; **`معدن`** is for kernels and freestanding code (on a target with an OS every reached call is refused by name); **`خيوط`** sits on the `نظام.مضيف` surface (Windows and Linux today). Every function that may sleep is `@بيستنى`, and an interrupt handler must not reach one (H1). A trap on any thread ends the whole process with one message (S6).

### 9.1 `ذرّيات`

| Item | Signature | Reads as |
|---|---|---|
| `ذرّي[ت]` | `{ }` zeroed, or `.جديد(ق)`; `.اقرا()` `.اكتب(ق)` `.زوّد(ن): ت` `.نقّص(ن): ت` `.بدّل(ق): ت` `.بدّل_لو(قديم، جديد): ت` `.و_بتّي(ن)` `.أو_بتّي(ن)` `.إما_بتّي(ن)` `.خام(): *ت` -- all `&ثابت ده` | "atomic", "add", "swap if" |
| ordering twins | `اقرا_مرتاح` `اكتب_مرتاح` `زوّد_مرتاح` `نقّص_مرتاح` `اقرا_اكتساب` `اكتب_إطلاق` `بدّل_اكتساب` `بدّل_إطلاق` `نقّص_إطلاق` `بدّل_لو_اكتساب` `بدّل_لو_اكتساب_إطلاق` `زوّد_اكتساب_إطلاق` `بدّل_اكتساب_إطلاق` -- the default is sequential and there is no run-time ordering; the rare rest via `خام()` | |
| `علم` | `.ارفع()` `.نزّل()` `.مرفوع(): منطقي` `.ارفع_لو_نازل(): منطقي` | "flag raised" |
| `حلقة[ت]` | `.جديدة(مخزن: []ت)`, or a literal over a static global buffer; `.جرّب_ابعت(ق): منطقي` `.جرّب_استلم(): ت؟` `.عددها()` `.سعتها()` -- single producer, single consumer, never waits | "ring" |
| `استنى_شوية()` | a `yield`/`pause` hint inside a spin loop, not a sleep | |

### 9.2 `معدن`

| Item | Signature | Reads as |
|---|---|---|
| `امنع_المقاطعات(): حالة_مقاطعات` `استرجع_المقاطعات(ح)` `من_غير_مقاطعات[ن](ف): ن` | masking nests | "block", "restore" |
| `افتح_المقاطعات()` `نام_لحد_مقاطعة()` | `msr daifclr` / `wfi` | |
| `قفل_دوّار[ت]` | `.جديد(ق)` `.امسك(): ماسك_دوّار[ت]` `.جرّب(): ماسك_دوّار[ت]؟` `.جوه[ن](ف: دالة(&ت): ن): ن` (the safe form: the reference lives for the call); the guard's `.قيمة(): &ت` `.سيب()` -- masks the holder's interrupts and spins on an atomic cell. `قيمة()` returns a **reference borrowed from the guard** (Part 4 §13.2 rule 5, 2026-10-13): reading it after `سيب()` or after the guard leaves scope, and returning it from the function the guard is local to, are compile errors -- so the access needs no `على مسؤوليتي`. `خيوط.ماسك.قيمة()` is still `*ت` (the same change applies there; it has many callers inside the library) | "spin lock" |
| `حجم_كتلة_الخيط()` `جهّز_كتلة_الخيط(كتلة)` | the per-core `@محلي_للخيط` block | |

### 9.3 `خيوط`

| Item | Signature | Reads as |
|---|---|---|
| `شغّل[ت، د](مخ: &أي مخصص، خيارات: خيارات_خيط، ف: د)` | `خيط[ت] والا مشكلة_خيط`; `د: دالة(): ت + مبعوت + مستقل` -- every capture by value (C1). Block and closure copy from `مخ`, stack from the host | "run" |
| `شغّل_على[ت، د](ك: &كتلة_خيط[ت]، مكدس: []بايت، ف: د)` | the same payload with no allocation: block and stack from the caller, and the block must not move while the thread runs | "run on" |
| `خيط[ت]` | `.استنى(&ده): ت` (`@بيستنى`; a second wait traps) `.خلص(&ده): منطقي` -- no detach (S4) | "wait for" |
| `خيارات_خيط { حجم_المكدس }` `مشكلة_خيط { مفيش_ذاكرة، النظام_رفض(كود)، مكدس_صغير، مفيش_مكان }` | `حجم_المكدس = ٠` is the target default (8 MiB); `مفيش_مكان` is for `طاقم.افتح_على` | |
| `حضّر[ت، د](ك: &كتلة_خيط[ت]، مكدس: []بايت، ف: د)` | the same payload as `شغّل_على` without starting a thread at the OS: the block, the closure copy and `@محلي_للخيط` are in place and `خ.قمة_المكدس(): مقاس` is the aligned top. A kernel's or RTOS's start routine starts the thread there with `__ain_thread_entry(كتلة)` (C call), and `استنى` waits on the done flag (there is no OS handle) | "prepare" |
| `عدد_المعالجات(): مقاس` `سيب_الدور()` | | |
| `كسول[ت]` | `{ }`; `.جيب[د](&ثابت ده، ف: د): &ثابت ت` (`@بيستنى`) `.اتحسبت(): منطقي` — computed exactly once on the first `جيب`, over `مرة_واحدة`; after that one atomic read and a reference | "lazy", "get" |
| `قفل[ت]` | `{ محمي: … }` as a folded constant, or `.جديد(ق)`; `.امسك(): ماسك[ت]` (`@بيستنى`) `.جرّب(): ماسك[ت]؟` `.جوه[ن](ف: دالة(&ت): ن): ن`; the guard's `.قيمة(): *ت` `.سيب()` -- the lock owns its data; not reentrant, not fair, no poisoning | "lock", "grab", "inside" |
| `منبّه` | `.استنى(م: &ماسك[ت])` `.استنى_لحد(م، شرط)` `.استنى_بمهلة(م، ملي): منطقي` `.نبّه()` `.نبّه_الكل()` -- condition variable; spurious wakeups are real | "alarm", "notify" |
| `مرة_واحدة` | `{ }`; `.نفّذ(ف: دالة())` (`@بيستنى`) `.اتنفّذت(): منطقي` -- runs the function exactly once however many threads call it | "once" |
| `قناة[ت]` | `.جديد(مخ، سعة): قناة[ت] والا مشكلة_ذاكرة` `.على(مخزن: []ت)` (no allocation); `.ابعت(ق): فاضي والا مقفولة` `.استلم(): ت؟` (none = closed and drained) `.ابعت_بمهلة(ق، ملي): منطقي والا مقفولة` `.استلم_بمهلة(ملي): ت؟` `.جرّب_ابعت(ق): منطقي` `.جرّب_استلم(): ت؟` `.اقفل()` `.سيب()` | "send" / "receive": «ابعتلي وأنا هستلم» |
| `اختار(حالات: []حالة_اختيار): مقاس` | `حالة_اختيار { استلام(طرف)، إرسال(طرف)، ملغي(إلغاء)، مهلة(ملي) }` over `&ثابت أي طرف_قناة` -- returns the index of a ready case; the scan's starting case rotates on every call, so no ready case starves; then `جرّب_…` and loop if another thread got there first. Each case hangs a `عقدة_مستني` on its own end before the first scan, so the end that changes wakes only the waiters on *it* (not every waiter in the process); at most `أقصى_حالات_اختيار` = 64 cases per call | "choose" |
| `إلغاء` | `.الغي()` `.اتلغى(): منطقي` `.استنى_الإلغاء()` `.استنى_الإلغاء_بمهلة(ملي): منطقي` -- cooperative, no implicit checkpoints | "cancel" |
| `طاقم[غ]` | `.افتح(مخ، ف: دالة(&ثابت طاقم[غ]): فاضي والا غ): فاضي والا غ` -- runs the body on the calling thread and always waits for every child (and grandchild) before returning; `.شغّل(ف)` `.شغّل_بخيارات(خيارات، ف)`: `فاضي والا مشكلة_خيط` with `ف: … + مبعوت` (capturing by reference from outside the team is allowed, C2); `.الغي()` `.اتلغى()` `.الإلغاء(): &ثابت إلغاء` `.سياسة(سياسة_الطاقم { أول_مشكلة_توقّف، استنى_الكل، أول_نجاح })`; and `.افتح_على(كتل: []كتلة_خيط[فاضي]، مكادس: [][]بايت، ف)` is a crew with **no allocator**: child N takes block N and stack N, and once they run out `شغّل` returns `مشكلة_خيط.مفيش_مكان` | "crew", "open" |
| `لكل_متوازي[غ، ت، د](ط: &ثابت طاقم[غ]، ش: []ثابت ت، ف: د)` | `فاضي والا مشكلة_خيط`; `د: دالة(&ثابت طاقم[غ]، []ثابت ت): (فاضي والا غ) + مبعوت` — one chunk per processor, the first on the calling thread and the rest as children of `ط`, returning when all of them are done. `لكل_متوازي_بكتابة` is the same over writable slices (no two chunks overlap). A chunk's problem reaches the crew like any child's | "for each parallel" |
| `قفل_قراءة_كتابة[ت]` | `{ محمي: … }` constant literal, or `.جديد(ق)`; `.اقرا(): ماسك_قراءة[ت]` and `.اكتب(): ماسك_كتابة[ت]` (`@بيستنى`), `.جوه_قراءة[ن](ف: دالة(&ثابت ت): ن): ن` and `.جوه_كتابة[ن](ف: دالة(&ت): ن): ن`; the guards have `.قيمة(): *ثابت ت` / `*ت` and `.سيب()` -- many readers together or one writer alone. **Writers are preferred:** once one is waiting, new readers wait behind it (a reader passes through a gate the writer holds). Not reentrant, no upgrade from read to write, no poisoning | "read-write lock" |
| `ورشة` | `.جديد(مخ، عدد، خيارات: خيارات_خيط): ورشة والا مشكلة_خيط` (`عدد = ٠`: one worker per processor); `.شغّل[د](ف: د): فاضي والا مشكلة_خيط` with `د: دالة() + مبعوت + مستقل` (every capture by value, C1; `مفيش_ذاكرة` if the closure copy cannot be allocated); `.استنى_الكل()` (`@بيستنى`: the queue is empty and everything sent has finished; not to be called from inside a job); `.اقفل(ده)` (queued jobs finish first, then the workers are joined and the memory returned) -- a fixed number of threads on one queue, for work that outlives a scope; a job has no result (send it through a `قناة`), and a reference to the workshop is `مشترك` | "send the job to the workshop" |

**Markers in the library:** `ذرّي[ت]`, `علم`, `منبّه`, `مرة_واحدة` and `إلغاء` are always `مبعوت` and `مشترك`; `قفل[ت]`, `قناة[ت]`, `طاقم[غ]`, `حلقة[ت]` and `قفل_دوّار[ت]` when `ت: مبعوت`; `قايمة[ت]` and `قاموس[م، ق]` are `مبعوت` when their elements are (they own their buffers; not `مشترك`, because the methods taking `ده` by value hand out a mutable buffer); `خيط[ت]` is a value handle. The full table is Part 4 §21.2.

**Threads without an OS:** the thread hooks in `معدن` and `واسي` are refused by name at build time (WASI preview 1 has no threads, and a bare board has no scheduler), so `شغّل` and `شغّل_على` do not exist there. What does exist is `حضّر`, `طاقم.افتح_على`, `قفل`, `قناة` and `اختار` over `ذرّيات` — a kernel or RTOS starts the threads itself and uses the rest of the library unchanged.

**On macOS:** the whole module runs on `ماك-arm64` and `سي-ماك-arm64` (the `خيوط/` goldens run there).

## 10. Testing and tooling

`@اختبار` functions plus `اتأكد`, `اتأكد_يساوي(أ، ب)`, `اتأكد_مشكلة(تعبير)`; run with `عين اختبر`. Both are in the prelude and trap like `اتأكد`: `اتأكد_يساوي[ت: متساوي + مطبوع](أ: ت، ب: ت)`, when `أ == ب` is false, prints `اتأكد_يساوي: «أ» مش «ب»` on stderr and traps; `اتأكد_مشكلة[ت، غ](ن: ت والا غ)` traps if the result is `تمام` — the expression is evaluated normally and its result is what is checked, because a trap cannot be caught (Part 4 §4), so "this expression traps" is not something a function can assert. Their trap line carries a position inside the library, not the caller's. CLI verbs: `عين ابني` (build; `--مكدس=` sets the stack reserve, `--بدون_نظام` builds freestanding), `عين شغّل` (run), `عين اختبر` (test), `عين نسّق` (format — `نسّق` is what Egyptians say for formatting a document; `نضّف` would suggest deleting things), `عين افحص` (check only, with the lints named in Parts 1–2), `عين وثّق` (docs). Package file: `عين.حزمة` (dependency directories, `مكدس`, and `ذرّيات = "عتاد" | "مقاطعات" | "قفل_عتاد"`, which overrides the descriptor's derived method; `--ذرّيات=` on the command line overrides that in turn -- Part 4 §23.1).

## 11. The target: `هدف`

`هات هدف` (not in the prelude). Types: `آلة { أرم٦٤ س٦٤ أرم٣٢ ريسك٣٢ واسم٣٢ ريسك٦٤ }`, `نظام_تشغيل { ويندوز لينكس ماك من_غير_نظام واسي عويس }`, `خلفية { أصلية سي }`, `طرف { صغير كبير }`. Constants (`@مدمج`, filled by the compiler from the target descriptor): `الآلة الخلفية النظام الطرف اللوحة المعالج`, the capabilities `فيه_نظام فيه_لوحة فيه_ملفات فيه_جهاز_خرج فيه_استيراد فيه_تجميع فيه_مقاطعات فيه_عشري فيه_عشري٦٤ فيه_قسمة فيه_مكتبة_نظام`, `أكبر_ذرّية الأنوية` from the descriptor, `الذرّيات: طريقة_ذرّيات { عتاد مقاطعات قفل_عتاد }`, and `عرض_المؤشر = @حجم(مقاس)`. `آلة.واسم٣٢` is the WebAssembly machine at both widths: on the `واسم٦٤` (memory64) row `الآلة` is still `واسم٣٢` and `عرض_المؤشر` is 8 — `آلة` gains no variant, so an exhaustive `شوف` stays exhaustive, and code that must tell them apart asks the width. The rules are in part 4 §23.

The library's system layer runs on surfaces (part 4 §23.4): `نظام`, `ذاكرة` and `نظام.ملفات` talk to the surface `نظام.مضيف` (17 `مضيف_…` elements and `وسيطات_مضيف`) and its alternatives `نظام.ويندوز` and `نظام.لينكس`; `نظام.لينكس` talks to the surface `نظام.نواة_لينكس` (syscall numbers and the `stat` layout by machine, with the raw `نداء٠..٦` layer shared). The UTF-8/UTF-16 converter lives in `ترميز`. No module outside `نظام/` imports a specific system module or contains `بره`.

**No OS and boards (M13).** `نظام.معدن` is the `نظام.مضيف` alternative on the no-OS C rows: writes to handles 1 and 2 go to the `ain_host_write` hook, pages come from `ain_host_alloc`, exit is `ain_host_exit`; files return "not implemented", arguments are empty, and threads are refused by name at build time. `هات لوحة` is a surface implemented by one module per board (`لوحات.lm3s6965evb`, `لوحات.netduinoplus2`, `لوحات.sifive_e`): `الاسم: نص`, `جهّز()` (called by the boot code), `شغّل_النبض(هرتز: ط٣٢)`, and `الليد.علّي()`/`وطّي()`.

**WASI (M14).** `نظام.واسي` is the `نظام.مضيف` alternative on `النظام = واسي`: write, read, open, unlink and stat come from `wasi_snapshot_preview1` relative to handle 3, arguments from `args_get`, pages from `memory.grow` (`@مدمج صفحات_واسم`), exit is `proc_exit`; `ملفات.اقرا_مجلد` is `path_open` with `OFLAGS_DIRECTORY` plus `fd_readdir` (following the cookie until the entries run out; a symlink or an unknown type is asked about with `path_filestat_get`); and all of `وقت`: the monotonic and wall clocks from `clock_time_get`, and sleeping is `poll_oneoff` with one **relative** clock subscription recomputed until the deadline arrives (an absolute one hangs under `node:wasi`); threads and spawning processes are refused by name at build time. On `من_غير_نظام-واسم٣٢` the alternative is `نظام.معدن`, as on the C rows.

**Hardware and real time (M15).** `هات عتاد`: the traits `دبوس_خرج { علّي وطّي اقلب }`, `دبوس_دخل { عالي }`, `آي٢سي { اكتب اقرا اكتب_واقرا }`, `إس_بي_آي { بدّل }`, `يوارت { اكتب اقرا }` and `مؤخّر { استنى_ميلي استنى_مايكرو }`, with the error `مشكلة_عتاد { مش_موجود مرفوض مشغول ما_ردّش مش_مدعوم نظام(ص٦٤) }`. `عتاد.لينكس` implements them over raw kernel calls: `افتح_دبوس(chip, line, output)`, `افتح_i2c(path)`, `افتح_spi(path, speed)`, `افتح_منفذ(path, speed)` and `مؤخّر_لينكس`. `خيوط.لينكس`: `ثبّت_على_نواة(n)`, `الأنوية_المسموحة()`, `اقفل_الذاكرة()` and `أولوية_حقيقية(n)`. `وقت`: `دلوقتي_نانو()`, `نام_لحد(deadline)` (absolute, monotonic clock) and `نام(duration)` — on every host and on WASI (§8); freestanding, a reached use is refused by name. `نظام.عند_الوقف(ف: دالة(نص))` was implemented on native Linux first (a trap calls `ف` with the message, then writes its line and exits with 3) and later on the other rows (the §8 table).

**Software float and the native 32-bit rows (M16).** `عشري_برمجي` is the library module that provides `ع٣٢`/`ع٦٤` on native `ريسك٣٢`/`أرم٣٢`/`أرم٣٢-م٠`: add, subtract, multiply, divide, compare (code 0 less, 1 equal, 2 greater, 3 unordered), conversions to and from integers and square root in integer arithmetic under IEEE 754 rules (round-to-even, subnormals, Arm NaN propagation), and `نسق` prints exactly as the C route's `ain_fmt_f64`. The checker instantiates its functions itself when such a row is the target; programs do not call it by name. `نظام.معدن` on these rows has its hooks inside the image (semihosting or the descriptor's driver), `امنع_المقاطعات`/`استرجع_المقاطعات`/`افتح_المقاطعات`/`نام_لحد_مقاطعة` work on a board, and `سلّح_نبض_الآلة` on RV32 boards.
