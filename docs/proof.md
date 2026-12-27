# A proof about the mode, for every program

With the mode on, two runs that begin with a reset, execute the same instructions at the same addresses and use the same data addresses take the same time, whatever numbers they compute with. The tables in this repository can show this only for the programs that were run. This page is about a proof on the source code of the two cores that have such a mode, Ibex `opentitan` and CV32E40S. It covers every program, every speed of the memories and runs of any length, with the exceptions named [below](#what-it-does-not-cover). One of them concerns every run on Ibex: the mode is on from the start, while on the real core software has to switch it on first.

Constant-time code keeps secrets out of branches and addresses. For such code this is what the mode has to deliver. A branch on a secret whose two ways lead to different places is outside of it, and the rest of this repository is about that case.

## What is proved

Two copies of a core run side by side with the mode on. They get the same instructions, and the memories answer both in the same cycles. The numbers in their registers may differ, and so may the numbers that they load.

```
        the same instructions
      +-----------+-----------+
      v                       v
 +---------+             +---------+
 | copy 1  |             | copy 2  |
 +---------+             +---------+
      ^    \             /    ^
      a     \           /     b      other data
             v         v
          the same requests
          in every cycle?
```

**As long as both copies go on at the same instruction addresses and use the same data addresses, both ask the memories for the same things in the same cycles.** The same things are the same addresses, reads or writes, and bytes of a word. The numbers that a store writes may differ. The total time of a call follows from this. So whoever sees where each request goes, and when, learns nothing more than the addresses of the instructions and of the data. Two calls in one run are another matter: the second one can find the core in another state and take another time ([settings.md](settings.md#memory-speed-and-core)).

- **Branches.** One copy can take a branch that falls through in the other. As both go on at the same address, this is a branch to the next instruction. The requests never show which way it went, neither at once nor in any later cycle.
- **Multiplications and divisions** can have other operands in each copy.
- **If two ways lead to different places**, the copies execute different code, and the claim says nothing from there on. The mode takes the cost of the branch itself out of the difference between two paths. What the two sides do stays in it.

Where an instruction leads is worked out from the instruction, its address and what the core has computed for it, not from what the core fetches next. If a core goes anywhere else, this counts as a difference. So it does if a core goes on before the instruction has its registers (on CV32E40S only a jump could), and if one copy goes on in another cycle than the other.

That matters. [Issue 2509](https://github.com/lowRISC/ibex/issues/2509) of Ibex, still open, is about a configuration with a third stage and without a branch target unit. With the mode on, a branch that waits for a load can cause an extra fetch there, and its address depends on the compared values. lowRISC has said that it did not verify such a configuration ([sources](sources.md#documents)). None that is measured here is of this kind. As a test of the method, the random runs described below were also made on one that is, and 16,952 of 49,834 show a difference. Another test is a change in the source code of Ibex: for a single pair of operands a division takes one step less. No random run is likely to meet this pair, and the proof fails, as it should ([tools/plant_faults.py](../tools/plant_faults.py)).

| Core, with the mode on | Registers | May differ |
| --- | --- | --- |
| Ibex `opentitan`, cache off or on, dummy instructions off or on | 2,358 | 164 |
| CV32E40S | 2,556 | 1,355 |

These are four proofs for Ibex, one for each of the four settings, and one for CV32E40S. The table counts registers of one bit in one copy. For CV32E40S that includes the 31 registers of the program, for Ibex they lie outside of the circuit. The proof also finds out which registers can differ between the copies at all. They hold operands, results and loaded data. On Ibex the last decision of a branch is one of them, on CV32E40S the state of the divider. [results/statements/](../results/statements) names every one, and [results/cores.json](../results/cores.json) holds the numbers.

With the mode off the claim is wrong, and random runs of the same two copies show it. In 10 million cycles, 127,180 of 153,954 runs show a difference on Ibex and 20,155 of 47,087 on CV32E40S. With the mode on, random programs of the same kind show none, although 86,170 branches on Ibex and 28,764 on CV32E40S go one way in the first copy and the other way in the second.

## How it works

1. Yosys turns the source code of the core, at the pinned commit, into registers of one bit, AND gates and inverters.
2. Random runs suggest statements about one copy that seem to hold in every state. For example, a control bit is never set, or two of them are never set together. For every register there is also the statement that it is equal in both copies.
3. A solver keeps the statements that hold right after the reset. Then it looks for a state in which all of them hold, and one does not hold a cycle later. That one is dropped. This goes on until no such state is left. The rest then holds in every state of every run (a proof by induction).
4. With what is left the solver shows that the copies never ask for different things.
5. It also shows that a branch can still go both ways, and on CV32E40S that two divisions can be in different steps. Otherwise the claim would say nothing about them.

Finding statements like this is an old method (Houdini). Z. Wang and others use it for what the time of Ibex can show without the mode ([sources](sources.md#what-hardware-can-promise)).

Three statements could not be found like this. They are written out in the files with the two copies ([formal/cores/](../formal/cores)), and the solver treats them like the others. On both cores: both copies go on in the same cycles, and where their instructions lead. On CV32E40S also: a branch can lead to the same two addresses in both copies, and both divisions are equally far from their end. There a division takes as many steps as its divisor needs, and with the mode on empty steps fill it up to the longest time. So the copies can be in different steps of it.

`make proof` repeats all of it, and `make proof-check` checks the same statements a second way. Both ways share the source code of the two copies, the part of Yosys that reads it, and the list of statements. The second one has its own translation into formulas and another solver.

## What it does not cover

- **Instructions:** those that may trap or wait, those that touch a control register, those that stand for several others, such as `cm.push`, and `fence.i`. On CV32E40S `fence` is left out as well, and double moves such as `cm.mvsa01` are covered. A run that executes one is left out from there on.
- **Events:** interrupts, the debugger and errors on the bus.
- **Settings:** the control registers keep the values that they have after a reset, apart from the bits for the mode, the cache and the dummy instructions of Ibex, which are set as in the table. If there are dummy instructions, they come at their highest rate. CV32E40S has such instructions, too, and here they are off. PC hardening is on in CV32E40S, as after a reset. CHERIoT, an extension of Ibex, is off, as everywhere here. Programs begin at one address, `0x80` on Ibex and `0x100080` on CV32E40S.
- **The start on Ibex.** After a reset the mode is off, and software switches it on by writing a control register. So strictly, no run of the unchanged core is covered from its beginning. The measurements in this repository do switch it on like this.
- **Function:** which way a branch has to go, and the addresses of loads, stores and jumps to a register, are those that the core computes. Whether they are right is another question. Behind every count in this repository, the path is compared with a model.
- **Parts:** on Ibex the registers and the memory of the cache are outside of the circuit, and so is the second copy of the core that `opentitan` runs as a check on the first one. The cache may hold anything, but the same for both copies. The random numbers behind the dummy instructions are the same for both as well. A filter for CHERIoT between the core and the data memory counts as a part of the memory. It passes everything on unless the memory holds tags, and without CHERIoT there are none.
- **Time only.** Two runs with the same requests can still differ in power.
- **The reading** of the source code by Yosys is trusted. So is the model of the memory: it answers only what was asked for, and never sooner because of the data.

Two small changes to the source code were needed. A proof that begins with a reset cannot wait for software, so on Ibex the mode bit is set from the start. CV32E40S stops the clock of its control registers while they are not written, and the clock of the whole core while it sleeps and for one cycle after the reset. Here the clock runs on, and the control registers keep their values. [formal/cores/circuit.py](../formal/cores/circuit.py) holds both.

## Where it stands among other work

There were proofs for both cores before ([sources](sources.md#branches-and-the-timing-mode-of-these-cores)). For the `small` configuration of an older Ibex, Deutschmann and others proved instruction by instruction that the time does not depend on the operands. Branches are among these instructions. For CV32E40S, FastPath shows for runs of any length that data cannot reach the control of the core. This holds under constraints for the software, because accesses to control registers, jumps, branches, and loads and stores of more than a byte still can. Here jumps, branches, loads and stores are part of the claim, as long as both copies use the same addresses. Two copies side by side are the usual way to do this, as in Iodine, Xenon and UPEC-DIT ([sources](sources.md#what-hardware-can-promise)).

Ceesay-Seitz and others note in "µCFI" that a branch might also change the time of the instructions after it, and that nothing they know of checks this. The claim here speaks of all later cycles. So on these two cores it excludes this for a branch to the next instruction. They ask with software in mind whose two arms are balanced in time. Such arms stand at different addresses, where the claim says nothing. About them there are only the measurements in [rule.md](rule.md#when-the-mode-hides-a-branch).
