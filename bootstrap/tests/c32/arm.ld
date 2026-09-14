/* QEMU mps2-an500 (Cortex-M7): الكود والبيانات في SSRAM1 عند 0، والمكدس في SSRAM2/3، والكومة في PSRAM. */
MEMORY {
  CODE (rwx) : ORIGIN = 0x00000000, LENGTH = 4M
  RAM  (rwx) : ORIGIN = 0x20000000, LENGTH = 4M
  HEAP (rw)  : ORIGIN = 0x60000000, LENGTH = 16M
}
ENTRY(ain_reset)
SECTIONS {
  .vectors : { KEEP(*(.vectors)) } > CODE
  .text : { *(.text*) } > CODE
  .rodata : { *(.rodata*) } > CODE
  .data : { *(.data*) } > CODE
  .bss : { __bss_start = .; *(.bss*) *(COMMON) __bss_end = .; } > CODE
  __stack_top = ORIGIN(RAM) + LENGTH(RAM);
  __heap_start = ORIGIN(HEAP);
  __heap_end = ORIGIN(HEAP) + LENGTH(HEAP);
}
