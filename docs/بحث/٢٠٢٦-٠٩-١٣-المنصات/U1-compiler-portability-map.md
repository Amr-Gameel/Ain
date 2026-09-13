# U1 — Compiler portability map

*What the عين compiler and library assume about the target today, and every mechanism that already selects by target. Written for the design phase of (a) conditional compilation for cross-platform code, (b) new CPU targets (32-bit Cortex-M / RV32), (c) new OS targets (macOS). All claims carry `file:line`; nothing in the repo was modified.*

Repo: `C:\Users\amrsh\Documents\Ain` at commit `e2ad8a8`. Line numbers are from that state.

---

## 0. Summary in one paragraph

There is exactly one "target" object in the compiler and it is not an object: it is **four booleans and one `ط١٦` machine id** on the driver's `خيارات` struct (`مترجم/سواق.عين:95-103`, `:89`, `:98`, `:103`), fanned out by hand into the checker (`م.بدون_نظام`, `م.هدف_لينكس`, `م.هدف_x64` — `سواق.عين:851-853`), the program (`ب.من_غير_نظام` — `:847`), the generator (`مو.لينكس`, `مو.الهدف` — `:928-929`), the C emitter (`مط.لينكس` — `:893`) and the two runtimes (`ب.لينكس` — `:658`, `تشغيل.اطلّع_الكود_لـ(…, مو.لينكس)` — `:651`). The library never sees a flag: it sees **two module aliases** the checker binds by target — `نظام.مضيف` → `نظام.ويندوز`|`نظام.لينكس` and `نظام.نواة_لينكس` → `نظام.لينكس_arm64`|`نظام.لينكس_x64` (`مترجم/مدقق.عين:2665-2684`) — plus one `@مدمج` whose body each backend writes itself (`نداء_نظام`, `مترجم/مولّد.عين:1170-1195`, `مترجم/خلفية/سي.عين:2945-2949`). The compiler's own OS needs live in one package module replaced wholesale by `--تراكب` (`مترجم/منصة.عين` ↔ `bootstrap/تراكب_لينكس/حزمة/منصة.عين`). Pointer size is a compile-time constant `٨` (`مترجم/أنواع.عين:133-134`), `مقاس`/`فرق` are registered as 64-bit integers (`أنواع.عين:486-487`), every object writer is little-endian by construction, and `@تجميع` is assembled **as A64 in the checker regardless of target** (`مدقق.عين:10560-10566`), which the x64 generator and the C backend then reject at emission time (`مولّد.عين:1790-1794`, `سي.عين:5165`). The spec already promised 32-bit targets (`docs/مواصفة/٠٤-الدلالة.md:11`, `:93`) and the checker's implicit-widening table honours that promise (`مدقق.عين:6397-6425`); the type table does not.

---

## 1. Every existing target-selection mechanism

| # | Mechanism | Where | Granularity | What it can express | What it cannot express | Unselected alternative type-checked? |
|---|---|---|---|---|---|---|
| M1 | `--هدف` string → `خيارات.الهدف` (`ط١٦` PE machine id) + `هدف_سي` + `نظام_لينكس` | `سواق.عين:388-417` (parse), `:95-103` (fields), `:229-231` (help) | whole build | 7 spellings of {arm64, x64} × {Windows PE, Linux ELF, C99} | any 32-bit machine, any OS other than Windows/Linux, endianness, ABI variant, CPU features; `--هدف` is silently **not propagated** by the `شغّل` and `اختبر` verbs (`سواق.عين:1827-1837`, `:2006-2015` copy `التراكب`, `من_غير_نظام`, `أساس_الصورة` but not `الهدف`/`نظام_لينكس`/`هدف_سي`) | n/a (driver) |
| M2 | `--من_غير_نظام` / `--بدون_نظام` / `--freestanding` → `خيارات.من_غير_نظام`; `--خام` implies it (`:553-558`) | `سواق.عين:523-527`, `:553-558` | whole build | "no OS under me": no start stub, no runtime routines, no imports, `اطبع` is a compile error (`مدقق.عين:12716-12723`), `بره` is a compile error (`مدقق.عين:5436-5442`), unreached library functions are skipped by the diagnostics pass (`مدقق.عين:6094-6103`) | which board/SoC, which arch (raw path is arm64-only — see M9), what the panic hook looks like beyond the `__ain_panic_hook` slot (`بيئة_التشغيل.عين:454`) | library modules still loaded; their unreached bodies are **not** checked in this mode (`مدقق.عين:6099-6102`) |
| M3 | Module aliasing by OS: `نظام.مضيف` → `نظام.ويندوز` or `نظام.لينكس` | `مدقق.عين:2653-2672` (`اربط_المضيف`), called from `لمّ` at `:2195` after all modules are registered | one alias, whole build | same-surface substitution of a whole module (`مضيف_احجز`, `مضيف_افتح`, `مضيف_وسيطات`, … — `مكتبة/نظام/لينكس.عين:288-465`, `مكتبة/نظام/ويندوز.عين:347-572`; shared record `وسيطات_مضيف` defined twice, `ويندوز.عين:473`, `لينكس.عين:412`) | anything finer than a module; the surface is enforced only by "same names, same signatures, by convention" (doc at `مدقق.عين:2661-2664`) — nothing checks the two modules actually agree | **yes, always**: the whole `مكتبة/` directory is swept and every file is loaded and checked in every build (`مترجم/تحميل.عين:405-420`); only `بره` slots that are actually referenced are refused, lazily, at codegen on Linux (`مولّد.عين:5973-5985`) |
| M4 | Module aliasing by machine: `نظام.نواة_لينكس` → `نظام.لينكس_arm64` or `نظام.لينكس_x64` | `مدقق.عين:2673-2684` keyed on `هدف_x64` | one alias | per-arch syscall numbers (`لينكس_arm64.عين:42-61` vs `لينكس_x64.عين:21-40`), `O_DIRECTORY` (`:64` / `:43`), `struct stat` layout (`:105-109` / `:88-93`) | any third arch; the alias is bound even on Windows builds (harmless, it is just an alias) | yes, both files always loaded and checked |
| M5 | `@مدمج` — declared without a body in library source; each backend emits the body | declaration `مكتبة/نظام/لينكس_arm64.عين:74-76`, `لينكس_x64.عين:53-55`, `مكتبة/ذاكرة.عين:95-101` (`صفّر`, `قارن`, also `انسخ`, `املا`, `جذر`); dispatch `مولّد.عين:133-140`, `:1141-1148`; bodies arm64 `:1160-1163`, `:1188-1195`, `:1223-1249`; x64 `:1156-1159`, `:1171-1187`, `:1201-1221`; C `سي.عين:2891-2964` | one function | arch/OS-specific machine code for a fixed, compiler-known name list (`انسخ املا صفّر قارن جذر نداء_نظام`); restricted to the stdlib (`مدقق.عين:1209`: «`@مدمج` مسموح بس في مكتبة عين-٠ نفسها») | user-defined per-arch bodies; the name list is closed and lives in the compiler | the "alternatives" are compiler code, so always compiled; unknown names fail at codegen: «`@مدمج` مش معروفة» (`مولّد.عين:1203`, `:1226`) |
| M6 | `--تراكب <dir>` — file-level replacement of `مكتبة/` and `حزمة/` modules by same relative path; extra files become extra library modules | `تحميل.عين:362-437` (`بديل_التراكب`, `حمّل_بتراكب`), `سواق.عين:824-829`; content `bootstrap/تراكب_لينكس/{حزمة/منصة.عين, مكتبة/نظام.عين, مكتبة/ذاكرة.عين, مكتبة/نظام/ملفات.عين, مكتبة/نظام/لينكس*.عين}` | whole file | swapping the compiler's own OS layer (`مترجم/منصة.عين` Windows ↔ overlay Linux, same names and signatures by convention, `منصة.عين:9-11`) and giving the frozen stage-0 library (`bootstrap/مكتبة٠`, which has no `لينكس.عين` — `ls bootstrap/مكتبة٠/نظام` = `ملفات.عين ويندوز.عين`) a Linux face | anything below file granularity; the two `منصة.عين` files are 357 vs 343 lines with **no** shared interface declaration | **no** — the replaced file is never loaded in that build; the overlay's library files are `مكتبة٠`-shaped (struct `مخصص` with `سياق`, `diff` shows) and diverge from `مكتبة/` |
| M7 | C emitter `#if defined(__aarch64__) / __x86_64__` in generated text | `سي.عين:803-813` (`ain_sys`, `_start`, syscall numbers), `:1818-1822` (fences) | per emitted stub | letting one `.c` file build on two arches | a third arch (the `#else` branch at `:813` silently assumes x86-64 numbers); Windows vs Linux is chosen at emit time (`سي.عين:799`, `:830`), not by `#if` | the unselected `__asm__` branch is skipped by the C preprocessor, never compiled |
| M8 | Generator per-machine dispatch `ده.الهدف == تنفيذي.آلة_x64` / `على_٦٤()` | 17 sites in `مولّد.عين` (`:958`, `:985`, `:1064`…`:1507`), `على_٦٤()` at `:1719` used **90** times; runtime split `سواق.عين:649-651`, `:691-693`; DWARF `:1038`; ELF machine `:1088-1089`; PE machine `ملف_تنفيذي.عين:75-76` | per instruction-selection site | two code paths per site, hand-duplicated | a third machine — every site is a two-way `لو`; the arm64 branch is the fall-through default | both branches are compiler code; the x64 branch refuses any arm64 word that leaks: «x64: تعليمة arm64 في الاختيار» (`مولّد.عين:1770-1794`) |
| M9 | Raw image (`--خام --أساس_الصورة N`) for kernels | `سواق.عين:973-991`; `تنفيذي.اربط_خام(&د، كعب_القفز_arm64)` at `:987`; jump stub `:783-785` = `مرمّز.افرع` | whole image | position-fixed flat binary, arm64 `b _start` at offset 0 | any other arch (the stub is an A64 `B`); Linux + raw is refused at `:810-813` | n/a |
| M10 | Runtime hooks: `خطاف_البيئة` vs `خطاف_البيئة_من_غير_نظام`, `خطاف_البداية` vs none | `سواق.عين:645-659`, `:667-683`, `:689-695`, wired at `:946-952` | whole build | with-OS vs no-OS runtime; Windows vs Linux inside `بيئة_التشغيل.عين:487-493`, `:509-511` (`ب.لينكس`) and `تشغيل_س٦٤.عين:597-603` | a third OS: `بيئة` has one boolean `لينكس` (`بيئة_التشغيل.عين:367`); Windows is the else-branch | compiler code |
| M11 | Test harness routing | `bootstrap/tests/test_linux_corpus.py:7-9` (`--هدف arm64` reference vs `--هدف لينكس-*` executed under WSL / `ainbox`), `test_stage1_freestanding.py:174` (`--بدون_نظام`), `test_kernel_qemu.py:90` and `نواة/اعمل.sh:41-43` (`--خام --أساس_الصورة 1074266112`) | per test | one target per test file | matrix of targets × sources | n/a |

**What does not exist** (grep-verified): no `@لو_هدف`/`#if`-like construct in the language (doc at `مدقق.عين:2655`, `مترجم/خطة-لينكس.md:26-27`, `docs/خريطة-الطريق.md:568`); no `@محلي_للخيط` implementation anywhere in `مترجم/` (only in the spec, `docs/مواصفة/٠٤-الدلالة.md:413`, `٠٢-البنية-اللفظية.md:296`); no atomics intrinsics (`ذرّي*` promised by `٠٤-الدلالة.md:464-467`, zero hits in `مدقق.عين`, `مولّد.عين`, `سي.عين`, `تمثيل.عين`); no threads (`مكتبة/نظام.عين:14`: «المخصص ده مش آمن مع الخيوط؛ عين-٠ مفيهاش خيوط أصلا»).

---

## 2. Hard-coded assumptions, by layer

Legend: **[64]** pointer/word is 8 bytes; **[LE]** little-endian; **[OS]** OS name baked in; **[A64]** arm64-only; **[X64]** x64-only; **[2way]** exactly-two-alternatives structure.

### 2.1 Front end (lexer, parser, source map)
- Nothing arch- or OS-specific found. The only width-related front-end fact is the *semantic* default for untyped literals, `نوعه_الافتراضي` → `ت_ص٦٤`/`ت_ع٦٤` (`أنواع.عين:1006-1010`), which the spec fixes (`٠٢ §٣`) independent of target.

### 2.2 Types & checker (`مترجم/أنواع.عين`, `مترجم/مدقق.عين`)
- **[64]** `عام ثابت حجم_المؤشر: مقاس = ٨` and `محاذاة_المؤشر = ٨` with the comment «المؤشر ٨ بايت على كل هدف في السنة الأولى» — `أنواع.عين:133-134`; used at `:1053` (`نص`/slice = `٢ * حجم_المؤشر`) and `:1056` (pointer, reference, function pointer).
- **[64]** `مقاس` and `فرق` registered as 64-bit integers: `ده.صحيح_جاهز("مقاس"، ٦٤، غلط)`, `("فرق"، ٦٤، صح)` — `أنواع.عين:486-487`. Every `احسب_الترتيب` for integers divides `البتات` by 8 (`:1044-1046`), so this single registration is what makes `مقاس` 8 bytes everywhere downstream.
- **[64]** `@حجم`/`@محاذاة`/`@إزاحة` fold to `ت_مقاس` constants at check time (`مدقق.عين:4693-4697`, `:4715`) — layouts are decided in the checker, before any backend sees the program. Correct for a target-aware checker; wrong if one checker output were reused across targets.
- Pointer↔`مقاس` casts are the only integer↔pointer casts allowed (`مدقق.عين:8836-8843`): consistent with `مقاس` = pointer size, so it survives a 32-bit target *if* `مقاس` is re-registered.
- **Already 32-bit-safe**: the implicit widening table `يتوسع` does **not** admit `ط٦٤ → مقاس` (`مدقق.عين:6397-6425`), exactly as `٠٤-الدلالة.md:93` demands «`مقاس`/`فرق` على الأقل ٣٢ بت على كل هدف؛ و`ط٦٤ → مقاس` مش تلقائي».
- **[A64]** `@تجميع` is assembled to A64 words **in the checker**, unconditionally: doc «كل معامل دلوقتي **٦٤ بت** (`X`)» `مدقق.عين:10461`; register allocation `x0`–`x17` `:10525-10535`; `تج.جمّع(...)` `:10562-10566`; words stored as resolution steps `:10608-10636`. There is no target parameter on `تجميع.عين` (0 hits for `x64`/`هدف`); the module's header declares itself A64 (`تجميع.عين:1-5`) and encodes the Windows reservation of `x18` (`:59`).
- **[A64]** `@نداء(مقاطعة)` validation is arch-neutral in wording (`مدقق.عين:7050-7070`) but its only implementation is arm64 (see 2.5).
- **[OS]** Runtime imports are requested from a hard-coded module path `"نظام.ويندوز"` — `استيرادات_وقت_التشغيل` → `مسار_ويندوز()` `مدقق.عين:6230-6241` (`WriteFile`, `IsDebuggerPresent`, `ExitProcess`). On Linux they are dropped later by the generator (`مولّد.عين:9783-9786`), not by the checker.
- **[OS][2way]** `اربط_المضيف` — `"نظام.ويندوز"` default, `"نظام.لينكس"` if `هدف_لينكس` (`مدقق.عين:2666-2667`); `"نظام.لينكس_arm64"` default, `"نظام.لينكس_x64"` if `هدف_x64` (`:2677-2678`). A third OS or arch has no slot.
- Checker fields carrying the target: `بدون_نظام` (`:609`), `مقتطف` (`:616`), `هدف_لينكس` (`:618`), `هدف_x64` (`:620`).
- `@مدمج` allowed only in the library (`مدقق.عين:1209`).

### 2.3 IR build & lowering (`بناء_تمثيل.عين`, `خفض.عين`, `تمثيل.عين`)
- **[64]** Pointer-word payloads hard-coded as `٨`: `ز.الحمولة = ٨` for the second word of a slice/`نص` in `لكل` (`بناء_تمثيل.عين:788`), trait-table slot (`:2234`), slicing (`:3127`), and `:3189`, `:3447`. These are "advance by one pointer" offsets written as the literal 8.
- `خفض.عين` is target-neutral (only control lowering, `خفض.عين:1-20`; no hits for `٨`, `x64`, `لينكس`).
- IR node kinds `ع_نداء_مدمج` / `ع_حقل_مدمج` (`تمثيل.عين:270`, `:233`) carry builtins through to backends unlowered; each backend re-derives what they mean.

### 2.4 Generators — arm64 (`مولّد.عين`, `مرمّز.عين`, `مجمّع.عين`, `بيئة_التشغيل.عين`)
- **[A64]** `مرمّز.عين:1-4`: «بيحوّل تعليمة AArch64 (A64، ARMv8.0-A) لكلمة ٣٢ بت واحدة … بترتيب البايت الصغير الأول».
- **[LE]** `مجمّع.عين:2`, `:455-458`, `:490`, `:551-554`, `:968-971`: every word/immediate is written byte-by-byte little-endian; no endianness parameter exists.
- **[A64][OS]** `بيئة_التشغيل.عين:8-12`: «كل حاجة هنا ماشية على اصطلاح النداء بتاع ويندوز على arm64 … x18 عمرنا ما نلمسه»; Windows `kernel32` routines are the default, Linux is `لو ب.لينكس` (`:487-493`, `:509-511`); Linux syscall numbers are a **second copy** of the arm64 table (`:1110-1114`: `لينكس_read = ٦٣`, …) independent of `مكتبة/نظام/لينكس_arm64.عين:42-61`.
- **[A64]** Interrupt prologue/epilogue save 31 GPRs + `ELR_EL1`/`SPSR_EL1` and end with `eret` — `مولّد.عين:3312-3361`, fixed 272-byte context (`:3325`), `mrs`/`msr` system-register encodings (`:3337-3338`, `:3351-3352`). On x64 the same code path is taken (`:2118-2121`) and fails through `رفض_arm64` with the misleading message «x64: تعليمة arm64 في الاختيار» (`:1770-1794`).
- **[A64]** `@حاجز` → `DMB` options (`:8840-8844`); x64 branch → `lfence/sfence/mfence` (`:8834-8839`).
- **[A64]** Trap = `brk #0xA1A` (`بيئة_التشغيل.عين:93`, `:443`); freestanding trap loops on `brk`/`wfi` (`:428-448`); panic hook slot name `__ain_panic_hook` (`:454`).
- **[64]** Global data alignment floor `لو م < ٨ { م = ٨ }` (`مولّد.عين:785`); trap-message table entries «١٦ بايت للمدخل» (`بيئة_التشغيل.عين:41`).
- **[2way]** `الهدف: ط١٦` is the PE machine id reused as the generator's notion of machine (`مولّد.عين:493-495`); `لينكس: منطقي` (`:481`).
- Symbol-name divergence per machine inside one generator: `:958` (hash routine), `:985` (utf8 routine).
- Fix-ups are a string-keyed dispatcher misnamed `صحّح_arm64` (`مولّد.عين:9414-9440`: `"PAGE21"`, `"LO12"`, `"BRANCH26"`, `"REL32"`, `"RVA32"`, `"LO12_LDR_*"`); the ELF path installs it for both machines (`سواق.عين:1091`).

### 2.5 Generators — x64 (`خلفية/*.عين`)
- **[X64][OS]** `اصطلاح_س٦٤.عين:1-30`: Windows-x64 convention only (`rcx rdx r8 r9`, 32-byte shadow space, aggregates by value only at 1/2/4/8 bytes); `تشغيل_س٦٤.عين:19-24` same; Linux entry differs only in stack frame size (`:392-400`) and three syscall routines (`:628-640`, second copy of x64 syscall numbers `write=1`, `exit_group=231`).
- **[X64]** `تنسيق_س٦٤.عين:1-8` — formatting routines re-implemented for x64 with «نفس الأسامي ونفس العقود».
- Trap on x64: `فخ_الآن_٦٤` loads the trap index into `rcx` and calls `__ain_trap` (`مولّد.عين:7173-7179`); the routine exits with code 3 (`تشغيل_س٦٤.عين:40-41`).
- No SysV ABI anywhere (recorded as deliberate: `خطة-لينكس.md:99-104`, `خريطة-الطريق.md:583-587`).

### 2.6 C backend (`خلفية/سي.عين`)
- **[64]** Type map: pointers/references/function pointers → `unsigned char*` (`سي.عين:452-454`), and all address arithmetic goes through `(uintptr_t)`/`int64_t` (`:659`, `:822`, `:1398`, `:1861`, `:2012`); loads of the pointer word are `ain_ld(s, 8, 0)` and `ain_ld(s + 8, 8, 0)` (`:659`, `:1073-1074`); `مقاس` becomes `uint64_t` because it arrives as a 64-bit integer record (`:477-484`). A 32-bit C target would compile but with the wrong `مقاس`/layout.
- **[A64|X64][2way]** Header stubs assume exactly two arches: `#if defined(__aarch64__) … #elif defined(__x86_64__)` (`:803-810`), and syscall numbers `#if defined(__aarch64__) … #else` (`:811-817`) — any third arch silently takes the x86-64 numbers.
- **[OS][2way]** `لو ده.لينكس { … } والا { __declspec(dllimport) … kernel32 }` (`:799-833`); Linux runtime is `-nostdlib -static`, no `libc` (`:797-798`).
- **Silent no-ops**: functions flagged `مقاطعة`, `القسم`, `مصدّر`/`اسم_التصدير` are never consulted in `سي.عين` (0 hits for `.مقاطعة`, `.القسم`, `.مصدّر`, `اسم_التصدير`), so `@نداء(مقاطعة)`, `@قسم`, `@تصدير` are dropped without a message; only `@بدون_مقدمة` (`:3275-3277`) and `@تجميع` (`:5165`) are refused by name. This is the "silent no-op" pattern the memory notes warn about (`ain-kernel-blockers.md`).
- `@حاجز` → one-line `__asm__` stubs per arch (`:1812-1828`).
- `@مدمج نداء_نظام` → `return ain_sys(...)` (`:2945-2949`).

### 2.7 File writers (`ملف_تنفيذي.عين`, `ملف_إلف.عين`, `دوارف.عين`)
- **[64][LE]** PE32+ only: magic `0x20B` (`ملف_تنفيذي.عين:103`), machines `0x8664`/`0xAA64` (`:75-76`), per-machine characteristics (`:86-88`, `:95-96`), default base `0x1_4000_0000` (`:151`), little-endian `ضيف_ط١٦/٣٢/٦٤` (`:331-347`), relocation kind `PE_DIR64` = "store a 64-bit absolute address" (`:168-170`).
- **[64]** ELF64 only: `ELFCLASS64` (`ملف_إلف.عين:87`), machines `EM_AARCH64`/`EM_X86_64` (`:82-83`), machine guard `:579`, `مطلق٦٤` absolute-64 relocations for data pointers, trait tables and DWARF addresses (`:158`, 10 sites; `دوارف.عين` 1 site; `سواق.عين:1138`).
- **[2way]** `اربط_لينكس`: `إ.الآلة = إلف.آلة_arm64; لو د.الآلة == تنفيذي.آلة_x64 { … }` (`سواق.عين:1088-1089`).
- DWARF `أصغر_تعليمة = ١` only on x64, default (4) otherwise (`سواق.عين:1038`); DWARF refused unless Linux (`:919-923`); `.pdata` only when not Linux (`:927`).
- `@تصدير` is dropped on ELF («`@تصدير` مالوش معنى في صورة تنفيذية ثابتة», `سواق.عين:1021-1022`).

### 2.8 Library (`مكتبة/`)
- **[OS][2way]** `مكتبة/نظام/لينكس.عين:1-8` explicitly scopes itself out of macOS («ماك حكاية تانية — هناك `libSystem` إجبارية»).
- **[OS]** `مكتبة/نص.عين:6` imports `نظام.ويندوز` **directly** (not `نظام.مضيف`) for the UTF-16 helpers (`:326`, `:328`, `:376`, `:378`). They are pure code (`ويندوز.عين:180-240`, no `kernel32` call), so it works on Linux only because every library file is always loaded — but it is an OS-name leak in a core module.
- **[OS]** `منصة.عين` (the compiler's own OS layer) is Windows by content: `هات نظام.ويندوز باسم ون` (`:13`), `فاصل_المسار = "\\"` (`:16`), `امتداد_تنفيذي = ".exe"` (`:19`), `بره "kernel32"` blocks (`:54-79`, `:100-110`), and a literal `STARTUPINFOW` sized «١٠٤ بايت على arm64» (`:23`, `:186`).
- **[64]** `مكتبة/نظام/لينكس.عين:485-493` duplicates the slice layout `{مؤشر, طول}` as `شريحة_خام` and reinterprets it with `@فسّر` — correct on any pointer size, but it hard-codes the two-word shape.
- Host surface conventions (informal contract): 13 `مضيف_*` functions + 3 constants (`مضيف_خطأ_الذاكرة/النهاية/المقبض`, `لينكس.عين:283-285`) + record `وسيطات_مضيف` (defined in both files). Consumers: `مكتبة/نظام.عين:3`, `مكتبة/ذاكرة.عين:9,116,121`, `مكتبة/نظام/ملفات.عين:8`.
- Syscall numbers exist in **three** places for each arch: library (`لينكس_arm64.عين:42-61`, `لينكس_x64.عين:21-40`), arm64 runtime (`بيئة_التشغيل.عين:1110-1114`), x64 runtime (`تشغيل_س٦٤.عين:637-638`), plus a fourth in the C header (`سي.عين:811-817`).
- Page size `٤٠٩٦` (`مكتبة/ذاكرة.عين:105`; `نظام.عين:70` `محاذاة > ٤٠٩٦`); global allocator size classes up to 2048 and 64 KiB chunks (`نظام.عين:19-22`) — assumptions that do not fit a microcontroller with 64 KiB of RAM at all.
- `مكتبة/نواة.عين` (prelude root) is pure and target-neutral.
- Stage-0 twin `bootstrap/مكتبة٠/` is Windows-only (`نظام/` holds `ملفات.عين`, `ويندوز.عين` only) and frozen (D-13).

### 2.9 Driver (`سواق.عين`)
- `--هدف` accepted spellings and flag effects: `:388-417` (see §3).
- Refusals: Linux + `--خام`/`--بدون_نظام` (`:810-813`); `--معلومات_تصحيح` off Linux (`:919-923`).
- Raw-image jump stub is A64 (`:783-785`, `:987`).
- Output naming: `.c` / `.exe` / no extension (`:626-639`); `منصة.اجعله_تنفيذي` only when not C (`:1712`).
- `شغّل`/`اختبر` build for the **host** and do not forward `--هدف` (`:1827-1837`, `:2006-2015`).
- Help text still says «بياخد ملف ‎.عين‎ ويطلّعه برنامج arm64 لويندوز» (`:199`).

### 2.10 Tests
- Windows arm64 is "the reference" build for every corpus comparison (`test_linux_corpus.py:7`).
- Freestanding suite is built with `--بدون_نظام` only (`test_stage1_freestanding.py:174`); QEMU kernel with `--خام --أساس_الصورة` (`test_kernel_qemu.py:90`), `-machine virt -cpu cortex-a72` (`نواة/اعمل.sh:44`).
- `test_abi.py` (untracked) is a Windows-arm64 clang oracle for `@تصدير` shapes (`test_abi.py:1-25`).

---

## 3. The exact shape of "the target" today

### 3.1 What `--هدف` accepts (`سواق.عين:389-417`)

| Spellings | `الهدف` | `هدف_سي` | `نظام_لينكس` | Output |
|---|---|---|---|---|
| `arm64` `أرم٦٤` `aarch64` (default) | `آلة_arm64` (0xAA64) | غلط | غلط | PE32+ arm64 |
| `x64` `س٦٤` `x86-64` | `آلة_x64` (0x8664) | غلط | غلط | PE32+ x64 |
| `سي` `c` `C` | unchanged (arm64 by default) | صح | غلط | C99 text, Windows `kernel32` decls |
| `سي-لينكس-arm64` `c-linux-arm64` | `آلة_arm64` | صح | صح | C99 text, `ain_sys` stubs |
| `سي-لينكس-x64` `c-linux-x64` | `آلة_x64` | صح | صح | C99 text |
| `لينكس-arm64` `لينكس_arm64` `لينكس-أرم٦٤` `linux-arm64` `aarch64-linux` | `آلة_arm64` | غلط | صح | static ELF64 `ET_EXEC` |
| `لينكس-x64` `لينكس_x64` `لينكس-س٦٤` `linux-x64` `x86_64-linux` | `آلة_x64` | غلط | صح | static ELF64 |

Orthogonal flags: `--من_غير_نظام` (`:523-527`), `--خام` (implies the former, `:553-558`), `--أساس_الصورة` (`:380-387`), `--تراكب` (`:369`), `--فك_المكدس`, `--معلومات_تصحيح`, `--رموز`.

Note the asymmetry: for `سي` the machine is *left as whatever the default is*; the C emitter never reads `الهدف` (0 hits for `آلة_x64` in `سي.عين`), and the emitted C decides arch with `#if` at C-compile time.

### 3.2 How each stage sees it

| Stage | Field(s) | Set at |
|---|---|---|
| `برنامج` | `من_غير_نظام` (`برنامج.عين:714`) | `سواق.عين:847` |
| `مدقق` | `بدون_نظام`, `هدف_لينكس`, `هدف_x64` (`مدقق.عين:609-620`) | `سواق.عين:851-853` |
| `مولّد` | `الهدف: ط١٦`, `لينكس`, `يطلّع_فك_المكدس`, `يسجّل_السطور` (`مولّد.عين:481-495`) | `سواق.عين:925-931` |
| `بيئة` (arm64 runtime) | `لينكس`, `عدد_رسايل_الفخ`, `له_أسامي` (`بيئة_التشغيل.عين:365-367`) | `سواق.عين:653-658` |
| x64 runtime | positional `لينكس: منطقي` (`تشغيل_س٦٤.عين:397`, `:599`) | `سواق.عين:651`, `:692` |
| C emitter | `لينكس` (`سي.عين:95`) | `سواق.عين:893` |
| `مدخلات_ربط` (PE) | `الآلة` | via `مو.ابني` |
| ELF writer | `الآلة` (`سواق.عين:1088-1089`) | `اربط_لينكس` |
| Library | **no field** — sees `نظام.مضيف` / `نظام.نواة_لينكس` aliases and `@مدمج` bodies | `مدقق.عين:2665-2684` |
| Compiler-as-program | **no field** — `منصة.عين` swapped by `--تراكب` | `تحميل.عين:386-437` |

So "the target" is: `(machine ∈ {arm64, x64}) × (os ∈ {windows, linux}) × (format ∈ {PE, ELF, C, raw}) × freestanding?` — encoded as three booleans and one PE machine id, with the constraints that raw ⇒ freestanding ⇒ not-Linux (`:810`), and C ⇒ machine ignored.

---

## 4. What breaks for a 32-bit target, and what macOS needs

### 4.1 32-bit (Cortex-M / RV32) — by layer

| Layer | Breaks | Evidence |
|---|---|---|
| Types | `حجم_المؤشر`/`محاذاة_المؤشر` constants; `مقاس`/`فرق` registered at 64 bits — every layout (`نص`, slices, optionals-by-niche, results, trait objects) is off by 2× | `أنواع.عين:133-134`, `:486-487`, `:1052-1057` |
| Checker | `@حجم`/`@محاذاة` folds use those layouts; asm operands are "always 64-bit X registers" and assembled as A64 — a Thumb/RV32 `@تجميع` cannot even be parsed | `مدقق.عين:4693-4697`, `:10461`, `:10562` |
| IR build | literal `الحمولة = ٨` for "next pointer word" (5 sites) | `بناء_تمثيل.عين:788, 2234, 3127, 3189, 3447` |
| Lowering | nothing | `خفض.عين` |
| Generators | no 32-bit ISA at all: encoder is A64 (`مرمّز.عين:1`), x64 encoder is 64-bit; `على_٦٤()` two-way dispatch at 90 sites; interrupt context fixed at 272 bytes with `ELR_EL1`/`SPSR_EL1` (Cortex-M uses hardware stacking + `bx lr` with `EXC_RETURN`; RV32 uses `mret`/`mepc`) | `مولّد.عين:1719`, `:3312-3361` |
| Runtime | both runtimes are 64-bit register conventions; trap = `brk #0xA1A`; freestanding trap loops `wfi` (Cortex-M has `wfi` but not `brk` semantics; RV32 uses `ebreak`/`wfi`) | `بيئة_التشغيل.عين:8-12, 93, 443-447` |
| C backend | pointer words loaded as 8 bytes; `uintptr_t` cast to `int64_t`; `#else` assumes x86-64 syscalls; a 32-bit `-m32`/`arm-none-eabi` build would compile with wrong `مقاس` | `سي.عين:659, 1073-1074, 811-817` |
| File writers | PE32+ only (no PE32), ELF64 only (no ELFCLASS32), `مطلق٦٤` relocations for data pointers; raw image jump stub is A64 | `ملف_تنفيذي.عين:103`, `ملف_إلف.عين:87,158`, `سواق.عين:783-785` |
| Library | page-based allocator (4 KiB pages, 64 KiB chunks) and `mmap`-style `مضيف_احجز` have no meaning without an MMU/OS; `نظام.مضيف` binds to Windows even for freestanding (harmless only because the bodies are unreached); no MMIO/`متقلب`-based device story in the library | `مكتبة/نظام.عين:19-22`, `مكتبة/ذاكرة.عين:105-120`, `مدقق.عين:2666` |
| Driver | no spelling for it; raw path is A64; `--من_غير_نظام` does not choose an arch | `سواق.عين:388-417, 987` |
| Tests | reference build is Windows arm64; no 32-bit oracle (QEMU `-machine virt` is arm64; the memory notes list `capstone`/WSL `objdump` as available decoders) | `test_linux_corpus.py:7`, `نواة/اعمل.sh:44` |

What already helps: the spec text (`٠٤-الدلالة.md:11`, `:93`), the checker's widening table (`مدقق.عين:6397-6425`), the pointer↔`مقاس` cast rule (`:8836-8843`), and the fact that `مقاس`/`فرق` are distinct nominal types (`أنواع.عين:484-487`) — so a design that makes `صحيح_جاهز("مقاس"، W)` and `حجم_المؤشر` come from the target has the type system on its side.

### 4.2 macOS (arm64, Mach-O) — what a new OS needs to touch

Recorded design intent: `خطة-لينكس.md:114-117`, `خريطة-الطريق.md:613, 631, 1003-1005` (D-8: «ماك بيربط `libSystem` بالإجبار»), `docs/مواصفة/٠٤-الدلالة.md:398` (Apple arm64 variadics on the stack).

1. **Driver**: new `--هدف` spellings and a third value for the OS boolean (`نظام_لينكس` cannot express it) — `سواق.عين:388-417`, `:95-103`; a third link path beside `اربط_صورة`/`اربط_لينكس`/`اربط_خام` (`:973-1006`).
2. **Checker**: `اربط_المضيف` needs a third name (`مدقق.عين:2666-2667`); `استيرادات_وقت_التشغيل` must stop naming `نظام.ويندوز` (`:6230-6241`) — on macOS the runtime *does* import (from `libSystem`), unlike Linux where imports are dropped.
3. **Generator/runtime**: `بيئة.لينكس` boolean becomes an enum (`بيئة_التشغيل.عين:367`); a `libSystem` call sequence (dynamic import via `__stubs`/`__la_symbol_ptr` or lazy binding) replaces both `kernel32` IAT calls and `svc`; `بره` must be *allowed* again (unlike `مولّد.عين:5977-5985`), through a Mach-O import mechanism; Apple's `x18` is also reserved (already never touched, `بيئة_التشغيل.عين:10`).
4. **File writer**: a new `ملف_ماخ.عين` beside `ملف_تنفيذي.عين`/`ملف_إلف.عين`, plus code-signing (`codesign -s -` is mandatory on Apple silicon, `خطة-لينكس.md:114-115`), page size 16 KiB (the writers assume `0x1000` section alignment, `ملف_تنفيذي.عين:150`; `ذاكرة.عين:105` assumes 4 KiB pages).
5. **Library**: a `نظام/ماك.عين` implementing the 13-function `مضيف_*` surface over `libSystem` (`write`, `read`, `open`, `mmap`, `exit`, `_NSGetArgv`/`_NSGetArgc` for `مضيف_وسيطات` instead of `/proc/self/cmdline`), and a `منصة.عين` overlay for the compiler itself (`getcwd`, `readlink`/`_NSGetExecutablePath`, `posix_spawn`, `opendir`/`readdir`).
6. **C backend**: a third branch in the header — Darwin has no `-nostdlib -static` raw-syscall route (D-8), so the "C route" must link `libSystem` (`سي.عين:797-833`).
7. **Tests**: a macOS oracle (the Mac mini, `mac-mini-arriving.md`) mirroring `test_linux_corpus.py`.

Items 2, 3 and 5 are exactly where a `مضيف` alias plus a boolean stop scaling: the OS enters the checker (imports), the generator (call sequence), the runtime (init/exit/write), the writer (format) and the library (surface) as five independent switches that must agree.

---

## 5. The `@تجميع` / naked test suites that per-architecture bodies must serve

Counts (grep of `@تجميع|@عاري|@بدون_مقدمة`): **58** source files under `مترجم/اختبارات/` — 16 of the 22 files in `بدون_نظام/`, 41 of the 42 in `تجميع/`, and the top-level encoder input `33_كلمات_النظام.عين` (`:1-7`, a table of A64 system-instruction words checked by an independent Python decoder). `حواجز/` (4 files) exercises `@حاجز`; `نواة/بداية.عين` has 23 `@تجميع` blocks plus `@نداء(مقاطعة)` (`:446`), `@قسم(".vect")`/`@محاذاة(٢٠٤٨)` (`:486-487`), `@قسم(".stack")`/`(".ptab")` (`:24`, `:28`). All of them are **A64 text** and all of them today run only through the arm64 generator (x64: «x64: تعليمة arm64 في الاختيار»; C: «سي: تجميع مضمّن لسه»).

Three representative bodies, verbatim:

**`مترجم/اختبارات/بدون_نظام/06_معالج_مقاطعة.عين`** — hand-written exception handler + boot entry, the shape every kernel needs:
```
@محاذاة(٢٠٤٨)
@تصدير @اسم("vectors")
@بدون_مقدمة
على مسؤوليتي دالة معالج() {
    @تجميع("""
        stp x29, x30, [sp, #-16]!
        stp x0, x1, [sp, #-16]!
        mrs x0, esr_el1
        ldp x0, x1, [sp], #16
        ldp x29, x30, [sp], #16
        eret
    """)
}

@تصدير @اسم("_start")
@بدون_مقدمة
على مسؤوليتي دالة ابدأ_النواة() {
    @تجميع("""
    نوم:
        wfi
        b نوم
    """)
}
```

**`مترجم/اختبارات/تجميع/26_قفل_دوّار.عين`** — operands, labels, clobbers; runs on Windows arm64 and prints `0 1`:
```
دالة ابدأ() {
    حط قفل: [١]ص٦٤ = [٠]
    حط قديم: ص٦٤ = ٩٩
    على مسؤوليتي {
        خلي م = &قفل[٠] زي *ص٦٤
        @تجميع("""
        حاول:
            ldaxr {٠}, [{١}]
            cbnz {٠}, حاول
            mov x9, #1
            stlxr w10, x9, [{١}]
            cbnz w10, حاول
        """، مخرجات: [قديم]، مدخلات: [م]، يبوظ: ["x9", "x10"])
    }
    اطبع("{قديم} {قفل[٠]}")
}
```

**`مترجم/اختبارات/بدون_نظام/09_مقاطعة_تلقائية.عين`** — the compiler-written interrupt frame (`@نداء(مقاطعة)`) around an ordinary body:
```
@قسم(".vect")
@محاذاة(٢٠٤٨)
@تصدير @اسم("vectors")
@نداء(مقاطعة)
دالة معالج() {
    على مسؤوليتي {
        @تجميع("nop")
    }
}
```

And the one test that is *already* "the same source on two OSes" via aliasing, `بدون_نظام/22_لينكس_تحية.عين` (`:33-47`): a naked `_start` that does `@تجميع("b الرئيسية")` and then ordinary عين calling `لينكس.اكتب_كله`/`لينكس.اطلع` — the checker binds `نظام.نواة_لينكس` even in freestanding mode precisely for this file (`مدقق.عين:2675-2678`).

Implication for the design: whatever selects per-architecture bodies must (a) keep `@تجميع` text out of the checker's A64 assembler when the target is not A64, (b) let `@بدون_مقدمة`, `@نداء(مقاطعة)`, `@قسم`, `@محاذاة`, `@تصدير @اسم` survive on every backend or be refused *by name* (today the C backend drops three of them silently), and (c) keep `يبوظ` register names, `{٠}` operand syntax and label syntax meaningful per ISA.

---

## 6. Evidence index (quick lookup)

- Target parsing & fan-out: `سواق.عين:95-103, 388-417, 523-527, 553-558, 645-695, 810-813, 847-853, 891-893, 919-931, 946-963, 973-1006, 1038, 1085-1091, 1180-1192, 1827-1837, 2006-2015`.
- Host/kernel aliasing: `مدقق.عين:609-620, 2195, 2653-2684`; freestanding gates `:5436-5442, 6094-6103, 6155-6162, 6226-6241, 12716-12723`.
- Layout constants: `أنواع.عين:133-134, 476-489, 1039-1100`.
- Inline asm in checker: `مدقق.عين:10456-10640`; assembler `تجميع.عين:1-70`; encoder `مرمّز.عين:1-20`; byte order `مجمّع.عين:2, 455-458, 490`.
- Builtins: `مولّد.عين:133-140, 1141-1250`; `سي.عين:2891-2964`; library declarations `لينكس_arm64.عين:74-76`, `لينكس_x64.عين:53-55`, `ذاكرة.عين:95-101`.
- x64 dispatch: `مولّد.عين:958, 985, 1064-1507, 1719-1794`; `خلفية/اصطلاح_س٦٤.عين:1-30`, `تشغيل_س٦٤.عين:1-24, 392-400, 597-640`.
- Interrupts/fences/traps: `مولّد.عين:2110-2145, 3312-3361, 8824-8844, 7173-7179`; `بيئة_التشغيل.عين:93, 418-454, 1099-1122`; `سي.عين:1812-1828, 3266-3278, 5157-5165`.
- Writers: `ملف_تنفيذي.عين:1, 75-76, 86-96, 103, 149-151, 168-170`; `ملف_إلف.عين:82-87, 158, 579, 592, 788`.
- Library surface: `مكتبة/نظام.عين:3-22`; `مكتبة/ذاكرة.عين:9, 105-125`; `مكتبة/نظام/ملفات.عين:3-8`; `مكتبة/نص.عين:6, 326-378`; `مكتبة/نظام/لينكس.عين:1-28, 283-285, 288-465, 485-493`; `مكتبة/نظام/ويندوز.عين:7-40, 180-240, 347-572`; `لينكس_arm64.عين:1-33, 42-61, 105-109`; `لينكس_x64.عين:1-17, 21-40, 84-93`.
- Overlay: `تحميل.عين:362-437`; `منصة.عين:1-19, 54-110`; `bootstrap/تراكب_لينكس/حزمة/منصة.عين:1-24`; `bootstrap/مكتبة٠/نظام/`.
- Design records: `خطة-لينكس.md:12-40, 45-60, 99-117`; `خريطة-الطريق.md:35, 559-600, 1003-1005`; `docs/مواصفة/٠٤-الدلالة.md:11, 93, 364, 397-405, 413, 436-452, 464-467`; `خطة-التجميع-المضمّن.md:1-40`.

---

## 7. Open questions for the design phase

1. Should `الهدف` become a real record (machine, OS, format, ABI, pointer width, endianness, page size) threaded once, replacing the four booleans + PE machine id? Every fan-out site in §3.2 would then read one value.
2. Where does the `مضيف_*` surface get *declared* so that `نظام.ويندوز`, `نظام.لينكس` (and a future `نظام.ماك`, `نظام.عاري`) are checked against it rather than by convention? Today nothing verifies the two modules agree (`مدقق.عين:2661-2664`).
3. Is check-time assembly of `@تجميع` (arm64 words stored in the resolution table) to be kept, with the assembler chosen by target, or moved behind the backend?
4. Which of the three silent drops in the C backend (`@نداء(مقاطعة)`, `@قسم`, `@تصدير`) must become loud refusals before any per-target body mechanism ships?
5. Do `مقاس`/`فرق` widths come from the target record at `أنواع.جدول_أنواع` construction, and does `@حجم` then become target-dependent by construction (it already is, per build)?
6. Do the four copies of the Linux syscall tables collapse into the library's `نظام.نواة_لينكس` (the runtimes could call the library's `نداء_نظام` instead of re-encoding `svc`/`syscall`)?
