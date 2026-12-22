# Sources

What this repository builds on, with the version that was read and what it is used for. A source that could not be opened supports nothing here. All were read on 22 and 23 December 2026.

## Code that is run here

Pinned by commit in [config/sources.json](../config/sources.json).

- [lowRISC/ibex](https://github.com/lowRISC/ibex), commit 85b41d5 of 21 December 2026: the core, its configurations, and the manual pages `security.rst`, `pipeline_details.rst` and `instruction_fetch.rst`.
- [openhwgroup/cv32e40s](https://github.com/openhwgroup/cv32e40s), commit 9d9cae7 of 31 October 2024: the core, and the manual pages `pipeline.rst`, `xsecure.rst` and `intro.rst`.
- [Wren6991/Hazard3](https://github.com/Wren6991/Hazard3), commit 8af9929, v1.1.1: the core, and the manual pages `introduction.adoc`, `instruction_timings.adoc` and `configuration_and_integration.adoc`.
- [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu), commit 3237a07, v0.1.1: the 17 functions, their builds, hashes, inputs and expected outputs, and the value barriers.

## Documents

- RISC-V Unprivileged ISA, release 20260120, chapter 31, section 31.1.5, [docs.riscv.org](https://docs.riscv.org/reference/isa/v20260120/unpriv/scalar-crypto.html): the list of Zkt, and that it leaves out loads, stores and conditional branches.
- Ibex pull request 756, "Add fixed time execution of branches", 2020, [lowRISC/ibex/pull/756](https://github.com/lowRISC/ibex/pull/756): the change that lets a branch that falls through jump to the next instruction.
- Ibex issue 2509, September 2026, [lowRISC/ibex/issues/2509](https://github.com/lowRISC/ibex/issues/2509): an extra fetch that is reported with the mode on. It is about bus addresses and not about cycles.

## Related work

**Branches and the timing mode of these cores**
- L. Deutschmann, J. Müller, M. R. Fadiheh, D. Stoffel, W. Kunz, "A Scalable Formal Verification Methodology for Data-Oblivious Hardware", IEEE TCAD 43(9), 2024, [arXiv:2308.07757](https://arxiv.org/abs/2308.07757). For the `small` configuration of Ibex, with two stages, they prove that a branch costs the same either way once the mode is on, and that misaligned accesses still depend on the address (section VI-C). The check covers the branch and not the instructions behind it. The [README of their Ibex experiment](https://github.com/RPTU-EIS/UPEC-DIT/tree/master/examples/processor-cores/IBEX) (2022) says that in the mode "balanced branches could also be used to make decisions based on confidential data".
- K. Ceesay-Seitz, F. Solt, K. Razavi, "µCFI", CCS 2024, [PDF](https://comsec-files.ethz.ch/papers/mucfi_ccs24.pdf). They found a fault in Ibex that has been repaired since. After the mode was switched off, the time of later code could still depend on an operand of a multiplication or division from before (section 7.2.2).
- K. Ceesay-Seitz, F. Solt, M. Yin, K. Razavi, "VerIFI", EuroS&P 2026, [PDF](https://comsec-files.ethz.ch/papers/ifi_eurosp26.pdf). The same result as the first entry with another method: `beq` and `bne` of the `small` Ibex pass with the mode on and fail with it off (section 6.3).
- L. Deutschmann, A. Meza, D. Stoffel, W. Kunz, R. Kastner, "FastPath", DAC 2025, [PDF](https://kastner.ucsd.edu/wp-content/uploads/2025/06/admin/dac25-fastpath.pdf). For CV32E40S with the mode on they still count branches among the instructions that can influence control.
- lowRISC, [`dit_test`](https://github.com/lowRISC/ibex/tree/master/examples/sw/simple_system/dit_test) in the Ibex repository (2022). It measures a branch on every bit of an input with the mode off and on. Both arms do the same work, so the difference vanishes with the mode on.

**Balanced branches**
- F. Dewald, H. Mantel, A. Weber, "AVR Processors as a Platform for Language-Based Security", ESORICS 2017, [open access](https://link.springer.com/chapter/10.1007/978-3-319-66402-6_25). Their rule accepts a branch on a secret if the arms differ by exactly the extra cost of a taken branch.
- S. Pouyanrad, J. T. Mühlberg, W. Joosen, "SCFMSP: Static Detection of Side Channels in MSP430 Programs", ARES 2020, [PDF](https://www.beetzsee.de/posts/papers/2020-ares-scfmsp.pdf). On MSP430 a jump costs the same either way (section 4.2). Their rule asks for arms with equal time, and for the same number of instructions with equal times one by one (section 4.4). Without this last part, the two rules are the two states of the mode here: a taken branch that costs more, and a branch that costs the same either way.
- J. Van Bulck, F. Piessens, R. Strackx, "Nemesis", CCS 2018, [PDF](https://github.com/jovanbulck/nemesis/blob/master/ccs18.pdf). Equal total time is not the whole story. On a core with the instruction set of MSP430 they tell apart two arms that were padded to the same time, because an interrupt waits for the running instruction to end (sections 3.1.1 and 5.1).
- H. Winderix, M. Bognar, J. Noorman, L.-A. Daniel, F. Piessens, "Architectural Mimicry", IEEE S&P 2024, [PDF](https://mici.hu/papers/winderix24ami.pdf). They add instructions for balanced code to a RISC-V core, among them a branch that waits for its outcome (section 6.2), and explain on an example why arms of different length still tell it (section 5.1).
- H. Winderix, M. Bognar, L.-A. Daniel, F. Piessens, "Libra", CCS 2024, [arXiv:2409.03743](https://arxiv.org/abs/2409.03743). Balanced arms are enough on small cores with fixed timing (section 2.2.2). Larger ones need help from the hardware (section 4).
- A. Athalye and others, [Chroniton](https://github.com/anishathalye/chroniton), PLARCH 2023. Proofs of constant time for software on open RISC-V cores. Its example `branch-padding` is the model for one control here.

**What hardware can promise**
- J. Reineke, "Foundations of Hardware-Software Leakage Contracts", 2026, [arXiv:2610.20754](https://arxiv.org/abs/2610.20754). It explains why arms of different length leak on any hardware, and equal arms on many cores.
- G. Mohr, M. Guarnieri, J. Reineke, "Synthesizing Hardware-Software Leakage Contracts for RISC-V Open-Source Processors", DATE 2024, [arXiv:2401.09383](https://arxiv.org/abs/2401.09383), Z. Wang and others, "Specification and Verification of Side-channel Security for Open-source Processors via Leakage Contracts", CCS 2023, [arXiv:2305.06979](https://arxiv.org/abs/2305.06979), and Z. Wang and others, "Synthesis of Sound and Precise Leakage Contracts for Open-Source RISC-V Processors", CCS 2025, [arXiv:2509.06509](https://arxiv.org/abs/2509.06509). Contracts for Ibex in which the outcome of a branch is visible. The last one leaves compressed instructions out.
- S. Arranz-Olmos and others, "Let's DOIT", TCHES 2025. Timing modes of Intel and Arm. The rules of constant-time programming stay in force with such a mode on.
- B. Chen and others, "GoFetch", USENIX Security 2024. Background on what a mode bit covers on large cores.
- J. Y. Xu, "Towards Cycle-Level Verification of Constant-Time Cryptography", MIT, 2024, [PDF](https://pdos.csail.mit.edu/papers/jyxu-meng.pdf). A branch with two equal arms takes two numbers of cycles on Ibex.
- A. Athalye and others, "Modular Verification of Secure and Leakage-Free Systems", SOSP 2024, [PDF](https://people.csail.mit.edu/nickolai/papers/athalye-parfait.pdf). For four small systems with their firmware, on Ibex or PicoRV32, a proof covers every cycle (section 7). It would catch such a branch.

**Compilers**
- L. Simon, D. Chisnall, R. Anderson, "What you get is what you C", EuroS&P 2018, [PDF](https://www.cl.cam.ac.uk/~rja14/Papers/whatyouc.pdf). An early study of selects without a branch that Clang turns into jumps, on 32-bit x86 (section 2.2.1).
- M. Schneider and others, "Breaking Bad", ASIA CCS 2025, [arXiv:2410.13489](https://arxiv.org/abs/2410.13489), and J. Liu and others, "Analyzing Compiler-induced Constant-time Violations with Compiler at Scale", 2026, [ePrint 2026/2653](https://eprint.iacr.org/2026/2653). Branches that LLVM adds on RISC-V, and the passes that make them.
- A. Geimer, C. Maurice, "Fun with flags", 2025, [arXiv:2507.06112](https://arxiv.org/abs/2507.06112), and L. Gerlach, R. Pietsch, M. Schwarz, "Do Compilers Break Constant-time Guarantees?", FC 2025, [PDF](https://misc0110.net/web/files/docc_fc25.pdf). The same question on x86, with more compilers and with flags that avoid it.
- A. Cinal, "On timing side channels in 'constant-time implementations'", Journal of Cryptographic Engineering 16, 2026, [open access](https://link.springer.com/article/10.1007/s13389-026-00394-y). A branch that GCC puts into a 64-bit addition on an Xtensa microcontroller, worth two cycles, was enough to recover keys from two libraries.
- M. R. Rayhan, [pq-uarch](https://github.com/mrakibrayhan/pq-uarch), manuscript, December 2026. Compilers against core options for post-quantum code on RV32, counted cycle by cycle. No branches on secrets and no timing mode.
- J. Ganz and others, "FreeSBee", 2026, [arXiv:2610.20171](https://arxiv.org/abs/2610.20171). A compiler that removes such a branch and runs both arms, tried on a RISC-V core with Zicond.

**Ways out that are not measured here**
- The RISC-V extension Zicond has a select without a branch, [chapter 10](https://docs.riscv.org/reference/isa/v20260120/unpriv/zicond.html) of the Unprivileged ISA. None of the three cores here has it.
- LLVM has a proposal for a select that must not become a branch, `llvm.ct.select`, [pull request 166702](https://github.com/llvm/llvm-project/pull/166702). It was open on 23 December 2026.

No source was found that measures what switching such a mode on does to a branch with unequal arms. That is the result of a search, not a proof that there is none. Most costs in the rule were public before. [rule.md](rule.md) names those that were read off small programs, and one where a manual says something else.
