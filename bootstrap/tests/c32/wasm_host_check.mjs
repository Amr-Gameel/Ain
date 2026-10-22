// مقارنة مكتبة واسم مرفوعة (`wasm_native_host.mjs`) بـ`WebAssembly` بتاع node على نفس السيناريو:
// `node wasm_host_check.mjs <سيناريو> وحدة.wasm صورة`. بيطبع سجل الاتنين، وبيطلع بـ٠ لو متطابقين.
//
// الفخ بيقفل النسخة الأصلية (مفيش فكّ للمكدس)، فكل نداء متوقع يفخّ بياخد نسخة جديدة لوحده.
import fs from 'node:fs';
import { instantiateNative } from './wasm_native_host.mjs';

const [scenario, wasmPath, exe] = process.argv.slice(2);
const bytes = fs.readFileSync(wasmPath);

const show = (v) => typeof v === 'function' ? 'function' : v === undefined ? 'undefined' : v;
const outcome = (f) => {
  try { return show(f()); } catch (e) { return e instanceof WebAssembly.RuntimeError ? 'trap' : 'throw ' + e.constructor.name; }
};

const scenarios = {
  // استيراد وتصدير بكل الأنواع، والذاكرة من JS، ونداء جوّه نداء، و`call_indirect` من clang.
  calls: {
    imports(log, self) {
      return { env: {
        log_i32: (x) => { log.push(['log', x]); },
        add_f64: (a, b) => a + b + 0.25,
        get_i64: (x) => x * 7n - 1n,
        back: (n) => self().exports.recurse(n) + 1,
      } };
    },
    steps: [
      (e) => e.add(2, 0x7fffffff), (e) => e.bump(), (e) => e.bump(), (e) => e.mix(1.5, 2.25),
      (e) => e.big(-12345678901234n),
      (e) => { const p = e.fill(30); return Buffer.from(e.memory.buffer, p, 30).toString(); },
      (e) => { const p = e.fill(5); new Uint8Array(e.memory.buffer).set([1, 2, 3, 4, 5], p); return e.sum(p, 5); },
      (e) => [e.apply(0, 21), e.apply(1, 9)], (e) => e.recurse(5), (e) => e.div(7, 2),
    ],
    traps: [(e) => e.div(7, 0)],
  },
  // `externref`: جدول بيكبر ويتملا، وقيم JS بترجع هي نفسها.
  externref: {
    imports(log) {
      const objs = [{ a: 1 }, 'str', 42, undefined];
      this.objs = objs;
      return { env: { use: (r, x) => { log.push(['use', r]); return x + 1; }, make: (x) => objs[x % 4] } };
    },
    steps: [
      (e, s) => e.keep(s.objs[0]), (e) => e.keep(null), (e, s) => e.get(0) === s.objs[0], (e) => e.get(1),
      (e) => e.size(), (e) => e.nul(), (e) => e.touse(0, 5), (e) => e.mk(1), (e) => e.mk(3),
      (e) => e.get(3) === undefined, (e) => e.fillnull(0, 2), (e) => e.get(0),
    ],
    traps: [(e) => e.oob(99)],
  },
  // وحدة مكتوبة باليد: عوام وجدول مستوردين، وعناصر نشطة وسلبية ومعلنة، و`table.*`، و`ref.*`،
  // و`call_indirect` على جدول غير الأول، و`select` بنوع، ومحلي `funcref`، وقسم بداية.
  tables: {
    imports(log) {
      const tbl = new WebAssembly.Table({ initial: 4, element: 'anyfunc' });
      return { env: { g_base: 1, g_add: 7, g_f: 0.5, tbl, cb: (x) => { log.push(['cb', x]); return x * 10; } } };
    },
    steps: [
      (e) => e.callt(3, 0), (e) => e.call0(3, 1), (e) => e.call0(3, 2), (e) => e.bump(), (e) => e.counter.value,
      (e) => e.base.value, (e) => e.loc(), (e) => e.size(), (e) => e.grow(2), (e) => e.size(), (e) => e.callt(4, 3),
      (e) => e.init(2), (e) => e.callt(5, 2), (e) => e.drop(), (e) => e.copy(), (e) => e.callt(7, 0),
      (e) => e.gf(1.25), (e) => e.sel(1)(4), (e) => e.sel(0), (e) => e.isnull(null), (e) => e.isnull(e.getf(0)),
      (e) => e.gref(), (e) => e.t1.length, (e) => e.t1.get(0)(3), (e) => { e.t1.set(1, e.getf(0)); return e.callt(2, 1); },
      (e) => e.t1.grow(1), (e) => e.t1.length, (e) => { e.counter.value = 5; return e.bump(); },
    ],
    traps: [
      (e) => e.callt(3, 1), (e) => e.bad(), (e) => e.call0(3, 0), (e) => e.call0(3, 9), (e) => e.init(4),
      (e) => { e.drop(); return e.init(0); }, (e) => e.callt(3, 2),
    ],
  },
  // الاستثناءات: ‏`try_table`/`exnref` والقديمة، ورايحة جاية مع JS. الاستثناء اللي بيعدّي من JS والنسخة بتفضل عايشة.
  exceptions: {
    imports(log, self) {
      this.err = new Error('boom');
      const tagE = new WebAssembly.Tag({ parameters: ['i32'] });
      return { env: {
        jsthrow: (x) => { log.push(['jsthrow', x]); if (x & 1) throw this.err; },
        wasmthrow: (x) => { throw new WebAssembly.Exception(tagE, [x * 2]); },
        cb: (x) => self().exports.escape(x),
        tagE, jstag: WebAssembly.JSTag,
      } };
    },
    steps: [
      (e) => e.basic(0), (e) => e.basic(3), (e) => e.ref(5), (e) => e.all(2), (e) => e.all(9), (e) => e.nomatch(4),
      (e) => { try { return e.escape(3); } catch (x) { return [x instanceof WebAssembly.Exception, x.is(e.t0), x.getArg(e.t0, 0), x.getArg(e.t0, 1)]; } },
      (e) => e.jscatch(2), (e) => e.jscatch(3), // ‏node 22 ما بيمسكش بـ`JSTag` لسه (المواصفة بتمسك): الاتنين بيوصّلوا نفس القيمة.
      (e, s) => { try { return e.jstag(3) === s.err; } catch (x) { return x === s.err; } }, (e) => e.jstag(2), (e) => e.jswasm(5),
      (e, s) => { try { return e.through(1); } catch (x) { return x === s.err; } }, (e) => e.through(2),
      (e) => { try { return e.rethrowout(4); } catch (x) { return [x.is(e.t0), x.getArg(e.t0, 0), x.getArg(e.t0, 1)]; } },
      (e) => e.stress(100000), (e) => e.vpay(41), (e) => e.nested(5),
      (e, s) => { try { return e.jsref(1); } catch (x) { return x === s.err; } }, (e) => e.jsref(2),
      (e) => e.basic(1),
    ],
    traps: [(e) => e.trapin(0)],
  },
  // القديمة (`try`/`catch`/`delegate`/`rethrow`) في وحدة لوحدها: node ٢٦ بيرفض الخلط مع `try_table`.
  exceptions_legacy: {
    imports(log, self) { return scenarios.exceptions.imports.call(this, log, self); },
    steps: [
      (e) => e.legacy(0), (e) => e.legacy(1), (e) => e.legacy(2), (e) => e.deleg(0), (e) => e.deleg(4),
      (e) => { try { return e.escape(3); } catch (x) { return [x instanceof WebAssembly.Exception, x.is(e.t0), x.getArg(e.t0, 0), x.getArg(e.t0, 1)]; } },
      (e) => e.legloop(1000), (e) => e.through(2),
    ],
  },
};

function run(make) {
  const sc = scenarios[scenario];
  const log = [];
  const live = [];
  const instance = () => {
    let inst;
    inst = make(sc.imports.call(sc, log, () => inst));
    live.push(inst);
    return inst;
  };
  const main = instance();
  for (const step of sc.steps) log.push(outcome(() => step(main.exports, sc)));
  for (const step of sc.traps || []) { const t = instance(); log.push(outcome(() => step(t.exports, sc))); }
  for (const i of live) i.close?.();
  return log;
}

const json = (x) => JSON.stringify(x, (k, v) => (typeof v === 'bigint' ? `${v}n` : v));
const ref = json(run((imports) => new WebAssembly.Instance(new WebAssembly.Module(bytes), imports)));
const got = json(run((imports) => instantiateNative(exe, bytes, imports, { stdio: 'ignore' }).instance));
console.log(ref);
console.log(got);
process.exit(ref === got ? 0 : 1);
