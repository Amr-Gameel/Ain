// كل تعليمة ذرّية (‏0xFE) على ذاكرة مشتركة، ومقارنة الصورة الأصلية بـ`WebAssembly` بتاع node على مدخلات عشوائية.
//
//   node wasm_atomic_check.mjs gen وحدة.wasm
//   node wasm_atomic_check.mjs check وحدة.wasm صورة [لفات]
//
// خيط واحد: المقارنة على المعنى (القيمة القديمة، واللي اتكتب، و`wait` بقيمة غلط ١ وبمهلة صفر ٢، و`notify` من
// غير مستنيين صفر)، والفخاخ (وصول مش محاذي، وبرّه الذاكرة). الخيوط الحقيقية في اختبار wasi-threads.
import fs from 'node:fs';
import { instantiateNative } from './wasm_native_host.mjs';

const uleb = (n) => { const o = []; n = BigInt(n); do { let b = Number(n & 0x7fn); n >>= 7n; if (n) b |= 0x80; o.push(b); } while (n); return o; };
const sleb = (n) => {
  const o = []; n = BigInt(n);
  for (;;) { const b = Number(n & 0x7fn); n >>= 7n; if ((n === 0n && !(b & 0x40)) || (n === -1n && (b & 0x40))) { o.push(b); return o; } o.push(b | 0x80); }
};
const vec = (items) => [...uleb(items.length), ...items.flat()];
const name = (s) => { const b = [...Buffer.from(s)]; return [...uleb(b.length), ...b]; };
const sec = (id, body) => [id, ...uleb(body.length), ...body];
const i32c = (v) => [0x41, ...sleb(v)];
const i64c = (v) => [0x42, ...sleb(v)];
const atomic = (op, align, offset = 0) => [0xfe, ...uleb(op), ...uleb(align), ...uleb(offset)];

const WIDTH = [4, 8, 1, 2, 1, 2, 4];
const IS64 = [false, true, false, false, true, true, true];
const ALIGN = { 1: 0, 2: 1, 4: 2, 8: 3 };
// العنوان: ٦٤ + (بايت ٣٢ & ١٥) × العرض، و«شوية» بتزوّد ١ عشان الفخ.
const addr = (w, skew = 0) => [...i32c(32), 0x2d, 0, 0, ...i32c(15), 0x71, ...i32c(w), 0x6c, ...i32c(64 + skew), 0x6a];
const val = (is64, at) => (is64 ? [...i32c(at), 0x29, 3, 0] : [...i32c(at), 0x28, 2, 0]);
const storeResult = (is64, code) => [...i32c(48), ...code, ...(is64 ? [0x37, 3, 0] : [0x36, 2, 0])];

function build() {
  const funcs = [];
  for (let op = 0x10; op <= 0x4e; op++) {
    const k = (op - 0x10) % 7, group = Math.floor((op - 0x10) / 7), w = WIDTH[k], is64 = IS64[k], al = ALIGN[w];
    let code;
    if (group === 0) code = storeResult(is64, [...addr(w), ...atomic(op, al, 0)]);
    else if (group === 1) code = [...addr(w), ...val(is64, 0), ...atomic(op, al, 0)];
    else if (group <= 7) code = storeResult(is64, [...addr(w), ...val(is64, 0), ...atomic(op, al, 0)]);
    else code = storeResult(is64, [...addr(w), ...val(is64, 0), ...val(is64, 8), ...atomic(op, al, 0)]);
    funcs.push({ name: `op${op}`, code, op });
    // نفس التعليمة على عنوان مش محاذي (لو العرض أكبر من ١): فخ.
    if (w > 1) funcs.push({ name: `skew${op}`, code: group === 1 ? [...addr(w, 1), ...val(is64, 0), ...atomic(op, al, 0)]
      : storeResult(is64, [...addr(w, 1), ...(group >= 2 ? val(is64, 0) : []), ...(group === 8 ? val(is64, 8) : []), ...atomic(op, al, 0)]), op, trap: true });
  }
  // ‏wait بقيمة مش المتوقعة (١)، وبمهلة صفر (٢)، و‏notify (٠)، و‏fence، وبإزاحة في الـmemarg.
  funcs.push({ name: 'wait32ne', code: storeResult(false, [...addr(4), ...val(false, 0), ...i32c(1), 0x6a, ...i64c(-1), ...atomic(1, 2)]), op: 1, pre: 'eq32' });
  funcs.push({ name: 'wait32to', code: storeResult(false, [...addr(4), ...val(false, 0), ...i64c(0), ...atomic(1, 2)]), op: 1, pre: 'eq32' });
  funcs.push({ name: 'wait64ne', code: storeResult(false, [...addr(8), ...val(true, 0), ...i64c(1), 0x7c, ...i64c(-1), ...atomic(2, 3)]), op: 2, pre: 'eq64' });
  funcs.push({ name: 'wait64to', code: storeResult(false, [...addr(8), ...val(true, 0), ...i64c(1000), ...atomic(2, 3)]), op: 2, pre: 'eq64' });
  funcs.push({ name: 'notify', code: storeResult(false, [...addr(4), ...i32c(3), ...atomic(0, 2)]), op: 0 });
  funcs.push({ name: 'fence', code: [0xfe, 3, 0, ...storeResult(false, [...addr(4), ...atomic(0x10, 2, 8)])], op: 3 });
  funcs.push({ name: 'oob', code: storeResult(false, [...i32c(65536 * 2 - 4), ...atomic(0x10, 2, 4)]), op: 0x10, trap: true });
  funcs.push({ name: 'grow', code: storeResult(false, [...i32c(1), 0x40, 0]), op: -1 });

  const body = (f) => { const b = [0, ...f.code, 0x0b]; return [...uleb(b.length), ...b]; };
  const bytes = [0, 0x61, 0x73, 0x6d, 1, 0, 0, 0,
    ...sec(1, vec([[0x60, 0, 0]])), ...sec(3, vec(funcs.map(() => [0]))),
    // ‏(memory 1 3 shared)
    ...sec(5, vec([[0x03, 1, 3]])),
    ...sec(7, vec([[...name('memory'), 2, 0], ...funcs.map((f, i) => [...name(f.name), 0, ...uleb(i)])])),
    ...sec(10, vec(funcs.map(body)))];
  return { bytes: Uint8Array.from(bytes), funcs };
}

function makeRng(seed) {
  let s = BigInt(seed) | 1n;
  return () => { s ^= s << 13n; s &= (1n << 64n) - 1n; s ^= s >> 7n; s ^= s << 17n; s &= (1n << 64n) - 1n; return Number(s & 0xffffffffn); };
}

function inputs(rng, f) {
  const b = Buffer.alloc(192);
  for (let i = 0; i < 192; i += 4) b.writeUInt32LE(rng() >>> 0, i);
  // نص المرات القيمة المتوقعة (٠–١٥) هي اللي في الذاكرة فعلاً، عشان `cmpxchg` و`wait` ينجحوا.
  const k = (f.op - 0x10) % 7, w = f.pre === 'eq64' ? 8 : f.pre === 'eq32' ? 4 : WIDTH[k] || 4;
  const target = 64 + (b[32] & 15) * w;
  if (f.pre || (rng() & 1)) b.copy(b, 0, target, target + Math.min(w, 8));
  if (f.pre && (rng() & 1) === 0 && f.name.endsWith('ne')) b.copy(b, 0, target, target + w);
  return b;
}

const outcome = (fn) => { try { fn(); return 'ok'; } catch (e) { return e instanceof WebAssembly.RuntimeError ? 'trap' : 'throw ' + e.constructor.name; } };

const [mode, wasmPath, exe, roundsArg] = process.argv.slice(2);
if (mode === 'gen') { fs.writeFileSync(wasmPath, build().bytes); process.exit(0); }
const bytes = fs.readFileSync(wasmPath);
const { funcs } = build();
const ref = new WebAssembly.Instance(new WebAssembly.Module(bytes), {});
const nat = instantiateNative(exe, bytes, {}, { stdio: 'inherit' }).instance;
const rng = makeRng(0xa70);
let bad = 0, calls = 0;
const rounds = Number(roundsArg || 30);
for (let r = 0; r < rounds && bad < 20; r++) {
  for (const f of funcs) {
    if (f.trap || f.name === 'grow') continue;
    const input = inputs(rng, f);
    new Uint8Array(ref.exports.memory.buffer).set(input);
    new Uint8Array(nat.exports.memory.buffer).set(input);
    const ra = outcome(() => ref.exports[f.name]()), na = outcome(() => nat.exports[f.name]());
    const a = Buffer.from(ref.exports.memory.buffer, 0, 192), b = Buffer.from(nat.exports.memory.buffer, 0, 192);
    calls++;
    if (ra !== na || Buffer.compare(a, b)) {
      bad++;
      console.log(`${f.name}: node ${ra} ${a.subarray(48, 56).toString('hex')} | native ${na} ${b.subarray(48, 56).toString('hex')}`);
      console.log(`   in ${input.subarray(0, 16).toString('hex')} [32]=${input[32]} mem ${a.subarray(64).toString('hex')}\n${' '.repeat(32)}${b.subarray(64).toString('hex')}`);
    }
  }
}
// ‏memory.grow على الذاكرة المشتركة، وبعدين الفخاخ (كل فخ بيقفل نسخته).
for (const f of [funcs.find((x) => x.name === 'grow')]) {
  const ra = outcome(() => ref.exports[f.name]()), na = outcome(() => nat.exports[f.name]());
  const a = Buffer.from(ref.exports.memory.buffer, 48, 4), b = Buffer.from(nat.exports.memory.buffer, 48, 4);
  if (ra !== na || Buffer.compare(a, b) || ref.exports.memory.buffer.byteLength !== nat.exports.memory.buffer.byteLength) {
    bad++; console.log(`grow: node ${ra} ${a.toString('hex')} ${ref.exports.memory.buffer.byteLength} | native ${na} ${b.toString('hex')} ${nat.exports.memory.buffer.byteLength}`);
  }
}
nat.close();
for (const f of funcs.filter((x) => x.trap)) {
  const n = instantiateNative(exe, bytes, {}, { stdio: 'ignore' }).instance;
  const ri = new WebAssembly.Instance(new WebAssembly.Module(bytes), {});
  const input = inputs(rng, f);
  new Uint8Array(ri.exports.memory.buffer).set(input);
  new Uint8Array(n.exports.memory.buffer).set(input);
  const ra = outcome(() => ri.exports[f.name]()), na = outcome(() => n.exports[f.name]());
  calls++;
  if (ra !== na) { bad++; console.log(`${f.name}: node ${ra} | native ${na}`); }
  n.close();
}
console.log(`${calls} calls over ${funcs.length} functions, ${bad} mismatches`);
process.exit(bad ? 1 : 0);
