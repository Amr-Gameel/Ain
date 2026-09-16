// التجميعة على حدود `@تصدير` (M14): الإزاحة في الذاكرة الخطّية هي القيمة، والرجوع
// بياخد إزاحة مخزن أولانية وبيرجّعها. الاستعمال: node wasm_aggregate.mjs وحدة.wasm
import fs from 'node:fs';

let memory;
const env = {
  ain_host_write(fd, p, n) { fs.writeSync(fd === 2 ? 2 : 1, new Uint8Array(memory.buffer, p >>> 0, n >>> 0)); },
  ain_host_exit(c) { throw new Error('exit ' + c); },
  ain_host_alloc(n) { const old = memory.grow(Math.ceil((n >>> 0) / 65536)); return old < 0 ? 0 : old * 65536; },
};
const { instance } = await WebAssembly.instantiate(fs.readFileSync(process.argv[2]), { env });
memory = instance.exports.memory;
// صفحة لوحدها مخزن: أعلى من أي حاجة الوحدة حاطّاها.
const scratch = memory.grow(1) * 65536;
const view = new DataView(memory.buffer);
view.setInt32(scratch, 3, true);
view.setInt32(scratch + 4, 4, true);
console.log(String(instance.exports['مجموع'](scratch)));
const out = scratch + 64;
const got = instance.exports['ازاحة'](out, scratch, 10);
console.log((got === out ? 'صح' : 'غلط') + ' ' + view.getInt32(out, true) + ' ' + view.getInt32(out + 4, true));
