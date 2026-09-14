// كعب node لصف سي-واسم٣٢: الخطّافين ain_host_write/ain_host_exit، وكود الخروج من ain_host_exit.
import fs from 'node:fs';
const bytes = fs.readFileSync(process.argv[2]);
let memory;
class Exit { constructor(code) { this.code = code; } }
const env = {
  ain_host_write(fd, ptr, len) {
    const b = new Uint8Array(memory.buffer, ptr >>> 0, len >>> 0);
    fs.writeSync(fd === 2 ? 2 : 1, b);
  },
  ain_host_exit(code) { throw new Exit(code); },
  // صفحات من memory.grow: الكومة بتكبر بس.
  ain_host_alloc(n) {
    const pages = Math.ceil((n >>> 0) / 65536);
    const old = memory.grow(pages);
    return old < 0 ? 0 : old * 65536;
  },
};
const { instance } = await WebAssembly.instantiate(bytes, { env });
memory = instance.exports.memory;
let code = 0;
try { instance.exports.ain_entry(); }
catch (e) { if (e instanceof Exit) code = e.code; else { fs.writeSync(2, String(e) + '\n'); code = 134; } }
process.exitCode = code;
