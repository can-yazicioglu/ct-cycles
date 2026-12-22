# Sources

What this repository builds on, with the version that was read and what it is used for. A source that could not be opened supports nothing here. All were read on 22 December 2026 unless a line says otherwise.

## Code that is run here

Pinned by commit in [config/sources.json](../config/sources.json).

| Source | Version | Used for |
|---|---|---|
| [lowRISC/ibex](https://github.com/lowRISC/ibex) | 85b41d5, 21 December 2026 | the core, its configurations, `security.rst`, `pipeline_details.rst`, `instruction_fetch.rst` |
| [openhwgroup/cv32e40s](https://github.com/openhwgroup/cv32e40s) | 9d9cae7, 31 October 2024 | the core, `pipeline.rst`, `xsecure.rst`, `intro.rst` |
| [Wren6991/Hazard3](https://github.com/Wren6991/Hazard3) | 8af9929, v1.1.1 | the core, `introduction.adoc`, `instruction_timings.adoc`, `configuration_and_integration.adoc` |
| [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu) | 3237a07, v0.1.1 | the 17 functions, their builds, hashes, inputs and expected outputs, and the value barriers |

## Documents

| Source | Used for |
|---|---|
| RISC-V Unprivileged ISA, release 20260120, chapter 31, section 31.1.5, [docs.riscv.org](https://docs.riscv.org/reference/isa/v20260120/unpriv/scalar-crypto.html) | the list of Zkt, and that it leaves out loads, stores and conditional branches |
| Ibex pull request 756, "Add fixed time execution of branches", 2020, [lowRISC/ibex/pull/756](https://github.com/lowRISC/ibex/pull/756) | the change that lets every branch act as taken, and the remark that an instruction cache can undo it |
| Ibex issue 2509, September 2026, [lowRISC/ibex/issues/2509](https://github.com/lowRISC/ibex/issues/2509) | an extra fetch that is reported with the mode on, about bus addresses and not about cycles |

## Related work

**Branches and the timing mode of these cores**
- L. Deutschmann, J. Müller, M. R. Fadiheh, D. Stoffel, W. Kunz, "A Scalable Formal Verification Methodology for Data-Oblivious Hardware", IEEE TCAD 43(9), 2024, [arXiv:2308.07757](https://arxiv.org/abs/2308.07757). They prove for Ibex that with the mode on a branch no longer depends on its operands, because one that is not taken is delayed, and that misaligned accesses still do. Their property ends at the branch and does not look at the code behind it. The [README of their Ibex experiment](https://github.com/RPTU-EIS/UPEC-DIT/tree/master/examples/processor-cores/IBEX) (2022) says that in the mode "balanced branches could also be used to make decisions based on confidential data".
- L. Deutschmann, A. Meza, D. Stoffel, W. Kunz, R. Kastner, "FastPath", DAC 2025, [PDF](https://kastner.ucsd.edu/wp-content/uploads/2025/06/admin/dac25-fastpath.pdf). For CV32E40S with the mode on they still count branches among the instructions that can influence control.
- K. Ceesay-Seitz, F. Solt, M. Yin, K. Razavi, "VerIFI", EuroS&P 2026, [PDF](https://comsec-files.ethz.ch/papers/ifi_eurosp26.pdf). The same result as the first entry for the branches of Ibex, with another method.
- lowRISC, [`dit_test`](https://github.com/lowRISC/ibex/tree/master/examples/sw/simple_system/dit_test) in the Ibex repository (2022). It measures a branch on every bit of an input with the mode off and on. Both arms do the same work, so the difference vanishes with the mode on.

**Balanced branches**
- F. Dewald, H. Mantel, A. Weber, "AVR Processors as a Platform for Language-Based Security", ESORICS 2017, [open access](https://link.springer.com/chapter/10.1007/978-3-319-66402-6_25). Their rule accepts a branch on a secret if the arms differ by exactly the extra cost of a taken branch.
- S. Pouyanrad, J. T. Mühlberg, W. Joosen, "SCF-MSP", ARES 2020, [PDF](https://www.beetzsee.de/posts/papers/2020-ares-scfmsp.pdf). On MSP430 a jump costs the same either way, and their rule asks for arms of equal time. These two conditions are the two states of the mode in this repository, there on two different processors.
- H. Winderix, M. Bognar, J. Noorman, L.-A. Daniel, F. Piessens, "Architectural Mimicry", IEEE S&P 2024, [PDF](https://mici.hu/papers/winderix24ami.pdf). They balance code on a RISC-V core, add a branch with a fixed cost for that, and show that arms of different length can still be told apart.
- J. Van Bulck, F. Piessens, R. Strackx, "Nemesis", CCS 2018. Unequal arms on a processor whose jumps have a fixed cost.
- A. Athalye and others, [Chroniton](https://github.com/anishathalye/chroniton), PLARCH 2023. Proofs of constant time for software on open RISC-V cores. Its example `branch-padding` is the model for one control here.

**What hardware can promise**
- J. Reineke, "Foundations of Hardware-Software Leakage Contracts", 2026, [arXiv:2610.20754](https://arxiv.org/abs/2610.20754). It explains why arms of different length leak on any hardware, and equal arms on many cores.
- G. Mohr, M. Guarnieri, J. Reineke, "Synthesizing Hardware-Software Leakage Contracts for RISC-V Open-Source Processors", DATE 2024, [arXiv:2401.09383](https://arxiv.org/abs/2401.09383), and Z. Wang and others, "Specification and Verification of Side-channel Security for Open-source Processors via Leakage Contracts", CCS 2023, [arXiv:2305.06979](https://arxiv.org/abs/2305.06979). Contracts for Ibex in which the outcome of a branch is visible.
- S. Arranz-Olmos and others, "Let's DOIT", TCHES 2025. Timing modes of Intel and Arm. The rules of constant-time programming stay in force with such a mode on.
- B. Chen and others, "GoFetch", USENIX Security 2024. Background on what a mode bit covers on large cores.
- J. Y. Xu, "Towards Cycle-Level Verification of Constant-Time Cryptography", MIT, 2024, [PDF](https://pdos.csail.mit.edu/papers/jyxu-meng.pdf). A branch with two equal arms takes two numbers of cycles on Ibex.

**Compilers**
- M. Schneider and others, "Breaking Bad", ASIA CCS 2025, [arXiv:2410.13489](https://arxiv.org/abs/2410.13489), and J. Liu and others, "Analyzing Compiler-induced Constant-time Violations with Compiler at Scale", 2026, [ePrint 2026/2653](https://eprint.iacr.org/2026/2653). Branches that LLVM adds on RISC-V, and the passes that make them.
- A. Cinal, "On timing side channels in 'constant-time implementations'", Journal of Cryptographic Engineering 16, 2026, [open access](https://link.springer.com/article/10.1007/s13389-026-00394-y). It measures a branch that GCC puts into a 64-bit addition on a microcontroller.
- M. R. Rayhan, [pq-uarch](https://github.com/mrakibrayhan/pq-uarch), manuscript, December 2026. Compilers against core options for post-quantum code on RV32, counted cycle by cycle. No branches on secrets and no timing mode.

No source was found that measures what switching such a mode on does to a branch with unequal arms. That is the result of a search, not a proof that there is none. Every cost in the rule was public before.
