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

### 1.3 Bindings and mutability

- `خلي` bindings are immutable; their fields cannot be assigned and no `&ت` (mutable reference) can be taken to them.
- `حط` bindings are mutable. `حط س: ت` without an initializer is legal; a definite-assignment flow check rejects any read before a write on every path.
- `ثابت` declares a compile-time constant (integers, floats, bools, chars, strings, `@حجم`, `@محاذاة`, `@إزاحة`, arithmetic on those, struct/array literals of constants). Constants have no address unless the compiler needs one.
- Parameters are immutable copies; `حط ن: ت` makes a mutable copy. Receivers: `ده` (immutable), `&ده` (mutable reference), `حط ده` (mutable copy; in year two, a consuming move).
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

### 2.1 Traps

Every trap in the language — overflow, division, shifts, bounds, null, `أكيد`, `اتأكد`, a non-exhaustive `شوف` reached through a guard, and `@فخ()` — is lowered to a call into one compiler-emitted routine (`@اسم("__ain_trap")`, ~40 instructions, emitted once per program) with the index of a message-table entry. The routine writes `ملف.عين:سطر:عمود: السبب` and a newline to the standard error handle with `WriteFile` (e.g. `أهلا.عين:12:9: الفهرس 7 بره المدى 0..5`), then, only if `IsDebuggerPresent()` says a debugger is attached, executes `brk #0xA1A` so the debugger stops at the faulting site (the immediate is outside the `0xF000`–`0xF0FF` range Windows reserves for `__debugbreak` and `__fastfail`), and finally calls `ExitProcess(3)`. The exit code of every trap is **3**. On x64 the debugger stop is `int3`. In a freestanding build the routine calls the panic hook installed with `نظام.عند_الوقف` and, if none is installed, spins on `brk`/`wfi`. `وقّف(رسالة)` is the same routine with a caller-supplied message. Nothing is unwound and no `بعدين` runs (§20).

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
- `==` on structs requires `متساوي` (`@اشتق(متساوي)`); in عين-٠ `==` is defined only for primitives (`حرف` included), pointers, `نص` (byte equality), payload-less unions, and `مفيش` against any optional (§4). Padding bytes are never compared: `@اشتق(متساوي)` compares field by field.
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

`شوف` must be exhaustive; the compiler lists the missing variants (`ناقصك: مثلث، نقطة`). Arms are tried in order; guards (`لو`) do not count toward exhaustiveness. Lowering: a compare chain on the tag (a jump table when ≥ 4 arms from stage 1), then field loads.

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

- A trait has required and default methods, associated types (`نوع عنصر`) and associated constants. `ده` in type position is the implementing type.
- `طبّق صفة على نوع { }` implements; `طبّق على نوع { }` adds inherent methods. Either side may be generic: `طبّق[ت: مطبوع] مطبوع على قايمة[ت] { }`.
- Orphan rule: at least one of the trait and the type must be declared in the current module.
- Operators map to traits (all trait and method names avoid keywords: the conversion trait is `جاي_من`, not `من`): `==` `≠` → `متساوي.يساوي`; `< > ≤ ≥` → `مقارن.قارن` returning `ترتيب`; `+ - * / %` → `جمع.اجمع`, `طرح.اطرح`, `ضرب.اضرب`, `قسمة.اقسم`, `باقي.باقي`; `س[ي]` → `فهرسة.عند`; `لكل` → `لفّاف`; interpolation → `مطبوع`; hashing → `هاش`.
- `@اشتق(مطبوع، متساوي، مقارن، نسخ، هاش)` on a struct or union generates the obvious implementations in the compiler (no macros).
- Static dispatch is the default: a generic bound `[ت: مطبوع]` is monomorphized. `&أي مطبوع` is an explicit fat pointer `{بيانات، جدول}` whose vtable is emitted once per (type, trait); no vptr inside objects, no RTTI.
- **Object safety.** A trait is object-safe when every *required* method is non-generic and takes a receiver. Generic *default* methods are allowed in an object-safe trait: they are not in the vtable, and a call through `&أي صفة` instantiates them once per call site over the object-safe methods (this is how `مخصص.احجز[ت]` is callable on `&أي مخصص`, Part 7 §6). A required generic method makes the trait not object-safe.
- **Vtable layout** (fixed, so kernels and FFI code can build one by hand): `{ حجم: مقاس، محاذاة: مقاس، نضّف: دالة(*فاضي)؟، … required methods in declaration order as دالة(*فاضي، …) }`; the `نضّف` slot is null unless the type implements `تنضيف` (year two).
- `أي صفة` **in a parameter** is sugar for an anonymous generic parameter bounded by that trait: `اطبع(س: أي مطبوع)` means `اطبع[ت: مطبوع](س: ت)` and is monomorphized (no fat pointer). In return position, `أي لفّاف` is an opaque static type (the caller cannot name it, the compiler knows its size; no heap). In عين-٠ `اطبع`/`اكتب`/`اطبع_خطأ` are compiler-known and take one `نص` (literal or interpolated).

## 8. Generics

- Monomorphization only: one native copy per instantiation, deduplicated by mangled name. No code is generated for an uninstantiated generic.
- **Mangling** (part of the byte-identical bootstrap contract, Part 6 §1): the symbol is `مسار.اسم$args` where `args` spells each type argument canonically — `*ت` → `p(ت)`, `*ثابت ت` → `pc(ت)`, `&ت` → `r(ت)`, `[]ت` → `s(ت)`, `[ن]ت` → `a(ن,ت)` with `ن` in ASCII decimal, `ت؟` → `o(ت)`, `(أ،ب)` → `t(أ,ب)`, `دالة(أ):ب` → `f(أ;ب)`, a generic instance → `مسار.اسم[أ,ب]`, primitives by their canonical Arabic name — and the whole UTF-8 string is hashed with FNV-1a 64 to `_ain_` + 16 lowercase hex digits for the object file. `@اسم` overrides.
- Bounds are traits: `دالة أكبر[ت: مقارن](أ: ت، ب: ت): ت`; multiple bounds with `+`. Errors are reported at the definition, not at 400 lines of expansion. In عين-٠ bounds do not exist; generic bodies are re-checked per instantiation and errors point at the instantiation site (C++-style, bootstrap only). In عين-٠ the operators `== ≠ < > ≤ ≥` and the intrinsic `@هاش` are legal on a value whose type is a type parameter and are resolved per instantiation to the primitive/`نص`/pointer operation, or rejected at the instantiation site — this is how `قاموس[م، ق]` and `قايمة.موجود` are written in عين-٠ without traits (Part 6 §2.4).
- Inference: from argument types by unifying the outermost structure (`قايمة[ت]` against `قايمة[ص٣٢]`); from the expected type from stage 1. Explicit instantiation is `أكبر[ص٦٤](أ، ب)` and `قايمة[نص].جديد(مخ)`.
- Zero-sized type arguments (`فاضي`, an empty struct) are allowed: `@حجم` is 0, allocators return the dangling pointer of §12 without touching the heap, and pointer arithmetic on them is a no-op.
- Instantiation is limited to a depth of 64 nested instantiations (`ف[قايمة[ت]]` inside `ف[ت]`); the diagnostic prints the chain.
- Whole-program compilation (§18): generic bodies are re-checked from the AST per instantiation in year one; there is no module interface format. No specialization, no higher-kinded types, no variadics.

## 9. Closures

- A closure literal is `دالة(س) = س * ٢` or `دالة(س: ص٣٢): ص٣٢ { … }`; parameter types are inferred from the call site or the assignment target when omitted.
- A closure that captures nothing has type `دالة(أ): ب` — a plain, C-compatible function pointer (this is the only closure form in عين-٠).
- A capturing closure has an anonymous struct type (its captures) plus a monomorphic call function. Captures are **by reference** by default and such a closure may not escape the frame: returning it, storing it in a struct or global, or passing it to a thread is a compile error (a syntactic check, the same rule as references, §9 of the memory model).
- `دالة(…) ياخد(س، ص) { … }` captures the listed variables **by value** (a copy, or a move for owning types in year two); a closure that takes everything it uses by value may escape. The environment lives inline in the closure value; a closure larger than two machine words that must escape to the heap is boxed only through an explicit allocator (`صندوق[ت].جديد(مخ، …)`).
- A closure passed to a generic parameter bounded by `دالة(أ): ب` is monomorphized and inlined — no indirect call. `&أي دالة(أ): ب` is the dynamic form (fat pointer).
- Closures never allocate.

## 10. Iteration

- `لكل ع في تعبير { }` over a range (`أ..ب`, `أ..=ب`), array or slice is lowered by the front end to an index loop even in عين-٠. `لكل ع، ي في س` also binds the index (value first, index second — the value is what you always want). `لكل &ع في س` binds a mutable reference to each element (`*ع = ٠`). `لكل _ في ٠..ن` repeats.
- *Decision (stage 0):* in عين-٠ `لكل ع في ق` where `ق` is a `قايمة[ت]` (or a `&قايمة[ت]`) is compiler-known sugar for `لكل ع في ق.شريحة()`, in all three shapes (`ع`, `ع، ي`, `&ع`), so the stage-1 compiler can loop over its own token and node lists without spelling the slice. It is checked *before* the `بعده` rule below.
- In عين-٠ `لكل` additionally accepts, structurally, any struct value that has a method `بعده(&ده): ت؟`: `لكل ع في تعبير { … }` desugars to `حط لف_ = تعبير؛ طول ما فيه ع = لف_.بعده() { … }`, and the `ع، ي` form adds a `مقاس` counter. That is how `نص.حروف()` (a `لفّاف_حروف`) and `نص.سطور()` (a `لفّاف_سطور`) are looped over by the stage-1 lexer without traits (Part 6 §2.10).
- From stage 1 any type implementing `لفّاف` works: `لكل ع في م { … }` desugars to `حط لف_ = م.لفّاف()؛ طول ما فيه ع = لف_.بعده() { … }`, which after monomorphization and inlining is the same index loop. Ranges, slices, `قايمة`, `قاموس` (yielding `(مفتاح، قيمة)`), `نص.حروف()`, `نص.سطور()` implement it; `حوّل`, `صفّي`, `راكم` (fold), `لمّ` (collect) are lazy library adapters, not language.
- `لف` is the only loop that produces a value: `خلي س = لف { … اخرج ٤٢ }`.
- Labels: `الخارجية: لكل … { لكل … { اخرج الخارجية } }`.

## 11. Pattern matching

`شوف` is an expression. Patterns: `_`, literals (integers, chars, strings, bools), ranges `أ..=ب` of integers or chars, bindings, variants with one or more levels of sub-patterns, `فيه(س)`/`مفيش`, `تمام(س)`/`مشكلة(غ)`, tuples, `|` alternatives, `لو` guards. Struct patterns `نقطة(س: ٠، ص)` and slice patterns are stage 1. Exhaustiveness is checked for unions, optionals, results, bools and ranges of integers; a wildcard arm satisfies it.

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
3. **References are non-null and frame-bound in the cheap cases.** `&ت` is created safely and dereferenced safely. The compiler rejects returning a reference to a local or to a by-value parameter, storing one into a global, and capturing one in a closure that escapes (a one-scope syntactic escape check). Storing a reference in a struct field is allowed and *unchecked* (documented as programmer responsibility until the year-two checker); the debug allocator's quarantine and `0xAA` poisoning surface most dangling bugs immediately.
4. **Slices carry length**; indexing and slicing are bounds-checked and trap. `[]ثابت ت`, `&ثابت ت`, `*ثابت ت` are enforced read-only.
5. **No implicit copies of owning types**: a struct with a `سيب` or `نضّف` method is flagged by a lint when copied silently (year two makes it a linear move).
6. **Uninitialized memory** exists only as `@مش_مهيأ` and fresh allocations (`حط س: ت` without an initializer is instead checked for definite assignment). Reading it in safe code is *not* undefined behaviour: the read yields an unspecified but stable value of the type ("freeze" semantics — a buffer read before it was filled contains garbage, and the program means what it says). The exception is a type with invalid bit patterns — `منطقي`, `حرف`, tagged unions, optionals with a tag, references, `&أي` — for which a read of an unfilled value *is* undefined; such a value may only be `@مش_مهيأ` inside `على مسؤوليتي`, while integer, float, pointer, array-of-those and `@تخطيط(سي)`-struct-of-those buffers may be `@مش_مهيأ` anywhere (this is what `حط مؤقت: [٤٠٩٦]بايت = @مش_مهيأ` relies on). Struct padding bytes are unspecified, `@اشتق(متساوي)` never compares them, and `ذاكرة.قارن` on a struct with padding is a lint warning.
7. **Debug allocator** (`ذاكرة.مراقب`): quarantines and poisons freed blocks, records allocation sites, traps on double free, free of an unknown pointer, and use of quarantined memory; reports leaks at exit.

### 13.2 Year two (additive, never a rewrite)

- **Linear moves**: a type that implements `تنضيف` (or contains one) moves on assignment and by-value passing; the source becomes unusable and «اتستخدم بعد ما اتنقل» is a compile error (a definite-assignment-style dataflow check). Plain data types stay copyable.
- **Opt-in destructors**: `طبّق تنضيف على قايمة[ت] { دالة نضّف(&ده) { … } }`. The compiler inserts `نضّف` at scope exit for owned locals that were not moved out — exactly the `بعدين` lowering, generated automatically. No copy constructors, no implicit copies of owning types, `نضّف` cannot fail. Kernel code that wants to stay fully manual simply does not implement `تنضيف`.
- **A local borrow checker** inside one function (iterator invalidation, aliasing `&ت` with `&ثابت ت`), then per-module opt-in whole-signature checking with explicit region names only where elision fails; arena region tagging for `ساحة`.
- Never: garbage collection, implicit reference counting (`عداد_مرجعي[ت]` is an ordinary library type built on `تنضيف`), copy constructors.

## 14. Constants and globals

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

**Inline assembly** (stage 1): `@تجميع("mrs {٠}, cntvct_el0"، مخرجات: [س]، مدخلات: []، يبوظ: ["memory"])` — the string names operands by position `{٠}` `{١}` …, outputs first then inputs; `مخرجات` binds each to a `حط` local of integer, float or pointer type, `مدخلات` to any such value; `يبوظ` lists clobbered registers by name plus `"memory"`, which makes the statement a compiler barrier for memory. Without `"memory"` the compiler may move loads and stores across it. A `@بدون_مقدمة` (naked) function may contain only `@تجميع` statements and constants, has no locals and no prologue, and the compiler makes no assumption about registers at its entry. **Fences**: `@حاجز(قراءة)` (`dmb ishld`), `@حاجز(كتابة)` (`dmb ishst`), `@حاجز(كامل)` (`dmb ish`; `mfence` on x64), `@حاجز(مترجم)` (compiler-only, no instruction); device memory needs `@حاجز(كامل)` around volatile MMIO sequences.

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
- Tagged unions: tag first (smallest fitting integer or `@تمثيل(ط٨)`), payload union at the largest payload's alignment; `@تخطيط(سي)` = `struct { tag: ط٣٢; union }`.
  *Decision (stage 0):* "C layout is the default" is a statement about **structs** and does not widen a union's tag. An unannotated `نوع … { يا … }` therefore gets the *smallest* unsigned integer that fits its largest tag — `ط٨` for every union of at most 256 variants, which is what Part 6 §5 emits. `ط٣٢` appears only when `@تخطيط(سي)` is written out (a C-visible tag) or `@تمثيل(…)` forces a width. The tag of `ت؟` and of `ت والا غ` is always `ط٨`, inside a `@تخطيط(سي)` struct too.
- `ت؟` of a pointer, reference, slice, `نص`, function pointer or `&أي` uses the all-zero niche, so `*ت؟` is exactly a C nullable pointer and `بره` functions may return it. Every other `ت؟` is the fixed C struct `struct { uint8_t tag; /* padding to alignof(T) */ T value; }` and `نتيجة[ت، غ]` is `struct { uint8_t tag; union { T ok; E err; } }` with the tag values of §6 — a public ABI, unchanged inside a `@تخطيط(سي)` struct (the tag stays `ط٨`; use `@تمثيل(ط٣٢)` on your own union if C needs a 4-byte tag).
- `@حجم`, `@محاذاة`, `@إزاحة` are compile-time constants and may appear in array types: `[@حجم(راس)]بايت`.
- Bit-fields (`ط٣٢ @بتات(٥)` under C layout, matching the target C compiler's packing) are year two.

## 17. Calling conventions and FFI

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
- `@اسم("WriteFile")` sets the link symbol so the identifier on the line stays Arabic; bare Latin identifiers are also allowed. `@تصدير` adds a function to the PE export table (with its `@اسم` or a hashed name). `@نداء(سي)` is the default inside `بره`; `@نداء(نواة)` is the kernel's own convention; `@بدون_مقدمة` (naked) requires an `@تجميع` body (§15). `@نداء(…)` may also decorate a function-pointer *type* (`@نداء(سي) دالة(ص٣٢): ص٣٢`, `@نداء(مقاطعة) دالة()`), so a handler table has an expressible type and a future `@نداء(عين) ≠ @نداء(سي)` split has somewhere to go. `@قسم("…")` and `@محلي_للخيط` place globals. `@مش_بترجع` marks a function that never returns.
- **`@نداء(مقاطعة)`** is target-specific. On arm64 there is no call into a handler: the function takes no parameters, the compiler saves `x0–x30`, `ELR_EL1` and `SPSR_EL1` in its prologue, restores them and ends with `eret`; the programmer places such functions into the 2 KiB-aligned, 16-entry vector table (`@محاذاة(٢٠٤٨) @قسم(".text.vectors")`) with `@تجميع` stubs that branch to them, and reads `ESR_EL1`/`FAR_EL1` through `@تجميع`. On x64 the handler takes `(إطار: &إطار_مقاطعة)` or `(إطار: &إطار_مقاطعة، كود: ط٦٤)` for exceptions that push an error code, saves all volatile registers and ends with `iretq`. Everything else (stack switching, `SP_EL0` selection, nested interrupts) belongs to a kernel-ABI appendix, not the language.
- `بره` signatures must be FFI-safe: fixed-width integers, `مقاس`/`فرق`, floats, `منطقي` (as a byte), raw pointers, `*ت؟`, C-layout structs, function pointers, `@تمثيل(ط٣٢)` payload-less unions, `...` varargs. `نص`, slices, references, non-pointer optionals and results are rejected at the boundary. Calling a `بره` function requires `على مسؤوليتي` unless the declaration carries `@آمن`.
- `@تصدير` functions may be called by C exactly like `بره` functions are called by عين; `نص` arguments must be split into pointer and length by hand.

## 18. Modules and visibility

- One file = one module; the module path is the file path relative to the package root with `/` → `.` (`نظام/ملفات.عين` → `نظام.ملفات`). No module header, no header files. A directory `س/` that contains `س/س.عين` is also the module `س` (its siblings are `س.ي`), so a module can grow into a directory without renaming imports.
- **Package root.** The root is the nearest ancestor directory of the root file (the file named on the `عين ابني` command line) that contains `عين.حزمة`; if there is none, the root file's own directory. `هات أ.ب` resolves to `أ/ب.عين` (or `أ/ب/ب.عين`) under the root, then under the standard library, then under each dependency directory listed in `عين.حزمة`, in that order. Stage 0 finds the standard library in `مكتبة٠/` next to `عين٠.py`, or in the directory named by the environment variable `عين_مكتبة`.
- Everything is private to its module unless `عام`. `هات نظام.ملفات` brings the module in under its last segment (`ملفات.افتح`); `هات … باسم اسم` renames; `هات من نظام.ملفات { افتح، اقفل }` imports items unqualified.
- Whole-program compilation in year one (all files in one invocation, cross-module inlining, no per-file rebuilds); two-pass name resolution (declarations first, bodies second); cycles between modules are legal for types and functions, illegal for constant initializers.
- Symbols are mangled as `مسار.اسم$args` and hashed to ASCII for object files (§8); `@اسم` overrides.
- The prelude (`اطبع اكتب اطبع_خطأ وقّف اتأكد أكيد نتيجة تمام مشكلة قايمة قاموس مسودة مخصص نظام ذاكرة`) is imported into every module and may be shadowed.

## 19. Entry point and process model

- The program starts at `دالة ابدأ()`, which must live in the root module (the file named on the command line), is implicitly exported, and is an error to define anywhere else or twice. It may return `فاضي` (exit 0), `ص٣٢` (the exit code) or `فاضي والا غ` (the error is printed to standard error through `مطبوع` and the process exits 1). In عين-٠, where there is no `مطبوع`, the `غ` of `فاضي والا غ` must be `نص` or one of the prelude error types (`مشكلة_ذاكرة`, `مشكلة_ملف`), which the stub knows how to print.
  *Decision (stage 0):* the عين-٠ stub prints exactly one line to standard error and no newline more — for a `نص` the text itself, for a prelude error type the variant name (`خلصت`, `مش_موجود`, …) and, when that variant carries a payload, `(` the payload rendered by the عين-٠ interpolation rules of Part 6 §2.10 `)`, so `مشكلة_ملف.نظام(٢)` prints `نظام(2)`. Any other `غ` is a compile error at the signature («`ابدأ` بترجع مشكلة عين-٠ مش عارف يطبعها»), not a silent exit 1. Every other return type is the existing «`ابدأ` لازم ترجع `فاضي` أو `ص٣٢` أو `فاضي والا غ`».
- The compiler emits the entry stub: on Windows it fetches the standard handles, calls `ابدأ`, then `ExitProcess` with the result. `ابدأ`'s own `بعدين`s run inside `ابدأ` like any function's; the stub runs nothing else. There is no CRT dependency on any target.
- The PE stack reserve defaults to 8 MiB (`SizeOfStackReserve`; 1 MiB committed) because the stage-0 stack machine gives every local a frame slot and a recursive-descent parser recurses deeply; `مكدس = ١٦_٠٠٠_٠٠٠` in `عين.حزمة` or `--مكدس=` on the command line overrides it.
- Freestanding builds (`عين ابني --بدون_نظام`) emit no entry stub; the kernel names its own entry symbol with `@تصدير @اسم("_start")` and supplies its own allocator and panic hook. Until `نظام.عند_الوقف` has installed a hook, `وقّف` and every trap spin on `brk`/`wfi`, and `اطبع` is a compile error (there is no output device).
- Command-line arguments and environment are library calls (`نظام.وسيطات(مخ)`, `نظام.بيئة("اسم")`); `نظام.اطلع(كود)` exits after running no deferred statements.
- Tests: functions marked `@اختبار` are collected by `عين اختبر` and fail on `وقّف` or a false `اتأكد`.

## 20. Evaluation order

- Operands, function arguments, struct-literal fields and array elements are evaluated in **source (logical) order** — first typed, first evaluated. In an RTL rendering that is right-to-left.
- `و` and `أو` short-circuit; `والا` evaluates its right operand only when the left is `مفيش`/`مشكلة`.
- Assignment evaluates the target place first, then the value, then stores; compound assignment reads the place once.
- A call evaluates the callee expression first (`جدول.جيب(س)()`, a function-pointer field), then the arguments left to right; method calls evaluate the receiver, then the arguments.
- `رجّع تعبير` evaluates the expression and copies it into the return slot *before* any `بعدين` runs, so a deferred statement that mutates a local named in the expression cannot change what is returned. In a function returning `ت والا غ`, `رجّع ف()` tests the tag of the value at run time to decide whether the `بعدين لو مشكلة` statements run — it is not a static property of the `رجّع`.
- Deferred statements run in reverse order of registration at each scope exit; `بعدين` inside a loop body runs at the end of each iteration.
- `شوف` arms are tested in order; the first match wins; guards are evaluated only when the pattern matches.
- Integer traps, bounds traps and `وقّف` abort immediately without running `بعدين` (there is nothing to unwind into); the panic hook may choose to `نظام.اطلع`.

## 21. Concurrency direction (not year one)

Nothing in the language. What a kernel needs to take a lock arrives in **stage 1**, as intrinsics: `@ذرّي_اقرا(م، ترتيب)`, `@ذرّي_اكتب(م، ق، ترتيب)`, `@ذرّي_زوّد(م، ن، ترتيب)` (fetch-add), `@ذرّي_بدّل_لو(م، قديم، جديد، ترتيب)` (compare-and-swap, returns the old value) on `*ت` of integer or pointer type, with the ordering argument one of `مرتاح` (relaxed), `اكتساب` (acquire), `إطلاق` (release), `متتابع` (sequentially consistent — the default in the library wrappers), lowered to `ldaxr/stlxr`/`ldadd` on arm64 and `lock`-prefixed operations on x64, plus the fences of §15. The memory model is C11's/LLVM's, no more and no less. The library (year two) wraps them in `ذرّي[ت]`, `قفل` (mutex), `إشارة` (condition variable), `قناة[ت]` (channel) and OS threads (`خيوط.شغّل` / `خيط.استنى` over `CreateThread`) — the same primitives over spinlocks and IRQ masking for kernels. Year two adds the `ابعت`/`شارك` marker traits checked at `خيوط.شغّل`. If `async` ever lands it is a pure compile-time state-machine transform with user-supplied executors, so a kernel can drive it from interrupts. No green threads, no runtime scheduler.

## 22. Gender policy

Keywords and library names are gender-invariant masculine imperatives or adjectives (`رجّع`, `كمّل`, `فاضي`, `موجود`). `دي` is never a keyword. Diagnostics choose `ده`/`دي` from the type name's ending so that messages read as Egyptian: "النوع ده مش بيطبّق مقارن", "القيمة دي مش مستخدمة".
