#!/usr/bin/env bash
# بيبني مترجم عين لكل منصة من المصدر لوحده، من غير أي مترجم عين جاهز:
#
#   المرحلة صفر (بايثون) ← ain0.exe (ويندوز arm64)
#   ← pe_run (محمّل PE صغير، بيشغّله على لينكس arm64، أو تحت qemu على x64) ← ع١ (لينكس)
#   ← ع١ بيبني نفسه ع٢، وع٢ بيبني ع٣، ولازم ع٢ == ع٣ بالبايت (نقطة الثبات)
#   ← ع٢ بيبني صورة لكل منصة، وملف سي لماك إنتل (clang على ماك إنتل بيربطه بعدين).
#
# الاستعمال: tools/release/build.sh [مجلد الناتج]   (الافتراضي build/release)
# المحتاج: python3 (3.12 أو أحدث)، وgcc لـaarch64 (الأصلي على arm64، أو aarch64-linux-gnu-gcc
# وqemu-user-static على x64).
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
out=$(mkdir -p "${1:-$root/build/release}" && cd "${1:-$root/build/release}" && pwd)
work="$out/work"
mkdir -p "$work" "$out/bin"
cd "$root"

lib0=bootstrap/مكتبة٠
entry=مترجم/عين.عين

case "$(uname -m)" in
    aarch64|arm64)
        host_target=لينكس-arm64
        cc=${CC:-gcc}
        run_pe=()
        ;;
    x86_64)
        host_target=لينكس-x64
        cc=${CC:-aarch64-linux-gnu-gcc}
        run_pe=(qemu-aarch64-static)
        ;;
    *) echo "معمارية مش مدعومة: $(uname -m)" >&2; exit 1 ;;
esac

step() { echo "::group::$1" 2>/dev/null || true; echo "── $1"; }
end() { echo "::endgroup::"; }

step "المرحلة صفر: ain0.exe"
python3 bootstrap/ain0.py ابني "$entry" --ناتج "$work/ain0.exe"
end

step "محمّل PE"
"$cc" -O2 -w -static -o "$work/pe_run" bootstrap/إقلاع_ماك/pe_run.c bootstrap/إقلاع_ماك/k32.c
end

linux=(--مكتبة "$lib0" --تراكب bootstrap/تراكب_لينكس --هدف "$host_target")

step "ع١ من المرحلة صفر ($host_target)"
"${run_pe[@]}" "$work/pe_run" "$work/ain0.exe" ابني "$entry" "${linux[@]}" --ناتج "$work/ع1"
chmod +x "$work/ع1"
end

step "ع٢ وع٣: نقطة الثبات"
"$work/ع1" ابني "$entry" --من_غير_مخزن "${linux[@]}" --ناتج "$work/ع2"
chmod +x "$work/ع2"
"$work/ع2" ابني "$entry" --من_غير_مخزن "${linux[@]}" --ناتج "$work/ع3"
cmp "$work/ع2" "$work/ع3"
echo "ع٢ == ع٣"
end

ain="$work/ع2"

# المنصة، والهدف، والتراكب (فاضي = مكتبة٠ زي ما هي: ويندوز)، واسم الملف.
build() {
    local platform=$1 target=$2 overlay=$3 name=$4
    local flags=(--من_غير_مخزن --مكتبة "$lib0" --هدف "$target")
    [ -n "$overlay" ] && flags+=(--تراكب "$overlay")
    step "$platform ($target)"
    mkdir -p "$out/bin/$platform"
    "$ain" ابني "$entry" "${flags[@]}" --ناتج "$out/bin/$platform/$name"
    chmod +x "$out/bin/$platform/$name"
    end
}

build linux-x64     لينكس-x64  bootstrap/تراكب_لينكس عين
build linux-arm64   لينكس-arm64 bootstrap/تراكب_لينكس عين
build windows-x64   x64        ""                   عين.exe
build windows-arm64 arm64      ""                   عين.exe
build macos-arm64   ماك-arm64  bootstrap/تراكب_ماك   عين
# ماك إنتل من طريق سي: tools/release/mac-x64.sh بيربطه على ماك إنتل.
build macos-x64-c   tools/release/سي-ماك-x64.هدف bootstrap/تراكب_ماك عين.c
chmod -x "$out/bin/macos-x64-c/عين.c"

ls -la "$out/bin"/*
