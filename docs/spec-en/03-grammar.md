# عين — Part 3: Grammar

Notation: `{x}` zero or more, `[x]` optional, `|` alternative, `( )` grouping, terminals in quotes. Tokens are post-normalization (Part 2 §2). `NL` is a statement-terminating newline (Part 2 §8); `SEP` is one or more of `NL` / `"؛"` in a row; `"،"` also matches `,`; `"؟"` also matches `?`; `"≤" "≥" "≠"` also match `<= >= !=`. `IDENT` excludes keywords; `WHILE` is the merged `طول ما` token and `UNSAFE` the merged `على مسؤوليتي` token; `"على"` in the `طبّق` header is the contextual keyword (Part 2 §2.2). Every bracketed list lets its last item go unterminated (`[ x { SEP x } [ SEP ] ]`), which is why the lexer suppresses the `NL` before a closing bracket. Everything is in logical order.

## 1. Files and declarations

```ebnf
file        = [ SEP ] { import SEP } [ decl { SEP decl } [ SEP ] ] ;

import      = { attr } "هات" path [ "باسم" IDENT ]    (* attr: «@على(…)» only, in a surface module *)
            | "هات" "من" path "{" IDENT { "،" IDENT } [ "،" ] "}" ;
path        = IDENT { "." IDENT } ;

decl        = { attr } [ vis ] decl_body ;
vis         = "عام" [ "(" "قراءة" ")" ] ;        (* عام(قراءة): readable everywhere, writable only in this module — fields and حط globals *)
attr        = "@" IDENT [ "(" [ attr_arg { "،" attr_arg } ] ")" ] [ NL ] ;
attr_arg    = IDENT | "_" | literal ;             (* a STRING, never an ISTRING; "_" only in «@على» *)
decl_body   = fn_decl | type_decl | union_decl | trait_decl | impl_decl
            | const_decl | global_decl | extern_block ;

fn_decl     = [ UNSAFE ] "دالة" IDENT [ generics ] "(" [ params ] ")" [ ":" type ] fn_body ;
                                                  (* no fn_body: a surface element (part 4 §23.4), «@مدمج», or «بره» *)
fn_body     = block | "=" expr ;
generics    = "[" gparam { "،" gparam } "]" ;
gparam      = IDENT [ ":" bounds ] ;
bounds      = type { "+" type } ;
params      = param { "،" param } [ "،" ] ;
param       = receiver | [ "حط" ] IDENT ":" type [ "=" expr ] ;
receiver    = "ده" | "&" "ده" | "&" "ثابت" "ده" | "حط" "ده" ;

type_decl   = "نوع" IDENT [ generics ] ( "=" type | "{" type_body "}" ) ;
type_body   = [ field { ( SEP | "،" ) field } [ SEP | "،" ] ]    (* struct *)
            | "يا" variant { [ SEP ] "يا" variant } [ SEP ] ; (* tagged union *)
field       = { attr } [ vis ] IDENT ":" type [ "=" expr ] ;
variant     = IDENT [ "(" vfield { "،" vfield } [ "،" ] ")" ] [ "=" expr ] ;
vfield      = [ IDENT ":" ] type ;
union_decl  = "اتحاد" IDENT "{" [ field { SEP field } [ SEP ] ] "}" ;

trait_decl  = "صفة" IDENT [ generics ] [ ":" bounds ] "{" [ trait_member { SEP trait_member } [ SEP ] ] "}" ;
trait_member= "نوع" IDENT [ ":" bounds ]
            | "دالة" IDENT [ generics ] "(" [ params ] ")" [ ":" type ] [ fn_body ] ;

impl_decl   = [ "على" "مسؤوليتي" ] "طبّق" [ generics ] ( type "على" type | "على" type ) "{" [ impl_member { SEP impl_member } [ SEP ] ] "}" ;
impl_member = { attr } [ vis ] fn_decl
            | "نوع" IDENT "=" type
            | const_decl ;

const_decl  = "ثابت" IDENT [ ":" type ] "=" expr
            | "ثابت" IDENT ":" type ;             (* top level only: «@مدمج» in the library, or a public surface element *)
global_decl = ( "خلي" | "حط" ) IDENT [ ":" type ] "=" expr ;

extern_block= "بره" [ STRING ] "{" [ extern_item { SEP extern_item } [ SEP ] ] "}" ;
extern_item = { attr } "دالة" IDENT "(" [ param { "،" param } [ "،" [ "..." ] ] ] ")" [ ":" type ]
            | { attr } "حط" IDENT ":" type ;
```

Notes: a `field` in a struct may not be a payload-less `variant` and vice versa — the first token of `type_body` (`يا` or not) decides which alternative is being parsed. Top-level `خلي`/`حط` initializers must be constant expressions (Part 4 §14); their `: type` may be omitted, in which case the type is the initializer's own type exactly as for a local `خلي` (Part 4 §1.4 *Decision*). `params` inside `extern_item` may not use `receiver` or default values; `(fmt: *ثابت بايت، ...)` is the varargs form. `عام(قراءة)` is accepted on fields and on `حط` globals; elsewhere it is an error. `vfield` and `param` names are checked against the keyword table like every identifier (`من`, `لحد`, `في` cannot be parameter names).

*Decision (stage 0):* **variants are separated by a line, fields by a line or a comma.** The grammar above already says so (`field { ( SEP | "،" ) field }` versus `variant { [ SEP ] "يا" variant }`), but the difference deserves an explicit sentence because it is the first thing anyone writing a one-line union hits: `نوع ش { أ: ص٦٤، ب: ص٦٤ }` is correct, and `نوع ش { يا أ، يا ب }` is **not** — a one-line union is written `نوع ش { يا أ يا ب }`, with no commas at all.

*Decision (stage 1):* **`trait_member` has no `vis`**, exactly as the production says: `عام دالة قارن(…)` inside a `صفة` is a syntax error. A trait function takes **the visibility of the trait itself** — a public trait's functions are public (Part 4 §7.1).

## 2. Types

```ebnf
type        = opt_type [ "والا" opt_type ] ;                  (* ت والا غ = نتيجة[ت، غ] *)
type_nr     = opt_type ;                                       (* "no result": type with every والا disabled — see below *)
opt_type    = prefix_type { "؟" } ;                            (* ؟ applies to the whole prefix chain *)
prefix_type = "*" [ "ثابت" ] prefix_type                       (* raw pointer *)
            | "&" [ "ثابت" ] prefix_type                       (* reference *)
            | "&" [ "ثابت" ] "أي" core_type                     (* trait object, fat pointer *)
            | "أي" core_type                                   (* opaque type: return position, or parameter sugar (Part 4 §7) *)
            | "[" "]" [ "ثابت" ] prefix_type                   (* slice *)
            | "[" expr "]" prefix_type                         (* array *)
            | core_type ;
core_type   = path [ targs ]                                   (* named / generic instance *)
            | "ده"                                             (* Self *)
            | "(" [ type { "،" type } [ "،" ] ] ")"            (* tuple; "()" = فاضي; "(ت)" = ت; "(ت والا غ)" = a parenthesized result type *)
            | [ attr ] "دالة" "(" [ type { "،" type } ] ")" [ ":" type ] ; (* function pointer; the attr is a calling convention: @نداء(سي) دالة(ص٣٢): ص٣٢ *)
targs       = "[" type_nr { "،" type_nr } "]" ;
```

`*ت؟` is a nullable pointer (`(*ت)؟`), `[]ت؟` an optional slice; a slice of nullable pointers is written `[](*ت؟)`. `(ت،)` is not a type: there are no one-element tuples.

**`type_nr` — where `والا` is not a type operator.** After `زي` and inside generic arguments the type parser runs with `والا` disabled at every level, including a function pointer's return type. So `ف() زي ص٦٤ والا ٠` is a cast followed by the or-else operator, `س زي ت والا غ` is a cast to `ت` with the default `غ`, and `ق[س والا ٠]` is an index with a default. A result type in those positions is written in parentheses or by name: `س زي (ت والا غ)`, `قايمة[(ت والا غ)]`, `قايمة[نتيجة[ت، غ]]`. After `زي` the type parser also owns a following `؟`, so `(س زي ت)؟` needs the parentheses to propagate.

**And the other direction, which the paragraph above does not state:** in ordinary context (where `والا` *is* live), **a function pointer's return type takes `والا` greedily**. So `دالة(س: ص٦٤): فاضي والا نص` is a **function pointer returning a result**, not a result whose ok type is a function pointer. For the latter write `(دالة(س: ص٦٤): فاضي) والا نص`. One example here saves a full debugging cycle for anyone writing a signature with a result-returning function pointer in it.

## 3. Statements and blocks

```ebnf
block       = "{" [ stmt { SEP stmt } [ SEP ] ] "}" ;   (* value = value of the last stmt if it is an expression *)
stmt        = const_decl | let_stmt | var_stmt
            | "رجّع" [ expr ]
            | "اخرج" [ LABEL ] [ expr ]           (* LABEL = an IDENT declared as a loop label in scope *)
            | "كمّل" [ LABEL ]
            | "بعدين" "لو" "مشكلة" ( block | expr ) (* errdefer *)
            | "بعدين" ( block | expr )            (* defer; the expr may not start with لو — write بعدين { لو … } *)
            | [ IDENT ":" ] loop
            | assign
            | expr ;
let_stmt    = [ attr ] "خلي" bind_pat [ ":" type ] "=" expr ;      (* attr on the same line: @محاذاة(٤٠٩٦) حط … *)
var_stmt    = [ attr ] "حط" bind_pat [ ":" type ] [ "=" expr ] ;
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
            | "فيه" ( bind "=" expr_nostruct | IDENT ) ;      (* لو فيه س = ت ؛ لو فيه س *)
```

`expr_nostruct` is `expr` with the struct-literal alternative of `primary` disabled at the top level (Go/Rust rule), so `لو س == نقطة { … }` and `لكل ع في قايمة { … }` are unambiguous; wrap a struct literal in parentheses inside a condition. `لو فيه س` (no `=`) is sugar for `لو فيه س = س` and takes exactly one identifier; `لو فيه(س)` is the constructor `فيه(س)` used as a (non-boolean, hence rejected) condition, never a binding, and a tuple is destructured after binding (`لو فيه ز = ف() { خلي (أ، ب) = ز }`). After `بعدين`, `لو` always starts the errdefer form and must be followed by `مشكلة`; the token sequence is recognized regardless of what `مشكلة` names in scope, so a local `خلي مشكلة = …` does not change its meaning, and a deferred conditional is written `بعدين { لو … }`. Only `لف` may `اخرج` with a value; `اخرج LABEL expr` combines both. A statement-level attribute (`@محاذاة(ن)` on a local; `@بدون_فحص` on a block) is written on the same line as the `خلي`/`حط` it decorates, or as the attributed block `@بدون_فحص { … }` (§4); the parser reads `@اسم(…)` as an intrinsic call and re-labels it an attribute when `خلي`/`حط` follows on the same line.

*Decision (stage 0):* **a block's value is the value of its last statement, even when you are throwing that value away.** The comment in the production (`value = value of the last stmt if it is an expression`) covers **a call that returns a value you are not using**, and that is what surprises people. There is a real difference between two positions:

- **In a function body** a final statement whose call returns a value is **accepted**, and the value is discarded: `دالة انقل(ك: &مجمّع) { ك.اطلّع_كلمات(…) }` compiles even though `اطلّع_كلمات` returns `مقاس`.
- **In the body of a `لو` with no `والا`** — whose value must be `فاضي` — the same line is **rejected**: `لو ش { ك.اطلّع(…) }` gives «مستني `فاضي` ولقيت `مقاس`», and the message points at the whole `لو`, not at the call, so the cause is not obvious at a glance.

The fix is the existing discard form: `_ = ك.اطلّع(…)` (Part 4 §4). Anyone writing code that emits code meets this difference on day one, so it is written down here.

## 4. Expressions

Lowest precedence first.

```ebnf
expr        = or_else ;
or_else     = or_expr [ "والا" ( "|" IDENT "|" block | diverge | or_else ) ] ;   (* right-assoc *)
diverge     = "رجّع" [ expr ] | "اخرج" [ LABEL ] [ expr ] | "كمّل" [ LABEL ] ;
or_expr     = and_expr { "أو" and_expr } ;
and_expr    = not_expr { "و" not_expr } ;
not_expr    = "مش" not_expr | cmp_expr ;                          (* مش س == ص  =  مش (س == ص) *)
cmp_expr    = range_expr [ ( "==" | "≠" | "<" | ">" | "≤" | "≥" ) range_expr ] ;  (* no chaining *)
range_expr  = bor_expr [ ".." [ bor_expr ] | "..=" bor_expr ]     (* أ..ب  أ..  أ..=ب *)
            | ".." [ bor_expr ]                                   (* ..  ..ب *)
            | "..=" bor_expr ;
bor_expr    = bxor_expr { "|" bxor_expr } ;
bxor_expr   = band_expr { "^" band_expr } ;
band_expr   = shift_expr { "&" shift_expr } ;
shift_expr  = add_expr { ( "<<" | ">>" ) add_expr } ;
add_expr    = mul_expr { ( "+" | "-" | "+%" | "-%" | "+|" | "-|" ) mul_expr } ;
mul_expr    = cast_expr { ( "*" | "/" | "%" | "*%" | "*|" ) cast_expr } ;
cast_expr   = unary_expr { "زي" type_nr } ;
unary_expr  = ( "-" | "~" | "&" | "*" ) unary_expr | postfix_expr ;
postfix_expr= primary { "(" [ args ] ")"
                      | "[" bracket_list "]"                    (* index, slice, or generic instantiation — §7.3 *)
                      | "." IDENT | "." INT                       (* field, tuple element; the INT is never a FLOAT *)
                      | "؟" } ;                                   (* propagate *)
bracket_list= type_or_expr { "،" type_or_expr } ;
type_or_expr= type_nr | expr ;                                    (* which one: decided token-by-token, §7.3 *)
args        = arg { "،" arg } [ "،" ] ;
arg         = [ IDENT ":" ] expr ;                                (* named argument *)

primary     = literal | ISTRING | CSTRING | BSTRING
            | "مفيش" | "صح" | "غلط"
            | ( path [ "[" bracket_list "]" ] | "ده" ) [ struct_lit ]   (* struct_lit disabled in expr_nostruct; ده { } builds Self *)
            | "(" ")"                                             (* the unit value *)
            | "(" expr ")"                                        (* parenthesized; no one-element tuples *)
            | "(" expr "،" expr { "،" expr } [ "،" ] ")"          (* tuple *)
            | "[" [ expr { "،" expr } [ "،" ] ] "]"               (* array literal *)
            | "[" expr "؛" expr "]"                               (* [value؛ count] *)
            | "فيه" "(" expr ")"
            | "@" IDENT "(" [ iargs ] ")"                         (* intrinsic call: @حجم([٣][٣]ص٣٢), @فسّر(ت، س) *)
            | "@" IDENT [ block ]                                 (* bare intrinsic value (@مش_مهيأ); attributed block (@بدون_فحص { … }) *)
            | block | if_expr | match_expr | "لف" block | closure
            | UNSAFE block ;
iargs       = type_or_expr { "،" type_or_expr } [ "،" ] ;         (* which positions are types: Part 2 §9.5 *)
struct_lit  = "{" [ field_init { "،" field_init } [ "،" ] ] "}" ;
field_init  = IDENT [ ":" expr ] ;                                (* «س» is shorthand for «س: س» *)
literal     = INT | FLOAT | STRING | CHAR | BYTE ;

if_expr     = "لو" cond block { "والا" "لو" cond block } [ "والا" block ] ;
match_expr  = "شوف" expr_nostruct "{" [ arm { SEP arm } [ SEP ] ] "}" ;
arm         = pattern { "|" pattern } [ "لو" expr ] "يبقى" ( expr | diverge ) ;
closure     = "دالة" "(" [ cparam { "،" cparam } ] ")" [ ":" type ]
              [ "ياخد" "(" IDENT { "،" IDENT } ")" ] fn_body ;
cparam      = IDENT [ ":" type ] ;
```

The bracket group written directly after a `path` in `primary` is the same node as the postfix `"[" bracket_list "]"`; it is listed in `primary` so that a struct literal may follow a generic instantiation (`زوج[ب، أ] { الأول: … }`, `عقدة[ت] { قيمة: ق، بعده: … }`). Outside a `nostruct` context a `{` on the same line after `path[…]` is therefore a struct literal; conditions, scrutinees and `لكل` headers are `nostruct`, so `لكل ح في حاجات[١..] { … }` is a loop, and a block that must follow an index on the same line is separated by `؛`. A struct literal with exactly one field initializes an `اتحاد`. Inside an `if_expr` the keyword `والا` always binds as `else` (the if-parser consumes it greedily); it is the or-else operator only after a complete non-`لو` expression. `والا` followed by `|` is the catch-with-binding form; the bars appear nowhere else in expression syntax. `والا رجّع …` / `والا اخرج …` / `والا كمّل` are sugar for `والا { رجّع … }` etc., and the same `diverge` forms may stand as a whole match arm (`مفيش يبقى رجّع مشكلة(…)`). A range is a first-class value only in index position (slicing) and after `لكل … في`; elsewhere it is the prelude type `مدى[ت]` (stage 1). The attributed-block form accepts exactly `@بدون_فحص`.

## 5. Patterns

```ebnf
pattern     = "_" | "مفيش" | "صح" | "غلط"
            | [ "-" ] pat_lit [ ( ".." | "..=" ) [ "-" ] pat_lit ]   (* literal, range *)
            | "فيه" "(" pattern ")"
            | "حط" IDENT                                              (* mutable binding *)
            | path [ "(" [ pfield { "،" pfield } [ "،" ] ] ")" ]    (* variant, or binding *)
            | "(" pattern { "،" pattern } ")" ;                       (* tuple *)
pat_lit     = INT | STRING | CHAR | BYTE ;                            (* no FLOAT: float equality is not a pattern, use a guard *)
pfield      = [ IDENT ":" ] pattern ;
```

A bare `IDENT` pattern is a payload-less variant of the scrutinee's type if one with that name exists, otherwise a fresh binding; a binding that makes later arms unreachable is a warning. `تمام(س)`, `مشكلة(غ)` are ordinary variant patterns of the prelude type `نتيجة`. `صح`/`غلط` patterns on a `منطقي` scrutinee are checked for exhaustiveness like any two-variant union. In عين-٠ the sub-patterns of a variant are restricted to `_`, a binding or a literal (one level deep).

## 6. Operator precedence (highest first)

| Level | Operators | Associativity | Notes |
|---|---|---|---|
| 1 | `ف(…)` `س[…]` `س.حقل` `س.٠` `س؟` | left | postfix; `.` auto-dereferences pointers and references |
| 2 | `-` `~` `&` `*` (prefix) | right | negation (traps on `MIN`), bitwise not, address-of, dereference |
| 3 | `زي` | left | cast binds tighter than arithmetic: `س زي ص٦٤ * ٢` |
| 4 | `*` `/` `%` `*%` `*\|` | left | |
| 5 | `+` `-` `+%` `-%` `+\|` `-\|` | left | |
| 6 | `<<` `>>` | left | result type = the left operand's; the count is any unsigned type or a literal; a count ≥ the width traps |
| 7 | `&` | left | bitwise and (binds tighter than `==`, fixing C: `حالة & ١ == ٠` means `(حالة & ١) == ٠`) |
| 8 | `^` | left | |
| 9 | `\|` | left | |
| 10 | `..` `..=` | none | ranges |
| 11 | `==` `≠` `<` `>` `≤` `≥` | none | `أ < ب < ج` is a compile error |
| 12 | `مش` (prefix) | right | logical not, below the comparisons as in speech: `مش س == ص` is `مش (س == ص)`; `مش` needs a `منطقي` operand |
| 13 | `و` | left | short-circuit |
| 14 | `أو` | left | short-circuit |
| 15 | `والا` | right | or-else / catch; lowest so `ف() والا \|غ\| { }` covers the whole call |
| — | `=` `+=` … | — | statements only; assignment is not an expression |

There is no comma operator, no ternary (use `لو … { } والا { }` as an expression), no `++`/`--`.

## 7. How to parse it

The grammar is LL(2) with three documented context flags; a hand-written recursive-descent parser with a Pratt loop for §4 is the intended implementation (the stage-0 parser is about 1200 lines of Python).

1. **Declarations before bodies (two passes).** Pass 1 parses every file's declaration headers and collects names, skipping bodies by counting `{`/`}` *tokens* delivered by the lexer (string, character and byte literals, `ISTRING` pieces and comments are already single tokens, so braces inside them never count); pass 2 parses bodies. Functions and types may therefore be declared in any order, and cycles between types and functions are legal.
2. **`نوع` bodies.** After `نوع IDENT [generics]`: `=` → alias; `{` followed by `يا` → tagged union; `{` otherwise → struct; `NL` (inside a `صفة` only) → associated type.
3. **Brackets after an expression: index, slice or generic instantiation?** Every `[ … ]` that follows a path or a postfix expression, and every intrinsic argument, goes through one *type-or-expression* routine. For each comma-separated item the first token decides how it is parsed: `[`, `&`, `دالة`, `أي`, or `*` followed by `ثابت` → a `type_nr`; `ده` followed by `]` or `،` → the type `ده`; anything else → an `expr` (with `والا` allowed only inside parentheses). A bracket group with **two or more items** is always a generic instantiation (`قاموس[نص، نص].جديد(مخ)`); a group with one item is an instantiation if the base names a generic type or function and an index otherwise, and a local variable shadowing a generic name makes it an index. When the checker needs a type from an item that was parsed as an expression it reinterprets the node with this table, and rejects anything else with «متوقع نوع هنا»:

   | Expression node | As a type |
   |---|---|
   | `path` | named type or type parameter |
   | `path[…]` (bracket node) | generic instance, items reinterpreted recursively |
   | `*e` (dereference) | `*ت` |
   | `e؟` (propagate) | `ت؟` |
   | `(e)` | `ت` |
   | `()` / `(a، b، …)` | `فاضي` / tuple type |
   | `a والا b` (only inside parentheses) | `نتيجة[أ، ب]` |

   Consequently an *index expression* that begins with `[`, `&` or `دالة`, or that uses `والا` at the top level, must be parenthesized: `ق[([١، ٢][٠])]`, `ق[(س والا ٠)]`. Slicing is not a separate production: an index whose single item is a range (`س[١..٤]`, `س[..]`, `س[٢..]`, `س[..=٣]`) is the slice operation on arrays, slices and `نص`, and a `فهرسة` call with a range key on user types. This is Go's approach and it removes the `<`/`>` ambiguity entirely.

   *Decision (stage 0):* **an item that looks like a type but starts with an identifier comes out as an expression node.** `قايمة[نص]` yields `Index(قايمة, Ident(نص))` — **not** `Index(قايمة, NamedType(نص))` — because `نص` starts with an identifier, which is not in the set above, and it is the checker that re-interprets it as a type through the table. This is deliberate, but anyone writing a checker needs to know that the node handed to them is an **expression** node even when every character of it spells a type name.

   *Decision (stage 0), and it changes the **meaning** of the type, not just how it is parsed:* **`*` without `ثابت` is not in the type-first set.** So in a type-or-expression position `*ت؟` goes down the **expression** path: `Unary(*)` over `Propagate`, which re-interprets as `*(ت؟)` — a **pointer to an optional**. In a pure type position, `*ت؟` is `(*ت)؟` (§2) — a **nullable pointer**. The two types are different and their canonical keys are identical (Part 4 §8), so `قايمة[*ص٦٤؟]` rejects `مفيش` while `حط س: *ص٦٤؟ = مفيش` accepts it. **Write the parentheses in those positions**: `قايمة[(*ص٦٤)؟]`. This rule is inconsistent with §2 and ought to be fixed; until then it is written here so nobody is caught silently. (`&`, `[]` and `[ن]` are in the set and do not have this problem.)
4. **`والا`.** While an `if_expr` is being built, `والا` is `else`. Elsewhere it is the binary or-else operator at level 15; if the next token is `|` the parser reads `|IDENT|` and a block. After `زي` and inside brackets the type parser never consumes `والا` (§2).
5. **Struct literals in conditions.** `cond` and the scrutinee of `شوف` are parsed with the `nostruct` flag, which disables `path struct_lit` at the top level of `primary` (it is re-enabled inside parentheses and brackets).
6. **`اخرج`.** The parser keeps a stack of loop labels; after `اخرج`, an `IDENT` that is a label in scope is the label, and anything else starts the value expression.
7. **Newlines.** The lexer implements Part 2 §8 with a bracket *stack* and hands the parser a `NL` token only where a statement may end: inside `(`/`[` newlines vanish, and a `{` opened inside them restores statement mode until its `}`; the parser never has to look at whitespace.
8. **Attributes** are collected before a declaration or field and attached to it; the same `@اسم(…)` syntax inside an expression is an intrinsic call (§4 `primary`), `@اسم` followed by `{` is an attributed block, and `@اسم(…)` followed on the same line by `خلي`/`حط` is a statement attribute (§3).
9. **Interpolated strings** arrive from the lexer as an `ISTRING` token containing literal pieces and expression source spans; the parser recursively parses each span with the expression grammar.
10. **Receivers, methods and function-pointer fields.** Inside a `طبّق` block, a first parameter of `ده`, `&ده` or `حط ده` marks a method; the checker rewrites `س.م(أ)` to `النوع.م(س، أ)` with automatic `&` when the receiver is `&ده`. On `س.ف(…)`, a field named `ف` of function-pointer type wins over a method of the same name (this is how the عين-٠ `مخصص` struct calls `ده.احجز_خام(…)`); the method is still reachable as `النوع.ف(س، …)`.
11. **Contextual `على`.** The lexer merges `على مسؤوليتي` into `UNSAFE`; the `طبّق` parser, after the optional generics and optional trait type, expects the identifier `على` and treats it as the keyword. Everywhere else `على`/`علي` is a name.
12. **`مش`.** Parsed at level 12 by `not_expr`, not in `unary_expr`, so it applies to the comparison that follows it.

## 8. Ambiguities that were designed out

| Potential ambiguity | Why it cannot arise |
|---|---|
| `أ < ب > (ج)` — generic call or two comparisons | generics use `[ ]`; `<`/`>` are only comparisons |
| `@…` at the start of a file — an attribute on `هات` or on a definition | attributes are collected first and the next token decides: `هات` makes a surface line, anything else a definition (part 4 §23.4) |
| `->` / `=>` rendering | no arrow tokens exist |
| `!` as not / unwrap / error union | `!` appears only inside `!=`; not is `مش`, unwrap is `أكيد(س)`, results are `ت والا غ` |
| `طول` as while vs `.طول` field | the lexer merges only `طول` + `ما` |
| `على` as keyword vs the name `علي` | the lexer merges only `على` + `مسؤوليتي`; the `طبّق` header is the one other place the parser looks for it |
| `س زي ت والا غ` — cast to a result type, or cast with a default | after `زي` (and inside `[ ]`) the type parser never consumes `والا`; a result type there is written `(ت والا غ)` |
| `س والا { }` after an `لو` block | inside an if-expression `والا` is always else; use parentheses to coalesce an if-expression |
| `مش س == ص` — `(مش س) == ص` or `مش (س == ص)` | `مش` sits below the comparisons, so it is always the latter; `(مش س) == ص` needs the parentheses |
| `*م` at line start after an expression | a line ending in a non-operator token terminates the statement, so a leading `*`/`-`/`&` is always prefix |
| `ق[أ، ب]` — index or instantiation | two or more items is always an instantiation; one item is decided by what the base names (§7.3) |
| `زوج[ب، أ] { … }` — instantiation with a struct literal, or an index followed by a block | the bracket group after a path belongs to the primary and a `{` after it is a struct literal (unless `nostruct`) |
| `ز.٠.١` — tuple element of a tuple element, or a float | after the member-access `.` the lexer produces a bare `INT` |
| `فيه(س)` constructor vs `لو فيه س =` binding | `فيه` followed by `(` is always the constructor/pattern; the binding form takes one identifier |
| `بعدين لو مشكلة { }` — errdefer or a deferred `لو` | after `بعدين`, `لو` is always errdefer and must be followed by `مشكلة`; a deferred conditional is `بعدين { لو … }` |
| `@بدون_فحص { … }` — intrinsic or attributed block | `@اسم` followed by `{` is the attributed block; an intrinsic call always has `( )` |
| `ده { … }` — Self struct literal vs `ده` then a block | in expression position `path/ده` followed by `{` is a struct literal unless `nostruct` is active |
| `يا` as a variant marker vs identifier | `يا` is reserved |
| named argument `ف(اسم: ٣)` vs a type annotation | `IDENT ":"` inside an argument list is always a named argument; types never appear there — intrinsics have their own `iargs` |
