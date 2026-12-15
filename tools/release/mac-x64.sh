#!/usr/bin/env bash
# ماك إنتل: بيربط ملف السي اللي build.sh طلّعه (macos-x64-c/عين.c) بـclang الجهاز، وبعدين بيتأكد إن المترجم
# الناتج بيطلّع نفس ملف السي من المصدر بالبايت (نقطة ثابتة من طريق سي، زي test_mac_selfhost على arm64).
#
# الاستعمال: tools/release/mac-x64.sh [مجلد الناتج]   (نفس مجلد build.sh، الافتراضي build/release)
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
out=$(cd "${1:-$root/build/release}" && pwd)
cd "$root"

src="$out/bin/macos-x64-c/عين.c"
exe="$out/bin/macos-x64/عين"
mkdir -p "$out/bin/macos-x64" "$out/work"

[ "$(uname -s)/$(uname -m)" = "Darwin/x86_64" ] || { echo "ده لماك إنتل بس" >&2; exit 1; }

# `اربط-ماك-x64.sh` بيبدّل أسامي `$INODE64` (شوف جوّاه) وبيربط، والمترجم مكدسه كبير.
bash tools/release/اربط-ماك-x64.sh "$src" "$exe" -Wl,-stack_size,0x10000000
nm -u "$exe" | grep 'fstat\$INODE64' >/dev/null || { echo "الربط ما خدش fstat\$INODE64" >&2; exit 1; }

"$exe" ابني مترجم/عين.عين --من_غير_مخزن --مكتبة bootstrap/مكتبة٠ --تراكب bootstrap/تراكب_ماك \
    --هدف tools/release/سي-ماك-x64.هدف --ناتج "$out/work/عين-تاني.c"
cmp "$src" "$out/work/عين-تاني.c"
echo "ماك إنتل: نقطة ثابتة من طريق سي"
