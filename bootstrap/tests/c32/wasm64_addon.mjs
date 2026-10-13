// إضافة واسم٦٤ تحت node: زي wasm_addon.mjs والخطّافات بتاخد المؤشر والحجم `BigInt` (`i64`).
// الاستعمال: node wasm64_addon.mjs وحدة.wasm اسم [أرقام...] — بيطبع النتيجة (لو فيه) سطر.
import fs from 'node:fs';

const [path, name, ...args] = process.argv.slice(2);
let memory;
const env = {
  ain_host_write(fd, ptr, len) { fs.writeSync(fd === 2 ? 2 : 1, new Uint8Array(memory.buffer, Number(ptr), len >>> 0)); },
  ain_host_exit(code) { throw new Error('exit ' + code); },
  ain_host_alloc(n) { return BigInt(memory.grow((n + 65535n) / 65536n)) * 65536n; },
};
const { instance } = await WebAssembly.instantiate(fs.readFileSync(path), { env });
memory = instance.exports.memory;
const fn = instance.exports[name];
if (typeof fn !== 'function') { console.error('مفيش تصدير اسمه ' + name); process.exit(2); }
// المعامل `i64` بيتبعت BigInt، والـ`i32` رقم عادي: النوع بيبان من الغلط.
let result;
try {
  result = fn(...args.map(Number));
} catch (e) {
  if (!(e instanceof TypeError)) throw e;
  result = fn(...args.map(BigInt));
}
if (result !== undefined) console.log(typeof result + ' ' + String(result));
