# Golden programs

Whole-compiler tests: complete عين-٠ programs, compiled by the real driver, run,
and compared against expectations that live **inside the source file**.

`bootstrap/tests/test_programs.py` discovers everything in this directory --
including the `adversarial/` sub-directory, whose tests are named
`adversarial_<file stem>` and whose own README explains what belongs there --
and generates one `unittest` case per test. Part 6 §7 requires the same corpus to run
against stage 1 and stage 2 as a differential test, so this format is part of the
deliverable, not a stage-0 convenience: **stage 1 must be able to read it too.**

## Layout

| Shape | Where the entry point is |
|---|---|
| single file | `NN_name.عين` |
| several files | `NN_name/main.عين`, with the rest of the module tree beside it |

`NN` is a two-digit ordinal that keeps the listing in teaching order
(`01_hello`, `02_write_escapes`, …, `30_modules`); a family of related tests may
share one ordinal (`38_trap_index`, `38_trap_div`, …). `name` is Arabic or Latin,
no spaces. A directory test is
compiled with `عين ابني NN_name/main.عين`, so `main.عين` is the root module and
its own directory is the package root — `هات هندسة.أشكال` there resolves to
`NN_name/هندسة/أشكال.عين` (Part 4 §18). Only `main.عين` carries the header; the
other files are ordinary modules.

The `.ain` extension is accepted everywhere `.عين` is (Part 1), but the corpus
uses `.عين` so that the file names themselves exercise the tooling.

## The header

Expectations are `//` comments **before the first declaration**, plus a `//!`
line that says what the test is for:

```
//! المصفوفات بتتنسخ بالقيمة، والشرايح بتشاور
// يطلع: أهلا يا دنيا
// يطلع: 42
// كود: 0

دالة ابدأ() {
    اطبع("أهلا يا دنيا")
    اطبع("{٤٢}")
}
```

| Header | Meaning |
|---|---|
| `//! <وصف>` | what the program tests. **Required.** One or more `//!` lines; the first is the test's name in the report, the rest are notes (an assumption the writer made, a hint about the expected output). It is an ordinary module doc comment (Part 2 §5), so the file stays valid عين-٠ and the description also shows up in `عين وثّق`. |
| `// يطلع: <سطر>` | one expected **stdout** line, in order; repeat for more. Omit entirely to mean "no output". The text after `// يطلع: ` (exactly one space after the colon) is taken verbatim: a trailing space or a real tab is significant, so write the line exactly. |
| `// كود: <ن>` | expected process exit code, default `0`. |
| `// كود: يوقّف` | the program must **trap**: exit code 3 and one `path:line:col: reason` line on stderr (Part 4 §2.1). The `يطلع` lines are what the program printed *before* the trap — output is unbuffered, so nothing is lost. |
| `// خطأ: <code>` | the program must **fail to compile** with this `Diagnostic.code` (`unknown-identifier`, `non-exhaustive-match`, …); repeat for more. Mutually exclusive with `يطلع` / `كود`. |
| `// سبب_الوقفة: <سبب>` | the reason the trap prints, without the `path:line:col: ` prefix -- the path is wherever the checkout happens to be, so only what follows it is pinned. Use it with `// كود: يوقّف`. |
| `// يطلع_خطأ: <سطر>` | one expected **stderr** line. Implied by `// كود: يوقّف`, which is where it is normally used; a `// كود: يوقّف` test with no `يطلع_خطأ` only checks that *some* trap line was printed. |
| `// تخطى: <سبب>` | skip this test, with a reason. |

Codes come from `ain/diagnostics.py` and are ASCII and stable, so a reworded
Arabic message never breaks a test.

Directives are recognized by their exact prefix (`// يطلع: `, `// كود: `,
`// يطلع_خطأ: `, `// سبب_الوقفة: `, `// خطأ: `, `// تخطى: `); any other `//` line in the header
is an ordinary comment and is ignored. Nothing but comments and blank lines may
precede the first declaration, so the header is always the top of the file.

## What the runner does

1. compiles the entry file into a temp directory with the real driver;
2. for a `// خطأ:` test, asserts the compile failed with exactly those codes,
   in source order, and stops;
3. otherwise asserts the compile succeeded, runs the `.exe` with a timeout,
   and compares stdout line by line (CRLF normalized, trailing blank lines
   ignored), stderr against `يطلع_خطأ`, and the exit code — where `يوقّف`
   means 3 plus a well-formed `file:line:col: reason` line.

Output is compared as **bytes decoded as UTF-8**: the runner redirects stdout, so
the library's console path (`GetConsoleMode` → `WriteConsoleW`, Part 6 §4) is not
taken and what the program wrote is what the file said. Expected output uses
Western digits, the default; `:ع` is what switches a value to `٠–٩` (Part 5).

Running the executable needs a Windows arm64 host. Elsewhere the runner still
compiles every program and skips only the execution step, so a broken code
generator is still caught by the PE inspector and the arm64 decoder in `tests/`.

## The corpus

It starts from the snippets of Part 5 marked `[عين-٠]` (with the عين-٠ variant
where a sample says so) and grows to about 200 programs, among them — Part 6 §6
names these explicitly — `علي` used as an identifier, every keyword of Part 2 §9
appearing in source, and the core library's own signatures.
