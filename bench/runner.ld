SECTIONS {
  .vectors 0x00100000 : { *(.vectors) }
  .text    0x00100080 : { *(.text) }
}
