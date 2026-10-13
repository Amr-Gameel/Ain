// كعب node لصف واسم٦٤ (memory64): نفس الخطّافات التلاتة بتاعة wasm_host.mjs، والفرق إن المؤشر و`uintptr_t`
// بيعدّوا الحدود `i64` — يعني `BigInt` في JavaScript. القناة والطول والكود `i32` زي ما هم.
//   void ain_host_write(int32_t قناة، const unsigned char* مؤشر، int32_t طول)
//   void ain_host_exit(int32_t كود)
//   unsigned char* ain_host_alloc(uintptr_t بايتات)
import fs from 'node:fs';
const bytes = fs.readFileSync(process.argv[2]);
let memory;
class Exit { constructor(code) { this.code = code; } }
const env = {
  ain_host_write(fd, ptr, len) {
    if (typeof ptr !== 'bigint') throw new TypeError('المؤشر لازم ييجي i64 على واسم٦٤');
    // العنوان ممكن يبقى فوق ٤ جيجا: Number بيشيل لحد ٢^٥٣ بالظبط.
    const b = new Uint8Array(memory.buffer, Number(ptr), len >>> 0);
    fs.writeSync(fd === 2 ? 2 : 1, b);
  },
  ain_host_exit(code) { throw new Exit(code); },
  // صفحات من memory.grow: الكومة بتكبر بس. العدد والنتيجة BigInt على ذاكرة عنوانها i64.
  ain_host_alloc(n) {
    if (typeof n !== 'bigint') throw new TypeError('الحجم لازم ييجي i64 على واسم٦٤');
    const pages = (n + 65535n) / 65536n;
    let old;
    try { old = memory.grow(pages); } catch (e) { return 0n; }
    return BigInt(old) * 65536n;
  },
};
const { instance } = await WebAssembly.instantiate(bytes, { env });
memory = instance.exports.memory;
// «AIN_WASM64_HIGH=1»: ٤ جيجا فاضية قبل أول حجز، فكل اللي الكومة بتدّيه بعد كده عنوانه فوق ٢^٣٢ — أي عنوان
// بيتقص لـ٣٢ بت في أي حتة (تحميل، تخزين، نسخ، زوج نص، كائن صفة) بيقرا من مكان تاني والبرنامج بيبان عليه.
if (process.env.AIN_WASM64_HIGH === '1') memory.grow(65536n);
let code = 0;
try { instance.exports.ain_entry(); }
catch (e) { if (e instanceof Exit) code = e.code; else { fs.writeSync(2, String(e) + '\n'); code = 134; } }
process.exitCode = code;
