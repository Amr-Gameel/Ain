"""AST → IR, checked through ``--اطبع_التمثيل`` (M8, decision D-19).

The IR is the layer that lets arm64 and x64 share everything above instruction
selection.  ``مترجم/اختبارات/52_تمثيل.عين`` and ``53_خفض_تحكم.عين`` cover the
data structure and the lowering pass on hand-built trees; this covers the part
that cannot be hand-built -- turning a **real checked program** into IR, which
needs the checker's name resolution and types.

What makes this testable at all is that the builder **counts what it does not
understand and names the first one**.  A builder that quietly emitted an empty
node for an unhandled construct would produce IR that looks plausible and is
missing a statement, and the loss would surface much later as wrong code.  So
the strongest assertion here is not on the tree shape -- it is
``عقد ما اتعرفتش: 0``.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_spec_samples import stage0_build  # noqa: E402

STAGE1 = os.path.join(PROJECT, "مترجم")
ENTRY = os.path.join(STAGE1, "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
NEWLINE = chr(10)

#: A loop, an accumulator, a comparison, a call and an ``if`` -- every
#: construct the builder claims to handle, and nothing it does not.
SOURCE = """
دالة اجمع(ن: ص٦٤): ص٦٤ {
    حط مجموع: ص٦٤ = ٠
    حط ي: ص٦٤ = ٠
    طول ما ي < ن {
        مجموع = مجموع + ي
        ي = ي + ١
    }
    رجّع مجموع
}

دالة ابدأ() {
    حط ن = اجمع(١٠)
    لو ن > ٠ { ن = ٠ }
}
"""

UNKNOWN = re.compile(r"؛ عقد ما اتعرفتش: (\d+)")
STRAY = re.compile(r"؛ قفزات تايهة: (\d+)")
ABOVE = re.compile(r"؛ عمليات فوق مستواها: (\d+)")


#: Programs the IR path can compile end to end today.  Each one must behave
#: **identically** whether the body came from the AST or from the IR -- same
#: stdout, same exit code.  Behaviour, not bytes: the IR path deliberately
#: emits fewer instructions (10 against 15 on a trivial function), so byte
#: equality would mean forcing the redundant spills back in.
SAME_EITHER_WAY = {
    "ثابت": """
دالة ابدأ(): ص٣٢ {
    حط س: ص٣٢ = ٤٢
    رجّع س
}
""",
    "حساب": """
دالة ابدأ(): ص٣٢ {
    حط أ: ص٣٢ = ١٠
    حط ب: ص٣٢ = ٣
    حط ج: ص٣٢ = أ * ب
    حط د: ص٣٢ = ج - ٨
    لو د > ٥٠ { رجّع ١ }
    رجّع د
}
""",
    "حلقة": """
دالة ابدأ(): ص٣٢ {
    حط مجموع: ص٣٢ = ٠
    حط ي: ص٣٢ = ٠
    طول ما ي < ١٠ {
        مجموع = مجموع + ي
        ي = ي + ١
    }
    رجّع مجموع
}
""",
    "نداءات": """
دالة زود(أ: ص٣٢، ب: ص٣٢): ص٣٢ { رجّع أ + ب }

دالة مضاعف(ن: ص٣٢): ص٣٢ { رجّع زود(ن، ن) }

دالة تراكم(ن: ص٣٢): ص٣٢ {
    حط مجموع: ص٣٢ = ٠
    حط ي: ص٣٢ = ٠
    طول ما ي < ن {
        مجموع = زود(مجموع، مضاعف(ي))
        ي = ي + ١
    }
    رجّع مجموع
}

دالة ابدأ(): ص٣٢ { رجّع تراكم(٧) }
""",
    # عين traps on overflow (Part 4 §4).  The trap index has to travel in the
    # IR: without it the selector would emit a bare ``add`` and the program
    # would carry on with a wrapped value -- a change in meaning, in silence.
    "فيضان": """
دالة ابدأ(): ص٣٢ {
    حط أ: ص٣٢ = ٢٠٠٠٠٠٠٠٠٠
    حط ب: ص٣٢ = أ + أ
    رجّع ب
}
""",
    # A bool literal keeps its value in an AST *flag*, not in ``العدد``.  The
    # builder read ``العدد`` -- zero for both -- so ``صح`` compiled to false
    # and ``طول ما صح`` never ran once.  Nothing was reported: the node was
    # recognised, just read wrong.  Exit code 7 against 0.
    "منطقي": """
دالة ابدأ(): ص٣٢ {
    حط عد: ص٣٢ = ٠
    طول ما صح {
        عد = عد + ١
        لو عد == ٧ { اخرج }
    }
    لو غلط { رجّع ٩٩ }
    رجّع عد
}
""",
    # ``اخرج الخارجية`` from inside a nested loop.  The builder dropped the
    # label and the lowering always jumped to the innermost loop, so this
    # returned 0 instead of 3 -- with ``عقد ما اتعرفتش: 0`` printed.  The
    # label now travels as a number on the node and the lowering matches it.
    "لافتة_حلقة": """
دالة ابدأ(): ص٣٢ {
    حط عد: ص٣٢ = ٠
    الخارجية: طول ما صح {
        حط ي: ص٣٢ = ٠
        طول ما ي < ١٠ {
            عد = عد + ١
            لو ي == ٢ { اخرج الخارجية }
            ي = ي + ١
        }
        عد = عد + ١٠٠
    }
    رجّع عد
}
""",
    # ``و`` and ``أو`` short-circuit (Part 4 §4): the right side is not
    # evaluated at all once the left decides it.  The dividing-by-zero right
    # sides are the oracle -- an implementation that evaluated them would
    # trap, not merely return a different number.  They also proved that
    # ``لو``'s *condition* was never being lowered: it reached instruction
    # selection as a ``و_منطقي``, far from its cause.
    "تقصير": """
دالة ابدأ(): ص٣٢ {
    حط ص_: ص٣٢ = ٠
    حط ن: ص٣٢ = ٠
    لو ص_ ≠ ٠ و ١٠ / ص_ > ٢ { ن += ١ }
    لو ص_ == ٠ أو ١٠ / ص_ > ٢ { ن += ٢ }
    حط أ: منطقي = صح و غلط
    حط ب: منطقي = غلط أو صح
    لو مش أ { ن += ٤ }
    لو ب { ن += ٨ }
    رجّع ن
}
""",
    # Bitwise operators, compound assignment, ``على مسؤوليتي``, ``لحد ما``,
    # ``لف`` and casts -- one batch, checked as one program.
    "دفعة": """
دالة ابدأ(): ص٣٢ {
    حط أ: ص٣٢ = ٦
    أ += ٥
    أ -= ١
    أ *= ٣
    أ /= ٢
    أ |= ١
    أ &= ٦٣
    أ ^= ٤
    أ <<= ١
    أ >>= ٢
    حط ب: ص٣٢ = (أ & ١٢) | ٣
    ب = (ب ^ ١) << ٢ >> ١
    على مسؤوليتي { ب += ١ }
    حط ج: ص٣٢ = ٠
    لحد ما ج >= ٤ { ج += ١ }
    حط د: ص٣٢ = ٠
    لف {
        د += ١
        لو د == ٣ { اخرج }
    }
    حط ه: ص٦٤ = ٣٠٠
    حط و_: ص٣٢ = ((ه % ١٠٠) زي ص٨) زي ص٣٢
    رجّع أ + ب + ج + د + و_ + (-٢) + (~٣ + ٤)
}
""",
    # Structs, fields, and assignment into a field.  A field at offset 0 has
    # the *same address* as its containing slot, so the selector's local
    # fast path loaded the whole struct as if it were the field's type.
    "هياكل": """
نوع نقطة { س: ص٣٢ ، ص_: ص٣٢ }
نوع خط { بداية: نقطة ، نهاية: نقطة }

دالة ابدأ(): ص٣٢ {
    حط ن = نقطة { س: ٣، ص_: ٤ }
    ن.س = ن.س + ١٠
    ن.ص_ += ٥
    حط خ = خط { بداية: ن، نهاية: نقطة { س: ١، ص_: ٢ } }
    خ.نهاية.س = خ.بداية.س + خ.نهاية.ص_
    رجّع خ.نهاية.س + ن.ص_
}
""",
    # Arrays: literals, indexing, indexing a struct element, and ``&م[٠]``.
    "فهرسة": """
نوع خانة { أ: ص٣٢ ، ب: ص٣٢ }

دالة ابدأ(): ص٣٢ {
    حط م: [٥]ص٣٢ = [١، ٢، ٣، ٤، ٥]
    حط مج: ص٣٢ = ٠
    حط ي: مقاس = ٠
    طول ما ي < ٥ {
        مج += م[ي]
        ي += ١
    }
    م[٢] = ١٠٠
    مج += م[٢]
    حط ه: [٣]خانة = [خانة{أ:١،ب:٢}، خانة{أ:٣،ب:٤}، خانة{أ:٥،ب:٦}]
    ه[١].أ = ٢٠
    مج += ه[١].أ + ه[٢].ب
    خلي ر = &م[٠]
    مج += *ر
    رجّع مج
}
""",
    # Bounds checks are part of what indexing *means* (Part 4 §6), not an
    # optimisation to be skipped.  Both paths must trap, in the same place.
    "حدود": """
دالة ابدأ(): ص٣٢ {
    حط م: [٣]ص٣٢ = [١، ٢، ٣]
    حط ي: مقاس = ٥
    رجّع م[ي]
}
""",
    # A method call passes its receiver as argument zero.  The receiver lives
    # in the *resolution*, not in the argument list, so a builder that read
    # only the argument list dropped it -- and reported nothing.  This
    # returned 3469613369 instead of 12.
    #
    # It also covers a typed dereference: ``&ده`` is a reference, and the
    # load that unwraps it had no type, so the selector emitted nothing for
    # it and read the reference's own bytes as the integer.
    "طرق": """
نوع عدّاد { القيمة: ص٣٢ }

طبّق على عدّاد {
    دالة زود(&ده، كام: ص٣٢) { ده.القيمة += كام }
    دالة اقرا(ده): ص٣٢ { رجّع ده.القيمة }
}

دالة ابدأ(): ص٣٢ {
    حط ع = عدّاد { القيمة: ٧ }
    ع.زود(٥)
    رجّع ع.اقرا()
}
""",
    # Enum variants, and a function used as a value then called indirectly.
    # Comparing two unions compares tags -- and the selector was passing the
    # *result* type (منطقي, one byte) as the operand type, so every union
    # comparison was decided on a single byte.
    "احتمالات": """
نوع لون { يا أحمر = ١ يا أخضر = ٢ يا أزرق = ٤ }

دالة زود(أ: ص٣٢): ص٣٢ { رجّع أ + ١ }

دالة ابدأ(): ص٣٢ {
    حط ل = لون.أخضر
    حط ن: ص٣٢ = ٠
    لو ل == لون.أخضر { ن += ١٠ }
    لو ل == لون.أحمر { ن += ١٠٠ }
    ل = لون.أزرق
    لو ل == لون.أزرق { ن += ٥ }
    خلي د = زود
    ن = د(ن)
    رجّع ن
}
""",
    # Arguments are stored at the *parameter's* width, not the expression's.
    "وسايط": """
دالة كبير(أ: ص٦٤، ب: ص٦٤): ص٦٤ { رجّع أ * ١٠٠٠ + ب }
دالة صغير(أ: ص٨): ص٣٢ { رجّع (أ زي ص٣٢) + ١ }

دالة ابدأ(): ص٣٢ {
    حط س: ص٣٢ = ٧
    حط ن = كبير(س زي ص٦٤، ٣)
    حط ب: ص٨ = ٥
    ن += (صغير(ب) زي ص٦٤)
    رجّع (ن % ١٠٠٠٠) زي ص٣٢
}
""",
    # ``كمّل الصفوف`` has to reach the *outer* loop's start, not the inner
    # one's -- the mirror of the break case, and a different label on the
    # lowering side (``البداية`` not ``النهاية``).
    "لافتة_تكملة": """
دالة ابدأ(): ص٣٢ {
    حط عد: ص٣٢ = ٠
    حط صف: ص٣٢ = ٠
    الصفوف: طول ما صف < ٣ {
        صف = صف + ١
        حط عمود: ص٣٢ = ٠
        طول ما عمود < ٣ {
            عمود = عمود + ١
            لو عمود == ٢ { كمّل الصفوف }
            عد = عد + ١
        }
        عد = عد + ٥٠
    }
    رجّع عد
}
""",
    # A branch's value is not the same type as the ``لو`` it belongs to.  In
    # ``دالة(): فاضي والا غلطي { لو ش { ف() } والا { ج() } }`` each branch is
    # ``فاضي`` and the ``لو`` is a result, so the value has to be wrapped in
    # ``تمام`` *inside* each branch.  The builder wrapped nothing, and the
    # selector then read the callee's ``x0`` as the address of the returned
    # aggregate: a segfault in a program that compiles clean, with no unknown
    # node to point at it.  The same hole was in the body tail
    # (``دالة ف(): ت = تعبير``) and in ``على مسؤوليتي``.
    "لف_القيمة": """
نوع غلطي { كود: ص٣٢ }

دالة ش(ي: ص٣٢) { اطبع("ش {ي}") }

دالة ف(أ: ص٣٢): فاضي والا غلطي {
    لو أ > ٠ { ش(١) } والا { ش(٢) }
}

دالة ج(أ: ص٣٢): فاضي والا غلطي = ش(أ)

دالة ح(): فاضي والا غلطي {
    على مسؤوليتي { ش(٤) }
}

دالة ك(أ: ص٣٢): ص٣٢؟ {
    لو أ > ٠ { أ * ٢ } والا { مفيش }
}

دالة ابدأ(): ص٣٢ {
    حط ن: ص٣٢ = ٠
    ف(١) والا |غ| { ن += غ.كود }
    ف(٠ - ١) والا |غ| { ن += غ.كود }
    ج(٣) والا |غ| { ن += غ.كود }
    ح() والا |غ| { ن += غ.كود }
    ن += ك(٥) والا ٩٩
    ن += ك(٠ - ٥) والا ٩٩
    رجّع ن
}
""",
    # Five gaps that all looked like "unsupported", and one that did not look
    # like anything: a ``شوف`` arm whose body is a bare call; ``لف`` with a
    # value out of ``اخرج ق``; ``م[فين()] += ٥`` (the target must be computed
    # once -- the ``فين`` line proves it); ``+|``; ``[٧؛ ١٢]`` past the
    # unrolling limit.  And the silent one: the ``والا`` branch here ends in a
    # loop, so the block has no trailing expression -- the builder read that
    # as "could not build" and dropped the whole ``لو``, leaving a function
    # that returned success and printed nothing, with no unknown node
    # reported.  A block that ends in a statement has the value ``فاضي``.
    "لف_وفجوات": """
نوع لون { يا أحمر يا أزرق }

دالة ش(ي: ص٣٢) { اطبع("ش {ي}") }

دالة فين(): مقاس {
    اطبع("فين")
    رجّع ٢
}

دالة ف(شرط: منطقي): فاضي والا نص {
    لو شرط {
        اطبع("أ")
    } والا {
        حط ي: مقاس = ٠
        طول ما ي < ٣ {
            اطبع("ب")
            ي += ١
        }
    }
}

دالة ابدأ(): ص٣٢ {
    ف(صح) والا |غ| { اطبع(غ) }
    ف(غلط) والا |غ| { اطبع(غ) }

    خلي ل = لون.أزرق
    شوف ل {
        أحمر يبقى ش(١)
        أزرق يبقى ش(٢)
    }

    حط ك: ص٣٢ = ٠
    خلي ناتج = لف {
        ك += ١
        لو ك == ٣ { اخرج ك * ١٠ }
    }

    حط م: [١٢]ص٣٢ = [٧؛ ١٢]
    م[فين()] += ٥
    حط مج: ص٣٢ = ٠
    حط ي: مقاس = ٠
    طول ما ي < ١٢ {
        مج = مج +| م[ي]
        ي += ١
    }
    رجّع ناتج + مج
}
""",
    # ``بعدين`` in a body whose last statement is an expression was registered
    # and never emitted: ``دالة ف(): ص٣٢ { بعدين اطبع("خ") ؛ ٣ }`` returned 3
    # and printed nothing.  ``ابن_كتلة_بقيمة`` opens no defer frame, so the
    # body path has to open one itself.  And ``بعدين لو مشكلة`` is a *runtime*
    # test on the tag of the value being returned (Part 4 §20), so the defer
    # list is built twice and a branch picks -- except on the ``؟`` path,
    # which is known to be carrying an error.
    "بعدين": """
نوع غلطي { يا صغيرة }

دالة قيمة(): ص٣٢ {
    بعدين اطبع("بعدين قيمة")
    ٣
}

دالة فرعين(ن: ص٣٢): ص٣٢ {
    بعدين اطبع("بعدين فرعين")
    لو ن > ٠ { اطبع("موجب") ؛ ١ } والا { اطبع("سالب") ؛ ٢ }
}

دالة تخطي(ن: ص٣٢): ص٣٢ والا غلطي {
    لو ن == ٠ { رجّع مشكلة(غلطي.صغيرة) }
    رجّع تمام(ن)
}

دالة بمشكلة(ن: ص٣٢): ص٣٢ والا غلطي {
    بعدين اطبع("بعدين عادي")
    بعدين لو مشكلة اطبع("بعدين لو مشكلة")
    خلي ق = تخطي(ن)؟
    رجّع تمام(ق + ١)
}

دالة ابدأ(): ص٣٢ {
    حط ن: ص٣٢ = قيمة() + فرعين(١) + فرعين(٠ - ١)
    اطبع("---")
    ن += بمشكلة(٧) والا ٥٠
    اطبع("---")
    ن += بمشكلة(٠) والا ٥٠
    رجّع ن
}
""",
    # A default method in a trait, called on a trait object.  Inside
    # ``مرتين``, ``ده`` is taken by reference -- an 8-byte pointer *to* the
    # 16-byte ``{data, table}`` object, not the object itself.  The builder
    # materialised it as if it were the object: the pointer landed in the
    # first half of a 16-byte slot, the table was read from the second half
    # nobody wrote, and the call jumped to garbage.  The AST path returns 23;
    # the IR path segfaulted.  In the stage-1 library this is the first
    # allocation of every program -- ``احجز[ت]`` on ``&أي مخصص`` -- which is
    # why the corpus run against ``مكتبة٠`` never saw it.
    "مستقبل_بمرجع": """
صفة عدّاد {
    دالة خطوة(&ده): ص٣٢

    دالة مرتين(&ده): ص٣٢ {
        رجّع ده.خطوة() + ده.خطوة()
    }
}

نوع بسيط { ق: ص٣٢ }

طبّق عدّاد على بسيط {
    دالة خطوة(&ده): ص٣٢ {
        ده.ق += ١
        رجّع ده.ق
    }
}

دالة شغّل(ع: &أي عدّاد): ص٣٢ {
    رجّع ع.مرتين()
}

دالة ابدأ(): ص٣٢ {
    حط ب = بسيط { ق: ١٠ }
    رجّع شغّل(&ب)
}
""",
}


class SelectedFromIR(unittest.TestCase):
    """``--من_التمثيل``: the body is generated from the IR, not the AST."""

    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-select-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم: %s" % text)
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build_and_run(self, name: str, source: str, from_ir: bool):
        """``(exit code, stdout)``; asserts the build actually produced a file.

        The output path is removed first.  Without that, a failed build leaves
        the previous program in place and the runner reports *its* result --
        which looked like a pass while the compile had actually failed.
        """
        assert self._exe and self._tmp
        src = os.path.join(self._tmp.name, name + ".عين")
        out = os.path.join(self._tmp.name, name + ("-ir" if from_ir else "") + ".exe")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(source)
        if os.path.exists(out):
            os.remove(out)
        argv = [self._exe, "ابني", src, "--مكتبة", LIBRARY, "--من_غير_مكتبة",
                "--ناتج", out]
        if from_ir:
            argv.append("--من_التمثيل")
        built = subprocess.run(argv, capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(
            built.returncode, 0,
            "الترجمة وقعت (%s): %s"
            % (name, built.stderr.decode("utf-8", "replace")),
        )
        self.assertTrue(os.path.exists(out), "مفيش ملف ناتج (%s)" % name)
        ran = subprocess.run([out], capture_output=True, timeout=60)
        return ran.returncode, ran.stdout

    def test_the_ir_path_behaves_exactly_like_the_ast_path(self) -> None:
        for name, source in SAME_EITHER_WAY.items():
            with self.subTest(name):
                plain = self.build_and_run(name, source, False)
                from_ir = self.build_and_run(name, source, True)
                self.assertEqual(from_ir, plain, "‏%s اختلف" % name)

    def test_the_ir_path_refuses_what_it_cannot_select(self) -> None:
        """An unsupported construct is a compile error, not wrong code.

        A selector that quietly emitted nothing would produce a program that
        runs and returns a wrong answer -- far worse than one that refuses to
        build.  That is not hypothetical here: an earlier version returned a
        union in ``x0`` alone, so a program whose entry point failed exited
        with the right code and printed no error at all.

        **This test is expected to fail as coverage grows**, and that is the
        point of it: when the construct it names starts working, retarget it
        at something still unsupported rather than deleting it.  It has been
        retargeted eight times -- a direct call, ``اطبع``, floats, plain
        ``بعدين``, ``بعدين لو مشكلة``, a call through a trait object, a
        closure, a tuple -- and once retired, wrongly: the corpus it relied on
        built only against the frozen library, so "nothing left to refuse" was
        true of the stage-0 language and false of the stage-1 one.

        The current target is a conditional binding used as a **value**:
        ``خلي أ = لو فيه س = ف() { س } والا { ٠ }``.  No program in either
        corpus uses that shape, which is exactly why it is worth a test: a
        clean corpus says nothing about constructs the corpus never writes.
        It was found by probing the builder's remaining refusal messages one
        by one after the corpus came back with zero refusals.
        """
        assert self._exe and self._tmp
        src = os.path.join(self._tmp.name, "لو_فيه_بقيمة.عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write("دالة ف(ش: منطقي): ص٦٤؟ {" + NEWLINE
                         + "    لو ش { رجّع ٤٢ }" + NEWLINE
                         + "    رجّع مفيش" + NEWLINE + "}" + NEWLINE
                         + "دالة ابدأ(): ص٣٢ {" + NEWLINE
                         + "    خلي أ = لو فيه س = ف(صح) { س } والا { ٠ }" + NEWLINE
                         + "    رجّع أ زي ص٣٢" + NEWLINE + "}" + NEWLINE)
        out = os.path.join(self._tmp.name, "لو_فيه_بقيمة.exe")
        if os.path.exists(out):
            os.remove(out)
        done = subprocess.run(
            [self._exe, "ابني", src, "--مكتبة", LIBRARY, "--من_غير_مكتبة",
             "--من_التمثيل", "--ناتج", out],
            capture_output=True, timeout=BUILD_TIMEOUT,
        )
        self.assertNotEqual(done.returncode, 0,
                            "المفروض يرفض «لو فيه» بقيمة من التمثيل")
        self.assertFalse(os.path.exists(out), "الرفض ماينفعش يسيب صورة وراه")
        text = done.stderr.decode("utf-8", "replace")
        self.assertTrue(
            "اختيار" in text or "التمثيل" in text,
            "الرفض المفروض يقول السبب: %s" % text,
        )


class IntermediateRepresentation(unittest.TestCase):
    maxDiff = None
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe: str | None = None
    _dump: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-ir-")
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("مترجم المرحلة ١ مش بيترجم:\n%s" % text)
        cls._exe = exe
        src = os.path.join(cls._tmp.name, "بسيط.عين")
        with open(src, "w", encoding="utf-8") as handle:
            handle.write(SOURCE)
        done = subprocess.run(
            [exe, "ابني", src, "--مكتبة", LIBRARY, "--من_غير_مكتبة",
             "--اطبع_التمثيل"],
            capture_output=True, timeout=BUILD_TIMEOUT,
        )
        if done.returncode != 0:
            raise AssertionError(
                "‏--اطبع_التمثيل وقع:\n%s" % done.stderr.decode("utf-8", "replace")
            )
        cls._dump = done.stdout.decode("utf-8", "replace").replace("\r\n", "\n")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_the_builder_understood_every_node(self) -> None:
        """The assertion that matters: nothing was silently dropped."""
        assert self._dump
        found = UNKNOWN.search(self._dump)
        self.assertIsNotNone(found, "التقرير مش موجود:\n%s" % self._dump)
        self.assertEqual(
            found.group(1), "0",
            "الباني ما عرفش عقد:\n%s" % self._dump,
        )

    def test_nothing_is_left_above_its_level(self) -> None:
        """The compiler's own check, not one written here.

        ``افحص_المستوى`` walks the lowered tree from its roots and reports any
        operation that should no longer exist.  It is what turns "a lowering
        pass forgot a case" from a mystery at instruction selection into a
        named operation at the pass that owed it -- and it caught exactly that:
        an ``if`` in statement position was wrapped in a ``جملة`` node, so the
        pass walked past it and left it in the tree.
        """
        assert self._dump
        found = ABOVE.search(self._dump)
        self.assertIsNotNone(found, "الفحص مش موجود: %s" % self._dump)
        self.assertEqual(found.group(1), "0", self._dump)

    def test_no_stray_jumps(self) -> None:
        """``اخرج``/``كمّل`` outside a loop would mean a lost jump."""
        assert self._dump
        found = STRAY.search(self._dump)
        self.assertIsNotNone(found)
        self.assertEqual(found.group(1), "0", self._dump)

    def test_the_loop_body_survived_into_the_ir(self) -> None:
        """Both assignments inside the loop, and the call, are present.

        An earlier version built the binding's slot from the wrong AST node and
        produced an **empty** loop body while reporting nothing wrong, because
        the failure was in resolution rather than in a missing case.
        """
        assert self._dump
        before = self._dump.split("؛ المستوى: متوسط")[0]
        self.assertIn("(طول_ما", before)
        self.assertEqual(before.count("(زائد"), 2, before)
        self.assertIn("(نداء", before)
        self.assertIn("(رجّع", before)

    def test_lowering_removes_the_structured_control_flow(self) -> None:
        """After the pass there is no ``طول_ما`` left, only labels and branches."""
        assert self._dump
        parts = self._dump.split("؛ المستوى: متوسط")
        self.assertEqual(len(parts), 2, "مفيش طبعة تانية بعد الخفض")
        after = parts[1]
        self.assertNotIn("(طول_ما", after)
        self.assertNotIn("(لو", after)
        self.assertIn("(لافتة", after)
        self.assertIn("(افرع_لو_لأ", after)

    def test_the_two_dumps_differ(self) -> None:
        """A lowering pass that did nothing would print the same tree twice."""
        assert self._dump
        parts = self._dump.split("؛ المستوى: متوسط")
        self.assertNotEqual(parts[0].split("؛ المستوى: عالي")[-1], parts[1])
