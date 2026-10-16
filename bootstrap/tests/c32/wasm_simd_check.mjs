// كل تعليمة SIMD (‏0xFD) في وحدة واحدة، ومقارنة الصورة الأصلية بـ`WebAssembly` بتاع node على مدخلات عشوائية.
//
//   node wasm_simd_check.mjs gen وحدة.wasm          ← بيكتب الوحدة
//   node wasm_simd_check.mjs check وحدة.wasm صورة [لفات] ← بيطلع بـ٠ لو كله متطابق
//
// كل تصدير `opN` بيقرا معاملاته من الذاكرة (‏v128 عند ٠ و١٦ و٣٢، والعدد عند ١٦، والعنوان من ٣٢) وبيكتب
// الناتج عند ٤٨؛ التخزين بيكتب في ٦٤–١٦٠. المقارنة على البايتات ٠–١٦٠ كلها بعد كل نداء. الـNaN مالوش
// بتات محددة في واسم، فحارة NaN في الاتنين تعتبر متطابقة. المتساهلة (relaxed) بتاخد مدخلات تخليها محددة.
import fs from 'node:fs';
import { instantiateNative } from './wasm_native_host.mjs';

// ── المشفّر ──
const uleb = (n) => { const o = []; n = BigInt(n); do { let b = Number(n & 0x7fn); n >>= 7n; if (n) b |= 0x80; o.push(b); } while (n); return o; };
const sleb = (n) => {
  const o = []; n = BigInt(n);
  for (;;) { const b = Number(n & 0x7fn); n >>= 7n; if ((n === 0n && !(b & 0x40)) || (n === -1n && (b & 0x40))) { o.push(b); return o; } o.push(b | 0x80); }
};
const vec = (items) => [...uleb(items.length), ...items.flat()];
const name = (s) => { const b = [...Buffer.from(s)]; return [...uleb(b.length), ...b]; };
const sec = (id, body) => [id, ...uleb(body.length), ...body];
const I32 = 0x7f, I64 = 0x7e, F32 = 0x7d, F64 = 0x7c, V128 = 0x7b;

const simd = (op) => [0xfd, ...uleb(op)];
const mem = (align, offset) => [...uleb(align), ...uleb(offset)];
const i32c = (v) => [0x41, ...sleb(v)];
const vload = (at) => [...i32c(at), ...simd(0), ...mem(4, 0)];
const i32load = (at) => [...i32c(at), 0x28, ...mem(2, 0)];
// عنوان متغير في ٦٤–٩٥ عشان التحميل والتخزين.
const addr = () => [...i32c(32), 0x2d, ...mem(0, 0), ...i32c(31), 0x71, ...i32c(64), 0x6a];
const scalarLoad = { [I32]: [0x28, 2], [I64]: [0x29, 3], [F32]: [0x2a, 2], [F64]: [0x2b, 3] };
const scalarStore = { [I32]: [0x36, 2], [I64]: [0x37, 3], [F32]: [0x38, 2], [F64]: [0x39, 3] };
const sload = (ty, at) => [...i32c(at), scalarLoad[ty][0], ...mem(scalarLoad[ty][1], 0)];

// ── التعليمات: [أول، آخر، الشكل، عرض حارة العشري لو فيه (للـNaN)، متساهلة] ──
// الأشكال: v=v128، i=i32 عدد، s<نوع>=قيمة عادية. «→» قبل الناتج.
const ops = [];
const add = (from, to, shape, float = 0, relaxed = false) => { for (let o = from; o <= to; o++) ops.push({ op: o, shape, float, relaxed }); };
add(0, 10, 'load'); add(11, 11, 'store'); add(12, 12, 'const'); add(13, 13, 'shuffle'); add(14, 14, 'vv>v');
add(15, 17, 's7f>v'); add(18, 18, 's7e>v'); add(19, 19, 's7d>v', 32); add(20, 20, 's7c>v', 64);
add(21, 22, 'lane>s7f'); add(23, 23, 'lane+s7f'); add(24, 25, 'lane>s7f'); add(26, 26, 'lane+s7f');
add(27, 27, 'lane>s7f'); add(28, 28, 'lane+s7f'); add(29, 29, 'lane>s7e'); add(30, 30, 'lane+s7e');
add(31, 31, 'lane>s7d', 32); add(32, 32, 'lane+s7d', 32); add(33, 33, 'lane>s7c', 64); add(34, 34, 'lane+s7c', 64);
add(35, 64, 'vv>v'); add(65, 76, 'vv>v'); add(77, 77, 'v>v'); add(78, 81, 'vv>v'); add(82, 82, 'vvv>v'); add(83, 83, 'v>s7f');
add(84, 87, 'loadlane'); add(88, 91, 'storelane'); add(92, 93, 'load');
add(94, 94, 'v>v', 32); add(95, 95, 'v>v', 64);
add(96, 98, 'v>v'); add(99, 100, 'v>s7f'); add(101, 102, 'vv>v'); add(103, 106, 'v>v', 32);
add(107, 109, 'vi>v'); add(110, 115, 'vv>v'); add(116, 117, 'v>v', 64); add(118, 121, 'vv>v'); add(122, 122, 'v>v', 64);
add(123, 123, 'vv>v'); add(124, 127, 'v>v');
add(128, 129, 'v>v'); add(130, 130, 'vv>v'); add(131, 132, 'v>s7f'); add(133, 134, 'vv>v'); add(135, 138, 'v>v');
add(139, 141, 'vi>v'); add(142, 147, 'vv>v'); add(148, 148, 'v>v', 64); add(149, 153, 'vv>v'); add(155, 159, 'vv>v');
add(160, 161, 'v>v'); add(163, 164, 'v>s7f'); add(167, 170, 'v>v'); add(171, 173, 'vi>v'); add(174, 174, 'vv>v');
add(177, 177, 'vv>v'); add(181, 186, 'vv>v'); add(188, 191, 'vv>v');
add(192, 193, 'v>v'); add(195, 196, 'v>s7f'); add(199, 202, 'v>v'); add(203, 205, 'vi>v'); add(206, 206, 'vv>v');
add(209, 209, 'vv>v'); add(213, 223, 'vv>v');
add(224, 225, 'v>v', 32); add(227, 227, 'v>v', 32); add(228, 235, 'vv>v', 32);
add(236, 237, 'v>v', 64); add(239, 239, 'v>v', 64); add(240, 247, 'vv>v', 64);
add(248, 249, 'v>v'); add(250, 251, 'v>v', 32); add(252, 253, 'v>v'); add(254, 255, 'v>v', 64);
add(256, 256, 'vv>v', 0, true); add(257, 260, 'v>v', 0, true); add(261, 262, 'vvv>v', 32, true); add(263, 264, 'vvv>v', 64, true);
add(265, 268, 'vvv>v', 0, true); add(269, 270, 'vv>v', 32, true); add(271, 272, 'vv>v', 64, true);
add(273, 274, 'vv>v', 0, true); add(275, 275, 'vvv>v', 0, true);

const genRng = makeRng(0xc0de);
const lanes = (op) => (op <= 23 ? 16 : op <= 26 ? 8 : op <= 28 ? 4 : op <= 30 ? 2 : op <= 32 ? 4 : 2);
const laneWidth = (op) => [8, 16, 32, 64][(op - 84) % 4];

// كل تعليمة بحارة أو ثابت بتتعمل كام نسخة.
function bodies(o) {
  const { op, shape } = o;
  const st = (code) => [...i32c(48), ...code, ...simd(11), ...mem(4, 0)];
  const out = [];
  const rnd = (n) => Array.from({ length: n }, () => genRng() & 255);
  if (shape === 'load') {
    for (const off of [0, 3]) out.push(st([...addr(), ...simd(op), ...mem(0, off)]));
  } else if (shape === 'store') {
    out.push([...addr(), ...vload(0), ...simd(op), ...mem(0, 5)]);
  } else if (shape === 'const') {
    for (let k = 0; k < 3; k++) out.push(st([...simd(12), ...rnd(16)]));
  } else if (shape === 'shuffle') {
    for (let k = 0; k < 4; k++) out.push(st([...vload(0), ...vload(16), ...simd(13), ...rnd(16).map((x) => x & 31)]));
  } else if (shape.startsWith('lane')) {
    const n = lanes(op);
    for (const l of new Set([0, n >> 1, n - 1])) {
      if (shape[4] === '>') {
        const ty = parseInt(shape.slice(6), 16);
        out.push([...i32c(48), ...vload(0), ...simd(op), l, scalarStore[ty][0], ...mem(scalarStore[ty][1], 0)]);
      } else {
        const ty = parseInt(shape.slice(6), 16);
        out.push(st([...vload(0), ...sload(ty, 16), ...simd(op), l]));
      }
    }
  } else if (shape === 'loadlane' || shape === 'storelane') {
    const n = 128 / laneWidth(op);
    for (const l of new Set([0, n - 1])) {
      if (shape === 'loadlane') out.push(st([...addr(), ...vload(0), ...simd(op), ...mem(0, 1), l]));
      else out.push([...addr(), ...vload(0), ...simd(op), ...mem(0, 2), l]);
    }
  } else {
    const [args, res] = shape.split('>');
    const code = [];
    let at = 0;
    for (const a of args) {
      if (a === 'v') { code.push(...vload(at)); at += 16; }
      else if (a === 'i') { code.push(...i32load(16)); }
      else if (a === 's') { code.push(...sload(parseInt(args.slice(1), 16), 0)); break; }
    }
    code.push(...simd(op));
    if (res === 'v') out.push(st(code));
    else { const ty = parseInt(res.slice(1), 16); out.push([...i32c(48), ...code, scalarStore[ty][0], ...mem(scalarStore[ty][1], 0)]); }
  }
  return out;
}

// دوال زيادة: v128 في المحليات والمعاملات والنتايج والعوام و`select` والكتل والكود الميت، والفخ.
function extras(T) {
  const st = (code) => [...i32c(48), ...code, ...simd(11), ...mem(4, 0)];
  return [
    // ‏helper(a, b) = a + b (i32x4)
    { type: T.vv_v, locals: [], code: [0x20, 0, 0x20, 1, ...simd(174)], name: null },
    // نداء + محلي + عام
    { type: T.void, locals: [[1, V128]], code: [...vload(0), 0x21, 0, 0x20, 0, ...vload(16), 0x10, 0, 0x24, 0,
      ...st([0x23, 0, 0x20, 0, ...simd(81)])], name: 'x_call' },
    // ‏select على v128 بشرط من الذاكرة، وكتلة بترجّع v128، و`br_if` بقيمة
    { type: T.void, locals: [], code: [...st([0x02, V128, ...vload(0), ...vload(16), ...i32load(32), 0x1c, 1, V128,
      ...vload(16), ...i32load(36), 0x0d, 0, 0x1a, 0x0b])], name: 'x_select' },
    // ‏if/else بـv128، وكود ميت بعد `br` فيه تعليمات SIMD بفوريات
    { type: T.void, locals: [], code: [...st([...i32load(32), 0x04, V128, ...vload(0), 0x0c, 0, ...i32c(0), ...simd(12), ...Array(16).fill(7),
      ...simd(84), 0, 0, 1, ...simd(13), ...Array(16).fill(1), ...simd(21), 3, 0x1a, 0x05, ...vload(16), 0x0b])], name: 'x_if' },
    // لفة بتجمع v128
    { type: T.void, locals: [[1, V128], [1, I32]], code: [...i32c(5), 0x21, 1, 0x03, 0x40, 0x20, 0, ...vload(0), ...simd(110), 0x21, 0,
      0x20, 1, ...i32c(1), 0x6b, 0x22, 1, 0x0d, 0, 0x0b, ...st([0x20, 0])], name: 'x_loop' },
    // فخ: تحميل برّه الذاكرة
    { type: T.void, locals: [], code: [...st([...i32c(65536 - 8), ...simd(0), ...mem(4, 0)])], name: 'x_trap' },
    // تصدير بمعامل v128: ‏TypeError من الناحيتين
    { type: T.vv_v, locals: [], code: [0x20, 0], name: 'x_typeerror' },
  ];
}

function build() {
  const types = [[[], []], [[V128, V128], [V128]]];
  const T = { void: 0, vv_v: 1 };
  const funcs = [];
  for (const f of extras(T)) funcs.push(f);
  for (const o of ops) bodies(o).forEach((code, k) => funcs.push({ type: T.void, locals: [], code, name: `op${o.op}_${k}`, meta: o }));
  const typeSec = vec(types.map(([p, r]) => [0x60, ...vec(p.map((x) => [x])), ...vec(r.map((x) => [x]))]));
  const funcSec = vec(funcs.map((f) => uleb(f.type)));
  const memSec = vec([[0x00, ...uleb(1)]]);
  // عام v128 قابل للتغيير بقيمة ثابتة
  const globSec = vec([[V128, 1, ...simd(12), ...Array.from({ length: 16 }, (_, i) => i * 17), 0x0b]]);
  const exps = [[...name('memory'), 2, 0]];
  funcs.forEach((f, i) => { if (f.name) exps.push([...name(f.name), 0, ...uleb(i)]); });
  const codeSec = vec(funcs.map((f) => {
    const body = [...vec(f.locals.map(([n, t]) => [...uleb(n), t])), ...f.code, 0x0b];
    return [...uleb(body.length), ...body];
  }));
  const bytes = [0, 0x61, 0x73, 0x6d, 1, 0, 0, 0, ...sec(1, typeSec), ...sec(3, funcSec), ...sec(5, memSec), ...sec(6, globSec),
    ...sec(7, vec(exps)), ...sec(10, codeSec)];
  return { bytes: Uint8Array.from(bytes), funcs };
}

// ── المدخلات ──
function makeRng(seed) {
  let s = BigInt(seed) | 1n;
  return () => { s ^= s << 13n; s &= (1n << 64n) - 1n; s ^= s >> 7n; s ^= s << 17n; s &= (1n << 64n) - 1n; return Number(s & 0xffffffffn); };
}
const special32 = [0, 0x80000000, 0x7f800000, 0xff800000, 0x7fc00000, 0x3f800000, 0xbf000000, 0x4f000000, 0x4f800000, 0xcf000000,
  0x3fc00000, 0x40200000, 0xbfc00000, 0x00000001, 0x7f7fffff, 0x4b000001, 0x3effffff];
const special64 = [0n, 0x8000000000000000n, 0x7ff0000000000000n, 0x7ff8000000000000n, 0x3ff0000000000000n, 0xbfe0000000000000n,
  0x41e0000000000000n, 0x41f0000000000000n, 0xc1e0000000000000n, 0x3ff8000000000000n, 0x4004000000000000n, 0x0000000000000001n,
  0x7fefffffffffffffn, 0x41dfffffffc00000n, 0x4330000000000001n];

function inputs(rng, o) {
  const b = Buffer.alloc(160);
  for (let i = 0; i < 160; i += 4) b.writeUInt32LE(rng() >>> 0, i);
  const mode = rng() % 4;
  if (o.float && mode) {
    for (let i = 0; i < 48; i += o.float / 8) {
      if (rng() % 3 === 0) continue;
      const v = (rng() % 2000 - 1000) / 8;
      if (o.float === 32) { if (mode === 1) b.writeUInt32LE(special32[rng() % special32.length], i); else b.writeFloatLE(v, i); }
      else if (mode === 1) b.writeBigUInt64LE(special64[rng() % special64.length], i); else b.writeDoubleLE(v, i);
    }
  } else if (!o.float && mode === 1) {
    // حدود الصحيح: ٠، ‎-1، أعلى وأوطى قيمة لكل عرض
    const pick = [0x00, 0xff, 0x7f, 0x80, 0x01];
    for (let i = 0; i < 48; i++) b[i] = pick[rng() % pick.length];
  }
  if (o.shape === 'vi>v') b.writeUInt32LE(rng() % 200, 16);
  if (o.op < 0) { b.writeUInt32LE(rng() % 2, 32); b.writeUInt32LE(rng() % 2, 36); }
  if (o.relaxed) tame(b, o.op, rng);
  return b;
}

// المتساهلة بمدخلات معناها فيها واحد.
function tame(b, op, rng) {
  const f32 = (i, v) => b.writeFloatLE(v, i), f64 = (i, v) => b.writeDoubleLE(v, i);
  if (op === 256) for (let i = 16; i < 32; i++) b[i] &= 15;
  else if (op === 257 || op === 258) for (let i = 0; i < 16; i += 4) f32(i, (rng() % 2000) / 8);
  else if (op === 259 || op === 260) for (let i = 0; i < 16; i += 8) f64(i, (rng() % 2000) / 8);
  else if (op >= 261 && op <= 264) {
    const w = op <= 262 ? 4 : 8;
    for (let i = 0; i < 48; i += w) (w === 4 ? f32 : f64)(i, ((rng() % 64) - 32) / 4);
  } else if (op >= 265 && op <= 268) {
    const w = [1, 2, 4, 8][op - 265];
    for (let i = 32; i < 48; i += w) b.fill(rng() % 2 ? 0xff : 0, i, i + w);
  } else if (op >= 269 && op <= 272) {
    const w = op <= 270 ? 4 : 8;
    for (let i = 0; i < 32; i += w) (w === 4 ? f32 : f64)(i, ((rng() % 64) - 32) / 4 + (i < 16 ? 0.5 : 0));
  } else if (op === 273) {
    for (let i = 0; i < 32; i += 2) if (b.readUInt16LE(i) === 0x8000) b.writeUInt16LE(0x8001, i);
  } else if (op === 274 || op === 275) {
    for (let i = 16; i < 32; i++) b[i] &= 0x7f;
  }
}

function sameBytes(a, b, float, op) {
  if (Buffer.compare(a, b) === 0) return true;
  if (!float) return false;
  // الناتج بس (٤٨–٦٤) ممكن يبقى NaN ببتات مختلفة.
  if (Buffer.compare(a.subarray(0, 48), b.subarray(0, 48)) || Buffer.compare(a.subarray(64), b.subarray(64))) return false;
  const w = op === 94 ? 32 : op === 95 ? 64 : float;
  for (let i = 48; i < 64; i += w / 8) {
    const x = w === 32 ? a.readFloatLE(i) : a.readDoubleLE(i), y = w === 32 ? b.readFloatLE(i) : b.readDoubleLE(i);
    const xa = a.subarray(i, i + w / 8), ya = b.subarray(i, i + w / 8);
    if (Buffer.compare(xa, ya) && !(Number.isNaN(x) && Number.isNaN(y))) return false;
  }
  return true;
}

const outcome = (f) => {
  try { f(); return 'ok'; } catch (e) { return e instanceof WebAssembly.RuntimeError ? 'trap' : 'throw ' + e.constructor.name; }
};

const [mode, wasmPath, exe, roundsArg] = process.argv.slice(2);
if (mode === 'gen') {
  fs.writeFileSync(wasmPath, build().bytes);
  process.exit(0);
}
const bytes = fs.readFileSync(wasmPath);
const ref = new WebAssembly.Instance(new WebAssembly.Module(bytes), {});
const nat = instantiateNative(exe, bytes, {}, { stdio: 'inherit' }).instance;
const names = Object.keys(ref.exports).filter((n) => n !== 'memory' && n !== 'x_trap' && n !== 'x_typeerror');
const meta = (n) => (n.startsWith('op') ? ops.find((o) => o.op === Number(n.slice(2).split('_')[0])) : { op: -1, shape: 'vv>v', float: 0 });
const rounds = Number(roundsArg || 40);
const rng = makeRng(0x5eed);
let bad = 0, calls = 0;
for (let r = 0; r < rounds && bad < 20; r++) {
  for (const n of names) {
    const o = meta(n);
    const input = inputs(rng, o);
    const views = [new Uint8Array(ref.exports.memory.buffer), new Uint8Array(nat.exports.memory.buffer)];
    views[0].set(input); views[1].set(input);
    const ra = outcome(() => ref.exports[n]()), na = outcome(() => nat.exports[n]());
    const a = Buffer.from(ref.exports.memory.buffer, 0, 160), b = Buffer.from(nat.exports.memory.buffer, 0, 160);
    calls++;
    if (ra !== na || !sameBytes(a, b, o.float, o.op)) {
      bad++;
      console.log(`${n}: node ${ra} ${a.subarray(48, 64).toString('hex')} | native ${na} ${b.subarray(48, 64).toString('hex')}`);
      console.log(`   in ${input.subarray(0, 48).toString('hex')}`);
      if (Buffer.compare(a.subarray(64), b.subarray(64))) console.log(`   mem ${a.subarray(64).toString('hex')}\n       ${b.subarray(64).toString('hex')}`);
    }
  }
}
// الفخ بيقفل النسخة: آخر حاجة. و`TypeError` قبله.
for (const n of ['x_typeerror', 'x_trap']) {
  const ra = outcome(() => ref.exports[n](0, 0)), na = outcome(() => nat.exports[n](0, 0));
  if (ra !== na) { bad++; console.log(`${n}: node ${ra} | native ${na}`); }
}
nat.close();
console.log(`${calls} calls over ${names.length} functions, ${bad} mismatches`);
process.exit(bad ? 1 : 0);
