#!/bin/sh
# بيبني النواة كصورة خام وبيشغّلها على QEMU.
#
# عنوان التحميل ١٠٧٤٢٦٦١١٢ = 0x40080000، وهو المكان اللي `-kernel` بتحط
# فيه الصورة الخام على `virt` — اتأكدنا منه بـ`-d in_asm`، مش من الدليل.
#
# الاستعمال:
#     AIN=/مسار/ع.exe نواة/اعمل.sh [ناتج.bin]
#
# الأسامي هنا لاتينية لأن الصدفة مبتقبلش متغيرات بأسامي عربية — ده ملف
# صدفة مش كود عين.
set -e
root=$(cd "$(dirname "$0")/.." && pwd)
out=${1:-نواة.bin}

# مركّب ويندوز بيحط qemu في «Program Files» ومبيحطهوش في PATH، فبندوّر
# هناك برضه قبل ما نستسلم — نفس اللي بيعمله «test_kernel_qemu.py».
qemu=${QEMU:-}
if [ -z "$qemu" ]; then
    if command -v qemu-system-aarch64 >/dev/null 2>&1; then
        qemu=qemu-system-aarch64
    else
        for dir in "/c/Program Files/qemu" "/c/Program Files (x86)/qemu"; do
            if [ -x "$dir/qemu-system-aarch64.exe" ]; then
                qemu="$dir/qemu-system-aarch64.exe"
                break
            fi
        done
    fi
fi
if [ -z "$qemu" ]; then
    echo "مفيش qemu-system-aarch64 — ركّبه أو حط مكانه في QEMU=" >&2
    exit 1
fi

"${AIN:-ع}" ابني "$root/نواة/بداية.عين" \
    --مكتبة "$root/مكتبة" --ناتج "$out" \
    --خام --أساس_الصورة 1074266112
exec "$qemu" -machine virt -cpu cortex-a72 -nographic -kernel "$out"
