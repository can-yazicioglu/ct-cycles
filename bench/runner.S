# The program around every measured function. It runs from reset, once per input.
#
# The bench writes the call block and the buffers into memory before each call, so the program
# holds no test data, and it is byte for byte the same for all functions and all inputs of a core.
# TIMING_CSR is the control register that holds the timing mode. Hazard3 has none, and its build leaves it out.
# SEED_CSR sets the random numbers behind the dummy instructions of Ibex, and only one program uses it.

#include "layout.h"

  .option norvc          # every instruction here is one word wide
  .option norelax

  .section .vectors, "ax"
  j     trap             # every trap arrives here and ends the run as a failure

  .text
  .globl _start
_start:
  li    s0, MMIO
  li    s1, CALL_BLOCK
  li    sp, STACK_TOP

#ifdef SEED_CSR
  lw    t0, CALL_SEED(s1)
  csrw  SEED_CSR, t0
#endif

  # Set the mode, read it back and report what the core says.
#ifdef TIMING_CSR
  lw    t0, CALL_MODE(s1)
  csrw  TIMING_CSR, t0
  nop
  nop
  nop
  nop
  csrr  t1, TIMING_CSR
#else
  li    t1, 0
#endif
  sw    t1, MMIO_MODE(s0)

call:
  sw    x0, MMIO_READY(s0)   # the bench fills in arguments and buffers now, or ends the run
  lw    t1, CALL_TARGET(s1)
  lw    a0, CALL_ARGS+0(s1)
  lw    a1, CALL_ARGS+4(s1)
  lw    a2, CALL_ARGS+8(s1)
  lw    a3, CALL_ARGS+12(s1)
  j     marked

  .balign 64
marked:
  nop
  sw    x0, MMIO_MARK(s0)    # the clock starts when the memory accepts this store
  .globl call_site
call_site:
  jalr  ra, 0(t1)
  .globl return_site
return_site:
  sw    x0, MMIO_MARK(s0)    # and stops when it accepts this one
  sw    a0, MMIO_RESULT(s0)
  j     call

trap:
  li    s0, MMIO
  sw    x0, MMIO_TRAP(s0)
2:
  j     2b
