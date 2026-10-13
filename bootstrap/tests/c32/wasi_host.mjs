// كعب WASI preview 1 لصف «واسم٣٢» (M14): الاستعمال `node wasi_host.mjs وحدة.wasm [وسيطات...]`.
//
// مضيف صغير فوق node:fs مش `node:wasi`: `fd_readdir` في node:wasi بيرجّع ENOSYS على ويندوز (libuv
// مفيهاش telldir/seekdir هناك)، والمترجم تحت واسي بيعدّ المجلدات عشان يلاقي الوحدات. الدوال هنا هي
// اللي `نظام.واسي` و`تراكب_واسي/حزمة/منصة.عين` والخلفية بيستوردوها بس، بعقد WASI بالحرف. المجلد الحالي
// مفتوح مسبقًا كالمقبض ٣، والمسارات نسبية ليه.
import fs from 'node:fs';
import nodePath from 'node:path';

const [modulePath, ...rest] = process.argv.slice(2);
const args = [modulePath, ...rest].map((a) => Buffer.from(a + '\0', 'utf8'));
const root = process.cwd();
let memory;
class Exit { constructor(code) { this.code = code; } }

const E = { SUCCESS: 0, ACCES: 2, BADF: 8, EXIST: 20, INVAL: 28, IO: 29, ISDIR: 31, NOENT: 44, NOTDIR: 54, NOTEMPTY: 55 };
function errno(e) {
  switch (e && e.code) {
    case 'ENOENT': return E.NOENT;
    case 'EACCES': case 'EPERM': return E.ACCES;
    case 'EEXIST': return E.EXIST;
    case 'ENOTDIR': return E.NOTDIR;
    case 'EISDIR': return E.ISDIR;
    case 'ENOTEMPTY': return E.NOTEMPTY;
    default: return E.IO;
  }
}

const u8 = () => new Uint8Array(memory.buffer);
const dv = () => new DataView(memory.buffer);
const str = (ptr, len) => Buffer.from(memory.buffer, ptr >>> 0, len >>> 0).toString('utf8');

// المقابض: ٠/١/٢ المجاري، ٣ المجلد المفتوح، والباقي ملفات ومجلدات اتفتحت.
const fds = new Map([[3, { dir: true, path: root }]]);
let nextFd = 4;
const resolve = (dirfd, p) => {
  const base = fds.get(dirfd);
  if (!base || !base.dir) return null;
  return nodePath.resolve(base.path, p);
};

function iovecs(iovs, n) {
  const view = dv();
  const out = [];
  for (let i = 0; i < n; i++) {
    out.push([view.getUint32(iovs + 8 * i, true), view.getUint32(iovs + 8 * i + 4, true)]);
  }
  return out;
}

const wasi = {
  args_sizes_get(argcPtr, sizePtr) {
    const view = dv();
    view.setUint32(argcPtr, args.length, true);
    view.setUint32(sizePtr, args.reduce((s, a) => s + a.length, 0), true);
    return E.SUCCESS;
  },
  args_get(argvPtr, bufPtr) {
    const view = dv();
    let off = bufPtr;
    args.forEach((a, i) => {
      view.setUint32(argvPtr + 4 * i, off, true);
      u8().set(a, off);
      off += a.length;
    });
    return E.SUCCESS;
  },
  environ_sizes_get(countPtr, sizePtr) { dv().setUint32(countPtr, 0, true); dv().setUint32(sizePtr, 0, true); return E.SUCCESS; },
  environ_get() { return E.SUCCESS; },
  fd_write(fd, iovs, n, nwrittenPtr) {
    let total = 0;
    try {
      for (const [ptr, len] of iovecs(iovs, n)) {
        const chunk = Buffer.from(memory.buffer, ptr, len);
        if (fd === 1 || fd === 2) {
          let done = 0;
          while (done < len) done += fs.writeSync(fd, chunk, done, len - done);
        } else {
          const f = fds.get(fd);
          if (!f || f.dir) return E.BADF;
          fs.writeSync(f.handle, chunk);
        }
        total += len;
      }
    } catch (e) { return errno(e); }
    dv().setUint32(nwrittenPtr, total, true);
    return E.SUCCESS;
  },
  fd_read(fd, iovs, n, nreadPtr) {
    let total = 0;
    try {
      for (const [ptr, len] of iovecs(iovs, n)) {
        const target = Buffer.from(memory.buffer, ptr, len);
        let got;
        if (fd === 0) got = fs.readSync(0, target, 0, len, null);
        else {
          const f = fds.get(fd);
          if (!f || f.dir) return E.BADF;
          got = fs.readSync(f.handle, target, 0, len, f.pos);
          f.pos += got;
        }
        total += got;
        if (got < len) break;
      }
    } catch (e) { return errno(e); }
    dv().setUint32(nreadPtr, total, true);
    return E.SUCCESS;
  },
  // القراية والكتابة عند مكان (`ملف.اقرا_عند`/`اكتب_عند`، و`ملف.روح_ل` فوقهم): مكان المقبض الجاري ما بيتحركش.
  fd_pread(fd, iovs, n, offset, nreadPtr) {
    const f = fds.get(fd);
    if (!f || f.dir) return E.BADF;
    let total = 0;
    try {
      for (const [ptr, len] of iovecs(iovs, n)) {
        const got = fs.readSync(f.handle, Buffer.from(memory.buffer, ptr, len), 0, len, Number(offset) + total);
        total += got;
        if (got < len) break;
      }
    } catch (e) { return errno(e); }
    dv().setUint32(nreadPtr, total, true);
    return E.SUCCESS;
  },
  fd_pwrite(fd, iovs, n, offset, nwrittenPtr) {
    const f = fds.get(fd);
    if (!f || f.dir) return E.BADF;
    let total = 0;
    try {
      for (const [ptr, len] of iovecs(iovs, n)) {
        let done = 0;
        while (done < len) {
          done += fs.writeSync(f.handle, Buffer.from(memory.buffer, ptr, len), done, len - done, Number(offset) + total + done);
        }
        total += len;
      }
    } catch (e) { return errno(e); }
    dv().setUint32(nwrittenPtr, total, true);
    return E.SUCCESS;
  },
  fd_close(fd) {
    const f = fds.get(fd);
    if (!f) return E.BADF;
    if (!f.dir) fs.closeSync(f.handle);
    fds.delete(fd);
    return E.SUCCESS;
  },
  fd_filestat_get(fd, buf) {
    const f = fds.get(fd);
    if (!f) return E.BADF;
    try {
      const st = f.dir ? fs.statSync(f.path) : fs.fstatSync(f.handle);
      writeFilestat(buf, st);
    } catch (e) { return errno(e); }
    return E.SUCCESS;
  },
  path_open(dirfd, dirflags, pathPtr, pathLen, oflags, rightsLo, rightsHi, fdflags, fdPtr) {
    const p = resolve(dirfd, str(pathPtr, pathLen));
    if (p === null) return E.BADF;
    try {
      if (oflags & 2) {
        if (!fs.statSync(p).isDirectory()) return E.NOTDIR;
        fds.set(nextFd, { dir: true, path: p });
      } else {
        const flags = (oflags & 1) ? ((oflags & 8) ? 'w+' : 'a+') : 'r';
        const handle = fs.openSync(p, flags);
        if (fs.fstatSync(handle).isDirectory()) { fs.closeSync(handle); return E.ISDIR; }
        fds.set(nextFd, { dir: false, handle, pos: 0, path: p });
      }
    } catch (e) { return errno(e); }
    dv().setUint32(fdPtr, nextFd, true);
    nextFd += 1;
    return E.SUCCESS;
  },
  fd_readdir(fd, buf, bufLen, cookie, bufusedPtr) {
    const f = fds.get(fd);
    if (!f || !f.dir) return E.BADF;
    let entries;
    try { entries = fs.readdirSync(f.path, { withFileTypes: true }); } catch (e) { return errno(e); }
    const out = Buffer.alloc(bufLen);
    let used = 0;
    for (let i = Number(cookie); i < entries.length && used < bufLen; i++) {
      const name = Buffer.from(entries[i].name, 'utf8');
      const head = Buffer.alloc(24);
      head.writeBigUInt64LE(BigInt(i + 1), 0);
      head.writeBigUInt64LE(0n, 8);
      head.writeUInt32LE(name.length, 16);
      head.writeUInt8(entries[i].isDirectory() ? 3 : (entries[i].isFile() ? 4 : 0), 20);
      const whole = Buffer.concat([head, name]);
      const take = Math.min(whole.length, bufLen - used);
      whole.copy(out, used, 0, take);
      used += take;
    }
    u8().set(out.subarray(0, used), buf);
    dv().setUint32(bufusedPtr, used, true);
    return E.SUCCESS;
  },
  path_filestat_get(dirfd, flags, pathPtr, pathLen, buf) {
    const p = resolve(dirfd, str(pathPtr, pathLen));
    if (p === null) return E.BADF;
    try { writeFilestat(buf, fs.statSync(p)); } catch (e) { return errno(e); }
    return E.SUCCESS;
  },
  path_create_directory(dirfd, pathPtr, pathLen) {
    const p = resolve(dirfd, str(pathPtr, pathLen));
    if (p === null) return E.BADF;
    try { fs.mkdirSync(p); } catch (e) { return errno(e); }
    return E.SUCCESS;
  },
  path_remove_directory(dirfd, pathPtr, pathLen) {
    const p = resolve(dirfd, str(pathPtr, pathLen));
    if (p === null) return E.BADF;
    try { fs.rmdirSync(p); } catch (e) { return errno(e); }
    return E.SUCCESS;
  },
  path_unlink_file(dirfd, pathPtr, pathLen) {
    const p = resolve(dirfd, str(pathPtr, pathLen));
    if (p === null) return E.BADF;
    try { fs.unlinkSync(p); } catch (e) { return errno(e); }
    return E.SUCCESS;
  },
  // الساعة الرتيبة (١) والحقيقية (٠) بالنانوثانية؛ `--وقّت` في المترجم بيستعملها.
  clock_time_get(id, precision, timePtr) {
    const ns = id === 0 ? BigInt(Date.now()) * 1000000n : process.hrtime.bigint();
    dv().setBigUint64(timePtr, ns, true);
    return E.SUCCESS;
  },
  // `وقت.نام_لحد` على واسي: اشتراك ساعة واحد (٤٨ بايت)، والموعد مطلق لو الراية ١ وإلا مدة. النوم بـ`Atomics.wait`.
  poll_oneoff(inPtr, outPtr, n, neventsPtr) {
    const view = dv();
    let written = 0;
    for (let i = 0; i < n; i++) {
      const sub = inPtr + 48 * i;
      if (view.getUint8(sub + 8) !== 0) return E.INVAL;
      const id = view.getUint32(sub + 16, true);
      const timeout = view.getBigUint64(sub + 24, true);
      const absolute = (view.getUint16(sub + 40, true) & 1) !== 0;
      const now = id === 0 ? BigInt(Date.now()) * 1000000n : process.hrtime.bigint();
      const wait = absolute ? timeout - now : timeout;
      if (wait > 0n) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, Number(wait) / 1e6);
      const ev = outPtr + 32 * written;
      for (let b = 0; b < 32; b++) dv().setUint8(ev + b, 0);
      dv().setBigUint64(ev, view.getBigUint64(sub, true), true);
      written += 1;
    }
    dv().setUint32(neventsPtr, written, true);
    return E.SUCCESS;
  },
  proc_exit(code) { throw new Exit(code); },
};

function writeFilestat(buf, st) {
  const view = dv();
  for (let i = 0; i < 64; i++) view.setUint8(buf + i, 0);
  view.setUint8(buf + 16, st.isDirectory() ? 3 : (st.isFile() ? 4 : 0));
  view.setBigUint64(buf + 24, 1n, true);
  view.setBigUint64(buf + 32, BigInt(st.size), true);
}

const module = await WebAssembly.compile(fs.readFileSync(modulePath));
const instance = await WebAssembly.instantiate(module, { wasi_snapshot_preview1: wasi });
memory = instance.exports.memory;
let code = 0;
try {
  instance.exports._start();
} catch (e) {
  if (e instanceof Exit) code = e.code;
  else { fs.writeSync(2, String(e && e.stack || e) + '\n'); code = 134; }
}
process.exitCode = code;
