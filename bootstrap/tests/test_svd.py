"""M16 W-24 -- ``عين اربط ملف.svd``: an Ain chip module from CMSIS-SVD.

No vendor SVD ships with the repository, so the input is a synthetic device that exercises what real files use:
``derivedFrom`` on a peripheral and on a register, a ``dim`` register array with ``%s``, a ``dim`` cluster with
nested registers, register properties inherited from device/peripheral/cluster (``size``, ``access``), fields by
``bitOffset``/``bitWidth``, ``lsb``/``msb`` and ``bitRange``, enumerated values (hex, decimal, ``#`` binary),
interrupts, XML comments, entities and a processing instruction.

Two judges:

* **Round trip.** Python's ``xml.etree`` is the oracle: it walks the same file and computes every register
  address, field shift and mask, enumerated value and interrupt number; the test writes an Ain program that
  prints each of them from the generated module and compares line by line -- a missing name fails the build,
  a wrong value fails the comparison. Read-only registers must have no ``_اكتب``.
* **Hardware.** The UART0 peripheral sits where QEMU ``virt`` has its 16550, so a program writes "Hi" through the
  generated ``_اكتب`` after polling ``LSR.THRE`` through ``_اقرا`` and the field constants, on RV32.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_c32_corpus import qemu  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")

SVD = """<?xml version="1.0" encoding="utf-8"?>
<!-- جهاز تجريبي لـ«عين اربط» -->
<device schemaVersion="1.3" xmlns:xs="http://www.w3.org/2001/XMLSchema-instance">
  <name>AinTestChip</name>
  <description>Test chip &amp; friends</description>
  <size>32</size>
  <access>read-write</access>
  <peripherals>
    <peripheral>
      <name>UART0</name>
      <description>16550 &lt;compatible&gt; UART</description>
      <baseAddress>0x10000000</baseAddress>
      <size>8</size>
      <interrupt><name>UART0_IRQ</name><value>10</value></interrupt>
      <registers>
        <register>
          <name>THR</name>
          <description>Transmit holding</description>
          <addressOffset>0x0</addressOffset>
          <access>write-only</access>
        </register>
        <register>
          <name>LSR</name>
          <addressOffset>5</addressOffset>
          <access>read-only</access>
          <resetValue>0x60</resetValue>
          <fields>
            <field>
              <name>THRE</name>
              <bitOffset>5</bitOffset>
              <bitWidth>1</bitWidth>
              <enumeratedValues>
                <enumeratedValue><name>BUSY</name><value>0</value></enumeratedValue>
                <enumeratedValue><name>EMPTY</name><value>#1</value></enumeratedValue>
              </enumeratedValues>
            </field>
            <field><name>DR</name><bitRange>[0:0]</bitRange></field>
          </fields>
        </register>
        <register>
          <name>LCR</name>
          <addressOffset>3</addressOffset>
          <fields>
            <field><name>WLS</name><lsb>0</lsb><msb>1</msb>
              <enumeratedValues>
                <enumeratedValue><name>BITS8</name><value>0x3</value></enumeratedValue>
                <enumeratedValue><name>ANY</name><value>#1x</value></enumeratedValue>
              </enumeratedValues>
            </field>
          </fields>
        </register>
      </registers>
    </peripheral>
    <peripheral derivedFrom="UART0">
      <name>UART1</name>
      <baseAddress>0x10001000</baseAddress>
    </peripheral>
    <peripheral>
      <name>GPIO</name>
      <baseAddress>0x40000000</baseAddress>
      <interrupt><name>GPIO_IRQ</name><value>3</value></interrupt>
      <registers>
        <register>
          <dim>4</dim>
          <dimIncrement>4</dimIncrement>
          <name>OUT%s</name>
          <addressOffset>0x10</addressOffset>
          <fields><field><name>LEVEL</name><bitOffset>0</bitOffset><bitWidth>12</bitWidth></field></fields>
        </register>
        <register>
          <name>IN</name>
          <addressOffset>0x30</addressOffset>
          <access>read-only</access>
          <fields><field><name>SYNC</name><bitOffset>31</bitOffset></field></fields>
        </register>
        <register derivedFrom="IN">
          <name>MIRROR</name>
          <addressOffset>0x40</addressOffset>
        </register>
        <cluster>
          <dim>2</dim>
          <dimIncrement>0x20</dimIncrement>
          <dimIndex>A,B</dimIndex>
          <name>PIN[%s]</name>
          <addressOffset>0x100</addressOffset>
          <size>16</size>
          <register>
            <name>CTRL</name>
            <addressOffset>0x0</addressOffset>
            <fields><field><name>MODE</name><bitRange>[7:4]</bitRange></field></fields>
          </register>
          <register>
            <name>STATUS</name>
            <addressOffset>0x4</addressOffset>
            <access>read-only</access>
          </register>
        </cluster>
      </registers>
    </peripheral>
  </peripherals>
</device>
"""


def num(text: "str | None") -> "int | None":
    if text is None:
        return None
    t = text.strip()
    if t.lower().startswith("0x"):
        return int(t, 16)
    if t.startswith("#"):
        return int(t[1:], 2) if re.fullmatch(r"[01]+", t[1:]) else None
    return int(t) if t.isdigit() else None


def oracle() -> "tuple[list[tuple[str, int]], list[str], list[str]]":
    """(name, value) for every constant, register names that must read, and ones that must not write."""
    root = ET.fromstring(SVD.split("?>", 1)[1])
    out: "list[tuple[str, int]]" = []
    readable: "list[str]" = []
    readonly: "list[str]" = []
    periph = {p.findtext("name"): p for p in root.iter("peripheral")}
    irqs = []

    def props(el, base):
        d = dict(base)
        if el.findtext("size"):
            d["size"] = num(el.findtext("size"))
        if el.findtext("access"):
            d["access"] = el.findtext("access")
        return d

    def fields(reg, name):
        for f in reg.findall("fields/field"):
            if f.findtext("bitOffset") is not None:
                lsb, width = num(f.findtext("bitOffset")), num(f.findtext("bitWidth")) or 1
            elif f.findtext("lsb") is not None:
                lsb = num(f.findtext("lsb"))
                width = num(f.findtext("msb")) - lsb + 1
            else:
                m = re.fullmatch(r"\[(\d+):(\d+)\]", f.findtext("bitRange"))
                lsb, width = int(m.group(2)), int(m.group(1)) - int(m.group(2)) + 1
            fname = name + "_" + f.findtext("name")
            out.append((fname + "_زحف", lsb))
            out.append((fname + "_قناع", ((1 << width) - 1) << lsb))
            for e in f.findall("enumeratedValues/enumeratedValue"):
                v = num(e.findtext("value"))
                if v is not None:
                    out.append((fname + "_" + e.findtext("name"), v))

    def registers(container, pname, prefix, base, d):
        siblings = {r.findtext("name"): r for r in container.findall("register")}
        for el in container:
            if el.tag not in ("register", "cluster"):
                continue
            off = num(el.findtext("addressOffset")) or 0
            d2 = props(el, d)
            dim = num(el.findtext("dim"))
            count, step = (dim, num(el.findtext("dimIncrement"))) if dim else (1, 0)
            idx = el.findtext("dimIndex").split(",") if el.findtext("dimIndex") else [str(i) for i in range(count)]
            for i in range(count):
                index = idx[i] if dim else ""
                nm = el.findtext("name").replace("[%s]", "%s").replace("%s", index)
                addr = base + off + i * step
                if el.tag == "cluster":
                    registers(el, pname, prefix + nm + "_", addr, d2)
                    continue
                full = pname + "_" + prefix + nm
                out.append((full, addr))
                if d2["access"] != "write-only":
                    readable.append(full)
                if d2["access"] == "read-only":
                    readonly.append(full)
                src = el
                if el.get("derivedFrom"):
                    src = siblings[el.get("derivedFrom")]
                fields(src, full)

    base_props = props(root, {"size": 32, "access": "read-write"})
    for p in root.iter("peripheral"):
        pname = p.findtext("name")
        src = periph[p.get("derivedFrom")] if p.get("derivedFrom") else p
        d = props(src, base_props)
        d = props(p, d)
        base = num(p.findtext("baseAddress"))
        out.append((pname + "_أساس", base))
        registers(src.find("registers"), pname, "", base, d)
        for irq in p.findall("interrupt"):
            out.append(("مقاطعة_" + irq.findtext("name"), num(irq.findtext("value"))))
            irqs.append(num(irq.findtext("value")))
    out.append(("عدد_المقاطعات", max(irqs) + 1))
    return out, readable, readonly


UART = """\
هات chip

دالة ابعت(ح: ط٨) {
    طول ما (chip.UART0_LSR_اقرا() & (chip.UART0_LSR_THRE_قناع زي ط٨)) == ٠ { }
    chip.UART0_THR_اكتب(ح)
}

دالة ابدأ() {
    ابعت(٧٢)
    ابعت(١٠٥)
    ابعت(١٠)
    اطبع("{chip.الشريحة} {chip.UART0_LSR_THRE_EMPTY}")
}
"""


class Svd(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-svd-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        svd = os.path.join(cls._tmp.name, "chip.svd")
        with open(svd, "w", encoding="utf-8", newline="\n") as f:
            f.write(SVD)
        cls.module = os.path.join(cls._tmp.name, "chip.عين")
        cls.generated = subprocess.run([cls._exe, "اربط", svd, "--ناتج", cls.module], capture_output=True, timeout=120)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build(self, name: str, text: str, *args: str) -> "tuple[subprocess.CompletedProcess, str]":
        assert self._tmp
        src = os.path.join(self._tmp.name, name + ".عين")
        with open(src, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        out = os.path.join(self._tmp.name, "img_%d%s" % (abs(hash(name)), ".elf" if "--هدف" in args else ".exe"))
        done = subprocess.run([self._exe, "ابني", src, "--مكتبة", LIBRARY, "--من_غير_مخزن", *args, "--ناتج", out],
                              capture_output=True, timeout=300)
        return done, out

    def test_generates(self) -> None:
        self.assertEqual(0, self.generated.returncode, self.generated.stderr.decode("utf-8", "replace"))

    def test_round_trip_against_xml_etree(self) -> None:
        self.assertEqual(0, self.generated.returncode, self.generated.stderr.decode("utf-8", "replace"))
        constants, readable, readonly = oracle()
        lines = ["هات chip", "", "دالة ابدأ() {"]
        for name, _ in constants:
            lines.append('    اطبع("%s {chip.%s زي ط٦٤}")' % (name, name))
        lines.append("}")
        done, exe = self.build("قيم", "\n".join(lines) + "\n")
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace")[:3000])
        ran = subprocess.run([exe], capture_output=True, timeout=60)
        expected = "".join("%s %d\n" % (n, v) for n, v in constants)
        self.assertEqual(expected, ran.stdout.decode("utf-8").replace("\r\n", "\n"))
        with open(self.module, encoding="utf-8") as f:
            module = f.read()
        for name in readable:
            self.assertIn("عام دالة %s_اقرا()" % name, module)
        for name in readonly:
            self.assertNotIn("عام دالة %s_اكتب(" % name, module)
        self.assertIn("Test chip & friends", module)

    @unittest.skipUnless(qemu("qemu-system-riscv32"), "QEMU not installed")
    def test_uart_on_virt(self) -> None:
        self.assertEqual(0, self.generated.returncode, self.generated.stderr.decode("utf-8", "replace"))
        done, elf = self.build("يوارت", UART, "--هدف", "ريسك٣٢")
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace"))
        ran = subprocess.run([qemu("qemu-system-riscv32"), "-M", "virt", "-bios", "none", "-kernel", elf, "-display",
                              "none", "-monitor", "none", "-serial", "stdio", "-semihosting-config",
                              "enable=on,target=native"], capture_output=True, timeout=60)
        out = ran.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
        self.assertIn("Hi\n", out)
        self.assertIn("AinTestChip 1\n", out)

    def test_not_svd_is_refused(self) -> None:
        assert self._tmp
        bad = os.path.join(self._tmp.name, "bad.svd")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("<foo><bar></foo>")
        done = subprocess.run([self._exe, "اربط", bad], capture_output=True, timeout=60)
        self.assertNotEqual(0, done.returncode)


if __name__ == "__main__":
    unittest.main()
