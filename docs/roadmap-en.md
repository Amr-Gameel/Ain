# عين — Roadmap

**Status of this document:** working plan, revised against the state of the repository on 2026-09-16 (the first table below is the state).
It implements the stage plan fixed in `docs/spec/01-overview.md` §2 and `docs/spec/06-bootstrap-subset.md` §1 and §7.
Where this document adds detail the specification did not fix, it says so. Where measurement on the
development machine contradicts the specification, it says that too, and the specification gets an
erratum. There was exactly one such place — §5.1 of Part 6, Decision D-1 — and it has been filed: the
specification now says stage 0 emits ASLR-capable images with a `.reloc` section.

> **Status update (2026-09-13) — the portability plan: targets, threads, boards.** Six new milestones
> (M11–M16) were added after research, a design panel and an adversarial review of three questions: how
> one source runs on every target without text-skipping conditional compilation, how threads can be
> expressive and safe with no runtime, and how to reach the hobbyist, robotics and production
> microcontroller boards actually in use, plus WebAssembly, without turning عين into an interpreted
> language. The detailed plans are `مترجم/خطة-الهدف.md` (M11), `مترجم/خطة-الخيوط.md` (M12) and
> `مترجم/خطة-اللوحات.md` (M13–M16); the evidence is in `docs/بحث/٢٠٢٦-٠٩-١٣-المنصات/`. Decisions D-20…D-31
> and an amendment to D-8; open items O-6…O-16; M10 is split into M10-A/M10-B with four conditions. **The
> Arabic roadmap is normative.** ~~These plans await the owner's go~~ — **as of 2026-09-15 M11–M16 and M10-A are
> done** except TSan and the hardware witnesses; the status sits under each milestone.

> **Status update (2026-09-17) — the whole picture in one place.** Every line was measured against the
> repository (commits `acdaea9`, `3ee4e54` and later), and the full gate (`bootstrap/tests/gate/بوابة.py`)
> passed before each commit. **The Arabic roadmap is normative.**
>
> | Milestone | State |
> |---|---|
> | M0–M2 | ✅ done |
> | M3 tooling | ✅ done, and **the whole repository is formatted** (306 files, 2026-09-17); `test_repo_formatted.py` in the gate catches any file that drifts |
> | M4–M5 | ✅ done |
> | M6 language completion | ✅ spec samples 23 of 23; supertraits enforced; a default overridden by the type is visible through `&أي`; O-5 closed |
> | M7 Windows quality | ✅ done (`DWARF` on Linux, Windows and macOS) |
> | M8 | ✅ done |
> | M9 | ✓ Linux and macOS: **native Mach-O written by عين** (2026-09-23) — the compiler is a signed Mac image that rebuilds itself `ن١ == ن٢ == ن٣` with no `clang`; from zero, `clang` builds only the loader; native `@محلي_للخيط` done too; and **the Mac plan is finished**: macOS is a full host (the default target, `شغّل`/`اختبر`, the whole gate runs there) and lldb reads the native image's `DWARF` (`مترجم/خطة-ماك.md`) |
> | M10 | ✓ except a run on real x64 Windows (`ainwin` is off: the name `amr-pc` still resolves to 192.168.1.185 but the machine answers neither LLMNR, ping nor SSH) |
> | M11 | ✅ done |
> | M12 | ✅ A, B and C; macOS threads run natively and through C (`pthread`, `os_sync`) |
> | M13–M16 | ✓ except hardware (Pico 2, Nucleo, ROS 2); x64 freestanding is now complete (Intel `@تجميع`, `@نداء(مقاطعة)` with a frame, `@محلي_للخيط`, an x64 kernel on QEMU) — and **the boot path itself is عين now** (2026-09-17): a 32-bit mode in the assembler, memory protection, and a timer interrupt |
> | M17 | ✅ **acceptance met: 10 of 10 inside 1.5×, geomean 1.16×** (was 1.29×): 17-c NEON vectors (`ضرب_مصفوفات` 2.02× → 1.41×), 17-g slices as two words (`تعابير` 1.62× → 0.90×), 17-a devirtualization, and constant-branch folding after CSE (`كلمات` 1.47×). a 17-d batch (first-byte filtering in نص.دوّر) and a 17-f batch (the range lattice) landed too. **On the Mac (2026-09-23, native Mach-O against the Mac's clang):** geomean ×1.12, worst ×1.37, after fill loops became `__ain_memset` (`غربال` ×1.50 → ×1.37); `bench/قيس.py` runs there. **17-e landed (2026-09-24): wasm at ‑O1 from the low IR**, ×1.57–×13 on `bench/` under node. **x64 (2026-09-27, on a Linux x64 box):** SSE2 vectors (`ضرب_مصفوفات` 1.66 s → 0.70 s, clang -O2 0.43 s) and slices as two words under SysV (`تعابير` 6.82 s → 5.99 s). SWAR scanning landed 2026-10-01 (17-d: a rare needle in 32 MB × 10 102 → 18 ms). Left: x64 fill loops (17-f closed: what remains cannot be proven locally) |
> | Year-two ownership (Part 4 §13.2) | ✅ `تنضيف` and linear moves; ◐ local borrow checker (4 rules; found 21 sites in the compiler itself) |
>
> **-O1 self-build: 8.5 s** (was ~145 s): 57% of the time was inside a byte-at-a-time `__ain_memcpy`, and the
> inliner rebuilt every callee from scratch for every caller.
>
> **Open, not waiting on hardware:**
>
> 1. **M17 (acceptance met; the rest is upside):** ~~17-e wasm on the low IR~~ (landed 2026-09-24), ~~the rest of 17-d (word-wise SWAR
>    scanning)~~ (landed 2026-10-01: aligned words only, 3–10× on long scans — see 17-d), and ~~the rest
>    of 17-f~~ (measured and closed 2026-09-24: a call summary would remove under 1% — see 17-f below);
>    ~~vectors on x64 (SSE2) and slices-as-words on Linux x64 (SysV)~~ (landed 2026-09-27, measured on the new
>    Linux x64 box, run on Windows x64 2026-09-28); ~~fill loops on x64~~ (landed 2026-09-28: the routine existed
>    since M8 but wrote one byte at a time and the generator kept fill loops off on x64 — it now writes 8 at a time
>    and the loops are on; filling 16 MiB 200 times on the Linux box went from 5.35 s to 0.79 s).
> 2. **Borrow checker:** ~~a loop using the reference before the mutation in the same body~~ (done 2026-09-23, in every loop
>    form including `لف`, and a mutation followed by `كمّل`), ~~a returned reference to a local~~ (done 2026-09-23: §13.1 rule 3 was
>    specified but not enforced), references stored in a struct (left to the programmer by the spec), ~~`شوف` and optionals~~ (a `شوف` arm was
>    already covered; through `فيه(&…)`, `لو فيه` and a copied reference since 2026-09-23); ~~library containers do not implement `تنضيف`~~ (done 2026-09-24: `قايمة` and `قاموس` own their owned elements, and `ملك[ت]` opts in — Part 4 §13.2).
> 3. ~~**x64:** the NaN payload differs between the two generators~~ — **fixed in `47d4986`** (the tree generator
>    now evaluates left then right) and `test_vectorize` checks it in the gate; this line had been left here stale.
> 4. **Tooling:** O-2 the gate exists and needs a scheduled task set up by the machine's owner; O-3 diagnostics,
>    hover types, go-to-definition and completion work (`--تشخيص_json`, `--عند`, `--اللي_ينفع`); O-4 an RTL
>    panel only (not an editor).

> **Status update (2026-10-13) — closing the remainder.** Every item that was marked "not yet" and can be done on
> this Mac (QEMU, clang, node, z3) was done, or measured and the reason recorded; details are in D-11-r below
> ("closing the remainder"). The gate passes on macOS (the stages that need `ainbox` and Windows are skipped by name:
> none of the three machines answers). **Landed:** Owais requests ق-٤٣ (`عويس-x64`, run on Owais itself under QEMU),
> ق-٤٤ and ق-٤٥; `ريسك٦٤` boards from a descriptor; the prover (non-linear arithmetic, a computed effect for calls
> without contracts, and `@بيكتب`); `wasm64`; DWARF (types, globals and thread-locals, Owais images on x64 and RV64,
> exact -O1 locations); `نظام.عند_الطباعة` and `عند_الوقف` across the rows, freestanding backtrace,
> `ذرّيات = مقاطعات`, trap election, the literal inventory; the rest of the Part 7 library, `قفل_قراءة_كتابة` and
> `ورشة`, WASI (`fd_readdir` and time); the arm64 assembler leftovers, `==` on any slice, the `_بترتيب` twins (O-16),
> generic functions as surface elements; operator traits, a checked
> `@اشتق(نسخ)`, move capture and seeded `عشوائي`; and defects caught on the way (double cleanup, float-literal
> rounding, the overflow flag on `ريسك٦٤`).
>
> **What is left, and why:**
>
> * **Hardware:** Pico 2/RP2350, RP2040 `boot2`, Nucleo, micro-ROS, `عين احرق`; Pi 5, I²C, PREEMPT_RT, CAN; a real
>   `ريسك٦٤` board.
> * **Another machine** (`ainbox`, `ainwin`, `ainarm` do not answer): the gate's Linux x64 stage and Windows x64
>   corpus; Awwam ط-٦ on Windows arm64; running sockets, randomness, random file access and `عند_الوقف` on Windows
>   and Linux (built only); gdb on Linux DWARF; `@محلي_للخيط` in `.so`/`.o`/DLL; `.pdata` epilogs; ROS 2;
>   jextract/ClangSharp/koffi; `ReadConsoleW`; the x64 `xchg` cost.
> * **Owner decisions:** O-8 (float default without an FPU), O-9, O-10 (`@تجميع` through C), O-11, O-12, registering
>   the nightly task (O-2), digits in diagnostics (D-4), an FMA flag, `bootstrap-c`, Developer Mode for lldb.
> * **Sized but not done:** DWARF location lists for register-resident values at -O1 (needs a debug-value
>   instruction in the low IR); atomics in the low IR (so the `_بترتيب` twins fold at the caller); PLIC dispatch, a
>   payload-free `.bss` and `ريسك٦٤` boards through C; `قفل_عتاد`; `عند_الطباعة`/`عند_الوقف` on `ريسك٦٤`, wasm and
>   freestanding x64; `@محلي_للخيط` on RV32E, Cortex-M and RV64; a stack walker on x64 and the 32-bit rows;
>   `--كائن`/shared libraries on macOS and variadic `بره` there; the wasm -O1 unit size; explicit `@متّجه`;
>   `&أي دالة`, associated-type binding in bounds and the second inference pass (from the closure and iterator logs).
> * **On Owais's side:** updating the kit and applying ق-٤٣/٤٤/٤٥ and the `@بيكتب` contracts to `صفحات.عين` (the
>   reply is in its `خطة/مطلوبات-من-عين.md`).

---

## 1. Vision and acceptance criteria

عين is a foundational systems language whose keywords are Egyptian Arabic and whose native writing
direction is right-to-left. It compiles ahead of time to native machine code with no garbage collector,
no reference counting, no exceptions, no hidden allocation and no runtime scheduler; every allocation
names its allocator and every deferred cleanup is written by the programmer. It is meant to be the
language you would reach for instead of C++ when writing a kernel, a driver, a runtime or a compiler —
including its own compiler, which is the point of the whole exercise: the reference compiler is written
in عين and compiled by itself, and the only thing that ever needs a foreign toolchain is the disposable
Python stage-0 compiler that bootstraps the first native binary out of nothing.

The seven requirements, restated as acceptance criteria that can be checked rather than argued about:

| # | Requirement | Acceptance criterion |
|---|---|---|
| R1 | **Egyptian Arabic, read aloud** | Every one of the 41 keywords in Part 2 §9 is implemented with its documented normalization fold; `tests/programs/` contains at least one program per keyword; a native Egyptian engineer reads three sample programs aloud without stumbling. |
| R2 | **Right-to-left is native, not a skin** | A `.عين` file opened in the VS Code extension renders as RTL paragraphs with correctly mirrored brackets and no reordering surprises; the lexer rejects U+202A–U+202E and U+2066–U+2069 everywhere including strings and comments; `عين نضّف` round-trips every file in the repository to a fixpoint. |
| R3 | **GC-free, nothing hidden** | No allocation happens without an explicit `&مخصص` argument. Grep of the stage-1 compiler's own source finds zero allocations outside allocator-taking calls. A freestanding build (`--بدون_نظام`) links with no CRT, no import library and no runtime beyond the entry stub. |
| R4 | **Replaces C++ for new systems work** | Value semantics, tagged unions with exhaustive `شوف`, monomorphized generics with trait bounds, traits instead of virtual functions, no exceptions, no class hierarchies. Credibility test: the self-hosted compiler itself (M4–M6) is a non-trivial systems program written entirely in عين with no C dependency. |
| R5 | **Self-hosting** | `عين٢` and `عين٣` are byte-identical (M5), checked nightly, and stage 0 is deleted from the critical path afterwards. |
| R6 | **arm64 and x64, Windows then Linux and macOS** | The same `tests/programs/` suite passes on Windows arm64 (M2), Windows x64 (M8), Linux x64/arm64 and macOS arm64 (M9). |
| R7 | **Errors surface early and mean one thing** | Overflow, divide-by-zero, out-of-bounds, null unwrap and non-exhaustive `شوف` are compile errors when knowable and traps in *every* build mode when not; `tests/traps/` asserts the exit code and message of each trap. |

---

## 2. Bootstrap strategy

### Why Python stage 0 emitting arm64 PE directly

The development machine — a Qualcomm Windows 11 Home arm64 laptop — has Python 3.14, Node, Git, CMake and
Visual Studio 2022 **without the C++ workload**. No `cl.exe`, no `clang`, no `gcc`, no `lld`, no Rust, no
Zig, no Go. A bootstrap that begins "first install a C compiler" begins with the dependency the project
exists to remove. Emitting PE32+ machine code straight from Python removes it entirely: one interpreter,
standard library only, no linker, no CRT, no import libraries. M0 has already proved this is not wishful
thinking.

The cost is accepted openly: stage 0 is a naive stack machine, roughly ten instructions per statement, no
register allocation, no debug information. Its output is slow and hostile to debug — fine, because stage 0
compiles exactly one interesting program in its life, the stage-1 compiler, and is then thrown away.

### Why a C backend second, and why not LLVM first

LLVM is the obvious backend and the wrong *first* one here, for three project-specific reasons.
**(1) It cannot bootstrap this machine:** the Windows-on-arm64 installer is ~400 MB and still needs MSVC
headers and libraries (absent) or a mingw sysroot to link anything, so it moves the "install a C toolchain"
problem to the first commit instead of removing it. **(2) It would hide the ABI:** getting Windows arm64
AAPCS64 right — `x8` indirect results, 16-byte aggregate rules, `x18` untouchable, self-emitted stack
probes — is a *requirement* of the language, and writing the encoder tests those rules directly rather than
delegating them to a library that would have to be re-learned when the self-hosted backend is written.
**(3) It is a permanent dependency in the wrong direction:** a self-hosting language whose only backend is
a 30-million-line C++ project has not replaced C++.

The **C backend** (M8) is a different animal and earns its place: a few thousand lines that make عين
bootstrappable on *any* host with a C99 compiler without shipping binaries, and the cheapest route to a
first Linux and macOS port (M9) because it borrows the host's ABI knowledge instead of reimplementing it.
Its output is compiled once, to produce a native عين compiler on that host, which then takes over. LLVM
remains a plausible *optional* backend in year three for `-O2`-class optimization; it will never be on the
bootstrap path.

### What "self-hosting proven" means

Precisely this, and nothing looser:

```
عين٠.py + مترجم/  →  عين١.exe          (Python compiles the stage-1 source)
عين١.exe + مترجم/  →  عين٢.exe          (the compiler compiles its own source)
عين٢.exe + مترجم/  →  عين٣.exe          (and again)
sha256(عين٢.exe) == sha256(عين٣.exe)     ← the proof
```

`عين١` and `عين٢` are *not* expected to match — `عين١` came from a different compiler with different code
generation. `عين٢` and `عين٣` came from compilers built from identical source, so any difference between
them is a bug: non-determinism in hash-map iteration order, in symbol mangling, in temporary file names, or
a timestamp leaking into the PE header. This is the single most informative test in the project — it
exercises every phase against the largest program the compiler will ever see — and it runs nightly from M5
onward, forever.

---

## 3. Milestones

Effort is stated in **focused days for one developer working with an AI pair** — days of real,
uninterrupted work, not calendar days. A self-hosting compiler is a multi-month project; the totals at
the end of this section are deliberately not flattering.

---

### M0 — Machine-level foundation ✅ DONE

**Goal.** Prove that a Python process on this laptop can produce a running native arm64 Windows
executable with zero external tools.

**Deliverables (all present in the tree today).**

| Path | Lines | What |
|---|---|---|
| `bootstrap/ain/backend/arm64/encoder.py` | 2033 | 237 AArch64 encoders: move-wide, add/sub imm/reg/extended, logical immediates, bitfield/shift/extract, `adr`/`adrp`, mul/div/`msub`/`smulh`, `csel`/`cset`, branches, `blr`/`ret`/`brk`, load/store imm and pair, FP `fadd/fsub/fmul/fdiv/fcmp/fmov/scvtf/fcvtzs` |
| `bootstrap/ain/backend/arm64/asm.py` | 453 | Labels, forward references, symbol fixups (`PAGE21`, `LO12`, `LO12_LDR_n`, `BRANCH26`), alignment, section-relative emission |
| `bootstrap/ain/backend/pe.py` | 928 | PE32+ writer for arm64 and x64: headers, sections, synthesised `.idata` (descriptors, ILT, IAT, `__imp_F` symbols) and `.reloc` from `DIR64` fixups |
| `bootstrap/tests/arm64_decoder.py` | 1273 | An *independent* AArch64 decoder — the encoder is checked against it, not against itself |
| `bootstrap/tests/pe_inspect.py` | 1101 | An independent PE parser, likewise |
| `bootstrap/tests/test_*.py` | 5461 | 159 tests, including end-to-end execution of produced `.exe` files |

**Acceptance test (passing).** `cd bootstrap && py -3.14 -m unittest discover -s tests -v` → **159 tests,
OK, 7.4 s.** Encoder output is validated by decoding it back; PE output by an independent parser *and* by
running the resulting `.exe` on this machine.

**Dependencies.** None. **Effort.** Already spent (~15 days).

**Findings carried forward.** (a) The PE writer already emits base relocations and sets `DYNAMIC_BASE` for
arm64, because Windows 11 arm64 rejects a non-relocatable image outright — Part 6 §5.1 has been corrected
to say so; see D-1. (b) `pe.py` is machine-agnostic and already accepts `machine='x64'`, so M8 needs a new encoder,
not a new object writer. (c) **Missing:** no export directory (`.edata`), so `@تصدير` is unimplemented —
acceptable until M7.

---

### M1 — Stage-0 front end: lexer, parser, checker for عين-٠ ✅ DONE

**Goal.** Turn `.عين` text into a fully typed, monomorphized IR with diagnostics good enough to write a
compiler against. No code generation.

**Deliverables.** `bootstrap/عين٠.py` — the driver (ASCII shim `ain0.py`), whose first line must be
`sys.stdout.reconfigure(encoding="utf-8")` (Risk R-2). `ain/lexer.py` (~450): the full Part 2
normalization table, three digit scripts, `،؛؟` and ASCII twins, `≤ ≥ ≠` and digraphs, nested `/* */`,
`"…"`/`سي"…"`/`'ح'`/`ب'a'`, `ISTRING` with `{تعبير}` and `{تعبير:x}`, the `طول ما` merge, the §8 newline
rules, rejection of U+202A–U+202E / U+2066–U+2069 / U+061C. `ain/ast.py` (~250). `ain/parser.py` (~1200):
recursive descent plus Pratt, the type-or-expression bracket disambiguation of Part 3 §7, two passes.
`ain/checker.py` (~900): local bidirectional inference, literal fitting, the Part 4 §3 conversion list,
`خلي` immutability, definite assignment, `شوف` exhaustiveness with the missing-variant list,
unused-result-is-an-error, module resolution and `عام` / `عام(قراءة)`. `ain/mono.py` (~350): monomorphization by
mangled name `مسار.اسم$args` with per-instantiation re-check. `ain/diagnostics.py` (~200). Golden dumps in
`bootstrap/tests/golden/`.

**Acceptance test.** `عين٠.py افحص` type-checks every `[عين-٠]`-marked sample in `docs/spec/05-samples.md`
(18 of 23) clean; ≥ 120 golden token/AST/IR dumps match byte-for-byte; ≥ 60 programs in
`bootstrap/tests/errors/` fail with the exact asserted diagnostic text and source span; the normalization
table has one exhaustive unit test per row of Part 2 §2.1.

**Dependencies.** None — independent of M0, can proceed in parallel. **Effort. 25–35 days**; the parser is
mechanical, the checker's exhaustiveness and definite-assignment passes and the diagnostic quality are
where the days go. **Risks.** Bidi-correct diagnostics are harder than they look — a caret under a token
in an RTL paragraph is not a column count. *Mitigation:* render in logical order wrapped in U+2066–U+2069
isolates and test by byte comparison, never by eye.

---

### M2 — Stage-0 code generation and the عين-٠ prelude ✅ DONE

**Goal.** `hello world` → the full عين-٠ prelude, all running natively on this laptop. Ordered so that
something runs at the end of every week:

1. **Hello world** — entry stub, `بره "kernel32"` → `GetStdHandle`/`WriteFile`/`ExitProcess`, a `.rdata`
   literal, one `bl`. First native `.exe` produced by the language.
2. **Functions, locals, integers** — AAPCS64 prologue/epilogue, frame slots, `adds`+`b.vs` → `brk #0xF000`,
   `sdiv`/`msub` with zero and `MIN/-1` checks, `cmp`+`cset`, short-circuit `و`/`أو`/`مش`, `زي`.
3. **Control flow** — `لو`/`والا` as statement and expression, `طول ما`, `لحد ما`, `لف` with `اخرج قيمة`,
   `لكل` over ranges, labeled `اخرج`/`كمّل`.
4. **Structs, arrays, slices, unions, `شوف`** — C layout, `ldp/stp` copy loops, two-word slices in `x0:x1`
   with bounds checks, tag-first unions, the `شوف` compare chain.
5. **Generics** — one emitted copy per instantiation, driven by M1's mono table.
6. **`؟` / `والا`** — the `ت؟` niche and tagged forms, `ت والا غ` as `{tag, union}`, postfix `؟` early exit.
7. **`بعدين`** — deferred statements copied inline in reverse order at *every* exit (fall-through, `رجّع`,
   `اخرج`, `كمّل`, `؟`), `بعدين لو مشكلة` only on the `مشكلة` exits.
8. **The prelude in عين-٠** (`مكتبة٠/`, ~1500 lines) — `نظام.ويندوز` and the UTF-8 ↔ UTF-16 codec **first**
   (Part 6 §1), then `ذاكرة` (`مخصص` as a concrete struct of three function pointers, `صفحات` over
   `VirtualAlloc`, `ساحة` bump arena, `انسخ/املا/قارن` as `@مدمج` declarations the code generator fills in),
   `نظام.مخصص_عمومي`,
   `قايمة[ت]`, `قاموس[م، ق]` (FNV-1a, open addressing), `نص` and `مسودة`, `نظام.ملفات`.

**Deliverables.** `ain/codegen.py` (~1500), `ain/lower.py` (~400), `ain/traps.py` (trap message table),
`مكتبة٠/*.عين` (~1500 lines of عين), `tests/programs/*.عين`, `tests/traps/*.عين`.

**Acceptance test.** `tests/programs/*.عين` — the 18 `[عين-٠]` samples plus ~200 golden programs — build
with `عين٠.py ابني` and, when run on this laptop, produce the expected stdout byte-for-byte and exit code.
Each `tests/traps/*.عين` aborts with the documented message and a non-zero code. The UTF-8 ↔ UTF-16 codec
is differential-tested against Python over every scalar in `0..0x10FFFF` minus surrogates, plus malformed
input.

**Dependencies.** M0, M1. **Effort. 40–55 days**; the عين-٠ library is a third of it and is the first real
program written in the language, which means it also *finds* the language's bugs.

**Risks.** *ABI mistakes* — 16-byte aggregates, HFAs, `x8` indirect results and varargs-in-`x`-registers
are the classic AArch64/Windows traps; mitigated by a dedicated `tests/abi/` suite calling out to
`kernel32` functions of every shape, and from M8 calling in from a C harness. *Console output* — measured
here: the console code page is already 65001 but Python's stdout defaults to cp1252 and raises on Arabic
(`py -X utf8` fixes stage 0), and `WriteFile` of UTF-8 to a console handle is unreliable, so `اطبع` must
call `GetConsoleMode` and use `WriteConsoleW` with UTF-16 for consoles, `WriteFile` for pipes and files.
**`GetConsoleMode` and `WriteConsoleW` must be added to the `نظام.ويندوز` bindings of Part 6 §4.**

---

### M3 — Tooling: building real applications on this laptop ✅ done (the repository itself is not yet formatted)

**Goal.** Stop invoking a Python module by path. Make عين something you can edit, build, run, test and
read comfortably on the machine it was born on.

**Deliverables.**

- **CLI** — `عين ابني` / `شغّل` / `اختبر` / `افحص` / `نضّف`, via a `عين.cmd` shim on `PATH` forwarding to
  `py -3.14 -X utf8 عين٠.py` (plus an ASCII `ain.cmd`); the package file `عين.حزمة` (~80 lines to parse).
- **Test runner** — `عين اختبر` discovers `tests/programs/*.عين`, compiles, runs, diffs stdout and exit
  code, reports in Egyptian, `--بالتفصيل` for detail, parallel across cores.
- **Error messages with carets** — multi-line spans; "did you mean" over the *normalized* key so `قائمة`
  suggests `قايمة`; the missing-variant list for `شوف`; the Part 2 §6 hint `س وص` → «قصدك `س و ص`؟».
- **VS Code setup.** VS Code **1.135.0 is installed** at `C:\Users\amrsh\AppData\Local\Programs\Microsoft VS Code`,
  `code` is on `PATH`, 26 extensions present, none RTL-related. Ship `editor/vscode-ain/` with a language
  contribution (`"id": "ain"`, `"extensions": [".عين", ".ain"]`, bracket pairs, `//` and `/* */`), a
  `syntaxes/ain.tmLanguage.json` TextMate grammar (41 keywords matched against canonical *and* folded
  spellings — `رجّع|رجع`, `دالة|داله`, `والا|وإلا|ولا` — built-in type names, all three digit scripts,
  `@…` attributes, `"…"` with `{تعبير}` as an embedded scope, `سي"…"`, `'ح'`, `ب'a'`, nested comments),
  and a committed `.vscode/settings.json`:
  ```jsonc
  {
    "[ain]": {
      "editor.fontFamily": "'Kawkab Mono', 'Dubai', 'Segoe UI', 'Cascadia Mono', monospace",
      "editor.fontLigatures": false,
      "editor.renderControlCharacters": true,
      "editor.unicodeHighlight.invisibleCharacters": true,
      "editor.unicodeHighlight.ambiguousCharacters": true,
      "files.encoding": "utf8", "files.eol": "\n", "editor.wordWrap": "off"
    },
    "files.associations": { "*.عين": "ain" }
  }
  ```
  `renderControlCharacters` and the `unicodeHighlight` pair are not cosmetic — they are the Trojan-Source
  defence *in the editor*, complementing the lexer's outright rejection of the bidi controls.
- **Fonts, measured here.** Kawkab Mono and Noto Sans Arabic are **not** installed. Installed and
  Arabic-capable: Dubai (4 weights), Segoe UI, Tahoma, Arabic Typesetting. Cascadia Mono/Code are
  monospace with **no Arabic coverage at all**. The chain above therefore renders correctly today with
  Dubai doing the Arabic work, and improves if [Kawkab Mono](https://makkuk.com/kawkab-mono/) (free,
  Arabic monospace on DejaVu Sans Mono metrics) or Noto Sans Arabic is installed by hand — neither is in
  `winget`, so this stays a manual, optional step, never a build dependency.
- **RTL honesty.** VS Code has no per-file RTL paragraph direction. Until one exists, the practical setup
  is bidi-correct *runs* inside an LTR paragraph — legible and editable, not what the specification
  imagines. This is the project's largest unsolved usability item; see Risk R-1 and O-4.
- **A minimal formatter** — `عين نضّف`: canonical punctuation (`,`→`،`, `;`→`؛`, `?`→`؟`), `<=`→`≤`,
  `>=`→`≥`, `!=`→`≠`, canonical keyword spellings (shadda restored on `رجّع كمّل طبّق`), `ولا`→`والا`, one
  `بره` parameter per line, an RLM before any Latin-leading line, stray bidi marks removed. Idempotence is
  the test, not aesthetics.

**Acceptance test.** `عين ابني examples/مرحبا.عين && ./مرحبا.exe` prints `مرحبا يا دنيا` correctly both in
a terminal and through a redirected pipe. `عين اختبر` runs the whole suite and reports in Egyptian.
`عين نضّف --تأكد` over every `.عين` file reports zero changes, and formatting twice is byte-identical. The
extension installs from a `.vsix` built with `npx vsce package` (Node 24 is present) and colours all 23
Part 5 samples.

**Dependencies.** M2. **Effort. 15–20 days** — TextMate grammar 3–4, formatter 5–6, the rest CLI and test
runner. **Risks.** The grammar is a second, informal definition of the lexer and will rot; *mitigation:*
generate its keyword alternation from the same table the lexer uses and fail a test when they disagree.

---

### M4 — Stage-1 compiler, written in عين-٠

**Goal.** Rewrite the compiler in its own language, module for module, mirroring stage 0 so that
differential testing is possible at every step.

**Deliverables.** `مترجم/`, shaped like `bootstrap/ain/`:

| Stage-0 (Python) | Stage-1 (عين-٠) | ≈ lines of عين |
|---|---|---|
| `ain/lexer.py` | `مترجم/محلل_لفظي.عين` | 900 |
| `ain/ast.py` | `مترجم/شجرة.عين` | 600 |
| `ain/parser.py` | `مترجم/محلل.عين` | 2600 |
| `ain/checker.py` | `مترجم/فاحص.عين` | 2200 |
| `ain/mono.py` | `مترجم/توليد_عام.عين` | 800 |
| `ain/codegen.py` | `مترجم/خلفية/آرم٦٤.عين` | 3200 |
| `ain/backend/arm64/*.py` | `مترجم/خلفية/مشفر٦٤.عين` | 2400 |
| `ain/backend/pe.py` | `مترجم/خلفية/بي_إي.عين` | 900 |
| `ain/diagnostics.py` + driver | `مترجم/تشخيص.عين`, `مترجم/رئيسي.عين` | 900 |

Roughly **14,500 lines of عين-٠** — a bigger program than the language's own specification, written in a
subset with no closures, no traits, no tuples and no iterators. That constraint is the point: everything
the stage-1 compiler needs, stage 0 can already compile.

**Acceptance test (differential, per module, continuous).** For every file in `tests/programs/` and in
`مترجم/` itself, `عين٠.py` and `عين١.exe` must produce identical **token streams**, then identical **AST
dumps**, then identical **typed IR dumps**, then identical **`.exe` bytes** — each column switched on as
its module lands, so a regression localizes to one phase within minutes. The milestone completes when
`عين٠.py` compiles `مكتبة٠/` + `مترجم/` into a working `عين١.exe` that passes the whole
`tests/programs/` suite.

**Dependencies.** M2 (stage 0 must compile عين-٠ completely), M3 (the CLI and test runner are how this is
worked on daily). **Effort. 60–80 days** — the largest milestone. Translation is mechanical in principle
and not in practice: every Python dict becomes a `قاموس` with an explicit allocator, every list a `قايمة`
that can fail to grow, every exception an `ت والا غ` threaded through `؟`, every closure a top-level
function plus a context struct.

**Risks.** *Stage-0 bugs found late* — a miscompile surfaces as an incomprehensible failure in a 14k-line
program; mitigated by the phase-by-phase differential harness and keeping IR dumps textual so a diff is
readable. *Compile time* — a full `مترجم/` build under stage 0 may take minutes; accepted for one
bootstrap (Part 6 §7 budgets for it) and measured from day one so the trend stays visible.

---

### M5 — Self-hosting fixpoint ✅ DONE

**Goal.** `عين٢ == عين٣`, byte-identical, reproducibly.

**Deliverables.** `أدوات/تثبيت.ps1` (and a Git-Bash twin) running the three-stage chain and comparing
SHA-256; a nightly GitHub Actions job (`gh` is installed) on a Windows arm64 runner, or a scheduled local
task pushing the result; `أدوات/فرق_ثنائي.py`, which on a mismatch diffs the two images section by section
and names the first differing symbol.

**Determinism checklist** — each a real, known source of mismatch: `قاموس` iteration order must never
reach the output (sort by key for symbol emission, string tables, imports, monomorphization order); the PE
`TimeDateStamp` stays 0 (already the default); symbol mangling hashes the same UTF-8 bytes every run — no
`hash()` randomization, no locale; absolute paths must not appear in the binary (trap-table source paths
are relative to the package root); arena addresses must not leak into output.

**Acceptance test.** `أدوات/تثبيت.ps1` prints `عين٢ == عين٣ ✔` and exits 0, three times from a clean tree;
the nightly job green for 14 consecutive days; `عين٢` passes the whole `tests/programs/` suite and
rebuilds itself after `git clean -xfd`.

**Dependencies.** M4. **Effort. 10–15 days**, nearly all of it hunting non-determinism — tedious rather
than hard, and exactly the sort of work an AI pair shortens. **Risks.** A fixpoint reached by accident
(both stages sharing a bug) proves less than it looks; the `tests/programs/` suite stays the correctness
oracle and the fixpoint proves only stability.

---

### M6 — Language completion in the self-hosted compiler ✅ done (spec samples 23/23)

**Goal.** Grow `مترجم/` from عين-٠ to the full language of Parts 2–4, obeying the rule that every feature
is *used* by the compiler one version after the compiler can *compile* it.

**Order** (each ships, then the compiler starts using it): **(1) tuples and destructuring** — cheapest,
unblocks `اقسم_مرة` and `@جمع_بفيض`; **(2) `صفة` and bounds** — declarations, `طبّق صفة على`, default
methods, associated types, the orphan rule, the operator→trait mapping, `@اشتق(مطبوع، متساوي، مقارن، نسخ، هاش)`;
**(3) `&أي صفة` trait objects** — fat pointers, one vtable per (type, trait), after which `&أي مخصص`
finally replaces the concrete `&مخصص` struct throughout the library; **(4) closures with captures** —
by-reference default with the escape check, `ياخد(…)` by-value capture, monomorphized and inlined when
passed to a `دالة(أ): ب`-bounded generic; **(5) the `مكرر` protocol** — the `لكل` desugaring, then
`حوّل صفّي اجمع لمّ عدّ أول آخر مرقّم بخطوة` as ordinary library code; **(6) full interpolation** — the whole
`[fill][align][width][.precision][radix][ع]` specification lowered at compile time, plus float formatting
and parsing; **(7) named and default arguments**, `جاي_من[غ]` conversion for `؟`, nested and slice
patterns, `خام"…"`, `"""…"""`, `@ضمّن`, `@اختبار`, `@تجميع`; **(8) library growth** — `مجموعة[ت]`,
`طابور[ت]`, `صندوق[ت]`, `نص_مملوك`, `ذاكرة.مخزن`, `ذاكرة.مراقب` (quarantine, `0xAA` poison, allocation
sites, leak report), `وقت`, `رياضة`, `عشوائي`.

**Acceptance test.** All 23 samples in `docs/spec/05-samples.md` compile and produce their documented
output, including the five outside عين-٠ today (§10 traits, §13 closures, §21 iterators, §23 tests, and the
non-`[عين-٠]` parts of §3, §4, §12, §15, §20). `@اختبار` functions run under `عين اختبر`. The M5 fixpoint
still holds after every feature. `ذاكرة.مراقب` reports zero leaks for a full compiler run.

**Dependencies.** M5. **Effort. 45–60 days** — traits and closures about 20 of them; interpolation and
float formatting are deceptively expensive (shortest-round-trip float printing is a small research project
on its own: implement Ryū or Grisu, do not invent something). **Risks.** Scope creep (R-7); the non-goals
of Part 1 §3 are binding and anything outside Parts 2–4 needs a written case before it is discussed.

---

### M7 — Windows quality ✅ done (`DWARF` on Linux only)

**Goal.** Make عين binaries first-class Windows citizens: debuggable, unwindable, profileable.

**Deliverables.** **`.pdata` / `.xdata` unwind information** for arm64 (packed unwind data where the
prologue fits the canonical form, full `.xdata` records otherwise) — this is what makes a stack walk
possible; without it every crash shows one frame. **ASLR relocations** — largely done already (M0, D-1);
what remains is auditing every emitted absolute 64-bit datum (pointer-valued globals, the trap message
table, vtables) for a `DIR64` fixup. **Export directory (`.edata`)**, so `@تصدير` works, which is what
freestanding and kernel builds need (`@تصدير @اسم("_start")`). **Exception-free panics** — `وقّف` and every
trap abort immediately without unwinding (Part 4 §20); what is added is a *readable* abort, walking
`.pdata` to print a symbolic stack trace with file and line from the trap table before `ExitProcess`, with
`نظام.عند_الوقف` installing a hook for kernels. **Debug information** — see D-7: DWARF sections inside the
PE first (WinDbg and LLDB both read them, and the work is reused verbatim on ELF and Mach-O in M9), line
tables and function ranges to start, full type information deferred; PDB only if the Visual Studio
experience proves to matter. **`docs/debugging.md`** — the WinDbg workflow on arm64: symbols, breakpoints
on mangled عين symbols, reading a `brk #0xF000` trap.

**Acceptance test.** A deliberately crashing program produces a symbolic 5-frame stack trace naming the
عين functions. WinDbg on this laptop stops at a source line in a `.عين` file and shows local variable
addresses (values need the deferred type information). `pe_inspect.py` confirms well-formed `.pdata`,
`.xdata`, `.reloc` and `.edata`.

**Dependencies.** M6 — do this in the self-hosted compiler, not twice. **Effort. 20–30 days**:
`.pdata`/`.xdata` 8–10, DWARF line tables 8–12, the rest audit work. **Risks.** Unwind data that is subtly
wrong is worse than none, because the debugger walks into nonsense; *mitigation:* validate every emitted
record against the ARM64 unwind rules in the test suite, and test on real crashes rather than synthetic
ones.

---

### M8 — x64 backend, and the C backend

**Goal.** Two targets, two very different reasons.

**Status.** The **x64 backend is complete.** Every helper analog has been ported — frame, argument
marshalling, slots, checked arithmetic and its traps, indirect calls, returns, the full SSE2 floating-point
subsystem, string/hash/UTF-8/panic runtime routines, checked and saturating arithmetic, all the bit
intrinsics, aggregates by value and by pointer, and the result-entry wrappers with error printing. **The
whole golden corpus — 58 of 58 programs — builds for x64, runs, and produces byte-for-byte the same stdout
and exit code as the arm64 build, with zero differ, and arm64 images stayed byte-identical throughout.**
The "zero differ" invariant in `test_x64_corpus.py` caught every miscompile before it landed. The corpus has
since grown to **62**, still zero differ.

**And the x64 backend carries the whole compiler** (`test_x64_selfhost.py`): the compiler built for x64 and
run under Windows' x86-64 emulation builds the compiler for `arm64` **byte-identical** to the one the `arm64`
compiler builds. Every function of the compiler ran as x64 code to produce it. Getting there closed
arm64-only corners in the tree-path emitters some builtins still delegate to — `@فسّر` between a float and
its bits, `أكيد`'s argument evaluated a second time through the tree path — that no corpus program reached;
a stray arm64 instruction on x64 is now refused with the operation and the function named.

**The C backend has caught up: all 62 golden-corpus programs** build through it and produce byte-for-byte
the same stdout, stderr and exit code as the `arm64` build — **zero refuse, zero differ.**

**And the compiler itself goes through it** (`test_c_selfhost.py`): it emits itself as C with no refusal
(171,891 lines), `clang -O2` compiles that into a working compiler, that compiler builds the compiler for
`arm64` **byte-identical** to the native build, and re-emits itself as C **byte-identical** — a fixed point
through C. So the bootstrap route M9 describes ("`cc عين.c -o عين`") is **demonstrated on this machine**,
not just planned. The corpus agreed long before the compiler fitted through, and every blocker hid in code
no corpus program touches: `اتأكد`'s condition missing from the IR (99 sites), `@مش_مهيأ` (15), **operand
evaluation order** — C leaves it unspecified and clang evaluates right to left, so `f() + g()` computed a
different number — writes through a loaded pointer without a cast, and `__chkstk` for frames over a page. A refusal is
not a failure — it is the seam D-16 asked for: an uncovered operation is recorded and the driver stops
without writing a file, so a gap is a loud refusal rather than a quietly wrong image.

Covered so far: checked arithmetic and narrowing, slices, strings and comparison, structs, tagged unions
and nested patterns, optionals and results and lifting, `؟`/`أكيد`/`وقّف`, indirect calls, `@مدمج` and
`@خارجي`, composite globals and `فسّر`, and **floating point in full** (type, constants, load/store,
arithmetic, comparison, and conversion with its trap). Since `97698f2` the **trap diagnostic is written
to stderr exactly as `arm64` writes it, and the corpora compare stderr too** — they compared only stdout
and the exit code before, so four trap programs "agreed" while writing zero bytes.

The last refusals closed in `9feb885`: value formatting, `@ضيّق`, and `رياضيات.جذر` — the square root as a
correctly rounded software routine in the emitted runtime, checked **bit for bit** against clang's `fsqrt`
on edge cases and random doubles (`test_sqrt_matches_fsqrt_bit_for_bit`), because an approximate one would
have corrupted the oracle (`خطة-خلفية-سي.md`).

**The ABI harness exists** (`bootstrap/tests/test_abi.py`, a generator instead of the `tests/abi/` directory
named below). It writes **144 signature shapes** — scalars of every width, byte structs from 1 to 40 bytes,
aligned and mixed aggregates, HFAs of 1–5 members, nested and array HFAs, unions, stack spill, varargs, and
dirty upper bits — and checks each in three directions against clang on both machines: C calling an
`@تصدير` function, عين calling C through `بره`, and عين calling C through a function pointer. Its first run
found two real defects, both in variadic calls: on Windows arm64 the *named* float arguments of a variadic
function go in `x` registers too, and on Windows x64 a variadic float must also be copied into its GPR home
slot. A mutation test proves the harness can fail.

**Deliverables.** **x64 encoder and backend** — `مترجم/خلفية/مشفر_س٦٤.عين` and `مترجم/خلفية/س٦٤.عين`, with
an independent x64 decoder in the test harness mirroring `tests/arm64_decoder.py`; Windows x64 ABI first
(`rcx rdx r8 r9`, `xmm0–3`, 32-byte shadow space, aggregates > 8 bytes by pointer), then SysV
(`rdi rsi rdx rcx r8 r9`, red zone, different aggregate classification) for M9. The PE writer already
accepts `machine='x64'`, so the Windows half needs no object-format work. **C backend** —
`مترجم/خلفية/سي.عين`, emitting portable C99 from the typed, monomorphized IR.

**The implementation diverged from the design written here in three places, each for a measured reason:**

1. **No `struct` is generated at all** (the design said `struct { uint8_t tag; union { … } payload; }`).
   The IR carries **byte offsets already computed**; if C inserted its own padding those offsets would
   point at different bytes — producing a program that **runs and returns a wrong number**, not one that
   crashes. So an aggregate is `unsigned char[]`, accessed by offset, and an aggregate value **is its
   address**.

2. **The checks are half portable, half GCC/clang extensions.** Division, shifts and saturation are
   portable helpers (`ain_div`/`ain_shl`/`ain_sat`), but **checked add, sub and mul use
   `__builtin_*_overflow`** (since `b12b90b`) — so the generated C **needs GCC or clang**, not just any C99
   compiler. (This line used to say "No `__builtin_*_overflow`". It was written from the names of the
   division and shift helpers without checking addition, and it was wrong.) `رياضيات.جذر` showed why the
   extensions matter: `__builtin_sqrt` drags in a call to libc's `sqrt` and the link fails (D-8: no libc).

3. **No separate `runtime.c`**: the runtime is emitted **into the same file**, and parts of it
   **conditionally** — the float helpers are not written at all for a program without floats, because
   every extra byte of generated source raises zig's crash rate here (measured: 11/11 before, 13/19
   after, with every failure in a program containing no floats).

What did hold as written: traps as `if (…) ain_trap(…)`, `بعدين` inline statements at each exit (no
`goto` cleverness), and no headers beyond `<stdint.h>` and `<stddef.h>`.

**Acceptance test.** `tests/programs/*.عين` all pass built with `--هدف=windows-x64` and executed (on this
arm64 laptop they run under Windows' x86-64 emulation — verified as part of the milestone, not assumed),
and again through the C backend with whatever C compiler is available. A three-way differential test
asserts arm64, x64 and C-backend builds produce identical stdout for every program. `tests/abi/` gains a C
harness calling *into* `@تصدير` functions of every signature shape.

**Met on this machine:** x64 62/62 and C 62/62 against the `arm64` reference with zero differ (the
three-way test is two pairwise ones with a shared reference, comparing stderr and exit codes too), the ABI
harness above, and both backends carrying the compiler itself byte-identically. SysV moved to M9 and is
reasoned out there.

**And past the golden corpus.** That corpus was written for عين-٠: it never formats a float, pads a field,
derives `مقارن`, or calls through a trait object. A wider comparison — every program in the compiler's own
feature suites (`مترجم/اختبارات/<suite>/`), against the stage-1 library, arm64 against each backend — found
**zero differences** but many refusals, and they are closed. In the C backend: trait objects and their
vtables, the whole format specification (bases 2/8, Arabic digits, width and alignment, shortest and
fixed-precision floats — the float routines checked against Python on 25,000 doubles × 7 formats and
20,000 floats before they went in — and user `مطبوع`), trait and union comparison, `جاي_من` widening, tuple
patterns, composite constants, interpolated `ضيف`, memory barriers and volatile access. In the x64 backend:
bases 2/8 and Arabic digits, padding, a float formatter (`كسور/فرق_الكسور`, about 40,000 formatted values,
matches arm64 byte for byte), union and trait comparison, and `lfence`/`sfence`/`mfence` for `@حاجز`. Both
backends now build **76 of the 92** runnable suite programs identically to arm64; the other 16 are
`@تجميع` and naked-function programs whose text *is* arm64 assembly, and they refuse by name. A second
ratchet in `test_c_corpus` and `test_x64_corpus` holds it.

**Dependencies.** M6; the C backend also depends on O-1 (a C toolchain is needed to *test* its output,
though not to produce it). **Effort. 35–45 days** — x64 encoder and ABI 25–30, C backend 10–15 (much
easier than a native backend precisely because it delegates the ABI). **Risks.** Two ABIs are two chances
to be subtly wrong, and SysV x64 aggregate classification is notoriously fiddly; *mitigation:* the C
harness is the oracle — if a C caller and an عين callee disagree about a struct, the test fails at once.

---

### M9 — Linux ELF and macOS Mach-O

**Goal.** Leave Windows. **Portable path first, native second** — this ordering is the whole strategy.

**Status — Linux is done wherever there is an oracle; macOS waits for its hardware.** In practice the native
path came first, because the kernel under WSL could judge it the same day. The full record, with every check
named, is `مترجم/خطة-لينكس.md`.

- **Targets.** `--هدف لينكس-arm64` and `--هدف لينكس-x64` write a static `ET_EXEC` directly
  (`مترجم/ملف_إلف.عين`): one `PT_LOAD` per section with its own permissions — never writable and
  executable — plus `PT_GNU_STACK`. The runtimes speak `svc #0` / `syscall`.
- **No text-skipping conditional compilation.** (Refined, not reversed, on 2026-09-13 by D-20: these two
  bindings become `@على(…) هات` lines in a surface module, checked against every alternative in every
  build — M11.) The checker binds two module names by target: `نظام.مضيف` to
  `نظام.ويندوز` or `نظام.لينكس`, and `نظام.نواة_لينكس` to the machine's syscall numbers and `stat` layout.
  `نظام`, `ذاكرة` and `نظام.ملفات` talk only to `نظام.مضيف`, so the same library source is Windows or Linux
  by target. The raw syscall is one `@مدمج نداء_نظام` whose body each backend writes.
- **The corpus, judged by kernels** (`test_linux_corpus.py`): built for Windows arm64 (the reference) and for
  Linux, run under WSL's aarch64 kernel and on `ainbox` (x86-64), compared on stdout, stderr and exit code:
  **55 agree, 1 refuses by name, 0 differ** on each. The refusal calls `kernel32` directly; `بره` has no
  meaning in a static image and the build says so.
- **The compiler runs on Linux and reaches a fixpoint** (`test_linux_selfhost.py`). It is built with the
  frozen `مكتبة٠` (D-13), so its OS needs live in one package module, `مترجم/منصة.عين`, and the Linux build
  swaps that and three library modules in with `--تراكب bootstrap/تراكب_لينكس` — stage 0 and `مكتبة٠` are
  untouched. Under WSL: `عين٢ == عين٣ == عين٤`, byte for byte — **and on `ainbox` too**, on a real x86-64
  kernel in a 512 MB container. That second fixpoint first failed for memory, not code: the compiler ran on
  one arena whose `سيب` did nothing and peaked at 1.2 GB, which swapped the box until SSH stopped
  answering. On the general allocator the peak is 311 MB, with the same bytes and the same time.
- **The C bootstrap route works on Linux.** `--هدف سي-لينكس-arm64|x64` emits a runtime with a small
  `__asm__` stub per architecture (`ain_sys`, `_start`; no libc). clang cross-compiles the compiler's C on
  the Windows host; under WSL that binary builds the Linux compiler **byte-identical** to the native one's
  output, and on `ainbox` the native and clang-built x64 compilers build all 54 golden programs written
  against `مكتبة` to identical images.
- **DWARF** (`--معلومات_تصحيح`, `مترجم/دوارف.عين`): DWARF 4 line tables, subprograms and ranges, judged by
  readelf, gdb and addr2line under WSL (`test_dwarf_linux.py`) — including gdb stopped inside the compiler,
  where every frame's reported source line contains the call to the frame inside it.

**Not done, and why.**

- **SysV / AAPCS64 at a foreign boundary.** A static Linux image *has* no foreign boundary: `بره` is refused,
  and there is no dynamic loader and no object linking, so no C code exists for an عين function to disagree
  with about a struct. SysV becomes testable — and necessary — with `ET_DYN` or object output, where a
  clang-built caller is the oracle exactly as `test_abi.py` is on Windows. Writing it before then is D-18.
- **`bootstrap-c/` and CI from a gcc-only container:** no release to regenerate it for, and no CI — the work
  is local. The route itself is proven with clang above.
- **Mach-O, code signing:** step M-3 of `مترجم/خطة-ماك.md` — the all-عين route. `libSystem` itself is done (below).

1. **Bootstrap through C.** On a fresh Linux or macOS box, `cc عين.c -o عين`, where `عين.c` is the C
   backend's output for the whole compiler, checked into `bootstrap-c/` (regenerated per release, not per
   commit). A working native compiler on a new host in minutes, with no binaries shipped and no
   cross-compilation.
2. **Native object writers** — `مترجم/خلفية/إلف.عين` (ELF64 plus a minimal internal linker or an `ld`
   invocation) and `مترجم/خلفية/ماخ.عين` (Mach-O, with Apple's arm64 variant: **varargs go on the stack**,
   unlike Microsoft's convention that keeps them in `x` registers, and code signing is mandatory on Apple
   silicon — `codesign -s -` at minimum).
3. **SysV and Darwin ABIs** in the arm64 and x64 backends.

**Syscalls vs libc — decided (D-8).** Linux: raw syscalls (`svc #0` / `syscall`), because the kernel ABI is
stable by policy, it keeps the "no CRT on any target" promise of Part 4 §19 intact, and it makes
freestanding builds trivial. macOS: **libSystem is mandatory** — Apple does not support direct syscalls and
breaks them between releases — so the Darwin port links `libSystem.dylib` through the same `بره "…"`
mechanism used for `kernel32`, which costs nothing architecturally.

**Acceptance test.** `tests/programs/*.عين` pass natively on Linux x64, Linux arm64 and macOS arm64; the
C-bootstrap path is verified in CI from a container holding nothing but `gcc` and `git`; a
`عين٢ == عين٣` fixpoint holds independently **on each host**.

**Dependencies.** M8. **Effort. 30–40 days** — ELF 10–12, Mach-O plus code signing 12–15, SysV/Darwin ABI
differences 8–12. **Risks.** The risk has shrunk: **Linux x64 now has real hardware** — an LXC container
on an always-on Proxmox host (`ssh ainbox`) — and Linux arm64 has WSL on this laptop. Two of the three
acceptance targets therefore have an oracle.

That box's role is **execution only**: building is expensive and judging is nearly free, and our Linux
output is a static ELF with no libc at all (Part 4 §19), so nothing needs to be installed on it — no C
compiler, no Python. Build on the laptop, copy the image over, run it there. (512 MB and two slow cores
are irrelevant to that job — and, since the allocator change in Status, the compiler rebuilds itself there too.)

**The Mac arrived (2026-09-22), and the C route on it is done (2026-09-23).** The record is in `مترجم/خطة-ماك.md`:

- **From source alone** (`bootstrap/إقلاع_ماك`): stage 0 emits Windows arm64 only, so a small PE loader binds
  the 29 `kernel32` imports to POSIX and that compiler runs natively — same CPU, same calling convention. No
  binary carried over from another machine.
- **`سي-ماك-arm64`, `نظام.ماك` and `تراكب_ماك`:** the host surface over `libSystem` (files, arguments,
  environment, directories, `posix_spawn`, sockets, `pthread`, `os_sync_wait_on_address`) and a bootstrap
  overlay shaped like Linux's. Through it the compiler builds to a Mach-O linked to `libSystem.B.dylib`
  alone, **`م٢.c == م٣.c`**, and the thread, atomics and target goldens pass natively
  (`test_mac_selfhost.py` and the `سي-ماك-arm64` rows in `test_target`).
- **M-3 done: native Mach-O written by عين.** `ماك-arm64` lays out the image, links `libSystem` through
  chained fixups and signs it ad hoc (SHA-256 in عين); the compiler rebuilds itself with it **with no
  `clang`**: `ن١ == ن٢ == ن٣`, and Apple's judges (`codesign --strict`, `dyld_info`, `otool`) accept it. On
  the way it caught an old code-generator bug (a float zero in `x0` instead of `d0`) that Windows and
  Linux never showed.
- **M-4:** native `@محلي_للخيط` through TLV descriptors (`__thread_vars`, bound to `_tlv_bootstrap`), and
  Apple's calling-convention guards refuse by name what the native row cannot pass (more than 8 register
  arguments, variadic externs).
- **M-5: the Mac is a full host.** `ماك-arm64` is the default target, so `عين شغّل` and `عين اختبر` work with no
  `--هدف`; the harnesses know the host (Windows-only runs are skipped by name); `test_c_corpus` compares
  `سي-ماك-arm64` through the Mac's clang with native `ماك-arm64` (62 agree, 139 more in the suites, none
  differ); and `بوابة.py` has a Mac profile: seeded self-host through `تراكب_ماك` (O0 same bytes, O1 fixed
  point), every suite through the ready compiler, plus `test_mac_selfhost`.
- **M-6: `DWARF` inside Mach-O.** The same four sections as Linux and Windows in a file-only `__DWARF` segment
  of the executable itself (as Go does; no dSYM), addresses at the link base with lldb applying the slide.
  `dwarfdump --verify` passes, and lldb with no process resolves the breakpoint line and the variables
  (`test_dwarf_mac.py`) — for the whole compiler too. The live lldb session needs Developer Mode and is
  skipped by name until `DevToolsSecurity -enable`.

**The C bootstrap route's wall is gone.** The generated C's runtime used to declare `GetStdHandle`,
`WriteFile` and `ExitProcess` from `kernel32` directly, so `عين.c` could not build on Linux. The Linux
flavour keeps the same names — `ExitProcess` became a small function over `exit_group` — and adds the
assembly stub D-8 made necessary. (macOS now has a `libSystem` flavour: `write` and `_exit` under private
names, and a `main` that calls `ain_entry`.)

**A measured trap in the transport:** the corpora compare stdout **byte for byte**, and `ssh -t` turns
`LF` into `CRLF` — so every program that prints a line looks like a differ when it is correct. No tty,
and prefer `base64` on the far side.

---

### M10 — Optimizer, and "replace C++" credibility ✓ **M10-A and M10-B done** except per-program 1.5× and a run on x64 hardware (2026-09-15)

> **Amendment 2026-09-13 — M10 is now two steps.** **M10-A "IR, selector split, allocator"**: SSA, the
> selector split and linear scan — after M15 and before the native 32-bit backends (M16), under four
> conditions from the boards plan: (1) SSA lives **below** `ت_متوسط` (in `ت_منخفض`/`ت_واطي`) and the high and
> middle levels stay as they are, so the C and wasm32 backends are not written twice — otherwise
> re-pointing them is budgeted inside M10-A; (2) a reducible CFG with loop nesting kept, or Ramsey's
> relooper in scope; (3) a width-neutral `ت_واطي` with a `خفض_العرض` legalisation pass before selection;
> (4) an allocator that knows register classes, pairs and a 16-register file (`rv32ec`). **M10-B**: passes,
> build system, package manager and `عين وثّق` — can interleave anywhere after M14. **`عين اربط` moves to
> M15** and reads preprocessed C. Effort: M10-A ≈ 30–45 of the 60–90.
>
> **Status (2026-09-15) — M10-A ✓ done.** `ت_منخفض` sits below `ت_متوسط` (the C and wasm backends untouched): SSA
> by Braun's method over the CFG the structured front end produces (reducible by construction), dead-code and
> trivial-phi removal, a verifier and a printer; the allocator is linear scan over a register file supplied by the
> selector (classes, callee-saved, clobbers, pairs); the arm64 selector is split out behind `--تحسين`/`-O1`. Corpus
> and suites 185/0 between -O0 and -O1; 4,216 compiler functions take the new path; the -O1-built compiler emits
> the -O0 bytes and reaches its own fixpoint, and builds the compiler in 3.7 s instead of 13.8 s. `خفض_العرض`
> (condition 3) landed with M16. **Left (M10-B):** the passes, an x64 -O1 selector, the `rv32ec` file, build
> system and package manager.
>
> **Status (2026-09-15) — M10-B ● done** except per-program 1.5× (JSON 1.73×, matrix multiply 2.09×) and a run on
> real Windows x64 hardware. **Passes** on `ت_منخفض` behind -O1, each with a `--من_غير` bit: scalar replacement of
> slots; simplification (folding, propagation, value ranges, CSE, range-proven trap removal, threading of the
> `و`/`أو` phi-and-branch shape, dominated load CSE); inlining; copy forwarding (a slot that is a copy of an aggregate
> nobody writes becomes that aggregate); self tail calls; hoisting of expensive work and invariant header loads; and
> **bounds**: an inner loop with `i + c < len` checks gets a check-free fast copy that runs up to a limit computed once
> and hands over to the original, which keeps its checks (same trap, same iteration, same effects). The allocator
> rotates loops and localizes constants per block; the arm64 selector loads call arguments and parameters with
> parallel moves. **The x64 -O1 selector** from the LIR on Windows (corpus 169/0) and Linux SysV (on ainbox); constant
> localization exposed `__ain_hash` clobbering r12. Differential -O0/-O1 fuzzer: 800 seeds, no differences.
> `bench/`: geometric mean **1.32×** clang -O2 (was 2.94, then 1.55). An -O1-built compiler self-builds at -O1 in
> **12 s** (limit 30), a **full rebuild takes 1.8 s** (target 2 s), and the **content-addressed build cache** returns
> an unchanged rebuild right after loading (keyed on the compiler bytes, arguments, every loaded source, the `.هدف`
> chain and `عين.حزمة`; `--من_غير_مخزن` bypasses it). **Package manager**, **`عين وثّق`**, **the binding generator on
> `windows.h`** with `@مضغوط(ن)`, the **interop story** in `docs/التداخل.md`, and **`rv32ec`** as before. **Deferred:**
> incremental compilation with an interface cache and parallel monomorphization — speed met the acceptance without them.

**Goal.** Stop being a toy compiler; start being a tool someone would choose.

**Deliverables.** **SSA IR** between the typed AST and the backends — small, printable, with a round-trip
text format and a verifier that runs in debug builds. **Passes, in the order that pays:** constant folding
and propagation, dead code elimination, CSE, **redundant trap elimination** (the highest-value pass in this
language — most bounds and overflow checks are provably redundant), inlining (`@ضمّن` plus a size
heuristic), loop-invariant code motion. **Register allocation** — linear scan first (fast, predictable,
adequate), graph colouring only if measurement demands it; this is what turns ten instructions per
statement into something competitive. **Build system** — incremental compilation with a module-interface
cache, parallel monomorphization, a content-addressed build cache; a slow compiler is a rejected compiler.
**Package manager** — `عين.حزمة` with dependencies and a lockfile, `عين زوّد` / `عين نزّل` (proposed verbs,
not in the specification), Git-URL and path dependencies, no central registry in year one. **FFI generator**
— `عين اربط رأس.h` (proposed verb) emitting `بره "…" { … }` blocks with `@اسم` link names from a small C
declaration parser, not a full C front end; macros handled by a whitelist and *reported*, never guessed.
**Interop story, written down** — how C calls عين (`@تصدير`, `نص` split into pointer and length by hand),
how عين calls C++ (it does not: through a C shim, and the document says so plainly), what an عين static
library looks like on each platform. **`عين وثّق`** — documentation from `///` comments.

**Acceptance test.** A `bench/` suite of ten programs — JSON parser, hash-map stress, matrix multiply,
checksum, regex matcher, `مترجم/` compiling itself — runs within **1.5×** of the same algorithms in C at
`clang -O2` on the same machine. `مترجم/` compiles itself in under 30 seconds. `عين ابني` rebuilds a
one-line change in under 2 seconds. The FFI generator produces compiling bindings for the core of
`windows.h` and for libc's `stdio`/`stdlib`/`string`.

**Dependencies.** M9 (or M8, if portability slips). **Effort. 60–90 days**, and the least certain estimate
here, because "fast enough to replace C++" is a moving target rather than a checkbox. **Risks.** An
optimizer is where miscompiles live, and a miscompiling self-hosted compiler corrupts its own next
generation; *mitigation:* every pass behind a flag, the `عين٢ == عين٣` fixpoint run with optimization both
on and off, and a differential fuzzer comparing `-O0` and `-O2` output on generated programs.

---

### Target tiers and the order of the new milestones (D-21, D-25)

**Three tiers, one rule.** **Supported** = a native عين backend **and** an independent oracle **and** `عين ابني`
producing the image with no C compiler installed (O-1). **Reachable through C** = `عين ابني --بالسي` writes
`X.c` (and `X.ld` for a board) and stops; the user's C compiler finishes — the on-ramp before a native
backend and the permanent route for tier two (radio ESP32s, Xtensa, armv7/RV64 Linux). **Out of scope**: AVR,
MSP430, PIC (`مقاس ≥ 32` forever, D-22); JVM and .NET are never targets — they consume عين through
`.so`/`.dll` plus the exported header, and عين inside their sandbox is wasm32 (D-24). A row is "supported"
only after its native acceptance passes.

**Order.** M11 first (descriptor, target branches, surfaces). M12-A after M11's first item (atomics and
metal; the kernel on two cores). M13 (32-bit and boards through C) alongside M12-B (the threads library).
Then M14 (native wasm32) → M15 (neighbours: dynamic ELF, `.so`, `.o`, SysV, `عين صدّر`/`اربط`) → M10-A → M16
(RV32 → Thumb-2 → v6-M). M10-B anywhere after M14. Every step is judged on this laptop before the next,
and every target has an oracle on the desk before its first line (D-27).

---

### M11 — "The target is one value": conditional compilation without skipping ✓ **done** (2026-09-13, W-1..W-13)

> **Status.** All 13 items landed as local commits, each with its own oracle (`مترجم/خطة-الهدف.md` has the
> detailed status). Deliberately left: the check-only rows (`ماك-arm64`, 32-bit) and `15_كل_الأهداف_عرض` wait for
> M13; the corpora's "refused by marker" column is covered by `test_check_all_targets.py` instead.

**Goal.** One source for Windows, Linux, macOS, freestanding, boards and the C backend, with no `#ifdef` and
no construct that skips text. Plan: `مترجم/خطة-الهدف.md`.

**Deliverables.** One `وصف_الهدف` record replacing four flags, built from a built-in row or a `.هدف` file;
`مكتبة/هدف.عين` with `@مدمج` constants the checker fills by name (machine, OS, backend, positive capabilities
`فيه_…`); target branches — ordinary `لو`/`شوف` on a target constant, both arms checked, only the selected
arm lowered; surfaces and alternatives — `@على(…) هات` in a surface module, every alternative compared with
the surface by exact nominal type in every build on any host (replacing `اربط_المضيف`), and per-target
bodies; `@مش_مدعوم("…")` and refusal by name (`not-on-target`) when selected code reaches it, a note in dead
code; imports emitted only when reached; `--كل_الأهداف`; the C backend refuses by name the three attributes it
used to drop silently. No new keyword (41).

**Acceptance.** arm64 fixpoint and x64 byte reproduction unchanged; Linux corpus 55/1/0 on both kernels;
Linux self-host through the overlay (with its own surface copy) and the C route; the surface mutation test
fails a Windows build; an unselected alternative's `بره` leaves no PE import; `--كل_الأهداف` reports exactly
the expected refusal and coverage sets; `Stage0StillRefuses` refuses every new form.

**Dependencies.** M9. **Effort.** ≈ 65–80 measured hours (≈ 3–3.5 wall-clock days); **24–34 focused days**.

---

### M12 — Threads: five atomic operations, two traits and a rule; the rest is library ✅ done (A, B and C, 2026-09-16) — except macOS

**M12-A — atomics and metal.** ✓ **done** (2026-09-14, W-0..W-4, W-7a..c and half of W-10).

> **Status.** The five intrinsics agree on Windows arm64/x64, WSL, `ainbox` and the C route (independent
> decoder, capstone, `clang -S`); the kernel on `virt -smp 2` starts the second core over PSCI, the lock-free
> counter comes out wrong and the locked one is exactly 200000, and `@محلي_للخيط` is per core; `@محلي_للخيط`
> works on all seven rows, with four `CreateThread` threads printing four values on Windows (native and C) and
> a twin without the attribute printing wrong; `PT_TLS` and directory 9 are read back; markers, M1–M3, H1,
> K-M4 and M3ب refuse by form; the fixpoints stayed identical throughout. Fixed along the way: C byte buffers
> are `_Alignas(16)`, and field defaults resolve in the struct's module. **Left:** closure rules C2/C2ب/C3
> with `طاقم` (W-6); the four-thread test on Linux with `خيوط.شغّل` (W-5/W-6); `mps2-an385` with
> `--ذرّيات مقاطعات` on the first 32-bit row (M13); the `مؤشر_الخيط` key; M3ب for assignment and by-value
> parameters; `مخصص: مشترك` (W-8).

Five atomic intrinsics with bare ordering names and one strategy per binary
(`ذرّيات = عتاد|مقاطعات|قفل_عتاد`); `@محلي_للخيط`; `&ثابت ده` in year one (D-30); structural `مبعوت`/`مشترك`/`مستقل`
and crew capture rules; `@بيستنى` and "handlers never wait"; the `معدن` module (interrupt masking, spinlock).
*Acceptance:* intrinsics agree on Windows arm64/x64, WSL, `ainbox` and the C route; the kernel on
`virt -smp 2` prints the exact spinlock-protected count and the lock-free twin prints a wrong one; a
thread-local prints four values; negatives refuse by form; the three fixpoints stay byte-identical.
**≈ 6.25 measured days, 30–35 focused days.**

**M12-B — `خيوط`.** ✓ **done** (2026-09-14, W-5, W-6/W-6a, W-8, W-9 and the other half of W-10; the TSan witness landed 2026-09-16).

> **Status.** `مكتبة/خيوط.عين` (`شغّل`/`شغّل_على`, `طاقم[غ].افتح` with three policies, `إلغاء`, `قفل[ت]`, `منبّه`,
> `مرة_واحدة`, `قناة[ت]` and `اختار`) over the `نظام.مضيف` surface on Windows and Linux; trap election (S6); a
> per-child `@محلي_للخيط` copy on Linux; `&عام` and `عام[..]` in constants (W-6a); the general allocator's lock
> word after the first thread (+2.2% on 20M allocations; always locking was +25%) and `مخصص: مشترك` checked at
> `طبّق`. The `خيوط/` corpus (14) and the stress corpus `خيوط/ضغط/` (six programs × 1/2/64 threads × 20 rounds)
> are green on all seven rows, and both broken twins (`+=` instead of `زوّد`; writing without the lock) are
> caught; the spec's §22 sample runs (23 of 23). Found and fixed by W-9: `اختار` starved every case after the
> first (it rotates now); a team child read the body's `ده` from a slot in a frame that died when the body
> returned first (C3 now copies the reference); `قايمة`/`قاموس` were not `مبعوت`. **All closed 2026-09-16 (M12-C:
> `8f4a9e0`, `5aebed3`, `d6a84c6`) except macOS:** `ذاكرة.مخزن`/`مراقب`, `كسول`, `حضّر`, `طاقم.افتح_على`,
> `لكل_متوازي`, per-channel `اختار`; the TSan witness in `test_tsan_linux.py` (clang 18 on `ainbox`) caught two
> real bugs (C-route `@ذرّي_اقرا`, `نظام.علم_الخيوط`). What it used to say: **Left:** the TSan witness --
> the C route starts threads with raw `clone`, which TSan never sees, and `ainbox` has no clang; `كسول` and
> `حضّر`; `طاقم_على` and `لكل_متوازي`; per-channel waiter lists for `اختار`; `ذاكرة.مخزن` and `مراقب`; macOS
> (W-11) after the Mach-O writer.

`شغّل`/`شغّل_على`/`حضّر` returning a value handle; `طاقم`, a function that joins all its
children; `إلغاء`; an owning `قفل[ت]`, `منبّه`, `قناة` and `اختار`, `مرة_واحدة`, `كسول`; the host substrate (futex and
clone on Linux, `WaitOnAddress` from `KernelBase` on Windows); the general allocator's lock word, measured
(D-31). *Acceptance:* the `خيوط/` and stress corpora green on five targets at 1/2/64 threads with the broken
twin failing; TSan through the C route clean after catching its seeded race; compiler self-build within 2%;
the spec's §22 sample runs. **≈ 4.55 measured days, 23–28 focused days.** Depends on M12-A and M11's surface
linker.

---

### M13 — "32-bit through C" ✓ **done except Pico 2** (2026-09-14)

> **Status.** The `سي-واسم٣٢`/`سي-أرم٣٢`/`سي-ريسك٣٢` rows agree with native arm64 on the corpus (55/1/0) and the
> feature suites (93/36/0) under node, QEMU `virt` and QEMU `mps2-an500`; the board program prints its lines and
> exits 3 on lm3s6965evb, netduinoplus2 and sifive_e from `--لوحة X --بالسي` (boot code, vector table, output
> driver and `X.ld` generated from the descriptor), and `.data` loads from flash and is copied. Cortex-M in the
> corpus is an M7 with a double FPU rather than an M3 (no compiler-rt for Thumb here). **Left:** Pico 2 (hardware),
> `عند_الطباعة`/`عند_الوقف`, `--صيغة`, the written literal inventory.

32-bit model in the checker and IR; board descriptor v0 with `أصل` chains and a placement engine that writes
`X.ld`; `--لوحة`/`--بالسي`/`--صيغة`; `نظام.معدن`, `عند_الطباعة`/`عند_الوقف`; `@متجه`, a generated vector table and
hand-written board modules with `جهّز()`; node and QEMU harnesses. *Acceptance:* the golden corpus agrees
between native arm64 and `--بالسي` under node, `lm3s6965evb`/`mps2-an385` and `virt`; the board program prints
and exits 3 on three QEMU machines; `readelf` shows `.data` in flash; `picotool` accepts the Pico 2 image;
`عين ابني` still needs no C compiler; the 32-bit literal audit is recorded (byte identity proves no
regression only). **6–11.5 measured, 23–45 focused days.** Depends on M11 and M12-A's `معدن` intrinsics.

### M14 — "wasm32" ✓ **done** (2026-09-14)

> **Status.** The `واسم٣٢` row is a native backend: a WebAssembly module from the IR with no tool outside the
> compiler, on WASI preview 1 (`النظام = واسي`, with `نظام.واسي`); `--من_غير_نظام` switches it to the `ain_host_*`
> hooks. Corpus 55/1/0 and suites 95/34/0 against native arm64 under node, and `WebAssembly.validate` passes on
> every module. The compiler itself is a WASI module that rebuilds itself to a fixpoint (`و٢ == و٣`, about 15 s a
> build), and the wasm-built compiler builds the native compiler to its exact bytes. `@تصدير` exports functions to
> JavaScript (wasm add-ons). A [browser page](https://claude.ai/code/artifact/e3476c5d-3a79-4231-be5f-c7addd4afaa4) builds and runs programs and has the compiler
> rebuild itself in the tab to identical bytes. **Deviations:** the emitter reads `ت_متوسط` (chunks and
> `br_table`), not `ت_عالي`; a small WASI host of our own instead of `node:wasi` (no `fd_readdir` on Windows) and
> instead of wasmtime; the page uses an in-memory WASI stub instead of `browser_wasi_shim`. **Landed since
> (2026-09-16):** aggregate parameters and returns on `@تصدير` — an aggregate crosses as its offset in linear
> memory (`i32`), and an aggregate return takes a leading store offset and hands it back so the caller can
> chain; the same contract as the C route ("an aggregate is its address"), with JavaScript as the boundary.
> **Left:** the `wasm64` flag (memory64: an `i64` address in every load, store, address constant and data
> segment — Node 24 and wasmtime run it, and WASI preview 1 has no 64-bit form, so the flag is for
> `--من_غير_نظام` only); threads and subprocesses under WASI, which preview 1 simply does not have
> (`wasi-threads` is a separate proposal, and there is no subprocess at all) — refusing them by name is the
> right answer, not a gap.
> **Landed since (2026-10-16): WebAssembly as an input.** `عين ارفع وحدة.wasm` lifts a module to Ain source
> (`مترجم/رفع_واسم.عين`) over a small runtime (`مكتبة/واسم_مرفوع.عين`: linear memory with a bounds check per
> access, wasm's traps, the float edge cases, WASI preview 1 over `نظام.مضيف`), and `ابني`/`شغّل`/`افحص` take a
> `.wasm` directly, so a module reaches every Ain target. Lifted to source rather than straight to the low IR: the
> low IR has no entry without the frontend, and source reaches every target, `-O0`/`-O1` and the C route alike.
> Every corpus program that builds for `واسم٣٢` (256) round-trips Ain → wasm → lifted → native Linux x64 with
> node's output at `-O1` (and at `-O0`, except one float-formatting stress suite that is too slow there); a clang-built C module (`br_table`, `call_indirect`, bulk memory, saturating
> truncation) and all five trap kinds agree; arm64 agrees under qemu. The compiler's own 9.7 MB WASI build, lifted
> (104 MB of source), runs natively and builds the native compiler to its exact bytes. `test_wasm_lift`.
> **Refused by name:** multi-memory, GC, components (SIMD, exceptions and threads landed since, below). **Left:** speed (a `-O1` lift
> runs 1×–2× slower than node: a bounds check per access and loop variables that spill); the `سي` route refuses
> some lifted float code («عشري في رجيستر وهمي»).
>
> **Landed since (2026-10-16): wasm libraries for a host (the Ain side of native wasm in Awwam).** A module with
> no `_start`, or one that imports anything but WASI, lifts to a library a host drives over a channel: exports
> are called by message, imports call back into the host (nested calls included), and a trap tells the host
> before the instance exits. The protocol is in `مكتبة/واسم_مرفوع.عين`; on Linux the channel is two FIFOs, and
> `bootstrap/tests/c32/wasm_native_host.mjs` plays Awwam's part as a `WebAssembly.Instance` look-alike. Reference
> types, tables (`table.*`, every element-segment form, `call_indirect` on any table), imported globals and
> tables landed with it. Three modules (clang C with imports of every type, clang `externref`, and a hand-built
> tables/globals module) give the same results as node's own `WebAssembly`, traps included. x64 now divides by a
> constant with a multiply (both signs, 32 and 64 bit), which halved the slowest lifted program (75 s → 36 s;
> node 21 s). The Owais and Awwam halves are written up in the project's `wasm-input/awwam-native-wasm.md`.
>
> **Landed since (2026-10-16): SIMD, exceptions and threads in lifted wasm.** `v128` is a two-word runtime struct and every `0xFD` instruction (relaxed ones take their deterministic sibling's meaning) is a runtime call; a generated module of 310 functions agrees with node on 18,600 random calls at -O0/-O1 and on arm64 under qemu, and clang `-O3 -msimd128` output matches. Exceptions (`try_table`, `throw_ref`, legacy `try`/`catch`/`rethrow`/`delegate`) need no unwinding: a pending exception sits in one runtime slot and every call is followed by a check that branches to the enclosing handler; payloads live in a free-listed arena. Tags cross the host channel both ways (message 18 throws into the module, 23 reports one escaping an export). Threads: shared memory reserves its maximum up front, every `0xFE` atomic is a runtime call on real hardware atomics, `wait`/`notify` use a waiter list over the host's futex, and `wasi.thread-spawn` starts an Ain thread that runs a fresh instance's globals and start function before `wasi_thread_start`; globals become thread-local (a module with both threads and exception tags is refused for now: the pending-exception slot is not per thread, since the runtime also builds for wasm, which has no thread-locals yet). All 116 atomic forms agree with node, and a clang wasi-threads program (four threads, shared counters, `wait` codes 1 and 2) is right at -O0/-O1 and on arm64.

Native wasm32 from `ت_عالي`; wasm64 is a later flag. *Acceptance:* the corpus agrees under node against arm64
and against a C→wasm build; `WebAssembly.validate` never fails; `عين.wasm` compiles `مترجم/` to the native
compiler's bytes under wasmtime/node; a browser page runs the compiler. **8–13 measured, 25–45 focused.**
Depends on M13, not M10.

### M15 — "The neighbours": robotics Linux and interop ✓ **done except the hardware witnesses** (2026-09-14)

> **Status.** **15-A:** `بره` on native Linux emits a dynamic ELF (`PT_INTERP`, `GOT` slots with `GLOB_DAT`, `ld.so`
> builds the thread block); x86-64 Linux flipped to SysV for every call (the 144-shape ABI harness passes on ainbox
> and under WSL, corpus 55/1/0, fixpoint on ainbox); `--مكتبة_مشتركة` emits a `.so` (`RELATIVE`, no `TEXTREL`, SysV
> hash) that Python calls through ctypes and whose traps reach `نظام.عند_الوقف`; `--كائن` emits a `.o` that lld and
> GNU ld link; `--ترويسة` emits a C header a C program links against the `.so` with. **15-B:** `عين اربط` reads
> `cc -E`/`-dM` output — `gpio.h`, `i2c-dev.h` and `spidev.h` match clang in every size, offset and constant on arm64
> and x86-64, and glibc bindings run; `عتاد`/`عتاد.لينكس` over raw ioctl (the UART judged on a real pseudo-terminal),
> `خيوط.لينكس` and `وقت.نام_لحد`. **Deviations:** `عين صدّر` is a `--ترويسة` option on `ابني`; headers are judged
> by clang, not jextract/ClangSharp/koffi (not installed). **Left:** the ROS 2 node (no rcl), Pi 5 and a real I²C
> sensor, PREEMPT_RT, CAN, `.dll`.

**15-A:** dynamic ELF for programs that name a library in `بره` (D-8 amendment), SysV on Linux x64 (flipping
every internal call there) and variadic floats on Linux arm64, `.so`/`.dll` with writable relocation targets,
`.o`, `عين صدّر`. **15-B:** `عين اربط` over preprocessed C (moved from M10), `عتاد` traits and `عتاد.لينكس` (raw
ioctls, no libc), `خيوط.لينكس` and `وقت.نام_لحد`. *Acceptance:* an عين ROS 2 node publishing through
`librcl.so`; a `.so` plus header consumed identically by `ctypes`, `jextract`, `ClangSharp` and `koffi`; `.o`
linked by `ld.lld` and GNU `ld`; the SysV harness both ways, the Linux x64 corpus and fixpoint after the
flip, Windows x64 byte-identical; a program without `بره` still has no `PT_INTERP`; an I²C sensor on a Pi 5
with no libc. **15–23 measured, 55–100 focused.** Depends on M13 (and M12 for `خيوط.لينكس`).

### M16 — "On the board": native 32-bit backends ✓ **done except the hardware** (2026-09-15)

> **Status.** Three native rows with no C compiler and no linker — `ريسك٣٢` (RV32IM on QEMU `virt`), `أرم٣٢`
> (Thumb-2) and `أرم٣٢-م٠` (ARMv6-M) — over the same `ت_منخفض`, `خفض_العرض`, allocator, a shared 32-bit assembler
> and image writer, with the runtime helpers written in the low IR itself. `مكتبة/عشري_برمجي.عين` gives these rows
> floating point (IEEE 754 in integers; printing identical to the C route). Corpus and suites: 148 agree with
> arm64, 37 refused by name, 0 differ on each row; encoders agree with objdump (229 RV32, 401 Thumb instructions).
> **`--لوحة` without `--بالسي`**: the vector table or the RV32 trap routine, flash and RAM from the descriptor
> (`p_paddr ≠ p_vaddr`, the boot code copies), the output drivers, real interrupt primitives and masked atomics —
> the M13 acceptance programs pass both routes on lm3s6965evb, netduinoplus2 and sifive_e. Functions, strings and
> trap messages are emitted on demand: blinky is 2.1 KB of flash and hello 5.6 KB on an M3; `--ناتج X.uf2`/`X.hex`
> wrap the same bytes. **Deviations:** three selectors rather than one word-width-parameterised one; ARMv6-M judged
> by the disassembler on `mps2-an385`. **Then, same day:** DWARF32 (`readelf`/`llvm-dwarfdump`); `عين شغّل --لوحة X`
> on the descriptor's emulator; `@تجميع` on RV32 and Thumb-2 with two text assemblers (encodings checked line by line
> against capstone), operands in the low IR and `@بدون_مقدمة` functions, and A64 text on a 32-bit machine refused
> by name; `--كائن` for `ريسك٣٢`/`أرم٣٢`/`أرم٣٢-م٠` (`ET_REL` with `CALL_PLT`/`HI20`/`LO12_I` and
> `THM_CALL`/`MOVW`/`MOVT`/`ALU_ABS_G*`) linked by `ld.lld` with clang-built C and run under QEMU; the SVD generator
> (`عين اربط ملف.svd`: registers, fields, enumerations, interrupts, `derivedFrom`, `dim`, clusters) checked against
> `xml.etree` and driving `virt`'s 16550. **Left:** the hardware (Pico 2, Nucleo, RP2040, micro-ROS, `عين احرق`),
> vendor SVD files (need a download), and `@تجميع` on ARMv6-M.

**16-A RV32** first (D-28): `خفض_العرض`, one word-width-parameterised selector, the RV32 encoder, 64-bit
helpers and soft float in عين, the ELF32 writer, UF2/HEX writers, the SVD generator, `عين احرق`. **16-B
Thumb-2** with its text assembler; Pico 2 (M33), Nucleo-F401RE, micro-ROS on a Pico 2 through `.o`, blinky
under 4 KB of flash. **16-C v6-M**: Pico (RP2040). The compiler writes the image; no user linker script and
no C compiler (D-26). **40–68 measured, 150–265 focused.** Depends on M10-A, M13 and M15's `.o` writer.
*Risk:* M10-A slips — D-25 names the fallback (RV32 on the current selector after six months).

---

### Totals

| Milestone | Effort (focused days) | Cumulative |
|---|---|---|
| M0 machine-level foundation | done (~15) | — |
| M1 stage-0 front end | 25–35 | 25–35 |
| M2 stage-0 codegen + prelude | 40–55 | 65–90 |
| M3 tooling | done | 80–110 |
| M4 stage-1 compiler in عين-٠ | done | 140–190 |
| M5 self-hosting fixpoint | 10–15 | 150–205 |
| M6 language completion | 45–60 | 195–265 |
| M7 Windows quality | 20–30 | 215–295 |
| M8 x64 + C backend | 35–45 | 250–340 |
| M9 Linux + macOS | 30–40 | 280–380 |
| M10-A IR, selector split, allocator | 30–45 | 310–425 |
| M10-B passes + ecosystem | 30–45 | 340–470 |
| M11 the target is one value | 24–34 | 364–504 |
| M12-A atomics and metal | 30–35 | 394–539 |
| M12-B threads library | 23–28 | 417–567 |
| M13 32-bit through C | 23–45 | 440–612 |
| M14 wasm32 | 25–45 | 465–657 |
| M15 neighbours | 55–100 | 520–757 |
| M16 on the board | 150–265 | 670–1022 |

**340–470 focused days through M10, ≈ 670–1020 with M11–M16.** At three genuinely focused days a week — a
realistic figure for someone with another job — the original scope (M0–M10) is **two to three calendar
years**, and everything including the new milestones roughly **four to seven** at that conventional pace.
The cadence measured in M8/M9 (a whole backend in two wall-clock days) is far faster; plan with each
plan's "measured" column and treat the conventional figure as the cautious ceiling. The original plan put the self-hosting proof (M5) around month **twelve to
eighteen**. Anyone who tells you a self-hosting systems language is a
three-month project has not written one.

---

### M17 — "Catch C and pass it": advanced optimisation ✅ acceptance met (10 of 10, geomean 1.16×)

**Goal.** 1.5× on **every** benchmark rather than on the average, with the two stragglers (`json` 1.73×,
`matmul` 2.09×) inside the bar. The bet is that عين's semantics hand the optimiser facts C cannot state:
`&ثابت` is a real no-alias guarantee (C needs `restrict`, which nobody writes), slices carry their length so
bounds are proved rather than guessed, and there is no strict-aliasing game to lose. Parity on scalar code is
the target; a win on slice-heavy and trait-heavy code is also the target; clang keeps the lead on float
kernels until we have a vectorizer.

**The evidence (measured 2026-09-16, arm64 -O1).** Not a guess — the generated code was disassembled.
* `جيسون` 1.72× — and it contains **no trait call at all** (a hand-written parser), so devirtualization is not
  the gap. Its `فراغ()` loop reloads `س.طول`, `س.مؤشر` and `م` from memory **on every iteration**, recomputes
  the address of `م` inside the loop, and the `م += ١` emits a checked `adds` + `b.hs` overflow trap. So:
  invariant loads are not hoisted because the store to `م` blinds the analysis to `س` — **even though the two
  fields are at different offsets of the same object** — and a range-provable trap (`م ≤ طول`) survives.
* `ضرب_مصفوفات` 2.06× — the inner loop is nine clean scalar instructions (bounds gone, addressing lowered),
  so the whole difference is **lanes**: clang vectorizes and contracts (`fmla`); we go element by element with
  `fmul` + `fadd`.
* `تعابير` 1.62× — a backtracking matcher that passes slices. A slice is a 16-byte aggregate and our contract
  is "an aggregate is its address", so every call writes it to the stack for the callee to read; C passes it in
  two registers. So **small aggregates (≤ 16 bytes) must pass in registers**, as AAPCS/SysV do — that touches
  every slice-passing program, not just this benchmark.

**Landed from this evidence (2026-09-16):** 17-b (first rule) and 17-e2 are done. The first: "a conditional
load may be hoisted when a guaranteed load on the same base covers its extent", which lifts the slice pointer
out of the scan loop. The second: **read promotion** — a location the loop writes and reads becomes a register
with a phi (the store stays in memory, so any other read is still correct), which is exactly the shape clang
emits for this loop.

**Measured result (2026-09-16):** `جيسون` 1.73× → **1.31×**, `كلمات` 1.44× → 1.41×, `أجسام` → 0.88×,
`فرز` → 1.11×, geometric mean 1.34× → **1.30×**. **Eight of ten are inside the bar**; the two left are
`تعابير` 1.62× and `ضرب_مصفوفات` ~2.1×.

**Correction (2026-09-16, `13ed8b3`):** half of 17-g was a miscompile — inlining removed the call at which the
selector made the aggregate copy, so the inlined body read the caller's storage after it grew (a compiler built
with -O1 crashed on 18 programs). 17-g's gate missed it because the frozen gate compiler predated the change —
**the gate compiler must be built from the source being committed**. The inliner now copies unless the body has
no call and writes only its own slots. After the fix: **geomean 1.29×, worst `ضرب_مصفوفات` 2.07×**.

**2026-09-17 — both stragglers solved:**
* **17-c NEON vectors (`مترجم/متجهات.عين`):** on the fast copy `حدود` makes, a loop whose body is `ع٦٤` loads and
  one store at `const + 8·i` with `+ − × ÷` gets a two-lane copy in front of it: one `ل_متجه` instruction carrying a
  program (Sethi–Ullman on `v16`/`v17`, which the allocator never hands out), pointers stepping by 16, a run-time
  overlap check (store/load distance 0 or ≥ 16), and the original loop finishing the odd tail. No contraction
  (`fmla`) and the first NaN operand is kept, so the bits match the scalar code. **`ضرب_مصفوفات` 2.02× → 1.43×.**
* **17-g slices as two words:** the machine convention (AAPCS64) already put a slice in two registers; the IR saw an
  address, so the callee stored the registers and the caller read from memory. Now slices and strings are two
  scalar words whenever all integer arguments fit in x0–x7 — both kinds of build meet in the same registers.
  **`تعابير` 1.62× → 0.91×.**
* **17-a devirtualization (`مترجم/فك_الصفات.عين`):** a trait-object call whose table is visible after simplification
  becomes a direct call and is inlined.
* **Compile time:** `__ain_memcpy`/`__ain_memset` copied one byte at a time and were 57% of the -O1 self-build
  (lldb samples), and the inliner rebuilt every callee for every caller. **145 s → 8.5 s**, byte-identical output.

| Program | ×C (2026-09-17) |
|---|---|
| crc | 0.89 |
| أجسام | 0.81 |
| تعابير | 0.90 |
| جدول_هاش | 1.21 |
| جيسون | 1.29 |
| ضرب_مصفوفات | 1.41 |
| غربال | 1.45 |
| فانكوك | 1.26 |
| فرز | 1.18 |
| كلمات | 1.47 |

**Both need infrastructure that does not exist yet — by arithmetic, not guesswork:**

* **`ضرب_مصفوفات`:** our inner loop is **10 instructions per element**; clang's is **nine instructions for
  four elements** (`ldp q1, q4` + two `fmla v2.2d` + `stp q2, q3`) = **2.25 per element**. Reaching 1.5×
  means getting under ~6 per element, which scalar element-at-a-time cannot do. Two routes: (a) **NEON
  vectors** — our encoder (`مرمّز.عين`) has scalar FP only, not one vector instruction, so this is a new
  encoder + a 128-bit value class + selector + a vectorization pass; (b) **unroll by two with `ldp`/`stp`
  pair fusion** — about 6 per element (≈1.4×), needing an unroller (with a third clone for the remainder)
  and pair fusion in the arm64 selector. Either is a milestone's worth of work, not an edit.
* **`تعابير`:** a slice is passed **by address**, so pointer and length are loaded from memory — and
  reloaded after every recursive call — where C passes them in two registers. The entry copy is now gone
  (below); what remains is the **convention itself**: aggregates ≤16 bytes in registers. That is computed
  in each backend's ABI (arm64, x64, the 32-bit rows) **and in the tree generator**, since both must agree
  inside one image. The differential fuzzer (`fuzz_opt.py`) ran 400 seeds on arm64 and 120 on each 32-bit row with no
difference — **and caught an old bug**: the 32-bit backend marked which trap messages are used *before*
optimisation, so a trap brought in by inlining printed no source line (seed 79 on `ريسك٣٢`). The marking now
runs after optimisation and before lowering.

**The work.**
* **17-a Devirtualization.** A trait call whose implementor is provably unique becomes a direct call, and the
  inliner then eats it. That is most of the `json` gap.
* **17-b Alias analysis** (first rule landed 2026-09-16). `&ثابت`, slice and field information become facts for the optimiser: loads move
  across stores that cannot touch them, and CSE reaches inside loops. **The first and cheapest rule: two
  distinct fields of the same type do not alias** — a store to `ده.م` cannot touch `ده.س.طول` or `ده.س.مؤشر`,
  so both loads leave the loop. That one rule eats most of `جيسون`'s gap (three loads and an address
  computation out of twelve instructions).
* **17-c Vectorization.** A simple pass for counted loops (SLP at least), an explicit `@متّجه` for hand-written
  code, and NEON/SSE in the backends. `matmul` also wants tiling and unrolling.
* **17-d Library primitives ✓ (first half 2026-09-17, SWAR 2026-10-01).** `ذاكرة.انسخ`/`املا`/`قارن`/`تساوي` in the
  runtime became word-wise on 2026-09-17 (the -O1 self-build went 145 s → 8.5 s), and `نص.دوّر` now filters on
  the first byte before the full compare — searching 30 MB for a rare needle went from ~500 ms to ~140 ms.
  **Word-wise scanning (2026-10-01):** one routine in `نص` (`دوّر_بايت`) finds a byte `مقاس` bytes at a time --
  the byte by byte head up to the first aligned address, then **aligned word loads only** (the 32-bit rows and
  Device memory with the MMU off never see an unaligned word, and nothing past the end is read), then a byte by
  byte tail; `(x -% ones) & ~x & high` flags the word and `@عدّ_أصفار_النهاية` / 8 locates the byte (the two
  objections of 2026-09-17 were stale: that builtin exists on every row, and the head/tail rule avoids unaligned
  loads). `دوّر`'s first-byte filter, `سطور()` and `اقسم` go through it. **Measured** with
  [bench/مجهري/مسح.عين](../bench/مجهري/مسح.عين) and its memchr twin `مسح.c` (32 MB × 10, -O1, the Mac, best of
  7; the clang -O2 column is libc memchr): rare needle 102 → 18 ms (C 8), `سطور()` with 90-byte lines 107 → 34
  (C 25), 4000-byte lines 111 → 19 (C 7), `اقسم` 198 → 19 (C 7), a first byte that occurs every 23 bytes 35 →
  24 (C 23); short lines (12 bytes) 64 → 54 and a 16-byte haystack 14 → 16, i.e. no loss where words cannot pay.
  (Locating the byte by a byte loop instead of the count made the 12-byte lines 25% *slower* than before; the
  count is what fixed that.) At -O0 the gains are 5–9×; on the Linux x64 box at -O1 rare 777 → 185 ms, lines
  857 → 318, `اقسم` 1406 → 189. No `bench/` program calls these functions (checked by symbol in every -O1
  image), so the suite's numbers do not move. The judges: `مترجم/اختبارات/نصوص/08_مسح_كلمة_كلمة.عين` compares
  with a naive scan at every offset 0–7 and length 0–48 (four of five mutations of the routine are caught -- the fifth is equivalent; it runs on
  the Mac -O0/-O1, x64 Linux, wasm32 -O0/-O1, ريسك٣٢/ريسك٣٢-إ/أرم٣٢/أرم٣٢-م٠/ريسك٦٤ native -O0/-O1 under QEMU,
  and سي-أرم٣٢/سي-واسم٣٢), and `test_kernel_qemu.WordScanWithTheMmuOff` runs the scans in a kernel with the MMU
  off (removing the aligned head there takes a Data Abort). **It also caught a bug:** on wasm32 at -O0
  `@عدّ_أصفار_النهاية`/`@عدّ_أصفار_البداية` returned the type's width for every non-zero value (the clamp's `>`
  was a `<`); fixed, with its own test. Not done: UTF-8 decode and a JSON scan by words (no caller in the
  library or `bench/` would see them).
* **17-e wasm on the low IR ✓ (landed 2026-09-24).** With `-O1` every function is built from `ت_منخفض` after
  the optimizer (inlining, simplification, trap removal, bounds) — the 32-bit rows' path up to `اخرج_من_الصيغة`,
  without `خفض_العرض` (wasm has `i64`): the register allocator, with a large virtual file and no call clobbers, maps
  virtual registers onto reused wasm locals (a local per value crashed the compiler under node with "Maximum call
  stack size exceeded"), and blocks are a loop with `br_table`. The calling convention is unchanged, so a function refused here (before a
  byte is written) comes from the old path and the two call each other. The compiler for wasm32: 5,571 functions
  from the low IR and 187 fallbacks (all `ر_قيمة`, not yet), and that compiler under node builds the compiler to the
  same bytes as the ‑O0 one (`test_wasi_selfhost`); corpus 57/57 and 124 suite programs agree with native at ‑O1
  (`test_wasm_corpus.NativeWasm32O1`). **The gain on `bench/` under node:** from ×1.57 (`تعابير`, `جيسون`) to ×13
  (`أجسام`), `ضرب_مصفوفات` ×9.3. **Still:** the module is larger (the compiler 17 MB instead of 7.9), so a value used
  once by the next instruction should stay on the stack; `ر_قيمة`; and structured loops instead of the dispatcher.
* **17-e2 Read promotion ✓ (landed 2026-09-16).** A location that is read and written inside a
  loop, with nothing else able to touch it, becomes a register for the loop and is stored once on exit. That is
  what remains in `جيسون` after load hoisting: `ده.م` goes to memory and back every iteration.
* **17-g Small aggregates in registers** (half of it landed 2026-09-16: **the entry copy is gone** — an
  unchanging aggregate parameter is read straight from the caller's buffer, with no per-call
  `انسخ_بايتات`, and loads from it now survive calls because its contract is read-only. What remains is the
  convention itself.) A slice or pair (≤ 16 bytes) passed and returned in two registers
  instead of "write to the stack, read it back" — that is `تعابير` (1.62×) and every slice-passing program, and
  it also moves our convention closer to AAPCS/SysV, which makes C interop cheaper.
* **17-f The remaining traps (batch of 2026-09-17).** The range lattice in
  [تبسيط.عين](../مترجم/تبسيط.عين) grew: bitwise-and of two bounded values, remainder and division (signed and
  unsigned, by a constant or a register), right shift (including 32-bit and a non-constant amount), the result
  of an unsigned checked subtraction (had it borrowed, it would have trapped), and a non-counter `فاي` whose
  every input is bounded. Plus one direct rule: `ش[ي % ش.طول]` never traps. Tests live in
  [مدى/](../مترجم/اختبارات/مدى/) and `bootstrap/tests/test_ranges.py` (the older compiler leaves four traps in
  them). **The win is measured and small:** on the compiler itself traps went 5413 → 5408 and checked
  arithmetic 5856 → 5824. **Why it is small — a census of those 5413 traps:** the index comes from a **load**
  in 25% of them, from a **function parameter** in 22%, and from a loop `فاي` in 20%. The rest therefore needs
  range information **through memory** or **across calls**, not more local rules — recorded here so nobody
  repeats the experiment.

  **Second pass (2026-09-24), on the wasm32 -O1 build of the compiler after inlining** (the census now prints with
  `--اطبع_التحسين`): 27,349 `فخ_لو` and 30,791 checked operations remain. 16,226 of the traps are bounds
  (`>=u`) whose limit is a length **loaded from memory**, and 9,894 are `==` checks — `أكيد(م)` null checks.
  Three ideas were measured before building anything: partial store barriers (a store to `[base + k]` no
  longer hides loads from the same base at other offsets) moved it by 5 traps and were dropped; duplicate bounds
  checks separated only by calls are 3.5% of the rest, but nearly every such call takes a heap pointer, so a
  "callee writes only through its arguments" summary would remove 8 of 5,239 in the sample, and "callee writes
  nothing" 38 (under 1%) — so it was not built. **What landed:** `فخ_لو == (قارن ش أ ب) ٠` folds to
  `فخ_لو !ش أ ب` (integers only), so every `أكيد` null check is one instruction shorter and its fact sits on the
  pointer; the arm64 -O1 compiler shrinks by 82 KB (0.6%) (`03_أكيد.عين`, the old compiler leaves the
  comparison). **17-f is closed:** the remaining traps need whole-program alias analysis, not more rules.

**A binding constraint: floating point is identical on every target.** Part 7 §9 says `عشري_برمجي` on the
32-bit rows prints exactly what the C route prints, and the corpus compares output byte for byte across rows.
So **fused multiply-add (`fmadd`/`fmla`) is out**: clang -O2 contracts by default and we do not, and that is
part of `matmul`'s 2.09× — stated, not wished away. The vectorizer works with non-contracting lane operations
(vector `fmul` + `fadd`), so per-element rounding is unchanged and the win comes from lanes, not from
contraction. If contraction is ever offered, it has to be a program-wide flag that changes every target
together (with the FMA-less rows doing it in software).

**Acceptance.** Every program in `bench/` ≤ 1.5× of clang -O2, `json` and `matmul` inside the bar, zero corpus
differences on every target before and after each pass (`--من_غير` bisection keeps working for each new pass),
and the image stays a fixpoint under `-O1`. **Depends on.** M10-b. **Effort.** 50–90 measured.

---

## 4. Tooling inventory

| Tool | Purpose | First appears | Written in |
|---|---|---|---|
| `bootstrap/ain/backend/arm64/encoder.py` | AArch64 instruction encoding | M0 ✅ | Python |
| `bootstrap/ain/backend/arm64/asm.py` | Labels, fixups, section assembly | M0 ✅ | Python |
| `bootstrap/ain/backend/pe.py` | PE32+ image writer (arm64 + x64) | M0 ✅ | Python |
| `bootstrap/tests/arm64_decoder.py` | Independent decoder, checks the encoder | M0 ✅ | Python |
| `bootstrap/tests/pe_inspect.py` | Independent PE parser, checks the writer | M0 ✅ | Python |
| `bootstrap/عين٠.py` (`ain0.py`) | Stage-0 driver: `ابني افحص شغّل` | M1 | Python |
| `bootstrap/ain/{lexer,parser,checker,mono}.py` | Stage-0 front end | M1 | Python |
| `bootstrap/ain/codegen.py` | Stage-0 arm64 code generation | M2 | Python |
| `bootstrap/مكتبة٠/` | The عين-٠ standard library, frozen with stage 0 (D-13) | M2 ✅ | عين-٠ |
| `مكتبة/` | The standard library that grows with the language (D-13) | M6 ▶ | عين |
| `عين` CLI (`ابني شغّل اختبر افحص نضّف وثّق`) | Everyday driver | M3 → M6 | Python → عين |
| `عين اختبر` test runner | Discover, compile, run, diff | M3 | Python → عين |
| `editor/vscode-ain/` extension | Language contribution, file association | M3 | TypeScript/JSON |
| `syntaxes/ain.tmLanguage.json` | Syntax highlighting | M3 | JSON (generated from the keyword table) |
| `عين نضّف` formatter | Canonical punctuation, spelling, RLM placement | M3 | Python → عين |
| `أدوات/فرق.py` differential harness | Stage 0 vs stage 1, phase by phase | M4 | Python |
| `مترجم/` | The reference compiler | M4 | عين-٠ → full عين |
| `أدوات/تثبيت.ps1` fixpoint check | `عين٢ == عين٣`, nightly | M5 | PowerShell + Python |
| `ذاكرة.مراقب` debug allocator | Quarantine, poison, leak report | M6 | عين |
| Language server (LSP) | Diagnostics, hover, go-to-definition | M6 | عين |
| DWARF emitter (`مترجم/دوارف.عين`) | Line tables, function ranges — done for Linux, judged by gdb | M7 → M9 | عين |
| `مترجم/خلفية/سي.عين` C backend | Portability and host bootstrap | M8 | عين |
| `مترجم/خلفية/{إلف,ماخ}.عين` | ELF and Mach-O writers | M9 | عين |
| SSA IR + optimizer + register allocator | Performance | M10 | عين |
| `عين اربط` FFI generator (proposed name) | `بره` blocks from C headers | M10 | عين |
| `عين زوّد` / `عين نزّل` (proposed names) | Package manager over `عين.حزمة` | M10 | عين |

---

## 5. Decision log

### Decided

**D-1 — arm64 PE images are relocatable with ASLR on, from stage 0.**
*Corrects `docs/spec/06-bootstrap-subset.md` §5.1,* which specified a fixed image base with
`/DYNAMICBASE` off and ASLR deferred to stage 1. Measured on this machine: Windows 11 arm64 refuses a
non-relocatable image with `ERROR_BAD_EXE_FORMAT`. Since all emitted code is PC-relative
(`adrp`/`add`/`bl`), the image is trivially relocatable and `pe.py` already sets
`DllCharacteristics = 0x8160` (HIGH_ENTROPY_VA | DYNAMIC_BASE | NX_COMPAT) and synthesises `.reloc` from
`DIR64` fixups. Not a compromise — a strictly better default that arrived early. **Filed:** Part 6 §5.1
now specifies ASLR-capable images, names `.reloc`, and states the two rules it puts on the code generator
(all code PC-relative; every absolute 64-bit datum registered as a `pe.DIR64` fixup so the linker writes it
and relocates it).

**D-2 — Memory model: manual, with allocators as values, in year one; linear moves and opt-in destructors
in year two.** Per Part 4 §13, unchanged. Worth restating because it will be re-litigated: a sound borrow
checker is the largest single component of a Rust-class front end and cannot sit on the Python stage-0
critical path; RAII needs copy/move constructors and implicit destructor calls, which is precisely the
complexity being replaced; ARC puts atomic traffic into interrupt handlers. `بعدين` plus explicit `&مخصص`
arguments has an obvious lowering, works in a kernel with no heap, and makes every allocation visible in
the signature. The year-two additions (`تنضيف`, linear moves, a local borrow checker) are **additive** —
year-one code keeps compiling. The gap belongs in the README, stated plainly: *use-after-free through
references and data races are not prevented — ahead of C++, behind Rust.*

**D-3 — Keep the `ولا` → `والا` alias.** Per Part 1 §4 and Part 2 §9.2 this is the *only* accepted
spelling alias; every other variance is absorbed by the normalization table rather than by synonyms. It
stays because Egyptians type `ولا` constantly, and because after `}` or an expression it cannot mean the
conjunction "nor" — there is no ambiguity to resolve. `عين نضّف` rewrites it. **Residual:** whether the
checker should also lint it. Recommendation: no — the formatter is the enforcement mechanism, and a lint
for something the formatter fixes silently is noise.

**D-4 — Output digits default to Western `0–9`; `:ع` opts into Arabic-Indic.** Per Part 7 §3. *Input*
accepts all three digit scripts (Part 2 §3); *output* is a separate choice, and Western digits win because
they are what appears in error codes, hex dumps and byte offsets — the output عين's output will sit next
to. **Residual:** whether the compiler's *own diagnostics* should number lines and columns in
Arabic-Indic, where the surrounding text is Egyptian and a human is reading. Recommendation: **yes for
diagnostics, no for everything else**, decided at M3 when real error messages exist and can be read aloud.

**D-5 — `.عين` is canonical; `.ain` is an accepted ASCII alias in every tool.** Per Part 1 header, and
verified here: NTFS stores and lists Arabic filenames correctly and Git tracks and diffs them. The alias
exists for CI containers, shell scripts and Docker layers where a non-ASCII path is a nuisance, not
because the Arabic name is risky. Both map to the same VS Code language id. **Residual:** whether the
standard library and the compiler's own sources use `.عين` — recommended yes, the language should visibly
be written in itself.

**D-6 — Stage-0 driver named `عين٠.py`; the Python package stays `bootstrap/ain/`.**
Part 6 names the driver `عين٠.py` and this keeps that. The internal package keeps its ASCII name because
Python's import machinery, editors and stack traces are markedly friendlier with ASCII module names, and
the specification never named it. A one-line `ain0.py` shim forwards for shells that mangle Arabic argv.

**D-7 — DWARF before PDB for debug information** (M7). Documented, portable, reused verbatim on ELF and
Mach-O in M9, and read by both WinDbg and LLDB. PDB is added later if the Visual Studio experience
proves to matter.

**D-8 — Linux uses raw syscalls; macOS links `libSystem`** (M9). Apple does not support direct syscalls
and breaks them across releases; Linux's syscall ABI is stable by policy. The `بره "…"` mechanism already
handles dynamic libraries, so the macOS exception costs nothing structurally.

**D-20 — Conditional compilation without skipping: the target is one value** (M11). One descriptor,
`@مدمج` constants in `مكتبة/هدف.عين` filled by name, target branches in ordinary `لو`/`شوف`, `@على(…) هات`
surfaces whose alternatives are compared by exact type in every build, per-target bodies, `@مش_مدعوم`, and
refusal by name when selected code reaches it. **Every alternative is checked in every build; only the
selected one is lowered.** Stated limit: assembling `@تجميع` text and the `بره`/`اطبع` refusals are deferred in
unselected code, width rules are checked under their own descriptor by `--كل_الأهداف`, generic bodies at
instantiation. *Rejected:* text-skipping `#ifdef`/`cfg` (code nobody builds rots); build tags on file names;
negated `version(!X)`; boolean algebra in selectors; a new keyword. *Reopens if* checking bodies under the
wrong width produces false errors on the first 32-bit descriptor.

**D-21 — Three target tiers; no C compiler on tier one** (M13–M16). *Rejected:* "C for bare metal is
settled" (D-16's sentence was about our kernel), "C forever for boards" (violates O-1), "native only" (delays
the first board a year). **D-22 — `مقاس ≥ 32` and little-endian forever; AVR, MSP430, PIC out.**
**D-23 — Xtensa never gets a native backend; radio ESP32s are ESP-IDF components.** **D-24 — wasm32 is a
native target, wasm64 a flag; JVM and .NET are never targets** (no addresses on the JVM; CIL runs in a GC'd
VM). **D-25 — Order:** descriptor → C route → native wasm32 → neighbours → M10-A → RV32 → Thumb-2 → v6-M;
reopens if M10-A slips six months past M15. **D-26 — The compiler writes the image on tier one; foreign
linkers enter only through `.o`; `عين ابني` never invokes a C compiler or `ld`, not even behind a flag.**
**D-27 — No target without an oracle on the desk before its first line.** **D-28 — First QEMU machine
`lm3s6965evb`, first board Pico 2, RV32 before Thumb-2.**

**D-8 amended (2026-09-13) — static and libc-free by default, not by force** (M15). A Linux program that
names a library in `بره` gets `PT_INTERP`, `DT_NEEDED` and a GOT; the compiler, the kernel and the corpus stay
static, and "no `PT_INTERP` without `بره`" is D-8's guard.

**D-29 — Threads: five atomic operations, two traits and one rule in the language; the rest is library in
three modules; the kernel first** (M12). No `select` statement, no async, no detach, no lock poisoning; the
crew is a function that joins, not a value whose cleanup waits. **D-30 — `&ثابت ده` moves to year one.**
**D-31 — `مخصص: مشترك`; the general allocator's lock word is measured, with a written fallback** (a
`خيوط.مخصص_مشترك` wrapper) if self-build slows by more than 2%.

### D-11 — The operating system is a separate project (amended 2026-09-24)

The 2026-09-08 decision made "an operating system in عين" the next station after the compiler. It is now a **separate
project** — عويس — with its own plan and sessions, and not a milestone on this roadmap. عين's work toward it is two
things only: **compliance** (nothing it depends on breaks, and its frozen kit keeps building) and **facilitating its
requests** (ق-N in `~/Dev/Owais/خطة/مطلوبات-من-عين.md`, logged in D-11-r below).

### D-11-r — Kernel requests land in the compiler, not around it

**First batch (2026-09-18).** The عويس kernel (an OS in عين) keeps a list of 17 requests on the compiler.
Three of them blocked ordinary kernel code; all three landed together and boot in one kernel on QEMU
([٠٣_طلبات_النواة.عين](../مترجم/اختبارات/نواة/03_طلبات_النواة.عين), judged by `test_kernel_qemu`):

* **ق-١٦ A naked function may take parameters and return a value.** A context switch takes two and returns
  the old one; without this they became per-core globals. They arrive in the convention's registers like any
  other function, and since a naked function has no frame, `مدخلات`/`مخرجات` on `@تجميع` inside one are
  **refused by name** (evaluating an operand needs a slot) — the text reads `x0`/`x1` itself.
* **ق-١٥ Section bounds as symbols.** The compiler defines `__ain_sec_<name>_start` and `_end` for every
  section it emits — `.text`, `.rdata`, `.data` and any `@قسم("…")` — so a kernel can give its own sections
  different permissions instead of guessing where they end.
* **ق-١٣ `وقّف` in a freestanding build.** It used to write its message with the same machinery as `اطبع`,
  so the link failed on `__ain_write` in a build *defined* by having no output device. The literal message is
  now folded into the trap table at compile time and `__ain_trap` hands it to the `نظام.عند_الوقف` hook like
  any other trap; an interpolated message is a compile error that says why, instead of a link error.

**Second batch (2026-09-18).** Three more, each judged by booting or running both ways -- with the thing
and without:

* **ق-٨ Stack guard (`--حارس_مكدس`).** Every prologue compares the bottom of its frame against
  `__ain_stack_limit` (a slot the kernel fills) and, when it goes under, **disarms the limit** and jumps to
  the handler in `__ain_stack_overflow`. Disarming is not a detail: the handler is itself a function with a
  prologue, and the first version fell into itself. The judge
  ([٠٤_حارس_المكدس.عين](../مترجم/اختبارات/نواة/04_حارس_المكدس.عين)) boots the same kernel twice: with the
  flag it says "فاض عند عمق ١٥٦", without it the kernel dies with nothing to say.
* **ق-٩ A boundary-crossing convention (`@نداء(حدود)`).** Returning from such a function zeroes every
  caller-saved register except the one carrying the result -- on arm64 and x64. The proof is in
  [٣٧_تصفية_الحدود.عين](../مترجم/اختبارات/هدف/37_تصفية_الحدود.عين): the same function without the
  attribute leaves the secret (`0x5EC5E7`) sitting in the register.
* **ق-١٤ Spawning a program from the library (`نظام.شغّل`).** Runs, waits, returns the exit code, with the
  environment and standard handles inherited -- `CreateProcessW` on Windows, `clone(SIGCHLD)`+`execve`+
  `wait4` on Linux (environment read from `/proc/self/environ`). The judge
  ([٣٦_تشغيل_برنامج.عين](../مترجم/اختبارات/هدف/36_تشغيل_برنامج.عين)) runs **itself** with an argument, so it
  depends on no program being installed.

**The 23–24 September batch: عويس, the IDE and عوام, all on the Mac.** Each came with a judge shown to fail on
the old compiler. Every new checker rule was measured first over every file with `دالة ابدأ(` in the sibling
projects (~2,485 files):
* **عويس:** ق-٢١/ق-٢٣ (`0d1e17a`) time on every host, and a wait on an untouched page on macOS really waits; ق-٢٢
  (`d47d08d`) SIMD registers (`b`/`h`/`s`/`d`/`q`, `movi`) in inline assembly and `.كلمة`, checked word for word
  against clang; ق-٢٤ (`5c2328e`) `ملفات.اعمل_مجلد` on every OS; ق-٢٥ (`bdf0d04`) `@قسم(".bss")` zeros stay out of
  the image (`NOBITS` in ELF, and a raw image ends before it); ق-٢٦/ق-٢٧ (`d80e239`) a memory routine was emitted
  after the prologue of the wrapper that first needed it, so the wrapper fell into it — now a branch jumps over it —
  and `"{ن}"` links without an OS (عويس confirmed both on QEMU); ق-٣٠ (`fa3535c`) a constant or global array must
  have as many elements as its type says — the sweep found a real bug in an عويس tool (`[٦٤]` holding 218); ق-٣١
  (`1d70dce`) a constant's or global's value is checked against its written type — even a **used** global accepted
  `ص٦٤ = "س"` — and constants and globals nobody reads are checked without entering the program: no diagnostic
  changed in the sibling projects, and the compiler's own output is byte-identical. عويس froze its kit on `1d70dce`
  and ran both. Then ق-٣٢: trap messages and the عويس line table carried the file's **absolute path** — the compiler
  itself held 14,816 copies of `/Users/…` — so the same source built from two directories gave different bytes. Files
  are now named relative to their root (the package root, `مكتبة/…`, `تراكب/…`, a dependency's name), by the same rule
  letter for letter in stage 0 and stage 1 (the compiler's 13,301 trap messages are identical in both): the compiler
  now comes out byte-identical from any directory, with relative or absolute arguments, and 430 KB smaller.
  Compile-time diagnostics and `DWARF` keep the real path. And ق-٣٣ (`69f5016`): `خلي _ = …` crashed the build with
  «عقدة مش متغطّاة» and no file or line (عويس found it by bisecting an 800-line file) — it now means exactly `_ = …`.
  عويس refroze its kit on `69f5016` (واجهة-0.2.1): the compiler for all three OSes is byte-identical from any directory
  with no `/Users`, so the old "build it in place" workaround is gone, and its judge passes 283/283.
  **And a mistake of ours caught afterwards:** ق-٣١'s check of unread constants covered the library too, so a 64-bit
  Windows constant (`مقبض_غلط`) fell outside wasm32's `مقاس` and building the compiler for wasm32 broke (the sibling
  sweep ran on 64-bit targets only, so it missed it). The check now covers user code only, and `test_wasi_selfhost`
  catches it.
* **The IDE:** ط-٢٤ (`d834081`) entitlements in the Mach-O signature (`get-task-allow` with `--معلومات_تصحيح`, and
  `--صلاحيات` byte-identical to `codesign`); ط-٢٥ (`85d710b`) a local in DWARF carries its declaring file and line;
  ط-٢٦ (`365ca37`) the lexer and diagnostics build without an OS — printing moved to `تشخيص_مطبوع.عين` — and the
  IDE now colours in-process inside عويس (3 of 3 screenshots match the goldens); ط-٢٧ (`228cc5c`) a type that fails to
  resolve (unknown name, missing module) is now **poisoned** rather than «فاضي»: the error appears once, by name,
  without a cascade of «type فاضي has no…» at every later use — the IDE's alternative went from 6 errors to 2, and over
  3,056 sibling files 23 lost diagnostics, none gained, and the first-cause codes are unchanged in every file.
* **عوام:** ط-١…ط-٤ (`0754658`) a TCP server, reads with a timeout, UDP and `نظام.عشوائي`; ط-٧ (`2247aa2`) an optional
  trait reference (`فيه(&ع)` into `(&أي صفة)؟`) at ‑O1, in the builder, in C and in wasm.
* **Still open:** عوام ط-٦ — not reproducible on real x64 Windows or Linux x64 (2026-09-27) with the reported commits;
  stage 0 emits an arm64 PE, so the crashing compiler ran on Windows **arm64**, which is what is left to try.
  عويس ق-٢٠ is done (`f709085`): a read now shares with a writer (`FILE_SHARE_READ | FILE_SHARE_WRITE`), proven
  on a real x64 Windows machine (the old library returns error 32).
* **عويس ق-٢٨ (`38e2d96`, 2026-09-28): the `عويس-arm64` target.** A plain عين program, with no `_start` and no Owais
  package, builds for عويس: `__ain_start` calls `ابدأ`, output goes to the log, exit sends the ending on the start
  channel, and a panic leaves it out (`وقع`). `نظام/عويس.عين` reads the start card and owns the heap, and files live
  in the bag's `ملفات` folder over the file server. Seen on عويس under QEMU (arguments, files, clock, heap, and all
  three endings), with identical bytes from the Mac, ainbox and ainarm.
* **عويس ق-١٠ (2026-09-29): the native `ريسك٦٤` row.** RV64IM bare metal on QEMU `virt` (ELF64 at `0x8000_0000`,
  semihosting with 8-byte blocks), down the same LIR road as `ريسك٣٢` with no C and no linker: its own selector
  (`منخفض_ريسك٦٤`, lp64, `ص٣٢` kept sign-extended and done with the `*w` ops, addresses PC-relative because `lui`
  sign-extends) and image writer (`خلفية/ريسك٦٤.عين`); the runtime helpers are the same LIR with a 64-bit word, and
  `@تجميع` takes RV64 (`ld/sd`, `*w`, 64-bit `li`, `.d` atomics, `sfence.vma`). The encoder agrees with `llvm-mc`
  (325 instructions, 27 `li` edge values); the corpus under `qemu-system-riscv64` matches the native Mac on 57
  programs and 134 suite programs at -O0, -O1 and -O1 with every pass off (the rest refuse by name: threads, A64
  text); every RV32/Thumb image is byte-identical to before; and the Mac, ainbox (Linux x64) and ainarm (Windows
  arm64) build the same bytes for all 1,206 builds. **2026-09-30:** `@نداء(مقاطعة)` with `(إطار: &معدن.إطار_مقاطعة_ريسك)` -- a routine saves `x0–x31`, `mepc` and `mstatus`, calls the body, restores the frame (`sp` last) and `mret`s; `ecall` and a CLINT timer interrupt run under QEMU at -O0 and -O1. Also `--صيغة عويس` (and `--جدول_التموضع`) on RV64: the arm64 format -- a read+execute code section and a read+write data section on its own page (W^X), symbols, lines from the selector's map, and the relocation table (every 8-byte data word holding an address inside the image; the code is PC-relative). The program is still the `virt` program with semihosting output; `نظام_عويس` stays arm64-only. The oracle (`test_owais_relocations`): two links at two bases, the table turns the first into the second byte for byte, and the image runs under QEMU from the `loader` device at its base and relocated. And `--كائن` on RV64: a relocatable ELF64 (`ET_REL`, `EM_RISCV`) rooted at the exported functions, with `R_RISCV_CALL_PLT` for calls, `PCREL_HI20`/`PCREL_LO12_I` for addresses (the LO12 symbol is a `.Lpcrel_hi` label on the `auipc`), and `R_RISCV_64` for data words. The oracle (`test_rv64_object`): `llvm-readelf` and `llvm-objdump -dr` accept it, and `ld.lld` links three Ain objects (a naked `_start`, a "main", the library) into an image that prints under `qemu-system-riscv64` what the direct image prints, at -O0 and -O1. And `--معلومات_تصحيح` on RV64: DWARF 4 with 8-byte addresses in the ELF image (a subprogram per emitted function, lines from the selector's map) like `ريسك٣٢`; the sections are not loaded, so the loaded bytes are unchanged; with `--كائن` or `--صيغة عويس` it is refused by name. The oracle (`test_dwarf_rv64`): `llvm-dwarfdump --verify` is clean, every row is the line `llvm-objdump --line-numbers` shows, and `llvm-symbolizer` and `lldb` (`image lookup -a`, nothing run) map its address to the same file:line, at -O0 and -O1. ~~**Not yet:** boards from a descriptor~~ -- landed 2026-10-12 (`virt_rv64` and `sifive_u`; see "closing the remainder" below).
* **عويس ق-٣٥ (2026-09-29): a relocation table in the Owais format.** `--جدول_التموضع` with `--صيغة عويس` or
  `عويس-arm64` makes the header 56 bytes (version 2) with the address of an `OWRELO1` section at byte 48: sorted
  64-bit offsets of every word holding an address, including every symbol and line-table address, so the loader
  can place an app anywhere. The judge links each program twice, at `0x8000_0000` and at `0x7_1234_0000`: fixing
  the first image's words from its own table gives the second image byte for byte, for 198 corpus programs at
  -O0, -O1 and -O1 with every pass off. Without the flag every image is byte-identical to before. A 32-bit
  absolute address (`.long label` in x64 assembly) is now refused with the table, in the raw format (ق-٦) too.
* **عويس ق-١٢ (2026-09-30): contracts.** `@يتطلب`/`@يضمن` (with `النتيجة` and `قديم`) on functions, `@ثابت_النوع` on
  structs and `@ثابت_اللفة` before loops -- attributes, so still 41 keywords (spec §24). A contract is lowered before
  collection: the function becomes a wrapper around `<name>#جسم`, so every return passes the postconditions, and a
  broken contract stops like `اتأكد` with its message at the contract. Contract expressions only call `@صافي`
  functions (no printing, global writes, mutable references or `على مسؤوليتي`); `--عقود شيل` keeps the checking and
  drops the code. At -O1 the wrapper is always inlined, so a precondition is checked at the call site and the caller's
  facts remove it; the simplifier now also folds a branch its facts decide. `--تقرير_العقود` lists which contracts the
  optimizer removed and `--عقود_لازم_تتثبت` fails the build when any is left -- the optimizer's proof, not a separate
  prover, so the judge (`test_stage1_contracts`, 32 programs) runs everything at -O0 and -O1. (`@يضمن` in `طبّق صفة`,
  invariants on struct literals and the real verifier are done below.)
* **عويس ق-١٢ (2026-10-01): the prover.** `--أثبت_العقود` generates verification conditions from the low IR (before
  optimization) and decides them with a DPLL(T) solver for linear integer arithmetic written in عين (CDCL + simplex in
  exact 256-bit rationals + branch-and-bound): every contract is proved, refuted with a counterexample (input values
  that stop the program there), or unknown with a reason (spec §24.5). Integers are exact per width and signedness
  (checked operations give ranges, wrapping uses auxiliaries, division/remainder/shift by constants are exact); calls
  are modular (a callee's preconditions are goals at the call site, its postconditions assumptions); loops are cut at
  their head with `@ثابت_اللفة`, which must hold on entry and on every return, and a proof that uses an unproved
  invariant is reported unknown. `--اطبع_شروط_smt` dumps every condition as SMT-LIB2, `عين حلّ` runs the solver alone,
  and `--عقود_لازم_تتثبت` accepts what either the prover or the optimizer proved. The judge (`test_contract_prover`)
  re-decides every condition with z3, replays every counterexample, fuzzes the solver against z3, and runs random
  contract functions over their whole 8-bit input domain. On Owais's `نواة/صفحات.عين` pilot it proves the
  page-aligned call of `ضيف_مدى` and says why the rest is unknown (device-tree values, page-table reads,
  `بتاعتنا`); the other two calls pass the device tree's RAM end, which is never rounded to a page — rounded down,
  all three are proved. **Not yet** (both landed 2026-10-13 with `@بيكتب`, see "closing the remainder" below)**:** non-linear arithmetic, frame conditions for calls without contracts (`@ثابت_النوع`
  assumed on entry is done below).
* **عويس ق-١٢ (2026-10-01): contracts, completed.** (1) Contracts in `طبّق صفة على …` work like on any function:
  `<name>#جسم` is an extra member of the impl, registered as a method of the type (`<name>#<number>#جسم` for a trait
  with arguments), and the wrapper is what the trait table holds, so `@يضمن` is checked at every return from a direct
  call, a generic function and `&أي صفة`; `@يتطلب` there is a wrapper too and is proved when all its calls are direct
  and proved. The prover now counts a function's address as taken when it sits in a constant (a table of functions)
  or in a trait table -- before, the precondition of a function called only through a constant table was reported
  proved while it stopped the program. (2) `@ثابت_النوع` is now checked on every **struct literal** of the type, in any
  module (`ن { … }` becomes `ن { … }.افحص#()`; a literal in a constant expression is folded at compile time, and
  `broken-invariant` if it is broken), and after `&ده` methods in `طبّق صفة على` the type. The condition is written
  once, in a generated `ثابت#ك` function, and every check is a call to it. A `@صافي` function may now carry contracts,
  and a contract whose condition is directly a call to an impure function is now refused (it used to slip past the
  purity check). (3) The prover assumes `@ثابت_النوع` on the receiver on entry to the type's functions when the type
  is **sealed** (spec §24.5): its fields are written by assignment to `ده.<field>` inside its `&ده` functions only,
  `ده` is never passed whole, the condition reads the value only, and no value comes without a check -- those the
  checker verifies -- and the prover itself proves that the invariant holds at every call inside the `&ده` functions
  (a call may reach the value through a global while its fields are half-written). The report says «مفروض» or «مش
  مفروض» and why for every type. The judge grew: random types with their methods run over all their small values,
  with every hole at random; each sealing rule was removed on its own and the judge caught a "proved" that stops.
  (4) `--أثبت_العقود` (with `--اطبع_شروط_smt` and `--عقود_لازم_تتثبت`) now works with `شغّل` and `اختبر` too -- the
  report comes before the program's output, and the program does not run when a contract is not proved under
  `--عقود_لازم_تتثبت` -- and a build with the flag no longer takes the image from the build cache without running
  the prover.
* **عويس ق-٣٧ and ق-٣٨ (2026-10-06): the heap on the 0.4 map, and the compiler itself on Owais.** `نظام/عويس.عين`
  now puts the heap at `0x1_0000_0000` (it was `0xB000_0000`, capped at 64 MiB) with the program's manifest limit as
  its only limit, and freed runs go back to per-page-count lists and are reused zeroed. `bootstrap/تراكب_عويس` is a
  fourth overlay next to Mac, Linux and WASI: `ابني مترجم/عين.عين --مكتبة bootstrap/مكتبة٠ --تراكب
  bootstrap/تراكب_عويس --هدف عويس-arm64` produces the compiler as an Owais image. Both were a workaround in the Owais
  repository (`أدوات/مترجم_عويس`) and moved here at their request. Judges: `test_owais_selfhost`, and Owais's own
  judge on a copy of their repository -- the compiler built with this overlay ran on Owais under QEMU and built a
  program byte-identical to the host's.
* **عويس ق-٣٦ (2026-10-06): UEFI applications.** `--صيغة uefi` with `--هدف arm64` or `x64`: a freestanding `PE32+`
  image with its relocation table and subsystem 10, entered at `@تصدير @اسم("efi_main")`, an ordinary function of two
  arguments (image handle, system table) -- no assembly `_start`. And `bic` with an immediate in `@تجميع` (it is
  `and` with the inverted mask). The judge (`test_uefi`): the independent PE reader, and edk2 firmware under QEMU on
  both architectures, which runs the application and refuses the same image with subsystem 3.
* **عويس ق-٣٩, ق-٤١ and ق-٤٢ (2026-10-06): freestanding x64, and debugging on Owais.** ق-٣٩: the byte routines in a
  freestanding `x64` image came out of the A64 assembler (`#UD` on the first call) and implicit copies and zero
  fills never requested them; now, after the last function, every routine the image calls and nobody defined is
  emitted in the target's instructions (kernel `09_x64_روتينات_البايتات` under `qemu-system-x86_64`). ق-٤١: `lock`,
  `cmpxchg`/`xadd`/`xchg` with memory, `fs:`/`gs:`, 16-bit segment loads, `retfq`, `xsetbv`/`xgetbv`, `bt*`, and a
  conditional jump to a function, in x64 `@تجميع` -- byte for byte with clang (`test_asm_x64_kernel`). ق-٤٢:
  `--معلومات_تصحيح` with an Owais image writes DWARF 4 to an ELF file next to it (`<output>.dwarf`), and the image
  stays byte-identical. ق-٤٠ (an `عويس-x64` target): the Owais format and its relocation table work on x64
  (`--هدف x64 --صيغة عويس`, now judged); ~~the runtime and `نظام/عويس.عين` on x64 wait for Owais to fix its
  system-call convention there~~ -- Owais wrote the convention (ق-٤٣) and the `عويس-x64` target landed 2026-10-13.
* **ASQL's requests (2026-10-06).** ط-٤: a valueless `اخرج` in a `لف` that must yield a value is now a type error --
  it used to pass and the function returned whatever was in the register (stage 0 too). ط-٣: `@بتات(س)` -- the bits
  of an `ع٣٢`/`ع٦٤` as `ط٣٢`/`ط٦٤`, with no `على مسؤوليتي`. ط-٥: `==` and `≠` on byte slices (`[]بايت`, `[]ثابت بايت`)
  compare bytes like `نص`; slices of other types ~~still do not~~ (landed 2026-10-13: element-wise). ط-١: `ملفات.افتح_للتعديل`, `ملف.اقرا_عند`,
  `اكتب_عند` and `ثبّت` on every host (`pread`/`pwrite`/`fsync`; `OVERLAPPED` and `FlushFileBuffers`;
  `fd_pread`/`fd_pwrite`/`fd_sync`; file-server calls 12/13 on Owais) -- run on Mac, Linux x64 and WASI (node:wasi);
  **Windows is built only** (both machines were off). ط-٢ (interpolation as a `نص` argument) was not done: the spec
  (04 §12) says interpolation never allocates, so that is a language decision.
* **Closing the remainder (2026-10-12/13).** Everything below landed with a judge shown failing on the old compiler,
  and the gate passed on macOS afterwards (Linux x64 and Windows skipped: the machines do not answer).
* **`ريسك٦٤` boards from a descriptor (`500f53b`).** `--لوحة` on the native row writes a two-segment ELF64 like the
  32-bit boards: flash (`_start` parks harts other than 0 and sets the stack and `mtvec`; a trap routine saves the
  whole `معدن.إطار_مقاطعة_ريسك`, dispatches on `mcause` and re-arms the CLINT; then code, constants and the data
  payload) and RAM (stack, data copied by the entry, heap). New output device `ns16550` beside `sifive_uart` and
  semihosting; two boards ship, `virt_rv64` and `sifive_u` (real flash, two harts). Whatever the descriptor asks for
  that the row cannot honour is refused by name. Oracle `test_board_rv64` (in the gate): four programs on both boards
  at -O0 and -O1 under `qemu-system-riscv64`, layout read by `llvm-readelf`/`llvm-objdump`. **Not yet:** real
  hardware, PLIC dispatch, a payload-free `.bss`, RV64 boards through C.
* **Owais requests ق-٤٣, ق-٤٤ and ق-٤٥ (`97c8cf0`, `866458f`, `80f0878`).** `@تجميع` in an unselected machine arm is
  no longer judged by the built machine's register count or width; an 8-operand arm64 arm passes on x64 builds. Two
  goldens (51, 52) in the target corpus. `--صيغة عويس` without an exported `_start`: the compiler emits the entry
  (call to `ابدأ`, then a trap; shadow space on x64) and names it in the symbol table, so an Owais app's entry is one
  plain line. Run on Owais on both machines; raw and kernel images unchanged. Target `عويس-x64` — Owais image with an
  x64 runtime (the 4-byte `66 90 0F 05` call, ending on the start channel, `rdtsc` clock), with `نظام/عويس.عين` and
  the compiler overlay now covering both machines. Run on Owais under QEMU q35: a plain Ain program (arguments, heap,
  files, sleep, exit code, trap) and the compiler itself producing host-identical bytes. Still open: threads.
* **Assembler, wasm and language leftovers (`dbbc042` `cdb8e72` `4f1af14` `d178d71` `b2da275`).** The arm64
  inline-assembler leftovers landed (`hlt extr rev16 rev32 bfi bfxil csneg`, register-offset vector `ldr`/`str`,
  shifted `movi` arrangements), word-for-word with clang; nothing answers "not implemented yet" any more. wasm32:
  64-bit saturating arithmetic and saturating `ط٣٢` multiply now work on the tree path (were refused); judged by a
  wasm row in `test_saturating` under node. The rest of Asqal ط-٥ landed: `==`/`≠` on any slice is element-wise using
  the element's own `==` (a call to the generic `صفات.شرايح_متساوية[ت]`, identical on every backend); element types
  without `==` and ordering stay refused. O-16 landed as library code: `ترتيب_ذرّي` and the five `_بترتيب` twins, each
  ordering emitting its own instruction (judged by llvm-objdump on arm64 and x64). Folding at the call site is still
  open — functions with `@ذرّي_*` never reach the low IR, so they are not inlined — and the x64 `xchg` cost is not
  measured. A surface element may now be a generic function; conformance matches type parameters by position, bounds,
  and exact signature in every alternative.
* **Debug information (`3362606` `dc90965` `5747ab4` `2311959`).** Aggregate types in DWARF (structs, arrays,
  slices/strings, tagged unions, optionals, results) described from the type table; unsigned ints fixed to
  DW_ATE_unsigned. Judge: test_dwarf_types (live lldb on macOS, static on other rows). test_dwarf32 now runs on macOS.
  --معلومات_تصحيح now works for Owais images on x64 and RV64 (side file) and for RV64 relocatable objects (relocated
  .debug_* sections). Judge: test_dwarf_owais_rows. Globals and thread-local variables are DIEs (ELF:
  GNU_push_tls_address; Mach-O: TLV descriptor form). lldb reads each thread's copy live on macOS; gdb on Linux not
  run. At -O1, frame-slot-resident locals get exact locations; others are DIEs without a location. Location lists for
  register-resident values still open (needs debug-value instructions in the low IR and live ranges from the
  allocator).
* **The prover, part 10 (`3997c0c`).** Products of two unknowns and division/remainder by an unknown are defined
  variables seen through linear lemmas (zero, sign quadrants, McCormick over the path condition's ranges); variable
  shifts and arbitrary constant masks are exact. Models are checked against the definitions before "refuted", and the
  SMT dump states the definition itself (`QF_NIA`) plus one lemma audit per variable, so z3 judges the lemmas. Every
  function gets a computed write effect (symbols, objects behind its pointer parameters, or "anywhere"); small
  loop-free callees are inlined; writing loops are framed. Judges: 14 corpus programs (125 proved / 25 refuted / 24
  unknown, from 67/14/15 on 11), 2100 random programs with zero wrong proofs, and the exact-bounds judge. On the real
  `صفحات.عين` this alone proved 1 of 20 `سيب` obligations -- the lock helpers are `@تجميع`, so their effect is
  "anywhere" -- which is what led to `@بيكتب` (part 11 below).
* **Freestanding runtime and boards (`ba7e32b` `1f1dedd` `1530c68` `7601630` `907e27e` `be32644` `c1c5257`
  `43ba64c`).** `نظام.عند_الطباعة` landed: an output hook for freestanding builds on the native 32-bit rows and
  boards, the C path and arm64 kernels (where `اطبع` is accepted once the hook is reachable). Still refused: RV64,
  wasm32, freestanding x64. `نظام.عند_الوقف` on native macOS/Windows, the C path, the 32-bit rows and boards, and
  arm64 kernels; Windows x64 built but not run. (`وقّف`/`اتأكد` with a message now reach the hook too -- `58f9e74`.)
  Freestanding backtrace (through the output hook) and a marker line for a mid-chain frame missing from the table.
  Open: no walker on x64 or the 32-bit rows. `عين أهداف` lists the shipped boards. `ذرّيات = مقاطعات` on the native
  32-bit rows and boards, cells up to 64 bits; `mps2-an385` descriptor shipped. Open: `قفل_عتاد`, and the method on
  C/wasm/RV64. Freestanding trap election on arm64 when the descriptor gives `الأنوية ≥ 2`. The 32-bit literal
  inventory is registered (no open site) with a test that fails on any new one. `@محلي_للخيط` on bare-metal RV32
  through `tp`. Open: RV32E, Cortex-M, RV64.
* **`wasm64` (`2804cea` `ba80010`).** the `wasm64` flag — row `واسم٦٤` is the `واسم٣٢` machine with pointer width 8 on
  the same backend (one "address type" question at every load/store, `memory.copy/fill/grow`, the shadow stack and the
  data segment; wasm32 modules byte-identical), freestanding over the `ain_host_*` hooks with pointers crossing as
  `i64`/BigInt; WASI with width 8, `--بالسي` and `--خام` are refused by name; `هدف.الآلة` stays `واسم٣٢` and
  `هدف.عرض_المؤشر` tells the rows apart. Judge `test_wasm64` (gated): 56 corpus programs and 176 suite programs equal
  native arm64 under node at tree level and -O1 with the whole heap above 4 GiB, a 5 GiB allocation actually
  addressed, and V8 plus `obj2yaml`/`llvm-objdump` on the module. **Still open:** threads and subprocesses under WASI
  (refused by name); wasmtime not installed.
* **The prover, part 11 (`617fd4d`).** A function states what it may write (globals by name, `*param`, or nothing).
  The prover checks the declaration against the computed effect — a write outside it is a compile error that names it
  — and trusts it unchecked only when the body has `@تجميع` or a raw write in a function containing `على مسؤوليتي`;
  every trusted declaration is listed by name in the report. Callers use it as the callee's effect. With it: a `@صافي`
  result depends only on what the function reads, and division by the same constant shares one quotient. Judges: 15
  corpus programs (133/25/27), 3700 random programs with zero wrong proofs. On the real `صفحات.عين`, with declarations
  on the lock and interrupt leaves and contracts on the page producers: `اوعد` is proved and 11 of 20 `سيب` goals.
  **Left:** the signature covers a whole body rather than a statement, the check runs only under `--أثبت_العقود`, and
  the UART leaves are still undeclared.
* **Library, threads and WASI (`46a843a` `2cd32c2` `66d73db` `f73a6cd` `eae372e` `cb52e26`).** Library (Part 7): the
  remaining string functions, `ط٦٤.من_نص`, a correctly rounded `ع٦٤.من_نص` (bit-for-bit with Python `float()` on 40k
  strings), `أرضية/سقف/قرّب/قوة`, the `أول/مرقّم/بخطوة` adapters, `مجموعة`, `طابور`, `صندوق`, `عداد_مرجعي` and its
  atomic twin, `ملف.روح_ل`, `افتح_للكتابة`, `نظام.اقرا_سطر`, `اتأكد_يساوي/اتأكد_مشكلة` — landed. (The operator traits,
  `نسخ` and `عشوائي` landed below.) Still open: fractional `قوة`. Threads: `قفل_قراءة_كتابة[ت]` (writer-preferring)
  and `ورشة` landed; M3ب now covers assignment, binding and by-value arguments; `قفل_دوّار.جوه` is the safe scoped
  access (and `ماسك_دوّار.قيمة()` returns `&ت` after borrow rule 5 below). WASI: `اقرا_مجلد` (`fd_readdir`) and `وقت`
  (`clock_time_get`, `poll_oneoff`) landed, judged under real `node:wasi`.
* **Operator traits and moves (`ad39587` `fc06401` `6145ae3` `72b00f3` `c2d4003`).** Operator traits: `+ - * / %`,
  `+=` and `س[ي]` on user types, bound in the checker with no backend change (`فهرسة` is `عند(&ثابت ده)` plus
  `عند_متغير(&ده)` -- a Decision in Part 7); `@اشتق(نسخ)` is now a checked marker. `لكل (أ، ب) في` over any sequence
  of tuples; `ياخد` of an owned value moves it into the closure, and a thread cleans its copy when it finishes. Seeded
  `عشوائي` (xoshiro256**; `بين(أ، ب)` instead of `.في(أ..ب)` -- a Decision). Fixed on the way: `س = س.ف()` with a
  consuming `ف` cleaned twice. Open: fractional `قوة` (1-ulp log/exp), moving values that hold `&أي مخصص` into a
  detached thread (`مستقل`), and `قايمة[(أ، ب)]` in expression position.
* **Defects caught and fixed (`9b04d9a` `9b3ecc5` `15375e0` `4ad4c4b` `85f2f7b` `df7b456` `9ea01a0`).** A trait
  method's by-value `ده` is a view of an owned value (arithmetic traits excepted: they consume): interpolation, `==`,
  hashing and `&أي صفة` borrow, and cleanup runs once -- it used to run twice. Float literals are correctly rounded
  (`strtod` bits) and `ع٣٢` rounds once from the decimal: 65k literals match Python, where the old lexer was an ulp
  off on 62% of them. `وقّف`/`اتأكد` with a message reach `نظام.عند_الوقف` on every row with an output device. Borrow
  rule 5: a reference returned from `&ده` borrows from the receiver, and `ماسك_دوّار.قيمة()` returns `&ت` (remaining:
  `&ت؟`, slices, `خيوط.ماسك`). Expression-body functions clean their owned parameters. On `ريسك٦٤` the
  `@جمع_بفيض`/`@طرح_بفيض`/`@ضرب_بفيض` flag was computed at 32 bits for 64-bit operands (golden `أزواج/07`). `@فسّر`
  between integers and floats is pinned by a golden on every row (it already worked). The system-register table was
  regenerated from LLVM 23 (1,624 names, additions only). In the gate on macOS, four stages that executed a Windows
  image (the 32-bit rows, `test_kernel_qemu`, `test_board_qemu`, `test_native32`) now run, `test_native_rv64` joined
  the list, and the `test_c32_corpus` run bound is 600 s (armv7 fractions under QEMU).

**Ain IDE's requests (2026-09-21/22).** The editor (its own project, using the compiler as a server) had a
per-OS "surface" of its own wherever the library fell short, and a request list ط-١…ط-١٥. What landed, each with a
judge shown to fail on the old compiler:

* **ط-١** `--رسومي`: a Windows image with no black console (the linker knew the subsystem; the flag was missing).
* **ط-٣** `ملفات.اقرا_كله` reads to EOF: `/proc` files and pipes report size zero.
* **ط-١٤** the default target is the host: a Linux-built compiler refused `شغّل` without `--هدف`.
* **ط-١٢** Arabic digits in command-line options (`--عند ٦:١٨`).
* **ط-١٥ and ط-٨** an error inside `{…}` in a string points at `{{`, and a raw control character in a string is an
  error.
* **ط-٢, ط-١٠, ط-٤** `نظام.بيئة`, `نظام.مجلد_مؤقت` and `ملفات.اقرا_مجلد` (sorted by bytes -- the same result on NTFS
  and ext4), and the `pipe2`/`dup3`/`fcntl`/`ppoll` numbers.
* **ط-١١** `نظام.شغّل_وامسك` and `نظام.ابدأ_عملية`: stdout and stderr on one pipe, non-blocking, with a timeout, and
  no console window on Windows.
* **ط-٧** a warning for `&ده زي *نوعه` in a method with a reference receiver: that is the address of the reference's
  slot, not the object.
* **ط-٦ (first step)** the editor's `افحص` goes on to the checker after a parse error (fuzzed on 1287 cut programs:
  zero crashes), the front end's one mutable global became a field, and the tree's out-of-memory flag is read.
  Also comment tokens in `--اطبع_الرموز`, and JSON diagnostics with `--عند`.
* **ط-١٣** a question whose answer was in the spec: `{٢ + ٢:ع}` prints `٤`, the default is Latin -- now said
  explicitly.

The second batch (2026-09-22), each also failing on the old compiler:

* **ط-٥** a module inside a dependency resolves its `هات` from **its own package** first, keyed `dep.path` -- the same
  key the root uses (`هات مترجم.مصدر`), so one file loads once and its types are one type. Before, `هات مصدر` inside
  the compiler, imported by the editor, looked in the editor's root: "unknown name".
* **ط-١٦** recovery inside a function: after `ن +` the lexer drops the newline, so the error landed on the next
  line's `رجّع` and recovery ate it too. An error on a statement-only keyword that starts a line now stops recovery
  before it; `--عند` answers in the same function as the broken line.
* **ط-١٧** `--اللي_ينفع line:col`: completion from the compiler -- after `a.b.` the fields and methods (or a module's
  public items), otherwise everything in scope, one JSON line each with kind, type, prefix and definition.
* **ط-١٨** comment tokens after a BOM were one character late at the start.

* **ط-٦** the front end as a library: the lexer, parser and checker now build **and run** on `مكتبة` too. Nothing in
  the logic changed -- the name `أي_مخصص` exists in `ذاكرة.عين` in both libraries (the concrete allocator in
  `مكتبة٠`, `&أي مخصص` in `مكتبة`), the lexer stopped using `@…_بفيض` (a struct in one library, a pair in the other),
  and two modules split with `رموز.اقسم_عند`. The judge is a package that depends on the compiler's folder and lexes
  and parses a broken file in the same process. The driver is not part of it.
* **ط-١٩** parameters and locals in DWARF (`DW_TAG_formal_parameter`/`DW_TAG_variable`, names as written, base and
  pointer types, `DW_OP_breg31` from `sp`) -- `info args`/`info locals` in gdb. Without optimisation only: at `-O1`
  the value may live in a register, and a wrong location is worse than none.
* **ط-٢١** `-O1` line rows: the low-IR selectors record a row wherever the source node changes, so rows go only
  with the code the optimiser removed, and gdb stops on a line inside an optimised function.
* **ط-٢٠** DWARF in PE images, MinGW-style: the four sections appended after the last one once the image is linked
  (long names through the COFF string table, addresses at the preferred base with no relocation). lldb stops, steps
  and reads locals on Windows; llvm-dwarfdump verifies arm64 and x64; without the flag the image is unchanged.

* **ط-٢٢** `--اعتمادية name=dir` (repeatable) and the `عين_اعتماديات` environment variable override `عين.حزمة` and the
  lock -- the editor's judge builds against `git archive` snapshots, where a path written in the manifest is wrong.
* **ط-٢٣** variables on x64 too (`DW_OP_breg7`, `rsp`). arm64 lldb cannot debug an emulated x64 process, so the judge
  is structural: the parameter's DWARF offset is the slot the code spills `rcx` into.

ط-٩ (Mach-O) remains, waiting for the Mac.

**A sweep of every suite outside the gate (2026-09-22): 11 red, none of them known.** Three causes, none a
regression of the day:

* **The harness.** `بمترجم_جاهز` replaced `stage0_build` with a copy of the compiler **for any entry**, so the x64
  suites that build a tool ran the compiler instead ("unknown command"). Now only the compiler's own entry is
  copied and tools are built with `$AIN` on `مكتبة٠`. Three suites went green without touching the compiler.
* **The two overlays** (Linux and WASI) had not followed the library since `&أي مخصص` entered the host surface
  (`180d825`): the WASI platform had no `ساعة_نانو`, so the compiler **did not build for WASI at all**. The copies
  now carry `&مخصص` (the frozen `مكتبة٠` has a concrete allocator), and the tests compare after exactly that
  substitution. The WASI chain on node and the Linux chain are green again.
* **Imports.** A threads program imported `ws2_32.dll`: the diagnostics pass, which also checks dead functions,
  still marked the `بره` they call as reachable on Windows -- for stage-0 parity. Since sockets landed every
  program, "hello" included, loaded ws2_32 at startup. It no longer marks anything: "hello" went from 49 imports
  across three DLLs to 9 from kernel32.

One more was stale, not broken: `test_x64_selector` insisted 64-bit saturation must be refused, and the backend had
finished it; it now compares both targets' results at the limits. All of them are in the gate now, with
`test_packages`.

The second half of the sweep found two more, both older than the day. **The compiler no longer linked through C**
(`test_c_selfhost`): clang turns the overlap-safe copy loop into a call to `memmove`, and under `-nostdlib` only
`memcpy` and `memset` were defined. `memmove` is defined now -- **weak**, because the first version collided with the
32-bit test runtime's own (`test_c32_corpus` caught that within the hour). And **an RV32 `--كائن` image hung under
QEMU**: QEMU recognises the semihosting triple only inside one 4 KiB page, and the padding measured the offset from
the section's start -- right in a full image, whose section starts on a page, wrong in an object linked after other
objects. It stopped at 0x80001ffc. The triple now starts on a 16-byte boundary and the object's `.text` is 16-aligned,
so 12 bytes can never straddle a page wherever they land. `test_dwarf_linux`, `test_dwarf_windows`,
`test_c_selfhost` and `test_elf32_object` joined the gate.

And the last one: on the RV32 C row `خيوط/11_حضّر` trapped with an overflow in `حضّر` (pointer + length). GCC
**sign-extends** a 32-bit pointer converted to a wider integer, the emitted C computes in `int64_t`, and RV32 RAM on
QEMU sits above 0x80000000 -- so an address became negative and the range check fired (Arm32's RAM is below, which is
why only one row saw it). Pointer-to-integer conversions now go through `uintptr_t`; the RV32 C row agrees on 116
programs with zero differences, and `test_c32_corpus` joined the gate.

**Gate 44 over all of it (2026-09-22, `7328ec7`): 59 stages passed**, including the thirteen suites that joined
tonight; Linux x64 was skipped because `ainbox` does not answer.

**And the last red one, `test_stage1_runtime`** (stage 1's runtime against stage 0's, byte for byte): the two had drifted
at exactly one place -- M17 made `__ain_memcpy/memset/memcmp/memeq` word-wise and then alignment-checked in stage 1,
while stage 0 still emitted the byte loops, so all six configurations differed at byte 676 by 208 bytes. The four
routines were ported to stage 0 instruction for instruction; the suite is 23/23 and in the gate, and a fresh-host
bootstrap (stage 0 → compiler → compiler) reaches the same bytes as before. **Nothing known is red outside the gate:** a
second sweep of all 65 non-gated suites is 65/65, and **gate 45 (`e29e4f6`) passed all 61 stages with none skipped** --
`ainbox` answered again, and Linux x64 built and ran 199 programs the same as arm64, 0 different.

**And a compiler bug caught on the way -- silently empty method tables.** The ط-٣ test failed on Windows with "OS
error 998", for a far-away reason: the first coercion to `&أي مخصص` happened inside a dead `لينكس` arm, a call
through a table has no edge, so the table's methods were marked tentative and never reached -- and were emitted
**with empty bodies**. The live coercion after it called a table of empty functions: `احجز_خام` returned garbage and
the read wrote to a bad address. No error, no warning, and it could hit any program with `شوف النظام`. The fix: an
existing table records its edges from every coercion. The judge is a golden with a RISC-V arm dead on every target:
the old compiler printed "قال 1629485392".

**ق-٢, ق-٧ and ق-٣: `--صيغة عويس` (2026-09-22).** عويس built its programs raw, split them with a tool that
searched for a magic number, and every program wrote its own symbol table by hand with names packed into 8 bytes.
Now the compiler writes its format ([صيغة_عويس](../مترجم/صيغة_عويس.عين)): sections **with permissions from each
section's characteristics**, W^X enforced (a writable+executable section stops the link), a symbol table with
function names, and a line table instead of DWARF whose address sits in the header slot that used to be "reserved".
The judge is an independent reader: the program's sections are **byte-identical to `--خام`**, the entry is the raw
stub's target, and the write-into-code row is at its line. On عويس's own `مرحبا.عين`: `خرّب_نفسه` at
مرحبا.عين:74 -- the line that faults. On عويس's side: the loader reads 32-byte symbol entries, and the lines from
the last header slot.

**ق-١١: VMX (2026-09-22).** EL2 on arm64 was already there without anyone saying so (`hvc`, `eret`, `tlbi …e2`, `at
s1e2…`, and the EL2 registers from the ق-١٩ table). What was missing was the x64 assembler: `vmxon/vmclear/
vmptrld/vmptrst`, `vmread/vmwrite`, `invept/invvpid`, `vmlaunch/vmresume/vmxoff/vmcall/vmfunc` -- 18 forms byte for
byte as LLVM. ~~Still open: the `@نداء(مقاطعة)` frame saves `ELR_EL1`, so an EL2 handler is written naked.~~ Closed 2026-09-30:
`@نداء(مقاطعة، EL2)` saves and restores `ELR_EL2`/`SPSR_EL2` in the same `إطار_مقاطعة` (only `op1` changes, 0 → 4;
LLVM reads the words as `mrs x0, ELR_EL2`). Oracle: a kernel booted with `-M virt,virtualization=on` takes a `brk` at EL2
(the handler adds 4 to `الرجوع` and writes 42) and an `hvc` from EL1 (EC 22, adds 100 → 107); the old compiler
accepted the attribute in silence, saved `ELR_EL1`, and looped on the `brk` forever. `EL3`, a third argument, and a
level on any other row are refused.

**Gate 39 over ق-١٨ and ق-١٩ (2026-09-21).** 36 stages passed, including the two new suites
(`test_sysregs`, `test_run_timeout`), the kernels, the targets and native 32-bit; Linux x64 was skipped
because `ainbox` does not answer. Two stages failed **on the same program** -- `كسور/فرق_الكسور` -- by timeout:
the arm32 row (300 s) and the C route (60 s). The program is not slower: it takes 17-19 s natively with every
frozen compiler from 09-17 to today, and its arm32 code is **the same bytes** that passed under 300 s in gate
37. The two bounds sat within about 10 % of its run time, so they had started judging the machine's load. A
timeout catches a hang, it does not measure speed, so both were widened **for everything** -- 900 for the row,
180 for the C route -- not excepted for this one program (the exclusion lesson above). Both stages were rerun
alone on the same frozen compiler and pass (176 agree, 0 differ). The program's own comment says "a second or
two"; that is stale, it is 17 s.

**ق-١٨ `شغّل` with a timeout (2026-09-21).** عويس's judge runs QEMU through `نظام.شغّل`, and if the
kernel hangs the judge hangs with it for ever instead of saying "crashed" -- so mutations that hang the machine
were never counted as caught. Now `نظام.شغّل_بمهلة(path, args, timeout_ms, alloc): ص٣٢؟ والا ط٣٢`: a program
that does not finish in time is **killed**, the call returns only once it is really dead, and the result is
"none". "None" rather than a reserved exit code, because QEMU can exit with any number.

On Windows it is `WaitForSingleObject` with the timeout, then `TerminateProcess`. On Linux it is `wait4` with
`WNOHANG` every 10 ms against the monotonic clock, then `SIGKILL` and `wait4` until it is dead -- and if the
child managed to finish on its own between the last look and the kill, its real code is returned. Only the
program itself is killed, not what it started; QEMU is عويس's direct child, so that is enough.

**The judge** is a golden that runs **itself** twice
([37_تشغيل_بمهلة](../مترجم/اختبارات/هدف/37_تشغيل_بمهلة.عين)): a child that exits with 7 (must come back as 7)
and a child that spins for ever under a 300 ms timeout (must come back as "none"). It passes on arm64, x64 and
Linux arm64; Linux x64 waits for `ainbox`. Alongside it,
[test_run_timeout](../bootstrap/tests/test_run_timeout.py) judges what the output cannot show: the time, and
that **no process from the image is still running** once the parent has returned. **It was shown to fail:**
without `TerminateProcess` both Windows targets fail in 35 s ("the parent hung"), and without `kill` Linux
fails in 16 s.

**Two traps caught in the judge itself.** (1) The first version deleted the image after the run as proof that
nothing was running from it -- but a freshly built x64 image stays locked for a moment after all its processes
are gone (probably the emulation cache or the scanner), so the process list is now asked directly. (2) The
second version **hung** on the broken build instead of failing: `subprocess.run` kills the parent when its
timeout expires and then waits for the pipe to close -- and the still-spinning child inherited the pipe. The
very fault ق-١٨ exists to fix, in its own judge. The output now goes to a file.

**ق-١٩ Every system register by name (2026-09-21).** عويس was writing `s3_0_c14_c1_0` for
`cntkctl_el1`, `s3_0_c0_c6_1` for `id_aa64isar1_el1` and `s3_0_c2_c1_0` for `apiakeylo_el1`, because the
assembler knew only 32 names. `mrs`/`msr` now take **1252 names** -- everything LLVM knows -- in any letter case.

**The table is generated, not hand-written.** Every possible `mrs` and `msr` word (65536) was put through
`llvm-objdump --mattr=+all`, and every encoding that came back with a name was recorded with its direction:
read, write, or both. Found on the way: there were **two hand-kept tables that disagreed** -- 32 names in the
assembler, 14 in the disassembler (and a third copy of 14 in the Python decoder). So a name the assembler
accepted came back from the disassembler as a number. Now both read
[مسجلات_النظام](../مترجم/مسجلات_النظام.عين), and so does the Python decoder. All 32 old entries matched LLVM.

**Direction is checked now.** The old assembler silently accepted `msr midr_el1, x0` -- a write to a
read-only register. That is now a compile error, and so is `mrs` from a write-only one (`oslar_el1`). The
generic `s…` form is not checked, so it remains the way out for anything the table does not know.

**The judge** ([test_sysregs](../bootstrap/tests/test_sysregs.py)) re-disassembles all 65536 words with LLVM on
every run and compares three things: the table itself (same names, encodings, directions); the assembler (every
name in every allowed direction produces the word LLVM decodes to that name, and the forbidden direction is
refused); and the disassembler (all 65536 words print exactly as LLVM prints them). **It was shown to fail:**
the old frozen compiler (g37) fails all three assembler checks -- including accepting `msr midr_el1` -- and the
old disassembler disagreed with LLVM on 2203 words.

**A trap caught:** the first version of the table was a `"""…"""` literal, which stage 0 (Python) does not
support -- so the compiler would have stopped building on a fresh machine, and the gate would not have noticed,
since it starts from a frozen compiler. `test_stage1_disasm`, which builds its tools with stage 0, caught it;
the table is now an ordinary literal with `\n`.

**The gate carries no exclusions now (2026-09-20).** The Linux ‑O1 stage builds every corpus program
twice -- plain and at ‑O1 -- runs both on the box and compares stdout, stderr and exit code. One program,
`31_ffi_writefile`, had been excluded from gate 29 through 37 on the written grounds that it "is refused at
‑O0 and ‑O1 in two different forms, deliberately".

The grounds were wrong. The program imports `kernel32` through `بره`, so Linux's loader refuses it -- and the
loader's message begins with **the image's own path**, and the two images are necessarily `<hash>_0` and
`<hash>_1`. The whole difference was byte 9, and it was in the judge, not the program. Worse, the exclusion
was blanket: a *real* ‑O0/‑O1 difference in that program would have stayed invisible for as long as it stood.

The fix is general rather than another exclusion: each image's own name is rewritten to `IMG` before the
comparison, so what is compared is behaviour. That covers the whole class -- any program that prints its own
path -- instead of one name. The stage now reports `same 199 diff 0` with nothing excluded, where it read
`same 198 diff 1` before. And the judge was re-proved to discriminate: a pair that prints its own path comes
back SAME, while pairs differing in stdout, in exit code, or in stderr each come back DIFF.

**ق-٦ The relocation table (2026-09-18).** `--جدول_التموضع` with `--خام` makes the image carry **the
location of every absolute pointer inside it**, so a kernel can load itself at any address. ق-٤ was half the
story: عين's code is entirely PC-relative and already runs anywhere untouched. What does not move is a
**pointer stored in data** — a `نص` global holds the address of its bytes, and the linker writes that address
at link time. Move the image and the pointer still names the old copy.

The contract lives in the image so a loader needs nothing external: a `ط٣٢` count at byte 8, a `ط٣٢` table
offset at byte 12, then one `ط٣٢` per **64-bit word** that holds an address. Those bytes were free already —
the jump stub is four or five bytes and the first section starts on a page. The table sits at the end, so its
end is the image's end. A loader adds its delta to every word the table names, and that is all.

The locations needed no inventing: the linker already collects them to build `PE`'s `.reloc`. ق-٦ passes them
to the raw image instead of discarding them, which is why both machines arrive together — the same table comes
out on `arm64` and on `x64` from the same linker.

One thing changed on the way: "bytes 8-15 are free" was a **comment**. The existing check only refuses a
section starting inside the jump stub (four or five bytes), so a section starting at byte 8 would have been
silently overwritten. It is a check now: with the flag, a non-empty section below byte 16 stops the link with
a message. No program can reach that state today (sections start on a page), so it was witnessed by raising
the bound to 8192 for one build -- the message appeared and no image was written.

The witness is a kernel that moves ([٠٦_جدول_التموضع.عين](../مترجم/اختبارات/نواة/06_جدول_التموضع.عين)), and
it carries its own oracle in one boot: it copies itself from `0x4008_0000` to `0x4100_0000`, then **scribbles
over the greeting's bytes in the old image**, then reads the greeting through the new copy's still-unfixed
pointer — which prints question marks, because that pointer still aims at what was just scribbled. Only then
does it add the delta and branch, and there the same string prints intact. The good line cannot happen by
accident. On the way it searches the table for the entry that **names the greeting's pointer specifically**,
rather than trusting an offset handed to it: a table missing that word prints «مش في الجدول» instead of
sailing past. Without the flag the count is zero and the kernel says «مفيش جدول» — the other half of the
oracle.

**ق-١٧ Sockets (2026-09-18).** [نظام.شبكة](../مكتبة/نظام/شبكة.عين) is a client TCP socket — `اتصل`,
`اكتب`, `اقرا`, `اقفل` — over IPv4 with a numeric address (no DNS, no server side yet). `socket`/`connect`
from ws2_32 on Windows (with a lazy `WSAStartup` on first connect) and raw syscalls on Linux, where a socket
is a file like any other so reads and writes are the ordinary calls. This is what lets the kernel's judge
talk to QEMU's monitor and ask for a screenshot. **Later (2026-09-23, Awwam ط-١..ط-٤):** a TCP server
(`استمع`/`اقبل`), `اقرا_بمهلة`, UDP (`افتح_udp`, `ابعت_لـ`, `استقبل` with the sender) and `نظام.عشوائي` from the
OS generator, on all three hosts — run on macOS (native and C, golden `هدف/43`); the Windows and Linux
bodies are built on every row but not yet run there.

The judge ([test_stage1_sockets.py](../bootstrap/tests/test_stage1_sockets.py)) opens a Python server on a
random port and runs an عين program against it: the bytes go out, come back, and are compared -- not merely
"the socket opened". Verified on Windows and on Linux under WSL.

**On the way it turned out `ص٦٤.من_نص` had never compiled.** It read `.فاض` and `.قيمة` off `فيض[ت]`, and
`فيض` is a **pair** (`نواة.عين` says so outright: `@جمع_بفيض(…).١` is the way) — so the function was a type
error from the day it was written, and since nothing in the corpus called it the error simply lived there.
Fixed to `.٠`/`.١`, and it now sits on the socket test's path (the program parses its port with it) so it
cannot go quiet again.

**ق-٥ PAC and BTI (2026-09-18).** `--توقيع_الرجوع` makes the prologue sign `x30` with `paciasp` and the
epilogue check it with `autiasp`; `--تعليم_الفروع` puts a `bti c` at every function entry; `--حماية_العتاد`
turns on both. All four instructions are **hints**, so on a CPU without those features they execute as `nop`
— one image runs on any arm64 and the protection engages by itself where the hardware has it.

The judge ([٠٥_توقيع_الرجوع.عين](../مترجم/اختبارات/نواة/05_توقيع_الرجوع.عين)) is a kernel that forges its
own return address (writing the "hacker" function over the saved `x30` — exactly the shape of a ROP gadget)
and boots **three times**: on `-cpu max` with the flag the hacker never runs; without it the hacker prints,
which is what proves the attack works at all; and on `cortex-a72` with the flag the kernel says "no PAC" and
carries on — the same image running on a CPU without pointer authentication.

**Two things learned while building it:** the routine that sets `EnIA` cannot itself be signed — its
prologue signs while PAC is off and its epilogue authenticates while PAC is on, poisoning its own return —
so it is written `@بدون_مقدمة`. And the stack guard's indirect branch now goes through `x16`: `br x16` is
the only form BTI lets land on a `bti c`.

**Enforcing BTI is half the kernel's job:** the compiler emits the landing pads, the kernel marks its pages
`GP` and sets `SCTLR_EL1.BT`. So the test checks the pads in the image rather than their enforcement.

**And a serious bug surfaced on the way -- the kernel is what exposed it.** The word-wise memory routines
that landed in M17 (`__ain_memcpy`/`memset`/`memcmp`) read 8 bytes from a possibly odd address. Under an OS
that is fine; in a kernel with the **MMU still off** every byte of memory is `Device-nGnRnE` and any
unaligned access is a Data Abort (`ESR 0x96000021`). So **every array or struct copy in kernel code was
dying**, silently. The routines now check alignment and fall back to bytes when either side is odd, leaving
the common aligned case untouched. The witness is the first line of that same guard kernel: an unaligned
copy, and if it faults nothing prints at all.

**ق-٤ (link address ≠ load address) needed no change:** `--أساس_الصورة` already *is* the link address, and
arm64 code is entirely PC-relative — the same program linked at `0x40080000` and at `0xFFFF800040080000`
produced **identical bytes** apart from the output filename embedded in the image. A higher-half kernel can
link high and load low; only absolute addresses in data follow the base. The help text claimed the opposite
("the load address") and was corrected.

**The rest, ordered by effort:** ق-٨ stack guard, ق-٩ a boundary-crossing convention, ق-١٤ spawning a process
from the library, ق-٥ PAC/BTI, ق-١٧ sockets, ق-٦ the relocation table -- all done. What is left: ق-٣ our own
debug info, ق-٢ the عويس image format and with it ق-٧ (W^X guaranteed by the format -- a property of the
format itself, so it cannot land before it), ق-١٠ RV64, ق-١١ EL2/VMX, ق-١٢ contracts and proofs. ق-١ (macOS)
waits on hardware on 22 September.
Two new requests on 2026-09-21, both done: ق-١٩ system-register names, and ق-١٨ `شغّل` with a timeout.

### D-11-x64 — The x64 boot path is عين now, with no foreign toolchain

**Done (2026-09-17).** The x64 kernel used to boot from **220 bytes assembled with GNU `as`** and pasted into
the source, and the test patched the multiboot header's addresses into the image after the build. So on arm64
the boot was عين and on x64 it was not — and that gap belonged to the compiler, not the kernel. Added to
[تجميع_س٦٤.عين](../مترجم/تجميع_س٦٤.عين):

* **`.كود٣٢`/`.كود٦٤`** — a 32-bit mode for boot code: narrow registers as memory bases (`[edi]`) with no
  `67` prefix, `push`/`pop` of them, `mov crN, eax`, `retf`, and no `REX` at all. Outside the mode every one
  of those spellings is **refused** exactly as before — a test checks both directions.
* **`(label − label)`** displacements — 32-bit mode has no RIP-relative addressing, so this is how boot code
  reaches its own tables without knowing where it was loaded.
* **`.long label`** = an absolute load-time address (a new `ABS32` relocation in the linker) — a multiboot
  loader reads the header before a single byte executes, so no code can compute it. **The test now checks
  that address instead of writing it.**
* **`.محاذاة ن`** on x64 — pads with `nop` where it stands. x86 instructions vary in length, so padding left
  to the generator shifted every label after it (caught as a `jmp` landing 3 bytes short of its target). The
  guarantee that the block itself is aligned is `@محاذاة(ن)` on the function, which the checker now requires.

The kernel grew with them to cover two things that were arm64-only: **enforced memory protection** (a write
to a read-only 2 MiB page faults with error code 3, the handler reopens it, and `iretq` retries the
instruction) and a **device interrupt** (the PIT through a remapped 8259, with `معدن.افتح_المقاطعات` /
`نام_لحد_مقاطعة` = `sti` / `hlt`). **The first version of the protection demo passed without ever faulting** —
`CR0.WP` was clear, so ring 0 writes ignore the read-only bit. "It didn't crash" is not evidence; the printed
count is what caught it.

### Open

**O-1 — Install a C toolchain? (recommended: yes, Zig — but this is the owner's call, not a done deal.)**

**Closed in practice (2026-09-16):** clang 21 from the Swift toolchain on the laptop is the oracle for the C route and
the corpus, clang 18 on `ainbox` for TSan, Zig only for Linux headers (it crashes building compiler-rt).
`عين ابني` still needs no C compiler.

Nothing in M0–M7 needs one. It becomes genuinely necessary at **M8** (to *test* the C backend's output)
and at **M9** (to bootstrap on a fresh Linux/macOS host). The options:

| Option | Size | What it gives | What it costs |
|---|---|---|---|
| **Zig** (`winget install zig.zig`) — *recommended* | ~80 MB | `zig cc` = clang + lld + **bundled libc headers and sysroots**; cross-compiles to x64, Linux and macOS out of the box with no extra downloads; no MSVC dependency | A new tool to learn the flags of; `zig cc` version drift between releases |
| **LLVM woa64** (`winget install LLVM.LLVM`) | ~400 MB | clang, lld, and the LLVM tooling ecosystem (`llvm-objdump`, `llvm-readobj`) which is genuinely useful for validating our own output | Needs MSVC headers/libs (**absent** — the VS 2022 install has no C++ workload) or a mingw sysroot; 5× the download; cross-compilation needs sysroots fetched separately |
| **VS 2022 C++ workload** (`winget`/VS Installer) | ~5–8 GB | `cl.exe`, the Windows SDK toolchain, the canonical Windows ABI reference | Enormous; Windows-only; no cross-compilation; the least useful of the three for this project |
| **Nothing yet** | 0 | Keeps the "no C compiler anywhere" story pure until M8 | M8 arrives with a new unknown at exactly the wrong moment |

**Recommendation:** install **Zig** at the start of M3, not at M8. Reasons: (a) it is 80 MB and
uninstallable in one command if it disappoints; (b) having `zig cc` available makes the `tests/abi/`
C-harness — which validates AAPCS64 aggregate passing, the thing most likely to be silently wrong in M2 —
possible **six months earlier than M8**, and that harness is worth more than the C backend it eventually
serves; (c) `llvm-objdump`-class validation of our own encoder output is a second independent oracle
alongside `arm64_decoder.py`. It does **not** go on the bootstrap path and does **not** become a build
dependency: `عين ابني` must keep working on a machine with no C compiler, forever, and a test asserts it.

**O-2 — Where does CI run?** *(2026-09-17: the gate is in the repository — `bootstrap/tests/gate/بوابة.py` with every golden suite — and the nightly scheduled task is written in its `README`, waiting for the machine's owner to register it.)* GitHub Actions has Linux x64 and macOS arm64 runners but Windows **arm64**
runners are still limited. Options: a self-hosted runner on this laptop (simple, but the laptop must be
awake), a scheduled local task that pushes results, or cross-verification of the fixpoint on x64 only.
Recommendation: self-hosted runner on this laptop for the nightly fixpoint from M5, GitHub-hosted runners
for everything else from M8. Decide at M5.

**O-3 — Language server protocol scope.** *(2026-09-17: what this recommendation asked for is done without a separate server: the compiler itself emits `--تشخيص_json` and `--عند line:col` (type and definition for locals, parameters, globals and functions), and VS Code extension 0.3 uses them. 2026-09-22: completion too -- `--اللي_ينفع line:col` lists fields and methods after a dot, and everything in scope otherwise.)* A full LSP (completion, rename, references) is a project in
itself. Recommendation: at M6 ship only diagnostics, hover types and go-to-definition, reusing the
compiler's own front end in a `--خدمة` mode rather than writing a second parser. Decide at M6.

**O-4 — Editor RTL.** VS Code has no per-file paragraph direction. Options: (a) live with bidi-correct
runs inside an LTR paragraph, (b) a custom editor webview inside VS Code, (c) contribute the setting
upstream, (d) a standalone editor. Recommendation: (a) through M6, then evaluate (b) with real usage
data. This is Risk R-1 and it deserves a real decision once there is a real user — the owner — who has
written ten thousand lines and can say what actually hurts.

**Open items from the 2026-09-13 plans** (details in the plans): **O-6** RP2350 RISC-V `ENTRY_POINT` required
or default; **O-7** `probe-rs` on RP2350 vs OpenOCD/`picotool`; **O-8** float-literal default on FPU-less
targets; **O-9** default stack placement once a SoftDevice board exists; **O-10** passing `@تجميع` through the
C route; **O-11** Wokwi as a second CI witness; **O-12** `منصة.عين` and the overlay once D-15 reopens; **O-13**
closed (the vector table is generated); **O-14** a `layer-leak` checker warning once external packages exist;
**O-15** `اختار` as a statement — no, until async; **O-16** `_بترتيب` twins with an ordering argument, after the
optimizer folds `شوف` on a constant, with the x64 `xchg` cost measured.

---

## 6. Risks and mitigations

**R-1 — Editor RTL support is the adoption risk, and it is not a compiler problem.** Part 1 §5.7 says so
and it is right. VS Code renders bidi runs correctly but has no per-file RTL paragraph direction, so a
`.عين` file reads as RTL *phrases* inside an LTR *paragraph*: brackets mirror, digits run left-to-right,
the code is legible — but line-leading punctuation lands on the wrong side. *Mitigations:* the design
already removed the worst cases (no `->`, no `=>`, `[ ]` for generics, single-code-point `≤ ≥ ≠`, Latin
symbol names confined to string literals); the formatter emits RLM on Latin-leading lines;
`renderControlCharacters` and `unicodeHighlight` ship on by default. *Accepted residual risk:* until
O-4(b) exists the writing experience is good but not the one the specification imagines — say so in the
README rather than pretending otherwise.

**R-2 — Arabic text handling in the toolchain itself.** Measured, not hypothetical: the console code page
here is already 65001, yet Python's `sys.stdout` defaults to **cp1252** and raises `UnicodeEncodeError` on
the first Arabic character; `py -X utf8` fixes it. Filesystem behaviour is fine. *Mitigations:* the
stage-0 driver reconfigures stdout to UTF-8 on line one, and a test asserts `عين ابني` on an
Arabic-named file prints an Arabic diagnostic correctly both to a terminal and through a pipe. The native
runtime must use `WriteConsoleW` + UTF-16 for console handles and UTF-8 `WriteFile` for pipes (M2) — which
is also why the UTF-8 ↔ UTF-16 codec is the very first thing written in عين-٠.

**R-3 — Arabic normalization pitfalls.** The Part 2 §2.1 fold is the most linguistically opinionated
component and the one most likely to be subtly wrong. Hazards: `ة`/`ه` are folded for *keyword* lookup but
distinct in *identifiers*, so `دالة`/`داله` are one keyword while `فتحة`/`فتحه` are two names — the
implementation must not merge the code paths; presentation-form decomposition (U+FB50–U+FDFF,
U+FE70–U+FEFF) is a table, not an algorithm, and a missing row is a silent mismatch; folding digits inside
identifiers makes `ص٣٢` and `ص32` one name, which is correct and surprising; the *first-seen spelling* must
be preserved or diagnostics show a word the programmer never typed. *Mitigations:* an exhaustive unit test
per table row, an idempotence property test, a warning when two identifiers in a scope differ only by
`ة`/`ه`, and a fuzz corpus of real Egyptian text.

**R-4 — ABI mistakes on Windows arm64.** The classic failure is code that works until it passes a 17-byte
struct, a homogeneous float aggregate or a variadic argument. Microsoft's AAPCS64 differs from the standard
one in exactly the place least likely to be tested (varargs stay in `x` registers), and `x18` holds the
platform TEB — touching it corrupts the thread far from the cause. *Mitigations:* a `tests/abi/` suite from
M2 covering every aggregate size from 1 to 32 bytes, HFAs of 1–4 floats, indirect results and varargs;
from O-1, a C harness calling in both directions; `x18` made unallocatable in the register allocator rather
than merely unused.

**R-5 — Bootstrapping slowness.** Ten instructions per statement, no register allocation, a 14,500-line
stage-1 compiler and whole-program compilation with no incremental builds. A full `مترجم/` build under
stage 0 may take minutes, and the M4 edit-compile-test loop is where momentum lives or dies. *Mitigations:*
measure compile time from the first day of M2 and track it in CI; keep the differential harness able to
test *one phase* without rebuilding everything; accept the cost for exactly one bootstrap (Part 6 §7
budgets for it) and fix it properly in M10 rather than by optimizing the disposable stage 0.

**R-6 — Single-developer bus factor.** One person, one laptop, a multi-year project, and a keyword set that
requires a specific native fluency. There is no clean mitigation. *Partial ones:* `docs/spec/` is complete
enough that a second developer could implement from it without archaeology — keep it that way and treat
spec drift as a bug; every argued decision has its rationale recorded (Part 2's "rationale / rejected"
column, this log) so the reasoning survives the reasoner; the bootstrap chain is reproducible from Python
and source alone with no binary blobs, so nothing is lost if a machine dies; the three-stage fixpoint is a
machine-checkable definition of "working" that needs no author to adjudicate. Push to a remote after every
session — **`bootstrap/` and `docs/` are untracked right now**; see §7 item 1.

**R-7 — Scope creep of the full language.** Traits, closures, iterators, format specifications, named
arguments, a package manager, a language server — each defensible, together a decade. The non-goals list
(Part 1 §3) is the defence: no GC, no borrow checker in year one, no RTTI, no inheritance, no overloading,
no macros, no variadic generics, no specialization, no higher-kinded types. *Mitigations:* nothing outside
Parts 2–4 is implemented before M10, full stop; each of M6's eight items ships and is *used by the
compiler* before the next begins, which makes gold-plating visible immediately as an unused feature;
"would the compiler itself be shorter with this?" is the tiebreaker for every proposed addition.

**R-8 — Optimizer miscompiles corrupting the bootstrap chain (M10).** A self-hosted compiler that
miscompiles itself produces a next generation that miscompiles worse. *Mitigations:* every pass behind a
flag; the `عين٢ == عين٣` fixpoint run with optimization both on and off; a differential fuzzer comparing
`-O0` and `-O2` output on generated programs; the golden `tests/programs/` suite as the oracle, never the
fixpoint alone.

---

## 7. The next 30 days

The repository today: **M0 is complete and tested (159 tests, 7.4 s) but untracked in Git**; `docs/spec/`
is complete (2,245 lines across seven parts); `examples/` and `tests/` are empty directories; M1 has not
started. This list starts exactly there.

**Week 1 — commit, then lex.**

1. `git add bootstrap docs && git commit` — M0 and the whole specification are **untracked right now**;
   this is the highest-value thirty seconds available. Push to a remote (`gh repo create`) the same day.
2. Add `*.عين text eol=lf` to `.gitattributes`; confirm `git diff` renders a `.عين` file as text.
3. `bootstrap/README.md` recording the one command that matters:
   `py -3.14 -m unittest discover -s tests -v`.
4. `bootstrap/عين٠.py` as a stub driver with `sys.stdout.reconfigure(encoding="utf-8")` on line one and an
   `افحص` verb that does nothing yet, plus a test asserting it prints Arabic through a pipe.
5. `ain/lexer.py` normalization first, in isolation: the full Part 2 §2.1 table, one unit test per row, an
   idempotence property test.
6. The token layer: identifiers, all 41 keywords (with the `ة`→`ه` lookup fallback), three digit scripts,
   `،؛؟`/ASCII twins, `≤ ≥ ≠`/digraphs, nested comments, the bidi-control rejection list.

**Week 2 — finish the lexer, start the parser.**

7. String literals `"…"`, `سي"…"`, `'ح'`, `ب'a'`, and the `ISTRING` token carrying literal pieces plus the
   source text of each `{تعبير}`.
8. The `طول ما` merge and the Part 2 §8 newline rules, including the three continuation cases — where a
   hand-written lexer usually gets it wrong.
9. Golden token dumps for all 18 `[عين-٠]` samples, committed as the first contents of `tests/golden/`.
10. `ain/ast.py` node types, then `parser.py` declarations (`دالة نوع ثابت خلي حط طبّق بره هات`) and the
    two-pass structure.

**Week 3 — parser through expressions.**

11. Pratt expression parser against the Part 3 §6 precedence table, with `زي` binding tighter than
    arithmetic and `والا` lowest.
12. The type-or-expression bracket disambiguation (Part 3 §7) — `قايمة[نص]` versus `س[ي]` — with a targeted
    test for each ambiguity Part 3 §8 says was designed out.
13. Statements: `لو/والا`, `طول ما`, `لحد ما`, `لف`, `لكل`, `شوف` with patterns, `بعدين`, `على مسؤوليتي`,
    labeled `اخرج`/`كمّل`.
14. Golden AST dumps for the same 18 samples; a parse-error suite of ≥ 30 programs asserting exact
    diagnostic text.

**Week 4 — first diagnostics, and a decision.**

15. `ain/diagnostics.py`: carets rendered from *logical* offsets, U+2066–U+2069 isolates around quoted
    source, Egyptian message text, tested by byte comparison.
16. The `و`-separation hint (`س وص` → «قصدك `س و ص`؟») and edit-distance suggestions over the **normalized**
    key, so `قائمة` suggests `قايمة`.
17. Begin `checker.py`: the universe scope, module resolution, two-pass declaration collection, `عام`.
18. **Decide O-1** (Zig or not). If yes: `winget install zig.zig`, then a first `tests/abi/` C harness
    passing a 17-byte struct to a hand-assembled arm64 function — a test that pays for itself in M2.
19. **Decide D-4's residual** once ten real diagnostics exist and can be read aloud: `١٢` or `12`?
20. ~~File the Part 6 §5.1 erratum from D-1.~~ Done — the corrected §5.1 is in the specification.

**Definition of done for the 30 days.** `عين٠.py افحص` lexes and parses all 18 `[عين-٠]` samples with
golden token and AST dumps committed; ≥ 30 error programs assert their exact diagnostics; the whole thing
is in Git with a remote; M1 is roughly 40% complete and the checker is under way.

---

## 8. Glossary

Arabic terms used in this roadmap, with Egyptian-pronunciation transliterations.

| Term | Translit. | Meaning here |
|---|---|---|
| عين · عين-٠ | ʿAyn · ʿAyn-ṣifr | the language ("eye" / "spring" / the letter ع) · its bootstrap subset (Part 6) |
| عين٠.py · عين١ · عين٢ · عين٣ | — | the four bootstrap stages |
| مترجم · مكتبة٠ · مكتبة | mutargem · maktaba-ṣifr · maktaba | "translator" (the compiler source) · "library zero" (the frozen عين-٠ standard library) · "library" (the one that grows with the language) |
| ابني · شغّل · اختبر · افحص · نضّف · وثّق | ebni · shaghghal · ekhtebar · efḥaṣ · naḍḍaf · wassaʾ | the CLI verbs: build · run · test · check · format · document |
| حزمة · أدوات · تثبيت | ḥezma · adawāt · tathbīt | "bundle" (`عين.حزمة`) · "tools" (scripts dir) · "fixing in place" (the fixpoint script) |
| دالة · نوع · يا | dāla · nōʿ · ya | "function" · "type/kind" (structs, unions, aliases) · "either" (the variant marker) |
| صفة · طبّق · ده | ṣifa · ṭabbaʾ · da | "quality" (trait) · "apply" (impl block) · "this" (receiver and the `Self` type) |
| خلي · حط · ثابت | khalli · ḥoṭṭ · thābet | immutable binding · mutable binding · "fixed" (constant, and the `const` qualifier) |
| رجّع · بعدين · على مسؤوليتي | raggaʿ · baʿdēn · ʿala masʾoleyti | "give it back" (return) · "later" (defer) · "on my own responsibility" (unsafe) |
| شوف · يبقى | shūf · yebʾa | "look at" (match) · "then it is" (the arm separator) |
| لو · والا · طول ما · لحد ما · لف · لكل | law · walla · ṭūl ma · laḥad ma · leff · le-koll | if · or-else · while · until · loop · for-each |
| اخرج · كمّل | okhrog · kammel | "get out" (break) · "keep going" (continue) |
| فيه · مفيش · تمام · مشكلة | fīh · mafīsh · tamām · moshkela | "there is" / "there is none" (optionals) · "fine" / "problem" (results) |
| بره · هات · عام · زي | barra · hāt · ʿāmm · zayy | "outside" (extern) · "bring it" (import) · "public" · "like" (cast) |
| قايمة · قاموس · نص · مسودة | ʾayma · ʾamūs · naṣṣ · meswedda | list · dictionary · "text" (string slice) · "draft" (string builder) |
| ذاكرة · مخصص · ساحة | zākera · mokhaṣṣaṣ · sāḥa | "memory" · "allocator" · "yard" (arena) |
| نظام · ملفات · اطبع · اكتب | nezām · malaffāt · eṭbaʿ · ektob | "system" · "files" · "print" · "write" |
| وقّف · اتأكد · أكيد | waʾʾaf · etʾakked · akīd | "stop it" (panic) · "make sure" (assert) · "surely" (unwrap) |
| مشكلة_ذاكرة · مشكلة_ملف · ناقصك | — | the two core error types · "you are missing" (the exhaustiveness diagnostic) |
| هدف · وصف_الهدف · فرع هدف | hadaf · waṣf il-hadaf · farʿ hadaf | target · the target descriptor record · an `لو`/`شوف` on a target constant |
| سطح · بديل · @على · @مش_مدعوم | saṭḥ · badīl · ʿala · mish madʿūm | surface module · alternative module · "on" (target selector) · "not supported" (refusal by name) |
| مدعوم · بيوصل من سي · بره النطاق | madʿūm · biyewṣal men sī · barra in-neṭāʾ | the three tiers: supported · reachable through C · out of scope |
| لوحة · أصل · احرق · معدن · عتاد | lōḥa · aṣl · eḥraʾ · maʿdan · ʿetād | board · "origin" (descriptor inheritance) · "burn" (flash) · "metal" · hardware traits |
| ذرّيات · مبعوت · مشترك · مستقل | zarriyyāt · mabʿūt · moshtarak · mostaqill | atomics · Send · Sync · capture-free closure |
| خيوط · طاقم · منبّه · قناة · اختار | khoyūṭ · ṭāʾim · monabbeh · ʾanāh · ekhtār | threads · crew (structured scope) · condition variable · channel · select-by-index |
