# Your own function

[tools/check_function.py](../tools/check_function.py) takes a function of yours and a few calls. It lists the branches, addresses and divisions into which a secret flows as data, and those that differ between two of these calls. And it measures how many cycles each call takes with the mode off and on.

## An example

[examples/select.c](../examples/select.c) selects one of two words with a mask. Its first argument is the secret. Two calls that differ in nothing else are enough:

```
python3 tools/check_function.py \
    examples/select.c select_word \
    --secret 0 \
    --call 0,5,9 --call 1,5,9 \
    -- -O2
```

```
Depends on a secret:
     0x6  beqz a3, 0xa            branch, taken 1 and not taken 1 times

Cycles of a call on Ibex, configuration opentitan, cache off, with memory that answers at once:
  mode off  mode on   path  call
  9         10        0     0,5,9
  9         11        1     1,5,9

The total time differs with the mode on only. In these calls the mode exposes the secret.
What the list names is there in both states. docs/repairs.md says what helps. Run this again after a repair,
because a branch can hide others behind it.
```

What stands behind `--` goes to the compiler. With `-O2 -DBARRIER` the mask passes through a value barrier. Then the list is empty, and every call takes 11 cycles in both states.

## In a loop

[examples/loop.c](../examples/loop.c) takes one of the two words for every bit of a secret and adds them up. At `Os` clang 18 turns the choice into a branch:

```
python3 tools/check_function.py \
    examples/loop.c sum_of_chosen \
    --secret 0 --call 0,5,9 --call 1,5,9 \
    --call 0xff,5,9 --call 0xffffffff,5,9 \
    -- -Os
```

```
  mode off  mode on   path  call
  296       361       0     0,5,9
  296       362       1     1,5,9
  296       369       2     0xff,5,9
  296       393       3     0xffffffff,5,9
```

With the mode on, a call takes 361 cycles and one more for every bit of the secret that is set. With the mode off every call takes 296.

## What it takes

- A C file, which `clang-18` compiles for RV32IMC, or an object file for RV32IMC from any compiler. The function has to come without a library. On Ubuntu 24.04 the tool needs the packages of the [quick start](../README.md#try-it), and `clang-18` and `lld-18`.
- At most four arguments for each call. An argument is a number of 32 bits, or `@` and up to 12,288 bytes in base 16 for a pointer to these bytes. `@00x512` stands for 512 bytes of zero, for example as room for an output. A number of 64 bits takes two arguments, the lower half first.
- The positions of the secret arguments, counted from 0, with a `--secret` for each. Behind a pointer the bytes are the secret, and there are equally many in every call. Everything else has to be the same.
- A function that keeps nothing from one call to the next, without `fence`, `ecall` and `ebreak`, and calls of at most about 100,000 cycles.
- With `--core` one of three settings of the two cores with a mode, and with `--start 2` an address that is 2 modulo 4.

## What the answer leaves open

- It speaks about the calls that it was given. A branch looks harmless as long as no call takes its rare direction. For `ct_add128` random numbers practically never do ([method.md](method.md#paths-and-secrets)).
- The cycles are those of memory that answers at once. On slower memory the same code can change sides ([settings.md](settings.md)).
- The function is called on its own. Inlined into another one, or if the linker makes its calls shorter (relaxation), it can have other instructions.
- A branch on the list can hide others, for example if each of its two sides goes on with its own copy of the code. So run the tool again after a repair.
- An equal total time is not enough. By the usual rule for constant-time code a branch, an address or a division that uses a secret is an error ([sources](sources.md#what-constant-time-means)). A line can also be on the list only because a branch above it changed what ran before.
