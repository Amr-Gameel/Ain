# U2 — What the specification and roadmap already decide about conditional compilation, threads, and target breadth

Scope: extracted from `docs/spec-en/01…07`, `docs/roadmap-en.md`, the Arabic originals where the English is stale, the milestone plans under `مترجم/خطة-*.md`, and the compiler/library source where the spec's claims needed checking. Every codebase claim carries a `file:line`; every spec claim carries a part/section and, where useful, a line in the English mirror (`docs/spec-en/NN-*.md:LINE`) so the design phase can quote it.

Repo root for all paths: `C:\Users\amrsh\Documents\Ain`.

---

## 0. Which document is the authority, and where the English mirror is stale

- **The Egyptian Arabic spec and roadmap are normative; English is a reference copy that may lag.** `docs/spec-en/README.md:1-12`; roadmap decisions D-9 and D-10 (`docs/خريطة-الطريق.md:1007-1022`); `docs/سياسة-اللغة.md` §4 ("لما العربي والإنجليزي يختلفوا، العربي هو الصح"). Terminology is fixed by `docs/معجم-المصطلحات.md`.
- **Where the English lags on the three topics** (checked side by side):
  1. **`docs/roadmap-en.md` §5 lists only D-1…D-8 and O-1…O-4.** The Arabic log (`docs/خريطة-الطريق.md:731-1059`) also has **D-9 … D-19 and O-5**, several of which bind these topics (D-11 OS-in-عين, D-13 two libraries, D-15 compiler stays عين-٠, D-16 no libc / C backend role, D-17 frame-chain stack walking, D-19 IR). Extracted in §3 below.
  2. **Part 4 §17 in Arabic has a paragraph the English lacks:** `@قسم("…")` names an *output* section, **at most eight UTF-8 bytes on every target** (not a PE quirk), no `.text.foo` input-section merging because عين has no link-merge step; the vector-table example is `@قسم(".vectors")`, not `.text.vectors` (`docs/مواصفة/٠٤-الدلالة.md:414`; decision record `مترجم/خطة-التجميع-المضمّن.md:339-376`).
  3. **Part 4 §18 (Arabic) adds the standard-library search order** (`--مكتبة`, `عين_مكتبة`, `مكتبة/` next to the executable, then one level up) and says the prelude is *defined by the library* ("أي عنصر عام في وحدة مكتبة اسمه من أسامي المقدمة بيدخل نطاق الكون، وأول واحد بيكسب") — `docs/مواصفة/٠٤-الدلالة.md:422` and `:426`.
  4. **The freestanding flag** is `--بدون_نظام` throughout the spec and roadmap, but the driver's primary spelling is `--من_غير_نظام` with `--بدون_نظام` kept as an alias (`مترجم/سواق.عين:523-526`, help text `:244-245`); the glossary fixes "freestanding" as «من غير نظام تحتك» (`docs/معجم-المصطلحات.md`, section «الذاكرة والآلة»). D-11 uses `--من_غير_نظام` (`docs/خريطة-الطريق.md:875`).
  5. Both roadmaps' status headers say 2026-09-07/08, but the M8/M9 bodies were updated later (C fixpoint, Linux, DWARF); treat the milestone bodies, not the header date, as current.

---

## 1. Binding constraints (quoted or closely paraphrased, with location)

### 1.1 The philosophy, verbatim where it bites

| # | Constraint | Where |
|---|---|---|
| P1 | **"اقرا الكود بصوت عالي"** — every keyword is a fragment of Cairo speech; MSA only where Egyptians themselves say the MSA noun. *Acceptance test for any keyword:* "would a Cairene say this sentence to a colleague over the phone while explaining the code?" | `01-overview.md:11` |
| P2 | **"مفيش حاجة مستخبية"** — "No garbage collector, no reference counting, no exceptions, no hidden allocation, no hidden copies of anything bigger than a register pair, no destructor calls the programmer did not write. Every allocation names its allocator. A kernel author can predict the machine code from the source." | `01-overview.md:12` |
| P3 | **Errors surface early and mean the same thing everywhere** — overflow, div-by-zero, OOB, null unwrap, non-exhaustive `شوف` are compile errors when knowable and traps when not, "in *every* build mode". UB exists only inside `على مسؤوليتي`. | `01-overview.md:13`; roadmap R7 `roadmap-en.md:33` |
| P4 | **"اللغة صغيرة والمكتبة كبيرة"** — 41 keywords; iteration, strings, containers, formatting are library code; "the compiler knows only the handful of forms the bootstrap needs." | `01-overview.md:14` |
| P5 | **RTL is native, not a skin** — no arrow token anywhere, comparisons single code points, generics in `[ ]`, Latin symbol names inside string literals. | `01-overview.md:15`, `:44-55` |

### 1.2 Goals that fix the shape of "target" and "runtime"

- "A **foundational systems language**: OS kernels, drivers, runtimes, compilers. Native machine code for arm64 and x64; Windows first, then Linux and macOS. **No VM, no runtime beyond a few hundred lines of entry code, freestanding builds for kernels.**" — `01-overview.md:19`.
- Roadmap vision restates: "compiles ahead of time to native machine code with no garbage collector, no reference counting, no exceptions, no hidden allocation and **no runtime scheduler**" — `roadmap-en.md:14-17`; R3 acceptance: "A freestanding build (`--بدون_نظام`) links with no CRT, no import library and no runtime beyond the entry stub" — `roadmap-en.md:29`; R6: "The same `tests/programs/` suite passes on Windows arm64 (M2), Windows x64 (M8), Linux x64/arm64 and macOS arm64 (M9)" — `roadmap-en.md:32`.
- "There is no CRT dependency on any target." — `04-semantics.md:419`.

### 1.3 Non-goals (binding, per M6 risk text and R-7)

- "Garbage collection, automatic reference counting, or a **runtime scheduler — never**." — `01-overview.md:26`.
- "Runtime type information, `dynamic_cast`, class inheritance, function overloading, **macros**, variadic generics, specialization, higher-kinded types." — `01-overview.md:28`.
- "A full borrow checker in year one (an additive local checker is planned; Part 4 §9)." — `01-overview.md:27`.
- Enforcement clause: "the non-goals of Part 1 §3 are binding and **anything outside Parts 2–4 needs a written case before it is discussed**" — `roadmap-en.md:360-361`; R-7: "nothing outside Parts 2–4 is implemented before M10, full stop … **'would the compiler itself be shorter with this?' is the tiebreaker** for every proposed addition" — `roadmap-en.md:846-852`.
- Year-two "never" list: "garbage collection, implicit reference counting (`عداد_مرجعي[ت]` is an ordinary library type built on `تنضيف`), copy constructors." — `04-semantics.md:322`.

### 1.4 "No hidden allocation" as it constrains threads and channels

- Rule 1 of the memory model: "**Allocators are values.** Nothing in the language allocates. Every allocating library function takes an allocator (`&مخصص` in عين-٠, `&أي مخصص` from stage 1). `نظام.مخصص_عمومي` (size classes over `VirtualAlloc`/`mmap`), `ذاكرة.ساحة`, `ذاكرة.مخزن`, `ذاكرة.صفحات` ship in the library; **a kernel supplies its own. There is no global implicit heap.**" — `04-semantics.md:309`.
- "Closures never allocate." — `04-semantics.md:261`; a capturing closure that must escape to the heap "is boxed only through an explicit allocator (`صندوق[ت].جديد(مخ، …)`)" — `:259`.
- Interpolation "never allocates on its own" — `02-lexical.md:152`; "there is no runtime format interpreter" — `04-semantics.md:298`.
- R3 acceptance is a grep: "No allocation happens without an explicit `&مخصص` argument. Grep of the stage-1 compiler's own source finds zero allocations outside allocator-taking calls." — `roadmap-en.md:29`.
- Consequence already visible in the thread table (Part 7 §9): `قناة[ت].جديد(مخ، سعة)` names its allocator, but `خيوط.شغّل(ف)` and `خيوط.قفل.جديد()` do **not** (`07-stdlib-core.md:226-230`) — a thread needs a stack and a handle; see gap G-T1.

### 1.5 "No macros" and what replaces them

- Macros are a non-goal (`01-overview.md:28`). Everything macro-shaped in the language is a compiler-known form or a library call: `@اشتق(…)` "generates the obvious implementations in the compiler (**no macros**)" — `04-semantics.md:199`; interpolation is lowered at compile time; `@مدمج` marks body-less library declarations whose code the generator supplies, and "it is an error anywhere else" — `06-bootstrap-subset.md:58-64`.
- The FFI generator in M10 handles C "macros … by a whitelist and *reported*, never guessed" — `roadmap-en.md:618-619`.
- Implication for topic 1: a textual preprocessor (`#ifdef`-style) contradicts P4/P5 and the non-goals; the only precedent for "per-target" is a *name-binding* mechanism in the checker (§3.4 below).

### 1.6 Keyword policy — how a keyword (or contextual keyword) gets in

- **One keyword per construct.** "The guiding rule for ties: one keyword per construct. The only accepted spelling aliases are `ولا` → `والا`, `مافيش` → `مفيش` and `برا` → `بره` … every other orthographic variance is absorbed by the normalization table, not by synonyms." — `01-overview.md:36`; D-3 (`roadmap-en.md:718-723`).
- **The count is part of acceptance:** R1 says "Every one of the **41 keywords** in Part 2 §9 is implemented … at least one program per keyword" (`roadmap-en.md:27`); the count is derived in `02-lexical.md:63-71` (38 plain + merged `على مسؤوليتي` + contextual `طول ما` and `على`). Adding a keyword changes a documented number in three places (01 §1.4, 02 §2.2, R1) and the VS Code grammar generated from the table (`roadmap-en.md:259-261`).
- **Reserved words cannot be identifiers anywhere** — "not as variables, fields, parameters, methods or labels; the core library's own signatures are compiled as part of the golden tests so that no library parameter is ever named `من` or `لحد`" — `02-lexical.md:63`. Any new keyword must be checked against the whole library and compiler for collisions; the "practical note on names" lists words that collide constantly (`و في من نوع ده بره ثابت فيه لحد اتحاد شوف`) and says a real Egyptian synonym beats a trailing underscore — `02-lexical.md:213`.
- **Contextual keywords are the escape hatch with precedent:** `طول` is a keyword only before `ما`; `على` only before `مسؤوليتي` or in a `طبّق` header; `مشكلة` is a prelude name recognised only in `بعدين لو مشكلة` — `02-lexical.md:65-67`. Multi-word forms are parser sequences, not lexer merges, except the two merges — `02-lexical.md:185`.
- **The rationale column is mandatory form.** Every row of Part 2 §9 has `Keyword | Translit. | Literal meaning | Programming meaning | Rationale / rejected`, where the rationale is a spoken Cairo sentence and the rejected list names each alternative with the reason (MSA, "a noun not speech", collides with a common identifier, calque of an English word, two words, needs gender agreement, needs a tatweel, reads as something else). Examples: `بعدين` — "One word, the most iconic Egyptian word in the table, learned in one sentence like Go's `defer`. Rejected: `في الآخر` (two words, reserves `الآخر`), `أجّل`" (`02-lexical.md:236`); `ياخد` — "'the function takes ع with it'. Rejected: `يخطف` ('snatch'), `اتحرك` (calque of *move*)" (`:266`); `_` — "`غير كده` was dropped so `كده` stays a free identifier" (`:267`). R-6 makes this recording a project rule: "every argued decision has its rationale recorded (Part 2's 'rationale / rejected' column, this log) so the reasoning survives the reasoner" — `roadmap-en.md:840-842`.
- **Naming conventions for everything that is not a keyword** (`01-overview.md:111-117`; `07-stdlib-core.md:5`): `_` between words; types are nouns, functions Egyptian imperatives, predicates present-tense/adjectives, errors `مشكلة_…`, generic parameters single letters; constructors always `جديد` (gender-invariant); no `get_/set_`; **one word, one meaning** ("`نضّف` is the destructor hook only … `فاضي` is the unit type only, `اجمع` is `+` only"); canonical Egyptian spelling with hamza folded; gender policy: "Keywords and library names are gender-invariant masculine imperatives or adjectives … `دي` is never a keyword" — `04-semantics.md:448`.
- **Egyptian, not MSA, for every user-facing string and for CLI flags:** "الخيارات في سطر الأوامر لازم يكون ليها أسماء عربية. الأسماء الإنجليزية ممكن تفضل مقبولة كمرادف" — `docs/سياسة-اللغة.md` §3; D-9 (`docs/خريطة-الطريق.md:1007-1013`). The driver already does this (`مترجم/سواق.عين:396-410`, `:462-463`).
- **Glossary rules for new terms** (`docs/معجم-المصطلحات.md`): Egyptian first, English in parentheses only the first time; keyword/type/library/architecture names are never translated (`WriteFile`, `arm64`, `PE`); no Persian letters in any coined term; the writing-style block at the end (negation «ما …ش» for verbs, «مش» for adjectives; «مش موجود» not «غير موجود»; «عايز» not «يتطلب»). A new term must be added there so "نفس المفهوم ما يتسماش باسمين".

### 1.7 Attribute and intrinsic spelling conventions

- **One sigil.** "Before a declaration, a field or a `خلي`/`حط` statement `@اسم(…)` is an attribute; in expression position it is a compiler intrinsic; `@بدون_فحص { … }` is an attributed block. **Negated names use the Egyptian negators `مش` and `بدون`, never MSA `بلا`/`غير`.**" — `02-lexical.md:289`.
- **Grammar:** `attr = "@" IDENT [ "(" [ attr_arg { "،" attr_arg } ] ")" ] [ NL ]`, `attr_arg = IDENT | literal` "(a STRING, never an ISTRING)" — `03-grammar.md:15-17`; an `ISTRING` in an attribute argument is rejected with «النص ده فيه {…}، ومش مسموح هنا» — `02-lexical.md:111`. So attribute arguments are bare identifiers or literals — no expressions, no nesting, no `=`.
- **Attribute names are looked up by folded key** like identifiers (checker registry writes `"ندا"`, `"امن"`, `"ازاحة"` — `مترجم/مدقق.عين:193-207`, `:125-134`; `@حاجز` kinds `"قراة"`… `:178-181`).
- **Gender of attribute names follows what they describe:** `@مش_بترجع` is "Feminine, because it always describes a `دالة`" — `02-lexical.md:298`.
- **Attributes on types, not only declarations:** `@نداء(…)` "may also decorate a function-pointer *type* … so a handler table has an expressible type and a future `@نداء(عين) ≠ @نداء(سي)` split has somewhere to go" — `04-semantics.md:393`.
- **Statement attributes** are written on the same line as `خلي`/`حط`; the parser reads `@اسم(…)` as an intrinsic and relabels it when `خلي`/`حط` follows — `03-grammar.md:116`, `:245`.
- **Argument positions:** some intrinsics take a *type* as the first argument via the type-or-expression routine (`@حجم`, `@محاذاة`, `@إزاحة`, `@فسّر`, `@ضيّق`); all others take expressions — `02-lexical.md:313`. A range is the one expression form an intrinsic argument cannot be, and whether that is final is undecided — `06-bootstrap-subset.md:66-68`.
- **`@مدمج` is library-only** and never appears in user code — `06-bootstrap-subset.md:64`.
- **Existing attribute inventory** (`02-lexical.md:291-298`): `@تخطيط(سي|عين|شفاف)`, `@مضغوط[(ن)]`, `@محاذاة(ن)`, `@تمثيل(ط٨)`, `@نداء(سي|عين|مقاطعة|نواة)`, `@بدون_مقدمة`, `@اسم("…")`, `@تصدير`, `@آمن`, `@قسم("…")`, `@محلي_للخيط`, `@بدون_فحص`, `@ضمّن`, `@اختبار`, `@اشتق(…)`, `@نسخ`, `@مش_بترجع`. Intrinsics: `@حجم @محاذاة @إزاحة @فسّر @ضيّق @جمع_بفيض @طرح_بفيض @ضرب_بفيض @مش_مهيأ @فخ @هاش`, bit ops, `@اقرا_متقلب @اكتب_متقلب @اقرا_مش_محاذي @اكتب_مش_محاذي`, `@تجميع(…)`, `@حاجز(نوع)`, `@ذرّي_*` (`:300-311`).
- **Stage-1 registry today** (`مترجم/مدقق.عين:193-207`): `تخطيط محاذاة تمثيل اسم آمن مش_بترجع نداء بدون_فحص مدمج تصدير مضغوط اشتق اختبار بدون_مقدمة قسم` — **`@محلي_للخيط` and `@ضمّن` are not there**; stage 0 reports `stage1_feature` and ignores them (`bootstrap/ain/ARCHITECTURE.md:371-373`).

### 1.8 Bidi and lexical rules that constrain any new syntax

- No arrow tokens; `<`/`>` are comparisons only; generics use `[ ]` — `01-overview.md:50-52`, `03-grammar.md:258-259`.
- "A line that starts with a Latin token … is rendered LTR by naive editors. The formatter emits one RLM … `@اسم("…")` keeps every Latin symbol name inside a string literal so the identifier on the line stays Arabic." — `01-overview.md:53`. **Consequence:** a target or feature name containing Latin (`arm64`, `x64`, `riscv32`) belongs inside a string literal if it ever appears in source; today it appears only on the command line (`مترجم/سواق.عين:229`).
- Canonical punctuation is Arabic (`،؛؟`), ASCII accepted and rewritten — `01-overview.md:68-77`; `-` inside a name is not an identifier character (`02-lexical.md:32-33`), so a spelling like `لينكس-arm64` cannot be an identifier — it is a CLI string only.
- Radix prefixes and hex digits are ASCII only — `02-lexical.md:63`, `:89`.
- Bidi controls are rejected everywhere including strings — `02-lexical.md:18`.
- `ة`/`ه` distinct in identifiers, forgiven only for keyword lookup — `02-lexical.md:48`; a new keyword ending in `ة` or `ه` extends that special case.
- Statement termination is a closed list of 46 continuation tokens and 6 leading tokens (`02-lexical.md:195-205`); a new binary word-operator or a new "continues the line" keyword must be added to that list explicitly.
- The parser is "LL(2) with three documented context flags" — `03-grammar.md:225`; the "designed-out ambiguities" table (`:256-277`) is the checklist any new construct must pass (struct literal after a path, `والا` inside brackets, `@اسم` followed by `{` vs `(`, etc.).
- Latin identifiers are legal, case-sensitive, "reserved by convention for FFI" — `01-overview.md:117`.

### 1.9 Contracts that any new feature must not break

- **Byte-identical bootstrap** (`06-bootstrap-subset.md:11`, roadmap §2 `roadmap-en.md:71-87`): mangling (`04-semantics.md:231`), closure environment field order (`:265`) and evaluation order are "part of the byte-identical bootstrap contract". D-19 refines it to "a tool for the migration, not a permanent contract" but behavioural equivalence over 176 programs, goldens and `objdump` remains (`docs/خريطة-الطريق.md:945-980`). Any target-conditional mechanism must be deterministic and independent of directory-scan order (see `04-semantics.md:211` for the order-sensitivity lesson).
- **Whole-program compilation, one file = one module, no headers** — `04-semantics.md:400-403`; the whole library is loaded on every build (`مترجم/مدقق.عين:2657-2659`: "الاتنين بيتحمّلوا في كل بناء (المكتبة بتتمسح كلها)"). This is what makes name-binding by target cheap.
- **`@بدون_فحص` changes exactly two things** and every other trap survives — `04-semantics.md:86`; traps exit with code 3 through one routine `__ain_trap` (`:82`). A "build mode" that changes trap meaning is out.
- **D-12 stage 0 is frozen, not deleted; D-15 the compiler `مترجم/` stays in عين-٠ "كشرط بقاء"** — `docs/خريطة-الطريق.md:881-893`, `:788-810`. So the compiler itself cannot *use* threads, `ياخد`, or any new conditional-compilation syntax until a second seed exists; the compiler's own per-OS needs are solved by `مترجم/منصة.عين` plus the `--تراكب` overlay, outside the language (§3.4).
- **D-13 two libraries**: `bootstrap/مكتبة٠/` frozen on عين-٠; `مكتبة/` grows with the language — `docs/خريطة-الطريق.md:842-865`. New library types (`خيوط`, `ذرّي[ت]`, …) go in `مكتبة/` only.
- **D-11 OS-neutrality from now on**: "أي حاجة تتبني من دلوقتي ما تفترضش ويندوز … الحاجات اللغوية (`قايمة`، `قاموس`، `نص`، `ذاكرة`) ما تعرفش عن نظام التشغيل حاجة" — `docs/خريطة-الطريق.md:872-874`; kernel rules repeat it: "مفيش حاجة تتبني على افتراض إنها على ويندوز" (`نواة/README.md`, «قواعد المشروع»).
- **D-18 / kernel rule "اتأكد بالتجربة مش بالقراية"**: nothing is written without something independent that reads it (`docs/خريطة-الطريق.md:982-990`; `مترجم/خطة-لينكس.md` opening; `نواة/CLAUDE.md`). A new target needs its oracle (hardware, emulator, or a foreign toolchain's reader) before its code is written — this is the project's stated gate for target breadth.

---

## 2. Everything already decided about concurrency

### 2.1 The one normative paragraph — Part 4 §21 (`04-semantics.md:442-444`; Arabic identical, `docs/مواصفة/٠٤-الدلالة.md:464-466`)

"**Nothing in the language.** What a kernel needs to take a lock arrives in **stage 1**, as intrinsics: `@ذرّي_اقرا(م، ترتيب)`, `@ذرّي_اكتب(م، ق، ترتيب)`, `@ذرّي_زوّد(م، ن، ترتيب)` (fetch-add), `@ذرّي_بدّل_لو(م، قديم، جديد، ترتيب)` (compare-and-swap, returns the old value) on `*ت` of integer or pointer type, with the ordering argument one of `مرتاح` (relaxed), `اكتساب` (acquire), `إطلاق` (release), `متتابع` (sequentially consistent — the default in the library wrappers), lowered to `ldaxr/stlxr`/`ldadd` on arm64 and `lock`-prefixed operations on x64, plus the fences of §15. **The memory model is C11's/LLVM's, no more and no less.** The library (year two) wraps them in `ذرّي[ت]`, `قفل` (mutex), `إشارة` (condition variable), `قناة[ت]` (channel) and OS threads (`خيوط.شغّل` / `خيط.استنى` over `CreateThread`) — the same primitives over spinlocks and IRQ masking for kernels. Year two adds the **`ابعت`/`شارك` marker traits checked at `خيوط.شغّل`**. If `async` ever lands it is **a pure compile-time state-machine transform with user-supplied executors, so a kernel can drive it from interrupts. No green threads, no runtime scheduler.**"

Also listed as stage-1 in the intrinsic table: "`@ذرّي_اقرا(م، ترتيب)` … atomics (stage 1; Part 4 §21)" — `02-lexical.md:311`; and as *not* in عين-٠: "`@محلي_للخيط`, threads and atomics" — `06-bootstrap-subset.md:87`.

### 2.2 The planned library surface — Part 7 §9 "Threads and synchronization: `خيوط` (year two)" (`07-stdlib-core.md:222-235`)

| Item | Signature / meaning | Reads as |
|---|---|---|
| `خيوط.شغّل(ف)` | `خيط والا مشكلة_خيط`; **`ف` must capture by value (`ياخد`)** | "run" |
| `خيط.استنى(ده)` | join | "wait for" |
| `خيوط.قناة[ت].جديد(مخ، سعة)` | `قناة[ت] والا مشكلة_ذاكرة` | "channel" |
| `قناة.ابعت(ع)` `قناة.استلم(): ت` `قناة.اقفل()` | blocking send / receive ("ابعتلي وأنا هستلم") | "send / receive" |
| `خيوط.قفل.جديد()` `قفل.امسك(): ماسك` `ماسك.سيب()` | mutex | "lock / grab / let go" |
| `خيوط.إشارة` | condition variable: `استنى`, `نبّه`, `نبّه_الكل` | |
| `خيوط.ذرّي[ت].جديد(ق)` `.اقرا()` `.اكتب(ق)` `.زوّد(ن)` `.بدّل_لو(قديم، جديد)` | atomics, sequentially-consistent default; each takes an optional trailing ordering `مرتاح`/`اكتساب`/`إطلاق`/`متتابع` | |
| `خيوط.مجموعة(ف)` | structured scope: all spawned threads join before it returns | |

"Kernels get the same names over spinlocks and IRQ masking (`نواة.قفل_دوّار`, `نواة.امنع_المقاطعات`)." — `07-stdlib-core.md:235`. Constructors are `جديد` here too ("`قناة[ت].جديد(مخ)`" is cited as the naming example, `07-stdlib-core.md:5`). Related: `وقت.نام(ملي: ط٦٤)` sleep, `وقت.دلوقتي()` monotonic ns — `07-stdlib-core.md:216-217`; `نظام.اطلع(كود)` "exits after running no deferred statements" — `04-semantics.md:422`.

The library README lists `خيوط.*`, `نظام.عند_الوقف`, `وقت.*`, `صندوق[ت]`, `عداد_مرجعي[ت]` as **not present** — `مكتبة/README.md:377-383`.

### 2.3 The sample that fixes the look — Part 5 §22 (`05-samples.md:1034-1066`)

`هات خيوط`; `خيوط.قناة[ص٦٤].جديد(مخ، ١٦)` with `بعدين ق.اقفل()`; two workers `خيوط.شغّل(دالة() ياخد(ق) { لكل ي في ٠..١٠ { ق.ابعت(ي) } })` held in an array, each joined with `ع.استنى()`; `خيوط.ذرّي[ص٦٤].جديد(٠)` and `عداد.زوّد(١)`; `خلي قفل = خيوط.قفل.جديد()` then `{ خلي ماسك = قفل.امسك() ؛ بعدين ماسك.سيب() ؛ /* قسم حرج */ }`. Closing sentence: "OS threads, channels, mutexes and atomics are library types over OS primitives (and over spinlocks/IRQ masking for kernels); a closure passed to `شغّل` must take its captures by value (`ياخد`). No green threads, no async runtime." — `:1066`.

### 2.4 The `ياخد` capture rule and its thread clause — Part 4 §9 (`04-semantics.md:254-275`)

- "Captures are **by reference** by default and such a closure may not escape the frame: returning it, storing it in a struct or global, **or passing it to a thread** is a compile error (a syntactic check, the same rule as references)." — `:258`.
- "`دالة(…) ياخد(س، ص) { … }` captures the listed variables **by value** (a copy, **or a move for owning types in year two**); a closure that takes everything it uses by value may escape. The environment lives inline in the closure value" — `:259`.
- Capture set is syntactic, environment field order fixed (`ياخد` names first, then first-appearance), env struct name carries `$`, local constants captured by value, `ده` captured like any local, `ياخد(ده)` rejected by the parser — `:263-269`.
- "the escape check is a mark on the type, not flow tracking … any expression of that type standing in a position that leaves the frame is an error … the message is one" — `:273`; "escape rule is about 'any container', not structs alone" — `:271`.
- Implemented message: «الدالة اللي بتاخد بيئتها بالمرجع ما تقدرش تهرب من إطارها: …» with note «امسك اللي محتاجاه بالقيمة بـ«ياخد(…)» عشان تقدر تخرجها», doc comment "أو يتبعت لخيط" — `مترجم/مدقق.عين:1488-1496` (`closure-escapes`).
- Keyword row: `ياخد` "closure by-value capture list … (stage 1)" — `02-lexical.md:266`.

### 2.5 Data races, fences, volatile — what year one does and does not promise

- "Use-after-free through references and **data races are not prevented in year one** — ahead of C++, behind Rust, and stated honestly." — `04-semantics.md:330`; D-2 says to put that sentence in the README (`roadmap-en.md:715-716`).
- UB table row: "a data race: two threads accessing the same location without synchronization, at least one writing | **unchecked in year one; atomics (§21) and fences define the synchronization**" — `04-semantics.md:357`.
- Fences: "`@حاجز(قراءة)` (`dmb ishld`), `@حاجز(كتابة)` (`dmb ishst`), `@حاجز(كامل)` (`dmb ish`; `mfence` on x64), `@حاجز(مترجم)` (compiler-only, no instruction); device memory needs `@حاجز(كامل)` around volatile MMIO sequences." — `04-semantics.md:344`. **Implemented** on all three backends: checker `مترجم/مدقق.عين:175-188`, `:385`, `:1890`, `:10290`; x64 `lfence/sfence/mfence` and C-backend barriers per roadmap M8 (`roadmap-en.md:499-501`).
- `@تجميع(…, يبوظ: ["memory"])` "makes the statement a compiler barrier for memory. Without `"memory"` the compiler may move loads and stores across it." — `04-semantics.md:344`.
- Volatile: `@اقرا_متقلب`/`@اكتب_متقلب` "never elided or reordered by the compiler (the hardware ordering is the fence's job)" — `:346`; in عين-٠ already (`06-bootstrap-subset.md:56`).
- "no type-based aliasing … exactly as C with `-fno-strict-aliasing`"; exposed-address provenance for integer→pointer casts — `04-semantics.md:361`.

### 2.6 Thread-local storage

- `@محلي_للخيط` = "thread-local" in the attribute table (`02-lexical.md:296`); "`@قسم("…")` and `@محلي_للخيط` place globals" (`04-semantics.md:393`). Not in عين-٠ (`06-bootstrap-subset.md:87`).
- **Nothing more is specified** (initializer rules, freestanding semantics, which register carries the base) and it is **unimplemented in both compilers** (absent from `مترجم/مدقق.عين:193-207`; stage 0 ignores it, `bootstrap/ain/ARCHITECTURE.md:371-373`). The only related fact: `x18` "is the platform register — TEB pointer on Windows, never touched" (`مترجم/مرمّز.عين:87`; `04-semantics.md:378`; roadmap R-4 `roadmap-en.md:824-828`).

### 2.7 What actually exists today for "atomics"

- **Only arm64 inline-assembly mnemonics**: the `@تجميع` assembler accepts `ldxr/ldaxr/stxr/stlxr`, `ldar/stlr`, `clrex` (`مترجم/تجميع.عين:21`, `:1909`, `:1954`, `:2230-2236`); the golden spinlock is written that way (`مترجم/اختبارات/تجميع/26_قفل_دوّار.عين:13-24`, `ldaxr … stlxr … cbnz`). The plan marks "العمليات الذرية — ✅" on that basis (`مترجم/خطة-التجميع-المضمّن.md:269-278`).
- **The `@ذرّي_*` intrinsics with `ترتيب` arguments do not exist** in the stage-1 checker or IR (no `ذرّي`/`ذري_` anywhere under `مترجم/`), there is no `lock`-prefixed encoding in the x64 encoder, and `@تجميع` programs "refuse by name" on x64 and C (`roadmap-en.md:501-504`). So today an atomic is arm64-only and non-portable — the exact opposite of what topic 1 needs.
- D-11 lists "العمليات الذرية" among the OS-needed items to pull forward (`docs/خريطة-الطريق.md:875-877`).

### 2.8 Kernel-side concurrency that is already real

- `@نداء(مقاطعة)` on arm64 is implemented and used: handler takes no parameters, the compiler saves `x0–x30`, `ELR_EL1`, `SPSR_EL1` and ends with `eret` (`04-semantics.md:394`; checker `مترجم/مدقق.عين:5810-5811`, `:6902`, `:7054`; kernel `نواة/بداية.عين:443-467`); decisions on the save area recorded in `مترجم/خطة-التجميع-المضمّن.md:293-308`. The **x64 form** (`(إطار: &إطار_مقاطعة)` / `(إطار، كود: ط٦٤)`, `iretq`) is specified only — no `iretq` or `مقاطعة` handling was found in `مترجم/خلفية/س٦٤.عين` or `سي.عين`.
- Interrupt masking is `@تجميع("msr daifclr, #2")` in the kernel (`نواة/بداية.عين:469-473`); the spec's `نواة.امنع_المقاطعات` is a name only.
- "Everything else (stack switching, `SP_EL0` selection, nested interrupts) belongs to a kernel-ABI appendix, not the language." — `04-semantics.md:394`.
- The panic hook: spec says `نظام.عند_الوقف(ف: دالة(نص))` installs it (`07-stdlib-core.md:215`; `04-semantics.md:82`, `:421`). **Reality:** the kernel defines an exported slot `@تصدير @اسم("__ain_panic_hook") حط خطاف: دالة(نص)؟ = مفيش` and the trap routine reads it (`مترجم/اختبارات/بدون_نظام/11_خطاف_التوقف.عين:12-13`; `مترجم/بيئة_التشغيل.عين:418-435`; `نواة/README.md` "`__ain_panic_hook`"); `نظام.عند_الوقف` itself is unwritten (`مكتبة/README.md:382`).

### 2.9 Facts about processes that a thread design inherits

- Every trap is `ExitProcess(3)` after one stderr line; "Nothing is unwound and no `بعدين` runs" — `04-semantics.md:82`, `:440`. Freestanding: spin on `brk`/`wfi` unless the hook is installed — `:421`.
- Stack: `SizeOfStackReserve` 8 MiB default, `مكدس = …` in `عين.حزمة` or `--مكدس=` — `04-semantics.md:420`; only the main thread is described.
- `نظام.مخصص_عمومي` is explicitly **not thread-safe**: "المخصص ده مش آمن مع الخيوط؛ عين-٠ مفيهاش خيوط أصلا" — `مكتبة/نظام.عين:11` (same line in `bootstrap/مكتبة٠/نظام.عين:11`). The `مخصص` trait's required methods take `&ده` (`07-stdlib-core.md:146-149`).
- Linux module notes that `exit` stops a thread while `exit_group` ends the process, "أول ما ييجي خيوط الفرق بيبقى الفرق بين عملية خلصت وعملية معلّقة" — `مكتبة/نظام/لينكس.عين:255-256`.
- `عداد_مرجعي[ت]` (year two) is "explicit reference counting over `تنضيف`" — `07-stdlib-core.md:174`; D-2's argument against ARC is that it "puts atomic traffic in interrupt handlers" (`roadmap-en.md:712`).
- Year-two ownership: linear moves for `تنضيف` types, opt-in destructors, a local borrow checker "inside one function", "per-module opt-in whole-signature checking with explicit region names only where elision fails; arena region tagging for `ساحة`" — `04-semantics.md:317-322`. `حط ده` becomes "a consuming move" in year two (`:52`).

---

## 3. Everything already decided or implied about targets

### 3.1 Primitive sizes and what they exclude

- `مقاس`/`فرق` are "pointer-sized (**8 on all first targets**)" and distinct from `ط٦٤`/`ص٦٤` — `04-semantics.md:11`.
- Implicit widening: "`ط٨/ط١٦/ط٣٢ → مقاس`, `ص٨/ص١٦/ص٣٢ → فرق` … (**`مقاس`/`فرق` are at least 32 bits on every target**; `ط٦٤ → مقاس` is *not* implicit because it is not lossless on a 32-bit target)" — `04-semantics.md:93`. **So 32-bit targets are anticipated by the type system; 16-bit-pointer targets (AVR, MSP430, 8051, PIC) are ruled out** unless that sentence is revised.
- `حرف` is a 32-bit scalar value; `منطقي` 1 byte; `ع٣٢/ع٦٤` IEEE 754 required (`04-semantics.md:9-15`); `ص١٢٨/ط١٢٨` reserved (`02-lexical.md:283`). Untyped integer literals default to `ص٦٤` (`02-lexical.md:90`) — on a 32-bit MCU every unannotated literal is a 64-bit value.
- `.طول`, `@حجم`, indices are `مقاس`; pointer difference is `فرق`; ranges take the unified type of their bounds — `04-semantics.md:74`.
- Endianness is never stated; the kernel parses the big-endian FDT by hand and `@اقلب_بايتات` exists (`02-lexical.md:308`).

### 3.2 Layout and ABI rules (portable by construction)

- "Default struct layout is C layout: declaration order, natural alignment, tail padding, never reordered. The same struct works for FFI, page tables, packet headers and on-disk formats with no annotation." — `04-semantics.md:365`; `@مضغوط`, `@محاذاة(ن)` (with `@محاذاة(٤٠٩٦)` page tables, `@محاذاة(٦٤)` cache-line locks as the named use cases), `@تخطيط(شفاف)`, tag rules, the `ت؟` niche, `نتيجة` as a public C ABI — `:366-372`. Bit-fields are year two (`:373`).
- "One convention per target in year one, and `@نداء(عين) == @نداء(سي)`" — `04-semantics.md:377`; per-target tables for Windows arm64 (AAPCS64 as Microsoft ships it, `x18` reserved), Windows x64, SysV x64 / Apple arm64 (varargs on the stack) — `:378-390`. SysV "later"; the roadmap says SysV becomes testable and necessary only with `ET_DYN` or object output (`roadmap-en.md:551-554`).
- `@نداء(نواة)` "is the kernel's own convention" — named, never defined (`04-semantics.md:393`).
- `بره` signatures must be FFI-safe; `نص`/slices/references/non-pointer optionals rejected at the boundary; `@تصدير` names must be ASCII or are hashed `ain_` + FNV-1a — `04-semantics.md:395-396`, `:231`.
- Spec: "On Linux/macOS the library name maps to `.so`/`.dylib`" (`04-semantics.md:392`). **Implementation:** on the static Linux target `بره` is refused by name — «لينكس: «بره» مالوش مكان في صورة ثابتة» (`مترجم/خطة-لينكس.md` «الأهداف»; `roadmap-en.md:532-533`). macOS will *require* `بره "libSystem"` (D-8). So the meaning of `بره` already varies by target.

### 3.3 Freestanding builds and the kernel contract

- "Freestanding builds (`عين ابني --بدون_نظام`) emit no entry stub; the kernel names its own entry symbol with `@تصدير @اسم("_start")` and supplies its own allocator and panic hook. Until `نظام.عند_الوقف` has installed a hook, `وقّف` and every trap spin on `brk`/`wfi`, and `اطبع` is a compile error (there is no output device)." — `04-semantics.md:421`; the `@تصدير` exception in عين-٠ (`06-bootstrap-subset.md:89`). Test contract: no entry stub, no runtime routines, no imports, only `__ain_trap` (`bootstrap/tests/test_stage1_freestanding.py:1-9`).
- Driver: `--من_غير_نظام` (alias `--بدون_نظام`), `--خام` (headerless image, first word a jump), `--أساس_الصورة` (`مترجم/سواق.عين:89-91`, `:244-251`, `:523-526`). Not yet combinable with Linux: «`--هدف لينكس-…` مع `--خام` أو `--بدون_نظام` لسه» — `مترجم/سواق.عين:810-811`. The kernel image is PE-machine-shaped (`آلة_arm64 = 0xAA64`, `مترجم/ملف_تنفيذي.عين:75-76`).
- What a kernel can use today (`نواة/README.md` «اللي المترجم بيديك»): `--خام --أساس_الصورة`, `@تصدير @اسم("_start")`, `@بدون_مقدمة`, `b`/`bl` to عين functions from `@تجميع`, `.محاذاة`, `{ن:w}` operand width, `@قسم("اسم")` (≤ 8 bytes), `@محاذاة(٢٠٤٨)` on a function, `@نداء(مقاطعة)`, `SYS` family, `msr daifset/daifclr`, `adr`/`adrp`+`:lo12:`, `__ain_panic_hook`. What it cannot: a default allocator ("المخصص الافتراضي بتاع `ذاكرة` بيلمس النظام، فنداءه غلط ترجمة هنا"), `.pdata`/debug info.
- Boot contract (QEMU `virt`, `0x40080000`, EL1, `SP = 0`, `PL011` at `0x09000000`) is recorded as measured, not read — `نواة/README.md` «عقد الإقلاع», `نواة/بداية.عين:1-12`.
- `@قسم` rule: output-section names, ≤ 8 UTF-8 bytes on every target, permissions from contents, `mixed-section` error — Arabic `docs/مواصفة/٠٤-الدلالة.md:414`; `مترجم/خطة-التجميع-المضمّن.md:339-376`; checker `مترجم/مدقق.عين:6975-7001`.

### 3.4 How per-target code is selected today — "مفيش ترجمة شرطية"

- Roadmap M9: "**No conditional compilation.** The checker binds two module names by target: `نظام.مضيف` to `نظام.ويندوز` or `نظام.لينكس`, and `نظام.نواة_لينكس` to the machine's syscall numbers and `stat` layout. `نظام`, `ذاكرة` and `نظام.ملفات` talk only to `نظام.مضيف`, so the same library source is Windows or Linux by target. The raw syscall is one `@مدمج نداء_نظام` whose body each backend writes." — `roadmap-en.md:525-528` (Arabic `docs/خريطة-الطريق.md:568-571`).
- Plan, stronger wording: "**اللغة مفيهاش `@لو_هدف` ولا أي نظير، ومش هيبقى فيها عشان لينكس.** اللي حصل هو الطريق (ب) من الخطة القديمة — حل وحدات بالهدف في المدقق" — `مترجم/خطة-لينكس.md` «المكتبة من غير ترجمة شرطية».
- Checker: "**مفيش ترجمة شرطية في اللغة**، ولا لازم يبقى فيه عشان المكتبة تشتغل على نظامين … `هات نظام.مضيف`، والاسم ده مفيش ملف بيه — هو اسم تاني لـ `نظام.ويندوز` أو `نظام.لينكس` … والشرط اللي بيخلّي ده يشتغل: الوحدتين بيقدّموا نفس سطح المضيف بنفس التواقيع (`مضيف_…`)" — `مترجم/مدقق.عين:2653-2664`; the binding itself `اربط_المضيف` `:2665-2683` (hard-codes the two aliases; `نظام.نواة_لينكس` is bound "بالآلة مش بالنظام" so a freestanding arm64 build finds it too, `:2674-2677`).
- Host surface: identical `عام دالة مضيف_…` signatures in `مكتبة/نظام/ويندوز.عين:347-572` and `مكتبة/نظام/لينكس.عين:288-447` (`مضيف_احجز مضيف_سيب مضيف_اطلع مضيف_مقبض_قياسي مضيف_افتح مضيف_موجود مضيف_امسح مضيف_اقرا مضيف_اكتب مضيف_حجم مضيف_اقفل مضيف_وسيطات مضيف_صنف_الخطأ`); consumers `مكتبة/نظام.عين:3` (`هات نظام.مضيف`). Per-machine Linux modules with "نفس الأسامي بالحرف" (`مكتبة/نظام/لينكس_arm64.عين:1-4`, `لينكس_x64.عين`); `@مدمج عام دالة نداء_نظام(رقم، أ…ز): ص٦٤` (`لينكس_arm64.عين:73-74`), with the recorded reason for a builtin over `@تجميع`: "خلفية سي مابتفهمش تجميع … ولا في مجمّع `x86-64` في المترجم أصلا" (`:24-30`).
- The compiler's own OS needs: one package module `مترجم/منصة.عين` (`:1-10`), swapped by `--تراكب <مجلد>` whose `مكتبة/` and `حزمة/` replace same-named modules (`مترجم/سواق.عين:134-136`; `مترجم/تحميل.عين:362-389`; `bootstrap/تراكب_لينكس/{حزمة/منصة.عين, مكتبة/…}`). Reason: stage 0 reads every library file, so the frozen library cannot contain Linux text (`مترجم/تحميل.عين:383`; D-13).
- Inline assembly is per-target text with no selection mechanism: "the other 16 are `@تجميع` and naked-function programs whose text *is* arm64 assembly, and they refuse by name" on x64 and C — `roadmap-en.md:501-504`.

### 3.5 How a target is named and modelled today

- CLI: `--هدف <arm64|x64|سي|لينكس-arm64|لينكس-x64|سي-لينكس-arm64|سي-لينكس-x64>` "(الافتراضي arm64)" — `مترجم/سواق.عين:229-231`; accepted aliases `linux-x64`, `لينكس_x64`, `لينكس-س٦٤`, `لينكس-أرم٦٤`, `c-linux-arm64` (`:396-415`). **Windows is the unnamed default**; there is no `ويندوز-…` spelling.
- Internal model is *not* a tuple: `الهدف: ط١٦` is the PE machine constant (`آلة_arm64 0xAA64`, `آلة_x64 0x8664` — `مترجم/ملف_تنفيذي.عين:75-76`), plus independent flags `هدف_سي`, `نظام_لينكس`, `من_غير_نظام`, `خام` (`مترجم/سواق.عين:89-103`). The doc comment records the reasoning: "`C` مش آلة … لينكس مش آلة — هو آلة **زائد** صيغة ملف **زائد** اصطلاح نداء نواة — فدي علامة جنب «الهدف» مش قيمة جواه" (`:96-103`). The checker sees `هدف_لينكس`/`هدف_x64` booleans (`مترجم/مدقق.عين:617-619`, `:2666`, `:2679`).
- `عين.حزمة` today holds only `اسم` and `نسخة` (`مترجم/عين.حزمة`); the spec gives it `مكدس` and dependency directories (`04-semantics.md:401`, `:420`; `07-stdlib-core.md:239`) — no target section anywhere.
- Glossary: "أسامي ويندوز والمعمارية (`WriteFile`، `arm64`، `PE`، `AAPCS64`)" are never translated (`docs/معجم-المصطلحات.md:7`); the glossary has **no entry** for target, host, platform, thread, atomic (checked: only "concurrency → التزامن", "runtime → وقت التشغيل / بيئة التشغيل", "freestanding → من غير نظام تحتك").

### 3.6 The C backend's role, and "no C compiler forever"

- Why not LLVM first: cannot bootstrap this machine, would hide the ABI, "a self-hosting language whose only backend is a 30-million-line C++ project has not replaced C++"; "LLVM remains a plausible *optional* backend in year three … it will never be on the bootstrap path" — `roadmap-en.md:54-69`.
- D-16 (Arabic only, `docs/خريطة-الطريق.md:754-786`): no libc, ever (D-8 restated: Windows `kernel32`, Linux raw syscalls, macOS `libSystem` "بالإجبار"); the C backend "مش مكتبة، دي طريق إقلاع" — its job is "إزاي تجيب مترجم عين على جهاز مفيهوش مترجم عين"; the alternatives listed and rejected include **cross-compilation, "بتحتاج خلفية أصلية للهدف خلاص، فما بتنفعش لمعمارية جديدة"** — i.e. the C backend is the recorded route to a *new architecture*; "the strongest argument is testing, not portability" (a second independent code generator); "مفيش معنى لتوليد `C` لنواة على المعدن، فشغل النظام محتاج توليد كود أصلي على أي حال"; never remove the C backend and stage 0 together.
- C output is **not** plain C99: checked add/sub/mul use `__builtin_*_overflow`, "so the generated C needs GCC or clang" — `roadmap-en.md:466-472`; aggregates are `unsigned char[]` accessed by IR-computed offsets (`:461-464`); runtime emitted into the same file, conditionally (`:474-477`); no headers beyond `<stdint.h>`/`<stddef.h>` (`:479`); per-OS runtime flavour with a small `__asm__` stub (`ain_sys`, `_start`) and no libc (`roadmap-en.md:540-544`, `:592-595`). A macOS flavour will need `libSystem`.
- O-1: a C toolchain "does **not** go on the bootstrap path and does **not** become a build dependency: **`عين ابني` must keep working on a machine with no C compiler, forever, and a test asserts it.**" — `roadmap-en.md:770-772`; R4: the compiler is "written entirely in عين with no C dependency" (`:30`).
- Stage plan: "Linux ELF and macOS Mach-O **via the C backend first**, SysV ABI" — `06-bootstrap-subset.md:12`; M9 heading "**Portable path first, native second** — this ordering is the whole strategy", while the status admits the native path came first "because the kernel under WSL could judge it the same day" — `roadmap-en.md:516-520`.

### 3.7 Target status and the oracles rule

- Done: Windows arm64/x64 PE; Linux arm64/x64 static `ET_EXEC` with per-section `PT_LOAD` and `PT_GNU_STACK`, `svc #0`/`syscall`; C route on Linux; DWARF 4 on Linux; fixpoints on WSL and `ainbox` (`roadmap-en.md:522-547`). Not done: SysV at a foreign boundary (needs `ET_DYN`/objects), `bootstrap-c/` + gcc-only CI, Mach-O/code signing/`libSystem` until the Mac mini (2026-09-22) (`:549-557`, `:589-590`).
- `ainbox` is "execution only … nothing needs to be installed on it — no C compiler, no Python" (`roadmap-en.md:584-587`) — the pattern for judging a new target is "build here, run there".
- Frame-chain stack walking chosen over `.pdata` because it "works on any target — Windows, Linux, **and an عين kernel**" (D-17, `docs/خريطة-الطريق.md:992-1001`).
- D-19: one multi-level IR (`مترجم/تمثيل.عين`), "والشوط الأخير بس — اختيار التعليمات والترميز — هو اللي بيفرق بين `arm64` و`x64`. أي حاجة تقدر تتعمل قبل كده لازم تتعمل قبل كده" (`docs/خريطة-الطريق.md:945-980`) — a new backend is one final lowering pass plus encoder, frame, register file, calling convention, unwind data.

---

## 4. Vocabulary to reuse or harmonise with

### 4.1 Words already carrying the meanings these topics need

| Concept | Existing word(s) and where they are used | Notes for new proposals |
|---|---|---|
| target (what code is generated for) | `هدف` — `--هدف`, `الهدف`, `هدف_سي`, `هدف_لينكس` (`مترجم/سواق.عين:96-103`; `مدقق.عين:617`), "لكل هدف" in 04 §17 | Reuse `هدف` for the whole (machine + OS + format) notion. |
| host OS surface | `مضيف` — `نظام.مضيف`, `مضيف_*` functions, "على كل مضيف" (roadmap M9) | `مضيف` = "the system under us", not the build machine. |
| machine / CPU architecture | `آلة` — `آلة_arm64`, `آلة_x64`, "بالآلة مش بالنظام" (`مدقق.عين:2676`); `معمارية` in prose only ("مش مربوط بمعمارية معينة", roadmap M0) | Architecture names stay Latin and untranslated (glossary). |
| operating system | `نظام` — module `نظام`, `نظام.ويندوز`, `نظام.لينكس`, flag `نظام_لينكس`, `--من_غير_نظام` | `نظام` also names the OS-error variant `مشكلة_ملف.نظام(كود)`. |
| kernel | `نواة` — `@نداء(نواة)`, `نظام.نواة_لينكس`, directory `نواة/`, spec `نواة.قفل_دوّار`/`نواة.امنع_المقاطعات` | **Collision:** `مكتبة/نواة.عين` is the *prelude root* ("جذر المقدمة", `مكتبة/نواة.عين:1`), and the kernel file had to be renamed `بداية.عين` for that reason (`نواة/README.md` «قواعد المشروع»). A kernel-support module cannot be called `نواة` without moving the prelude. |
| platform (what the *compiler* needs from the OS) | `منصة` — `مترجم/منصة.عين` | Package-level, not library-level. |
| overlay of modules per OS | `تراكب` — `--تراكب` | Build-tool concept, not language. |
| backend | `خلفية` — `مترجم/خلفية/…`, glossary | |
| raw image / freestanding | `خام`, `من غير نظام تحتك` (glossary), `--من_غير_نظام` | |
| file format / calling convention | `صيغة ملف`, `اصطلاح النداء` (glossary; driver comment) | |
| builtin whose body each backend writes | `@مدمج` (library-only) | The precedent for "one name, per-backend body". |
| extern / link name / export | `بره "…"`, `@اسم("…")`, `@تصدير` | |
| thread / threads | `خيط` / `خيوط` (07 §9; `مكتبة/نظام.عين:11`) | `خيط` = the handle type; `خيوط` = the module. |
| run / join / wait | `شغّل` (thread spawn **and** the CLI verb `عين شغّل`), `استنى` (join **and** `إشارة.استنى`) | Same word twice already; a proposal should keep both. |
| send / receive / close | `ابعت` / `استلم` / `اقفل` (07 §9); `ابعت` doubles as the marker trait name (04 §21) | `اقفل` is also `ملف.اقفل`, `مسودة.اقفل` (transfer ownership) — "close" in three senses. |
| lock / grab / release / guard | `قفل`, `امسك`, `سيب`, `ماسك` (07 §9); `سيب` is also allocator free and `قايمة.سيب` | "let go" is one meaning across all. |
| spinlock / IRQ mask | `قفل_دوّار`, `امنع_المقاطعات` (07 §9); `مقاطعة` in `@نداء(مقاطعة)` | |
| condition variable | `إشارة` with `نبّه`/`نبّه_الكل` (07 §9) | `إشارة` is the natural word for "signal"; sample §5 uses it as an ordinary function name (`05-samples.md:145`). |
| atomic | `ذرّي`, `@ذرّي_اقرا/اكتب/زوّد/بدّل_لو`, `ذرّي[ت]` | `زوّد` = fetch-add; `بدّل_لو` = CAS ("swap if"). |
| memory ordering | `ترتيب` argument; values `مرتاح اكتساب إطلاق متتابع` (04 §21) | **Collision:** prelude enum `ترتيب { يا أصغر يا مساوي يا أكبر }` (`07-stdlib-core.md:13`; `مكتبة/نواة.عين:23`). |
| fence | `@حاجز(قراءة|كتابة|كامل|مترجم)` | Implemented on all backends. |
| structured thread scope | `خيوط.مجموعة(ف)` (07 §9) | **Collision:** `مجموعة[ت]` is the hash set (`07-stdlib-core.md:122`). |
| marker traits | `ابعت`/`شارك` (04 §21) | Verbs, unlike the other trait names which are adjectives/nouns (`مطبوع`, `متساوي`, `نسخ`). |
| by-value capture | `ياخد(…)` | |
| panic hook / stop / exit | `عند_الوقف`, `وقّف`, `اطلع`, `__ain_panic_hook`, `__ain_trap` | |
| box / refcount | `صندوق[ت]`, `عداد_مرجعي[ت]` | |
| time / sleep | `وقت.دلوقتي()`, `وقت.نام(ملي)` | |
| thread error | `مشكلة_خيط` (named in 07 §9, undefined) | Follows `مشكلة_…`. |
| CLI verbs | `ابني شغّل اختبر افحص نسّق وثّق`; proposed `زوّد نزّل اربط` (roadmap M10, "proposed verbs, not in the specification") | New verbs are marked "proposed" until the spec has them. |

### 4.2 The form a proposal should take (so it reads like the existing decisions)

1. **A keyword row**: `Keyword | Translit. | Literal meaning | Programming meaning | Rationale / rejected` — rationale is a sentence a Cairene says ("`لو دايرة يبقى مساحتها…` is the Egyptian consequence particle"); rejected alternatives each with a category reason (MSA / noun-not-speech / collides with a common identifier / calque / two words / gender agreement / tatweel / reads as something else / already used for X). Contextual keywords are preferred to reserved ones when the word is a common name (`على`/`علي` precedent).
2. **An attribute**: `@` + Egyptian word, negation by `مش`/`بدون`, arguments limited to identifiers or `STRING` literals, feminine if it describes a `دالة`, Latin inside strings; listed in 02 §9.5 with a one-line meaning and in 04 with semantics; stated per target where it differs (the `@نداء(مقاطعة)` paragraph is the template).
3. **A library item**: noun for a type, imperative for an action, present-tense for a predicate, `جديد` constructor taking `مخ` first when it allocates, error type `مشكلة_…`, "Reads as" column with the spoken phrase (`"ابعتلي وأنا هستلم"`), kernel counterpart named in the same sentence.
4. **A roadmap decision**: `D-n — title` with «اتقرر (date)», the alternatives considered and the one measured reason each was rejected, "اللي بيغيّر القرار ده" (what would reopen it); open items as `O-n` with a recommendation and "decide at Mk".
5. **The written case** R-7 asks for must answer "would the compiler itself be shorter with this?" and name the oracle that will judge it (D-18).

---

## 5. Gaps — what these topics need that the spec has not decided

### 5.1 Conditional compilation / target selection

- **G-C1 No name or identity for a target.** The CLI strings (`لينكس-arm64` …) are not in the spec; the internal model is a PE machine number plus three booleans (`مترجم/سواق.عين:89-103`); Windows is implicit. Nothing says how a target is spelled in source, in `عين.حزمة`, or in a diagnostic, nor whether Latin (`arm64`) inside Arabic identifiers is acceptable (01 §5.2 says Latin belongs in strings).
- **G-C2 No target "features".** Word size, endianness, FPU/SIMD presence, atomic widths, MMU, OS-or-freestanding are never exposed to source; `@حجم(مقاس)` is the only indirect probe. `مقاس ≥ 32` is stated, `8 on first targets` is stated, nothing for 32-bit codegen exists.
- **G-C3 Selection mechanism is two hard-coded aliases in the checker** (`نظام.مضيف`, `نظام.نواة_لينكس`; `مترجم/مدقق.عين:2665-2683`). User code and third-party packages cannot declare "this import resolves per target"; the compiler's own case is handled outside the language by `--تراكب`. The spec is silent; the roadmap/plan/checker record a strong precedent *against* `@لو_هدف` and *for* module binding with a shared surface — a proposal must either extend that precedent (declarative per-target module maps, a checked common surface) or make the R-7 written case for something else.
- **G-C4 No precedent for per-target items smaller than a module** — a constant, a struct layout (`stat` was solved by a whole module per machine), a single `@تجميع` block, a `بره` block that exists only on one OS (`بره` is refused on static Linux and mandatory on macOS).
- **G-C5 `عين.حزمة` has no target, feature or dependency-per-target section**; the spec lists only `مكدس` and dependency directories.
- **G-C6 Diagnostics for code that is not compiled for this target** (whole-program compilation type-checks everything loaded; with binding-by-name both host modules are loaded and checked every build — `مترجم/مدقق.عين:2657-2659`). Whether unselected per-target code is checked, ignored, or must still parse is undecided.
- **G-C7 The C backend needs GCC/clang extensions** (`__builtin_*_overflow`) — a vendor MCU compiler (SDCC, IAR, Keil, XC8) is not a supported consumer of `عين.c`; and D-16 says C generation "مالوش معنى" for a bare-metal kernel — for *the project's* OS. Whether a bare-metal, no-OS C flavour (no `_start`, no `ain_sys`) is in scope is undecided.
- **G-C8 `@تجميع` text is arm64-only and refuses elsewhere**; there is no x64 assembler in the compiler (`مكتبة/نظام/لينكس_arm64.عين:24-30`), and no way to write two bodies for one function.

### 5.2 Threads

- **G-T1 Thread stack and handle allocation vs "every allocation names its allocator".** `خيوط.شغّل(ف)` and `خيوط.قفل.جديد()` take no `مخ` (07 §9) while `قناة[ت].جديد(مخ، سعة)` does; who owns the stack, its size (`--مكدس` is process-level), guard pages, and the freestanding case (no `CreateThread`) are unspecified.
- **G-T2 `مشكلة_خيط`, the closure's signature and return** (`دالة()` returning `فاضي`? a value returned through `استنى`?), detach, thread ids/names, `خيط.استنى(ده)` by-value receiver semantics, what happens if a `خيط` is dropped without `استنى` (year one has no destructors).
- **G-T3 `ابعت`/`شارك` marker traits**: what implements them (auto-derived? `@اشتق(ابعت)`?), how they interact with `ياخد` copies vs year-two moves, whether a struct holding `&ت` or `*ت` is `ابعت`, and their check site being a library function (`خيوط.شغّل`) rather than a language rule.
- **G-T4 Allocator thread-safety contract.** `نظام.مخصص_عمومي` is not thread-safe (`مكتبة/نظام.عين:11`); `مخصص` methods take `&ده`; nothing says whether allocators are per-thread, locked, or `شارك`.
- **G-T5 Traps and `وقّف` in a non-main thread.** Today every trap is `ExitProcess(3)` (process-wide, no unwinding, no `بعدين`); `نظام.اطلع` runs no deferred statements; `exit` vs `exit_group` noted only in a comment (`مكتبة/نظام/لينكس.عين:255-256`). Cancellation, timeouts (`استنى` with a deadline, `نام`), and interruption are absent everywhere.
- **G-T6 `@محلي_للخيط` semantics**: constant initializer only? allowed types? freestanding (which register, `TPIDR_EL0`/`x18`-adjacent on Windows arm64)? interaction with `عام(قراءة)`, with the C backend (`_Thread_local` needs a runtime), and with `@قسم`.
- **G-T7 Atomics surface details**: the `ترتيب` parameter name collides with the prelude enum `ترتيب`; whether the orderings are identifiers, a prelude union, or attribute-like tokens; which widths (`ط٨`…`ط٦٤`, `مقاس`, pointers; 128-bit?); CAS on `منطقي`/`حرف`; fence-vs-ordering equivalences; the C11 claim "no more and no less" versus the `@حاجز` set (no `seq_cst` fence, no `consume`); x64 and C lowering are unimplemented (§2.7).
- **G-T8 Kernel counterparts** are names only: `نواة.قفل_دوّار`, `نواة.امنع_المقاطعات`, `@نداء(نواة)`; the `نواة` module name is taken by the prelude root (§4.1); how a kernel provides `خيوط.شغّل` (its own scheduler, outside the language) is not described; `@نداء(مقاطعة)` on x64 and `إطار_مقاطعة` are specified but unimplemented.
- **G-T9 `async`** is one sentence (compile-time state machine, user executors); no syntax, no keyword, no relation to closures or `ياخد`.
- **G-T10 Structured scope `خيوط.مجموعة(ف)`** collides with `مجموعة[ت]` (hash set) and has no signature.
- **G-T11 Year-two interaction**: by-reference captures are frame-bound by a *syntactic* check; a scoped-thread API (join before scope exit) is the classic case where by-reference capture is sound but the current rule forbids it outright ("passing it to a thread is a compile error").

### 5.3 Target breadth

- **G-B1 Sub-32-bit and 32-bit targets**: 16-bit pointers are excluded by `04-semantics.md:93`; 32-bit is anticipated but the ABI tables, `ص٦٤` literal default, `SizeOfStackReserve`, the trap routine (`WriteFile`), and every backend are 64-bit. No decision on soft-float, on `ع٦٤` on FPU-less cores, on Thumb, on RISC-V, on Xtensa.
- **G-B2 Object files and linking**: only whole images (PE, static `ET_EXEC`, raw); no `.o`/`.obj`/`.a`, no `ld` invocation, no `ET_DYN`, so no linking against vendor SDKs (HALs, BSPs) or CMSIS — and no SysV at a foreign boundary until then (`roadmap-en.md:551-554`).
- **G-B3 Dynamic linking on Linux** contradicts the current static-only target (spec 04 §17 promises `.so` mapping; implementation refuses `بره`).
- **G-B4 macOS** is parked on hardware (D-18 logic); `libSystem` via `بره` is decided.
- **G-B5 Endianness** never stated as a language rule.
- **G-B6 Managed targets (WASM/JVM/.NET)** are not mentioned anywhere. What already conflicts with them: "No VM" as a language goal (`01-overview.md:19`), the exposed-address provenance model and integer↔pointer casts (`04-semantics.md:361`), `@فسّر`, `@تجميع`, C-layout/ABI tables as public ABI (`:371`), Arabic symbols in the image's symbol table (`:231`), traps as `ExitProcess(3)` with a stderr line, `مقاس` = 32 on wasm32 (allowed by `:93`), no threads without host support. Nothing forbids a *WASM* backend per se; JVM/.NET would need a runtime the goals exclude.
- **G-B7 Per-target testing rule**: the project's own gate (D-18, `ainbox` "execution only", kernel "بالتجربة مش بالقراية") means each new target needs a runnable oracle (QEMU machine, board, or a foreign reader) — nowhere written as a policy for *adding* targets, but consistently applied.
- **G-B8 The C backend as the route to a new architecture** (D-16) versus "no C for bare metal" (same D-16) and "GCC/clang only" (M8) — the design has to say which of the three applies to a microcontroller.

---

## 6. One-page checklist for the design phase

1. Any syntax: Egyptian, spoken-aloud test, one keyword per construct, rationale/rejected column, 41-count implications, no arrows, `[ ]` generics, Latin only in strings, attribute args are identifiers/`STRING` only, negation `مش`/`بدون`.
2. Any mechanism: no macros, no runtime, no scheduler, no hidden allocation (`مخ` in every allocating signature), deterministic across directory order, whole-program.
3. Threads: intrinsics + C11 model + year-two library names are fixed; `ياخد` by-value is the thread capture rule; data races unchecked in year one; `ابعت`/`شارك` checked at `خيوط.شغّل`; async = compile-time state machine with user executors; kernels get the same names over spinlocks/IRQ masking.
4. Targets: `مقاس ≥ 32`, C layout default, one convention per target with `@نداء(عين)==@نداء(سي)`, `@نداء(مقاطعة)` per target, `@قسم` ≤ 8 bytes everywhere, no CRT/libc anywhere, freestanding via `--من_غير_نظام` + `_start` + own allocator + panic hook, `عين ابني` with no C compiler forever, LLVM never on the bootstrap path, C backend = bootstrap route + second oracle, per-target code by module binding with a shared `مضيف_*` surface — "مفيش ترجمة شرطية في اللغة" is the recorded position to extend or argue against.
5. Vocabulary: `هدف مضيف آلة نظام نواة منصة خيط/خيوط شغّل استنى ابعت/استلم امسك/سيب/ماسك قفل إشارة ذرّي حاجز مقاطعة عند_الوقف` — and the four collisions to resolve: `نواة` (prelude root vs kernel), `ترتيب` (ordering enum vs atomic ordering), `مجموعة` (hash set vs thread scope), `إشارة` (cond var vs signal).
