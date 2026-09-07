# عين — Part 3: Grammar

Notation: `{x}` zero or more, `[x]` optional, `|` alternative, `( )` grouping, terminals in quotes. Tokens are post-normalization (Part 2 §2). `NL` is a statement-terminating newline (Part 2 §8); `SEP = NL | "؛"`; `"،"` also matches `,`; `"؟"` also matches `?`; `"≤" "≥" "≠"` also match `<= >= !=`. `IDENT` excludes keywords; `WHILE` is the merged `طول ما` token. Everything is in logical order.

## 1. Files and declarations

```ebnf
file        = { import SEP } { decl SEP } ;

import      = "هات" path [ "باسم" IDENT ]
            | "هات" "من" path "{" IDENT { "،" IDENT } [ "،" ] "}" ;
path        = IDENT { "." IDENT } ;

decl        = { attr } [ "للكل" ] decl_body ;
attr        = "@" IDENT [ "(" [ attr_arg { "،" attr_arg } ] ")" ] [ NL ] ;
attr_arg    = IDENT | literal ;
decl_body   = fn_decl | type_decl | union_decl | trait_decl | impl_decl
            | const_decl | global_decl | extern_block ;

fn_decl     = [ "على" "مسؤوليتي" ] "دالة" IDENT [ generics ] "(" [ params ] ")" [ ":" type ] fn_body ;
fn_body     = block | "=" expr ;
generics    = "[" gparam { "،" gparam } "]" ;
gparam      = IDENT [ ":" bounds ] ;
bounds      = type { "+" type } ;
params      = param { "،" param } [ "،" ] ;
param       = receiver | [ "حط" ] IDENT ":" type [ "=" expr ] ;
receiver    = "ده" | "&" "ده" | "حط" "ده" ;

type_decl   = "نوع" IDENT [ generics ] ( "=" type | "{" type_body "}" ) ;
type_body   = [ field { ( SEP | "،" ) field } [ SEP | "،" ] ]    (* struct *)
            | "يا" variant { [ SEP ] "يا" variant } [ SEP ] ; (* tagged union *)
field       = [ "للكل" ] IDENT ":" type [ "=" expr ] ;
variant     = IDENT [ "(" vfield { "،" vfield } [ "،" ] ")" ] [ "=" expr ] ;
vfield      = [ IDENT ":" ] type ;
union_decl  = "اتحاد" IDENT "{" { field SEP } "}" ;

trait_decl  = "صفة" IDENT [ generics ] [ ":" bounds ] "{" { trait_member SEP } "}" ;
trait_member= "نوع" IDENT [ ":" bounds ]
            | "دالة" IDENT [ generics ] "(" [ params ] ")" [ ":" type ] [ fn_body ] ;

impl_decl   = "طبّق" [ generics ] ( type "على" type | "على" type ) "{" { impl_member SEP } "}" ;
impl_member = { attr } [ "للكل" ] fn_decl
            | "نوع" IDENT "=" type
            | const_decl ;

const_decl  = "ثابت" IDENT [ ":" type ] "=" expr ;
global_decl = ( "خلي" | "حط" ) IDENT [ ":" type ] "=" expr ;

extern_block= "بره" [ STRING ] "{" { extern_item SEP } "}" ;
extern_item = { attr } "دالة" IDENT "(" [ params ] [ "،" "..." ] ")" [ ":" type ]
            | { attr } "حط" IDENT ":" type ;
```

Notes: a `field` in a struct may not be a payload-less `variant` and vice versa — the first token of `type_body` (`يا` or not) decides which alternative is being parsed. Top-level `خلي`/`حط` initializers must be constant expressions (Part 4 §14). `params` inside `extern_item` may not use `receiver` or default values.

## 2. Types

```ebnf
type        = opt_type [ "والا" opt_type ] ;                  (* ت والا غ = نتيجة[ت، غ] *)
opt_type    = prefix_type { "؟" } ;                            (* ؟ applies to the whole prefix chain *)
prefix_type = "*" [ "ثابت" ] prefix_type                       (* raw pointer *)
            | "&" [ "ثابت" ] prefix_type                       (* reference *)
            | "&" [ "ثابت" ] "أي" core_type                     (* trait object, fat pointer *)
            | "أي" core_type                                   (* opaque static type, return position only *)
            | "[" "]" [ "ثابت" ] prefix_type                   (* slice *)
            | "[" expr "]" prefix_type                         (* array *)
            | core_type ;
core_type   = path [ targs ]                                   (* named / generic instance *)
            | "ده"                                             (* Self *)
            | "(" [ type { "،" type } [ "،" ] ] ")"            (* tuple; "()" = فاضي; "(ت)" = ت *)
            | "دالة" "(" [ type { "،" type } ] ")" [ ":" type ] ; (* function pointer *)
targs       = "[" type { "،" type } "]" ;
```

`*ت؟` is a nullable pointer (`(*ت)؟`), `[]ت؟` an optional slice; a slice of nullable pointers is written `[](*ت؟)`. After `زي` the type parser owns a following `؟`, so `(س زي ت)؟` needs the parentheses to propagate.

## 3. Statements and blocks

```ebnf
block       = "{" { stmt SEP } "}" ;   (* value = value of the last stmt if it is an expression *)
stmt        = const_decl | let_stmt | var_stmt
            | "رجّع" [ expr ]
            | "اخرج" [ LABEL ] [ expr ]           (* LABEL = an IDENT declared as a loop label in scope *)
            | "كمّل" [ LABEL ]
            | "بعدين" [ "لو" "مشكلة" ] ( block | expr )
            | [ IDENT ":" ] loop
            | assign
            | expr ;
let_stmt    = "خلي" bind_pat [ ":" type ] "=" expr ;
var_stmt    = "حط" bind_pat [ ":" type ] [ "=" expr ] ;
bind_pat    = bind | "(" bind { "،" bind } ")" ;
bind        = [ "حط" ] IDENT | "_" ;                             (* حط = mutable binding *)
assign      = ( "_" | expr ) assign_op expr ;
assign_op   = "=" | "+=" | "-=" | "*=" | "/=" | "%=" | "&=" | "|=" | "^=" | "<<=" | ">>=" ;

loop        = WHILE cond block                                 (* طول ما *)
            | "لحد" "ما" expr_nostruct block
            | "لف" block
            | "لكل" for_bind "في" expr_nostruct block ;
for_bind    = [ "&" ] bind [ "،" bind ] | "(" bind { "،" bind } ")" ;
cond        = expr_nostruct
            | "فيه" [ bind_pat "=" ] expr_nostruct ;           (* لو فيه س = ت ؛ لو فيه س *)
```

`expr_nostruct` is `expr` with the struct-literal alternative of `primary` disabled at the top level (Go/Rust rule), so `لو س == نقطة { … }` and `لكل ع في قايمة { … }` are unambiguous; wrap a struct literal in parentheses inside a condition. `لو فيه س` (no `=`) is sugar for `لو فيه س = س`. Only `لف` may `اخرج` with a value; `اخرج LABEL expr` combines both.

## 4. Expressions

Lowest precedence first.

```ebnf
expr        = or_else ;
or_else     = or_expr [ "والا" ( "|" IDENT "|" block | diverge | or_else ) ] ;   (* right-assoc *)
diverge     = "رجّع" [ expr ] | "اخرج" [ LABEL ] [ expr ] | "كمّل" [ LABEL ] ;
or_expr     = and_expr { "أو" and_expr } ;
and_expr    = cmp_expr { "و" cmp_expr } ;
cmp_expr    = range_expr [ ( "==" | "≠" | "<" | ">" | "≤" | "≥" ) range_expr ] ;  (* no chaining *)
range_expr  = bor_expr [ ( ".." | "..=" ) bor_expr ] ;
bor_expr    = bxor_expr { "|" bxor_expr } ;
bxor_expr   = band_expr { "^" band_expr } ;
band_expr   = shift_expr { "&" shift_expr } ;
shift_expr  = add_expr { ( "<<" | ">>" ) add_expr } ;
add_expr    = mul_expr { ( "+" | "-" | "+%" | "-%" | "+|" | "-|" ) mul_expr } ;
mul_expr    = cast_expr { ( "*" | "/" | "%" | "*%" | "*|" ) cast_expr } ;
cast_expr   = unary_expr { "زي" type } ;
unary_expr  = ( "-" | "مش" | "~" | "&" | "*" ) unary_expr | postfix_expr ;
postfix_expr= primary { "(" [ args ] ")"
                      | "[" expr "]"
                      | "[" [ expr ] ".." [ expr ] "]"           (* slicing *)
                      | "." IDENT | "." INT                       (* field, tuple element *)
                      | "؟" } ;                                   (* propagate *)
args        = arg { "،" arg } [ "،" ] ;
arg         = [ IDENT ":" ] expr ;                                (* named argument *)

primary     = literal | ISTRING
            | "مفيش" | "صح" | "غلط"
            | ( path | "ده" ) [ struct_lit ]                      (* struct_lit disabled in expr_nostruct; ده { } builds Self *)
            | "(" expr { "،" expr } [ "،" ] ")"                   (* parenthesized or tuple *)
            | "[" [ expr { "،" expr } [ "،" ] ] "]"               (* array literal *)
            | "[" expr "؛" expr "]"                               (* [value؛ count] *)
            | "فيه" "(" expr ")"
            | "@" IDENT "(" [ args ] ")"                          (* intrinsic *)
            | block | if_expr | match_expr | "لف" block | closure
            | "على" "مسؤوليتي" block ;
struct_lit  = "{" [ field_init { "،" field_init } [ "،" ] ] "}" ;
field_init  = IDENT [ ":" expr ] ;                                (* «س» is shorthand for «س: س» *)
literal     = INT | FLOAT | STRING | CHAR | BYTE ;

if_expr     = "لو" cond block { "والا" "لو" cond block } [ "والا" block ] ;
match_expr  = "شوف" expr_nostruct "{" { arm SEP } "}" ;
arm         = pattern { "|" pattern } [ "لو" expr ] "يبقى" expr ;
closure     = "دالة" "(" [ cparam { "،" cparam } ] ")" [ ":" type ]
              [ "ياخد" "(" IDENT { "،" IDENT } ")" ] fn_body ;
cparam      = IDENT [ ":" type ] ;
```

A struct literal with exactly one field initializes an `اتحاد`. Inside an `if_expr` the keyword `والا` always binds as `else` (the if-parser consumes it greedily); it is the or-else operator only after a complete non-`لو` expression. `والا` followed by `|` is the catch-with-binding form; the bars appear nowhere else in expression syntax. `والا رجّع …` / `والا اخرج …` / `والا كمّل` are sugar for `والا { رجّع … }` etc.

## 5. Patterns

```ebnf
pattern     = "_" | "مفيش"
            | [ "-" ] literal [ ( ".." | "..=" ) [ "-" ] literal ]    (* literal, range *)
            | "فيه" "(" pattern ")"
            | "حط" IDENT                                              (* mutable binding *)
            | path [ "(" [ pfield { "،" pfield } [ "،" ] ] ")" ]    (* variant, or binding *)
            | "(" pattern { "،" pattern } ")" ;                       (* tuple *)
pfield      = [ IDENT ":" ] pattern ;
```

A bare `IDENT` pattern is a payload-less variant of the scrutinee's type if one with that name exists, otherwise a fresh binding; a binding that makes later arms unreachable is a warning. `تمام(س)`, `مشكلة(غ)` are ordinary variant patterns of the prelude type `نتيجة`. In عين-٠ the sub-patterns of a variant are restricted to `_`, a binding or a literal (one level deep).

## 6. Operator precedence (highest first)

| Level | Operators | Associativity | Notes |
|---|---|---|---|
| 1 | `ف(…)` `س[…]` `س[..]` `س.حقل` `س.٠` `س؟` | left | postfix; `.` auto-dereferences pointers and references |
| 2 | `-` `مش` `~` `&` `*` (prefix) | right | address-of, dereference |
| 3 | `زي` | left | cast binds tighter than arithmetic: `س زي ص٦٤ * ٢` |
| 4 | `*` `/` `%` `*%` `*\|` | left | |
| 5 | `+` `-` `+%` `-%` `+\|` `-\|` | left | |
| 6 | `<<` `>>` | left | shift count must be unsigned; out-of-range traps |
| 7 | `&` | left | bitwise and (binds tighter than `==`, fixing C) |
| 8 | `^` | left | |
| 9 | `\|` | left | |
| 10 | `..` `..=` | none | ranges |
| 11 | `==` `≠` `<` `>` `≤` `≥` | none | `أ < ب < ج` is a compile error |
| 12 | `و` | left | short-circuit |
| 13 | `أو` | left | short-circuit |
| 14 | `والا` | right | or-else / catch; lowest so `ف() والا \|غ\| { }` covers the whole call |
| — | `=` `+=` … | — | statements only; assignment is not an expression |

Mixing bitwise and comparison operators without parentheses is a warning. There is no comma operator, no ternary (use `لو … { } والا { }` as an expression), no `++`/`--`.

## 7. How to parse it

The grammar is LL(2) with three documented context flags; a hand-written recursive-descent parser with a Pratt loop for §4 is the intended implementation (the stage-0 parser is about 1200 lines of Python).

1. **Declarations before bodies (two passes).** Pass 1 parses every file's declaration headers and collects names (skipping bodies by brace matching); pass 2 parses bodies. Functions and types may therefore be declared in any order, and cycles between types and functions are legal.
2. **`نوع` bodies.** After `نوع IDENT [generics]`: `=` → alias; `{` followed by `يا` → tagged union; `{` otherwise → struct; `NL` (inside a `صفة` only) → associated type.
3. **`IDENT [ … ]`: index or generic instantiation?** The parser always produces an index node whose bracket contents are parsed by a *type-or-expression* routine: an argument that starts with `[`, `&`, `دالة` or `ده`, or that is a parenthesized comma list, is parsed as a type; `*س`, `س؟`, `س[…]` and plain paths are parsed as expressions that the checker can reinterpret as types (`*ت` pointer, `ت؟` optional, `قايمة[ت]` instance); literals are expressions. Name resolution then decides: if the base names a generic type or function, the node is a generic instantiation (`قايمة[نص].جديدة(مخ)`, `أكبر[ص٦٤](أ، ب)`); otherwise it is an index. A local variable shadowing a generic name makes `اسم[…]` an index. This is Go's approach and it removes the `<`/`>` ambiguity entirely.
4. **`والا`.** While an `if_expr` is being built, `والا` is `else`. Elsewhere it is the binary or-else operator at level 14; if the next token is `|` the parser reads `|IDENT|` and a block.
5. **Struct literals in conditions.** `cond` and the scrutinee of `شوف` are parsed with the `nostruct` flag, which disables `path struct_lit` at the top level of `primary` (it is re-enabled inside parentheses and brackets).
6. **`اخرج`.** The parser keeps a stack of loop labels; after `اخرج`, an `IDENT` that is a label in scope is the label, and anything else starts the value expression.
7. **Newlines.** The lexer implements Part 2 §8 and hands the parser a `NL` token only where a statement may end; the parser never has to look at whitespace.
8. **Attributes** are collected before a declaration and attached to it; the same `@اسم(…)` syntax inside an expression is an intrinsic call (§4 `primary`).
9. **Interpolated strings** arrive from the lexer as an `ISTRING` token containing literal pieces and expression source spans; the parser recursively parses each span with the expression grammar.
10. **Receivers.** Inside a `طبّق` block, a first parameter of `ده`, `&ده` or `حط ده` marks a method; the checker rewrites `س.م(أ)` to `النوع.م(س، أ)` with automatic `&` when the receiver is `&ده`.

## 8. Ambiguities that were designed out

| Potential ambiguity | Why it cannot arise |
|---|---|
| `أ < ب > (ج)` — generic call or two comparisons | generics use `[ ]`; `<`/`>` are only comparisons |
| `->` / `=>` rendering | no arrow tokens exist |
| `!` as not / unwrap / error union | `!` appears only inside `!=`; not is `مش`, unwrap is `أكيد(س)`, results are `ت والا غ` |
| `طول` as while vs `.طول` field | the lexer merges only `طول` + `ما` |
| `س والا { }` after an `لو` block | inside an if-expression `والا` is always else; use parentheses to coalesce an if-expression |
| `*م` at line start after an expression | a line ending in a non-operator token terminates the statement, so a leading `*`/`-`/`&` is always prefix |
| `فيه(س)` constructor vs `لو فيه س =` binding | `فيه` followed by `(` is the constructor/pattern; followed by an identifier it is the binding form |
| `ده { … }` — Self struct literal vs `ده` then a block | in expression position `path/ده` followed by `{` is a struct literal unless `nostruct` is active |
| `يا` as a variant marker vs identifier | `يا` is reserved |
| named argument `ف(اسم: ٣)` vs a type annotation | `IDENT ":"` inside an argument list is always a named argument; types never appear there |
