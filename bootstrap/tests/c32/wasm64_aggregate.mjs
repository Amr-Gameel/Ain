// التجميعة على حدود `@تصدير` في واسم٦٤: الإزاحة في الذاكرة الخطّية `i64` — يعني `BigInt` رايح جاي.
// المخزن بيتحط **فوق ٤ جيجا** عن قصد: إزاحة بتتقص لـ٣٢ بت في أي حتة في السكة كانت هتقرا من مكان تاني.
// الاستعمال: node wasm64_aggregate.mjs وحدة.wasm
import fs from 'node:fs';

let memory;
const env = {
  ain_host_write(fd, p, n) { fs.writeSync(fd === 2 ? 2 : 1, new Uint8Array(memory.buffer, Number(p), n >>> 0)); },
  ain_host_exit(c) { throw new Error('exit ' + c); },
  ain_host_alloc(n) { return BigInt(memory.grow((n + 65535n) / 65536n)) * 65536n; },
};
const { instance } = await WebAssembly.instantiate(fs.readFileSync(process.argv[2]), { env });
memory = instance.exports.memory;
// ٤ جيجا وصفحة: آخر صفحة فيهم كلها فوق ٢^٣٢.
const FOUR_GIB = 4294967296n;
const old = BigInt(memory.grow(65537n));
const scratch = (old + 65536n) * 65536n;
if (scratch < FOUR_GIB) throw new Error('المخزن مش فوق ٤ جيجا');
const view = new DataView(memory.buffer);
view.setInt32(Number(scratch), 3, true);
view.setInt32(Number(scratch) + 4, 4, true);
// نفس الإزاحة مقصوصة لـ٣٢ بت فيها قيم تانية: لو العنوان اتقص المجموع يبقى ١١٠ مش ٧.
view.setInt32(Number(scratch & 0xFFFFFFFFn), 50, true);
view.setInt32(Number(scratch & 0xFFFFFFFFn) + 4, 60, true);
console.log(String(instance.exports['مجموع'](scratch)));
const out = scratch + 64n;
const got = instance.exports['ازاحة'](out, scratch, 10);
console.log((got === out ? 'صح' : 'غلط') + ' ' + typeof got + ' ' + view.getInt32(Number(out), true) + ' ' +
            view.getInt32(Number(out) + 4, true));
