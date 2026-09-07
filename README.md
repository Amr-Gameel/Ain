# عين (Ain)

**عين** is a new systems programming language whose keywords and idioms are **Egyptian Arabic**, written right‑to‑left.
It compiles to native machine code (no VM, no garbage collector), aims to replace C++ for new systems work, and is
designed to be self‑hosting: the reference compiler will eventually be written in عين itself.

Targets: arm64 and x64 · Windows first (this project is developed on an arm64 Windows 11 laptop), then Linux and macOS.

## Repository layout

| Path | What |
|---|---|
| `docs/spec/` | Language specification draft (lexical rules, keyword table, EBNF grammar, semantics, samples, bootstrap subset, core library) |
| `docs/roadmap.md` | The multi‑stage plan to a self‑hosted compiler and the tooling around it |
| `bootstrap/` | Stage‑0 compiler, written in Python. Emits native arm64 Windows executables directly (own instruction encoder + PE writer), with a C backend for portability |
| `examples/` | Sample programs in عين |
| `tests/` | Language test programs |

## Status

Early bootstrap. See `docs/roadmap.md` for the current milestone.
