# عين — Part 4: Semantics

## 1. Types

### 1.1 Primitive types

| Type | Size / alignment | Notes |
|---|---|---|
| `ص٨ ص١٦ ص٣٢ ص٦٤` | 1/2/4/8 | two's complement |
| `ط٨ ط١٦ ط٣٢ ط٦٤` | 1/2/4/8 | unsigned; `بايت` = `ط٨` |
| `مقاس` / `فرق` | pointer-sized (8 on all first targets) | `usize` / `isize`; distinct types from `ط٦٤`/`ص٦٤` |
| `ع٣٢ ع٦٤` | 4/8 | IEEE 754; no implicit int↔float |
| `منطقي` | 1 | only `صح` (1) and `غلط` (0); no int↔bool |
| `حرف` | 4 | a Unicode scalar value (surrogates excluded); compares (`== ≠ < > ≤ ≥`) by scalar value, in عين-٠ too, so `'a'..='z'` range patterns work |
| `فاضي` | 0 | the unit type; its only value is `()`; a missing return type means `فاضي` |
| `نص` | 16 (`*ثابت بايت` + `مقاس`) | immutable UTF-8 view, no NUL terminator; `.طول` is bytes O(1); the pointer is never null, even for `""` (§12) |

### 1.2 Composite types

| Syntax | Meaning | Representation |
|---|---|---|
| `[ن]ت` | fixed array, value type, copied on assignment | `ن × @حجم(ت)` inline |
| `[]ت` / `[]ثابت ت` | slice (mutable-through / read-only), bounds-checked | `{ *ت, مقاس }` two words |
| `*ت` / `*ثابت ت` | raw pointer, non-null, deref only inside `على مسؤوليتي` | one word |
| `*ت؟` | nullable raw pointer; `مفيش` is address 0 | one word (C nullable pointer) |
| `&ت` / `&ثابت ت` | reference, non-null, safe to dereference, auto-deref on `.` | one word |
| `ت؟` | optional | niche (all-zero) for pointers, references, slices, `نص`, function pointers and `&أي`; otherwise `{ تاج: ط٨, قيمة: ت }`. The niche is sound because the pointer word of a slice or `نص` is never null (§12). Only the *first* `؟` on a niche type uses the niche: `(*ت؟)؟` and every further level use the tag layout `{ تاج: ط٨, قيمة: … }`, so `قاموس[م، ت؟].جيب` returning `ت؟؟` is representable |
| `ت والا غ` | result = prelude `نتيجة[ت، غ]` = `نوع { يا تمام(ت) يا مشكلة(غ) }` | tag + payload (§6) |
| `(أ، ب)` | tuple = anonymous struct with fields `.٠ .١`; `()` is `فاضي` | C layout |
| `دالة(أ): ب` | function pointer, C-compatible | one word |
| `&أي صفة` | trait object | `{ *فاضي, *جدول }` two words |
| `نوع … { … }` | struct (§5) | C layout by default |
| `نوع … { يا … }` | tagged union (§6) | tag + largest payload |
| `اتحاد … { … }` | untagged union | C union |

Mutability of pointer-like types follows C: the unqualified form is writable-through and `ثابت` makes it read-only. `&س` on a `خلي` binding yields `&ثابت ت`; on a `حط` binding it yields `&ت`, which coerces to `&ثابت ت`.

*Decision (stage 1):* four details of this table were unstated, and building stage 1 decided them. They are rules now, not implementation details:

- **`(ت)` is grouping parentheses, not a one-element tuple.** Parentheses around a single type just group, as in C and in Rust without the comma; a tuple starts at two elements.
- **Tuple position names accept both digit scripts.** `س.٠` and `س.0` are the same field, because the lexer folds digits (Part 2 §2.1 step 7). A **named** struct has no position names at all: `ن.٠` on a `نقطة` is an error even though its fields are ordered — positions belong to the tuple alone.
- **Zero-sized payloads.** `نتيجة[فاضي، فاضي]` is one byte (tag only) and `نتيجة[فاضي، نص]` is 24 (tag + padding + largest payload). That is just §6's rule applied, but it is the first place anyone computing sizes by hand falls over.
- **`&ثابت أي صفة` and `&أي صفة` are one type**, in representation and in what is permitted: the call goes through the vtable and passes `*فاضي`, and `ثابت` here is a promise about the data behind the pointer that the compiler does not enforce on the object. If that distinction is ever enforced, it is the vtable that changes (§7).

*A known divergence between this table and the implementation:* `ت؟` on `&أي صفة` **does not use the niche today**; the compiler gives it the tagged layout `{tag, value}`, i.e. 24 bytes rather than 16. The rule the table promises is achievable — the first word of the fat pointer is the data pointer and is never null, so it is the word that would carry the niche — but it has to be written explicitly like that (**the first word** carries the flag) and the representation has to be fixed. Until then the table is the intent and this paragraph is the reality.

### 1.3 Bindings and mutability

- `خلي` bindings are immutable; their fields cannot be assigned and no `&ت` (mutable reference) can be taken to them.
- `حط` bindings are mutable. `حط س: ت` without an initializer is legal; a definite-assignment flow check rejects any read before a write on every path.
- `ثابت` declares a compile-time constant (integers, floats, bools, chars, strings, `@حجم`, `@محاذاة`, `@إزاحة`, arithmetic on those, struct/array literals of constants). Constants have no address unless the compiler needs one.
- Parameters are immutable copies; `حط ن: ت` makes a mutable copy. Receivers: `ده` (immutable), `&ده` (mutable reference), `حط ده` (mutable copy; in year two, a consuming move).
  **`&ثابت ده`** (D-30, `مترجم/خطة-الخيوط.md` §1.4): a method whose receiver is `&ثابت ده` is called by address on **any place** — a `خلي`, a `حط`, a `&ثابت ت`, a `&ت` or a parameter — and inside it `ده` has type `&ثابت ده`: writing a field or an element through it, and calling a `&ده` method on a field of it, are refused ("`ده` is a read-only reference here"), and `&ده.حقل` has type `&ثابت ت`. The "mutable reference to a `خلي`" refusal stays for `&ده` methods only. A trait object `&أي ص` is formed from a read-only place only when every required method of the trait takes `ده` or `&ثابت ده`. Calling on a temporary (not a place) is still refused, as for `&ده`. The compiler itself is عين-٠ and does not use it (D-15); the library does.
- Shadowing is allowed only in an inner scope; redeclaring a name in the same scope is an error.
- Destructuring: `خلي (س، ص) = زوج` for tuples (full language).

### 1.4 Type inference

Local, bidirectional, one forward pass per function body. Signatures, fields and `بره` declarations are always fully annotated. *Decision (stage 0):* a top-level `خلي`/`حط` global (and a `ثابت`) may omit its `: type`; the type is then the type of its constant initializer by exactly the rules that apply to a local `خلي` — an untyped integer literal defaults to `ص٦٤`, a float literal to `ع٦٤`, a struct literal names its type, an array literal takes its elements' unified type, `@حجم`/`@محاذاة`/`@إزاحة` are `مقاس`. So `عام خلي الأصل = نقطة { … }` (Part 5 §18) is a `نقطة` and `حط عداد = ٠` a `ص٦٤`; write `حط عداد: مقاس = ٠` when another type is meant, since no later use retypes a global. Inside a body the types of `خلي`/`حط` bindings, untyped literals, generic arguments (unified from argument types in عين-٠, from the expected type as well from stage 1), closure parameters (from the call site or assignment target) and array/struct literals are inferred. No inference crosses a function boundary, so every diagnostic points inside one function.

*Decision:* an untyped literal bound with `خلي ي = ٠` takes its default type (`ص٦٤`) at the binding, Go-style, rather than staying untyped until the end of the body. Deferring would let `س[ي]` retype `ي` as `مقاس`, but it costs a second pass in the stage-0 checker and makes the type of a binding depend on code below it; the index rule in §2 (any integer type indexes) removes most of the friction instead.

## 2. Integers

- `+ - * / % << >>` and prefix `-` **trap** on signed/unsigned overflow (including `-MIN`), division by zero, `MIN / -1` and a shift count ≥ the bit width — in every build mode. The same program never means two different things. On arm64 this is `adds` + `b.vs` into the trap routine (§2.1); on x64 `jo`.
- Prefix `-` on an unsigned operand is a type error (write `٠ -% س` for two's-complement negation).
- `@بدون_فحص` on a function, on a block (`@بدون_فحص { … }`) or on a single `خلي`/`حط` turns the *overflow* traps of `+ - *` and prefix `-` into two's-complement wrapping and masks a shift count to `width − 1` (defined, never undefined behaviour). `/ ٠` and `MIN / -1` trap even there: there is no meaningful wrapped result.
- Shifts: the result has the type of the left operand; the count may be any unsigned type or an untyped literal (`ط٦٤ << ط٨` is fine). Signed `>>` is arithmetic.
  *Decision (stage 0):* the **only** shift trap is the count check — a count ≥ the width of the left operand traps («إزاحة بره المدى»), and `@بدون_فحص` masks the count to `width − 1` instead. `<<` never traps on the *value*: bits shifted out of the top are discarded silently, so `(١ زي ط٨) << ٧` is `128` and `(٣ زي ط٨) << ٧` is `128` too, and a signed `<<` that changes the sign bit is not overflow (`+ - *` are the operations with value traps). One compare per shift, not a magnitude test.
- `+% -% *%` always wrap; `+| -| *|` saturate; `@جمع_بفيض(أ، ب)`, `@طرح_بفيض(أ، ب)`, `@ضرب_بفيض(أ، ب)` return `(قيمة، فاض: منطقي)` (in عين-٠, a two-field struct `فيض[ت]` with `.قيمة` and `.فاض`, since there are no tuples).
- `/` truncates toward zero; `%` has the sign of the dividend (matches `sdiv`/`msub`).
- Comparing or combining two different integer types is an error unless one side is a literal or a lossless widening applies (§3).
- Untyped integer literals adopt the context type, default to `ص٦٤`, and must fit; a compile-time-known overflow (`(٢٥٥ زي ط٨) + ١`) is a compile error. Constant folding inside a `@بدون_فحص` function or block wraps like the run-time code would; a `ثابت` initializer must always fit its type.
- **Indices and lengths.** `.طول`, `.سعة`, `@حجم`, the count in `[ق؛ ن]` and the element count of `[ن]ت` are `مقاس`; the difference of two pointers is `فرق`. The operand of `س[ي]` and the bounds of a slice `س[أ..ب]` may be of *any* integer type: a negative value fails the bounds check (one extra compare for signed operands) and traps like any other out-of-range index, so no cast is needed to index with a `ص٣٢` loop counter. The element type of a range is the unified type of its bounds: `لكل ي في ٠..ق.طول` gives `مقاس`, `لكل ي في ٠..٣` gives `ص٦٤`, `لكل ي في -٥..٥` gives `ص٦٤`.
- Bit manipulation is by intrinsic, one instruction each, on every integer width: `@عدّ_أصفار_البداية` (clz), `@عدّ_أصفار_النهاية` (ctz), `@عدّ_الواحدات` (popcount), `@لف_شمال`/`@لف_يمين` (rotate), `@اقلب_بايتات` (byte swap), `@ضرب_عالي` (`smulh`/`umulh`). `ص١٢٨`/`ط١٢٨` are reserved for stage 1.
- **`مقاس` is unsigned, and subtracting on it traps.** `أ - ب` on `مقاس` with `ب > أ` does **not** yield a negative number — it takes the overflow trap like any other subtraction, and the process exits with code 3. Code ported from a signed-integer language (which is all code computing columns, lengths and differences) needs a guard before the subtraction — `لو أ > ب { أ - ب } والا { ٠ }` — or must reassociate into an addition (`أ + ٤ ≤ الطول` instead of `أ < الطول - ٣`), or use `فرق`. *Note (stage 1):* this trap took down the formatter and the disassembler on real files in the tree; the rule is written here so nobody rediscovers it.
- **`٠ - MIN` overflows.** Negating a signed type's minimum traps, exactly like the `-MIN` above. So any code computing a type's bounds must write MIN as `١ << (width − ١)` with no negation, and MAX as a literal or via unsigned arithmetic. This trap caught a real bug in the stage-1 code generator — which is itself written in عين.
- *Decision (stage 1):* **the expected type descends into the bitwise operators.** In `أ | ب`, `أ & ب` and `أ ^ ب` the type demanded by context descends into both operands, exactly as it descends into `رجّع`; in `أ << ن` it descends into the **shifted** operand `أ` only, because the shift count `ن` has an independent type (bullet above). Without this rule `(١ << ٥) | ٢` inside an expression expecting `ط٣٢` takes the default `ص٦٤` for the literal and is then rejected — which rejected every instruction encoding in the stage-1 assembler.

### 2.1 Traps

Every trap in the language — overflow, division, shifts, bounds, null, `أكيد`, `اتأكد`, a non-exhaustive `شوف` reached through a guard, and `@فخ()` — is lowered to a call into one compiler-emitted routine (`@اسم("__ain_trap")`, ~40 instructions, emitted once per program) with the index of a message-table entry. The routine writes `ملف.عين:سطر:عمود: السبب` and a newline to the standard error handle with `WriteFile` (e.g. `أهلا.عين:12:9: الفهرس 7 بره المدى 0..5`; the file is named **relative to its root** with `/` — the package root, `مكتبة/…` for the library, a dependency's name before its files — never by absolute path, so the same source built from any directory gives the same image byte for byte), then, only if `IsDebuggerPresent()` says a debugger is attached, executes `brk #0xA1A` so the debugger stops at the faulting site (the immediate is outside the `0xF000`–`0xF0FF` range Windows reserves for `__debugbreak` and `__fastfail`), and finally calls `ExitProcess(3)`. The exit code of every trap is **3**. On x64 the debugger stop is `int3`. In a freestanding build the routine calls the panic hook installed with `نظام.عند_الوقف` and, if none is installed, spins on `brk`/`wfi`. `وقّف(رسالة)` is the same routine with a caller-supplied message. Nothing is unwound and no `بعدين` runs (§20).

*Decision (stage 0):* **the file path in the trap line is the path as it reached the compiler** — an absolute path when the build was invoked with one. This is observable behaviour, not a presentation detail: golden programs compare the trap line byte for byte.

*Decision (stage 0):* **the complete list of what `@بدون_فحص` changes.** It changes exactly two things: the overflow of `+ - *` and prefix `-` becomes two's-complement wrapping, and the shift count is masked to `width − 1`. Every other trap in the table above survives inside it: `قسمة على صفر`, `قسمة بتفيض` (`MIN / -1`), `فهرس بره المدى`, `شريحة بره المدى`, `مؤشر فاضي`, `أكيد على مفيش`/`أكيد على مشكلة`, `اتأكد`, `@ضيّق`, `تحويل عشري لصحيح`, `رقم مش حرف`, `@فخ()` and `وقّف`. That list is a contract between implementations: the same program under `@بدون_فحص` must take the same traps in any compiler.

## 3. Conversions

The complete list of implicit conversions:

1. an untyped literal → any numeric type it fits;
2. lossless integer widening `ص٨→ص١٦→ص٣٢→ص٦٤`, `ط٨→ط١٦→ط٣٢→ط٦٤`, `طN → صM` for `M > N` (`sxt`/`uxt`), `ط٨/ط١٦/ط٣٢ → مقاس`, `ص٨/ص١٦/ص٣٢ → فرق`, `ط٨/ط١٦/ط٣٢ → فرق` (`مقاس`/`فرق` are at least 32 bits on every target; `ط٦٤ → مقاس` is *not* implicit because it is not lossless on a 32-bit target); `ع٣٢ → ع٦٤`; `حرف → ط٣٢/ط٦٤/مقاس` and `ط٨/بايت → حرف` (every byte value is a scalar value);
3. `ت → ت؟`; `ت → ت والا غ` (as `تمام`) and `غ → ت والا غ` (as `مشكلة`) at return, assignment and argument positions — a compile error if `ت` and `غ` are the same type (write `تمام`/`مشكلة`);
4. `[ن]ت` lvalue → `[]ت`, `[]ت → []ثابت ت`, `&ت → &ثابت ت`, `*ت → *ثابت ت`, `*ت → *ت؟`, `&ت → *ت` (creating a raw pointer is safe; using it is not), `&[ن]ت → []ت`;
5. `&ت → &أي صفة` when `ت` implements `صفة`;
6. a named function or a capture-free closure → `دالة(…): …`.

*Decision (stage 0):* the conversions of items 1–4 **compose**. The checker applies any chain of them as one implicit step, so an `&ط٣٢` argument passes as `*ط٣٢؟` (`&ت → *ت → *ت؟`), a `&ت` passes as `*ثابت ت` (`&ت → *ت → *ثابت ت`), a `[ن]ت` lvalue passes as `[]ثابت ت` (`[ن]ت → []ت → []ثابت ت`), and a `&ت` passes as `(*ثابت ت)؟`; the chain is found by trying the listed edges in the order written (constness may only be *added*, nullability only *added*, and a reference may become a pointer but never the reverse). Part 5 §19's `&مكتوب` relies on this.

Everything else needs `زي`:

| Cast | Rule |
|---|---|
| integer ↔ integer | truncates or sign/zero-extends bits, never traps; `@ضيّق(ت، س)` is the checked integer→integer narrowing that traps (it accepts nothing else) |
| integer ↔ float | rounds toward zero; float → integer out of range traps |
| `منطقي → integer` | 0/1; the reverse is not allowed (use `≠ ٠`) |
| `حرف → integer` | the scalar value (`ح زي ط٣٢`); to a narrower type it truncates like any integer cast |
| `ط١٦/ط٣٢/ط٦٤/مقاس → حرف` | **traps** on a value > 0x10FFFF or in D800–DFFF; `حرف.من_رقم(ن): حرف؟` is the checked form; signed integers must be cast to unsigned first |
| payload-less union ↔ integer | to the tag value; integer → union uses `النوع.من_رقم(ن): النوع؟` |
| pointer ↔ `مقاس`, pointer ↔ pointer, `دالة(…)` ↔ `*فاضي` | allowed; the result may only be dereferenced inside `على مسؤوليتي` |

`زي` binds tighter than arithmetic (`س زي ص٦٤ * ٢`), and the type after it never contains a bare `والا` (Part 3 §2).

*Decision (stage 0):* **the remedy is part of the "cast rejected" message, not an optional nicety.** The table above says what is forbidden; the diagnostic says what to write instead, as one note on the same span: `≠ ٠` when the target is `منطقي`, `حرف.من_رقم(ن)` when the target is `حرف`, "pointers convert from `مقاس` only" when the other side is another integer, and `@ضيّق(ت، س)` for a checked integer narrowing. The same note appears at all four sites where a conversion is checked: `زي`, a signed integer-to-char conversion, `@فسّر` and `@ضيّق`. And the "cannot convert" message carries the note `جرّب «زي X» لو التحويل مقصود`. All of that is part of the message as written, so that two implementations do not say different things about the same line (§22.1).

## 4. Optionals and results

- `ت؟` holds `مفيش` or a value. `لو فيه س = تعبير { } والا { }` and `طول ما فيه س = تعبير { }` bind the value; `لو فيه س` alone rebinds an existing optional under its own name. `شوف` matches `فيه(س)` / `مفيش`.
- `س والا ق` yields the value or `ق` (right-associative, lowest precedence). `س والا { … }` runs the block, which must produce a `ت` or diverge (`رجّع`, `اخرج`, `وقّف`).
- `أكيد(س)` unwraps or traps with the source location.
- `ت والا غ` is the prelude type `نتيجة[ت، غ]`; `تمام(ق)` and `مشكلة(غ)` construct it. Errors are ordinary values, with or without payloads — the library's file error is exactly `نوع مشكلة_ملف { يا مش_موجود يا ممنوع يا مسار_بايظ يا نظام(كود: ط٣٢) }` (Part 7 §7): `نظام` carries the OS error code, the others carry nothing (the caller already knows the path). A payload-less error type costs one byte.
- `س == مفيش` and `س ≠ مفيش` are defined for every optional type (a tag test, or a null test for niche types), in عين-٠ too; `==` between two optionals needs `متساوي` on the payload (stage 1).
- Postfix `؟` on a `ت؟` in a function returning `ت٢؟` returns `مفيش` early; on a `ت والا غ` in a function returning `ت٢ والا غ٢` returns `مشكلة(غ٢.جاي_من(غ))` early. In عين-٠ the error types must be identical; from stage 1 the conversion trait `جاي_من[غ]` ("coming from": `طبّق جاي_من[مشكلة_ملف] على مشكلة_إعدادات { دالة جاي_من(غ: مشكلة_ملف): ده … }`) is applied automatically. The trait is not called `من` because `من` is a reserved word. Applying `؟` to an optional inside a result-returning function is an error — write `والا رجّع مشكلة(…)`.
- `ف() والا |غ| { … }` binds the error; `لو فيه ق = ف()` binds the success value and discards the error.
- A `ت والا غ` value that is neither used nor assigned is a **compile error** (`_ = ف()` to discard). Unused optionals are only a lint.
- There is no unwinding and no landing pad. `وقّف(نص)` prints the message and aborts the process (or calls the kernel's installed panic hook).
- `فاضي والا غ` functions return `فاضي` by falling off the end or by a bare `رجّع`; the lift to `تمام` is implicit.

## 5. Structs

```
نوع مستطيل {
    أصل: نقطة
    عرض: ع٦٤ = ١٫٠            // default field value
    ارتفاع: ع٦٤ = ١٫٠
}
```

- Value semantics: assignment and by-value passing copy the bytes. Structs larger than 16 bytes are passed by hidden pointer under the ABI; the callee cannot observe the difference because parameters are immutable.
- Literal `مستطيل { أصل: ن }` supplies the fields without defaults; `نقطة { س، ص }` is shorthand for `نقطة { س: س، ص: ص }`; `ده { … }` inside a `طبّق` builds `Self`.
- Fields are private to the module unless `عام`; `عام(قراءة)` makes a field readable from other modules but assignable only inside its own (`قايمة.طول` is such a field, so user code can read it and cannot break the bounds check). Methods live in `طبّق على النوع { }` blocks (any number, any module that owns the type or the trait — the orphan rule).
  *Decision (stage 0):* "assignable only inside its own module" covers **taking a mutable `&`**: `&س.حقل` on a `عام(قراءة)` field from another module yields `&ثابت ت`, not `&ت`, because a mutable reference is a write channel. The practical consequence is that a free function outside the module that wants `&قايمة[ت]` on an internal field needs a same-named method **inside** the module to hand it over.
- `==` on structs requires `متساوي` (`@اشتق(متساوي)`); in عين-٠ `==` is defined only for primitives (`حرف` included), pointers, `نص` and byte slices `[]بايت`/`[]ثابت بايت` (byte equality), payload-less unions, and `مفيش` against any optional (§4). `==`/`≠` on any other slice is element-wise (2026-10-12): equal lengths, then each pair of elements with the element type's own `==` — floats by the float rule (a `مش_رقم` element makes the slice unequal to itself, `-٠` equals `٠`), a type implementing `متساوي` through its `يساوي`, a slice of slices recursively — and a writable slice compares with a `ثابت` one of the same element. It is a call to the generic `صفات.شرايح_متساوية[ت]`, so every backend emits it the same way. A slice whose element type has no `==` is still refused, and `<`/`>` are not defined on slices at all. Padding bytes are never compared: `@اشتق(متساوي)` compares field by field.
- Layout is C layout by default (§13); `@تخطيط(عين)` opts into field reordering.

## 6. Tagged unions (`نوع … { يا … }`)

```
نوع شكل {
    يا دايرة(نق: ع٦٤)
    يا مستطيل(عرض: ع٦٤، ارتفاع: ع٦٤)
    يا نقطة
}
نوع لون { يا أحمر = ١ يا أخضر = ٢ يا أزرق = ٤ }
```

- Payload fields are all named or all positional; patterns may bind positionally (`مستطيل(ع، ر)`) or by name (`مستطيل(عرض: ع، ارتفاع: _)`).
- Construction is qualified: `شكل.دايرة(١٫٠)`, `لون.أخضر`. In patterns the qualifier is optional because the scrutinee type is known.
- **Tag values.** Implicit tags start at 0 in declaration order and each implicit tag is the previous tag plus one, also after an explicit value (C's rule). Explicit `= expr` is allowed only in a union whose variants all carry no payload; two variants with the same value are an error; a negative value forces a signed tag type. `ت؟` uses tag 0 = `مفيش`, 1 = `فيه`; `نتيجة` uses 0 = `تمام`, 1 = `مشكلة` — these are part of the C ABI of §17.
- Layout: the tag first (the smallest integer that fits all values, or `@تمثيل(ط٨)`/`(ط٣٢)` to force — a value that does not fit the forced width is an error), then the largest payload at its alignment. `@تخطيط(سي)` gives `struct { tag: ط٣٢; union { … } }` with a C-visible tag. `ت؟` and `ت والا غ` use the same rule (plus the pointer niche for `ت؟`).
- A payload-less union with explicit values converts to its integer with `زي`; `النوع.من_رقم(ن)` converts back checked.
- Recursive variants go through pointers: `يا عقدة(بعده: *عقدة؟)`.

`شوف` must be exhaustive; the compiler lists the missing variants (`ناقصك: مثلث، نقطة` — and that comma is a rule, §22.1). Arms are tried in order; guards (`لو`) do not count toward exhaustiveness. Lowering: a compare chain on the tag (a jump table when ≥ 4 arms from stage 1), then field loads.

*Decision (stage 0):* **payload field offsets are absolute.** The sentence above says "tag first, then the largest payload at its alignment" and does not say where offsets are measured from. They are measured **from the first byte of the whole union, tag included** — not from the start of the payload. The code generator therefore takes the offset as given and adds nothing to it. This has to be written down, because an implementation that chooses "relative to the payload" emits silently wrong code and no diagnostic catches it.

*Decision (stage 0):* **the empty payload.** A union all of whose variants are payload-less has size = the tag's size after alignment, and its payload offset is the tag's size (not aligned up to anything larger). This is consistent with "an error type with no payload costs one byte" in §4, but it was only stated indirectly.

*Decision (stage 0):* **`@محاذاة(ن)` on a tagged union raises the whole union.** §16 says `@محاذاة` applies to types, and the union paragraph talks only about tag and payload. What is meant: the attribute raises the alignment of **the whole union** — and its size with it — not the payload's alignment alone.

*Decision (stage 1):* **`نتيجة[ت، غ]` is not a union in the type table.** Its layout is the tagged-union layout (§16), but it has **no variant records**: tag 0 = `تمام` and 1 = `مشكلة` are fixed by the language, and the payload is one field at one offset. Any backend that treats `تمام`/`مشكلة` as variants and asks the type table for their indices will read a record out of bounds. The same holds for `ت؟` (0 = `مفيش`, 1 = `فيه`).

## 7. Traits (`صفة`) and implementations (`طبّق`)

```
صفة مطبوع {
    دالة اطبع_في(ده، م: &مسودة)
    دالة نص_منه(ده، مخ: &أي مخصص): نص والا مشكلة_ذاكرة {   // default method
        حط م = مسودة.جديد(مخ)
        ده.اطبع_في(&م)
        رجّع م.نص()
    }
}
صفة لفّاف {
    نوع عنصر
    دالة بعده(&ده): عنصر؟
}
طبّق مطبوع على نقطة {
    دالة اطبع_في(ده، م: &مسودة) { م.ضيف("({ده.س}، {ده.ص})") }
}
```

- A trait has required and default methods and associated types (`نوع عنصر`). `ده` in type position is the implementing type. Associated constants are written in an inherent `طبّق على النوع` block (`ثابت الأصل: نقطة = …`) and read as `نقطة.الأصل` — not in a trait (the grammar in part 3 has no `ثابت` in `trait_member`); inside `طبّق صفة على` a constant is a member not in the trait.
- `طبّق صفة على نوع { }` implements; `طبّق على نوع { }` adds inherent methods. Either side may be generic: `طبّق[ت: مطبوع] مطبوع على قايمة[ت] { }`.
- Orphan rule: at least one of the trait and the type must be declared in the current module.
- Operators map to traits (all trait and method names avoid keywords: the conversion trait is `جاي_من`, not `من`): `==` `≠` → `متساوي.يساوي`; `< > ≤ ≥` → `مقارن.قارن` returning `ترتيب`; `+ - * / %` → `جمع.اجمع`, `طرح.اطرح`, `ضرب.اضرب`, `قسمة.اقسم`, `باقي.باقي`; `س[ي]` → `فهرسة.عند` (`عند_متغير` when the place is written; Part 7 §2); `لكل` → `لفّاف`; interpolation → `مطبوع`; hashing → `هاش`.
- `@اشتق(مطبوع، متساوي، مقارن، نسخ، هاش)` on a struct or union generates the obvious implementations in the compiler (no macros). Every field type must implement the same trait; the error points at the field that does not. (`نسخ` is a marker: its derived impl has an empty body and the field check is the checker's own — Part 7 §2.)

  *Decision (2026-09-09):* **`@اشتق(مطبوع)` prints a value the way the source writes it**, so the output can be pasted back into a program: a struct as `اسم { حقل: قيمة، حقل: قيمة }`, a positional variant as `احتمال(قيمة، قيمة)`, a named-payload variant as `احتمال(اسم: قيمة)`, a payload-less variant as `احتمال`, a tuple as `(قيمة، قيمة)`, an array or slice as `[قيمة، قيمة]`. The name is written as declared, without the module path; the separator is `،` plus a space, matching the formatter. Nested values print through their own `مطبوع`, so nesting composes — **except `نص` and `حرف`, which are quoted and escaped, with `{` and `}` doubled as well** (`"منى"`, `'ح'`) — so that pasting the output inside an interpolated string does not re-open a hole. Without that the output is ambiguous: `مستخدم { اسم: ، سن: ٠ }` does not say whether the name is an empty string or a missing field, and a string containing `،` looks like two fields. The rule is what makes "paste the output back into a program" true rather than a slogan. This meaning applies to `@اشتق(مطبوع)` only; a hand-written `طبّق مطبوع` prints whatever its author wants, which is why the library's human-facing messages are hand-written and not derived. The specification was previously silent here, and unlike `متساوي`/`مقارن`/`هاش` the meaning of `مطبوع` is not self-evident, so any implementation would have had to invent an answer — and §12 depends on `@اشتق(مطبوع)` by name.
- Static dispatch is the default: a generic bound `[ت: مطبوع]` is monomorphized. `&أي مطبوع` is an explicit fat pointer `{بيانات، جدول}` whose vtable is emitted once per (type, trait); no vptr inside objects, no RTTI.
- **Object safety.** A trait is object-safe when every *required* method is non-generic and takes a receiver. Generic *default* methods are allowed in an object-safe trait: they are not in the vtable, and a call through `&أي صفة` instantiates them once per call site over the object-safe methods (this is how `مخصص.احجز[ت]` is callable on `&أي مخصص`, Part 7 §6). A required generic method makes the trait not object-safe.
- **Vtable layout** (fixed, so kernels and FFI code can build one by hand): `{ حجم: مقاس، محاذاة: مقاس، نضّف: دالة(*فاضي)؟، … required methods in declaration order, then the defaults that have a slot in declaration order, as دالة(*فاضي، …) }`; the `نضّف` slot is null unless the type implements `تنضيف` (year two).
- `أي صفة` **in a parameter** is sugar for an anonymous generic parameter bounded by that trait: `اطبع(س: أي مطبوع)` means `اطبع[ت: مطبوع](س: ت)` and is monomorphized (no fat pointer). In return position, `أي لفّاف` is an opaque static type (the caller cannot name it, the compiler knows its size; no heap). `أي صفة` in return position and `أي دالة(أ): ب` in return position (§9) are **one feature** — an opaque static type — not two. In عين-٠ `اطبع`/`اكتب`/`اطبع_خطأ` are compiler-known and take one `نص` (literal or interpolated).

### 7.1 Rules decided in stage 1

The specification was silent on the following, and building traits and trait objects in stage 1 had to decide them. They are rules now, not implementation details — for each of them the alternative is a different semantics that another compiler would plausibly have picked.

- **An inherent method satisfies a requirement.** A type that has an inherent method (from `طبّق على نوع`) with the name and shape of a required trait function **satisfies that requirement**, so `طبّق لفّاف على نص.لفّاف_حروف { نوع عنصر = حرف }` is accepted without re-writing `بعده`. This is consistent with the compiler's model — there is one method table keyed by (type, name), so a type's method is a type's method whatever wrote it. **And the check must happen after every method in the whole program has been registered**, not module by module as they load: an implementation that checks an impl the moment it sees it has an answer that depends on directory scan order, and the same project compiles or does not compile if that order changes. *(Note on the current state: the stage-1 compiler still checks at load time, so this behaviour is still order-sensitive. The rule is as written here; it is the implementation that has to catch up.)*
- **"not generic" in the object-safety rule means not type-generic.** The condition is that every required function **has no `[…]`** and takes a receiver. "Generic" there is *generic*, not `عام` (visibility), and the two words look identical in the sentence above.
- **A generic required function makes the object type not exist.** Not a warning: `&أي صفة` on a trait with a generic required function is an error at the point the type is written.
- **The order in which an impl is checked.** When a `طبّق` is missing a required function **and** also has a function that is not from the trait, **all** the messages are emitted together, **and the impl is registered anyway** — so the programmer sees the whole picture in one go instead of a cascade across several runs.
- **A duplicate impl is an error.** `طبّق مقارن على رقم` twice is a diagnostic (`duplicate-impl`), even with identical contents. **And the impl key is (trait, the trait's arguments, type)** — not (trait, type). Without the trait's arguments in the key, `جاي_من[غ]` has at most one impl per type and is effectively impossible. *(Implemented in stage 1: duplicates are keyed by (trait, trait arguments, type) while "does this type implement this trait?" stays keyed by (trait, type); the method-table name carries the trait's arguments after a `$` so the two impls do not overwrite each other -- `سجل-الاشتقاق` §3.)*
- **Associated types resolve at specialization.** `نوع عنصر = ت` enters the **same substitution map** as the instance's type parameters, so it resolves at specialization time under exactly the same rules. Order matters: the map is filled with the impl's and the function's type parameters **first**, and only then is each associated type's target resolved in a scope containing that map — which is what makes `طبّق[ت] لفّاف على قايمة[ت] { نوع عنصر = ت }` work. The alternative (lazy resolution at the call) gives different semantics in the corner cases.
- **An associated type cannot be named through a trait object.** `ده.عنصر` inside a default method called on `&أي لفّاف` is an error ("unknown name"), just as Rust's `dyn Trait<Item = …>` forces you to name it. So: a trait with an associated type is either not object-safe, or object-safe with the associated type unnameable through the object — and the second is what was chosen here.
- **Trait functions take the visibility of the trait.** `trait_member` in the grammar (Part 3 §1) has no `vis`, so `عام دالة قارن(…)` inside a `صفة` is a syntax error; a public trait's functions are public.
- **A supertrait is enforced at `طبّق`** (2026-09-16). `صفة مقارن: متساوي` means every `طبّق مقارن على ن` needs a `طبّق متساوي على ن` somewhere in the program (order does not matter), or `supertrait-missing` is reported at the `طبّق` itself — not far away at the first call. A generic impl (`طبّق[ت] مقارن على علبة[ت]`) is satisfied by a generic impl of the supertrait on the same base. Inside `[ت: مقارن]` the methods of `متساوي` are callable as usual (the body is checked per type). Still missing: calling a supertrait method **through** `&أي مقارن` (the vtable holds `مقارن`'s methods only) and upcasting `&أي مقارن` to `&أي متساوي`.
- **Signature matching is by shape only (year one).** What is checked at `طبّق` is the receiver, the parameter count and the type-parameter count (`trait-signature-mismatch`). Comparing the parameter **types** and the return type happens at the call, not at `طبّق`.
- **The receiver convention in the vtable.** The slots have the shape `دالة(*فاضي، …)` as stated above, and that is **not** the convention of a function whose receiver is `ده` by value on arm64. So the compiler emits a **wrapper** for such a function to put it in the table. The semantically cleaner alternative — requiring object-safe functions to take `&ده` — is not the one chosen here.
- **An overridden default method is visible through the object** (decided 2026-09-16, as in Rust). A default method that takes a receiver, is not generic, and whose signature mentions neither `ده` nor an associated type of the trait has **a vtable slot after all the required functions**, in declaration order; the slot holds the impl's override if there is one and the trait's body otherwise: `ع.قوله()` and `اعرض(&ع)` both call the `علبة` version. The rule looks only at the trait definition, so the slot order is the same for every type and the required slots do not move (a hand-built vtable for a trait with no such default stays valid). A default without a slot — generic, or with `ده` in its signature (it means something different in the type's copy than through the object) — is still copied in at the call site with the object itself as `ده`.
- **A default method with an `&ده` receiver needs the object to be a mutable binding.** `دالة اشتغل(حط ع: &أي عدّاد)` works; `دالة اشتغل(ع: &أي عدّاد)` gives «مينفعش تاخد مرجع بيتغيّر». This is not a gap in trait objects — it is the ordinary `&ده` rule.
- **A trait object is rejected at `بره` and `@تصدير` boundaries; a tuple is accepted.** Both are C-ordered structs on the surface, but the object's second word is an **عين vtable**, so it cannot cross the boundary; a tuple is an unnamed C struct with a fully defined layout, so it can (§17).
- **A trait impl on a built-in type belongs in the trait's module.** `ص٦٤`, `نص` and their siblings have **no defining module**, so the orphan rule makes the trait's own module the only place that can write `طبّق مطبوع على ص٦٤`. This determines the shape of the whole library: the traits and every built-in impl in one file, and the `قايمة`/`قاموس`/`مسودة` impls next to their types.
- **There is one method table, so the same (type, name) cannot be registered twice.** An inherent `يساوي` on `نص` plus a `متساوي` impl for `نص` containing `يساوي` is a duplicate registration. They must be **the same function**: written once, inside the impl, and found by `س.يساوي(ت)` because lookup goes by the receiver's **type**, not by the file that wrote it.

## 8. Generics

- Monomorphization only: one native copy per instantiation, deduplicated by mangled name. No code is generated for an uninstantiated generic.
- **Mangling** (part of the byte-identical bootstrap contract, Part 6 §1): the symbol is `مسار.اسم` followed by **a `$` before every type argument**, each argument written as its **Arabic canonical key** verbatim. So a function `ف` in module `وحدة` taking `*ص٣٢`, `نص؟` and `ص٦٤` has the symbol `وحدة.ف$*ص٣٢$نص؟$ص٦٤`, and a generic instance is written `مسار.اسم[أ,ب]`. Symbols stay Arabic in the executable’s symbol table. A name that **must** be ASCII — which means an `@تصدير` name and nothing else — passes through unchanged when it already is, and otherwise becomes `ain_` plus 16 lowercase hex digits of **FNV-1a 64** over the UTF-8 bytes (offset basis `14695981039346656037`, prime `1099511628211`). `@اسم` overrides all of this.
- Bounds are traits: `دالة أكبر[ت: مقارن](أ: ت، ب: ت): ت`; multiple bounds with `+`. Errors are reported at the definition, not at 400 lines of expansion. In عين-٠ bounds do not exist; generic bodies are re-checked per instantiation and errors point at the instantiation site (C++-style, bootstrap only). In عين-٠ the operators `== ≠ < > ≤ ≥` and the intrinsic `@هاش` are legal on a value whose type is a type parameter and are resolved per instantiation to the primitive/`نص`/pointer operation, or rejected at the instantiation site — this is how `قاموس[م، ق]` and `قايمة.موجود` are written in عين-٠ without traits (Part 6 §2.4).
- Inference: from argument types by unifying the outermost structure (`قايمة[ت]` against `قايمة[ص٣٢]`); from the expected type from stage 1. Explicit instantiation is `أكبر[ص٦٤](أ، ب)` and `قايمة[نص].جديد(مخ)`.
- Zero-sized type arguments (`فاضي`, an empty struct) are allowed: `@حجم` is 0, allocators return the dangling pointer of §12 without touching the heap, and pointer arithmetic on them is a no-op.
- Instantiation is limited to a depth of 64 nested instantiations (`ف[قايمة[ت]]` inside `ف[ت]`); the diagnostic prints the chain.
- Whole-program compilation (§18): generic bodies are re-checked from the AST per instantiation in year one; there is no module interface format. No specialization, no higher-kinded types, no variadics.

**Correction: the name mangling written above is not what either stage emits.** This bullet is a promise of byte-for-byte identity, so a gap between the text and the implementation is not a detail. What **stage 0 and stage 1 actually emit** (they agree on the symbol itself; the only difference between them is in the third bullet):

- The symbol is `مسار.اسم` followed by **a `$` before every type argument**, and each argument is written as its **Arabic canonical key** verbatim — not in the `p(ت)`/`pc(ت)`/`r(ت)`/`s(ت)`/`a(ن,ت)`/`o(ت)`/`t(أ,ب)`/`f(أ;ب)` encoding written above. So the real symbol of a function `ف` in module `وحدة` with arguments `*ص٣٢`, `نص؟` and `ص٦٤` is `وحدة.ف$*ص٣٢$نص؟$ص٦٤`.
- **The hash to ASCII is applied only to a symbol that must appear in the image** — an `@تصدير` name — not to every symbol. An all-ASCII symbol passes through unhashed.
- **The prefix is `ain_`, not `_ain_`**, and the hash is **FNV-1a 64 in both stages**. It used to be BLAKE2b-64 in stage 0 and FNV-1a in stage 1 — a latent divergence, since stage 0 rejects `@تصدير` outright and so never called the function. They were unified on FNV-1a (2026-09-09) so that one documented function does not have two answers; `tests/test_model.py::test_ascii_symbol_is_stable` pins the shared value.

This paragraph records the reality; it **does not change the normative text above**. Somebody has to decide which of the two is the contract — if the written encoding is intended, both stages change together in one commit along with a regeneration of every golden image; if the Arabic key is intended, the bullet above is rewritten. What is recorded here is what was observed, not a choice.

*Decision (stage 1):* **type identity is (shape, canonical key), not the key alone.** The canonical spelling is deliberately ambiguous: `*ت؟` spells both `pointer(optional(ت))` **and** `optional(pointer(ت))`, and the same ambiguity exists for `&ت؟`, `[]ت؟`, `[ن]ت؟`, and for `دالة(أ): ب` between a function signature and a function pointer. One key for two shapes is harmless in an implementation where a type is an object, but it is a real soundness bug in one that interns types in a table keyed by that string: the first shape registered takes the key and the second silently gets somebody else's type, producing false diagnostics on `مفيش` and on conversions. **So interning must be by (key, shape).** The stored key does not change, so the name mangling above stays byte-identical — the mangling is itself parenthesized (`p(o(ت))` versus `o(p(ت))`) and has never had this ambiguity.

*Decision (stage 0):* **`بايت` is a synonym, not a type.** The canonical key of `[]ثابت بايت` is `[]ثابت ط٨`, consistent with "`بايت` = `ط٨`" in §1.1. The practical consequence: an error message may say `ط٨` where the programmer wrote `بايت`. That is intended; a diagnostic may recall the original spelling where it has the span for it (§22.1).

*Decision (stage 1):* **a bound is checked at every instantiation, the span is the call site, and if it fails the body is not instantiated.** "Errors are reported at the definition, not 400 lines into an expansion" above is the **intent**; this is the rule that delivers it. The third clause is what turns it from an intent into a guarantee: without it you get the bound's message **and** a cascade from inside a body instantiated for a type that cannot do what the body asks.

*Decision (stage 1):* **a default method is mangled with the impl's module path.** A default method's body lives in the trait's module, and its symbol for a type living in another module takes the path of the **impl's** module, because that is what stops two types with the same simple name in two modules from colliding. (Names inside the body resolve in the **trait's** module, because that is where the body is written — the two are different things and both need saying.) Without this rule, two compilers emit different symbols for the same program.

## 9. Closures

- A closure literal is `دالة(س) = س * ٢` or `دالة(س: ص٣٢): ص٣٢ { … }`; parameter types are inferred from the call site or the assignment target when omitted.
- A closure that captures nothing has type `دالة(أ): ب` — a plain, C-compatible function pointer (this is the only closure form in عين-٠).
- A capturing closure has an anonymous struct type (its captures) plus a monomorphic call function. Captures are **by reference** by default and such a closure may not escape the frame: returning it, storing it in a struct or global, or passing it to a thread is a compile error (a syntactic check, the same rule as references, §9 of the memory model).
- `دالة(…) ياخد(س، ص) { … }` captures the listed variables **by value** (a copy, or a **move** for a value whose type implements `تنضيف` — §13.2); a closure that takes everything it uses by value may escape. The environment lives inline in the closure value; a closure larger than two machine words that must escape to the heap is boxed only through an explicit allocator (`صندوق[ت].جديد(مخ، …)`).
- A closure passed to a generic parameter bounded by `دالة(أ): ب` is monomorphized and inlined — no indirect call. `&أي دالة(أ): ب` is the dynamic form (fat pointer).
- Closures never allocate.

*Decision (stage 1):* **"what it captures" is defined syntactically.** Every mention of a name inside a closure body that is not bound inside that body counts as a capture, with no flow analysis at all. So in `دالة() { لو غلط { س } }` the name `س` **is captured** and the environment has a field for it, even though that branch can never run. This rule fixes **the size and shape of the environment**, which is something a systems programmer cares about, so the alternative (only what is actually read after flow analysis) has to be rejected explicitly. **And capture collection is blind to inner scopes**: a name bound anywhere inside the closure counts as inner for the whole body, so `دالة() { اطبع("{س}")؛ خلي س = ٢ }` does not capture `س`. A corner case, whose real fix is name shadowing — which is an error in the language anyway.

*Decision (stage 1):* **the environment's field order is fixed.** The names written in `ياخد(…)` come first in written order, then the remaining captures in order of **first appearance** in the body. That order is part of the byte-identical bootstrap contract on the same reasoning as §8: a different order is a different struct is a different image. The environment struct's name contains `$` (not an identifier character, Part 2 §3), so it can never collide with a programmer's name; and its counter is global to the program, not per body, so a generic function instantiated for two types yields two distinct environments.

*Decision (stage 1):* **a local constant is always captured by value.** `ثابت ك = ١٠٠` inside a function has no storage that ever gets filled — its value is folded at compile time — so capturing it by reference would read garbage. Any captured name that turns out to be a local constant is converted to capture-by-value, and the field's value comes from the folded constant itself.

*Decision (stage 1):* **`ده` is captured like any local.** A closure inside a method captures `ده` by reference like any other local, and it becomes a field named `ده` in the environment (`ده` is a keyword, so it cannot collide with another field). The other plausible reading — that `ده` inside the closure should be **the closure's own environment** — is a completely different semantics that another compiler might have chosen. (`ياخد(ده)` is still rejected by the parser.)

*Decision (stage 1):* **the escape rule is about "any container", not structs alone.** "return it, or store it in a struct or a global, or hand it to a thread" also covers arrays, slices, `قايمة` and any other container: all of them let the environment outlive its frame. A global is not checked explicitly because it is **impossible** anyway — the environment type has no writable name, and a global must be initialized by a folded constant.

*Decision (stage 1):* **the escape check is a mark on the type, not flow tracking.** A closure with at least one by-reference capture marks **its environment type**; any expression of that type standing in a position that leaves the frame is an error. That keeps the check syntactic and single-scope as §13.1 rule 3 requires, and yet `خلي ز = <closure>؛ رجّع ز` is still caught. And the message is **one**: when an escape is caught, coercion is abandoned so that a second message does not follow exposing an internal environment name to no purpose.

*Decision (stage 1):* **a capturing closure is a struct plus a method, not a new value form.** Inside the checker it becomes a struct whose fields are the captures (`ت` for by-value, `&ت` or `&ثابت ت` for by-reference) and a function whose receiver is `&ده` on that struct and whose body is a **copy** of the closure's body with every captured name rewritten to `ده.س` (by value) or `*ده.س` (by reference). The body is copied **always**, even for a closure called once. A consequence is that a generic parameter bounded by `دالة(أ): ب` receives a concrete environment type, so the call inside the instance is a direct call — which is what delivers the "no indirect call" promise above.

## 10. Iteration

- `لكل ع في تعبير { }` over a range (`أ..ب`, `أ..=ب`), array or slice is lowered by the front end to an index loop even in عين-٠. `لكل ع، ي في س` also binds the index (value first, index second — the value is what you always want). `لكل &ع في س` binds a mutable reference to each element (`*ع = ٠`). `لكل _ في ٠..ن` repeats.
- *Decision (stage 0):* in عين-٠ `لكل ع في ق` where `ق` is a `قايمة[ت]` (or a `&قايمة[ت]`) is compiler-known sugar for `لكل ع في ق.شريحة()`, in all three shapes (`ع`, `ع، ي`, `&ع`), so the stage-1 compiler can loop over its own token and node lists without spelling the slice. It is checked *before* the `بعده` rule below.
- In عين-٠ `لكل` additionally accepts, structurally, any struct value that has a method `بعده(&ده): ت؟`: `لكل ع في تعبير { … }` desugars to `حط لف_ = تعبير؛ طول ما فيه ع = لف_.بعده() { … }`, and the `ع، ي` form adds a `مقاس` counter. That is how `نص.حروف()` (a `لفّاف_حروف`) and `نص.سطور()` (a `لفّاف_سطور`) are looped over by the stage-1 lexer without traits (Part 6 §2.10).
- From stage 1 any type implementing `لفّاف` works: `لكل ع في م { … }` desugars to `حط لف_ = م.لفّاف()؛ طول ما فيه ع = لف_.بعده() { … }`, which after monomorphization and inlining is the same index loop. Ranges, slices, `قايمة`, `قاموس` (yielding `(مفتاح، قيمة)`), `نص.حروف()`, `نص.سطور()` implement it; `حوّل`, `صفّي`, `راكم` (fold), `لمّ` (collect) are lazy library adapters, not language.
- *Decision (stage 1), implemented 2026-10-13:* **the parenthesised `for_bind` destructures a tuple element.** `لكل (أ، ب، …) في س` works over any sequence whose element is a tuple of that many fields — an array, a slice or a `قايمة` of tuples, and any iterator (`بعده(&ده): (…)؟`: `مرقّم()`, `قاموس.لفّاف()` and adapters over them) — not only over a `قاموس`, which keeps its direct key/value binding (Part 6 §2.10). It is the single-name loop plus a destructuring `خلي` as the first statement of the body (`لكل $ع في س { خلي (أ، ب) = $ع ؛ … }`), so each name is a copy of its field, `_` skips one and `حط` makes one mutable. The count of names must equal the tuple's arity (`wrong-arg-count`), and an element that is not a tuple keeps the old refusal (`pair-binding-needs-map`). There is no `&` form.
- `لف` is the only loop that produces a value: `خلي س = لف { … اخرج ٤٢ }`.
- Labels: `الخارجية: لكل … { لكل … { اخرج الخارجية } }`.

## 11. Pattern matching

`شوف` is an expression. Patterns: `_`, literals (integers, chars, strings, bools), ranges `أ..=ب` of integers or chars, bindings, variants with one or more levels of sub-patterns, `فيه(س)`/`مفيش`, `تمام(س)`/`مشكلة(غ)`, tuples, `|` alternatives, `لو` guards. Struct patterns `نقطة(س: ٠، ص)` and slice patterns are stage 1. Exhaustiveness is checked for unions, optionals, results, bools and ranges of integers; a wildcard arm satisfies it.

*Decision (stage 1):* **a tuple has no variants**, so a tuple pattern all of whose elements are irrefutable (bindings or `_`) covers every case on its own and needs no `_` arm after it. This was implied and never stated.

## 12. Strings

- `نص` is an immutable UTF-8 view: `.طول` (bytes), `.مؤشر` (`*ثابت بايت`), `.عدد_الحروف()` O(n), `.حروف()` iterates Unicode scalars, `.بايتات()` is `[]ثابت بايت`, `س[أ..ب]` slices bytes (boundaries are the programmer's responsibility; `.قص(أ، ب)` validates). Literals live in `.rdata` and have static lifetime.
- **Validity.** A `نص` is a byte view that *should* hold UTF-8, and every library constructor validates (`نص.من_بايتات`) or produces valid text; but byte slicing on a non-boundary, `مسودة.ضيف_بايتات` and a hand-built `نص { مؤشر، طول }` can produce an invalid view in safe code, and that is *not* undefined behaviour. `.حروف()`, `.عدد_الحروف()` and interpolation decode leniently: each byte of an invalid sequence yields U+FFFD and nothing traps. `==` and hashing are on bytes.
- **Empty views never have a null pointer.** `""`, `[]`, `ذاكرة.شريحة_من(م، ٠)` and an allocator's zero-byte result all carry the *dangling* pointer whose address is the element alignment (`@محاذاة(ت)` as a `مقاس`; 1 for `نص`), so the all-zero niche of `نص؟`/`[]ت؟` is never a valid non-`مفيش` value. `شريحة_من` takes a `*ت`, which is non-null by type; building a slice from a `*ت؟` is a type error.
- There is no `+` on `نص`: concatenation allocates and must name its allocator through `مسودة` (the builder). Owned strings are `نص_مملوك` (from `مسودة.اقفل()`), raw bytes are `[]بايت`; a byte-string literal `ب"\x89PNG"` is a static `[]ثابت بايت` (Part 2 §4).
- Interpolation `"{س} {ع:.٢} {ن:x} {ك:ع}"` lowers at compile time to a fixed chain of `مطبوع.اطبع_في` calls into a fixed stack buffer (for `اطبع`) or the caller's `مسودة`; format specs are parsed into a static struct; there is no runtime format interpreter and interpolation itself never allocates.
- `سي"…"` gives a NUL-terminated `*ثابت بايت` for FFI; `.نسخة_سي(مخ)` makes one at runtime. Windows wide APIs go through the `نص.يونيكود١٦(مخ)` codec in the library — written and differential-tested first, because the compiler's own file I/O depends on it.

## 13. Memory and ownership model

**Year one: manual memory with allocators passed as values, `بعدين` for cleanup, and a small set of compiler-checked guard rails. No GC, no ARC, no RAII, no borrow checker.**

Why: a sound borrow checker is the largest single piece of a Rust front end and cannot sit on the Python stage-0 critical path; C++-style RAII needs copy/move constructors and hidden destructor calls, which is the complexity being replaced; ARC puts atomic traffic in interrupt handlers. Explicit allocators plus `بعدين` have an obvious lowering, work in a kernel with no heap, and make every allocation visible in the signature.

### 13.1 Rules enforced in year one (all cheap)

1. **Allocators are values.** Nothing in the language allocates. Every allocating library function takes an allocator (`&مخصص` in عين-٠, `&أي مخصص` from stage 1). `نظام.مخصص_عمومي` (size classes over `VirtualAlloc`/`mmap`), `ذاكرة.ساحة` (arena), `ذاكرة.مخزن` (fixed buffer), `ذاكرة.صفحات` (raw pages) ship in the library; a kernel supplies its own. There is no global implicit heap.
2. **`بعدين` / `بعدين لو مشكلة`** run LIFO at every exit of the enclosing block — fall-through, `رجّع`, `اخرج`, `كمّل` and `؟`. `بعدين لو مشكلة` runs only when the function exits with `مشكلة(…)`. A deferred statement may not `رجّع`. Lowering: the compiler copies the deferred statements inline at every exit; no runtime list, no landing pads.
3. **References are non-null and frame-bound in the cheap cases.** `&ت` is created safely and dereferenced safely. The compiler rejects returning a reference to a local or to a by-value parameter, storing one into a global, and capturing one in a closure that escapes (a one-scope syntactic escape check). Storing a reference in a struct field is allowed and *unchecked* (documented as programmer responsibility until the year-two checker); a reference returned from a `&ده` method is tied to its receiver (§13.2, rule 5); the debug allocator's quarantine and `0xAA` poisoning surface most dangling bugs immediately.
4. **Slices carry length**; indexing and slicing are bounds-checked and trap. `[]ثابت ت`, `&ثابت ت`, `*ثابت ت` are enforced read-only.
5. **No implicit copies of owning types**: a struct with a `سيب` or `نضّف` method is flagged by a lint when copied silently (year two makes it a linear move).
6. **Uninitialized memory** exists only as `@مش_مهيأ` and fresh allocations (`حط س: ت` without an initializer is instead checked for definite assignment). Reading it in safe code is *not* undefined behaviour: the read yields an unspecified but stable value of the type ("freeze" semantics — a buffer read before it was filled contains garbage, and the program means what it says). The exception is a type with invalid bit patterns — `منطقي`, `حرف`, tagged unions, optionals with a tag, references, `&أي` — for which a read of an unfilled value *is* undefined; such a value may only be `@مش_مهيأ` inside `على مسؤوليتي`, while integer, float, pointer, array-of-those and `@تخطيط(سي)`-struct-of-those buffers may be `@مش_مهيأ` anywhere (this is what `حط مؤقت: [٤٠٩٦]بايت = @مش_مهيأ` relies on). Struct padding bytes are unspecified, `@اشتق(متساوي)` never compares them, and `ذاكرة.قارن` on a struct with padding is a lint warning.
7. **Debug allocator** (`ذاكرة.مراقب`): quarantines and poisons freed blocks, records allocation sites, traps on double free, free of an unknown pointer, and use of quarantined memory; reports leaks at exit.

### 13.2 Year two (additive, never a rewrite)

**Implemented (2026-09-16): linear moves and destructors.** `صفة تنضيف { دالة نضّف(&ده) }` lives in `صفات`.

- **Linear moves**: a value of a type that implements `تنضيف` has one owner. Binding (`خلي`/`حط`), assignment, by-value passing, a by-value `ده` receiver, returning, and a field value in a struct literal all **move** it; the moved-from slot becomes like one never assigned, so using it is `use-after-move` («اتستخدم بعد ما اتنقل») through the same definite-assignment check, and assigning to it makes it valid again. Plain data types stay copyable. Refused at compile time: a move inside a loop from a slot outside it (`move-in-loop`), a move out of a field, element, or through a reference (`move-out-of-place` — the original owner would clean it again; take `&` instead), an owned value with no owner — an expression statement or `_ =` (`discarded-owned-value`). **Capturing one by value is a move into the closure** (implemented 2026-10-13; it used to be refused as `owned-capture`): `ياخد(س)` consumes `س`, and the closure's environment — a struct (§9) — gets a generated `تنضيف` impl whose `نضّف` cleans the owned captures in reverse order. So the closure value is itself an owner by the ordinary rules: cleaned exactly once when its owner leaves scope (however many times it was called), moved by binding, by-value passing and returning (a generic callee that takes it by value cleans it at its own exit), never copied, `discarded-owned-value` if nobody holds it, and calling it after it moved is `use-after-move`. Inside the body the capture is reached through the environment reference, so it can be lent (`&س`) but not moved out (`move-out-of-place`). A struct that stores such a closure must implement `تنضيف` and call the field's `نضّف()` like for any owned field. A closure handed to a thread (`خيوط.شغّل`, `شغّل_على`, `حضّر`, `ورشة.شغّل`) is moved into the thread's copy, which is cleaned on that thread when the closure returns and before `استنى` can observe the result; if the thread cannot be started the copy is cleaned by the spawner.
- **A trait method takes a view, not ownership** (2026-10-13). A by-value `ده` receiver moves only in an **inherent** method (`طبّق على ن { دالة استهلك(ده) }`). A method that fulfils a trait requirement — written inside `طبّق صفة على ن`, a default lifted from the trait, or an inherent method the trait accepted (§7.1) — gets its by-value `ده` on an owned type as a **view** of a value its owner still holds: calling it does not move, the method does not clean it at its end, and moving it out from inside (passing it by value, binding it, returning it, calling a consuming method on it) is `move-out-of-place`. The reason is that the prelude traits are written for every type and by-value `ده` there means "read the value" (`مطبوع.اطبع_في`, `متساوي.يساوي`, `مقارن.قارن`, `هاش.هاش`), and the compiler itself calls them on a value whose owner is still alive: interpolation `{س}` (in `اطبع` and in `مسودة.ضيف`), `==`, `<` and friends, hashing, a `&أي صفة` table slot, and `@اشتق` over an owned field. All of these are **borrows**: the value is cleaned exactly once, at the end of its owner's life, however often it is printed or compared. (Before this the method cleaned its view and the owner cleaned again — `نضّف` ran twice.) **The exception is the arithmetic traits** — `جمع`, `طرح`, `ضرب`, `قسمة` and `باقي`: their methods build a new value out of their operands, so `أ + ب` consumes both and `س += ص` consumes the old `س` (the receiver is owned, and the method cleans it). Any other method that must consume is written as an inherent one whose name is not a requirement of a trait the type implements. By the same reasoning, consuming a value **through a reference** (`ر.استهلك()` with `ر: &ن`) is `move-out-of-place`, and a by-value `ده` in an inherent method is a slot like any parameter — moving it (`خده(ده)`) clears its flag and using it afterwards is `use-after-move`.
- **Opt-in destructors**: `طبّق تنضيف على ملف { دالة نضّف(&ده) { … } }`. The compiler inserts `نضّف` at scope exit for every owned slot (a local or a by-value parameter) — **as ordinary عين statements in the tree**, not a new mechanism in the generators: after the declaration `$حيN = صح` and `بعدين { لو $حيN { س.نضّف() } }`; a move rewrites the name as `{ $حيN = غلط ؛ س }`, and assignment to a slot that holds a value computes the new value first, then cleans the old one if the slot still owns it, then stores — so `س = س.ف()` with a consuming `ف` (and `س += ص` on a type implementing `جمع`) cleans the old value once, inside `ف`. So the order is reverse declaration, interleaved with written `بعدين`, it runs at every exit (`رجّع`, `اخرج`, `كمّل`, `؟`), a move on one branch is decided by the flag at run time and the optimiser folds it when the state is known. No copy constructors, no implicit copies of owning types, `نضّف` cannot fail, and it is called even on `خلي`. A function with an expression body (`دالة ف(م: مورد): ت = تعبير`) behaves like one with a block: the compiler wraps the expression in a block whose tail it is, so an owned parameter is cleaned after the expression is evaluated (2026-10-13; it used to leak). Kernel code that wants to stay fully manual simply does not implement `تنضيف`.
- **No hidden field cleanup**: a struct (or array) containing an owned value must implement `تنضيف` itself and clean its fields by hand, or it is `owned-field-without-cleanup`. Generic instances that still contain a type variable are not checked (the body is checked per specialisation).
- **Done (2026-09-24): ownership in the library.** `قايمة` and `قاموس` **own an owned element moved into them**: `فضّي` and `سيب` clean it exactly once, `قاموس.ضيف` cleans the value it replaces, and what comes out through `شيل` belongs to whoever took it — `لو فيه س = call()` cleans `س` at the end of its body (if the optional is a place — a name or a field — `س` is a copy and is not cleaned). An owned map value is reached with `جيب_مرجع` (`&ق؟`); `جيب`/`جيب_بـ` copy, so they refuse it at compile time with `@لازم` at the call itself, and an owned key is refused by name too (it is copied while probing). The machinery is library code: `@بيتنضف(ت)` and `@نضّف(م)` (Part 2 §9). The containers themselves still do not implement `تنضيف` — `سيب` + `بعدين` keep their meaning for existing code — and whoever wants a container freed automatically wraps it in **`ملك[ت]`** (`حط ق = املك(قايمة[ت].جديد(مخ))`, the container in `ق.هو`): `ملك` implements `تنضيف` for any type implementing `يتساب` (`قايمة`, `قاموس`, `مسودة`, `نص_مملوك`), and `سيب` is now safe to call twice.
- **Not yet:** `ت؟` itself does not implement `تنضيف` (an owned value inside an optional is cleaned only when bound from a call), and `لكل ع في قايمة` yields copies that are not cleaned.
- **A local borrow checker** (implemented 2026-09-16) inside one function, in source order. A place is described by a path (a slot or a global, then fields, and `[]` for indexing through a pointer — a list or slice — which is a "container" whose contents may move), and a **mutating** borrow is a `&ده` receiver or `&place` passed to a `&ت` parameter. Borrow `ب` touches place `ج` when `ب` is a prefix of a container in `ج`'s path. Refused: (1) `ق[ي].ح = value` where the value mutates the place's container — §20 evaluates the place first (`place-before-borrow`; the compiler itself had 21 such sites, fixed with a `خلي`, and one reference fixed by reordering: the x64 trap-routine request now comes before the function label, like the other routines); (2) one call borrowing the same place (or a place and part of it) twice with one of them mutating (`aliased-borrow`); (3) a `لكل` body mutating what it iterates or what holds it (`iterator-invalidation`); (4) a reference in a local slot taken from inside a container (`خلي ر = &ق[ي]`) read after the container was mutated (`dangling-borrow`) — a mutation in one `لو` arm does not invalidate the reference in its sibling arm; (5) (2026-10-13) **a reference returned from a method whose receiver is `&ده`/`&ثابت ده` borrows from the receiver** (`خلي ر = م.قيمة()` — Rust's elision rule, with no region names): held in a local slot, it may not be read after the receiver is **consumed** (a by-value `ده` method on an owning type — one that is cleaned up, or has a `سيب` like a guard — §13.1 item 5), **moved** (an owned value went elsewhere), or **goes out of scope** while the reference sits in an outer slot (`dangling-borrow`); and it may not be returned from the function when the receiver lives in its frame — a local, a by-value parameter, or a field of one — neither directly (`رجّع م.قيمة()`) nor through a slot (`local-reference-escape`). A receiver behind a reference or pointer (`ده.حقل.قيمة()` inside `&ده`, or `ن.مرجع()` with `ن: &ت`) returns as before, and a by-value `ده` method on plain data reads a copy and invalidates nothing. What is tracked is a plain reference (`&ت`/`&ثابت ت`) bound to a slot or returned at once; a reference inside an optional (`&ت؟`), a slice, a reference taken from inside the reference (`&ر.حقل`) and assignment of a new value to the receiver are still outside the rule. **Not yet:** a loop that uses the reference before the mutation in the same body (order is source order), references stored in a struct or returned from a free function (not from a receiver), and `شوف`; then per-module opt-in whole-signature checking with explicit region names only where elision fails; arena region tagging for `ساحة`.
- Never: garbage collection, implicit reference counting (`عداد_مرجعي[ت]` is an ordinary library type built on `تنضيف`), copy constructors.

## 14. Constants and globals

(A constant's value may come from the compiler — `@مدمج` in module `هدف` — or from a surface alternative; §23.1, §23.4.)

`ثابت` is evaluated at compile time by a small evaluator over integers, floats, bools, chars, strings, `@حجم`/`@محاذاة`/`@إزاحة`, and struct/array literals of those. Top-level `خلي` (immutable, has an address) and `حط` (mutable) globals must have constant initializers; there are no static constructors. Cycles between `ثابت` initializers are errors; cycles between types and functions are legal.

## 15. Unsafe: `على مسؤوليتي`

Outside `على مسؤوليتي` the language guarantees: no null dereference, bounds-checked indexing and slicing, checked unwraps, defined integer overflow behaviour, exhaustive `شوف`, no reads of uninitialized locals, and (from year two) no use after move. Use-after-free through references and data races are **not** prevented in year one — ahead of C++, behind Rust, and stated honestly.

`على مسؤوليتي { … }` (an expression) or `على مسؤوليتي دالة …` unlocks exactly:

- dereferencing `*ت` / `*ثابت ت` and pointer arithmetic (below);
- integer ↔ pointer and unrelated pointer ↔ pointer casts, `@فسّر`;
- reading an `اتحاد` field; creating an `@مش_مهيأ` value of a type with invalid bit patterns (§13.1 rule 6);
- calling a `بره` function not marked `@آمن`, calling a function declared `على مسؤوليتي دالة`;
- `@اقرا_متقلب` / `@اكتب_متقلب`, `@اقرا_مش_محاذي` / `@اكتب_مش_محاذي`, `@تجميع(…)`.

**Pointer arithmetic and comparison** (inside `على مسؤوليتي`): `م + ن` / `م - ن` move by `ن` elements of `@حجم(ت)` (`ن` any integer type); `م.بايتات(ن)` moves by bytes; `م[ي]` is sugar for `*(م + ي)`; `م١ - م٢` between two pointers of the same element type is the element distance as a `فرق`, and `م١.فرق_بايتات(م٢)` the byte distance; `< > ≤ ≥` compare addresses of same-typed pointers (`==` is safe everywhere); `*فاضي` has no element size, so it moves only through `.بايتات(ن)`; `&*م` (or `م.مرجع()`) turns a `*ت` into a `&ت` (`*ثابت ت` into `&ثابت ت`) with the programmer answering for its validity — this is how containers hand out references into raw storage.

**`@فسّر(ت، س)`** requires `@حجم(ت) == @حجم(typeof س)` and `@محاذاة(ت) ≤ @محاذاة(typeof س)`; the target may not be `منطقي`, `حرف`, a tagged union, an optional, a reference or `&أي` unless the surrounding block is `على مسؤوليتي` (it is the programmer's promise that the bits are valid). `@ضيّق` is integer → integer only. `@مش_مهيأ` is an untyped value that adopts the context type. `@فخ()` has the diverging type.

**Inline assembly** (stage 1; the text is assembled only when the code is selected and the target has `فيه_تجميع`, §23.2): `@تجميع("mrs {٠}, cntvct_el0"، مخرجات: [س]، مدخلات: []، يبوظ: ["memory"])` — the string names operands by position `{٠}` `{١}` …, outputs first then inputs; `مخرجات` binds each to a `حط` local of integer, float or pointer type, `مدخلات` to any such value; `يبوظ` lists clobbered registers by name plus `"memory"`, which makes the statement a compiler barrier for memory. Without `"memory"` the compiler may move loads and stores across it. A `@بدون_مقدمة` (naked) function may contain only `@تجميع` statements and constants, has no locals and no prologue, and the compiler makes no assumption about registers at its entry. `mrs`/`msr` take **any architectural system register by name** (2026-09-21, ق-١٩): 1624 names in any letter case, from a table generated from LLVM (`مترجم/مسجلات_النظام.عين`) that the assembler and the disassembler both read -- or the generic form `s<op0>_<op1>_c<CRn>_c<CRm>_<op2>`. A name is checked for direction as the Arm manual defines it: `msr` to a read-only register (such as `midr_el1`) or `mrs` from a write-only one (such as `oslar_el1`) is a compile error; the generic form is not checked, so it remains the way out for anything the table does not know. **Vectors and cryptography** (ق-٢٢, ط-٨): on arm64 `ldr`/`str`/`ldp`/`stp` with `b h s d q`, `movi`, `aese aesd aesmc aesimc`, `pmull`/`pmull2`, arranged `eor` (`vN.16b`), and `ld1`/`st1` with a list of up to four registers — written `{{…}}` inside an Ain string, since `{` starts an expression; on x64 `xmm0–xmm15` with `movdqu movdqa pxor por pand pshufb pshufd pslldq psrldq`, AES-NI (`aesenc aesenclast aesdec aesdeclast aesimc aeskeygenassist`) and `pclmulqdq`. Outside a naked function, writing a callee-saved vector register (`v8–v15`, and Windows' `xmm6–xmm15`) is a compile error, like `x19–x28`. **Fences**: `@حاجز(قراءة)` (`dmb ishld`), `@حاجز(كتابة)` (`dmb ishst`), `@حاجز(كامل)` (`dmb ish`; `mfence` on x64), `@حاجز(مترجم)` (compiler-only, no instruction); device memory needs `@حاجز(كامل)` around volatile MMIO sequences.

**Assembly on x64** (2026-09-16): Intel syntax — destination first, `[base + index*scale ± disp]`, `qword`/`dword`/`word`/`byte` when the size is not implied, and `[rip + name]` for the address of a label in the block or an عين symbol (function or global). Operands get `rax rcx rdx r8 r9 r10 r11` in that order (the volatile set Windows and SysV share), and `{ن:w}` is their 32-bit form. `call`/`jmp` to a name that is not a label become a `rel32` relocation against an عين function; conditional branches go to labels only. Outside `@بدون_مقدمة`, writes are allowed to volatile registers only, unless the block pushed that register first (and `cpuid` writes `rbx`, so it too); the stack inside a function is 16-byte aligned with the Windows shadow space reserved, so a `call` from a block need not touch `rsp`. The set: moves, arithmetic, conditions (`jcc`/`cmovcc`/`setcc`), control, system (`cli sti hlt cpuid rdtsc rdmsr wrmsr lgdt lidt ltr invlpg iretq swapgs syscall in out`, `mov crN` and reading segment registers), `rep movs/stos`, `.byte .word .long .quad`, and **VMX** (2026-09-22, ق-١١): `vmxon`, `vmclear`, `vmptrld`, `vmptrst` on a memory operand, `vmread`/`vmwrite` with 64-bit registers or memory, `invept`/`invvpid`, and `vmlaunch`, `vmresume`, `vmxoff`, `vmcall`, `vmfunc` -- byte for byte as LLVM. On arm64 the other half of ق-١١ was already there: `hvc`, `eret`, `tlbi …e2`, `at s1e2…` and every `EL2` register by name (ق-١٩); and `@نداء(مقاطعة، EL2)` saves `ELR_EL2`/`SPSR_EL2` (2026-09-30).

Volatile access for MMIO is spelled with the builtins, never elided or reordered by the compiler (the hardware ordering is the fence's job): `@اكتب_متقلب(0x4000_0000 زي *ط٣٢، ١)`.

### 15.1 What is undefined inside `على مسؤوليتي`

The complete list. Everything not on it is defined, so an optimizer may assume only these.

| Undefined | Note |
|---|---|
| dereferencing a pointer that does not point into a live allocation of at least `@حجم(ت)` bytes (dangling, freed, one-past-the-end, integer-fabricated address that was never exposed) | the only pointer-validity rule |
| a misaligned load or store through `*ت` / `&ت` | not UB when the type is `@مضغوط`, or when done with `@اقرا_مش_محاذي` / `@اكتب_مش_محاذي` |
| pointer arithmetic that leaves the allocation by more than one element past its end, or wraps the address space | comparison of such pointers is also undefined |
| a data race: two threads accessing the same location without synchronization, at least one writing | unchecked in year one; atomics (§21) and fences define the synchronization |
| reading a `منطقي`, `حرف`, tagged union, optional, reference or `&أي` whose bits are not a valid value (via `@فسّر`, `اتحاد`, `@مش_مهيأ` or a cast pointer) | §13.1 rule 6 |
| calling a `بره` function with an argument the callee's C contract forbids, or through a function pointer of the wrong signature or convention | |

Explicitly **defined**: there is no type-based aliasing — any pointer may read or write any object of any type through any pointer type of suitable alignment, exactly as C with `-fno-strict-aliasing` (`خام.مؤشر زي *راس_رزمة` and a `*ط٣٢` view over a `[]بايت` are fine). Integer → pointer casts carry the provenance of whichever live allocation the address falls in (the exposed-address model): an address obtained by casting a pointer to `مقاس` may be cast back and used. Reading uninitialized plain data yields an unspecified stable value (§13.1 rule 6). Signed overflow never happens (it traps or wraps).

## 16. Layout and ABI attributes

- **Default struct layout is C layout**: declaration order, natural alignment, tail padding, never reordered. The same struct works for FFI, page tables, packet headers and on-disk formats with no annotation. `@تخطيط(عين)` opts into reordering for size.
- `@مضغوط`: alignment 1, no padding; `@مضغوط(ن)` caps every field's alignment at `ن` (C's `pack(n)`), for headers that are 2- or 4-byte packed. Taking `&` of a packed field wider than its packed alignment is a compile error (no misaligned references escape), and so is `&` of a packed field of struct type; a raw `*ت` to such a field is obtained with `@عنوان_مش_محاذي(س.حقل)` and must be accessed through `@اقرا_مش_محاذي`/`@اكتب_مش_محاذي`. Direct loads and stores of packed fields are emitted byte-wise or unaligned as the target allows.
- `@محاذاة(ن)` on types, fields, globals and `خلي`/`حط` locals (`@محاذاة(٤٠٩٦)` page tables, `@محاذاة(٦٤)` cache-line locks, `@محاذاة(١٦) حط مؤقت: [٦٤]بايت` for a DMA or SIMD buffer on the stack; stage 0 over-allocates and aligns the frame slot, `sp` itself stays 16-aligned).
- `@تخطيط(شفاف)` on a single-field struct gives it the ABI of the field (newtypes).
- Tagged unions: tag first (smallest fitting integer or `@تمثيل(ط٨)`), payload union at the largest payload's alignment; `@تخطيط(سي)` = `struct { tag: ط٣٢; union }`. And **payload field offsets are absolute** (from the union's first byte, tag included), **an empty payload** makes the size equal the tag's size after alignment, and **`@محاذاة(ن)` raises the whole union** — all three in §6.
  *Decision (stage 0):* "C layout is the default" is a statement about **structs** and does not widen a union's tag. An unannotated `نوع … { يا … }` therefore gets the *smallest* unsigned integer that fits its largest tag — `ط٨` for every union of at most 256 variants, which is what Part 6 §5 emits. `ط٣٢` appears only when `@تخطيط(سي)` is written out (a C-visible tag) or `@تمثيل(…)` forces a width. The tag of `ت؟` and of `ت والا غ` is always `ط٨`, inside a `@تخطيط(سي)` struct too.
- `ت؟` of a pointer, reference, slice, `نص`, function pointer or `&أي` uses the all-zero niche, so `*ت؟` is exactly a C nullable pointer and `بره` functions may return it. Every other `ت؟` is the fixed C struct `struct { uint8_t tag; /* padding to alignof(T) */ T value; }` and `نتيجة[ت، غ]` is `struct { uint8_t tag; union { T ok; E err; } }` with the tag values of §6 — a public ABI, unchanged inside a `@تخطيط(سي)` struct (the tag stays `ط٨`; use `@تمثيل(ط٣٢)` on your own union if C needs a 4-byte tag).
- `@حجم`, `@محاذاة`, `@إزاحة` are compile-time constants and may appear in array types: `[@حجم(راس)]بايت`.
- Bit-fields (`ط٣٢ @بتات(٥)` under C layout, matching the target C compiler's packing) are year two.

## 17. Calling conventions and FFI

(`@نداء(مقاطعة)` is refused by name on a target without `فيه_مقاطعات`, and `بره` on a target without `فيه_استيراد` — §23.3.)

- One convention per target in year one, and `@نداء(عين) == @نداء(سي)`, so every عين function is callable from C and the stage-0 backend has exactly one call sequence to get right.
- **Windows arm64**: AAPCS64 as Microsoft ships it — `x0–x7`/`v0–v7` arguments, `x8` indirect result for aggregates > 16 bytes, aggregates ≤ 16 bytes in up to two `x` registers, HFAs ≤ 4 in `v` registers, larger aggregates copied by the caller and passed by pointer, `x18` reserved and never touched, `x29` frame pointer always set, `x30` link, 16-byte-aligned `sp`, no red zone, varargs always in `x` registers. **Windows x64**: `rcx rdx r8 r9`, `xmm0–3`, 32-byte shadow space, aggregates > 8 bytes by pointer. SysV on Linux/macOS later, Apple's arm64 variant (varargs on the stack) with the macOS port.
- Slices are two words, `ت؟` and `ت والا غ` are ordinary C structs under these rules (`ص٣٢؟` is 8 bytes → one register on arm64). How the language's own types travel under each C ABI:

| Type | Windows arm64 | Windows x64 | SysV x64 / Apple arm64 |
|---|---|---|---|
| `نص`, `[]ت` (16 bytes) | two `x` registers; returned in `x0:x1` | > 8 bytes: caller copies it and passes a pointer; returned through a hidden pointer in `rcx`, which shifts every other argument right by one | SysV: two integer registers; Apple arm64 as Windows arm64 |
| `ت؟` with a niche | one register | one register | one register |
| `ت؟` with a tag, `ت والا غ`, tuples, structs | ≤ 16 bytes in up to two `x` registers (HFAs in `v`), larger by caller copy and pointer, returned via `x8` when > 16 bytes | ≤ 8 bytes in one register, otherwise by pointer; returned via hidden pointer when > 8 bytes | SysV classification (INTEGER/SSE eightbytes); larger than 16 bytes in memory |
| `منطقي` | passed as an 8-bit 0/1 value; the *caller* zero-extends to the register width, and a `بره` callee re-normalizes (`cmp #0` / `cset`) before use | same | same |
| `دالة(…): …` | one pointer | one pointer | one pointer |

  So `@نداء(عين) == @نداء(سي)` holds per target, and the table is what a C header for an `@تصدير` function must declare.
- **Varargs.** Arguments matched by `...` get C's default promotions: `ص٨/ص١٦/ط٨/ط١٦/منطقي/حرف` → `ص٣٢`/`ط٣٢`, `ع٣٢` → `ع٦٤`; a `نص` or slice is rejected. On Windows arm64 varargs go in `x` registers (floats too); on Windows x64 a float vararg is duplicated into the corresponding integer register; on Apple arm64 varargs go on the stack.
- Stack probes for frames > 4 KiB are self-emitted (no CRT). `.pdata/.xdata` unwind codes from stage 1 (needed for Windows stack walking and the debugger).
- `بره "kernel32" { … }` emits PE import-directory entries directly — no import libraries; each function gets an IAT slot called through `adrp/ldr/blr`. On Linux/macOS the library name maps to `.so`/`.dylib`.
- `@اسم("WriteFile")` sets the link symbol so the identifier on the line stays Arabic; bare Latin identifiers are also allowed. `@تصدير` adds a function to the PE export table (with its `@اسم` or a hashed name). `@نداء(سي)` is the default inside `بره`; `@نداء(نواة)` is the kernel's own convention; `@بدون_مقدمة` (naked) requires an `@تجميع` body (§15). `@نداء(…)` may also decorate a function-pointer *type* (`@نداء(سي) دالة(ص٣٢): ص٣٢`, `@نداء(مقاطعة) دالة()`), so a handler table has an expressible type and a future `@نداء(عين) ≠ @نداء(سي)` split has somewhere to go. `@قسم("…")` and `@محلي_للخيط` place globals. `@محلي_للخيط` (خطة-الخيوط.md §1.3) goes on a global `حط`/`خلي` only, without `@قسم`, `@تصدير` or a mention in `@تجميع`, and its type is an integer, float, boolean, character, pointer, or an array or struct of those: one copy per thread copied from the template, accessed relative to the thread pointer (a 16-byte control block, then the variables). On Linux arm64 the pointer is `tpidr_el0` and the main thread's block is set up before user code; with no operating system the "thread" is the processor, the pointer is `tpidr_el1`, and the kernel prepares one block per processor with `معدن.جهّز_كتلة_الخيط`. On Linux x64 the pointer is `fs` (the data sits before it), on Windows the loader creates each thread's block from the image's TLS directory, and the C route follows the same layouts. x64 with no operating system refuses it by name. `@مش_بترجع` marks a function that never returns.
- **`@نداء(مقاطعة)`** is target-specific. On arm64 there is no call into a handler: the function takes no parameters — or exactly one, `(إطار: &معدن.إطار_مقاطعة)` — the compiler saves `x0–x30`, `ELR_EL1` and `SPSR_EL1` in its prologue, restores them and ends with `eret`. The frame *is* that save area in its exact layout (`س: [٣١]ط٦٤`, `الرجوع`, `الحالة`), so every change to it **is restored** by `eret`: a syscall writes its return value into `س[٠]`, a context switch chooses where execution resumes. A `&ثابت` frame or a second parameter is refused, and the frame is refused by name off native arm64 (`SP_EL0` is not in the frame — the handler reads and writes it through `@تجميع`); the programmer places such functions into the 2 KiB-aligned, 16-entry vector table (`@محاذاة(٢٠٤٨) @قسم(".text.vectors")`) with `@تجميع` stubs that branch to them, and reads `ESR_EL1`/`FAR_EL1` through `@تجميع`. A handler running at EL2 (a hypervisor) is written `@نداء(مقاطعة، EL2)` (2026-09-30): the same frame in the same layout, but `الرجوع` and `الحالة` are `ELR_EL2` and `SPSR_EL2` (the kernel puts its table in `VBAR_EL2` and reads `ESR_EL2` itself); `@نداء(مقاطعة، EL1)` is the default spelled out. Any other level, or a third argument, is refused, and the level itself is refused by name off native arm64. On x64 (2026-09-16) the handler takes nothing, `(إطار: &معدن.إطار_مقاطعة_س٦٤)`, or `(إطار: &معدن.إطار_مقاطعة_س٦٤، كود: ط٦٤)` for a vector that pushes an error code (8, 10–14, 17, 21, 29, 30) — that form is what tells the compiler whether an error code is on the stack, so the wrong one for the vector corrupts the stack. The compiler pushes a zero in place of the code when there is none, then **all** general-purpose registers (`rax` lowest), so the stack is exactly `إطار_مقاطعة_س٦٤`: `س: [١٥]ط٦٤` (`rax rcx rdx rbx rbp rsi rdi r8…r15`), `الكود`, `الرجوع` (`RIP`), `القطاع`, `الأعلام`, `المكدس` (`RSP`), `قطاع_المكدس`; after `cld` its address goes in the first argument register. The epilogue restores from the same frame, drops the code and ends with `iretq`, so any change to the frame takes effect. On native `ريسك٦٤` (2026-09-30, ق-١٠) the handler takes nothing or `(إطار: &معدن.إطار_مقاطعة_ريسك)`: its address is the entry of a routine that reserves 272 bytes, stores `x0–x31` (8 bytes each from offset 0, `س[٠]` always zero, `س[٢]` the `sp` before the routine), `mepc` at 256 and `mstatus` at 264, puts the address in `a0` and calls the body as an ordinary function; afterwards it restores `mepc`, `mstatus` and every register from the frame, `sp` last (so writing `س[٢]` switches stacks), and ends with `mret`. `ecall` leaves `mepc` on itself, so a syscall handler adds 4 to `الرجوع`. The kernel installs the handler's address in `mtvec` itself (direct mode) — on a board from a descriptor a `@متجه` handler is reached from the generated trap routine with the same frame (§23, `ريسك٦٤` boards). The arm64 frame is refused on x64 and ريسك٦٤, and each of the others likewise. Everything else (stack switching, `SP_EL0` selection, nested interrupts) belongs to a kernel-ABI appendix, not the language.
- `بره` signatures must be FFI-safe: fixed-width integers, `مقاس`/`فرق`, floats, `منطقي` (as a byte), raw pointers, `*ت؟`, C-layout structs, function pointers, `@تمثيل(ط٣٢)` payload-less unions, `...` varargs. `نص`, slices, references, non-pointer optionals and results are rejected at the boundary. Calling a `بره` function requires `على مسؤوليتي` unless the declaration carries `@آمن`.
- `@تصدير` functions may be called by C exactly like `بره` functions are called by عين; `نص` arguments must be split into pointer and length by hand.

## 18. Modules and visibility

(`هات` of a surface module binds to its declarations, and uses resolve to the selected alternative — §23.4.)

- One file = one module; the module path is the file path relative to the package root with `/` → `.` (`نظام/ملفات.عين` → `نظام.ملفات`). No module header, no header files. A directory `س/` that contains `س/س.عين` is also the module `س` (its siblings are `س.ي`), so a module can grow into a directory without renaming imports.
- **Package root.** The root is the nearest ancestor directory of the root file (the file named on the `عين ابني` command line) that contains `عين.حزمة`; if there is none, the root file's own directory. `هات أ.ب` resolves to `أ/ب.عين` (or `أ/ب/ب.عين`) under the root, then under the standard library, then under each dependency directory listed in `عين.حزمة`, in that order. Stage 0 finds the standard library in `مكتبة٠/` next to `عين٠.py`, or in the directory named by the environment variable `عين_مكتبة`.
- Everything is private to its module unless `عام`. `هات نظام.ملفات` brings the module in under its last segment (`ملفات.افتح`); `هات … باسم اسم` renames; `هات من نظام.ملفات { افتح، اقفل }` imports items unqualified.
- Whole-program compilation in year one (all files in one invocation, cross-module inlining, no per-file rebuilds); two-pass name resolution (declarations first, bodies second); cycles between modules are legal for types and functions, illegal for constant initializers.
- Symbols are mangled as `مسار.اسم$args` and hashed to ASCII for object files (§8); `@اسم` overrides.
- The prelude (`اطبع اكتب اطبع_خطأ وقّف اتأكد أكيد نتيجة تمام مشكلة قايمة قاموس مسودة مخصص نظام ذاكرة`, and in the full language `ترتيب` and the traits of Part 7 §2 `مطبوع متساوي مقارن هاش هاشر جاي_من لفّاف تنضيف نسخ جمع طرح ضرب قسمة باقي فهرسة`) is imported into every module and may be shadowed.

*Decision (stage 0):* **module path segments are names and are folded like any name** (Part 2 §2.1). A file called `أدوات.عين` is found by `هات ادوات`, and a file called `ادوات.عين` is found by `هات أدوات` — and two module paths are compared on the folded key and on the normalized path (single `/`, no `.` or `..`), not on the text as written. Without that normalization the same file is loaded twice under two different paths.

*Decision (stage 0):* **the file that is loaded twice.** If a standard-library file is also named on the command line, it is loaded once as a library module (`نظام.ملفات`) and once as a root module (`ملفات`). The source map interns **by file path**, so the second one is given the **first one's module path**, and the result is a "name defined twice" diagnostic. That is the intended behaviour and it is what decides the diagnostics in this case; it is also why the project's tools never pass library files on the command line.

*Decision (stage 0):* **an imported type name shadows its own module's name.** `هات من وحدة { وحدة }` makes `وحدة` the type name, and the module itself no longer has a name in that file. This follows from the scoping rules, but it is surprising enough to write down; the way out is `هات وحدة باسم اسم_تاني`. The same applies to any type whose name equals its module's.

*Decision (stage 0):* **a type argument may be a qualified name.** `قايمة[وحدة.نوع]` and `قاموس[نص، وحدة.نوع]` are legal, because a type argument is a full `type` from Part 3 §2, not a bare identifier. This sentence exists because there is no example of it in the tree and somebody avoided it out of doubt.

## 19. Entry point and process model

- The program starts at `دالة ابدأ()`, which must live in the root module (the file named on the command line), is implicitly exported, and is an error to define anywhere else or twice. It may return `فاضي` (exit 0), `ص٣٢` (the exit code) or `فاضي والا غ` (the error is printed to standard error through `مطبوع` and the process exits 1). In عين-٠, where there is no `مطبوع`, the `غ` of `فاضي والا غ` must be `نص` or one of the prelude error types (`مشكلة_ذاكرة`, `مشكلة_ملف`), which the stub knows how to print.
  *Decision (stage 0):* the عين-٠ stub prints exactly one line to standard error and no newline more — for a `نص` the text itself, for a prelude error type the variant name (`خلصت`, `مش_موجود`, …) and, when that variant carries a payload, `(` the payload rendered by the عين-٠ interpolation rules of Part 6 §2.10 `)`, so `مشكلة_ملف.نظام(٢)` prints `نظام(2)`. Any other `غ` is a compile error at the signature («`ابدأ` بترجع مشكلة عين-٠ مش عارف يطبعها»), not a silent exit 1. Every other return type is the existing «`ابدأ` لازم ترجع `فاضي` أو `ص٣٢` أو `فاضي والا غ`».
- The compiler emits the entry stub: on Windows it fetches the standard handles, calls `ابدأ`, then `ExitProcess` with the result. `ابدأ`'s own `بعدين`s run inside `ابدأ` like any function's; the stub runs nothing else. There is no CRT dependency on any target.
- The PE stack reserve defaults to 8 MiB (`SizeOfStackReserve`; 1 MiB committed) because the stage-0 stack machine gives every local a frame slot and a recursive-descent parser recurses deeply; `مكدس = ١٦_٠٠٠_٠٠٠` in `عين.حزمة` or `--مكدس=` on the command line overrides it.
- Freestanding builds (`عين ابني --بدون_نظام`) emit no entry stub; the kernel names its own entry symbol with `@تصدير @اسم("_start")` and supplies its own allocator and panic hook. Until `نظام.عند_الوقف` has installed a hook, `وقّف` and every trap spin on `brk`/`wfi`, and `اطبع` is a compile error (there is no output device) -- unless the program installs an output hook with `نظام.عند_الطباعة`: then `اطبع`, `اكتب` and `اطبع_خطأ` are accepted, their bytes go to the hook with the channel (what is printed before the installation is dropped), and the trap routine writes its line (`file:line:col: reason`) through the same hook before the panic hook runs. "Installs" is a compile-time fact here: a call to `نظام.عند_الطباعة` reachable from the program's code. A kernel whose descriptor gives `الأنوية` greater than one has its trap **elect** first (as hosted threads do, §21): the first core to arrive writes and calls the hooks, every later one sleeps in `wfi`, so two cores' messages do not interleave.
- Command-line arguments and environment are library calls (`نظام.وسيطات(مخ)`, `نظام.بيئة("اسم")`); `نظام.اطلع(كود)` exits after running no deferred statements.
- Tests: functions marked `@اختبار` are collected by `عين اختبر` and fail on `وقّف` or a false `اتأكد`.

*Decision (stage 0):* **`ابدأ` lives in the root module only, and the search skips library modules.** "must live in the root module" above has two consequences that need saying out loud, because they dictate the shape of **every tool in the project**:
  1. An imported module never holds an entry point, even if it writes `دالة ابدأ()` — so any tool that wants a golden program to import it must split in two: an **engine** (a module holding all the work, exposed as public functions) and a **front end** (a tiny root file containing nothing but `ابدأ`).
  2. The search skips standard-library modules to begin with, so a library file named on the command line can never be an entry point.

  This is not a defect — it is an architectural decision the language imposes, and it is better taken before the tool is written than after.

(`اطبع` is an error when `فيه_جهاز_خرج` is false and selected code reaches it, a note otherwise — §23.3.)

## 20. Evaluation order

- Operands, function arguments, struct-literal fields and array elements are evaluated in **source (logical) order** — first typed, first evaluated. In an RTL rendering that is right-to-left.
- `و` and `أو` short-circuit; `والا` evaluates its right operand only when the left is `مفيش`/`مشكلة`.
- Assignment evaluates the target place first, then the value, then stores; compound assignment reads the place once.
- A call evaluates the callee expression first (`جدول.جيب(س)()`, a function-pointer field), then the arguments left to right; method calls evaluate the receiver, then the arguments.
- `رجّع تعبير` evaluates the expression and copies it into the return slot *before* any `بعدين` runs, so a deferred statement that mutates a local named in the expression cannot change what is returned. In a function returning `ت والا غ`, `رجّع ف()` tests the tag of the value at run time to decide whether the `بعدين لو مشكلة` statements run — it is not a static property of the `رجّع`.
- Deferred statements run in reverse order of registration at each scope exit; `بعدين` inside a loop body runs at the end of each iteration.
- `شوف` arms are tested in order; the first match wins; guards are evaluated only when the pattern matches.
- Integer traps, bounds traps and `وقّف` abort immediately without running `بعدين` (there is nothing to unwind into); the panic hook may choose to `نظام.اطلع`.

## 21. Concurrency

The language has five atomic intrinsics (§21.1), three markers the checker computes (§21.2), one closure rule for teams (§21.3), `@محلي_للخيط` (§19) and `@بيستنى` -- everything else is library, in three modules (Part 7 §9): `ذرّيات` in every build, `معدن` for kernels and freestanding code, and `خيوط` over the `نظام.مضيف` surface. The memory model is C11's/LLVM's, no more and no less. **Data races are not prevented in year one** (§13): the markers stop something unsafe from being **sent or shared** without `على مسؤوليتي`, not two threads reading and writing one cell through a raw pointer. If `async` ever lands it is a pure compile-time state-machine transform over `طاقم`, `إلغاء` and the wait words, so a kernel can drive it from interrupts. No green threads, no runtime scheduler.

### 21.1 Atomics (stage 1, `مترجم/خطة-الخيوط.md` §1.1)

```
@ذرّي_اقرا(م: *ت، ترتيب): ت
@ذرّي_اكتب(م: *ت، ق: ت، ترتيب)
@ذرّي_زوّد(م: *ت، ن: ت، ترتيب): ت                 // fetch-add — returns the old value
@ذرّي_بدّل(م: *ت، ق: ت، ترتيب): ت                 // exchange — returns the old value
@ذرّي_بدّل_لو(م: *ت، قديم: ت، جديد: ت، ترتيب): ت  // compare-and-swap, strong
```

- All of them require `على مسؤوليتي` ("atomic access needs «على مسؤوليتي»").
- **The ordering is a bare name** in the last argument, one of `مرتاح` `اكتساب` `إطلاق` `اكتساب_إطلاق` `متتابع`, matched by normalised key like the kind of `@حاجز`; the language has no ordering type and no run-time ordering. Any other name: "`x`: not an atomic ordering" (`bad-ordering`).
- **A1:** `ت` is an integer up to 64 bits (`ط٨…ط٦٤ ص٨…ص٦٤ مقاس فرق`), `منطقي` or a pointer; not a float, `حرف` or a struct. `@ذرّي_زوّد` takes integers only. `م` may be `*ثابت ت` for `@ذرّي_اقرا` only. The error is "type mismatch".
- **A3:** what C11 leaves undefined is a compile error: a read takes `مرتاح اكتساب متتابع`, a write `مرتاح إطلاق متتابع`, the other three all five.
- **A4:** `@ذرّي_بدّل_لو` is strong: it succeeded when the result `==` `قديم`. A spurious LL/SC failure is retried inside the loop and never escapes.
- **A5:** the cell is at its natural alignment (which is why the C backend aligns every byte buffer to 16), and under `عتاد` `@حجم(ت)` does not exceed the descriptor's `أكبر_ذرّية` ("the cell is wider than `أكبر_ذرّية`", `not-on-target`). Under `مقاطعات` (one core, by the descriptor) the operation is a plain load and store with interrupts masked around it (`PRIMASK` on Cortex-M, `mstatus.MIE` on RV32), so a cell of any width up to 64 bits is accepted even where `أكبر_ذرّية` is smaller -- on the native 32-bit rows (`أرم٣٢`, `أرم٣٢-م٠`, `ريسك٣٢`, `ريسك٣٢-إ`) and their boards; every other row refuses the method by name. `قفل_عتاد` still refuses by name at every reached atomic.
- The addition wraps (C11); there is no overflow trap.
- **Lowering:** on arm64 read and write are one instruction (`ldr`/`ldar`, `str`/`stlr`), the rest an `ldxr|ldaxr` … `stxr|stlxr` … `cbnz` loop (acquire → `ldaxr`, release → `stlxr`), and a failed compare-and-swap ends in `clrex`. On x64: `mov`, `xchg` for a sequential write, `lock xadd`, `xchg`, `lock cmpxchg`. In C: `__sync_lock_test_and_set`, `__sync_fetch_and_add`, `__sync_val_compare_and_swap`, inlined with no helper symbols.
- The library: `هات ذرّيات` — `ذرّي[ت]` (sequential default, twins named by ordering, `خام()`), `علم`, `حلقة[ت]` (part 7).

### 21.2 Thread markers: `مبعوت`, `مشترك`, `مستقل` (خطة-الخيوط.md §1.5)

Empty traits in the prelude, computed by the checker from a type's structure (memoised per type; a cycle through a struct assumes yes):

| Type | `مبعوت` | `مشترك` | `مستقل` |
|---|---|---|---|
| scalars, `منطقي`, `حرف`, `نص`, function pointers | yes | yes | yes |
| `*ت` | no | no | yes |
| `&ت` | no | no | no |
| `&ثابت ت`, `[]ثابت ت` | if `ت: مشترك` | if `ت: مشترك` | no |
| `[]ت` | if `ت: مبعوت` | no | no |
| arrays, optionals, results, structs, unions, closure environments | if every component | if every component | if every component |
| `&أي ص` | if `ص` requires `مشترك` (or `مبعوت`) as a parent | if `ص` requires `مشترك` | no |

- **M1:** `على مسؤوليتي طبّق[ت: مبعوت] مبعوت على صندوق[ت] { }` is a promise over the structure — in the type's module, with an empty body, its bounds checked on the type arguments; without `على مسؤوليتي` it is refused, `مستقل` is never implemented by hand, and `على مسؤوليتي` before a non-marker `طبّق` is refused (`bad-marker-impl`).
- **M2:** `صفة عداد: مشترك { … }` requires the marker of every implementor, checked at the `طبّق` itself (`parent-marker-missing`; a generic impl is checked only where an object is formed): its object is formed only from a type that satisfies it, and satisfies it itself. And `مخصص: مشترك` (D-31).
- **M3:** an unmet bound (`[ت: مبعوت]`) names what blocked it (`not-thread-safe`): "type «خلية» is not «مبعوت»: it contains «*ص٦٤»", and "this closure is not «مبعوت»: it captures «عدّاد» by mutable reference".
- In the library: `ذرّيات.ذرّي[ت]` is always sendable and shareable, `حلقة[ت]`, `معدن.قفل_دوّار[ت]`, `خيوط.قفل[ت]` and `خيوط.قناة[ت]` when `ت: مبعوت`, and `قايمة[ت]` is `مبعوت` when `ت: مبعوت` (Part 7 §9).
- **M3ب:** copying a sync object (a type with a hand-written `مشترك`) warns `silent-copy-of-sync` — "the copy is another, independent sync object" — in the three places that copy: a by-value capture in `ياخد` (capture its reference by value, `ياخد(&…)`), **assignment and binding** (`حط ب = أ`, `ب = أ`), and **an argument to a by-value parameter** (`ف(أ)`) — take its reference, `&…`. The warning is for copying a **place** (a local or global variable name, a field, an element): a fresh value from a call or a literal is not a copy, `رجّع` is not one of the three, a type that is cleaned up moves (so there is no copy), and a by-value receiver `ده` is deliberate consumption (`ماسك.سيب`, `ورشة.اقفل`).
- **K-M4 (literals):** a literal from any module may name a `عام(قراءة)` field (construction is not assignment) and may leave out any defaulted field, private or public; the default is resolved in the struct's module; and `= ٠` on a field whose type is a type parameter means all-zero bits of the instantiated type. So `حط العدّاد = ذرّيات.ذرّي[ط٣٢] { }` and `حط الإحصائيات = معدن.قفل_دوّار[ص٦٤] { محمي: ٠ }` are folded constant globals.
- **H1:** a library function that may sleep carries `@بيستنى` (library-only), and an `@نداء(مقاطعة)` handler that reaches one through resolved calls is refused ("this interrupt handler reaches «…» — which waits", `waits-in-interrupt`). Calls through function pointers are not seen.

### 21.3 Threads and teams (خطة-الخيوط.md §1.6–§1.9)

- **C1:** `خيوط.شغّل` and `شغّل_على` take `دالة(): ت + مبعوت + مستقل` -- every capture **by value** (`ياخد`), and the closure copy lives with the thread.
- **C2:** a team child (`ط.شغّل(ف)` inside `طاقم[غ].افتح`) takes only `… + مبعوت`: it may capture **by reference** a name declared **outside** the `افتح` call when its type is `مشترك` (a mutable reference to something `مبعوت` is refused), because the team waits for all its children before returning. A name declared inside the body captured by reference is refused (`captured-inside-team`). **C2ب:** `ياخد` of a reference or slice into the team is the same thing (`ref-into-team`).
- **C3:** what comes from outside reaches the child through the body's `ده`; the markers look only at the names the child reads from it. A `ده` whose type is a reference is captured **as a copy of that reference**, not as a reference to its slot, so the child stays correct after the body returns.
- **Reading through `ده`:** the body gets `&ثابت طاقم[غ]`, so a child can only use the team's `&ثابت ده` methods.
- **S6 (trap election):** in a program that creates threads, a trap does a compare-and-swap on a global word before printing: the winner prints its message and exits the whole process, and losers sleep. No interleaved messages, no thread running on after a trap.
- **D-31:** an allocator called from more than one thread is `مشترك` (Part 7 §6).

## 22. Gender policy

Keywords and library names are gender-invariant masculine imperatives or adjectives (`رجّع`, `كمّل`, `فاضي`, `موجود`). `دي` is never a keyword. Diagnostics choose `ده`/`دي` from the type name's ending so that messages read as Egyptian: "النوع ده مش بيطبّق مقارن", "القيمة دي مش مستخدمة".

### 22.1 Message-shape rules

Part 1 §5.7 and the paragraphs above give examples of messages. Those examples are **rules**, not decoration — two implementations read the same line and diverged on it — so they are written out here:

- **Lists in messages are joined with the Arabic comma only.** `ناقصك: مثلث، نقطة`, never `مثلث ونقطة`. No "and" before the last item, and no trailing comma. This applies to every message with a list in it: the missing variants of a `شوف`, the missing fields of a struct literal, and the cycle chain between constants.
- **A related location is part of the message, not a note.** "first defined here", "declared here" and "inside `ف[ت]`" are locations with their own rendered snippets under the primary one — and a single message may carry **two** related locations. A message stated in one place that points at another place is half as useful without them.
- **A name is printed as it was written, not as its folded key** (Part 2 §2.1). The consequence is that the internal representation must remember **the name's own span**, not the span of the declaration containing it: an implementation that keeps only the declaration's span cannot implement this line at all.
- **Blame at the specialization boundary.** "an error inside a generic body is blamed on the instantiation site" (§8) has a limit: an error raised while **resolving the signature** or while **specializing a type** is *not* blamed on the instantiation site — it is the same at every instantiation, so it is blamed where it is defined. What is blamed on the instantiation site is an error inside the copied **body**. This distinction is what makes two implementations say the same thing about the same program.
- **The remedy is part of the message** wherever there is one known remedy: the `زي` table in §3, `استعمل «س_»` for a name that folds to a keyword (Part 2 §2.1), and «قصدك `أ و ب`؟» for an attached `وX` (Part 2 §6).

## 23. The target

There is no text-skipping conditional compilation: **every alternative is checked in every build**, and only the selected one is built. The tools are target constants, target branches, surfaces, per-target bodies, and refusal by name. (Design and rationale: `مترجم/خطة-الهدف.md`, D-20.)

### 23.1 The descriptor and module `هدف`

A compilation runs under one **target descriptor**: name, machine (`أرم٦٤ س٦٤ أرم٣٢ ريسك٣٢ واسم٣٢ ريسك٦٤`), system (`ويندوز لينكس ماك من_غير_نظام واسي عويس`), backend (`أصلية سي`), format, pointer width and capabilities. It is built from a built-in name (`--هدف لينكس-x64`) or a `.هدف` file (`key = value` lines; an unknown key is an error), and `عين أهداف` lists them: the built-in rows, then the shipped boards (every descriptor in `مترجم/أهداف/` that has a «فلاش»: name, machine, processor, flash, RAM and output device), then the package's `أهداف =`. `--من_غير_نظام`/`--خام` set `النظام = من_غير_نظام`. `عويس-arm64` (Owais request 28) is an Owais-format image at `0x8000_0000` with a runtime: `__ain_start` calls `ابدأ`, output goes to the Owais log, exit sends the ending on the start channel, and arguments and files come from the start card and the bag (`مكتبة/نظام/عويس.عين`). `عويس-x64` (Owais request 43) is its x64 twin: the same image and contract, code in the Windows-x64 convention, the kernel call is exactly the four bytes `66 90 0F 05` with its number in `rax` and arguments in `rdx r8 r9 r10`, and the clock is `rdtsc`. With `--خام`, `--جدول_التموضع` makes the image carry **the location of every absolute 64-bit pointer inside it** so a loader can place it at any address: a `ط٣٢` count at byte 8, a `ط٣٢` table offset at byte 12, then one `ط٣٢` per 64-bit word holding an address -- the table sits at the end of the image, 8-aligned, and without the flag the count and offset are zero. These are the same locations `PE`'s `.reloc` is built from, so the table is identical on `arm64` and `x64`. A loader adds (load address - `--أساس_الصورة`) to every word the table names (2026-09-18). With the Owais format (`--صيغة عويس` or `عويس-arm64`, Owais request 35) the same flag makes the header 56 bytes and its version 2: the word at byte 48 is the address of a read-only section holding `OWRELO1\0`, a 64-bit count, then one 64-bit offset from the image base per word holding an address, sorted; it also names every address in the symbol and line tables. The loader adds the difference to those words and to the header's own addresses. Without the flag the image is byte-identical to before (version 1, 48 bytes). A 32-bit absolute address (`.long label` in x64 assembly) has no place in a table of 64-bit words, so the flag refuses it in both formats (2026-09-29). On native `ريسك٦٤`, `--صيغة عويس` changes only the format (Owais request 10): the same bare-metal `virt` program with its output, in a read+execute code section and a read+write data section on its own page, with `--أساس_الصورة` on a page boundary (default `0x8000_0000`); `--جدول_التموضع` without the Owais format is refused there (an ELF image loads at its address), and `النظام = عويس` stays `أرم٦٤`-only. The atomics method (`ذرّيات = عتاد | مقاطعات | قفل_عتاد`) is a descriptor key derived from `أكبر_ذرّية` and `الأنوية` when not stated, and is set by `ذرّيات = "…"` in `عين.حزمة` or `--ذرّيات <method>` over it; `مقاطعات` with `الأنوية ≠ 1` or `عتاد` with `أكبر_ذرّية = 0` is an error (§21.1).

**32-bit machines and boards (M13).** `أرم٣٢`/`ريسك٣٢`/`واسم٣٢` have pointer width 4: `مقاس`/`فرق` are 32-bit, a string or slice is two words, and a literal that does not fit `مقاس` is refused on that row only (`--كل_الأهداف` reports it from any host). Today they build through C only (`سي-واسم٣٢`, `سي-أرم٣٢`, `سي-ريسك٣٢`, no OS; output, exit and heap come from the `ain_host_*` hooks). A **board descriptor** is a `.هدف` file with `فلاش`/`رام` (`"0x20000000 64K"`), `مكدس`/`كومة`, `متجهات`/`مقاطعات_النواة`/`نبض`, `جهاز_الخرج` (`pl011` `stm32_usart` `sifive_uart` `semihosting`), `عند_الفخ`, `فيه_منقّح` and `وحدة`; descriptors chain with `أصل = "cortex-m3"` (the parent first, the child writing over it). `--لوحة X` reads `مترجم/أهداف/X.هدف` and `--بالسي` selects the C backend; the build writes `X.c` and `X.ld` (vectors and code in flash, the stack at the start of RAM, `.data` in RAM with its bytes in flash), prints the suggested C command and stops. `@متجه("name")` on a function that also carries `@نداء(مقاطعة)` binds it to a table entry (`نبض`, a core exception name or `IRQ<n>`); unbound entries go to a default handler that reports and exits 3. `@على("lm3s6965evb")` matches the board or processor name, and `هات لوحة` brings in its module (its `جهّز()` is called by the boot code before `ابدأ`). A float literal that becomes `ع٦٤` on a board with `اصطلاح_العشري = لين` gets the `soft-f64` warning.

**Native `واسم٣٢` (M14).** The `واسم٣٢` row emits a WebAssembly module from a native backend on `النظام = واسي` (WASI preview 1: the module imports from `wasi_snapshot_preview1` and exports `memory` and `_start`; files are relative to the preopened directory); the default output is `.wasm`. `--من_غير_نظام` on it gives `من_غير_نظام-واسم٣٢`: imports `env.ain_host_write/exit/alloc` and exports `ain_entry`. `@تصدير` on a function exports it by name with external-ABI types (≤ 4 bytes become `ص٣٢`, the rest `ص٦٤`/`ع٣٢`/`ع٦٤`); an aggregate parameter or return is refused by name, and a module without `ابدأ` is a library (an error on WASI). `@على(واسي)` matches the system.

**`واسم٦٤` (memory64, D-24).** The `واسم٦٤` (`wasm64`) row is a flag on the same backend, not another machine: the `واسم٣٢` machine with `عرض_المؤشر = ٨`. The module's memory is a memory64 one, so every address in it is `i64` — the operand of every load and store, the operands of `memory.copy`/`memory.fill`/`memory.grow`, the shadow stack, and the data segment offset — and the memory can exceed 4 GiB; `مقاس`/`فرق` are 64-bit, a string or slice is 16 bytes, and all layout uses width 8. The table index of an indirect call and conditions stay `i32` on both rows. The row is **freestanding only** (WASI preview 1 has 32-bit addresses and no 64-bit variant): the module imports `env.ain_host_write(fd: i32, pointer: i64, length: i32)`, `env.ain_host_exit(code: i32)` and `env.ain_host_alloc(bytes: i64) → i64`, and exports `memory` and `ain_entry` — pointers and `uintptr_t` cross the boundary as `i64` (`BigInt` in JavaScript). In `@تصدير`, values of ≤ 4 bytes are `ص٣٢`; pointers, `مقاس` and `ط٦٤` are `ص٦٤`; an aggregate passes as its offset in linear memory (`ص٦٤`; an aggregate return takes a leading buffer offset and returns it). `هدف.الآلة` on this row is still `واسم٣٢` and `@على(واسم٣٢)` matches it — the variants of `آلة` did not change, so an exhaustive `شوف` written earlier stays exhaustive — and what tells the rows apart is `هدف.عرض_المؤشر` (8) and `هدف.أكبر_ذرّية` (8). In a `.هدف` file the row is `الآلة = واسم٣٢`, `النظام = من_غير_نظام`, `الخلفية = أصلية`, `الصيغة = واسم`, `عرض_المؤشر = 8`. **Refused by name:** `النظام = واسي` with width 8 ("WASI preview 1 has 32-bit addresses and no 64-bit variant"); `--بالسي`, `--خام` and `--صيغة عويس` on the row (the C route stops at wasm32); `عرض_المؤشر = 8` on any other 32-bit machine; and threads, `@محلي_للخيط`, `@تجميع` and `شغّل`, as on any freestanding wasm module.

**Native Linux imports (M15).** `بره "libc.so.6" { … }` on `لينكس-arm64`/`لينكس-x64` produces an ELF image with a dynamic loader (`PT_INTERP`, one loader-filled slot per symbol), the library name written into `DT_NEEDED` as given; a program with no reached `بره` stays static. On `لينكس-x64` every call — عين to عين, عين to C, and through function pointers — uses the SysV x86-64 convention, and on `لينكس-arm64` AAPCS64 (varargs follow the fixed rules). `--مكتبة_مشتركة` emits a `.so` whose entries are the `@تصدير` functions and needs no `ابدأ`; `--كائن` emits a `.o` of the same shape; `--ترويسة file.h` writes a C header for the exports. `@محلي_للخيط` in a `.so`/`.o` is refused by name. `عين اربط file.i [--ماكروهات dM] [--من part] [--بادئة P] [--مكتبة_سي libx.so]` turns `cc -E` output into عين declarations; whatever has no counterpart is reported by name.

**Native 32-bit and boards (M16).** The rows `ريسك٣٢` (RV32IM), `أرم٣٢` (Thumb-2, Cortex-M3/M4) and `أرم٣٢-م٠` (ARMv6-M), no OS, native backend: the compiler writes an ELF32 image with no C compiler and no linker, default output `.elf`; `--ناتج X.uf2` wraps the same flash bytes in UF2 blocks (family id from `عيلة_uf2` in the descriptor) and `--ناتج X.hex` in Intel HEX. Without `--لوحة` the image is for QEMU (`virt` from 0x80000000, `mps2-an385` from 0) and output and exit go through semihosting. With `--لوحة X` and no `--بالسي` the image comes from the descriptor: the vector table (Arm) or `_start` and an M-mode trap routine (RV32); code and constants in flash; the stack at the start of RAM, then the writable data (addressed in RAM, loaded in flash, copied by the boot code), then the `كومة` arena; the `جهاز_الخرج` driver; exit by the `عند_الفخ`/`فيه_منقّح` rules — what the C route generates. An `@نداء(مقاطعة)` handler is an ordinary function under the calling convention (the prologue also saves what the selector uses beyond it); `فيه_مقاطعات` is true on a board, the `نظام.معدن` interrupt primitives are real (PRIMASK or mstatus.MIE), and atomics run between a mask and a restore. Floating point on these rows is in software (`عشري_برمجي`). Refused by name: threads, 64-bit atomics, saturating arithmetic, `@تجميع`, and `بره` other than the `نظام.معدن` hooks. `@محلي_للخيط` on `ريسك٣٢`: the thread-locals sit together in RAM with their initial values, `_start` points `tp` at them, and every access is `tp + offset` (one block for the image's one thread; code that wants a block for another hart copies it and moves `tp`). On RV32E (`tp` is a back-end scratch register), Cortex-M (no thread-pointer register) and `--كائن` it is refused by name.

**`ريسك٦٤` boards (ق-١٠, 2026-10-12).** The native `ريسك٦٤` row accepts a board descriptor with the same keys (`الآلة = ريسك٦٤`, CPU parent `rv64im.هدف`), without `--بالسي`: the image is an ELF64 with two segments — flash holds `_start`, an M-mode trap routine, code and constants, followed by the bytes of the writable data; RAM holds the stack at its start, then the writable data (`p_paddr ≠ p_vaddr`, copied by the entry before `لوحة.جهّز()` and `ابدأ`), then the `كومة` arena. `_start` parks every hart other than 0 when `الأنوية` is not 1 (`mhartid`, `wfi`), loads the zero-extended stack top and points `mtvec` at the trap routine. The trap routine saves the whole `معدن.إطار_مقاطعة_ريسك` (272 bytes, 8-byte slots) with its address in `a0`, and dispatches on `mcause`: `MachineTimer` (which is «نبض», re-armed from the CLINT at `0x0200_0000` after its handler), `MachineSoftware` and `MachineExternal`; exceptions and interrupts with no handler go to the default handler («مقاطعة مالهاش معالج», exit 3). So a `@متجه` handler on a ريسك٦٤ board is an ordinary function that may take the frame, and its changes are restored by `mret`; a handler without `@متجه` keeps its own save/`mret` routine as on the row without a board. `جهاز_الخرج` is `ns16550 <address>` (ريسك٦٤ only), `sifive_uart <address>` or `semihosting`; before a semihosting exit the UART drains its queue. Atomics run between a mask and a restore as on the 32-bit boards. Whatever the descriptor asks for that the row cannot honour is **refused by name when the descriptor is read**: `--بالسي`, any other output device, a `المعالج` that is not `rv64…` or lacks M, `اصطلاح_العشري` other than `لين`, non-zero `متجهات` (chip interrupts come from the PLIC and the `MachineExternal` handler dispatches them), `عند_الفخ = إعادة`, `عيلة_uf2`, a `نبض` other than `MachineTimer`, a name in `مقاطعات_النواة` outside the three, and flash or RAM above 4 GiB, overlapping, or more than 2 GiB apart (code reaches data with `auipc`). With a board, `--كائن`, `--صيغة عويس`, `--أساس_الصورة` and `--ناتج X.uf2`/`X.hex` are refused, and so is an image that does not fit flash or RAM. Two boards ship: `virt_rv64` (QEMU `virt`: NS16550, one hart, «flash» is the start of RAM where `-kernel` boots) and `sifive_u` (QEMU `sifive_u,msel=1`: flash at `0x2000_0000`, RAM at `0x8000_0000`, the SiFive UART, two harts).

`هات هدف` brings in the library module holding the closed unions (`آلة`, `نظام_تشغيل`, `خلفية`, `طرف`) and value-less `@مدمج` constants: `الآلة`, `النظام`, `الخلفية`, `الطرف`, the **positive** capabilities `فيه_نظام فيه_ملفات فيه_جهاز_خرج فيه_استيراد فيه_تجميع فيه_مقاطعات فيه_عشري…`, and `عرض_المؤشر = @حجم(مقاس)`. The compiler fills each value **by name**; when library and compiler disagree (a missing variant, a wrong type, an unknown name) the build fails **at the declaration**. Ask for the capability, not the name, unless the name is what you mean.

### 23.2 Target branches

An `لو`/`والا لو`/`والا` or `شوف` whose condition or scrutinee **folds to a constant derived from a target constant** is a target branch. Both arms are checked under the current descriptor like any code (a type error in the Linux arm is an error in a Windows build); only the selected arm is built. A condition mixing a target constant with a run-time value is an ordinary `لو`. `لو` and `شوف` fold as constant expressions: `ثابت ن: ص٦٤ = شوف هدف.الآلة { هدف.آلة.أرم٦٤ يبقى ٦٤ ؛ _ يبقى ١ }`.

Inside the unselected arm: `@تجميع` text is not assembled and its operands are not judged by the register count or register width of the machine being built (it is written for another machine), refusals by target are silent, and a function first specialized from there is **tentative** — if no selected code reaches it its body is not built, and `بره` functions only it reaches stay out of the import directory.

### 23.3 Refusal by name

A target refusal is any diagnostic meaning "this makes no sense on this target": `بره` without `فيه_استيراد`, `اطبع` without `فيه_جهاز_خرج`, `@تجميع` without `فيه_تجميع`, `@نداء(مقاطعة)` without `فيه_مقاطعات`, `@قسم`/`@تصدير` on the C backend, using a surface element with no alternative, calling a function with no body on the target, and `@مش_مدعوم("…")`. It has one shape (`not-on-target`): "`X` is not available on this target (name): reason", with a note carrying the fix.

**The one rule:** a refusal is **an error when selected code reaches it**. Inside an unselected arm or body it is silent; in code nothing reaches (the diagnostics pass) it is never an error: `عين افحص` prints **one summary line** (`unsupported-unreached`) for dead code in the package and in library modules that are not alternatives, and an unselected alternative stays silent. Type errors are unaffected: errors everywhere.

`@مش_مدعوم("…")` is a built-in of type `أبدا` in expression or statement position; in selected code it refuses with the enclosing function's name and the text as reason, and a "called from here" note at the first reached use.

### 23.4 Surfaces and alternatives

A module with at least one `@على(…) هات path` line is a **surface**; the named module is an **alternative** (an ordinary module). The line is a binding, not a use: it brings no name into the surface's scope. In a surface, a body-less `عام دالة` and a value-less `عام ثابت` are **surface elements**; anything with a body is shared as usual.

- **Selection.** The descriptor matches a line when every argument equals its field (`@على(لينكس، أرم٦٤)`); at most one line may match (two is an error), `_` matches only when nothing else does, and zero lines is allowed — the surface is then "not available on this target". Arguments are the **compiler's vocabulary**; an unknown name is an error, and two names from one union are an error.
- **Matching in every build.** Every alternative — selected or not, on any host — must provide every surface element with the same name, kind and **exactly** the same type (parameters, return, `@نداء`, `@مش_بترجع`). A missing element is an error at the `@على` line, a different one an error at the alternative; extra elements are allowed. A surface element may be a **generic function** (2026-10-13): the alternative must be generic with the same number of type parameters, which correspond **by position** (their names may differ), each with the same bounds in the same order, and the signature must then match exactly.
- **Resolution.** Clients `هات` the surface and are checked against its declarations; calls, constants and taking a function's address resolve to the selected alternative's element of the same name. With no alternative the declaration is fine and a reached use is refused by name, with a note "the surface is implemented on: …".
- **Prelude.** A public element of an unselected alternative whose name is a prelude name does not enter the universe scope.

The library itself works this way: `نظام.مضيف` (`@على(ويندوز) هات نظام.ويندوز`, `@على(لينكس) هات نظام.لينكس`) and `نظام.نواة_لينكس` (by machine).

### 23.5 Per-target bodies

Function definitions with the same name in the same module, **each** carrying `@على(…)`, are bodies of one definition; a definition without `@على` beside them is "defined twice". At most one body matches (`_` when no other does); all bodies have exactly the same signature, `@نداء` and `@مش_بترجع`, while placement (`@قسم`, `@محاذاة`, `@تصدير @اسم`, `@بدون_مقدمة`) may differ. Only the selected body is built; the others are checked like an unselected arm. A reached call with no body on the target is refused by name, with a note "bodies are written for: …". Use bodies for what a target branch cannot express (placement that differs, a handler whose whole shape differs); otherwise a target branch inside one body. A naked function's body may be one target branch whose every arm is one `@تجميع` or one `@مش_مدعوم`.

### 23.6 What is checked where, and `--كل_الأهداف`

| Code | Single-target build | `--كل_الأهداف` |
|---|---|---|
| Ordinary code, selected arm, alternative or body | checked under the descriptor; `@تجميع` assembled for its machine; refusals active when reached; built | the same under every descriptor |
| Unselected arm, alternative or body | names and types under the current descriptor; `@تجميع` not assembled; refusals silent; not built | selected under its own descriptor and fully checked there |
| Dead code | type errors are errors; refusals are one summary line in `افحص` | the same under every descriptor |

**The explicit limit:** checking a body under another descriptor catches names and types, not width rules — a literal that fits `مقاس` at 64 bits but not at 32 is caught when the body is checked under its own descriptor. Generic functions are checked when specialized.

`عين افحص file --كل_الأهداف` checks once per descriptor in the `أهداف = "…"` of `عين.حزمة` (or every built-in row); each pass starts from scratch, diagnostics sit under `[name]` with a "surfaces not available here" line, a summary follows, and the exit status is non-zero when any pass failed. `عين ابني … --كل_الأهداف` checks everything and then builds the requested target.

**The C backend is a fourth target that does not assemble:** `فيه_تجميع` is false on it, the attributes C has no shape for (`@نداء(مقاطعة)`, `@قسم`, `@تصدير`) are refused by name, and the emitted file carries stubs for its descriptor's machine only, under `#error` for any other.

## 24. Contracts (ق-١٢)

Owais's request: a verified kernel has to start from the language. Contracts are attributes on functions, types and loops, so
there are no new keywords (still 41), and stage 0 refuses them like any other stage-1 feature.

### 24.1 The attributes

| Attribute | Where | Checked when |
|---|---|---|
| `@يتطلب(cond[، message])` | a function with an ordinary body | on entry, before the body |
| `@يضمن(cond[، message])` | a function with an ordinary body | at **every** return, with `النتيجة` (the returned value) and `قديم(expr)` (the value on entry, after the preconditions) |
| `@ثابت_النوع(cond[، message])` | a struct (`نوع`) | on every **struct literal** of the type (`ن { … }`), after every `&ده` method in `طبّق على` the type and in `طبّق صفة على` the type, and after every associated function that returns the type |
| `@ثابت_اللفة(cond)` | before `طول ما`/`لحد ما`/`لكل`/`لف` (a statement) | before the loop and at the top of every iteration |

The condition is a full `منطقي` expression (not just a name or a literal like other attributes); the message is an optional
`نص`. Functions with no body, bare ones (`@بدون_مقدمة`), `@نداء(…)`, `@على(…)` and `@مدمج` take no contracts (`bad-contract`).
`@يضمن` on a `@مش_بترجع` function is meaningless. Contracts on a function inside `طبّق صفة على …` work like on any
other function.

### 24.2 Purity

A contract is checked and may be removed, so if it changed anything the program would behave differently without it. A
contract expression therefore only calls `@صافي` functions, does not print, write a global or go `على مسؤوليتي`
(`impure-contract`). A `@صافي` function follows the same rules in its body and takes no `&ده` and no `&ت` parameter (only
`ده`, `&ثابت ده` and `&ثابت ت`). Its locals change freely.

### 24.3 Execution

Contracts are lowered to ordinary code before collection, so checking, borrowing and every backend see plain functions:

* A function with a contract becomes a **wrapper**: its old body moves to `<name>#جسم` (same parameters, generics and return;
  `#` is not an identifier character, so it cannot collide), and the wrapper is `{ اتأكد(يتطلب) … ؛ خلي $قديم# = … ؛ خلي
  النتيجة = <name>#جسم(…) ؛ اتأكد(يضمن) … ؛ النتيجة }`. Every `رجّع` in the body passes through the postconditions.
* Inside `طبّق صفة على …` the shape is the same: `<name>#جسم` becomes an extra member of the impl (not of the trait),
  registered as a method of the type, and the wrapper is what the trait table holds — so the contract is checked from a
  direct call, from a generic function and through `&أي صفة` alike. For a trait with arguments (`جاي_من[غ]`, which may
  have several impls on one type) the name is `<name>#<number>#جسم`.
* A broken contract stops exactly like `اتأكد` (exit code 3) with its message, or «@يتطلب» على «name» اتكسر, at the contract.
* `--عقود شيل` writes the condition as `صح أو <cond>`: the contract is still type- and purity-checked and has no code. The
  default is `--عقود فحص`.

A by-value parameter of a non-copy type moves into the inner function, so `@يضمن` cannot read it afterwards (an ordinary move
error).

**`@ثابت_النوع`.** Every invariant gets a generated `@صافي` function on the type, `ثابت#ك(&ثابت ده): منطقي`, whose body is
the condition — it is written once and every check is a call to it (the optimizer always inlines it, like a wrapper):

* A `&ده` method in `طبّق على` the type or `طبّق صفة على` the type (in the type's module) gets `@يضمن(ده.ثابت#ك())`, and
  an associated function that returns the type gets `@يضمن(النتيجة.ثابت#ك())`.
* A **struct literal** `ن { … }` (also `ده { … }`, through an alias, from another module, of a generic struct) becomes
  `ن { … }.افحص#()`, where `افحص#(ده): ده` checks every invariant of the type and returns the value. That holds
  anywhere: an argument, a field of another literal, an array element, inside a contract — and inside the type's own
  functions too (an intermediate state is built by writing the fields of `ده`, not by a literal). A literal that is
  **directly the result of an associated function returning the type** (the tail of its body or the value of a `رجّع`)
  is not wrapped: the function's postcondition checks that very value after the return, so the message stays
  «… اتكسر بعد «function»». Otherwise the message is ««@ثابت_النوع» لـ«ن» اتكسر في قيمة مكتوبة» (or the invariant's own).
* A literal in a **constant expression** (`ثابت`, a global, a local constant, a default value) has no run time: the
  condition is folded on it at compile time (`ده.field` is the element of the value). Folded to false, it is the compile
  error `broken-invariant`; if it does not fold (it calls a function) the value passes unchecked.
* With `--عقود شيل` no function is generated and no literal is wrapped (the condition is copied as `صح أو <cond>` into
  the postconditions like any contract).

A `@صافي` function may carry contracts as well (its wrapper and its body are both pure), so another contract can call it.

### 24.4 Proof by the optimizer

At -O1 the wrapper is inlined at every caller whatever its size, so a precondition is checked **at the call site** and the
caller's facts (a loop test, an `لو`, an earlier trap, ranges) remove it, and a postcondition becomes a fact after the call.
The simplifier folds a `افرع` whose condition the facts prove, with the same proof as a trap.

`--تقرير_العقود` (with -O1) reports for every emitted contract "proved" (its trap existed before optimization and nothing
checks it after) or "still checked in n places". `--عقود_لازم_تتثبت` fails the build if any contract is still checked — for
the trusted base.

**This is the optimizer's proof, not a separate prover.** "Proved" means the optimizer removed the trap, and it is only as
sound as the optimizer; that is why the oracle runs every contract program at both -O0 and -O1 and compares. The report
covers the backends that consume the low IR (arm64 and x64); a function that falls back to the old path makes every wrapper
count as reachable.

### 24.5 The prover (`--أثبت_العقود`)

`--أثبت_العقود` proves contracts for real: it generates verification conditions and decides them with a solver written
in عين (no external solver at compile time). Every contract gets one verdict:

* **«اتثبت» (proved)**: no execution breaks it.
* **«اتكسر» (refuted)**, with a counterexample: values for the inputs of one function (`في «ف»: س = 5، ص = 0`, or
  "من غير مدخلات") with which the contract stops the program.
* **«مش معروف» (unknown)**, with the reason (an unconfirmed model of non-linear arithmetic, the result of a call, memory after a call to a named function
  and why it may write anywhere, a loop
  invariant that is not inductive, a solver limit, …). Unknown is never reported as proved.

The report is one line per contract location (like §24.4), and it changes nothing in the generated code: with or without
the flag the image is the same byte for byte.

**Where the conditions come from.** The prover builds its own copy of the **low IR** of every function (before
optimization: only copy propagation and slot promotion run, so no proof leans on the optimizer's facts) and executes it
symbolically, block by block in reverse post-order. That level is the one that runs: every trap is explicit (overflow in
the checked operations, bounds, division, casts), every comparison knows its signedness, patterns, optionals, `لكل` and
generics are already lowered, and a contract check is a branch to a stop block (or a `فخ_لو` on freestanding targets)
whose source is the contract. It is SSA, so the state of a loop is exactly the `فاي`s of its head.

* **Integers are exact.** A value is a mathematical integer with a view (signed or unsigned) at the width of its class.
  A checked operation (`+ - *` outside `@بدون_فحص`) continues only when the result is in range — execution would have
  trapped otherwise — so after it the prover may assume the range. Wrapping (`+%`, `@بدون_فحص`), truncation and
  extension use an auxiliary integer: `r = s − 2^w·k`. Division, remainder and shifts by a constant are exact
  (truncation towards zero, the sign of the remainder, floor for the arithmetic shift); a mask with any constant is a
  sum of remainders by powers of two (one per run of ones), and `|` and `^` with a constant follow from it. Floats,
  the high half of a product and bit counting are unknown values in their range.
* **Non-linear terms are defined variables.** A product of two unknowns `p = x × y` is an auxiliary variable whose
  value is exactly the mathematical product (wrapping and the overflow trap come after it, as for a product by a
  constant); the linear solver sees it through **lemmas** that follow from the definition: zero (`p = 0 ⇔ x = 0 or
  y = 0`), McCormick inequalities per sign quadrant (which give the sign rules and monotonicity), and McCormick
  inequalities over the range that the **path condition** at the operation gives (`x ≤ 1000` from a `@يتطلب`, say) —
  and when one side has at most 8 values there, the product is linear case by case. A lemma whose coefficient exceeds
  2^33 is not stated (it overflows the exact arithmetic). A product by a linear term over inputs is expanded
  (`(a + 1)(b + 1) = ab + a + b + 1`). Division and remainder by an unknown: a defined quotient and a remainder
  `r = n − q·d` with the axioms of division (`|r| < |d|`, the remainder has the sign of the dividend, `|q| ≤ |n|`)
  under `d ≠ 0`; the same dividend and divisor give the same quotient. A shift by an unknown amount is split by
  cases when the path condition leaves at most 8 amounts, and is otherwise a product or a floor division by `2^s`.
  `&`, `|`, `^` of two unknowns are **abstraction** variables with lemmas (`and ≤ x`, `or ≥ x`,
  `|x − y| ≤ xor ≤ x + y`): they prove, they never refute. While a loop invariant is being guessed, "the product did
  not overflow" does not enter the invariant.
* **Memory** is a chain of immutable states (store, copy, zero, merge, unknown). A load walks back through them; a call
  that is not inlined makes memory unknown **only where the callee can write**: every function with a low IR has an
  **effect** computed once — named symbols (globals), the objects its pointer parameters point into, or "anywhere" —
  from its own instructions and the effects of its callees, to a fixed point (recursion included). An address is
  rooted at a slot of the function itself (a write nobody outside sees), a symbol, or a pointer parameter, through
  copies, additions and subtractions; any other address (a load, a `phi`, an integer turned into a pointer), an
  external or indirect call, a runtime helper, `@تجميع` and intrinsics are "anywhere"; blocks that end in a trap do
  not count. A load passes the call when its base is certainly apart from the effect: a slot from any symbol, a
  symbol from another symbol, an input (which may be any symbol) when the effect names no symbol. When the effect
  is "anywhere", the local slots whose address had not escaped before the call survive (the escape points are
  computed per slot and per block). Loads from the memory a function was entered with are inputs. The assumption is
  the same throughout: an address computed from a base stays inside that base's object.
* **Calls are modular.** A call to a function with contracts inlines its wrapper and leaves its body unknown: the
  preconditions are goals at the call site, the postconditions are assumed after it — sound because the wrapper checks
  them at run time before returning. A function **without a contract** that is small (150 instructions with everything
  it calls) and has no loops is **inlined** symbolically at the call (to depth 4, 200 inlinings per unit): its result
  and effect are exact, and its own goals are decided in its own unit, not here. Otherwise its result is unknown and
  memory follows its effect; a `@صافي` function that was not inlined is uninterpreted (same arguments and same
  memory, same result). The body of a contract wrapper is never inlined at a caller (the contract is what the caller
  sees), but memory after it follows its effect. When the function being proved has a
  `@يضمن`, its body is inlined whole, so the postconditions are goals with the preconditions assumed.
* **`@بيكتب(…)`: the written effect.** On a function with a body it states what the function may write: globals by
  name, `*param` (the object a pointer or reference parameter points into), `*ده`, or `@بيكتب()` for none of those.
  The checker validates the shape of the list in every build (names resolve in the parameters' scope:
  `bad-contract`); the prover (`--أثبت_العقود`) checks it against the computed effect:
  * **checked** («اتفحص»): everything the body can write (computed as above; callees by their effect — the declared
    one when declared) is in the list. A write outside it is a **compile error** that names it, and the build stops.
  * **trusted without a check** («متصدّق من غير فحص»): the computed effect is "anywhere" for a reason inside the
    function that its author signed — its body has `@تجميع`, or it writes through an address with no root and
    contains `على مسؤوليتي` (a raw pointer is only dereferenced there; the low IR does not say which statement a
    write came from, so the signature covers all such writes of that body). The known part of its effect (symbols,
    parameters) must still be in the list. Every trusted declaration is **listed in the report by name** with its
    reason: this is the trusted base, and a declaration that lies there yields a wrong proof — which is what the
    programmer signed for.
  * **rejected**: "anywhere" without a signature — an indirect or external call, a runtime helper (printing), an
    intrinsic, a write through an unrooted address in a function with no `على مسؤوليتي`, or a call to a function
    whose effect is "anywhere" and which is not itself declared (the declaration belongs where the write is, not at
    its callers). There is no `@بيكتب` on `بره` declarations.
  Callers use the list as the function's effect (a trusted function is not inlined: its body holds what cannot be
  modelled), so facts about everything else survive the call. The list can only name what the function can see: a
  private global of another module cannot be named, so the declaration goes on the **leaf** that holds the assembly
  or the raw write, and the effect of the functions above it is computed. `@بيكتب()` on a function that writes
  memory which is neither a global nor a parameter's object (a free RAM page, say) means "nothing that has a name".
* **`@صافي` and what it reads.** The result of a pure function that was not inlined depends on its arguments and on
  what it **reads** from memory only (computed like the effect: named symbols or "anywhere"), so two calls with the
  same arguments separated by writes outside that set (a local slot, another symbol, a call whose effect is apart)
  have the same result. Division and remainder of the same dividend by the same constant share one quotient.
* **A precondition is proved** when it is proved at every call site. It stays unknown if the function is exported or
  the entry point, if its address is taken (by an instruction, in a constant such as a table of functions, or in a
  trait table — a call through `&أي صفة` is not seen), or if some reachable function could not be built in the low IR
  (it might call it). `@يتطلب` in a `طبّق صفة` follows the same rule: proved when all its calls are direct (on the
  type itself or from an instance of a generic function) and proved.
* **Loops are cut at their head.** The `فاي`s become unknown values (and memory too, if the loop writes). The
  `@ثابت_اللفة` is evaluated on that state and assumed, and it must hold on entry and on every edge back to the head.
  That is stronger than the run-time check, which runs at the top of an iteration only — the prover also needs the
  invariant when the loop exits, because the code after the loop is proved with it. A proof that uses an invariant which
  is not itself proved is reported unknown ("بيعتمد على «@ثابت_اللفة» ما اتثبتش"). A loop without an invariant is cut
  with "true": goals that do not depend on it are still proved.
* **`@ثابت_النوع` is assumed on entry.** A unit that is one of the functions of a type with an invariant (in
  `طبّق [صفة] على` the type, in its module, with a receiver: `&ده`, `&ثابت ده` or `ده`) starts with the invariant assumed
  on the receiver — if the type is **sealed**. The assumption is sound because every value of the type satisfies the
  invariant, except the receiver inside a `&ده` function of the type that is still running: a struct literal is
  checked and `&ده` functions check on return (§24.3), and a type is sealed when there is no third way:
  * its fields are written by **assignment** to `ده.<field>…` inside a `&ده` function of the type only — not from
    outside its functions, not on another value of the type, and not through a mutable reference to a field
    (`&ده.field`, a slice of it, a `&ده` method on the field, `لكل &`): the reference leaves the function;
  * a `&ده` function does not pass `ده` whole and does not copy it (it only calls the type's functions on it);
  * the condition reads **the value itself only**: fields stored inside it (and elements of arrays inside it, and
    `.طول`), constants, and arithmetic, comparisons and logic over integers, booleans and characters — no call, no
    dereference of a reference or a slice, no global, no float;
  * no value of the type that the checker can see comes without a check: `@مش_مهيأ`, a global without a written value,
    a zeroed field, a constant whose condition did not fold;
  * and the prover proved that the invariant **holds at every call** inside every `&ده` function of the type. A call
    may let another function reach the value while its fields are half-written — it calls a function of the type on
    it, or reaches it through the global it is stored in. That goal is decided with the assumption itself in force
    (induction on the first entry with a broken invariant) and is dumped with the conditions (`; الهدف: قفل`). One
    goal not proved (or proved under a loop invariant) and the type is not sealed.

  The report has one line per type with an invariant: «مفروض عند دخول دواله» (assumed), or «مش مفروض عند دخول دواله
  (reason, and where)». The functions of a type that is not assumed are analysed without the assumption, so a
  postcondition that leans on the invariant is refuted with a broken value — rightly: the value can arrive like that.

**Counterexamples.** "Refuted" is reported only when the goal's formula contains no abstraction — every variable is an
input or an auxiliary determined by the inputs. Otherwise a model is only a possible counterexample and the verdict is
unknown. A model may satisfy the lemmas of a defined variable (a product, a quotient) without satisfying its
definition, so every model is **checked** against the definitions in exact arithmetic; when it fails, one side of
each product is pinned to its value (the product becomes linear) and the goal is solved again, twice at most — then
the verdict is unknown. A failure to preserve a loop invariant is always unknown (the run-time check may never see it).

**The solver** decides quantifier-free linear integer arithmetic with booleans: CDCL (two watched literals, 1UIP
learning, a VSIDS heap, phase saving, restarts) over atoms `Σ aᵢxᵢ ≤ k`, with a general simplex over bounds in exact
256-bit rationals (an overflow gives unknown), and branch-and-bound on demand for integrality. An atom is divided by the
gcd of its coefficients and rounded, so `4096·(q₁ − q₂)` between 1 and 4095 is refuted without branching. Every limit
(conflicts, splits, pivots) gives unknown, and a model is evaluated against the formula before it is believed.

**Tools.** `--اطبع_شروط_smt <dir>` writes every condition as an SMT-LIB2 file with our verdict and model in comments.
A condition with a defined variable is written as `QF_NIA` with **the definition itself** (`(* x y)`, `div`) and
without its range and lemmas, so the reviewer judges them; and every defined variable of a unit gets a file
("الهدف: لمّة") stating that its range and lemmas follow from its definition (it must be `unsat`).
`عين حلّ ملف.smt2` runs the solver alone on an SMT-LIB2 (`QF_LIA`) file. With `--أثبت_العقود`, `--عقود_لازم_تتثبت`
accepts a contract proved by the prover **or** by the optimizer (§24.4) and works without -O1 (the prover alone). The
flag works with `ابني`, `افحص`, `شغّل` and `اختبر`: with the last two the report is printed before the program's output,
and with `--عقود_لازم_تتثبت` the program does not run if a contract is not proved. A build with the flag does not read
the build cache (a cached image used to skip the prover).

**The judge** (`test_contract_prover`) trusts neither the solver nor the generator: z3 re-decides every dumped
condition (our "proved" must be z3 "unsat", our models must satisfy the formula), every refutation is replayed by
running the program with its counterexample (it must stop at that contract), random formulas are compared with z3, and
random functions over 8-bit inputs are run on their whole input domain (a proved contract must never stop them).
Random types with their invariants and methods are run over all their small values, with, at random, every way of
breaking the invariant behind a method's back (a write from outside, a call while the fields are half-written —
direct or through a global — a reference to a field, a copy of `ده`): the same rule. Each sealing rule was removed
on its own and the judge caught the prover calling a contract proved that stops the program.

### 24.6 Explicit limits

* `@ثابت_النوع` is checked at a struct literal and after the type's mutating functions, not at every write: writing a
  field from outside the type's functions (a visible field, another function of the same module, or a `طبّق صفة على`
  the type written in a module other than the type's) is not checked. A value that does not come from a literal (zeroed
  memory, `@مش_مهيأ`, a union, a raw pointer, `بره`) and a constant whose condition does not fold are not checked either.
  A type for which the checker sees any of these is «مش مفروض» for the prover (§24.5); what happens inside
  `على مسؤوليتي` (a raw pointer, `@فسّر`, a union) is its author's responsibility.
* The assumption is on the **receiver** only: not on another parameter of the type, nor on the result of a call. A
  type whose functions borrow a field mutably (`ده.قايمة.ضيف(…)`) or pass `ده` to a function is not sealed. After a
  call to a `&ثابت ده` function the fields of the value are unknown at the caller (unless its computed effect does not touch them, §24.5).
* `@ثابت_اللفة` only precedes a loop **statement**; a loop whose value goes into `خلي` takes no attributes.
* The simplifier's ranges are non-negative only and a fact is a single comparison, so conditions like `٠ - س ≥ ٠` stay
  checked (the prover proves them).
* The prover does not model floats, globals at entry, or volatile reads. Non-linear arithmetic is lemmas, not a
  decision procedure: an inequality that needs more than the product lemmas (`a² + b² ≥ 2ab`), a range that the path
  condition does not state as bounds on the variable alone (`a ≤ b` is not a bound), or numbers that overflow the
  exact arithmetic stay unknown. A function's effect is "anywhere" when it writes through a pointer loaded from
  memory or made from an integer, contains `@تجميع` or an intrinsic, or calls something external, indirect or a
  runtime helper (printing) — unless it carries a trusted `@بيكتب` (§24.5). `@تجميع` itself is not analysed. A loop needs an inductive
  `@ثابت_اللفة` for goals that depend on it.
