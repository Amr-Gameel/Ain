// إضافة wasm32 تحت node (M14): الوحدة من غير «ابدأ» و«@تصدير» دوالها بأنواع الطرف البرّاني.
// الاستعمال: node wasm_addon.mjs وحدة.wasm اسم [أرقام...] — بيطبع النتيجة (لو فيه) سطر.
import fs from 'node:fs';

const [path, name, ...args] = process.argv.slice(2);
let memory;
const env = {
  ain_host_write(fd, ptr, len) { fs.writeSync(fd === 2 ? 2 : 1, new Uint8Array(memory.buffer, ptr >>> 0, len >>> 0)); },
  ain_host_exit(code) { throw new Error('exit ' + code); },
  ain_host_alloc(n) { const old = memory.grow(Math.ceil((n >>> 0) / 65536)); return old < 0 ? 0 : old * 65536; },
};
const { instance } = await WebAssembly.instantiate(fs.readFileSync(path), { env });
memory = instance.exports.memory;
const fn = instance.exports[name];
if (typeof fn !== 'function') { console.error('مفيش تصدير اسمه ' + name); process.exit(2); }
// المعامل `ص٦٤` بيتبعت BigInt: الدالة نفسها بتقول عدد معاملاتها، والنوع بيبان من الغلط.
let result;
try {
  result = fn(...args.map(Number));
} catch (e) {
  if (!(e instanceof TypeError)) throw e;
  result = fn(...args.map(BigInt));
}
if (result !== undefined) console.log(String(result));
