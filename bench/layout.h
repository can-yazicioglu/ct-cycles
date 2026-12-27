// Addresses shared by the program in the simulated memory and the bench.
// Plain defines, because the assembler reads this file too.
#ifndef CT_CYCLES_LAYOUT_H
#define CT_CYCLES_LAYOUT_H

#define RAM_BASE     0x00100000
#define RAM_SIZE     0x00080000
#define BOOT_ADDR    0x00100080

#define CODE_BASE    0x00110000  // the measured function starts here, or 2 bytes later
#define HELPER_BASE  0x00118000  // memcpy and other helpers that a compiler may call
#define DATA_BASE    0x00120000  // constants and variables of the measured function
#define BUFFER_BASE  0x00130000  // buffers that the function reads and writes
#define CALL_BLOCK   0x00140000  // arguments, written by the bench
#define STACK_TOP    0x00150000

// Offsets in the call block
#define CALL_MODE    0
#define CALL_TARGET  4
#define CALL_ARGS    8
#define CALL_SEED    24  // for random dummy instructions, only on Ibex

// Stores to these addresses talk to the bench
#define MMIO         0x00020000
#define MMIO_MODE    0
#define MMIO_READY   4
#define MMIO_MARK    8
#define MMIO_RESULT  12
#define MMIO_TRAP    16

#endif
