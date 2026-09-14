/* QEMU virt (riscv32): الرام من 0x80000000، ١٢٨ ميجا. */
MEMORY { RAM (rwx) : ORIGIN = 0x80000000, LENGTH = 128M }
ENTRY(_start)
SECTIONS {
  .text : { KEEP(*(.text.start)) *(.text*) } > RAM
  .rodata : { *(.rodata*) *(.srodata*) } > RAM
  .data : { *(.data*) *(.sdata*) } > RAM
  .bss : { __bss_start = .; *(.bss*) *(.sbss*) *(COMMON) __bss_end = .; } > RAM
  __heap_start = ALIGN(16);
  __stack_top = ORIGIN(RAM) + LENGTH(RAM);
}
