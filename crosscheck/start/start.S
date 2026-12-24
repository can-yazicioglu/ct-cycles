# Start-up program: calls one function several times and marks every call on the data bus.
#
# The test bench writes the parameter block before it releases the reset, and the arguments before
# every call. The stores to the mark block tell it how far the program is. The same source serves both
# cores, only the number of the control register that holds the timing mode differs (MODE_CSR, set by
# build.py).
#
# The layout constants are shared with sim/bench.cc.

        .equ    PARAMETERS, 0x00210000      # read by this program, written by the test bench
        .equ    STACK_TOP,  0x00230000
        .equ    MARKS,      0x00240000      # written by this program, watched by the test bench

        # Offsets in the parameter block.
        .equ    PARAMETER_MODE,     0       # value for the control register
        .equ    PARAMETER_ENTRY,    4       # entry address of the function
        .equ    PARAMETER_A0,       8       # four argument registers, written anew for every call
        .equ    PARAMETER_CALLS,    24      # number of calls

        # Offsets in the mark block.
        .equ    MARK_START,     0           # the clock starts
        .equ    MARK_STOP,      4           # the clock stops
        .equ    MARK_MODE,      8           # control register as read back
        .equ    MARK_PREPARE,   12          # asks for the arguments and the buffers of the next call
        .equ    MARK_RESULT,    16          # a0 after the call
        .equ    MARK_DONE,      20          # all calls are finished
        .equ    MARK_TRAP,      24          # an exception was taken, the value is its cause

        .equ    LEADING_NOPS,   4           # between the jump to a timed call and its first store

        # All instructions of this file are 32 bits wide. The function under test may start at any
        # even address, the call itself always sits on whole words.
        .option norvc

        .text

# Exception table. Both cores enter it at the base for an exception and at an offset for an
# interrupt. None of them is expected, so every entry leads to the same place.
vectors:
        .rept   32
        j       trap
        .endr

# Reset address: 0x80 behind the start of the table. Ibex fixes this distance.
reset:
        li      sp, STACK_TOP
        li      s0, MARKS
        li      s1, PARAMETERS

        lw      t0, PARAMETER_MODE(s1)
        csrw    MODE_CSR, t0
        csrr    t0, MODE_CSR
        sw      t0, MARK_MODE(s0)

        lw      s2, PARAMETER_CALLS(s1)
next_call:
        sw      x0, MARK_PREPARE(s0)
        lw      t1, PARAMETER_ENTRY(s1)
        lw      a0, PARAMETER_A0 + 0(s1)
        lw      a1, PARAMETER_A0 + 4(s1)
        lw      a2, PARAMETER_A0 + 8(s1)
        lw      a3, PARAMETER_A0 + 12(s1)
        # The remaining registers a function may change start from the same value in every call.
        li      a4, 0
        li      a5, 0
        li      a6, 0
        li      a7, 0
        li      t0, 0
        li      t2, 0
        li      t3, 0
        li      t4, 0
        li      t5, 0
        li      t6, 0
        j       timed_call

# The timed call. The jump to a fixed alignment and the instructions without effect give the first
# store the same surroundings in every run, whatever came before.
        .balign 64
timed_call:
        .rept   LEADING_NOPS
        nop
        .endr
        sw      x0, MARK_START(s0)
        jalr    ra, 0(t1)
        sw      x0, MARK_STOP(s0)

        sw      a0, MARK_RESULT(s0)
        addi    s2, s2, -1
        bnez    s2, next_call
        sw      x0, MARK_DONE(s0)
finished:
        j       finished

trap:
        li      s0, MARKS
        csrr    t0, mcause
        sw      t0, MARK_TRAP(s0)
        j       finished
