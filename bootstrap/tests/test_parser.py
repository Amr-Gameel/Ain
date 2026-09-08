"""Tests for ``ain.parser``: Part 3 of the specification, end to end.

Run from the ``bootstrap`` directory::

    py -3.14 -m unittest discover -s tests -v

Most cases are **golden S-expressions** (ARCHITECTURE §11.1): parse a snippet
and compare :func:`ain.ast.dump` against the tree written out in this file.
``dump`` omits spans and default-valued fields, so a golden changes only when
the tree's shape or a meaningful value changes.

The last cases parse every program under ``tests/programs`` and every file of
the shipped library ``مكتبة٠/`` and assert the corpus is grammatical.
"""

from __future__ import annotations

import io
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
for _path in (BOOTSTRAP, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from ain import ast  # noqa: E402
from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.lexer import lex  # noqa: E402
from ain.parser import (  # noqa: E402
    LOWEST,
    NO_ORELSE,
    Parser,
    parse,
    parse_expr_fragment,
    parse_file,
)
from ain.source import Span, SourceMap  # noqa: E402
from ain.tokens import TokenKind  # noqa: E402

PROGRAMS = os.path.join(HERE, "programs")
LIBRARY = os.path.join(BOOTSTRAP, "مكتبة٠")


class ParserCase(unittest.TestCase):
    """Base class: parse a snippet and assert on the tree or the diagnostics."""

    def parse(self, text: str, path: str = "اختبار.عين") -> tuple[ast.Module, DiagnosticBag, SourceMap]:
        source_map = SourceMap()
        source = source_map.add(path, text)
        bag = DiagnosticBag()
        module = parse(lex(source, bag), source, bag)
        self.check_invariants(module, source_map)
        return module, bag, source_map

    def module(self, text: str) -> ast.Module:
        """Parse ``text`` as a whole file; assert not one diagnostic."""
        module, bag, source_map = self.parse(text)
        self.assertEqual(
            bag.diagnostics, [], msg="\n" + bag.render_all(source_map) if bag else ""
        )
        return module

    def expr(self, text: str) -> ast.Expr:
        """Parse ``text`` as one expression; assert not one diagnostic."""
        source_map = SourceMap()
        source = source_map.add("اختبار.عين", text)
        bag = DiagnosticBag()
        node = parse_expr_fragment(lex(source, bag), bag)
        self.assertEqual(
            bag.diagnostics, [], msg="\n" + bag.render_all(source_map) if bag else ""
        )
        return node

    def codes(self, text: str) -> list[str]:
        """Diagnostic codes of a snippet, lexer ones included."""
        _module, bag, _source_map = self.parse(text)
        return bag.codes()

    def check_invariants(self, node: ast.Node, source_map: SourceMap) -> None:
        """ARCHITECTURE §3.2.2 and §3.2.4, checked over the whole tree."""
        file_id = node.span.file_id
        length = len(source_map.file(file_id).text)
        for child in ast.walk(node):
            span = child.span
            self.assertEqual(span.file_id, file_id, msg=f"{child!r}")
            self.assertLessEqual(span.start, span.end, msg=f"{child!r}")
            self.assertLessEqual(span.end, length, msg=f"{child!r}")
            if isinstance(child, (ast.Expr, ast.Pattern)):
                self.assertIsNone(child.ty, msg=f"{child!r}")
                self.assertIsNone(child.resolved, msg=f"{child!r}")
            if isinstance(child, ast.TypeExpr):
                self.assertIsNone(child.resolved, msg=f"{child!r}")

    def assert_dump(self, source: str, expected: str) -> None:
        module = self.module(source)
        self.assertEqual(ast.dump(module) + "\n", expected)

    def assert_expr_dump(self, source: str, expected: str) -> None:
        node = self.expr(source)
        self.assertEqual(ast.dump(node) + "\n", expected)


MODULE_GOLDENS = [
    (
        """دالة ابدأ() {
    اطبع("أهلا يا دنيا")
}""",
        """\
(Module path=
  (FnDecl name=ابدا
    (Block
      (ExprStmt
        (Call
          (Ident path=اطبع)
          (Arg
            (StringLit value=أهلا يا دنيا)))))))
""",
    ),
    (
        """هات نظام.ملفات
هات نظام.ملفات باسم ملفات
هات من حساب { اجمع، اضرب }""",
        """\
(Module path=
  (Import path=نظام.ملفات)
  (Import path=نظام.ملفات alias=ملفات)
  (Import path=حساب
    (ImportItem name=اجمع)
    (ImportItem name=اضرب)))
""",
    ),
    (
        """عام على مسؤوليتي دالة شريحة_من[ت](م: *ت، ن: مقاس): []ت { رجّع ٠ }""",
        """\
(Module path=
  (FnDecl name=شريحة_من vis=عام is_unsafe=صح
    (GenericParam name=ت)
    (Param is_mut=غلط name=م
      (PointerType is_const=غلط
        (NamedType path=ت)))
    (Param is_mut=غلط name=ن
      (NamedType path=مقاس))
    (SliceType is_const=غلط
      (NamedType path=ت))
    (Block
      (Return
        (IntLit value=0 digits=٠-٩)))))
""",
    ),
    (
        """@مدمج
عام دالة انسخ(هدف: *بايت، ن: مقاس)""",
        """\
(Module path=
  (FnDecl name=انسخ vis=عام
    (Param is_mut=غلط name=هدف
      (PointerType is_const=غلط
        (NamedType path=بايت)))
    (Param is_mut=غلط name=ن
      (NamedType path=مقاس))
    (Attribute name=مدمج)))
""",
    ),
    (
        """دالة اجمع(أ: ص٣٢، ب: ص٣٢): ص٣٢ = أ + ب""",
        """\
(Module path=
  (FnDecl name=اجمع
    (Param is_mut=غلط name=ا
      (NamedType path=ص32))
    (Param is_mut=غلط name=ب
      (NamedType path=ص32))
    (NamedType path=ص32)
    (Binary op=+
      (Ident path=ا)
      (Ident path=ب))))
""",
    ),
    (
        """دالة زوّد(حط ن: ص٣٢، هدف: &ص٣٢) {
    *هدف = ن
}""",
        """\
(Module path=
  (FnDecl name=زود
    (Param is_mut=صح name=ن
      (NamedType path=ص32))
    (Param is_mut=غلط name=هدف
      (RefType is_const=غلط
        (NamedType path=ص32)))
    (Block
      (Assign op==
        (Unary op=*
          (Ident path=هدف))
        (Ident path=ن)))))
""",
    ),
    (
        """نوع نقطة {
    عام(قراءة) س: ص٦٤
    ص: ص٦٤ = ١
}""",
        """\
(Module path=
  (TypeDecl name=نقطة
    (FieldDecl name=س vis=عام(قراءة)
      (NamedType path=ص64))
    (FieldDecl name=ص
      (NamedType path=ص64)
      (IntLit value=1 digits=٠-٩))))
""",
    ),
    (
        """نوع شكل { يا دايرة(نق: ص٦٤) يا عند(نقطة) يا فاضية = ٥ }""",
        """\
(Module path=
  (UnionDecl name=شكل
    (Variant name=دايرة
      (VariantField name=نق
        (NamedType path=ص64)))
    (Variant name=عند
      (VariantField
        (NamedType path=نقطة)))
    (Variant name=فاضية
      (IntLit value=5 digits=٠-٩))))
""",
    ),
    (
        """نوع بايت = ط٨""",
        """\
(Module path=
  (AliasDecl name=بايت
    (NamedType path=ط8)))
""",
    ),
    (
        """عام نوع خام[ت] { مؤشر: *ت ، طول: مقاس }""",
        """\
(Module path=
  (TypeDecl name=خام vis=عام
    (GenericParam name=ت)
    (FieldDecl name=موشر
      (PointerType is_const=غلط
        (NamedType path=ت)))
    (FieldDecl name=طول
      (NamedType path=مقاس))))
""",
    ),
    (
        """طبّق[ت] على صندوق[ت] {
    عام دالة جديد(ق: ت): ده = ده { قيمة: ق }
}""",
        """\
(Module path=
  (ImplDecl
    (NamedType path=صندوق
      (NamedType path=ت))
    (GenericParam name=ت)
    (FnDecl name=جديد vis=عام
      (Param is_mut=غلط name=ق
        (NamedType path=ت))
      (SelfType)
      (StructLit
        (FieldInit name=قيمة
          (Ident path=ق))))))
""",
    ),
    (
        """طبّق على نقطة {
    عام دالة زحزح(&ده، د: ص٣٢) { ده.س += د }
    عام دالة مزحزحة(حط ده): ده { رجّع ده }
    عام دالة مجموع(ده): ص٣٢ = ده.س
}""",
        """\
(Module path=
  (ImplDecl
    (NamedType path=نقطة)
    (FnDecl name=زحزح receiver=&ده vis=عام
      (Param is_mut=غلط name=د
        (NamedType path=ص32))
      (Block
        (Assign op=+=
          (Field name=س
            (SelfExpr))
          (Ident path=د))))
    (FnDecl name=مزحزحة receiver=حط ده vis=عام
      (SelfType)
      (Block
        (Return
          (SelfExpr))))
    (FnDecl name=مجموع receiver=ده vis=عام
      (NamedType path=ص32)
      (Field name=س
        (SelfExpr)))))
""",
    ),
    (
        """عام ثابت حد: مقاس = ٥
عام حط عداد: ص٦٤ = ٠
خلي بداية = ١""",
        """\
(Module path=
  (ConstDecl name=حد vis=عام
    (IntLit value=5 digits=٠-٩)
    (NamedType path=مقاس))
  (GlobalDecl is_mut=صح name=عداد vis=عام
    (NamedType path=ص64)
    (IntLit value=0 digits=٠-٩))
  (GlobalDecl is_mut=غلط name=بداية
    (IntLit value=1 digits=٠-٩)))
""",
    ),
    (
        """عام بره "kernel32" {
    @اسم("WriteFile") @نداء(سي)
    دالة اكتب(مقبض: *فاضي، عدد: ط٣٢، ...): ص٣٢

    حط علم: ط٣٢
}""",
        """\
(Module path=
  (ExternBlock dll=kernel32
    (FnDecl name=اكتب vis=عام is_variadic=صح extern_dll=kernel32
      (Param is_mut=غلط name=مقبض
        (PointerType is_const=غلط
          (NamedType path=فاضي)))
      (Param is_mut=غلط name=عدد
        (NamedType path=ط32))
      (NamedType path=ص32)
      (Attribute name=اسم
        (StringLit value=WriteFile))
      (Attribute name=ندا
        (Ident path=سي)))
    (GlobalDecl is_mut=صح name=علم vis=عام extern_dll=kernel32
      (NamedType path=ط32))))
""",
    ),
    (
        """دالة ف() {
    @محاذاة(٤٠٩٦) حط مخزن: [٤]بايت = @مش_مهيأ
}""",
        """\
(Module path=
  (FnDecl name=ف
    (Block
      (Var
        (BindTarget name=مخزن)
        (Intrinsic name=مش_مهيا)
        (ArrayType
          (IntLit value=4 digits=٠-٩)
          (NamedType path=بايت))
        (Attribute name=محاذاة
          (IntLit value=4096 digits=٠-٩))))))
""",
    ),
    (
        """دالة ف() {
    الخارجية: لكل ي في ٠..٣ {
        لكل ج في ٠..=٣ {
            لو ج == ١ { كمّل الخارجية }
            اخرج الخارجية
        }
    }
}""",
        """\
(Module path=
  (FnDecl name=ف
    (Block
      (ForEach label=الخارجية
        (BindTarget name=ي)
        (Range
          (IntLit value=0 digits=٠-٩)
          (IntLit value=3 digits=٠-٩))
        (Block
          (ForEach
            (BindTarget name=ج)
            (Range inclusive=صح
              (IntLit value=0 digits=٠-٩)
              (IntLit value=3 digits=٠-٩))
            (Block
              (ExprStmt
                (If
                  (IfBranch
                    (ExprCond
                      (Binary op===
                        (Ident path=ج)
                        (IntLit value=1 digits=٠-٩)))
                    (Block
                      (Continue label=الخارجية)))))
              (Break label=الخارجية))))))))
""",
    ),
    (
        """دالة ف() {
    لكل (م، ق) في ج { }
    لكل &خانة، ي في أرقام { }
}""",
        """\
(Module path=
  (FnDecl name=ف
    (Block
      (ForEach is_pair=صح
        (BindTarget name=م)
        (BindTarget name=ق)
        (Ident path=ج)
        (Block))
      (ForEach by_ref=صح
        (BindTarget name=خانة)
        (BindTarget name=ي)
        (Ident path=ارقام)
        (Block)))))
""",
    ),
    (
        """دالة ف() {
    طول ما فيه ع = ده.راس { }
    لحد ما ن > ٣ { ن += ١ }
    لف { اخرج ٥ }
}""",
        """\
(Module path=
  (FnDecl name=ف
    (Block
      (While
        (BindCond
          (BindTarget name=ع)
          (Field name=راس
            (SelfExpr)))
        (Block))
      (Until
        (Binary op=>
          (Ident path=ن)
          (IntLit value=3 digits=٠-٩))
        (Block
          (Assign op=+=
            (Ident path=ن)
            (IntLit value=1 digits=٠-٩))))
      (ExprStmt
        (Loop
          (Block
            (Break
              (IntLit value=5 digits=٠-٩))))))))
""",
    ),
    (
        """دالة ف() {
    لو فيه مكان { }
    لو فيه حط س = ف() { } والا { }
}""",
        """\
(Module path=
  (FnDecl name=ف
    (Block
      (ExprStmt
        (If
          (IfBranch
            (BindCond implicit_rebind=صح
              (BindTarget name=مكان)
              (Ident path=مكان))
            (Block))))
      (ExprStmt
        (If
          (IfBranch
            (BindCond
              (BindTarget name=س is_mut=صح)
              (Call
                (Ident path=ف)))
            (Block))
          (Block))))))
""",
    ),
    (
        """دالة ف() {
    بعدين لو مشكلة رموز.سيب()
    بعدين { اطبع("") }
}""",
        """\
(Module path=
  (FnDecl name=ف
    (Block
      (Defer is_errdefer=صح
        (Call
          (Ident path=رموز.سيب)))
      (Defer is_errdefer=غلط
        (Block
          (ExprStmt
            (Call
              (Ident path=اطبع)
              (Arg
                (StringLit value=)))))))))
""",
    ),
    (
        """دالة ف() {
    خلي (أ، ب) = ز
    حط ن: ص٣٢
    _ = ف()
}""",
        """\
(Module path=
  (FnDecl name=ف
    (Block
      (Let is_destructuring=صح
        (BindTarget name=ا)
        (BindTarget name=ب)
        (Ident path=ز))
      (Var
        (BindTarget name=ن)
        (NamedType path=ص32))
      (Assign op==
        (Call
          (Ident path=ف))))))
""",
    ),
    (
        """دالة وصف(ش: شكل): نص = شوف ش {
    دايرة(نق) لو نق > ١٠ يبقى "كبيرة"
    مستطيل(عرض: ع، ارتفاع: _) يبقى "مستطيل"
    'ا'..='ي' | 'A'..='Z' يبقى "حرف"
    -٣..٣ يبقى "صغير"
    فيه(ز) يبقى "فيه"
    مفيش يبقى رجّع مفيش
    حط س يبقى "ربط"
    شكل.نقطة يبقى "نقطة"
    _ يبقى اخرج
}""",
        """\
(Module path=
  (FnDecl name=وصف
    (Param is_mut=غلط name=ش
      (NamedType path=شكل))
    (NamedType path=نص)
    (Match
      (Ident path=ش)
      (Arm
        (VariantPat path=دايرة has_parens=صح
          (PatField
            (BindingPat name=نق)))
        (StringLit value=كبيرة)
        (Binary op=>
          (Ident path=نق)
          (IntLit value=10 digits=٠-٩)))
      (Arm
        (VariantPat path=مستطيل has_parens=صح
          (PatField name=عرض
            (BindingPat name=ع))
          (PatField name=ارتفاع
            (WildcardPat)))
        (StringLit value=مستطيل))
      (Arm
        (RangePat inclusive=صح
          (CharLit value=ا)
          (CharLit value=ي))
        (RangePat inclusive=صح
          (CharLit value=A)
          (CharLit value=Z))
        (StringLit value=حرف))
      (Arm
        (RangePat low_negated=صح
          (IntLit value=3 digits=٠-٩)
          (IntLit value=3 digits=٠-٩))
        (StringLit value=صغير))
      (Arm
        (SomePat
          (BindingPat name=ز))
        (StringLit value=فيه))
      (Arm
        (NonePat)
        (Block
          (Return
            (NoneLit))))
      (Arm
        (BindingPat name=س is_mut=صح)
        (StringLit value=ربط))
      (Arm
        (VariantPat path=شكل.نقطة)
        (StringLit value=نقطة))
      (Arm
        (WildcardPat)
        (Block
          (Break))))))
""",
    ),
    (
        """دالة ف() {
    على مسؤوليتي { *م = ٥ }
    @بدون_فحص { س += ١ }
}""",
        """\
(Module path=
  (FnDecl name=ف
    (Block
      (ExprStmt
        (UnsafeBlock
          (Block
            (Assign op==
              (Unary op=*
                (Ident path=م))
              (IntLit value=5 digits=٠-٩)))))
      (ExprStmt
        (Block
          (Assign op=+=
            (Ident path=س)
            (IntLit value=1 digits=٠-٩))
          (Attribute name=بدون_فحص))))))
""",
    ),
    (
        """دالة ف() {
    حط ف: دالة(&ثابت ت، &ثابت ت): ص٣٢ = مقارن
    حط ك: [٨](*عقدة؟) = [مفيش؛ ٨]
    حط ه: نص والا مشكلة_ذاكرة = تمام("")
}""",
        """\
(Module path=
  (FnDecl name=ف
    (Block
      (Var
        (BindTarget name=ف)
        (Ident path=مقارن)
        (FnPtrType
          (RefType is_const=صح
            (NamedType path=ت))
          (RefType is_const=صح
            (NamedType path=ت))
          (NamedType path=ص32)))
      (Var
        (BindTarget name=ك)
        (ArrayRepeat
          (NoneLit)
          (IntLit value=8 digits=٠-٩))
        (ArrayType
          (IntLit value=8 digits=٠-٩)
          (OptionalType
            (PointerType is_const=غلط
              (NamedType path=عقدة)))))
      (Var
        (BindTarget name=ه)
        (Call
          (Ident path=تمام)
          (Arg
            (StringLit value=)))
        (ResultType
          (NamedType path=نص)
          (NamedType path=مشكلة_ذاكرة))))))
""",
    ),
]

EXPR_GOLDENS = [
    (
        """س زي ص٦٤ * ٢""",
        """\
(Binary op=*
  (Cast
    (Ident path=س)
    (NamedType path=ص64))
  (IntLit value=2 digits=٠-٩))
""",
    ),
    (
        """مش س == ص""",
        """\
(Unary op=مش
  (Binary op===
    (Ident path=س)
    (Ident path=ص)))
""",
    ),
    (
        """أ و ب أو ج""",
        """\
(Binary op=أو
  (Binary op=و
    (Ident path=ا)
    (Ident path=ب))
  (Ident path=ج))
""",
    ),
    (
        """ف() والا |غ| { }""",
        """\
(OrElse
  (Call
    (Ident path=ف))
  (CatchBinding name=غ
    (Block)))
""",
    ),
    (
        """-س.ي[٢]؟""",
        """\
(Unary op=-
  (Propagate
    (Index
      (Ident path=س.ي)
      (IntLit value=2 digits=٠-٩))))
""",
    ),
    (
        """حالة & ١ == ٠""",
        """\
(Binary op===
  (Binary op=&
    (Ident path=حالة)
    (IntLit value=1 digits=٠-٩))
  (IntLit value=0 digits=٠-٩))
""",
    ),
    (
        """١ | ٢ ^ ٣ & ٦""",
        """\
(Binary op=|
  (IntLit value=1 digits=٠-٩)
  (Binary op=^
    (IntLit value=2 digits=٠-٩)
    (Binary op=&
      (IntLit value=3 digits=٠-٩)
      (IntLit value=6 digits=٠-٩))))
""",
    ),
    (
        """&قيمة زي *ص٦٤""",
        """\
(Cast
  (Unary op=&
    (Ident path=قيمة))
  (PointerType is_const=غلط
    (NamedType path=ص64)))
""",
    ),
    (
        """-١٧ / ٥""",
        """\
(Binary op=/
  (Unary op=-
    (IntLit value=17 digits=٠-٩))
  (IntLit value=5 digits=٠-٩))
""",
    ),
    (
        """س[١..٤]""",
        """\
(Index
  (Ident path=س)
  (Range
    (IntLit value=1 digits=٠-٩)
    (IntLit value=4 digits=٠-٩)))
""",
    ),
    (
        """س[..]""",
        """\
(Index
  (Ident path=س)
  (Range))
""",
    ),
    (
        """قاموس[نص، ص٦٤].جديد(مخ)""",
        """\
(Call
  (Field name=جديد
    (Index
      (Ident path=قاموس)
      (TupleExpr
        (Ident path=نص)
        (Ident path=ص64))))
  (Arg
    (Ident path=مخ)))
""",
    ),
    (
        """خام[ت] { مؤشر: م، طول: ن }""",
        """\
(StructLit
  (Index
    (Ident path=خام)
    (Ident path=ت))
  (FieldInit name=موشر
    (Ident path=م))
  (FieldInit name=طول
    (Ident path=ن)))
""",
    ),
    (
        """نقطة { س، ص }""",
        """\
(StructLit
  (Ident path=نقطة)
  (FieldInit name=س is_shorthand=صح
    (Ident path=س))
  (FieldInit name=ص is_shorthand=صح
    (Ident path=ص)))
""",
    ),
    (
        """ده { س: ١ }""",
        """\
(StructLit
  (FieldInit name=س
    (IntLit value=1 digits=٠-٩)))
""",
    ),
    (
        """@فسّر([]ثابت بايت، س)""",
        """\
(Intrinsic name=فسر
  (Arg
    (SliceType is_const=صح
      (NamedType path=بايت)))
  (Arg
    (Ident path=س)))
""",
    ),
    (
        """لو س { أ } والا لو ص { ب } والا { ج }""",
        """\
(If
  (IfBranch
    (ExprCond
      (Ident path=س))
    (Block
      (ExprStmt
        (Ident path=ا))))
  (IfBranch
    (ExprCond
      (Ident path=ص))
    (Block
      (ExprStmt
        (Ident path=ب))))
  (Block
    (ExprStmt
      (Ident path=ج))))
""",
    ),
    (
        """ف() والا رجّع -١""",
        """\
(OrElse
  (Call
    (Ident path=ف))
  (Block
    (Return
      (Unary op=-
        (IntLit value=1 digits=٠-٩)))))
""",
    ),
    (
        """أ والا ب والا ج""",
        """\
(OrElse
  (Ident path=ا)
  (OrElse
    (Ident path=ب)
    (Ident path=ج)))
""",
    ),
    (
        """س زي (ت والا غ)""",
        """\
(Cast
  (Ident path=س)
  (ResultType
    (NamedType path=ت)
    (NamedType path=غ)))
""",
    ),
    (
        """س زي ت والا غ""",
        """\
(OrElse
  (Cast
    (Ident path=س)
    (NamedType path=ت))
  (Ident path=غ))
""",
    ),
    (
        '"أهلا يا {اسم}"',
        """\
(InterpolatedString
  أهلا يا 
  (InterpPart
    (Ident path=اسم)))
""",
    ),
    (
        '"{ن:x}"',
        """\
(InterpolatedString
  (InterpPart format_spec=x
    (Ident path=ن)))
""",
    ),
    (
        """دالة(س: ص٣٢): ص٣٢ = س * ٢""",
        """\
(Closure
  (Param is_mut=غلط name=س
    (NamedType path=ص32))
  (NamedType path=ص32)
  (Binary op=*
    (Ident path=س)
    (IntLit value=2 digits=٠-٩)))
""",
    ),
    (
        """[١، ٢، ٣]""",
        """\
(ArrayLit
  (IntLit value=1 digits=٠-٩)
  (IntLit value=2 digits=٠-٩)
  (IntLit value=3 digits=٠-٩))
""",
    ),
    (
        """ز.٠.١""",
        """\
(Field index=1
  (Field index=0
    (Ident path=ز)))
""",
    ),
    (
        """*(م + ج)""",
        """\
(Unary op=*
  (Paren
    (Binary op=+
      (Ident path=م)
      (Ident path=ج))))
""",
    ),
    (
        """فيه(س)""",
        """\
(Some
  (Ident path=س))
""",
    ),
    (
        """()""",
        """\
(TupleExpr)
""",
    ),
]


class TestGoldenModules(ParserCase):
    """One golden tree per production of Part 3 §1-§5."""

    def test_module_goldens(self) -> None:
        for source, expected in MODULE_GOLDENS:
            with self.subTest(source=source.splitlines()[0]):
                self.assert_dump(source, expected)

    def test_expression_goldens(self) -> None:
        for source, expected in EXPR_GOLDENS:
            with self.subTest(source=source):
                self.assert_expr_dump(source, expected)

    def test_every_golden_is_distinct(self) -> None:
        sources = [source for source, _ in MODULE_GOLDENS + EXPR_GOLDENS]
        self.assertEqual(len(sources), len(set(sources)))

    def test_the_golden_corpus_is_broad(self) -> None:
        self.assertGreaterEqual(len(MODULE_GOLDENS), 20)
        self.assertGreaterEqual(len(EXPR_GOLDENS), 25)


class TestPrecedence(ParserCase):
    """Part 3 §6, level by level, over :data:`ain.ast.SPEC_LEVEL`."""

    def test_cast_binds_tighter_than_multiplication(self) -> None:
        node = self.expr("س زي ص٦٤ * ٢")
        self.assertIsInstance(node, ast.Binary)
        self.assertIs(node.op, ast.BinaryOp.MUL)
        self.assertIsInstance(node.left, ast.Cast)

    def test_not_binds_below_the_comparisons(self) -> None:
        node = self.expr("مش س == ص")
        self.assertIsInstance(node, ast.Unary)
        self.assertIs(node.op, ast.UnaryOp.NOT)
        self.assertIsInstance(node.operand, ast.Binary)
        self.assertIs(node.operand.op, ast.BinaryOp.EQ)

    def test_not_binds_tighter_than_and(self) -> None:
        node = self.expr("مش أ و ب")
        self.assertIsInstance(node, ast.Binary)
        self.assertIs(node.op, ast.BinaryOp.AND)
        self.assertIsInstance(node.left, ast.Unary)

    def test_and_binds_tighter_than_or(self) -> None:
        node = self.expr("أ و ب أو ج")
        self.assertIs(node.op, ast.BinaryOp.OR)
        self.assertIs(node.left.op, ast.BinaryOp.AND)

    def test_or_else_is_the_loosest_and_covers_the_whole_call(self) -> None:
        node = self.expr("ف() والا |غ| { }")
        self.assertIsInstance(node, ast.OrElse)
        self.assertIsInstance(node.lhs, ast.Call)
        self.assertIsInstance(node.rhs, ast.CatchBinding)
        self.assertEqual(node.rhs.name, "غ")

    def test_or_else_is_right_associative(self) -> None:
        node = self.expr("أ والا ب والا ج")
        self.assertIsInstance(node, ast.OrElse)
        self.assertIsInstance(node.rhs, ast.OrElse)

    def test_postfix_chain_binds_tighter_than_prefix(self) -> None:
        node = self.expr("-س.ي[٢]؟")
        self.assertIsInstance(node, ast.Unary)
        self.assertIs(node.op, ast.UnaryOp.NEG)
        self.assertIsInstance(node.operand, ast.Propagate)
        self.assertIsInstance(node.operand.value, ast.Index)

    def test_bitand_binds_tighter_than_equality(self) -> None:
        node = self.expr("حالة & ١ == ٠")
        self.assertIs(node.op, ast.BinaryOp.EQ)
        self.assertIs(node.left.op, ast.BinaryOp.BIT_AND)

    def test_bit_operators_nest_and_xor_or(self) -> None:
        node = self.expr("١ | ٢ ^ ٣ & ٦")
        self.assertIs(node.op, ast.BinaryOp.BIT_OR)
        self.assertIs(node.right.op, ast.BinaryOp.BIT_XOR)
        self.assertIs(node.right.right.op, ast.BinaryOp.BIT_AND)

    def test_prefix_binds_tighter_than_cast(self) -> None:
        node = self.expr("&قيمة زي *ص٦٤")
        self.assertIsInstance(node, ast.Cast)
        self.assertIsInstance(node.value, ast.Unary)
        self.assertIs(node.value.op, ast.UnaryOp.ADDR)

    def test_unary_minus_binds_tighter_than_division(self) -> None:
        node = self.expr("-١٧ / ٥")
        self.assertIs(node.op, ast.BinaryOp.DIV)
        self.assertIsInstance(node.left, ast.Unary)

    def test_shift_is_looser_than_addition(self) -> None:
        node = self.expr("أ + ب << ج")
        self.assertIs(node.op, ast.BinaryOp.SHL)
        self.assertIs(node.left.op, ast.BinaryOp.ADD)

    def test_multiplication_before_addition(self) -> None:
        node = self.expr("٢ + ٣ * ٤ - ١٠ / ٥")
        self.assertIs(node.op, ast.BinaryOp.SUB)
        self.assertIs(node.left.op, ast.BinaryOp.ADD)
        self.assertIs(node.left.right.op, ast.BinaryOp.MUL)
        self.assertIs(node.right.op, ast.BinaryOp.DIV)

    def test_range_bounds_bind_tighter_than_the_range(self) -> None:
        node = self.expr("٠..ن - ١ - ي")
        self.assertIsInstance(node, ast.Range)
        self.assertIsInstance(node.high, ast.Binary)
        self.assertIs(node.high.op, ast.BinaryOp.SUB)

    def test_binary_precedence_table_is_the_one_in_ast(self) -> None:
        self.assertGreater(ast.CAST_PRECEDENCE, ast.BINARY_PRECEDENCE[ast.BinaryOp.MUL])
        self.assertGreater(ast.UNARY_PRECEDENCE, ast.CAST_PRECEDENCE)
        self.assertGreater(ast.POSTFIX_PRECEDENCE, ast.UNARY_PRECEDENCE)
        self.assertGreater(ast.BINARY_PRECEDENCE[ast.BinaryOp.EQ], ast.NOT_PRECEDENCE)
        self.assertGreater(ast.NOT_PRECEDENCE, ast.BINARY_PRECEDENCE[ast.BinaryOp.AND])
        self.assertEqual(LOWEST, ast.ORELSE_PRECEDENCE - 1)
        self.assertEqual(NO_ORELSE, ast.ORELSE_PRECEDENCE)

    def test_min_binding_power_can_stop_before_or_else(self) -> None:
        source_map = SourceMap()
        source = source_map.add("اختبار.عين", "أ والا ب")
        bag = DiagnosticBag()
        parser = Parser(lex(source, bag), bag, file_id=source.file_id)
        node = parser.parse_expr(NO_ORELSE)
        self.assertIsInstance(node, ast.Ident)
        self.assertIs(parser.peek().kind, TokenKind.KW_WALLA)


class TestAmbiguities(ParserCase):
    """The table of Part 3 §8: every ambiguity that was designed out."""

    def test_generics_use_brackets_so_comparisons_stay_comparisons(self) -> None:
        """«أ < ب > (ج)» is two comparisons, never a generic call."""
        module, bag, _map = self.parse("دالة ف() { أ < ب > (ج) }")
        node = module.decls[0].body.stmts[0].expr
        self.assertIs(node.op, ast.BinaryOp.GT)
        self.assertIs(node.left.op, ast.BinaryOp.LT)
        # the only complaint is the chaining, not an unparsed generic call
        self.assertEqual(bag.codes(), ["unexpected-token"])

    def test_tool_length_field_is_not_a_while(self) -> None:
        """The lexer merges only «طول» + «ما», so «.طول» stays the length field."""
        node = self.expr("س.طول")
        self.assertIsInstance(node, ast.Ident)  # a path is consumed greedily
        self.assertEqual(node.path, ["س", "طول"])
        module = self.module("دالة ف() { خلي طول = ٥ ؛ اطبع(\"{طول}\") }")
        self.assertEqual(module.decls[0].body.stmts[0].binds[0].name, "طول")

    def test_3ala_is_an_ordinary_name_outside_tabbaq(self) -> None:
        module = self.module("دالة ف() { خلي علي = ٥ ؛ اطبع(\"{علي}\") }")
        names = [n.name for n in ast.walk(module) if isinstance(n, ast.BindTarget)]
        self.assertEqual(names, ["علي"])

    def test_cast_never_swallows_walla(self) -> None:
        node = self.expr("س زي ت والا غ")
        self.assertIsInstance(node, ast.OrElse)
        self.assertIsInstance(node.lhs, ast.Cast)
        self.assertIsInstance(node.lhs.type, ast.NamedType)

    def test_a_result_type_after_cast_needs_parentheses(self) -> None:
        node = self.expr("س زي (ت والا غ)")
        self.assertIsInstance(node, ast.Cast)
        self.assertIsInstance(node.type, ast.ResultType)

    def test_walla_inside_an_if_is_always_else(self) -> None:
        node = self.expr("لو س { أ } والا { ب }")
        self.assertIsInstance(node, ast.If)
        self.assertIsNotNone(node.else_body)

    def test_walla_after_a_complete_if_is_the_operator(self) -> None:
        node = self.expr("لو س { أ } والا { ب } والا ٣")
        self.assertIsInstance(node, ast.OrElse)
        self.assertIsInstance(node.lhs, ast.If)

    def test_mesh_takes_the_whole_comparison(self) -> None:
        node = self.expr("مش س == ص")
        self.assertIsInstance(node.operand, ast.Binary)
        parenthesized = self.expr("(مش س) == ص")
        self.assertIsInstance(parenthesized, ast.Binary)
        self.assertIsInstance(parenthesized.left, ast.Paren)

    def test_a_leading_star_on_a_new_line_is_prefix(self) -> None:
        module = self.module("دالة ف() {\n    خلي أ = ب\n    *م = ٥\n}")
        block = module.decls[0].body
        self.assertEqual(len(block.stmts), 2)
        self.assertIsInstance(block.stmts[1], ast.Assign)
        self.assertIs(block.stmts[1].target.op, ast.UnaryOp.DEREF)

    def test_two_bracket_items_are_always_an_instantiation(self) -> None:
        node = self.expr("قاموس[نص، ص٦٤]")
        self.assertIsInstance(node, ast.Index)
        self.assertIsInstance(node.index, ast.TupleExpr)
        self.assertEqual(len(node.index.items), 2)

    def test_one_bracket_item_stays_an_index(self) -> None:
        node = self.expr("ق[ي]")
        self.assertIsInstance(node, ast.Index)
        self.assertIsInstance(node.index, ast.Ident)

    def test_a_brace_after_a_generic_instance_is_a_struct_literal(self) -> None:
        node = self.expr("زوج[ب، أ] { الأول: ١ }")
        self.assertIsInstance(node, ast.StructLit)
        self.assertIsInstance(node.path, ast.Index)

    def test_tuple_element_after_a_dot_is_never_a_float(self) -> None:
        node = self.expr("ز.٠.١")
        self.assertIsInstance(node, ast.Field)
        self.assertEqual(node.index, 1)
        self.assertEqual(node.base.index, 0)

    def test_fih_with_parentheses_is_the_constructor(self) -> None:
        module = self.module("دالة ف() { لو فيه(س) { } }")
        cond = module.decls[0].body.stmts[0].expr.branches[0].cond
        self.assertIsInstance(cond, ast.ExprCond)
        self.assertIsInstance(cond.expr, ast.Some)

    def test_fih_with_one_identifier_is_the_binding(self) -> None:
        module = self.module("دالة ف() { لو فيه س { } }")
        cond = module.decls[0].body.stmts[0].expr.branches[0].cond
        self.assertIsInstance(cond, ast.BindCond)
        self.assertTrue(cond.implicit_rebind)
        self.assertEqual(cond.binds[0].name, "س")
        self.assertEqual(cond.value.path, ["س"])

    def test_baadeen_law_is_always_errdefer(self) -> None:
        module = self.module("دالة ف() { بعدين لو مشكلة اقفل() }")
        deferred = module.decls[0].body.stmts[0]
        self.assertIsInstance(deferred, ast.Defer)
        self.assertTrue(deferred.is_errdefer)

    def test_attribute_before_a_brace_is_an_attributed_block(self) -> None:
        node = self.expr("@بدون_فحص { }")
        self.assertIsInstance(node, ast.Block)
        self.assertEqual([a.name for a in node.attrs], ["بدون_فحص"])

    def test_intrinsic_always_has_parentheses(self) -> None:
        node = self.expr("@فخ()")
        self.assertIsInstance(node, ast.Intrinsic)
        self.assertEqual(node.name, "فخ")

    def test_self_followed_by_a_brace_is_a_struct_literal(self) -> None:
        node = self.expr("ده { س: ١ }")
        self.assertIsInstance(node, ast.StructLit)
        self.assertIsNone(node.path)

    def test_nostruct_disables_the_struct_literal_in_a_condition(self) -> None:
        module = self.module("دالة ف() { لو س == نقطة { اطبع(\"\") } }")
        branch = module.decls[0].body.stmts[0].expr.branches[0]
        self.assertIsInstance(branch.cond.expr, ast.Binary)
        self.assertIsInstance(branch.cond.expr.right, ast.Ident)
        self.assertEqual(len(branch.body.stmts), 1)

    def test_nostruct_is_re_enabled_inside_parentheses(self) -> None:
        module = self.module("دالة ف() { لو س == (نقطة { ص: ١ }) { } }")
        branch = module.decls[0].body.stmts[0].expr.branches[0]
        self.assertIsInstance(branch.cond.expr.right, ast.Paren)
        self.assertIsInstance(branch.cond.expr.right.inner, ast.StructLit)

    def test_nostruct_applies_to_a_for_header(self) -> None:
        module = self.module("دالة ف() { لكل ح في حاجات[١..] { } }")
        loop = module.decls[0].body.stmts[0]
        self.assertIsInstance(loop, ast.ForEach)
        self.assertIsInstance(loop.iterable, ast.Index)
        self.assertIsInstance(loop.body, ast.Block)

    def test_nostruct_applies_to_a_match_scrutinee(self) -> None:
        module = self.module("دالة ف() { شوف ش { _ يبقى ٠ } }")
        match = module.decls[0].body.stmts[0].expr
        self.assertIsInstance(match, ast.Match)
        self.assertIsInstance(match.scrutinee, ast.Ident)
        self.assertEqual(len(match.arms), 1)

    def test_named_argument_is_never_a_type_annotation(self) -> None:
        node = self.expr("ف(اسم: ٣)")
        self.assertEqual(node.args[0].name, "اسم")
        self.assertIsInstance(node.args[0].value, ast.IntLit)


class TestTypes(ParserCase):
    """Part 3 §2, including the ``type_nr`` rule."""

    def _param_type(self, text: str) -> ast.TypeExpr:
        module = self.module("دالة ف(س: " + text + ") { }")
        return module.decls[0].params[0].type

    def test_optional_applies_to_the_whole_prefix_chain(self) -> None:
        node = self._param_type("*ت؟")
        self.assertIsInstance(node, ast.OptionalType)
        self.assertIsInstance(node.inner, ast.PointerType)

    def test_slice_of_const(self) -> None:
        node = self._param_type("[]ثابت بايت")
        self.assertIsInstance(node, ast.SliceType)
        self.assertTrue(node.is_const)

    def test_array_length_is_an_expression(self) -> None:
        node = self._param_type("[أقصى]ط١٦")
        self.assertIsInstance(node, ast.ArrayType)
        self.assertIsInstance(node.length, ast.Ident)

    def test_reference_and_const_reference(self) -> None:
        node = self._param_type("&ثابت مخصص")
        self.assertIsInstance(node, ast.RefType)
        self.assertTrue(node.is_const)

    def test_result_type(self) -> None:
        module = self.module("دالة ف(): نص والا مشكلة_ذاكرة { رجّع تمام(\"\") }")
        self.assertIsInstance(module.decls[0].ret_type, ast.ResultType)

    def test_function_pointer_type_with_return(self) -> None:
        node = self._param_type("دالة(&ثابت ت، &ثابت ت): ص٣٢")
        self.assertIsInstance(node, ast.FnPtrType)
        self.assertEqual(len(node.params), 2)
        self.assertIsInstance(node.ret, ast.NamedType)

    def test_unit_type_and_self_type(self) -> None:
        self.assertIsInstance(self._param_type("()"), ast.UnitType)
        self.assertIsInstance(self._param_type("ده"), ast.SelfType)

    def test_generic_instance_type(self) -> None:
        node = self._param_type("قاموس[نص، قايمة[ص٦٤]]")
        self.assertIsInstance(node, ast.NamedType)
        self.assertEqual(node.path, ["قاموس"])
        self.assertEqual(len(node.targs), 2)
        self.assertEqual(node.targs[1].path, ["قايمة"])

    def test_parenthesized_type_keeps_the_inner_node(self) -> None:
        node = self._param_type("[٨](*عقدة؟)")
        self.assertIsInstance(node, ast.ArrayType)
        self.assertIsInstance(node.inner, ast.OptionalType)

    def test_dotted_type_path(self) -> None:
        node = self._param_type("نظام.ملفات.ملف")
        self.assertEqual(node.path, ["نظام", "ملفات", "ملف"])


class TestTypeOrExpression(ParserCase):
    """Part 3 §7.3: which bracket items are parsed as types."""

    def test_bracket_item_starting_with_a_bracket_is_a_type(self) -> None:
        node = self.expr("@فسّر([]ثابت بايت، س)")
        self.assertIsInstance(node.args[0].value, ast.SliceType)
        self.assertIsInstance(node.args[1].value, ast.Ident)

    def test_star_const_is_a_type_but_bare_star_is_a_dereference(self) -> None:
        typed = self.expr("@حجم(*ثابت بايت)")
        self.assertIsInstance(typed.args[0].value, ast.PointerType)
        expression = self.expr("@حجم(*بايت)")
        self.assertIsInstance(expression.args[0].value, ast.Unary)

    def test_da_alone_in_brackets_is_the_self_type(self) -> None:
        node = self.expr("ق[ده]")
        self.assertIsInstance(node.index, ast.SelfType)

    def test_function_pointer_in_brackets(self) -> None:
        node = self.expr("ق[دالة(): فاضي]")
        self.assertIsInstance(node.index, ast.FnPtrType)

    def test_a_range_in_brackets_stays_an_index_over_a_range(self) -> None:
        node = self.expr("س[١..٤]")
        self.assertIsInstance(node, ast.Index)
        self.assertIsInstance(node.index, ast.Range)
        self.assertFalse(node.index.inclusive)

    def test_inclusive_slice_keeps_its_flag(self) -> None:
        node = self.expr("س[..=٣]")
        self.assertIsInstance(node.index, ast.Range)
        self.assertTrue(node.index.inclusive)
        self.assertIsNone(node.index.low)

    def test_open_slice_has_no_bounds(self) -> None:
        node = self.expr("س[..]")
        self.assertIsNone(node.index.low)
        self.assertIsNone(node.index.high)

    def test_the_parser_never_builds_a_slice_expression(self) -> None:
        """ARCHITECTURE §3.2.5: ``base[…]`` is always an :class:`ast.Index`."""
        module = self.module("دالة ف() { خلي أ = س[١..٤] ؛ خلي ب = س[..] }")
        self.assertEqual(
            [n for n in ast.walk(module) if isinstance(n, ast.SliceExpr)], []
        )

    def test_the_parser_never_builds_a_generic_instance(self) -> None:
        """ARCHITECTURE §3.2.5: the checker makes those, not the parser."""
        module = self.module("دالة ف() { خلي أ = قايمة[نص].جديد(مخ) }")
        self.assertEqual(
            [n for n in ast.walk(module) if isinstance(n, ast.GenericInstance)], []
        )


class TestStage1AndSubset(ParserCase):
    """ARCHITECTURE §3.2.9: precise messages instead of "unexpected token"."""

    def test_trait_declaration_is_stage_one(self) -> None:
        codes = self.codes("صفة مطبوع { دالة اطبع(ده) }\nدالة ف() { }")
        self.assertEqual(codes, ["stage1-feature"])

    def test_untagged_union_is_stage_one(self) -> None:
        self.assertEqual(self.codes("اتحاد خليط { أ: ص٦٤ }"), ["stage1-feature"])

    def test_ayy_in_a_type_is_stage_one(self) -> None:
        self.assertEqual(self.codes("دالة ف(س: أي مطبوع) { }"), ["stage1-feature"])

    def test_yakhod_capture_list_is_stage_one(self) -> None:
        self.assertEqual(
            self.codes("دالة ف() { دالة() ياخد(ع) { } }"), ["stage1-feature"]
        )

    def test_tuple_type_is_not_in_the_subset(self) -> None:
        self.assertEqual(self.codes("نوع س { أ: (ص٦٤، ص٣٢) }"), ["not-in-subset"])

    def test_tuple_pattern_is_not_in_the_subset(self) -> None:
        self.assertEqual(
            self.codes("دالة ف() { شوف ز { (أ، ب) يبقى ٠ } }"), ["not-in-subset"]
        )

    def test_a_declaration_recovers_after_a_stage_one_construct(self) -> None:
        module, bag, _map = self.parse("صفة س { }\nدالة ج() { }")
        self.assertEqual(len(module.decls), 1)
        self.assertEqual(module.decls[0].name, "ج")
        self.assertEqual(bag.error_count, 1)

    def test_named_and_default_arguments_parse_for_the_checker(self) -> None:
        module = self.module("دالة ف(ن: ص٣٢ = ٥) { ف(ن: ٣) }")
        self.assertIsInstance(module.decls[0].params[0].default, ast.IntLit)
        call = module.decls[0].body.stmts[0].expr
        self.assertEqual(call.args[0].name, "ن")

    def test_generic_bounds_parse_for_the_checker(self) -> None:
        module = self.module("دالة ف[ت: مقارن + متساوي]() { }")
        self.assertEqual(len(module.decls[0].generics[0].bounds), 2)

    def test_byte_and_c_strings_are_in_the_subset(self) -> None:
        module = self.module("دالة ف() { خلي أ = سي\"hi\" ؛ خلي ب = ب\"\\x89\" }")
        block = module.decls[0].body
        self.assertIsInstance(block.stmts[0].value, ast.CStringLit)
        self.assertIsInstance(block.stmts[1].value, ast.ByteStringLit)
        self.assertEqual(block.stmts[0].value.value, b"hi\x00")
        self.assertEqual(block.stmts[1].value.value, b"\x89")


class TestErrorRecovery(ParserCase):
    """ARCHITECTURE §3.2.1: record, resynchronize, never loop, no error nodes."""

    def test_a_broken_statement_does_not_lose_the_next_one(self) -> None:
        module, bag, _map = self.parse("دالة ف() { خلي س = ؛ اطبع(\"بعده\") }")
        block = module.decls[0].body
        self.assertEqual(len(block.stmts), 1)
        self.assertIsInstance(block.stmts[0], ast.ExprStmt)
        self.assertEqual(bag.error_count, 1)

    def test_a_broken_declaration_does_not_lose_the_next_one(self) -> None:
        module, bag, _map = self.parse("دالة ) { }\nدالة ج() { اطبع(\"ج\") }")
        self.assertEqual([d.name for d in module.decls], ["ج"])
        self.assertEqual(bag.error_count, 1)

    def test_a_stray_bracket_inside_a_block_is_reported_once(self) -> None:
        module, bag, _map = self.parse("دالة ف() { اطبع(\"أ\") ) اطبع(\"ب\") }")
        self.assertEqual(bag.codes(), ["unexpected-token"])
        self.assertEqual(len(module.decls), 1)

    def test_an_unclosed_block_reports_and_stops(self) -> None:
        module, bag, _map = self.parse("دالة ف() { اطبع(\"أ\")")
        self.assertIn("unterminated", bag.codes())
        self.assertEqual(len(module.decls), 1)

    def test_a_missing_field_colon_is_reported(self) -> None:
        module, bag, _map = self.parse("نوع س { أ ص٦٤ }\nدالة ج() { }")
        self.assertEqual(bag.codes(), ["expected-token"])
        self.assertEqual([d.name for d in module.decls], ["س", "ج"])

    def test_a_missing_3ala_in_tabbaq_is_reported(self) -> None:
        self.assertEqual(self.codes("طبّق نقطة { }"), ["expected-token"])

    def test_chained_comparisons_are_rejected(self) -> None:
        _module, bag, _map = self.parse("دالة ف() { أ < ب < ج }")
        self.assertEqual(bag.codes(), ["unexpected-token"])
        self.assertIn("بتتسلسل", bag.diagnostics[0].notes[0])

    def test_chained_ranges_are_rejected(self) -> None:
        _module, bag, _map = self.parse("دالة ف() { خلي س = ١..٢..٣ }")
        self.assertEqual(bag.codes(), ["unexpected-token"])

    def test_an_empty_bracket_group_is_reported(self) -> None:
        self.assertEqual(self.codes("دالة ف() { ق[] }"), ["expected-token"])

    def test_walla_at_the_top_level_of_an_index_needs_parentheses(self) -> None:
        codes = self.codes("دالة ف() { ق[س والا ٠] }")
        self.assertIn("expected-token", codes)

    def test_a_keyword_used_as_a_name_names_the_keyword(self) -> None:
        _module, bag, _map = self.parse("دالة ف() { خلي و = ٥ }")
        self.assertEqual(bag.codes()[0], "reserved-word")
        self.assertIn("«و»", bag.diagnostics[0].message)

    def test_every_diagnostic_has_a_span_and_a_code(self) -> None:
        _module, bag, _map = self.parse("دالة ) { }\nنوع س { أ ص٦٤ }\nطبّق نقطة { }")
        self.assertGreaterEqual(bag.error_count, 3)
        for diagnostic in bag:
            self.assertIsNotNone(diagnostic.span)
            self.assertNotEqual(diagnostic.code, "")
            self.assertTrue(diagnostic.message)

    def test_garbage_terminates(self) -> None:
        """Pathological input must still finish and yield a Module."""
        for text in (
            "{ } ) ] } ( [ {",
            "دالة",
            "دالة ف(",
            "نوع",
            "طبّق",
            "شوف",
            "لو",
            "خلي",
            "بره {",
            "دالة ف() { شوف س { يبقى } }",
            "دالة ف() { لكل في { } }",
            "@",
            "@اسم(",
            "هات من",
        ):
            with self.subTest(text=text):
                module, bag, _map = self.parse(text)
                self.assertIsInstance(module, ast.Module)
                self.assertGreater(bag.error_count, 0)

    def test_the_error_limit_is_honoured(self) -> None:
        source_map = SourceMap()
        source = source_map.add("اختبار.عين", "دالة )\n" * 50)
        bag = DiagnosticBag(limit=10)
        parse(lex(source, bag), source, bag)
        self.assertEqual(bag.error_count, 10)
        self.assertTrue(bag.truncated)


class TestSpans(ParserCase):
    """ARCHITECTURE §3.2.2 and §3.2.3."""

    def text_of(self, node: ast.Node, source_map: SourceMap) -> str:
        return source_map.text_of(node.span)

    def test_a_declaration_span_covers_its_attributes(self) -> None:
        text = "@مدمج عام دالة انسخ(ن: مقاس)"
        module, _bag, source_map = self.parse(text)
        self.assertEqual(self.text_of(module.decls[0], source_map), text)

    def test_a_function_span_covers_its_body(self) -> None:
        text = "دالة ف() { اطبع(\"أ\") }"
        module, _bag, source_map = self.parse(text)
        self.assertEqual(self.text_of(module.decls[0], source_map), text)

    def test_name_span_points_at_the_original_spelling(self) -> None:
        module, _bag, source_map = self.parse("دالة رجعنا_تاني() { }")
        decl = module.decls[0]
        self.assertEqual(source_map.text_of(decl.name_span), "رجعنا_تاني")

    def test_names_are_folded_keys(self) -> None:
        module, _bag, source_map = self.parse("دالة ابدأ() { خلي ص٣٢_ = ٥ }")
        self.assertEqual(module.decls[0].name, "ابدا")
        binding = module.decls[0].body.stmts[0].binds[0]
        self.assertEqual(binding.name, "ص32_")

    def test_module_span_covers_the_whole_file(self) -> None:
        text = "دالة ف() { }\n"
        module, _bag, _map = self.parse(text)
        self.assertEqual(module.span, Span(module.span.file_id, 0, len(text)))

    def test_binary_span_covers_both_operands(self) -> None:
        source_map = SourceMap()
        source = source_map.add("اختبار.عين", "أ + ب * ج")
        bag = DiagnosticBag()
        node = parse_expr_fragment(lex(source, bag), bag)
        self.assertEqual(source_map.text_of(node.span), "أ + ب * ج")
        self.assertEqual(source_map.text_of(node.right.span), "ب * ج")

    def test_interpolation_part_spans_point_into_the_real_file(self) -> None:
        text = "دالة ف() { اطبع(\"عدد {ن + ١} خلاص\") }"
        module, _bag, source_map = self.parse(text)
        parts = [n for n in ast.walk(module) if isinstance(n, ast.InterpPart)]
        self.assertEqual(len(parts), 1)
        self.assertEqual(source_map.text_of(parts[0].span), "ن + ١")
        self.assertEqual(source_map.text_of(parts[0].expr.span), "ن + ١")

    def test_a_format_specification_is_recorded(self) -> None:
        module = self.module("دالة ف() { اطبع(\"{ن:x}\") }")
        parts = [n for n in ast.walk(module) if isinstance(n, ast.InterpPart)]
        self.assertEqual(parts[0].format_spec, "x")

    def test_nested_strings_inside_a_hole_parse(self) -> None:
        module = self.module("دالة ف() { اطبع(\"{أثر(\"أ\"، غلط) و ب}\") }")
        parts = [n for n in ast.walk(module) if isinstance(n, ast.InterpPart)]
        self.assertEqual(len(parts), 1)
        self.assertIsInstance(parts[0].expr, ast.Binary)

    def test_an_if_expression_inside_a_hole_parses(self) -> None:
        module = self.module("دالة ف() { اطبع(\"{(لو د { \"زوجي\" } والا { \"فردي\" })}\") }")
        parts = [n for n in ast.walk(module) if isinstance(n, ast.InterpPart)]
        self.assertIsInstance(parts[0].expr, ast.Paren)
        self.assertIsInstance(parts[0].expr.inner, ast.If)


class TestPublicApi(ParserCase):
    """The signatures ARCHITECTURE §2 promises."""

    def test_parse_always_returns_a_module(self) -> None:
        module, _bag, _map = self.parse("")
        self.assertIsInstance(module, ast.Module)
        self.assertEqual(module.decls, [])
        self.assertEqual(module.imports, [])

    def test_module_path_comes_from_the_source_file(self) -> None:
        source_map = SourceMap()
        source = source_map.add("نظام/ملفات.عين", "دالة ف() { }", "نظام.ملفات")
        bag = DiagnosticBag()
        module = parse(lex(source, bag), source, bag)
        self.assertEqual(module.path, "نظام.ملفات")

    def test_parse_expr_fragment_returns_an_expression(self) -> None:
        source_map = SourceMap()
        source = source_map.add("اختبار.عين", "أ.ب(ج)؟")
        bag = DiagnosticBag()
        node = parse_expr_fragment(lex(source, bag), bag)
        self.assertIsInstance(node, ast.Propagate)
        self.assertEqual(bag.diagnostics, [])

    def test_parse_expr_fragment_recovers_from_an_empty_fragment(self) -> None:
        bag = DiagnosticBag()
        node = parse_expr_fragment(lex(SourceMap().add("t.عين", ""), bag), bag)
        self.assertIsInstance(node, ast.Expr)
        self.assertGreater(bag.error_count, 0)

    def test_parse_file_reads_lexes_and_parses(self) -> None:
        path = os.path.join(PROGRAMS, "01_hello.عين")
        module, bag = parse_file(path)
        self.assertEqual(bag.error_count, 0)
        self.assertEqual([d.name for d in module.decls], ["ابدا"])

    def test_parse_file_joins_an_existing_compilation(self) -> None:
        source_map = SourceMap()
        bag = DiagnosticBag()
        first, _ = parse_file(
            os.path.join(PROGRAMS, "01_hello.عين"), source_map=source_map, diags=bag
        )
        second, _ = parse_file(
            os.path.join(PROGRAMS, "09_while.عين"), source_map=source_map, diags=bag
        )
        self.assertEqual(len(source_map), 2)
        self.assertNotEqual(first.span.file_id, second.span.file_id)
        self.assertEqual(bag.error_count, 0)


def _source_files(root: str) -> list[str]:
    found: list[str] = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in sorted(filenames):
            if name.endswith(".عين") or name.endswith(".ain"):
                found.append(os.path.join(dirpath, name))
    return sorted(found)


#: Diagnostic codes the lexer and the parser produce.  A golden program whose
#: header declares one of these is *meant* not to parse (it pins a front-end
#: rejection), so it is not part of the "everything parses" corpus.
FRONT_END_CODES = frozenset(
    {
        "lex",
        "unexpected-token",
        "expected-token",
        "reserved-word",
        "persian-digits",
        "unterminated",
        "empty-identifier",
        "invalid-identifier",
        "bad-number",
        "bad-escape",
    }
)

#: The golden header directive for an expected compile error
#: (``tests/programs/README.md``); the prefix is exact.
D_ERROR = "// خطأ: "


def _declared_error_codes(path: str) -> set[str]:
    """The ``// خطأ:`` codes a golden program's header declares."""
    codes: set[str] = set()
    with io.open(path, "r", encoding="utf-8") as handle:
        for raw in handle:
            stripped = raw.strip()
            if not stripped:
                continue
            if not stripped.startswith("//"):
                break
            if raw.startswith(D_ERROR):
                codes.add(raw[len(D_ERROR) :].strip())
    return codes


#: Library files the parser is *expected* to reject.  It was
#: ``مكتبة٠/نظام/ويندوز.عين``, which used the reserved keyword «و» (logical and)
#: as a local name in ``فك_وحدات`` -- Part 2 §2.2 forbids that ("the 41 keywords
#: cannot be used as identifiers anywhere").  The checker stage renamed the
#: local to ``وحدة`` and the set is now empty, which is what
#: :meth:`TestCorpus.test_the_known_ungrammatical_file_is_still_only_that_one`
#: now asserts.
KNOWN_UNGRAMMATICAL: set[str] = set()


class TestCorpus(ParserCase):
    """Every golden program and every prelude file must parse."""

    def test_the_corpus_is_not_empty(self) -> None:
        self.assertGreater(len(_source_files(PROGRAMS)), 40)
        self.assertGreater(len(_source_files(LIBRARY)), 8)

    def parse_path(self, path: str) -> tuple[ast.Module, DiagnosticBag, SourceMap]:
        source_map = SourceMap()
        source = source_map.load(path)
        bag = DiagnosticBag()
        module = parse(lex(source, bag), source, bag)
        return module, bag, source_map

    def test_every_golden_program_parses(self) -> None:
        for path in _source_files(PROGRAMS):
            if _declared_error_codes(path) & FRONT_END_CODES:
                continue  # pins a lexer/parser rejection, on purpose
            with self.subTest(program=os.path.relpath(path, PROGRAMS)):
                module, bag, source_map = self.parse_path(path)
                self.assertEqual(
                    bag.error_count, 0, msg="\n" + bag.render_all(source_map)
                )
                self.assertEqual(bag.warning_count, 0)
                self.assertGreater(len(module.decls), 0)
                self.check_invariants(module, source_map)

    def test_every_prelude_file_parses(self) -> None:
        for path in _source_files(LIBRARY):
            relative = os.path.relpath(path, LIBRARY)
            if relative in KNOWN_UNGRAMMATICAL:
                continue
            with self.subTest(library=relative):
                module, bag, source_map = self.parse_path(path)
                self.assertEqual(
                    bag.error_count, 0, msg="\n" + bag.render_all(source_map)
                )
                self.assertGreater(len(module.decls), 0)
                self.check_invariants(module, source_map)

    def test_the_known_ungrammatical_file_is_still_only_that_one(self) -> None:
        """A regression guard: every file in the set must still fail that way.

        The set is empty now that ``نظام/ويندوز.عين`` no longer names a local
        «و»; the loop keeps working if one is ever added back.
        """
        for path in _source_files(LIBRARY):
            relative = os.path.relpath(path, LIBRARY)
            if relative not in KNOWN_UNGRAMMATICAL:
                continue
            _module, bag, _map = self.parse_path(path)
            self.assertEqual(bag.codes()[0], "reserved-word")

    def test_no_prelude_file_uses_a_keyword_as_a_name(self) -> None:
        """Regression: «خلي و = …» in ``نظام/ويندوز.عين`` (fixed with the checker)."""
        for path in _source_files(LIBRARY):
            with self.subTest(library=os.path.relpath(path, LIBRARY)):
                _module, bag, source_map = self.parse_path(path)
                self.assertNotIn(
                    "reserved-word",
                    bag.codes(),
                    msg=bag.render_all(source_map),
                )

    def test_the_corpus_uses_every_declaration_node(self) -> None:
        seen: set[str] = set()
        for path in _source_files(PROGRAMS) + _source_files(LIBRARY):
            module, _bag, _map = self.parse_path(path)
            for node in ast.walk(module):
                seen.add(type(node).__name__)
        for name in (
            "FnDecl",
            "TypeDecl",
            "UnionDecl",
            # AliasDecl (نوع أ = ب) is not used anywhere in the corpus yet; it
            # has its own golden above.
            "ImplDecl",
            "ConstDecl",
            "GlobalDecl",
            "ExternBlock",
            "Import",
            "Attribute",
            "GenericParam",
            "Variant",
            "VariantField",
            "FieldDecl",
        ):
            self.assertIn(name, seen)

    def test_the_corpus_uses_every_statement_and_pattern_node(self) -> None:
        seen: set[str] = set()
        for path in _source_files(PROGRAMS) + _source_files(LIBRARY):
            module, _bag, _map = self.parse_path(path)
            for node in ast.walk(module):
                seen.add(type(node).__name__)
        for name in (
            "Let",
            "Var",
            "Assign",
            "Return",
            "Break",
            "Continue",
            "Defer",
            "ExprCond",
            "BindCond",
            "While",
            "Until",
            "ForEach",
            "ExprStmt",
            "WildcardPat",
            "NonePat",
            "LiteralPat",
            "RangePat",
            "BindingPat",
            "SomePat",
            "VariantPat",
            "PatField",
        ):
            self.assertIn(name, seen)

    def test_the_corpus_uses_every_expression_node_of_the_subset(self) -> None:
        seen: set[str] = set()
        for path in _source_files(PROGRAMS) + _source_files(LIBRARY):
            module, _bag, _map = self.parse_path(path)
            for node in ast.walk(module):
                seen.add(type(node).__name__)
        for name in (
            "IntLit",
            "FloatLit",
            "StringLit",
            "InterpolatedString",
            "InterpPart",
            "CharLit",
            "ByteLit",
            "BoolLit",
            "NoneLit",
            "Ident",
            "SelfExpr",
            "StructLit",
            "FieldInit",
            "ArrayLit",
            "ArrayRepeat",
            "Paren",
            "Unary",
            "Binary",
            "Cast",
            "Call",
            "Arg",
            "Index",
            "Field",
            "Propagate",
            "CatchBinding",
            "OrElse",
            "Intrinsic",
            "Block",
            "If",
            "IfBranch",
            "Arm",
            "Match",
            "Loop",
            "UnsafeBlock",
            "Range",
        ):
            self.assertIn(name, seen)


if __name__ == "__main__":  # pragma: no cover - convenience
    unittest.main()
