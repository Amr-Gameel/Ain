// كعب «عوّام» على لينكس: بيشغّل وحدة WebAssembly اتحوّلت صورة أصلية (`عين ابني مكتبة.wasm`) زي ما
// المتصفح بيشغّل `WebAssembly.Instance`، عشان الاختبار يقارنها بـ`WebAssembly` بتاع node نفسه.
//
// الوحدة المكتبة (مالهاش `_start`، أو بتستورد حاجة غير WASI) بتستنى مضيف على قناة: ملفين FIFO في
// `AIN_WASM_IN`/`AIN_WASM_OUT`، والبروتوكول في `مكتبة/واسم_مرفوع.عين` (قسم «المضيف»). هنا:
//   * كل تصدير دالة JS متزامنة: رسالة «نادي»، وبعدين خدمة طلبات «استيراد» لحد «نتيجة».
//   * الاستيراد دالة JS عادية؛ لو رمت، الاستثناء بيدخل الوحدة (ممكن يتمسك هناك) وبيطلع للي نده التصدير.
//   * الاستثناء اللي طالع من الوحدة `WebAssembly.Exception` بعلامته، أو قيمة JS نفسها لو كانت جاية من JS.
//   * `memory.buffer` نسخة بتتزامن عند كل عبور (الوحدة ← JS بتتقرا كلها، وJS ← الوحدة بتتكتب لو اتغيرت).
//     على عويس ده هيبقى منحة مشتركة من غير نسخ؛ هنا الصح بس هو المطلوب.
//   * i64 ‏BigInt، و`externref` أي قيمة JS (رقم في جدول هنا)، و`funcref` دالة تصدير أو استيراد.
//
// الاستعمال: `const { instance } = instantiateNative(صورة، بايتات، استيرادات)` ثم `instance.exports.f(…)`،
// و`instance.close()` في الآخر.
import fs from 'node:fs';
import os from 'node:os';
import nodePath from 'node:path';
import { spawn, execFileSync } from 'node:child_process';

const I32 = 0x7f, I64 = 0x7e, F32 = 0x7d, F64 = 0x7c, V128 = 0x7b, FUNCREF = 0x70, EXTERNREF = 0x6f;
const NULL = 0xffffffffffffffffn;
// هوية الاستثناءات اللي مش من علامات الوحدة: قيمة JS عادية (‏`WebAssembly.JSTag`)، أو استثناء واسم بعلامة غريبة.
const JSTAG = 0xfffffffffffffff0n, FOREIGN = 0xfffffffffffffff1n;
const TYPE_NAMES = { 0x7f: 'i32', 0x7e: 'i64', 0x7d: 'f32', 0x7c: 'f64', 0x7b: 'v128', 0x6f: 'externref', 0x70: 'anyfunc' };

// ── قراية الوحدة: الأنواع والاستيراد والتصدير بس ──

export function parseModule(bytes) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  let p = 8;
  const u = () => { let r = 0n, s = 0n, x; do { x = b[p++]; r |= BigInt(x & 0x7f) << s; s += 7n; } while (x & 0x80); return Number(r); };
  const name = () => { const n = u(); const s = Buffer.from(b.subarray(p, p + n)).toString('utf8'); p += n; return s; };
  const limits = () => { const f = b[p++]; const min = u(); const max = (f & 1) ? u() : undefined; return { min, max }; };
  const m = { types: [], funcs: [], imports: [], exports: [], globals: [], tables: [], memory: null, tags: [], importedTags: 0 };
  while (p < b.length) {
    const id = b[p++]; const len = u(); const end = p + len;
    if (id === 1) {
      for (let n = u(); n > 0; n--) {
        p++; const params = []; const results = [];
        for (let k = u(); k > 0; k--) params.push(b[p++]);
        for (let k = u(); k > 0; k--) results.push(b[p++]);
        m.types.push({ params, results });
      }
    } else if (id === 2) {
      for (let n = u(); n > 0; n--) {
        const mod = name(), nm = name(), kind = b[p++];
        const imp = { module: mod, name: nm, kind };
        if (kind === 0) { imp.type = u(); imp.index = m.funcs.length; m.funcs.push(imp.type); }
        else if (kind === 1) { imp.elem = b[p++]; imp.limits = limits(); imp.index = m.tables.length; m.tables.push(imp.elem); }
        else if (kind === 2) { imp.limits = limits(); m.memory = imp.limits; }
        else if (kind === 3) { imp.valtype = b[p++]; imp.mutable = b[p++] === 1; imp.index = m.globals.length; m.globals.push({ type: imp.valtype, mutable: imp.mutable }); }
        else if (kind === 4) { p++; imp.type = u(); imp.index = m.tags.length; m.tags.push(imp.type); m.importedTags++; }
        m.imports.push(imp);
      }
    } else if (id === 3) {
      for (let n = u(); n > 0; n--) m.funcs.push(u());
    } else if (id === 4) {
      for (let n = u(); n > 0; n--) { m.tables.push(b[p++]); limits(); }
    } else if (id === 5) {
      if (u() > 0) m.memory = limits();
    } else if (id === 6) {
      for (let n = u(); n > 0; n--) {
        const type = b[p++]; const mutable = b[p++] === 1;
        m.globals.push({ type, mutable });
        // التعبير الثابت لحد `end` (ما فيهوش ٠x0B جوّه الثوابت اللي بنقابلها غير في LEB/البتات: نمشي تعليمة تعليمة).
        for (;;) {
          const op = b[p++];
          if (op === 0x0b) break;
          if (op === 0x41 || op === 0x42 || op === 0x23 || op === 0xd2) u();
          else if (op === 0x43) p += 4;
          else if (op === 0x44) p += 8;
          else if (op === 0xd0) p++;
          else if (op === 0xfd) { u(); p += 16; }
        }
      }
    } else if (id === 13) {
      for (let n = u(); n > 0; n--) { p++; m.tags.push(u()); }
    } else if (id === 7) {
      for (let n = u(); n > 0; n--) { const nm = name(); const kind = b[p++]; const index = u(); m.exports.push({ name: nm, kind, index }); }
    }
    p = end;
  }
  return m;
}

// ── القيم على القناة ──

const scratch = new DataView(new ArrayBuffer(8));
function encode(type, v, refs) {
  switch (type) {
    case I32: return BigInt.asUintN(64, BigInt(v | 0) & 0xffffffffn);
    case I64: return BigInt.asUintN(64, BigInt(v));
    case F32: scratch.setFloat32(0, Number(v), true); return BigInt(scratch.getUint32(0, true));
    case F64: scratch.setFloat64(0, Number(v), true); return scratch.getBigUint64(0, true);
    default: return refs.toWasm(type, v);
  }
}
function decode(type, x, refs) {
  switch (type) {
    case I32: return Number(BigInt.asIntN(32, x));
    case I64: return BigInt.asIntN(64, x);
    case F32: scratch.setUint32(0, Number(x & 0xffffffffn), true); return scratch.getFloat32(0, true);
    case F64: scratch.setBigUint64(0, x, true); return scratch.getFloat64(0, true);
    default: return refs.fromWasm(type, x);
  }
}

// الفخ نفس صنف المتصفح، عشان الكود اللي بيمسك `WebAssembly.RuntimeError` يشتغل زي ما هو.
export class NativeTrap extends WebAssembly.RuntimeError {}
export class NativeExit extends Error { constructor(code) { super(`exit ${code}`); this.code = code; } }

export function instantiateNative(exe, bytes, imports = {}, { stdio = 'inherit' } = {}) {
  const m = parseModule(bytes);
  const dir = fs.mkdtempSync(nodePath.join(os.tmpdir(), 'ain-wasm-'));
  const inPath = nodePath.join(dir, 'in'), outPath = nodePath.join(dir, 'out');
  execFileSync('mkfifo', [inPath, outPath]);
  const child = spawn(exe, [], { stdio: ['ignore', stdio, stdio], env: { ...process.env, AIN_WASM_IN: inPath, AIN_WASM_OUT: outPath } });
  // نفس ترتيب الوحدة: الداخل الأول (FIFO بيستنى الطرف التاني).
  const wfd = fs.openSync(inPath, 'w');
  const rfd = fs.openSync(outPath, 'r');
  let dead = null;

  const send = (type, ...parts) => {
    const body = Buffer.concat([Buffer.from([type]), ...parts]);
    const head = Buffer.alloc(4); head.writeUInt32LE(body.length);
    fs.writeSync(wfd, Buffer.concat([head, body]));
  };
  const readN = (n) => {
    const buf = Buffer.alloc(n); let got = 0;
    while (got < n) {
      let k;
      try { k = fs.readSync(rfd, buf, got, n - got, null); } catch (e) { if (e.code === 'EAGAIN') continue; throw e; }
      if (k === 0) return null;
      got += k;
    }
    return buf;
  };
  const recv = () => {
    const h = readN(4);
    if (!h) return null;
    const body = readN(h.readUInt32LE(0));
    if (!body) return null;
    let i = 1;
    return {
      type: body[0], body,
      u64() { const v = body.readBigUInt64LE(i); i += 8; return v; },
      u32() { const v = body.readUInt32LE(i); i += 4; return v; },
      rest() { return body.subarray(i); },
    };
  };
  const u64 = (v) => { const b = Buffer.alloc(8); b.writeBigUInt64LE(BigInt.asUintN(64, BigInt(v))); return b; };
  const u32 = (v) => { const b = Buffer.alloc(4); b.writeUInt32LE(v >>> 0); return b; };
  const die = (why) => { dead = why; };
  const check = () => { if (dead) throw new NativeTrap(`instance is dead: ${dead}`); };

  // المراجع: externref رقم في جدول، وfuncref رقم الدالة.
  const externs = [], externIds = new Map();
  const funcObjs = new Map(), funcIds = new Map();
  const refs = {
    toWasm(type, v) {
      if (v === null) return NULL;
      if (type === EXTERNREF) {
        if (!externIds.has(v)) { externIds.set(v, externs.length); externs.push(v); }
        return BigInt(externIds.get(v));
      }
      if (!funcIds.has(v)) throw new TypeError('funcref: not a function of this instance');
      return BigInt(funcIds.get(v));
    },
    fromWasm(type, x) {
      if (x === NULL) return null;
      if (type === EXTERNREF) return externs[Number(x)];
      return funcFor(Number(x));
    },
  };

  // ── الذاكرة: نسخة JS بتتزامن عند كل عبور ──
  let mem = new ArrayBuffer(0), snap = Buffer.alloc(0);
  const hasMemory = !!m.memory;
  const request = (type, ...parts) => {
    send(type, ...parts);
    const r = recv();
    if (!r) { die('channel closed'); throw new NativeTrap('instance died'); }
    if (r.type === 20) { die(r.rest().toString()); throw new NativeTrap(r.rest().toString()); }
    return r;
  };
  const pull = () => {
    if (!hasMemory) return;
    const pages = Number(request(14).u64());
    const len = pages * 65536;
    const data = len ? request(4, u64(0), u32(len)).rest() : Buffer.alloc(0);
    if (data.length !== mem.byteLength) mem = new ArrayBuffer(data.length);
    new Uint8Array(mem).set(data);
    snap = Buffer.from(data);
  };
  const push = () => {
    if (!hasMemory || mem.byteLength === 0) return;
    const now = Buffer.from(mem);
    if (Buffer.compare(now, snap) === 0) return;
    request(6, u64(0), now);
    snap = Buffer.from(now);
  };

  const funcType = (idx) => m.types[m.funcs[idx]];
  // `v128` ما بيعدّيش حدود JS: المتصفح بيرمي `TypeError` (نداء تصدير، أو استيراد بيتنده، أو عام).
  const v128 = (t) => t.params.includes(V128) || t.results.includes(V128);
  const noV128 = (ty) => { if (ty === V128) throw new TypeError('v128 cannot cross into JS'); };
  const importFuncs = m.imports.filter((i) => i.kind === 0);
  const jsImports = importFuncs.map((i) => {
    const f = imports[i.module]?.[i.name];
    if (typeof f !== 'function') throw new TypeError(`import ${i.module}.${i.name} is not a function`);
    return f;
  });

  // نداء تصدير: «نادي» وبعدين خدمة الاستيرادات لحد «نتيجة».
  const call = (idx, args) => {
    check();
    const t = funcType(idx);
    if (v128(t)) throw new TypeError('v128 cannot cross into JS');
    push();
    send(2, u32(idx), ...t.params.map((ty, k) => u64(encode(ty, args[k], refs))));
    for (;;) {
      const r = recv();
      if (!r) { die('channel closed'); throw new NativeTrap('instance died'); }
      if (r.type === 3) {
        const vals = t.results.map((ty) => decode(ty, r.u64(), refs));
        pull();
        return vals.length === 0 ? undefined : vals.length === 1 ? vals[0] : vals;
      }
      if (r.type === 17) {
        const i = r.u32();
        const it = funcType(i);
        const a = v128(it) ? [] : it.params.map((ty) => decode(ty, r.u64(), refs));
        pull();
        let res;
        try { if (v128(it)) throw new TypeError('v128 cannot cross into JS'); res = jsImports[i](...a); } catch (e) {
          if (dead) throw e;
          pull();
          throwInto(e);
          continue;
        }
        const vals = it.results.length === 0 ? [] : it.results.length === 1 ? [res] : [...res];
        push();
        send(3, ...it.results.map((ty, k) => u64(encode(ty, vals[k], refs))));
        continue;
      }
      if (r.type === 23) {
        const id = r.u64(); const n = r.u32(); const words = [];
        for (let k = 0; k < n; k++) words.push(r.u64());
        pull();
        throw exceptionFrom(id, words);
      }
      if (r.type === 20) { die(r.rest().toString()); throw new NativeTrap(r.rest().toString()); }
      if (r.type === 22) { die('exit'); throw new NativeExit(r.u32()); }
      die(`unexpected message ${r.type}`);
      throw new NativeTrap(`unexpected message ${r.type}`);
    }
  };

  // ── الاستثناءات: علامات الوحدة كائنات `WebAssembly.Tag`، والهوية على القناة رقم ──
  const tagObjs = m.tags.map((ti, i) => {
    if (i < m.importedTags) {
      const imp = m.imports.filter((x) => x.kind === 4)[i];
      const t = imports[imp.module]?.[imp.name];
      if (!(t instanceof WebAssembly.Tag)) throw new WebAssembly.LinkError(`tag import ${imp.module}.${imp.name}`);
      return t;
    }
    return new WebAssembly.Tag({ parameters: m.types[ti].params.map((ty) => TYPE_NAMES[ty]) });
  });
  const tagId = (i) => {
    if (i >= m.importedTags) return (1n << 32n) + BigInt(i);
    if (tagObjs[i] === WebAssembly.JSTag) return JSTAG;
    return BigInt(tagObjs.indexOf(tagObjs[i]));
  };
  const throwInto = (e) => {
    if (e instanceof WebAssembly.Exception) {
      for (let i = 0; i < tagObjs.length; i++) {
        if (tagObjs[i] === WebAssembly.JSTag || !e.is(tagObjs[i])) continue;
        const words = [];
        m.types[m.tags[i]].params.forEach((ty, k) => {
          if (ty === V128) throw new TypeError('v128 cannot cross into JS');
          words.push(encode(ty, e.getArg(tagObjs[i], k), refs));
        });
        send(18, u64(tagId(i)), u32(words.length), ...words.map(u64));
        return;
      }
      send(18, u64(FOREIGN), u32(1), u64(refs.toWasm(EXTERNREF, e)));
      return;
    }
    send(18, u64(JSTAG), u32(1), u64(refs.toWasm(EXTERNREF, e)));
  };
  const exceptionFrom = (id, words) => {
    if (id === JSTAG || id === FOREIGN) return refs.fromWasm(EXTERNREF, words[0]);
    const i = tagObjs.findIndex((_, k) => tagId(k) === id);
    const params = m.types[m.tags[i]].params;
    if (params.includes(V128)) return new TypeError('v128 cannot cross into JS');
    return new WebAssembly.Exception(tagObjs[i], params.map((ty, k) => decode(ty, words[k], refs)));
  };

  function funcFor(idx) {
    if (funcObjs.has(idx)) return funcObjs.get(idx);
    const f = idx < importFuncs.length ? jsImports[idx] : (...args) => call(idx, args);
    funcObjs.set(idx, f); funcIds.set(f, idx);
    return f;
  }

  // ── البداية ──
  const inits = [];
  for (const i of m.imports.filter((i) => i.kind === 3)) {
    let v = imports[i.module]?.[i.name];
    if (v && typeof v === 'object' && 'value' in v) v = v.value;
    inits.push(u64(encode(i.valtype, v, refs)));
  }
  for (let i = 0; i < m.importedTags; i++) inits.push(u64(tagId(i)));
  send(1, ...inits);
  const ready = recv();
  if (!ready || ready.type !== 21) {
    const why = ready && ready.type === 20 ? ready.rest().toString() : 'no READY';
    die(why);
    throw new NativeTrap(`instantiation failed: ${why}`);
  }
  pull();

  const exports = {};
  for (const e of m.exports) {
    if (e.kind === 0) exports[e.name] = funcFor(e.index);
    else if (e.kind === 2) {
      exports[e.name] = {
        get buffer() { return mem; },
        grow(n) { check(); push(); const r = Number(BigInt.asIntN(32, request(15, u32(n)).u64())); pull(); if (r < 0) throw new RangeError('memory.grow failed'); return r; },
      };
    } else if (e.kind === 3) {
      const g = m.globals[e.index];
      exports[e.name] = {
        get value() { check(); noV128(g.type); return decode(g.type, request(8, u32(e.index)).u64(), refs); },
        set value(v) { check(); if (!g.mutable) throw new TypeError('immutable global'); noV128(g.type); request(9, u32(e.index), u64(encode(g.type, v, refs))); },
      };
    } else if (e.kind === 4) {
      exports[e.name] = tagObjs[e.index];
    } else if (e.kind === 1) {
      const t = e.index, ty = m.tables[t];
      exports[e.name] = {
        get length() { check(); return Number(request(12, u32(t)).u64()); },
        get(i) { check(); return decode(ty, request(10, u32(t), u32(i)).u64(), refs); },
        set(i, v = null) { check(); request(11, u32(t), u32(i), u64(encode(ty, v, refs))); },
        grow(n, v = null) { check(); const r = Number(BigInt.asIntN(32, request(13, u32(t), u32(n), u64(encode(ty, v, refs))).u64())); if (r < 0) throw new RangeError('table.grow failed'); return r; },
      };
    }
  }

  const close = () => {
    if (!dead) { try { send(16); } catch {} dead = 'closed'; }
    try { fs.closeSync(wfd); } catch {}
    try { fs.closeSync(rfd); } catch {}
    fs.rmSync(dir, { recursive: true, force: true });
    return child;
  };
  return { instance: { exports, close, child } };
}
