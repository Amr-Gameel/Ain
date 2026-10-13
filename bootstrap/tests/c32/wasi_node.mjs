// مضيف WASI الحقيقي بتاع node (`node:wasi`، فوق uvwasi) — حَكَم تاني جنب `wasi_host.mjs`، مش مكتوب هنا.
// الاستعمال: `node wasi_node.mjs وحدة.wasm [وسيطات...]`، والمجلد الحالي مفتوح مسبقًا.
import { WASI } from 'node:wasi';
import fs from 'node:fs';
const wasi = new WASI({ version: 'preview1', args: process.argv.slice(2), preopens: { '.': process.cwd() } });
const mod = await WebAssembly.compile(fs.readFileSync(process.argv[2]));
const inst = await WebAssembly.instantiate(mod, wasi.getImportObject());
wasi.start(inst);
