# عين — Part 6: The Bootstrap Subset عين-٠

## 1. Purpose and stage plan

عين-٠ is the strict subset of the language that the **stage-0 compiler** (Python, ~6k lines, emitting arm64 Windows PE executables directly — no linker, no C compiler, no CRT on the first target machine) implements, and in which the **stage-1 reference compiler** is written. The yardstick for every inclusion: *does a lexer → parser → checker → arm64 encoder → PE writer need it?* A compiler needs strings, dynamic arrays, hash maps, tagged unions with `شوف`, structs with methods, pointers and arenas, results with `؟`, file I/O and modules — and nothing else.

| Stage | Written in | Compiles | Output |
|---|---|---|---|
| 0 | Python 3 (`عين٠.py`) | عين-٠ | arm64 PE, Windows 11 arm64 |
| 1 | عين-٠ (compiled by stage 0) | the full language of Parts 2–4 | arm64 PE; adds traits, closures, full interpolation, `.pdata/.xdata`, x64 backend, C backend |
| 2 | full language (compiled by stage 1) | full language | must be **byte-identical** to stage 1 compiling the same source — the bootstrap proof, checked nightly |
| 3 | + optimizer (SSA, register allocation), Linux ELF and macOS Mach-O via the C backend first, SysV ABI | | |

Every language feature outside عين-٠ is used *by* the compiler only one version after the compiler can *compile* it, so the chain is always reproducible from Python. Stage 0 is disposable: it is never maintained after stage 2 reaches its fixpoint.

Before anything else, the UTF-8 ↔ UTF-16 codec is written in عين-٠ and differential-tested against Python's codec from the stage-0 harness, because every Win32 wide API (`CreateFileW`, `GetCommandLineW`) and therefore the compiler's own file I/O depends on it.

## 2. What is IN عين-٠ (exact list)

### 2.1 Lexer
Everything in Part 2: the full normalization table and the invisible-character table, Arabic-Indic and Western digits, `،؛؟` and their ASCII twins, `≤ ≥ ≠` and the digraphs, `//` and nested `/* */`, `"…"` with escapes, `سي"…"`, `ب"…"`, `'ح'`, `ب'a'`, the `طول ما` and `على مسؤوليتي` merges, the spelling aliases, newline termination with the bracket stack. Interpolated strings with `{تعبير}` and `{تعبير:x}` only. **Not**: `خام"…"`, `"""…"""`, format specifications other than `x`.

### 2.2 Keywords
All 41 keywords of Part 2 §9 are reserved (with `على` contextual, so `علي` is an identifier). Implemented: `خلي حط ثابت دالة رجّع نوع يا طبّق على عام هات من باسم بره مسؤوليتي بعدين لو والا ما لحد لف لكل في اخرج كمّل شوف يبقى فيه مفيش و أو مش زي ده صح غلط` (with `طول ما`, `لحد ما`, `على مسؤوليتي`, `عام(قراءة)` and `_`). Reserved but rejected with the diagnostic «ده من المرحلة ١»: `صفة`, `أي`, `اتحاد`, `ياخد`.

### 2.3 Declarations
`دالة` (with `= تعبير` bodies), `نوع` structs with default field values, `نوع … { يا … }` tagged unions with positional and named payloads and explicit tag values, `نوع أ = ب` aliases, `ثابت` (integers, floats, bools, strings, chars, `@حجم`/`@محاذاة`/`@إزاحة`, arithmetic on those), top-level `خلي`/`حط` globals with constant initializers, `طبّق على نوع { }` inherent methods with `ده` / `&ده` / `حط ده` and auto-`&` on call, `بره "dll" { }` with `@اسم`, `@نداء(سي)`, `@مش_بترجع`, `@آمن`, `...`, `عام` and `عام(قراءة)`, `@تخطيط(سي)`, `@تمثيل(…)`, `@محاذاة(ن)` on types and locals, `@بدون_فحص` on functions, blocks and statements.

*Decision (stage 0):* **default field values are the substitute for named arguments.** عين-٠ has neither named nor default parameters (§3), and the line above mentions "default field values" in passing — in reality it is the **one** feature that makes a twenty-argument function possible at all. The practical rule: **if you need named arguments, make an options struct** with default field values and pass it by value:

```
نوع خيارات_البناء {
    مكدس: ط٦٤ = ٨_٣٨٨_٦٠٨
    بدون_نظام: منطقي = غلط
    اطبع_المجمع: منطقي = غلط
}
دالة ابني(مصدر: نص، خ: خيارات_البناء): فاضي والا مشكلة_ملف { … }
```

### 2.4 Generics
Monomorphized generic **structs and functions** with unconstrained parameters (no bounds; the body is re-checked per instantiation and errors point at the instantiation site), inference from argument types by outermost-structure unification, explicit `ف[ت](…)` and `نوع[ت].دالة(…)`, and generic instantiation followed by a struct literal (`عقدة[ت] { … }`). Generic `طبّق[ت] على نوع[ت]`. **Operations on a type parameter.** Inside a generic body `== ≠ < > ≤ ≥` on values of type `ت`, and `@هاش(س)` with `س: ت`, are legal; each instantiation resolves them to the primitive, `حرف`, `منطقي`, `نص`, pointer or payload-less-union operation, and an instantiation with any other type argument is an error at the instantiation site («`نقطة` مفيهاش `==` في عين-٠»). This is the whole of what `قاموس[م، ق]`, `قايمة.موجود` and `قايمة.رتّب_ب` need; stage 1 replaces it with the `متساوي`/`مقارن`/`هاش` bounds. A compiler without `قايمة[ت]` and `قاموس[نص، ت]` is unwritable; plain monomorphization is ~400 lines of Python.

### 2.5 Types
`ص٨ ص١٦ ص٣٢ ص٦٤ ط٨ ط١٦ ط٣٢ ط٦٤ مقاس فرق بايت منطقي حرف نص فاضي`; `ع٦٤` with `+ - * /`, comparison, `زي` and `رياضيات.جذر` (needed to encode float constants; `جذر` is one `fsqrt`); `ع٣٢` parse and convert only; `حرف` with its comparisons and the casts of Part 4 §3 (`ح زي ط٣٢`, `ن زي حرف` trapping, `حرف.من_رقم`); `[ن]ت`, `[]ت`, `[]ثابت ت`, `*ت`, `*ثابت ت`, `*ت؟`, `&ت`, `&ثابت ت`, `ت؟` (including `== مفيش`), `ت والا غ`, `دالة(…): ت` function pointers (named functions and capture-free `دالة(…)` literals only). **Not**: tuples, `&أي`, `أي`, `ص١٢٨`.

### 2.6 Statements and expressions
`خلي`, `حط` (with definite assignment), assignment and compound assignment, `_ =`, `لو / والا لو / والا` as statement and expression, `لو فيه س = …` and `لو فيه س`, `طول ما`, `طول ما فيه`, `لحد ما` (desugared to `طول ما مش`), `لف` with `اخرج قيمة`, `لكل` over ranges (`..`, `..=`), arrays, slices and `بعده`-structs with the `ع، ي` index form and the `&ع` reference form, labeled `اخرج`/`كمّل`, `رجّع`, `بعدين`, `بعدين لو مشكلة`, `على مسؤوليتي` blocks and functions, blocks as expressions, the full operator table with `مش` below the comparisons, `زي`, `&`, prefix `*`, auto-deref on `.`, pointer arithmetic, comparison and difference, calls, indexing and slicing by range, struct and array literals (`[ق؛ ن]`), `فيه(س)`, postfix `؟` on optionals and results (identical error types only), `والا` with a value, a block, a diverging statement, or `|غ|`, `أكيد`, `وقّف`, `اتأكد`, `شوف` as expression and statement with diverging arms.

### 2.7 Patterns in `شوف`
`_`, literals (integers, chars, strings, bools), integer and char ranges, bindings (`حط` allowed), variants with **one level** of sub-patterns (bindings, `_`, literals), positional or named, `فيه(س)`, `مفيش`, `تمام(س)`, `مشكلة(غ)`, `|` alternatives, `لو` guards, exhaustiveness checking.

### 2.8 Modules
File = module, `هات`, `هات … باسم`, `هات من … { }`, `عام`, whole-program compilation, two-pass resolution, package-root discovery (Part 4 §18).

### 2.9 Intrinsics
`@حجم @محاذاة @إزاحة @فسّر @ضيّق @مش_مهيأ @فخ @هاش @جمع_بفيض @طرح_بفيض @ضرب_بفيض @اقرا_متقلب @اكتب_متقلب` and the bit intrinsics `@عدّ_أصفار_البداية @عدّ_أصفار_النهاية @عدّ_الواحدات @لف_شمال @لف_يمين @اقلب_بايتات @ضرب_عالي` (`clz`, `rbit`+`clz`, `cnt`, `ror`, `rev`, `smulh`/`umulh` — the arm64 encoder written in عين-٠ needs them for logical immediates and `movz/movk` sequences). Four library functions are compiler-known and emitted as arm64 loops or instructions because there is no C library: `ذاكرة.انسخ`, `ذاكرة.املا`, `ذاكرة.قارن`, `رياضيات.جذر`.

*Decision (stage 0):* those four (and `ذاكرة.صفّر`) are **declared in the عين-٠ library like any other function, with a body of `@مدمج` and nothing else**, so the checker sees ordinary signatures and the code generator supplies the machine code:

```
@مدمج عام دالة انسخ(هدف: *بايت، مصدر: *ثابت بايت، ن: مقاس)
```

`@مدمج` ("built in") is the one attribute that is **not** part of the language: it is accepted only on a body-less declaration inside the standard library (`مكتبة٠/` or `مكتبة/`), and from stage 1 also on a value-less `ثابت` (module `هدف`, part 4 §23.1), it is an error anywhere else, and it never appears in user code. The alternative — a hard-coded list of names in the checker — would let the library and the compiler disagree about a signature silently, which the golden test on the library's own signatures (§6) is there to prevent.

**An intrinsic's argument is an ordinary expression, except a range.** `@حجم`, `@محاذاة`, `@إزاحة`, `@فسّر`, `@ضيّق` and their siblings take an argument that goes through the type-or-expression routine (Part 3 §7.3) and accept every expression form — **except a range**, including a range inside a slice: `@فسّر(نص، ب[٠..٢])` gives «`Range`: لسه ما اتعملش» with the caret on `٠..٢`, even though the identical slice works perfectly once bound first (`خلي ش = ب[٠..٢]` then `@فسّر(نص، ش)`), and works as an argument to an ordinary function call. So the problem is specific to the intrinsic-argument path.

That rejection is observed and recorded behaviour, but it has **not been decided** whether it is a final rule or a gap to be filled: the current diagnostic says "not implemented yet", which leads the reader to expect the feature in a later stage. The specification must settle it; what is written here is the reality until it does, with the workaround.

### 2.10 Compiler-known prelude forms
Indexing `ق[ي]` on `قايمة[ت]` (bounds-checked against `.طول`, an `عام(قراءة)` field), `لكل (م، ق) في قاموس`, `لكل ع في تعبير` where the expression is a struct value with a method `بعده(&ده): ت؟` (desugared to `طول ما فيه`; the `ع، ي` form adds a `مقاس` counter — this covers `نص.حروف()`, `نص.سطور()` and every hand-written iterator without the `لفّاف` trait), `==` on `نص` (byte equality), `<` on `نص` (byte order), `@هاش` on `نص` and integers for `قاموس`, `أكيد`, and `اطبع`/`اكتب`/`اطبع_خطأ` taking exactly one `نص` (literal or interpolated; there is no `مطبوع`, so `{س}` supports integers, `نص`, `حرف`, `منطقي` and pointers only).

*Decision (stage 0):* **`ق[ي]` on a `قايمة[ت]` is a place, not a call.** It is compiler-known, bounds-checked against the `عام(قراءة)` field `.طول` (a negative or too-large index traps like an array index), and behaves exactly like an array element: it can be read (`خلي س = ق[ي]`, a copy of the `ت`), assigned (`ق[ي] = س`, `ق[ي] += ١`), addressed (`&ق[ي]` is `&ت`), and used as a receiver or field base (`ق[ي].س`, `ق[ي].سيب()`). Assigning through it or taking a non-`ثابت` `&` of it follows the array rule: the list itself must be mutable (a `حط` binding, a `&قايمة[ت]`), otherwise «مش ممكن تكتب في `خلي`». There is no `فهرسة` trait and no `&ت`-returning `عند` in عين-٠; a range in the brackets (`ق[١..٣]`) is *not* accepted on a list — write `ق.شريحة()[١..٣]`.

*Decision (stage 0):* **`لكل ع في ق` over a `قايمة[ت]`** (value, `ع، ي` and `&ع` forms) is compiler-known sugar for `لكل ع في ق.شريحة()` (Part 4 §10), tried before the `بعده` rule.

*Decision (stage 0):* **what `{س}` prints.** The value types accepted in an interpolation hole are every integer type — `ص٨…ص٦٤`, `ط٨…ط٦٤`, `بايت`, **`مقاس` and `فرق`** — in decimal, `نص`, `حرف` (as itself, UTF-8), `منطقي` (`صح`/`غلط`) and pointers (`0x` and lowercase hex). `{س:x}` is lowercase hexadecimal for integer types only, and prints the two's-complement bits of the value's **own width** for a negative signed value (`-١ زي ص٨` → `ff`). Floats, optionals, results, structs and unions are «مش قابل للطباعة في عين-٠» — cast a float with `زي ص٦٤` (Part 5 §3).

*Decision (stage 0):* **masking for hex is the caller's job, not the runtime's.** The integer-formatting routine (`__ain_fmt_int`) receives the value **already masked to the type's width by the code generator** and is called with `signed = 0` in the hex case — which is why `-١ زي ص٨` prints `ff` and not `ffffffffffffffff`. This is an interface contract between the code generator and the runtime, not an implementation detail: another code generator that does not mask gets different output from the same routine.

*Decision (stage 0):* **the argument of `اطبع`/`اكتب`/`اطبع_خطأ`** is any expression of type `نص` (a literal, a variable, a call, a `شوف`…) **or** an interpolated string literal, and an interpolated literal is accepted *only* there (Part 2 §4.1). `اطبع("{س}")` lowers to writes into a stack buffer; `خلي ر = "{س}"` is a compile error in عين-٠ and is written with `مسودة`.

*Decision (stage 0):* the parenthesized `for_bind` of Part 3 §3 (`لكل (م، ق) في قاموس`) is a **binding form, not a tuple pattern**. It binds the key and the value directly out of the map's storage; no tuple type is constructed, nothing is destructured, and the form is accepted only over a `قاموس[م، ق]` in عين-٠ («`لكل (م، ق)` مش بينفع غير مع قاموس»). Everything else keeps the plain `لكل ع [، ي] في …` shape, and a struct value used there must have a method `بعده(&ده): ت؟` — otherwise «النوع ده مالوش `بعده(&ده)` عشان `لكل` تلف عليه».

## 3. What is deliberately NOT in عين-٠ (stage 1 and later)

`صفة` and bounds, `طبّق صفة على`, default and associated methods, operator overloading, `@اشتق`, closures with captures and `ياخد`, `&أي` trait objects, `أي` opaque returns and `أي` parameters, `اتحاد`, tuples and destructuring, the `لفّاف` trait (`لكل` is hard-coded for ranges/arrays/slices/`قاموس` and structs with a `بعده` method), `جاي_من` error conversion, nested and slice patterns, `خام"…"` and `"""…"""`, format specifications, float formatting and parsing, named and default arguments, `@ضمّن`, `@اختبار`, `@مضغوط` (PE and file headers are naturally aligned), `@تصدير` (a compiler exports nothing), `@تجميع`, `@حاجز`, `@نداء(مقاطعة)`, `@بدون_مقدمة`, `@قسم`, `@محلي_للخيط`, threads and atomics (`@ذرّي_*`, `&ثابت ده`, `على مسؤوليتي طبّق` and the `مبعوت`/`مشترك`/`مستقل` markers, `@بيستنى` — the compiler itself is عين-٠ and uses none of them, D-15), every target tool (part 4 §23: `هات هدف` and `@مدمج` on `ثابت`, `@على` before `هات` and on a definition, surfaces and per-target bodies, `@مش_مدعوم`, `--كل_الأهداف`), the optimizer, register allocation, debug information, `.pdata/.xdata`, x64, ELF/Mach-O, the export directory, `ص١٢٨`/`ط١٢٨`.

*Decision (stage 0):* `@تصدير` has exactly one exception — the entry function of a freestanding build (`عين ابني --بدون_نظام`), which Part 4 §19 requires to be written `@تصدير @اسم("_start")` because no entry stub is emitted for it. There the attribute only names the image's entry symbol; no export directory is produced. Everywhere else `@تصدير` is «ده من المرحلة ١», and so is `@مضغوط` in every position.

Base relocations are **not** on this list any more: stage 0 emits ASLR-capable images with a `.reloc` section, because Windows on arm64 refuses to load anything else (§5.1).

*Decision (M11, D-15):* the compiler itself uses none of the target tools — its bytes are built by عين-٠, and the Linux bootstrap overlay's surface is a library file, not compiler source.

## 4. The عين-٠ standard library (~1500 lines, written in عين-٠ over `kernel32`)

| Module | Contents |
|---|---|
| `نظام.ويندوز` | `بره "kernel32"` bindings: `GetStdHandle WriteFile ReadFile CreateFileW CloseHandle GetFileSizeEx DeleteFileW GetFileAttributesW VirtualAlloc VirtualFree ExitProcess GetLastError GetCommandLineW QueryPerformanceCounter Sleep IsDebuggerPresent GetConsoleMode WriteConsoleW`; UTF-8 ↔ UTF-16 codec |
| prelude | `اطبع اكتب اطبع_خطأ وقّف اتأكد أكيد`, `نتيجة`/`تمام`/`مشكلة`, `مشكلة_ذاكرة`, `فيض[ت]` (the `{قيمة، فاض}` struct returned by `@جمع_بفيض` in the absence of tuples) |
| `ذاكرة` | `مخصص` as a **concrete struct** (`سياق: *فاضي` plus three function pointers `احجز_خام`, `كبّر_خام`, `سيب_خام`, called as `ده.احجز_خام(…)` — a function-pointer field wins over a method, Part 3 §7.10) with generic helpers `احجز[ت] احجز_واحد[ت] سيب[ت] سيب_واحد[ت] كبّر[ت]`; `صفحات` (a ready `مخصص` value over `VirtualAlloc`), `ساحة` (bump arena), `انسخ املا قارن صفّر شريحة_من` — the signatures are in Part 7 §6 |
| `نظام` | `مخصص_عمومي` (a ready `مخصص` value: free lists over `صفحات`), `وسيطات(مخ)` (element 0 is the program, Part 7 §8), `اطلع(كود)`, `إخراج`/`أخطاء` handles |
| `قايمة` | `قايمة[ت]`: `جديد ضيف شيل دخّل شيل_من شريحة فضّي سيب موجود دوّر رتّب_ب طول سعة` (`رتّب_ب` takes a `دالة(&ثابت ت، &ثابت ت): ص٣٢` comparator — the stage-1 PE writer must sort `.pdata` by RVA) |
| `قاموس` | `قاموس[م، ق]` (FNV-1a via `@هاش` + open addressing, keys `نص` or integers): `جديد ضيف جيب شيل موجود طول سيب` |
| `نص` | `يساوي قارن دوّر يبدأ_ب ينتهي_ب موجود قلّم اقسم_مرة سطور حروف حرف_عند بايتات من_بايتات`, `زوج_نص`, `لفّاف_حروف`/`لفّاف_سطور` (structs with `بعده`), `حرف.طول_بالبايت`, `حرف.من_رقم`, `ص٦٤.من_نص`, `مسودة` (`جديد ضيف ضيف_حرف ضيف_رقم نص طول فضّي سيب`) |
| `رياضيات` | `جذر` (compiler-known `fsqrt`), `مطلق أكبر أصغر` on `ع٦٤` and integers |
| `نظام.ملفات` | `افتح اعمل موجود امسح اقرا_كله اكتب_كله`, `ملف.اقرا اكتب اقفل حجم`, `مشكلة_ملف` |

*Decision (stage 0):* `GetConsoleMode` and `WriteConsoleW` are in the list because a raw `WriteFile` of UTF-8 bytes to a Windows console does **not** print Arabic correctly — the console decodes them with the process code page, and a `.عين` program that cannot print `أهلا يا دنيا` on the machine it was built on is not usable. So every write to `نظام.إخراج`/`نظام.أخطاء` (and the trap routine of Part 4 §2.1) first calls `GetConsoleMode(مقبض، &وضع)`: when it succeeds the handle is a console, the bytes are converted with the UTF-8 → UTF-16 codec that already has to exist, and the write goes through `WriteConsoleW`; when it fails the handle is a file, a pipe or a redirect, and the UTF-8 bytes go out unchanged through `WriteFile` — which is what makes the golden tests of §6 byte-comparable. Nothing else in the library branches on the console.

*Decision (stage 0):* the two ready-made allocators are **`عام حط` globals of type `مخصص`** — `نظام.مخصص_عمومي` and `ذاكرة.صفحات` — so `&نظام.مخصص_عمومي` and `&ذاكرة.صفحات` are the `&مخصص` every container and `ساحة.جديد` want; nothing in the library needs `.جديد()` to obtain them. `صندوق[ت]`, `ذاكرة.مخزن`, `ذاكرة.مراقب` and `نص.اقسم` (the iterator form; `اقسم_مرة` is the عين-٠ one) are **stage 1** and are not in this table.

With these the stage-1 compiler is entirely expressible: source text as `نص` decoded with `حروف()`/`حرف_عند`, tokens and AST nodes as `نوع { يا … }` in a `ساحة`, symbol tables as `قاموس[نص، *عقدة]`, byte buffers as `قايمة[بايت]`, PE headers as `@تخطيط(سي)` structs, errors as `ت والا مشكلة_ترجمة` with `؟`.

## 5. Lowering table: feature → machine code (stage 0, arm64)

Stage 0 is a naive stack machine: every expression leaves its result in `x0` (or `d0` for `ع٦٤`; two-word values in `x0:x1`), every local has a fixed frame slot, temporaries are pushed on the stack, no register allocation. Correct, slow (~10 instructions per statement), and replaced by stage 2.

| Feature | Lowering |
|---|---|
| function | `stp x29, x30, [sp, #-16]!; mov x29, sp; sub sp, sp, #frame`; parameters spilled from `x0–x7` to slots; return in `x0`/`x0:x1`/`x8`-indirect per AAPCS64; stack probe loop for frames > 4 KiB |
| call | arguments evaluated in source order into slots, then loaded into `x0–x7`/`v0–v7`, aggregates > 16 bytes copied to the caller's frame and passed by pointer; `bl` for local functions; `adrp x16, slot; ldr x16, [x16, :lo12:slot]; blr x16` for `بره` |
| `خلي` / `حط` | frame slot; `خلي` immutability and definite assignment are front-end checks only |
| integers `+ - *`, prefix `-` | `adds`/`subs`/`smulh`+`mul`/`negs` with `b.vs`/compare branching to the trap routine; `@بدون_فحص` drops the checks; `+% -% *%` plain; `+\| -\|` compare-and-select |
| `/ %` | zero check, `MIN/-1` check (kept under `@بدون_فحص`), `sdiv`/`udiv`, `msub` for `%` |
| shifts | count check against width — the only shift trap; bits shifted out are dropped, never checked (Part 4 §2 *Decision*) — (`and` with `width-1` under `@بدون_فحص`), `lsl`/`lsr`/`asr` |
| bit intrinsics | `clz`, `rbit`+`clz`, `cnt`+`addv`, `ror`, `rev`, `smulh`/`umulh` |
| comparisons | `cmp` + `cset` with the signed/unsigned condition |
| `و` / `أو` / `مش` | short-circuit branches; `eor #1` |
| `زي` int↔int | `sxt*`/`uxt*`/truncate; int↔float `scvtf`/`fcvtzs` with range check; pointer↔int nothing |
| `لو` | `cbz` on the condition; blocks as expressions leave the value in `x0` |
| `طول ما` / `لحد ما` / `لف` | labels and branches; `لكل` over a range = index register in a slot, compare, branch; over an array/slice = pointer + length, element copied to the loop variable's slot (or its address for `&ع`); over a struct with `بعده` = the `طول ما فيه` desugaring |
| `بعدين` | deferred statements copied inline, in reverse order, before every exit of the block (`رجّع`, `اخرج`, `كمّل`, `؟`, fall-through); `بعدين لو مشكلة` only on the `مشكلة` exits |
| struct | C layout; field access = base + `@إزاحة`; literals are field-wise stores into a frame temporary; copies are `ldp/stp` loops |
| tagged union | tag (`ط٨` unless `@تمثيل`) at offset 0, payload at the largest alignment; construction = tag store + payload stores |
| `شوف` | load tag, compare chain (jump table from stage 1), guard evaluated after the pattern binds, bindings copied into slots; exhaustiveness is a front-end check so no default branch is emitted |
| `ت؟` | pointer-like: the value itself, `مفيش` = 0; otherwise `{ط٨ tag, ت}`; `لو فيه` = tag test + payload load |
| `ت والا غ` | `{tag, union{ت, غ}}`; `؟` = load tag, `cbnz` to an exit sequence that runs pending `بعدين لو مشكلة` and `بعدين`, then returns the `مشكلة` value |
| `أكيد`, bounds, null, `اتأكد`, `@فخ()` | compare + `b.cond` to a per-site stub that loads the message index and branches to the trap routine |
| trap routine | one copy of `__ain_trap` (Part 4 §2.1) in `.text`: `WriteFile(stderr, message[i])`, `IsDebuggerPresent()` → `brk #0xA1A` only under a debugger, `ExitProcess(3)`; the message table (`file:line:col: reason`, UTF-8) lives in `.rdata` |
| slices | two words `{ptr, len}` in `x0:x1`; indexing = bounds check + `ldr` at `ptr + i * size`; slicing = pointer add + new length with a range check |
| arrays | inline in the frame or the enclosing aggregate; `[ق؛ ن]` = store loop; constant indices checked at compile time |
| pointers | `&س` = frame address (`add x0, x29, #slot`); `*م` = load/store; `م + ن` = `ن * @حجم(ت)` added |
| strings | literal bytes in `.rdata`, `{ptr, len}` pair; `==` = length compare + `ذاكرة.قارن` loop; interpolation = fixed writes into a stack buffer, then one `WriteFile` |
| generics | one copy of the function/type per instantiation, symbol `اسم$args`, deduplicated by a table |
| methods | `س.م(أ)` → `النوع$م(&س أو س، أ)`; `&ده` receivers take the address of the receiver slot |
| `على مسؤوليتي` | front-end permission only; no code |
| `@مش_مهيأ` | no store (debug builds fill `0xAA`) |
| `ثابت` | folded by the evaluator; string constants go to `.rdata` |
| globals | `.data`/`.rdata` with constant initializers; access through `adrp`/`add` |
| `بره "dll"` | import directory + IAT in `.idata`; one entry per DLL, one slot per function |
| entry | a stub in `.text` that fetches the standard handles, calls `ابدأ`, prints a returned `مشكلة` (a `نص` or a prelude error) to standard error, then `ExitProcess(x0, 1 or 0)`; `SizeOfStackReserve` = 8 MiB unless `عين.حزمة` says otherwise |
| `ذاكرة.انسخ/املا/قارن`, `رياضيات.جذر` | hard-coded byte loops / `fsqrt` emitted by the compiler |
| `ع٦٤` | `d0–d7`, `fadd fsub fmul fdiv fcmp fsqrt`; constants materialized from `.rdata` |

### 5.1 Output format
PE32+ for `IMAGE_FILE_MACHINE_ARM64` with sections `.text`, `.rdata`, `.data`, `.idata` and, when anything needs it, `.reloc`; subsystem console; no CRT, no import libraries, no linker. The export directory and `.pdata`/`.xdata` arrive in stage 1.

**Images are ASLR-capable from stage 0** (this corrects the first edition of this section, which specified a fixed image base with `/DYNAMICBASE` off and deferred relocations to stage 1). Measured on Windows 11 arm64: the loader refuses a non-relocatable image with `ERROR_BAD_EXE_FORMAT`, and MSVC's linker likewise rejects `/FIXED` for ARM targets. So `IMAGE_FILE_RELOCS_STRIPPED` is **clear** and `IMAGE_DLLCHARACTERISTICS_DYNAMIC_BASE` (with `HIGH_ENTROPY_VA`, `NX_COMPAT`, `TERMINAL_SERVER_AWARE`) is **set**; `SizeOfImage`'s base address is a preference, not a promise, and `ImageBase` may be anything at run time.

What that costs the code generator is one rule:

- **Code must be position-independent.** Every branch is `bl`/`b.cond`, every address of a function, string, global or table is formed with `adrp` + `add`/`ldr :lo12:` — a ±4 GiB PC-relative pair. That is already the only sequence Part 6 §5 emits, and `بره` calls already go through the IAT, so no code needs a relocation at all.
- **An absolute 64-bit pointer stored in data does need one.** A `.rdata`/`.data` word that holds the address of something in the image — the `نص` pointer inside a `خلي` global's constant `{مؤشر، طول}`, a function-pointer constant, an entry of the trap message table — cannot be computed by the assembler, because the base is not known until load time. The code generator does **not** write such a word itself: it emits a fixup of kind `pe.DIR64` for it (`pe.Fixup(section_index=…, offset=…, kind=pe.DIR64, symbol="…", addend=0)`, in the same list it hands to `pe.link_pe(..., fixups=…, apply_fixup=asm.apply_fixup)`) and leaves the eight bytes zero. `pe.link` recognizes `DIR64` itself — `apply_fixup` is never called for it — stores `ImageBase + RVA(symbol) + addend` there, collects the site into a synthesised `.reloc` section of `IMAGE_REL_BASED_DIR64` entries, and points data directory 5 at it. Baking an absolute address any other way produces an executable that runs on the machine that built it and crashes on the next one.

A program with no absolute pointers in data gets no `.reloc` section, which is the normal case for a stage-0 executable and stays perfectly loadable: an image with `DYNAMIC_BASE` and an empty relocation directory is relocatable precisely because none of its bytes depend on the base.

*Decision (stage 1):* **the shape of the `.reloc` section itself, which is what makes the loader accept it:**

- **Fixup sites are sorted before the blocks are built.** The table is a series of blocks, each covering one 4 KiB page with that page's base address, and the entries within a block must be in order. A linker that builds blocks from an unsorted list emits a table Windows rejects.
- **Every block must be 4-byte aligned.** Each entry is two bytes, so when a block's entry count is odd a padding entry of kind `IMAGE_REL_BASED_ABSOLUTE` (type 0, which the loader ignores by definition) is appended.

Neither is an implementation detail: without them another PE writer emits an image Windows refuses, and it is the byte-for-byte comparison against the stage-0 writer that catches it.

*A note on `ImageBase`:* the paragraph above says the address is a preference and that code must be position-independent — which is true, but it leaves the reader with the opposite impression. **The image itself depends on relocation**: even the first "hello" program reads its string's address out of a `DIR64` slot in `.rdata`, so without a working `.reloc` it does not run at all. The useful example here is not "the image is relocatable" — it is "the image depends on relocation, and that is what exercises the table".

### 5.2 Windows arm64 ABI rules stage 0 honours
`x0–x7`/`v0–v7` arguments, `x8` indirect result, aggregates ≤ 16 bytes in two `x` registers, larger by caller copy and pointer, HFAs in `v` registers, `x18` never touched, `x29` always set up, `x30` saved, 16-byte-aligned `sp`, no red zone, varargs always in `x` registers (Microsoft-specific — matters for `printf`-style imports), self-emitted stack probes.

*Decision (stage 0):* **one function is limited to ±1 MiB between a branch and its target.** Every branch inside a function is emitted in the **short form** (one word) — backwards and forwards alike — and the target is patched once the label is fixed; a target out of that range is a build error (`BranchRangeError`), not a two-word veneer. This is a real limit in stage 0 and in stage 1, and it is also a **condition of byte-for-byte identity**: a generator that emits a two-word veneer for every forward branch emits one extra word at every branch, and the comparison fails on the first image. (The assembler has a safe two-word form if anyone needs it, but the code generator does not use it.)

### 5.3 The checker-to-backend contract

The lowering table above describes **what** is emitted, not **what the backend reads**. That contract is a third of the work, and unwritten it is guesswork for any other backend:

- **The backend needs `برنامج` (functions, types, values) and also the type and resolution of every expression node.** For each expression node the checker leaves: its type, what the name resolved to, and the lowering plan — the struct-literal plan, the field chain of a dotted path, the `قايمة`/`قاموس` fields used by `لكل` with their absolute offsets, the call's signature and receiver node, and "indirect" as an independent flag. All those layouts carry **absolute** field offsets, while the variant numbers in them are **relative within the union** — mixing the two is a bug in two modules at once.
- **A slice `ق[أ..ب]` reaches the backend as its own node class.** The checker rewrites the index node's class in place to "slice" and puts the two bounds in two slots, lowering `أ..=ب` to `أ..ب+١` as it does so. The backend reads that class directly — **not** "an index whose index is a range". The latter shape has no room for inclusivity at all.
- **`نتيجة` and `ت؟` have no variant records** in the type table (Part 4 §6): their tags are fixed and the payload is one field. A backend that asks for the variant index of `تمام` reads a record out of bounds.

## 6. Stage-0 architecture (Python)

| Component | Lines (est.) | Notes |
|---|---|---|
| lexer | 400 | normalization table, invisible-character table, two digit scripts, bracket-stack newline rule, `ISTRING` |
| parser | 1200 | recursive descent + Pratt, type-or-expression brackets and intrinsic arguments, token-based body skipping, two passes |
| checker + monomorphization | 1200 | local inference, definite assignment, exhaustiveness, generic instantiation |
| codegen (arm64 encoder) | 1500 | naive stack machine, trap table |
| PE writer | 300 | headers, sections, import directory, export directory |
| driver + tests | 300 | `عين٠.py ابني ملف.عين`, golden tests |

Tests: a directory of `.عين` programs with expected stdout and exit codes (Part 5's [عين-٠] samples — with the عين-٠ variants where a sample says so — plus ~200 golden tests, among them `علي` as an identifier, every keyword of Part 2 §9 in source, and the core library's own signatures); the same suite runs against stage 1 and stage 2 (differential testing). Trap tests check exit code 3 and the `file:line:col: reason` line on standard error. The UTF-8/UTF-16 codec has its own exhaustive test against Python.

## 7. Bootstrap sequence

1. `عين٠.py` compiles `مكتبة٠/` (the عين-٠ library) and `مترجم/` (stage-1 source, written in عين-٠) → `عين١.exe`.
2. `عين١.exe` compiles the same source → `عين٢.exe`; then `عين٢.exe` compiles it again → `عين٣.exe`. `عين٢ == عين٣` byte-for-byte is required.
3. `مترجم/` grows into the full language, compiled by `عين٢`; each new feature is used by the compiler one version after it is implemented.
4. The C backend (stage 2) bootstraps Linux/macOS/x64 hosts without shipping binaries.

Known costs accepted: stage-1 compiled by stage 0 is 5–10× slower than a C compiler (acceptable for one bootstrap); the monomorphized stage-1 binary may reach 10–20 MB; without `.pdata` a crash inside stage-0 output has a poor stack trace (stage 0 is debug-hostile and disposable).
