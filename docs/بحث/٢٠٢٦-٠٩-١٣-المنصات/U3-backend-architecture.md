# U3 — Backend architecture, and what each candidate target would cost

Scope: the compiler tree at commit `e2ad8a8` (2026-09-13). Every line number below was read today; every "verified" claim about tools was run today on this laptop (commands and outputs in Appendix A). Nothing in the repo was modified.

## 0. Summary

- The compiler is a single pipeline with **one seam**: `شجرة` → `بناء_تمثيل` (tree → IR, layout-concrete) → `خفض` (control lowering) → *instruction selection* inside `مولّد.عين` → an assembler (`مجمّع`) → a file writer (`ملف_تنفيذي` PE / raw, `ملف_إلف` ELF64). The C backend (`خلفية/سي.عين`) branches off after the checker and reads the IR at `ت_متوسط`; it is a second *complete* code generator, not a helper set.
- "A second native target" today means: an encoder module, a glue module for fixups, a calling-convention rules module, a runtime module, a formatting-runtime module (all under `خلفية/`), plus a set of `_٦٤`-suffixed helpers and `لو ده.على_٦٤()` branches woven through `مولّد.عين`. Measured for x64: **3,109 lines under `خلفية/` + ~1,350 lines inside `مولّد.عين` + ~2,100 lines of Python tests**, from first encoder commit to the whole golden corpus agreeing in **13 hours** (2026-09-11 08:15 → 21:11), and to full float/formatting parity in ~46 hours.
- That speed had four preconditions a 32-bit target does not have: same word size (no type-table change), same IR layout, the host executes the output natively (x64 under Windows emulation), and an existing file writer (PE already knew `آلة_x64`). Every candidate below pays for at least three of the four.
- The 32-bit question is **small in the checker and IR** (two constants and two registrations in `أنواع.عين`; the IR builder asks `الأنواع.حجم()` everywhere and has exactly one literal `* ٨`), **medium in the C backend** (26 emitted-runtime sites assume 8-byte words), and **irrelevant to native backends** (each is written for its width). A target descriptor consulted when `جدول_أنواع` is created is a ~100–200-line change.
- Oracles: this machine already has more than the plan assumed — clang 21 with `thumb`/`arm`/`wasm32` targets **and compiler-rt builtins for `thumbv7m` and `wasm32`**, lld/wasm-ld, llvm-objdump (thumb + wasm), WSL `objdump` reading `elf32-littlearm`, capstone with Thumb-MCLASS and RV32C, QEMU 11.1 with six Cortex-M CPUs and 15 M-profile boards plus `riscv32 virt/sifive_e`, **a RISC-V GCC 14.2 (`riscv32-esp-elf`, multilibs rv32i/imc/imac/imafc) with objdump and gdb from the installed Arduino ESP32 core**, and node 24 as a wasm runtime. Cortex-M3 and RV32 semihosting programs print and return exit code 42 under QEMU — the three channels the corpora compare are all available bare-metal.
- Cheapest proofs first: **Cortex-M via C: 2–4 days**; RV32 via C: +1–2; wasm32 native: 5–8 (+3); RV32 native: 12–20; Thumb-2 native: 14–24 (ARMv6-M +3–5). Days are calendar days at this project's measured cadence (Appendix B); a conventional single-developer schedule is 3–5× that.

---

## 1. The layer diagram, in words

### 1.1 Modules by layer (lines from `wc -l`, 2026-09-13)

| Layer | Module | Lines | Target-independent? |
|---|---|---|---|
| Front end | `محلل_لفظي.عين` 1,335, `محلل_نحوي.عين` 3,151, `شجرة.عين` 1,046, `تحميل.عين` 591, `تشخيص.عين` 510, `مصدر.عين` 299, `رموز.عين` 977 | | yes |
| Semantics | `مدقق.عين` 13,042, `أنواع.عين` 1,866, `برنامج.عين` 1,094, `تعليقات.عين` 366, `اشتقاق.عين` 559 | | yes, except three flags in `مدقق` (§1.2) and the word-size constants in `أنواع` (§5) |
| IR | `تمثيل.عين` 624, `بناء_تمثيل.عين` 3,961, `خفض.عين` 432 | | yes — layout-concrete, width taken from `أنواع` |
| Selection + emission | `مولّد.عين` 9,917 | | **no**: arm64 body with x64 woven in (935 `مرمّز.` calls vs 1,030 `شفر.` calls) |
| arm64 target | `مرمّز.عين` 1,886 (A64 encoder), `تجميع.عين` 2,761 (A64 *text* assembler for `@تجميع`), `مفكّك.عين` 3,014 (A64 disassembler), `بيئة_التشغيل.عين` 1,533 (Windows+Linux runtime, emitted as code), `تنسيق_عشري.عين` 1,050 + `تنسيق_حشو.عين` 185 (formatting routines emitted as code) | 10,429 | arm64-only |
| x64 target | `خلفية/مشفر_س٦٤.عين` 866, `خلفية/س٦٤.عين` 127, `خلفية/اصطلاح_س٦٤.عين` 156, `خلفية/تشغيل_س٦٤.عين` 701, `خلفية/تنسيق_س٦٤.عين` 1,259 | 3,109 | x64-only |
| Assembler | `مجمّع.عين` 1,079 | | mostly shared (labels, symbols, alignment, fixup records) but its fixup *kinds* are A64 names (`ت_صفحة٢١`, `ت_باقي١٢`, `ت_تفرع٢٦`, `ت_مطلق٦٤`, `ت_نسبي٣٢`, `ت_رفا٣٢` — `مجمّع.عين:77-86`) |
| Writers | `ملف_تنفيذي.عين` 1,657 (PE + raw image), `ملف_إلف.عين` 1,117 (ELF64 `ET_EXEC` only), `دوارف.عين` 441 (DWARF 4) | | per format; machine-agnostic except `آلة_*` constants, `أصغر_تعليمة`, and 8-byte addresses |
| C backend | `خلفية/سي.عين` 6,261 | | second generator; hosted Windows or Linux (arm64/x64 `__asm__` stubs) |
| Driver | `سواق.عين` 2,103, `منصة.عين` 357 (host OS needs of the compiler itself, not the target) | | the dispatch lives here |

The IR's own statement of the design (`تمثيل.عين:15-27`): five levels — `ت_عالي_جدا`, `ت_عالي`, `ت_متوسط`, `ت_منخفض`, `ت_واطي` — and "only the last pass, instruction selection and encoding, differs between arm64 and x64; anything that can be done earlier must be" (`تمثيل.عين:25-27`). What is shared and what is not is listed at `تمثيل.عين:29-38`: shared = tree walk, type layout and sizes, string/trait/global tables, sections, symbols, exports, control shape, and the PE writer; not shared = instruction encoding, register file and allocation, frame layout, calling convention, debug kinds, unwind data.

Only `خفض_التحكّم` (`ت_عالي` → `ت_متوسط`, `خفض.عين:10,66-85`) exists as a separate pass. `ت_منخفض`/`ت_واطي` are not materialised: the selector in `مولّد.عين` takes `ت_متوسط` directly, allocates stack slots for virtual registers (`خانات_الرجيسترات`, `مولّد.عين:1647-1650`) and emits machine code in one walk. The C backend likewise consumes `ت_متوسط` (`سي.عين:11-15`).

### 1.2 How a target chooses its path today — every dispatch point

A "target" is not one value. It is four independent knobs on `خيارات` (`سواق.عين:82-137`):

| Knob | Field | Values | Set by |
|---|---|---|---|
| machine | `الهدف: ط١٦` (`سواق.عين:95`) | `تنفيذي.آلة_arm64 = 0xAA64`, `تنفيذي.آلة_x64 = 0x8664` (`ملف_تنفيذي.عين:75-76`) | `--هدف x64` |
| C vs native | `هدف_سي: منطقي` (`:98`) | | `--هدف سي…` |
| OS / format | `نظام_لينكس: منطقي` (`:103`) | PE+`kernel32` vs ELF+`svc` | `--هدف لينكس-…` |
| freestanding / raw | `من_غير_نظام` (`:89`), `خام` (`:91`), `أساس_الصورة` (`:92`) | | `--من_غير_نظام`, `--خام`, `--أساس_الصورة` |

The accepted vocabulary is the usage string at `سواق.عين:229`: `arm64|x64|سي|لينكس-arm64|لينكس-x64|سي-لينكس-arm64|سي-لينكس-x64`; parsing at `:415` and `:469`; `--من_غير_نظام` at `:523`.

Where each knob is consumed:

1. **Checker** (`مدقق.عين:609-620`): `بدون_نظام`, `هدف_لينكس`, `هدف_x64`, set at `سواق.عين:851-853`. Effects: `بره` refused when freestanding (`مدقق.عين:5439`); `اطبع` is a compile error when freestanding (`:12716-12723`); library modules left unchecked when unreachable freestanding (`:6099`); no entry point required (`:6159`); no runtime imports (`:6230`); **module binding by target** in `اربط_المضيف` (`:2653-2678`): `نظام.مضيف` → `نظام.ويندوز` or `نظام.لينكس`, and `نظام.نواة_لينكس` → `نظام/لينكس_arm64.عين` or `نظام/لينكس_x64.عين` (the syscall tables; `مكتبة/نظام/`). This is the project's stated substitute for conditional compilation (`خطة-لينكس.md`, "المكتبة من غير ترجمة شرطية").
2. **IR builder / lowering**: no target knowledge at all. Sizes and offsets come from `الأنواع.حجم()` and field offsets (`بناء_تمثيل.عين:703, 746, 2509, 2577, 1475-1479`) — the IR is layout-concrete before any backend sees it (`سي.عين:17-24` relies on this: "byte offsets are already computed, so no C `struct` is emitted; slots are bytes and accesses are by offset").
3. **Generator**: `مولّد.الهدف` (`مولّد.عين:495`, default arm64 at `:528`) and `مولّد.لينكس` (`:481`), set at `سواق.عين:928-929`. The per-function emitter asks `على_٦٤()` (`:1719`) — **90 sites**; `آلة_x64` appears 17 times; `مش_arm64()` (`:614-618`) refuses loudly any helper not yet ported. The x64 emission wrappers are `طلّع٦٤`/`فرع٦٤`/`عنوان_رمز٦٤`/`رج_٦٤` (`:1736-1770`), and `اطلّع`/`اطلّع_كلمات` refuse an A64 word on x64 (`:1790-1807`, `رفض_arm64` names the IR op and function). The comment "نقطة الافتراق" at `:2354-2363` says the selector still lives in `مولّد.عين` only because it calls `مطلّع` helpers, and that moving it out "is mechanical work for when the x64 backend comes" — it never moved.
4. **Runtime hooks** (`سواق.عين:648-687`): `خطاف_البيئة` emits `تشغيل_س٦٤` routines on x64 or `بيئة_التشغيل` on arm64 (with `ب.لينكس`); `خطاف_البيئة_من_غير_نظام` emits only `__ain_trap` (`بيئة_التشغيل.عين:428-449`: branch to `__ain_panic_hook` if the kernel exported it, else `brk #0xA1A` then a `wfi` loop); `خطاف_البداية` picks the entry stub. Pure helper routines (memcpy/memset/memeq/memcmp/fmt_int, hash, UTF-8) are emitted **lazily on first use** through `محتاج_روتين`/`محتاج_*` (`مولّد.عين:947-1110`), keyed by symbol in `المساعدات` — this is the mechanism a bare-metal runtime would reuse.
5. **Writer choice** (`سواق.عين:980-1009`): `خام` → `تنفيذي.اربط_خام` with `كعب_القفز_arm64` (an A64 `B` word at offset 0, `:783-785`); `نظام_لينكس` → `اربط_لينكس` → `إلف.اربط_صورة` (`:1085-1147`, machine at `:1088-1089`, fixup function at `:1091`); else `تنفيذي.اربط_صورة`. Linux + raw/freestanding is refused (`:810-813`). The generator's last act is `د.رمز_البداية = …; د.صحّح = صحّح_arm64; د.الآلة = ده.الهدف` (`مولّد.عين:9805-9807`); `صحّح_arm64` (`:9414`) dispatches on the fixup-kind *string* and `خلفية/س٦٤.صحّح_س٦٤` (`س٦٤.عين:108-127`) is the x64 counterpart.
6. **DWARF**: `أصغر_تعليمة = ١` on x64 (`سواق.عين:1038`), default 4 (`دوارف.عين:115`); `address_size` is a literal 8 (`دوارف.عين:324`) and every address is `DW_FORM_addr` 8 bytes (`:284,294`).
7. **C backend** (`سواق.عين:888-911`): forks after the checker, before `مولّد`; `مط.لينكس = خ.نظام_لينكس` selects the runtime header flavour (`سي.عين:791-848`).

### 1.3 What the arm64 emitter does for each concern (the things a new backend must reproduce)

- **Frames** (`المقدمة` `مولّد.عين:3248-3266`): `stp x29,x30,[sp,#-16]!; mov x29,sp`; frames > 4 KiB get an inline page-touch loop (`جس_المكدس`, `:3268-3283`); `sub sp` sized by a *measurement pass* (each function is emitted twice, `مولّد.عين:16-20`); epilogue `:3365-3378`. x64: `push rbp; mov rbp,rsp; sub rsp` (`:3249-3256`).
- **Values**: "naive stack machine" — every scalar in `x0` (extended canonically), every aggregate behind an address in `x0`, floats in `d0`/`s0` (`مولّد.عين:1-14`). Locals, parameters, temporaries and virtual registers are `sp`-relative slots; `sp` never moves inside a body.
- **Calls** (`حمّل_الوسايط` `:7956-8160`): builds a plan per argument — `x0–x7`, `v0–v7`, HFA in `v`, `x8` indirect result, stack words 8-aligned, floats after `...` in `x` registers (Microsoft rule); `استلم_النتيجة` `:8166`; `نادي_رمز` `:1909`. x64: `خزّن_المعاملات_٦٤` `:7769`, `حمّل_الوسايط_٦٤` `:7833`, `استلم_النتيجة_٦٤` `:7930`, rules in `اصطلاح_س٦٤.عين` (position-based registers, shadow space, hidden first-argument return, `:1-29`).
- **Traps**: every check calls `__ain_trap(n)` with an index into `__ain_trap_messages` in `.rdata` (`اطلّع_جدول_الفخاخ` `:724`); arm64 `فخ_لو`/`فخ_لو_صفر`; x64 `فخ_الآن_٦٤`/`فخ_لو_٦٤`/`افحص_المدى_٦٤` (`:7174-7204`); checked arithmetic `اطلّع_مفحوص` `:7243` / `اطلّع_مفحوص_٦٤` `:7206`.
- **Division** (`اطلّع_قسمة` `:7381-7410`): explicit zero check, explicit `INT_MIN / -1` check, then `sdiv`/`udiv`, remainder via `msub`; x64 `:7007-7038` (`cqo; idiv r10` / `xor rdx; div r10`). Both keep the checks explicit rather than relying on hardware traps — the same shape works on RISC-V (which never traps) and on M0 (software divide).
- **Floats** (`ثنائي_من` `:6834-6855`): `fadd/fsub/fmul/fdiv/fcmp` on `d0,d1` (or `s`), `cset` for comparisons; conversions with range traps; x64 SSE2 in `ثنائي_من_٦٤` (`:6920`). Constants are loaded from the data section.
- **64-bit integers**: the machine word; narrow types are computed at 64 bits and canonicalised with `ضيّق` after each operation (`:7410`). Wrapping/saturating variants are separate IR ops (`تمثيل.عين:215-230`).
- **Formatting runtime**: `تنسيق_حشو.عين` (radix, Arabic digits, padding) and `تنسيق_عشري.عين` (exact decimal expansion of doubles, up to 769 digits, `:9-25`) are emitted as machine code on demand (`محتاج_تنسيق_عشري` `:1099`); the x64 twin is `تنسيق_س٦٤.عين` with the same symbols and contracts (`:1-17, 259-267`).
- **Builtins still on the tree path**: `اطبع` and friends are emitted from the tree with values precomputed from the IR (`بدائل`, `مولّد.عين:1640-1646`); x64 needed its own `اطلّع_طباعة_٦٤`/`زوج_قيمة_٦٤`/`زوج_قطعة_٦٤` (`:8204-8400`, 198 lines). A third native backend ports these too.
- **Barriers/atomics**: `@حاجز` → `dmb` (`اطلّع_حاجز` `:8830-8844`); atomics are not compiler intrinsics — the kernel writes `ldxr/stxr` in `@تجميع` text (23 `@تجميع` blocks in `نواة/بداية.عين`), which `تجميع.عين` assembles as **A64 text only** (`تجميع.عين:1-30`).

### 1.4 What x64 consisted of, per concern (the calibration unit)

| Concern | Where | Lines |
|---|---|---|
| Instruction encoder (variable length, ModRM/SIB/REX, SSE2) | `خلفية/مشفر_س٦٤.عين` | 866 |
| Assembler glue: rel32 branches, `[rip+sym]`, IAT calls, fixup application | `خلفية/س٦٤.عين` | 127 |
| Calling-convention rules (no code emitted) | `خلفية/اصطلاح_س٦٤.عين` | 156 |
| Runtime: `__ain_start/init/exit/write/trap/panic/memcpy/…/hash/char_utf8`, Windows and Linux flavours | `خلفية/تشغيل_س٦٤.عين` | 701 |
| Formatting runtime: radix, Arabic digits, padding, `__ain_fmt_f64` | `خلفية/تنسيق_س٦٤.عين` | 1,259 |
| 25 `_٦٤` helpers in the selector (frame, params, args, result, checked/saturating ops, division, shifts, byte copy/zero, presence test, scaled address, unary, traps, printing) | `مولّد.عين` | 782 |
| Inline `لو ده.على_٦٤() { … }` blocks (90 sites) | `مولّد.عين` | ≈ 562 |
| Tools: `اطبع_ترميز_س٦٤.عين`, `اعمل_تشغيل_س٦٤.عين`, `اعمل_صورة_س٦٤.عين` | `مترجم/أدوات/` | (part of 6,172) |
| Python: capstone encoder test 356, hand-assembled smoke 299, image 159, runtime 124, selector 498, corpus 211, selfhost 78, stack alignment 378 | `bootstrap/tests/` | ≈ 2,100 |
| Writer/DWARF deltas | `ملف_تنفيذي` already had `آلة_x64`; `دوارف` `أصغر_تعليمة` | ≈ 0 |

Total ≈ **4,450 lines of عين + 2,100 Python**. The plan's own gap measurement before starting (`خطة-خلفية-س٦٤.md`, "الفجوة، مقاسة"): the `اختار_*` region was ~760 lines of which only 37 touched the encoder; the arm64-specific parts were the *helpers* (frame ~60, `خزّن_المعاملات` 159, `حمّل_الوسايط` 209, …) and the runtime (1,346 lines, 320 encoder calls, ~30 routines). That measurement held: the helpers are what got a `_٦٤` twin.

Timeline (Appendix B): encoder verified by capstone 2026-09-11 08:15; IR path made default and the seam added 10:32; corpus 58/58 at 21:11 the same day; x64 self-host and float formatting parity by 2026-09-13 05:58; 17 commits on `خلفية/*س٦٤*`. What made it that fast is exactly what a 32-bit target lacks: the word size, the IR, the ABI *shape* (one value per register), the PE writer and the local CPU were all reused.

---

## 2. Candidates: work per layer, with estimates

Estimating rules used below: lines are lines of عين unless marked; "days" are calendar days at the cadence measured in Appendix B (x64 ≈ 4,450 lines to corpus parity in ~1 day; C backend 6,261 lines to a self-hosting fixed point in ~26 h). For a conventional single-developer schedule multiply by 3–5. A "+" item is a later increment that the ratchet (`AGREED_AT_LEAST`) can absorb as a refusal until it lands.

Two design choices affect every native candidate and should be taken first:

- **(D-a) Split the selector out of `مولّد.عين`** into a per-target unit that receives IR + a `مطلّع` interface (the move the x64 plan called mechanical). Otherwise a third target adds a third set of `على_…()` branches to a 9,917-line file, and the arm64 byte-identity guard (`test_matches_stage0`) becomes the only thing keeping three targets from interfering.
- **(D-b) 32-bit value model.** The current model is "one scalar per register, 64 bits wide, narrowed after". On a 32-bit machine `ص٦٤`/`ط٦٤`/`ع٦٤`/`فرق`-arith on 64-bit types need a register *pair* (r0:r1 / a0:a1) and every helper that assumes `حجم_وصول == 8` for a scalar splits. That "pair tax" is the largest single item in both Thumb-2 and RV32 and is shared between them if the selector is split (D-a) and written width-parametric for those two.

### 2.1 Thumb-2 native (ARMv7-M: Cortex-M3/M4/M7/M33; then ARMv6-M: M0/M0+)

| Layer | Work | Lines | Notes |
|---|---|---|---|
| Encoder `خلفية/مشفر_ثمب.عين` | 16/32-bit Thumb-2: data-processing with the *modified-immediate* encoding, shifts, `MOVW/MOVT`, `LDR/STR` imm/reg/`LDRD/STRD`, `PUSH/POP/LDM/STM`, `B/BL/B.W/Bcc.W` (T3/T4 with I1/I2/J1/J2 bits), `CBZ/CBNZ`, `TBB/TBH`, `UDIV/SDIV`, `UMULL/SMULL/UMLAL/MLA/MLS`, `CLZ/RBIT/REV`, `UBFX/SBFX/BFI`, `IT` (avoidable), `BKPT/SVC/DSB/DMB/ISB/WFI/CPS/MSR/MRS`, `LDREX/STREX`; VFP `VADD/VSUB/VMUL/VDIV/VCMP/VCVT/VLDR/VSTR/VMOV/VMRS` for M4F/M7/M33 | 1,000–1,300 | x64 was 866 for a harder format; Thumb's wrinkles are the immediate encoders and the branch-bit scrambles, both table-driven |
| Assembler glue + fixup kinds | `B.W` ±16 MB, `BL` ±16 MB, `Bcc.W` ±1 MB, `CBZ` +126 B, `MOVW/MOVT` absolute pair (like `PAGE21/LO12` but absolute, with the Thumb bit `|1` on function addresses), `ت_مطلق٣٢` for data pointers (`.vectors` needs it) | 200–300 | `مجمّع.عين` fixup names are A64-specific strings; add kinds + `طبّق_تصحيح` cases (`مجمّع.عين:77-109`) |
| ABI rules `خلفية/اصطلاح_ثمب.عين` | AAPCS32: `r0–r3` then stack, 64-bit values in even/odd pairs, composites ≤ 4 words in registers then stack (split allowed), > 4 bytes returned via hidden pointer in `r0`, `sp` 8-aligned at public interfaces, `r4–r11` callee-saved, `r12` scratch; hard-float VFP variant (`s0–s15`/`d0–d7` with back-filling) vs soft-float | 250–350 | choose *one* per target (`-mfloat-abi=hard` for M4F/M7, soft for M0/M3) — the C-ABI witness is clang with the same flag |
| Selector helpers (frame, params/args/result, slots, checked ops, division, shifts, byte copy/zero, presence, scaled address, unary, traps, printing) | the x64 set again (782 + ~560 lines) **plus the pair tax** (D-b): 64-bit add/sub with carry and overflow (`ADDS/ADCS` + `BVS`), compare pairs, shifts by variable amount (inline `LSL/LSR/ORR` sequences or a helper), `mul` via `UMULL + 2×MLA`, wrapping/saturating pair ops, conversions | 2,000–2,800 | this is where D-a pays off: written once, parametrised over "word = 32" for RV32 too |
| Runtime `خلفية/تشغيل_ثمب.عين` (bare-metal flavour) | `__ain_trap` (hook or `bkpt`+`wfi` loop), `__ain_write` over semihosting (`bkpt 0xAB`, `SYS_WRITE`) with a UART hook fallback, `__ain_exit` (`SYS_EXIT_EXTENDED`), `memcpy/memset/memeq/memcmp/fmt_int/hash/char_utf8`, **integer helpers**: `udiv32/sdiv32` (v6-M only), `udivmod64/sdivmod64`, `lshl64/lshr64/ashr64`, `mul64` overflow check | 800–1,200 | all emitted lazily via `محتاج_روتين`; nothing links libgcc |
| Soft-float (+) | f32 and f64 add/sub/mul/div/cmp/cvt for FPU-less cores (M0/M3; and f64 on M4F, whose FPU is single-precision) | 1,500–2,500 | alternatively refuse `ع٦٤` on those cores at first and let the ratchet carry it; M4F/M7 get `ع٣٢` natively |
| Formatting runtime (+) | `__ain_fmt_radix/arab/pad/f64` twin; the f64 exact expansion runs on 64-bit mantissas → pair arithmetic | 1,400–1,800 | can also be deferred: `اطبع` of `ع٦٤` refuses until then |
| File writers | **ELF32** (`ELFCLASS32`, 52-byte header, 32-byte phdr, 40-byte shdr, 16-byte symbols): either a class parameter in `ملف_إلف.عين` (~250-line delta) or a sibling writer (500–700); **region layout** FLASH/RAM with LMA≠VMA (§3.1) 300–400; Intel HEX ~120; UF2 ~150 | 700–1,200 | `اربط_خام` is RAM-flat and its stub is an A64 `B` (§3.2) |
| Startup / vector table | `ت_مطلق٣٢`+Thumb-bit fixup for `[]مقاس` of function addresses in `@قسم(".vectors")`; the rest is user code (`@بدون_مقدمة`, `@تصدير @اسم("Reset_Handler")`) | 100–150 | `@نداء(مقاطعة)` on M-profile is trivial (hardware stacks r0–r3/r12/lr/pc/xPSR; handler is an ordinary function) — spec §17's arm64 text does not apply |
| `@تجميع` for Thumb (+) | a Thumb text assembler subset (`cps`, `msr/mrs psp/msp/primask/basepri`, `dsb/isb`, `wfi`, `svc`, `ldrex/strex`, `bkpt`, moves/branches/labels) | 800–1,500 | needed for kernel-style code, not for the corpus; `تجميع.عين` is A64-text only |
| DWARF | `أصغر_تعليمة = ٢`, `address_size = 4`, `DW_FORM_addr` 4 bytes, DWARF32 | 40–80 | `دوارف.عين:115,324,284,294` |
| Driver | `--هدف ثمب-م٣|م٤|م٠…`, board base addresses, semihosting vs UART choice | 100–200 | the four-knob `خيارات` should become a descriptor (§5.6) |
| Tests (Python) | Thumb decoder written from the ARMv7-M ARM (as `arm64_decoder.py` was) 900–1,300; capstone + `llvm-objdump` + WSL `objdump` mnemonic agreement 150; QEMU corpus harness 250–350; ABI harness vs clang `thumbv7m` run in QEMU 500–700; image checks (vector words, Thumb bit) 150 | 2,000–2,700 | |

**ARMv6-M increment (M0/M0+, RP2040, micro:bit, SAMD21): +2–4 days.** No 32-bit data-processing encodings except `BL/MSR/MRS/DMB/DSB/ISB`, no `MOVW/MOVT` → constants and addresses need **literal pools** (`مجمّع.عين` has literal-load fixups for A64 `LDR (literal)`, `ف_حرفي`, but no pool placement), no `CBZ/CBNZ`, no `IT`, no `UDIV/SDIV` (software divide, `+udiv32/sdiv32` helpers), no `LDREX/STREX` (no atomics), `Bcc` only ±254 B (long-branch inversion via `حسب_الوصول`'s two-word trick, `مجمّع.عين:47-54`). QEMU note: the micro:bit model printed via semihosting today but locked up on `SYS_EXIT_EXTENDED`; use `mps2-an385 -cpu cortex-m0` or `SYS_EXIT` for M0 runs (Appendix A.5).

**Estimate: 14–24 days** to corpus parity on `mps2-an385` (M3) with semihosting, integer-only floats refused; the "+" rows add 6–10. ≈ 7,000–10,000 lines of عين + 2,000–2,700 Python.

### 2.2 RV32 native (RV32IMC / RV32IMAC; ESP32-C3/C6, HiFive1, RP2350 Hazard3; `virt`)

| Layer | Work | Lines | Notes |
|---|---|---|---|
| Encoder `خلفية/مشفر_ريسك.عين` | RV32I (~40 instrs, R/I/S/B/U/J formats), M (8), A (11: `lr.w/sc.w/amo*`), Zicsr (6), Zifencei; F/D optional. Emit **32-bit encodings only** at first — valid on every RVC core; C-extension compression is a later size optimisation | 500–800 | the simplest of the three ISAs; no immediates to "expand", no IT, no pools |
| Assembler glue + fixups | `AUIPC+ADDI` hi20/lo12 with the `+0x800` sign carry (analogue of `ADRP/ADD` but PC-relative to *one* instruction), `JAL` ±1 MB, `Bcc` ±4 KB (long-branch inversion needed early — bodies exceed 4 KB), `CALL = AUIPC+JALR` | 200–300 | |
| ABI rules `خلفية/اصطلاح_ريسك.عين` | ilp32(e/f/d): `a0–a7`, 64-bit in aligned even/odd pairs, return `a0:a1`, aggregates > 2×XLEN by reference, `sp` 16-aligned, `s0–s11` saved; RV32E has only 16 registers | 200–300 | |
| Selector helpers | same set as Thumb; RISC-V has **no flags**: comparisons produce values (`slt/sltu/xor/seqz`), checked add is `add; sltu; …` — simpler than a flags port; no `CLZ` without Zbb → helper; `div/rem` never trap → the explicit checks in `اطلّع_قسمة` carry over unchanged | 2,000–2,800 | shared with Thumb under D-a/D-b |
| Runtime (bare-metal) | as Thumb: semihosting is `slli zero,zero,0x1f; ebreak; srai zero,zero,7` (verified today under QEMU `virt`); UART hook; integer helpers | 800–1,200 | |
| Soft-float (+) | **mandatory** for `ع٦٤` and `ع٣٢` — none of the popular small RV32 parts (ESP32-C3/C6/H2, RP2350 Hazard3 core) has an FPU | 1,500–2,500 | |
| Formatting (+) | as Thumb | 1,400–1,800 | |
| Writers | ELF32 (shared with Thumb), region layout, HEX; ESP32-Cx needs the ESP image format → `esptool.py elf2image` as an external step (present on this machine) | 300–500 beyond the shared ELF32 | QEMU `virt -bios none -kernel x.elf` loads by `p_paddr` |
| `@تجميع` for RV32 (+) | `csrr/csrw/csrs/csrc`, `wfi`, `mret`, `fence`, `lr/sc`, `ebreak`; the syntax is regular | 600–1,000 | |
| DWARF | `أصغر_تعليمة = ٤` (or 2 with C), 4-byte addresses | 40–80 | |
| Tests | RV32 decoder in Python (tiny ISA) 400–600; capstone (RV32+C verified) + `riscv32-esp-elf-objdump` agreement 150; QEMU corpus harness 250; ABI harness with **gcc-built** C (`riscv32-esp-elf-gcc -march=rv32imc -mabi=ilp32`) run in QEMU 500–700 | 1,400–1,900 | |

**Estimate: 12–20 days** to corpus parity on QEMU `virt` (integers, strings, structs, traps; floats refused), "+" rows add 6–10. ≈ 6,500–9,000 lines + 1,400–1,900 Python. RV32 is cheaper than Thumb-2 on the encoder/assembler side and dearer on soft-float (no FPU anywhere that matters).

### 2.3 wasm32 native

wasm is not a register machine, and it fits the generator's *value model* unusually well: "every expression leaves its value in `x0`" ↔ the operand stack; `sp`-relative slots ↔ a shadow stack in linear memory at `global $sp` (exactly what clang does); `ع_رجيستر` ↔ `local`s; aggregates-by-address ↔ addresses in linear memory. It does **not** fit the IR *level* the native selector consumes: `ت_متوسط` is labels-and-branches, and wasm has no `goto`.

| Layer | Work | Lines | Notes |
|---|---|---|---|
| Module writer | LEB128; type/import/function/memory/global/export/code/data sections; no relocations, no linker — function indices are known at emit time | 400–600 | the cheapest "file writer" of any candidate |
| Emitter (a third generator, like `سي.عين`, not a helper set) | take the IR at **`ت_عالي`** (before `خفض_التحكّم`): `ع_لو` → `if/else`, `ع_طول_ما` → `block/loop` + `br_if`, `ع_اخرج`/`ع_كمّل` (by loop number, `تمثيل.عين:103-112`) → `br` depth (emit the step `ج` before `br` to the loop head), `ع_و_منطقي/أو_منطقي` → `if` with result, `ع_كتلة_بقيمة` → typed `block`; everything else as `سي.عين` does it — byte-addressed loads/stores (`i32.load8_u`…), explicit trap checks then `call $__ain_trap`, `memory.copy/fill` for `ع_انسخ/ع_صفّر`, native `i64` (no pair tax), native `f32/f64` with the saturating conversions | 3,500–5,000 | the C backend is 6,261 partly because it dodges C undefined behaviour (operand order, aliasing, signed overflow); wasm's semantics are defined, so ~60–70% of that |
| Runtime | imports `__ain_write(fd, ptr, len)`, `__ain_exit(code)`, `__ain_trap(n)` (prints from the message table in linear memory); a 20–40-line JS shim for node, or WASI `fd_write`/`proc_exit` names for wasmtime; allocator over `memory.grow` | 100–200 (+ JS) | |
| Formatting (+) | port `تنسيق_عشري`'s algorithm as wasm code (i64 arithmetic; no pairs) | 800–1,200 | or take it from the C route first |
| Checker/types | `مقاس` = 32 bits under wasm32 (§5); wasm64/memory64 would keep 64 but is not the default everywhere yet | descriptor | |
| Tests | corpus harness: build arm64 reference, build wasm, run under node, compare stdout/stderr/exit 200; `WebAssembly.validate` as a loud malformed-module check; `llvm-objdump -d` mnemonic dump vs intended ops 100–150 | 300–450 (Python + JS) | |

There is also an immediate **C→wasm witness**: `--هدف سي` output compiled with `clang --target=wasm32-unknown-unknown -nostdlib` + `wasm-ld` (compiler-rt builtins for wasm32 are installed) and a JS shim. That gives arm64-native vs C→wasm vs wasm-native — three witnesses for the same corpus.

**Estimate: 5–8 days** to corpus parity under node (floats refused), +2–3 for float formatting, +1–2 for WASI/browser shims. ≈ 4,500–6,500 lines + ~700–1,000 JS/Python. Caveats that matter to the owner's "no runtime-managed language" rule: wasm is a sandboxed VM (linear memory, no `@تجميع`, no MMIO, `بره` = imports, threads only as host-created workers over shared memory). It is a portable *deployment* target and a strong *oracle*, not an OS or board target.

### 2.4 Cortex-M via the C backend

Prerequisites verified today: `clang --target=thumbv7m-none-eabi` and `thumbv6m` compile freestanding objects; `libclang_rt.builtins.a` exists for `thumbv7m-unknown-none-eabi` (so `__aeabi_uldivmod`, `__aeabi_ddiv`, soft-float are available — "we link no libgcc" need not hold on the C route); `ld.lld` links with a 6-line linker script; `llvm-objcopy -O binary` produces the flash image; QEMU `mps2-an385` and `lm3s6965evb` run the result with semihosting and **propagate the exit code (42)**. The C backend already defines `memcpy`/`memset` itself (`سي.عين:1042-1056`) and emits per-arch `__asm__` stubs for `_start`/`ain_sys` (`:799-817`) and barriers (`:1812-1828`) — the pattern for a third flavour exists.

| Work | Where | Lines |
|---|---|---|
| Target descriptor: `مقاس`/`فرق` 32-bit, `حجم_المؤشر = ٤`, `محاذاة_المؤشر = ٤` (AAPCS32 keeps `ط٦٤` 8-aligned) | `أنواع.عين:133-134, 486-487` + plumbing (§5.6) | 100–200 |
| Word-size literals in the emitted runtime: `ain_ld(s, 8, 0)` / `ain_ld(s + 8, 8, 0)` for `نص` (`سي.عين:659, 1073-1074`), `(unsigned char[16]){0}` slice temporaries (`:1861`), `(unsigned char[8])` (`:1925`), `uintptr_t[2]` pairs (`:2044, 2078, 1475-1477`), vtable `+ 8` (`:4778`), `ain_ld(..., 8, ...)` word loads — 26 sites | `سي.عين` → `AIN_WORD`/`sizeof(uintptr_t)` | 60–120 |
| Freestanding header flavour `--هدف سي-حر`: no `kernel32`/Linux stubs; `ain_write` → weak hook `ain_host_write`, `ExitProcess` → `ain_host_exit`; `ain_trap` prints through the hook; `_start` left to the user | `اطلّع_الترويسة` `:791-848` | 80–150 |
| `int64_t` as the universal scalar (`ain_ld` returns `int64_t`, `(int64_t)(uintptr_t)p` everywhere): correct on 32-bit C, slower; an `intptr_t` fast path is optional | `:1012-1024` | 0 now, ~300 later |
| The checker's freestanding rule makes `اطبع` a compile error (`مدقق.عين:12720`) — on a board via C we *want* it through a hook. Needs a "hosted-by-hook" mode: a library module (`نظام.حر`?) providing `مضيف_اكتب` over a global the board file installs, bound in `اربط_المضيف` (`:2665`) | library + checker | 150–250 |
| `@تجميع` bodies are A64 text; the C backend refuses the `تجميع` suite by design (`test_x64_corpus.py`, "refuses by design"). Board code needs `cps`, `wfi`, `msr` — a target-tagged inline-assembly design (this is U1's question, not U3's) | design | — |
| Board files: linker script + `Reset_Handler` (copy `.data`, zero `.bss`, set `sp`) + vector table in C or عين, per family (mps2/lm3s for QEMU; STM32F4, RP2040, nRF52 later) | user/board support, ~100 lines each | 100–300 |
| Harness: `test_c_thumb_corpus.py`: `--هدف سي-حر` → clang thumbv7m + lld + board file → QEMU semihosting → compare with the arm64 build (stdout, stderr, exit) | Python | 250–350 |

**Estimate: 2–4 days** to the golden corpus agreeing on `mps2-an385`, floats and formatting included (compiler-rt supplies the float ops, `ain_fmt_f64` is already C). This is the cheapest path to "عين runs on a Cortex-M", and it produces the ABI witness the native backend needs later. Policy note: D-16 defined the C backend as an oracle, not a port; the roadmap already promoted it to the bootstrap route (M9), so using it as the first board route is consistent.

### 2.5 RV32 via the C backend

Same compiler work as 2.4 (shared). Toolchain on this machine: `riscv32-esp-elf-gcc` 14.2.0 (crosstool-NG esp-14.2.0_20260121) with multilibs `rv32i`, `rv32imc`, `rv32imac`, `rv32imafc` (ilp32/ilp32f) and `libgcc.a`; `riscv32-esp-elf-objdump`, `-gdb`, `openocd-esp32`, `esptool` 5.3.0 — all from the installed Arduino ESP32 core (`%LOCALAPPDATA%\Arduino15\packages\esp32\tools\esp-rv32\2601\bin`). Verified today: a `-nostdlib -march=rv32imc_zicsr_zifencei -mabi=ilp32` program with a 5-line linker script runs on `qemu-system-riscv32 -M virt -bios none` and returns exit code 42 through semihosting. Real board: ESP32-C3/C6 (RV32IMC/IMAC, no FPU) via `esptool.py elf2image` + the ESP bootloader image layout (`esp32c3-libs` in the core carries the linker scripts). Note clang here has **no** RISC-V target; gcc is the C compiler for this route.

**Estimate: +1–2 days** over 2.4 (harness and board file only).

### 2.6 armv7 Linux (armv7-a, EABI hard-float: Raspberry Pi 2/32-bit distros, old phones) — "if cheap"

Via C: cheap — `clang --target=armv7-linux-gnueabihf` compiles today; add a 12-line `svc #0` stub (`r7` = number, `r0–r6` args) to `اطلّع_الترويسة` next to the arm64/x64 ones, the ELF is produced by lld statically; **~1 day** plus an execution oracle. Natively: it is the Thumb-2 backend (2.1) plus ELF32 (shared), an `svc` runtime flavour (~200 lines, the Linux path in `بيئة_التشغيل` is the template), `نظام/لينكس_arm32.عين` (~150 lines, the syscall table), and AAPCS32 with VFP hard-float — **+2–3 days over 2.1**. The oracle is the problem: WSL cannot run it (the host CPU has no AArch32 EL0; WSL's `objdump` disassembles Thumb but nothing here executes A32/T32 user code), so it needs `qemu-system-arm -M virt` with a 32-bit Linux kernel and an armhf userland (a Debian/Alpine image; half a day of setup), or a Pi. Verdict: cheap *only* on the C route; natively it is Thumb-2 plus a Linux runtime, and the demand is thin.

### 2.7 Summary

| Candidate | New عين lines | Python/JS | Calendar days to corpus parity (ints) | Full parity (+floats/format) | Oracle on this machine today |
|---|---|---|---|---|---|
| Cortex-M via C | 400–800 (+ board files) | 250–350 | **2–4** | included | clang thumbv7m/v6m + compiler-rt + lld + QEMU semihosting (verified) |
| RV32 via C | shared + 100–200 | 200–300 | **+1–2** | included | riscv32-esp-elf-gcc + QEMU `virt` (verified) |
| wasm32 native | 4,500–6,500 | 700–1,000 | 5–8 | +2–3 | node 24, llvm-objdump, `WebAssembly.validate`, C→wasm witness (verified) |
| RV32 native | 6,500–9,000 | 1,400–1,900 | 12–20 | +6–10 | capstone RV32C, esp objdump/gdb, QEMU `virt/sifive_e`, gcc ABI witness |
| Thumb-2 native (v7-M) | 7,000–10,000 | 2,000–2,700 | 14–24 | +6–10 | clang ABI witness, capstone MCLASS, llvm-objdump, WSL objdump, QEMU 6 CPUs / 15 boards |
| ARMv6-M increment | +800–1,200 | +300 | +2–4 | | QEMU `microbit`, `mps2-an385 -cpu cortex-m0` |
| armv7 Linux via C / native | ~50 / +400 | +300 | 1 / +2–3 | | needs a 32-bit Linux guest under QEMU (not present) |

---

## 3. Bare metal beyond code generation

What `نواة/` proves today, and what a flash-resident microcontroller adds on top of it.

### 3.1 Memory layout: what exists, what is missing

Exists:
- `--خام --أساس_الصورة <عنوان>`: `تنفيذي.اربط_خام` (`ملف_تنفيذي.عين:1570-1639`) runs the PE layout engine (`اربط`), then places every section's bytes at its RVA from the base and writes an A64 `B` to the entry at offset 0 (`سواق.عين:783-785`). The kernel is built with base `1074266112 = 0x40080000` (`نواة/اعمل.sh`, `test_kernel_qemu.py:LOAD_ADDRESS`) because that is where `-kernel` puts a raw image on `virt` — verified with `-d in_asm`, as `نواة/README.md` insists.
- Named sections with `@قسم("…")` (`.stack`, `.ptab` in `نواة/بداية.عين:24-29`), `@محاذاة(٢٠٤٨)` for the vector table, absolute data pointers via `ت_مطلق٦٤`, `.bss`-style `بدون_بيانات` and `حشو_أصفار` in the ELF writer (`ملف_إلف.عين:204-211`).

Missing for flash parts:
- **Regions and LMA ≠ VMA.** A Cortex-M image lives in flash (`0x0800_0000` STM32, `0x0000_0000` LM3S/mps2 ROM alias, `0x1000_0000` RP2040 XIP) and `.data` must be *stored* in flash but *addressed* in SRAM (`0x2000_0000`). The raw writer places `.data` at its RVA (one address space); the ELF writer gives `p_paddr = p_vaddr` (one `PT_LOAD` per section, `ملف_إلف.عين:33-38`). Needed: a region description (FLASH/RAM origin+length), per-section placement, `p_paddr` for `.data`, and the four symbols the startup copies with (`__data_load`, `__data_start`, `__data_end`, `__bss_end`) — ~300–400 lines, format-independent, feeding both ELF32 and `.bin`. QEMU loads ELF segments by `p_paddr`, so a correct ELF32 alone makes QEMU testing exact; real flash needs `.bin`/`.hex` laid out by LMA.
- **The PE engine's constraints leak into raw mode**: base must be non-zero and a multiple of 64 KiB (`ملف_تنفيذي.عين:1011`) — `0x0000_0000` flash is rejected outright; sections are 4 KiB-aligned by PE rules. A bare-metal layout should not go through `اربط` at all.
- **`.data` copy-down and `.bss` clear** are startup code, not compiler features — 15 lines of عين in a `@بدون_مقدمة` reset handler once the symbols exist. `ELF NOBITS` for `.bss` is already there.

### 3.2 Startup and vector table

- arm64 today: entry is "first byte of the image" and the writer plants a `B _start` there; the kernel's `_start` is `@بدون_مقدمة` with `@تجميع` that saves `x0` (DTB), sets `sp` from a symbol via `adrp/add`, and branches (`نواة/بداية.عين:34-55`).
- Cortex-M: word 0 of the image is the **initial `sp` value** and word 1 the **reset address with bit 0 set** (Thumb). So the raw stub (`كعب_القفز_arm64`) is wrong in kind, not in detail: the writer must instead emit no stub and let a `@قسم(".vectors") @محاذاة(…) ثابت متجهات: [N]مقاس = [قمة_المكدس، ابدأ زي مقاس | ١، …]` land at offset 0 — which needs (a) function addresses as data constants with a **Thumb-bit fixup** (`ت_مطلق٣٢_ثمب`), (b) a compile-time symbol for the stack top (linker-provided symbols in general, cf. `__stack_top` in today's probe). `@نداء(مقاطعة)` is simpler than on arm64: the hardware stacks `r0–r3, r12, lr, pc, xPSR`, so a handler is a normal AAPCS function ending in `bx lr` — the spec's §17 text about saving `x0–x30` and `eret` is arm64-only and needs a Thumb clause.
- RV32: reset is a plain address (`mtvec` set by software); `_start` sets `sp` (`la sp, __stack_top`) and jumps; the trap vector is a 4-byte-aligned function (`@نداء(مقاطعة)` must save all caller registers and end with `mret`, i.e. the arm64-style prologue/epilogue, not the M-profile one).
- ESP32-Cx: the ROM bootloader loads an *ESP image* (segment table + checksum) from SPI flash; the second-stage bootloader is normally ESP-IDF's. The practical route is `esptool.py elf2image` on our ELF32 and reusing the ROM's UART (`esptool` present in the installed core).

### 3.3 Output formats

- **Raw `.bin`**: exists (`اربط_خام`), but see 3.1; needs LMA ordering for flash.
- **Intel HEX**: ~120 lines (records of ≤ 32 bytes, extended-linear-address records, checksum) — what `st-flash`, `openocd`, `avrdude`, `nrfjprog` accept.
- **UF2**: ~150 lines (512-byte blocks: magic, family ID — RP2040 `0xE48BFF56`, RP2350-ARM `0xE48BFF59`, RP2350-RISC-V `0xE48BFF5A`, nRF52 `0xADA52840`, SAMD21 `0x68ED2B88` —, target address, 256-byte payload) — the drag-and-drop route needs **no tool at all** on the host: RP2040/RP2350/micro:bit/most Adafruit boards mount as a USB drive.
- **ELF32**: required for `gdb`, `openocd`, `probe-rs`, QEMU `-kernel`, and `esptool elf2image`. `ملف_إلف.عين` is ELFCLASS64 only (`:87, 95-98`); `ELF32` differs in header sizes (52/32/40/16) and field order — a class parameter or a 500–700-line sibling.

### 3.4 Helper routines with no libgcc

Everything the compiler needs beyond the ISA is already "code that writes code" emitted on first use (`محتاج_روتين`, `مولّد.عين:947-953`; `بيئة_التشغيل.اطلّع_روتين_صافي`). A 32-bit bare-metal target adds to that list:

| Routine | Needed on | Notes |
|---|---|---|
| `udiv32/sdiv32/urem32/srem32` | ARMv6-M (no `UDIV/SDIV`) | ~40 lines each of emitted asm; RV32IM and ARMv7-M have hardware divide |
| `udivmod64/sdivmod64` | all 32-bit | the same shift-subtract loop; also `INT64_MIN / -1` check stays in the caller as today |
| `lshl64/lshr64/ashr64` by variable count | all 32-bit | or inline 6-instruction sequences |
| `mul64` (low) via `UMULL`+2×`MLA` / `mul`+`mulhu` | inline | as clang emitted today (Appendix A.2/A.3); *checked* 64-bit multiply overflow needs a helper (`umulh`-style) |
| soft-float `f32`/`f64` add/sub/mul/div/cmp/cvt, sqrt | M0/M3, all RV32 without F/D; `f64` on M4F | the biggest single item (1,500–2,500 lines); the C route gets it from compiler-rt/libgcc |
| `memcpy/memset/memeq/memcmp`, `fmt_int`, `hash`, `char_utf8` | all | direct ports of the existing 32-bit-clean loops |

Division-by-zero and overflow remain explicit checks before the instruction (as in `اطلّع_قسمة`), which is the right shape for RV32 (never traps) and M0 (software divide).

### 3.5 Print and trap paths

- **Contract to keep**: `__ain_write(صنف, مؤشر, طول)` with `١` = stdout, `٢` = stderr (`مولّد.عين:115-117`), `__ain_trap(رقم)` writing `ملف:سطر:عمود: السبب` then exiting with code 3 (spec 04 §2.1), `__ain_exit(كود)`. The corpora compare exactly these three channels, so a bare-metal runtime that provides them makes the existing agree/refuse/differ discipline apply unchanged.
- **Semihosting** (verified today, Appendix A): ARM `bkpt 0xAB` with `r0`=op, `r1`=arg block; RISC-V the `slli/ebreak/srai` triple. `SYS_WRITE0` (0x04) for C strings, `SYS_WRITE` (0x05) on handles from `SYS_OPEN(":tt", 4)` = stdout and `(":tt", 8)` = stderr, `SYS_EXIT_EXTENDED` (0x20) with `{0x20026, code}` → QEMU exits with `code` (42 came back on both M3 and RV32). This is the QEMU oracle path; it costs ~80 lines of emitted asm per ISA and nothing at run time when no debugger is attached only if guarded (on real hardware an unhandled `bkpt` faults — gate it behind a board flag or the `__ain_panic_hook` pattern).
- **UART**: what `نواة/` does (`اكتب_بايت` → PL011 at `0x0900_0000`, `بداية.عين:178-215`); on mps2-an385 the CMSDK UART0 is at `0x4000_4000`, on LM3S6965 UART0 at `0x4000_C000`, ESP32-C3 UART0 at `0x6000_0000`, RP2040 UART0 at `0x4003_4000`. A board file in عين installing a write hook (`__ain_write_hook`, same shape as `__ain_panic_hook`, `بيئة_التشغيل.عين:452-454`) keeps the compiler board-agnostic.
- **RTT** (SEGGER): a ring buffer in RAM named `_SEGGER_RTT` read by the probe; ~120 lines of عين, no ISA dependence; only useful with a J-Link/probe-rs on real boards.
- **Traps**: freestanding `__ain_trap` today branches to `__ain_panic_hook` if the image exported it, else `brk #0xA1A` + `wfi` loop (`بيئة_التشغيل.عين:428-449`). Same design on M-profile (`bkpt` + `wfi`) and RV32 (`ebreak` + `wfi`). `نظام.عند_الوقف` from spec §19 is not in the library (grep found no definition); the kernel writes the global directly.

### 3.6 How the existing `نواة/` path maps

| arm64 `virt` today | Cortex-M | RV32 |
|---|---|---|
| load `0x4008_0000`, entry = byte 0, stub `B _start` | vector table at flash base: `sp`, `reset|1` | entry = `_start` address; `mtvec` set by code |
| `SP = 0` at entry → `@بدون_مقدمة` `_start` sets `sp` from a symbol | hardware loads `sp` from word 0 | `la sp, __stack_top` in `_start` |
| `x0` = DTB pointer | none | `a0` = hart id, `a1` = DTB on `virt`; nothing on ESP32 |
| PL011 `0x0900_0000` | CMSDK/LM3S/board UART, or semihosting | 16550 at `0x1000_0000` on `virt`, SiFive UART on `sifive_e`, or semihosting |
| GICv2 + virtual timer, `@نداء(مقاطعة)` saves 31 regs + `eret` | NVIC + SysTick; handler = plain function | CLINT/PLIC + `mtime`; handler saves caller regs + `mret` |
| `@تجميع` A64 text (`mrs/msr/tlbi/dc`) | needs a Thumb text assembler | needs an RV text assembler |
| MMU, page tables (`.ptab`) | MPU only (optional) | PMP (optional) |
| `--خام --أساس_الصورة`, RAM-flat | ELF32 + regions, `.bin`/UF2/HEX | ELF32 (+ esptool image) |

`test_kernel_qemu.py` is the template for a board test: build, boot under QEMU with a timeout, read what the UART/semihosting said, assert lines — and its `-m 256` trick (make the machine *different* so a hard-coded constant cannot pass) is worth copying for peripheral base addresses.

---

## 4. Oracles per candidate — what exists here, what to add

Inventory verified today (Appendix A):

- **clang 21.1.6** (Swift toolchain): registered targets `aarch64, aarch64_32, arm, arm64, arm64_32, armeb, thumb, thumbeb, wasm32, wasm64, x86, x86-64` — **no riscv**. With it: `ld.lld`, `lld`, `wasm-ld`, `llvm-objdump` (thumb and wasm disassembly verified), `llvm-objcopy`, `llvm-readelf/readobj/nm/size`, `lldb`. **compiler-rt builtins present** for `thumbv7m-unknown-none-eabi` and `wasm32-unknown-unknown`.
- **QEMU 11.1.0**: `qemu-system-arm` CPUs `cortex-m0/m3/m4/m7/m33/m55`; machines `mps2-an385/386/500/505/511/521`, `mps3-an524/an536/an547`, `lm3s6965evb`, `lm3s811evb`, `microbit`, `netduino2`, `netduinoplus2`, `stm32vldiscovery`, `olimex-stm32-h405`, `b-l475e-iot01a`, `musca-a/b1`, plus `virt`, `raspi*`, `vexpress`. `qemu-system-riscv32`: `virt`, `sifive_e`, `sifive_u`, `spike`, `opentitan`, `amd-microblaze-v-generic`. Also `qemu-system-avr`, `-xtensa`.
- **WSL** (Ubuntu 26.04, aarch64): `gdb`, GNU `objdump` 2.46 with `elf64/32-littleaarch64` and **`elf32-littlearm`** (Thumb verified) — no gcc/clang, nothing RISC-V, and the CPU cannot execute A32/T32 user code.
- **capstone 5.0.9** under `py -3.14`: ARM Thumb + MCLASS (verified), RISCV32 + C (verified), x86.
- **Arduino** (`arduino-cli` 1.4.1): cores `arduino:avr` 1.8.8 (avr-gcc 7.3, avrdude, avr-objdump) and `esp32:esp32` 3.3.10 → **`riscv32-esp-elf-gcc` 14.2.0** (multilibs `rv32i`, `rv32imc`, `rv32imac`, `rv32imafc`, `…_zba_zbb_zbc_zbs`, ilp32/ilp32f, `libgcc.a`), `riscv32-esp-elf-objdump/ld/gdb`, `xtensa-esp-elf-gcc` 14.2 (esp32/s2/s3), `openocd-esp32` 0.12, `esptool` 5.3.0. No boards were connected at the time of the probe.
- **node v24.19.0**: runs wasm, i64 via BigInt (verified).
- Not present: `arm-none-eabi-gcc`, generic `openocd`, `probe-rs`, `picotool`, `wasmtime/wasmer`, Python `unicorn`, `pyelftools`, `lief`, LLVM RISC-V.

Per candidate:

| Candidate | Independent disassemblers | ABI witness | Execution witness | To add |
|---|---|---|---|---|
| Thumb-2 native | capstone (MCLASS), `llvm-objdump`, WSL `objdump` — three with no shared ancestry with us; plus an own Python decoder (as `arm64_decoder.py`) | clang `--target=thumbv7m-none-eabi` (+ `-mfloat-abi=hard -mfpu=fpv4-sp-d16` for M4F): a C harness like `test_abi.py` calling `@تصدير` shapes both ways, run in QEMU with semihosting | QEMU M3/M4/M7/M33 boards (verified print + exit code) | real board + `probe-rs` or `openocd` (winget); or RP2040/RP2350 by UF2 drag-and-drop with zero tools; ARMv6-M exit path on `microbit` needs `SYS_EXIT` (A.5) |
| RV32 native | capstone RV32C, `riscv32-esp-elf-objdump`; own Python decoder (small ISA) | `riscv32-esp-elf-gcc` (ilp32) C harness in QEMU `virt` | QEMU `virt`/`sifive_e` (verified) | LLVM with RISC-V (`winget install LLVM.LLVM` gives a third disassembler and `llvm-mc`), Renode for board models, ESP32-C3/C6 via `esptool` |
| wasm32 | `llvm-objdump` (wasm), `WebAssembly.validate` in node; wasm's format is self-validating | none needed (no ABI); the C→wasm route is the second generator | node (verified); browsers | `wasmtime` for WASI runs (winget) |
| Cortex-M via C | n/a (clang is the code generator) | clang itself | QEMU (verified) | as Thumb-2 for hardware |
| RV32 via C | n/a | gcc itself | QEMU (verified) | as RV32 |
| armv7 Linux | WSL `objdump`, capstone, `llvm-objdump` | clang `armv7-linux-gnueabihf` | **none** — needs a 32-bit Linux guest under QEMU or a Pi | build a `virt` armhf image (Alpine/Debian), ~½ day |

Two rules from the project's own record apply: "verify the oracle first" (done for QEMU semihosting, node, capstone RV32/Thumb, the ESP gcc today) and "crash is a third outcome" — a QEMU run that hangs (no `SYS_EXIT`) must be scored as a crash by timeout, not as a refusal; `test_kernel_qemu.boot` already treats the timeout as the end of the run.

---

## 5. The 32-bit question in the checker and IR

### 5.1 Where widths are decided

- `أنواع.عين:133-134`: `حجم_المؤشر: مقاس = ٨`, `محاذاة_المؤشر: مقاس = ٨`. Used at `:1065` (slice/`نص` = `٢ * حجم_المؤشر`) and `:1068` (pointer/reference/function pointer). Nowhere else in `مترجم/` (grep).
- `أنواع.عين:484-487`: `مقاس` and `فرق` registered as 64-bit integers (`صحيح_جاهز("مقاس"، ٦٤، غلط)`), "pointer-sized types of their own, distinct from `ط٦٤`/`ص٦٤`" — the spec says "pointer-sized (8 on all first targets)" (`docs/spec-en/04-semantics.md:11`).
- Everything downstream reads the table: `بتات_النوع`, `حجم`, `محاذاة`, field offsets from `احسب_الترتيب` (`أنواع.عين:27-44` documents the rules: C layout, `نص` 16, `منطقي` 1, `حرف` 4, `مقاس` 8).
- Struct layout, tagged-union layout, optional niches, result layout are all computed in `أنواع` from those numbers; `@حجم`/`@محاذاة`/`@إزاحة` fold in the checker from the same table (`مدقق.عين:4696-4715`); constant folding of `مقاس` arithmetic uses `ت_مقاس`'s bit width (`:3526, 4898, 9062, 10273-10276`).

### 5.2 Where the IR bakes layout

`بناء_تمثيل.عين` writes byte sizes and offsets into IR payloads — `ع_عنوان_مقيس` strides, `ع_انسخ`/`ع_صفّر` sizes, `ع_زائد_إزاحة` offsets — always from `الأنواع.حجم()` / `حقل.الإزاحة` (`:703, 746, 2509, 2577, 2625, 2922, 3042, 3166, 3256, 3411, 3466, 3510, 3729; 1475-1479, 2538-2542, 3551-3555, 3619-3623`). One literal: the trait-object table index `(رأس_جدول_الصفة + فهرس) * ٨` at `:2243` (`رأس_جدول_الصفة = ٣` in `برنامج.عين:673`). `برنامج.عين` and `مدقق.عين` have no 8-byte literals; `تمثيل.عين`'s `الحمولة: ص٦٤` carries constants of any width unchanged.

So the IR is width-clean except one line. With the table set to 32-bit, the same IR builder produces a 32-bit-correct IR.

### 5.3 The checker's target-dependent rules

- `@تجميع` operands must be exactly 64-bit or pointers (`نوع_معامل_تجميع`, `مدقق.عين:10761-10766`; message at `:10746`) — a per-target rule (should read "word-sized").
- `اطبع` refused freestanding (`:12720`); `بره` refused freestanding (`:5439`) and on static Linux (`مولّد.عين:5973-5980`).
- `اربط_المضيف` (`:2653-2678`) — the module-binding-by-target table grows by one row per (OS, machine).
- Arithmetic width rules (`:6410-6422`, which integer types coerce) mention `ت_مقاس` by identity, not by width — unaffected.

### 5.4 The C backend

26 sites in the emitted runtime assume 8-byte words or 16-byte slices (`سي.عين:659, 1073-1074, 1475-1477, 1861, 1925, 2044, 2078, 4778, …` — `ain_ld(p, 8, 0)`, `+ 8`, `(unsigned char[16])`, `uintptr_t[2]`). These become `sizeof(uintptr_t)`-based expressions. `نوع_سي` (`:443-508`) maps by bit width from the table and is clean. `ain_umulh` (`:612-620`) avoids `__int128` already — fine on 32-bit.

### 5.5 Writers and DWARF

`ملف_إلف.عين` is ELF64 by constant (`:87`); `دوارف.عين` writes `address_size = 8` (`:324`) and 8-byte `DW_FORM_addr` (`:284, 294`); `ملف_تنفيذي.عين` is PE32+ (not needed for boards). `مولّد.عين`'s `حجم_وصول` default of 8 (`:225`) and its ~370 literal-8 load/store widths are arm64 emitter code, replaced wholesale by a new backend.

### 5.6 A target descriptor: small

A `نوع هدف` with: name; pointer bits (→ `حجم_المؤشر`, `محاذاة_المؤشر`, `مقاس`/`فرق` width); `ط٦٤` alignment (8 on AAPCS32/ilp32/wasm32; 4 on i386 if ever); smallest instruction (DWARF); capabilities (hardware divide, FPU f32/f64, atomics); calling-convention kind; file format; OS kind (`ويندوز`/`لينكس`/`حر`). Threaded into `جدول_جديد` (the two constants become fields set at `أنواع.عين:486-487, 133-134`), the checker's three flags (`مدقق.عين:609-620` collapse into one), `اربط_المضيف`, `نوع_معامل_تجميع`, `بناء_تمثيل.عين:2243`, `دوارف`, and the driver's four knobs (`سواق.عين:89-103`, `:980-1009`). Roughly 100–200 lines of change, mostly plumbing; the layout engine itself does not change. Two things to audit rather than change: library code that assumes `@حجم(نص) == 16` in a literal (none found by grep in `مكتبة/نظام/`; a full library grep is a ten-minute task), and the golden programs that print `@حجم` values (they will legitimately *differ* on 32-bit and need a 32-bit golden or a width-independent assertion).

Cross-compilation is the only mode that matters: the compiler is 64-bit host code compiling *for* a 32-bit target, and the table is per compilation, so the host's own `مقاس` is never confused with the target's. The compiler does not need to run on a Cortex-M.

---

## 6. What this suggests for the design phase (U3's view only)

1. Take D-a (split the selector out of `مولّد.عين`) and the target descriptor (§5.6) before any third native target; both are refactors the arm64 byte-identity guard can police.
2. Prove the board story on the C route first (2.4, 2.5): 3–6 days to have the golden corpus agree on QEMU `mps2-an385` and `riscv32 virt`, which also delivers the AAPCS32/ilp32 witnesses the native backends will be judged against.
3. wasm32 (2.3) is the cheapest *native* emitter and a third independent witness — and the one target where the "structured control from `ت_عالي`" choice must be made explicitly.
4. Thumb-2 and RV32 native (2.1, 2.2) share the 32-bit selector and the soft-float/64-bit helper work; plan them as one width-parametric effort, RV32 first (simpler encoder, gcc witness in hand, ESP32-C3 hardware likely at hand), Thumb-2 second, ARMv6-M last.
5. The bare-metal file-writer work (regions, ELF32, UF2/HEX, vector-table fixups) is shared by every native board target and by the C route's image step only partly (lld does regions for C) — do it once, next to the descriptor.

---

## Appendix A — Probes run today (2026-09-13)

A.1 `clang -print-targets`: aarch64, aarch64_32, aarch64_be, arm, arm64, arm64_32, armeb, thumb, thumbeb, wasm32, wasm64, x86, x86-64. `clang --target=riscv32-unknown-elf` → "No available targets are compatible with triple". `-print-libgcc-file-name`: `…\lib\clang\21\lib\thumbv7m-unknown-none-eabi\libclang_rt.builtins.a`, `…\wasm32-unknown-unknown\libclang_rt.builtins.a`.

A.2 Cortex-M3: `m.c` (vector table `{&__stack_top, reset}`, `bkpt 0xAB` semihosting `SYS_WRITE0` then `SYS_EXIT_EXTENDED {0x20026, 42}`), `m.ld` (FLASH at 0, RAM at 0x20000000). `clang --target=thumbv7m-none-eabi -mcpu=cortex-m3 -O1 -ffreestanding -nostdlib -fuse-ld=lld -Wl,-T,m.ld` → `m.elf` 66,252 B, `llvm-objcopy -O binary` → 88 B. `qemu-system-arm -M mps2-an385 -cpu cortex-m3 -nographic -semihosting-config enable=on,target=native -kernel m.elf` → prints `cortex-m3 semihosting: hello`, **exit code 42**. Same ELF on `lm3s6965evb`: same.

A.3 RV32: `r.c` (`_start: la sp; call main`, semihosting triple, same ops), `r.ld` (RAM at 0x80000000). `riscv32-esp-elf-gcc -march=rv32imc_zicsr_zifencei -mabi=ilp32 -O1 -ffreestanding -nostdlib -T r.ld` → `r.elf` 5,000 B. `qemu-system-riscv32 -M virt -bios none -nographic -semihosting-config enable=on,target=native -kernel r.elf` → prints `rv32 semihosting: hello`, **exit code 42**. `riscv32-esp-elf-objdump -d` and capstone (`CS_ARCH_RISCV, CS_MODE_RISCV32|RISCVC`) agree on `_start` (`auipc sp,0x800; mv sp,sp; c.jal main`).

A.4 Thumb disassembly of a clang `-c` object: `llvm-objdump -d` and WSL `objdump -d` both print `sdiv r0,r0,r1; bx lr` and `push {r7,lr}; umull r12,lr,r2,r0; mla …`; capstone MCLASS decodes `bx lr`, `push {r7, lr}`, `add r7, sp, #0`.

A.5 Cortex-M0 (`thumbv6m`, `-M microbit`): printed the line, then `qemu: fatal: Lockup: can't escalate 3 to HardFault` at `SYS_EXIT_EXTENDED` (exit 127). Retry with `SYS_EXIT` (0x18, `r1 = 0x20026`) or `-M mps2-an385 -cpu cortex-m0` before relying on it.

A.6 wasm: `clang --target=wasm32-unknown-unknown -O1 -nostdlib -Wl,--no-entry -Wl,--export-all` → `t.wasm` 582 B; `llvm-objdump -d` shows `local.get 0; local.get 1; i32.div_s`; node: `f(7,2)=3`, `g(3000000000n,3n)=9000000000n`.

A.7 QEMU machine lists, WSL `objdump -i`, `arduino-cli core list`, toolchain paths: see §4.

## Appendix B — Cost calibration from the commit log (`git log --date=iso`)

| Milestone | First | Done | Wall clock | Commits | Lines |
|---|---|---|---|---|---|
| x64 encoder verified by capstone | 2026-09-11 08:15 (`3960250`) | | | | 866 |
| x64: IR path default + seam (`مش_arm64`) | 2026-09-11 10:32 (`085ab57`) | | | | |
| x64: golden corpus 58/58 | | 2026-09-11 21:11 (`fde7430`) | **13 h** from encoder | | |
| x64: floats, formatting, self-host, suites 76/71 | | 2026-09-13 05:58 (`46ffd67`) | ~46 h | 17 on `خلفية/*س٦٤*` | 3,109 + ~1,350 in `مولّد` |
| C backend first slices | 2026-09-11 22:18 (`7c5c4d8`) | | | | |
| C backend: whole compiler through C, fixed point | | 2026-09-12 23:55 (`84a98f1`) | ~26 h | | 6,261 |
| C backend: corpus 62/62 | | 2026-09-13 02:01 (`9feb885`) | | 47 total | |
| ELF64 writer, first program under WSL | 2026-09-11 08:30 (`20e2f3b`) | | | | 1,117 |
| Linux arm64 corpus on ELF; Linux x64 on `ainbox`; Linux self-host | | 2026-09-13 01:25 / 02:01 / 06:48 | | | + runtime svc paths + 3 library modules |
| DWARF 4 judged by readelf/gdb/addr2line | | 2026-09-13 03:59 (`cdfcb2c`) | one commit | | 441 |
| `@تجميع` A64 text assembler → first kernel boots on QEMU | 2026-09-09 13:49 (`1d3c0f1`) | 2026-09-09 21:58 (`b1f61bb`) | ~8 h | | |

The estimates in §2 use these as the unit: ~4,500 lines and one day for a same-width native backend with an existing writer and a local CPU; ~6,000 lines and one day for a second generator whose target semantics are already defined (C). A 32-bit native target has neither advantage and adds a new writer and an emulator harness, hence the 3–5× line multiplier and the 12–24-day ranges.
