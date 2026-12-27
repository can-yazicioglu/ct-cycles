# What removes the difference, and what it costs

Unless the text says otherwise, all numbers on this page are for Ibex `opentitan` with the cache off and memory that answers at once. The tables cover the 82 builds that branch on a secret, at start address 0 modulo 4. An arrow leads from the mode off to the mode on.

| Repair | Builds that branch | Builds whose time differs, off→on |
| --- | --- | --- |
| none | 82 of 82 | 41→59 |
| empty barrier | 20 of 82 | 20→0 |
| empty `volatile` barrier | 20 of 82 | 20→0 |
| XOR with a volatile zero | 20 of 82 | 20→0 |
| `ct_add128`, barrier before the comparison | 20 of 20 | 20→20 |
| `ct_add128`, carry by logic operations | 0 of 20 | 0→0 |
| `ct_add128`, added in 32-bit halves | 0 of 20 | 0→0 |

The price is the change of the slower path in cycles, with the mode off, and of the code size of the function in bytes. The median comes first, then the least and the most:

| Repair | Cycles | Bytes |
| --- | --- | --- |
| empty barrier | +2 (0 to +87) | +4 (-354 to +150) |
| empty `volatile` barrier | +2 (0 to +103) | +4 (-354 to +150) |
| XOR with a volatile zero | +5 (+1 to +120) | +18 (+6 to +292) |
| `ct_add128`, barrier before the comparison | 0 | 0 |
| `ct_add128`, carry by logic operations | -1 | +4 (+4 to +12) |
| `ct_add128`, added in 32-bit halves | -4 | -8 (-8 to 0) |

**The mode alone** is not a repair. It takes the difference away from 20 of these builds, all of `ct_add128`, and in 38 others the total time shows the branch only with the mode on.

**A value barrier** hides a value from the optimiser, here the mask, the carry or the bit that the function computes from its secret. It removes the branch in 62 of 82 builds. The price differs a lot from function to function. The empty barrier costs from no cycle to 87 cycles more, 2 in the median. The three barriers are those of constant-time-mcu: an empty `asm` statement as in BoringSSL, the same as `asm volatile` as in Mbed TLS and mlkem-native, and an XOR with a volatile zero, which these two use where they have no `asm`. D. J. Bernstein's cryptoint uses such a zero in its portable code, too ([sources](sources.md#compilers)).

OpenTitan's library guards its select in the same way, for the same reason ([sources](sources.md#compilers)). Compiler flags that are meant to avoid such branches do not help here. constant-time-mcu built the same 82 builds with two published sets of them, without the flag that is for x86 only, and all 82 keep the branch. Liu and others also found such flags less effective for RISC-V than for x86 ([sources](sources.md#compilers)).

**`ct_add128` keeps its branch** with every barrier, in all 20 builds. It adds two 128-bit numbers and takes the carry from a comparison of 64-bit numbers:

```c
x[0] += y[0];
uint64_t carry =
    barrier(x[0] < y[0]);
x[1] += y[1] + carry;
```

RV32 has no instruction that compares 64 bits. The compiler splits the comparison into its halves: if the upper halves are equal, compare the lower ones, otherwise the upper ones. This "if" becomes a branch. It is made while the compiler chooses the instructions. Its optimised intermediate code contains no branch and no select in any of the 20 builds ([tools/branch_origin.py](../tools/branch_origin.py)). Daniel and others saw before that late passes of clang can add a branch that a check of the intermediate code misses ([sources](sources.md#compilers)). So a barrier after the comparison comes too late, and a barrier in front of it does not help either, because the comparison itself is the problem. The coding rules of NaCl from 2011 count every comparison in C as a branch, and by them the source of this function is wrong already ([Bernstein](sources.md#compilers)). With a barrier after the comparison and the mode on, the difference is gone at start address 0 as long as memory answers at once. It is back in all 20 builds at start address 2, and in all 20 with slower instruction memory that serves one fetch at a time.

**Two other ways to compute the carry work**, both without a comparison of 64-bit numbers. Frank Denis gives similar advice for this kind of addition, and A. Cinal warns of all operands that are wider than a register. Van Dijck and others saw GCC branch on the parts of a 64-bit comparison for 32-bit RISC-V ([sources](sources.md#compilers)). [repairs/add128_halves.c](../repairs/add128_halves.c) adds the lower words in two halves of 32 bits and lets each half leave its carry in the upper part of a 64-bit number:

```c
uint64_t low, high;
low   = x[0] & 0xffffffff;
low  += y[0] & 0xffffffff;
high  = x[0] >> 32;
high += y[0] >> 32;
high += low >> 32;
```

All four compilers turn this into code without a branch at all five levels. With fast memory it is at least 3 cycles faster than the slower path of the original, and it is never larger. The usual formula with logic operations ([repairs/add128_logic.c](../repairs/add128_logic.c)) also works in all 20 builds and is slightly larger. These are results for four versions of clang. Another compiler can decide otherwise. The sums in these repairs are wider than a register, and GCC has been seen to put a branch into such an addition on another processor ([A. Cinal](sources.md#compilers)). With 32-bit numbers only, as the [rule for firmware](#a-rule-for-firmware) asks for, and the carries joined by `|`, clang 18.1.3 makes no branch on them at any level.

**Two arms that take equally long.** The mode then hides the branch, but where the arms stand, what follows them and how fast the memory is count as well ([rule.md](rule.md#when-the-mode-hides-a-branch)). The compilers used here do not make such arms on purpose. Winderix and others built a compiler that matches the times of the two arms instruction by instruction, for another processor. The compilers of SecDivCon and GhostRider pad arms until the total time is equal, with the extra cost of a taken branch counted in ([sources](sources.md#balanced-branches)). The mode takes this extra cost away ([controls](promises.md#controls)). Even arms that take equally long stand at different addresses, so an observer who sees addresses still tells them apart.

## A rule for firmware

1. Treat a branch on a secret as an error in the binary, whatever the core promises. The audit rules of the ISA manual do so, too ([sources](sources.md#documents)). Its time depends on the compiler, the memory and the address.
2. Put a value barrier on the mask or write the select in assembly ([sources](sources.md#ways-out-that-are-not-measured-here)), and keep to pieces no wider than a register. Where a secret is wider, the compiler can add a branch of its own. For RV32IMC all four versions of clang here turned a 64-bit `<` into one. clang 18.1.3 can do the same with an addition or subtraction of 96 or 128 bits in one type (`_BitInt`), and with a 64-bit shift by a variable amount. At `Oz` it calls a function such as `__ashldi3` for the shift, and that of LLVM's run-time library branches on the amount as well. The rules of NaCl allow no comparison of secrets in C at all.
3. Then look at the machine code, not at the source, and not at what a decompiler makes of it. Search for branches on a secret, and for loads and stores whose address a secret chooses. Such an address can show in the time as well, even on a microcontroller without a data cache ([sources](sources.md#what-hardware-can-promise)). There are tools that check binaries for both. BINSEC is one that also reads 32-bit RISC-V, and MAMBO-V is one for 64-bit RISC-V. None was tried here. BINSEC has been seen to overlook a branch whose two ways lead to the same place, which is hardly to be expected in a library, and decompilers lose more ([sources](sources.md#compilers)).
4. Keep secrets out of divisions, as the dividend and as the divisor. The ISA manual lets secrets touch only the instructions on the Zkt list, and division is not on it. Where a division cannot be avoided, the timing mode gives it one time on Ibex and on CV32E40S. Multiplications are on the list, but not every core claims the whole list. Hazard3 without its fast multiplier leaves out `mulh` and `mulhsu`, as its manual says ([promises.md](promises.md)). With a value barrier clang can leave a multiplication behind, such as the `mul` in every build of `ct_ghash_halve` that has a barrier.
5. These results are no reason to leave the mode off. The branch is there in both states, and whoever sees which instructions run sees it in both. Run timing tests in the state in which the product runs. A test with the mode off passes code that differs with the mode on, and the other way round. So compare the number of executed instructions as well, which depends on neither the mode nor the memory. It differs in 25 of the 31 codes here, with the 14 exposed ones among them. In 3 codes of `ct_add128` and 3 of `ct_table_scan` it is the same. Choose inputs that reach both sides of every branch. Random ones almost never reach the rare side in `ct_add128` ([method.md](method.md#paths-and-secrets)).
