# The tables

Every table is tab-separated text with a head line. `make verify` measures all counts again and compares them with these files, and `make dummies` does the same for `dummies.tsv`.

## Counts

One folder for each group of programs, and in it one file for each core and configuration. The files for overlapping fetches, slower data memory and a warm cache are in `corpus` only. [docs/method.md](../docs/method.md) explains the names.

| Folder | Programs |
| --- | --- |
| `corpus` | the RV32IMC codes of constant-time-mcu without a value barrier |
| `barrier`, `repair` | ten of its functions with one, and `ct_add128` written in other ways |
| `cost`, `sweep` | single instructions, and branches that skip a few of them |
| `arms`, `random` | two equal arms, and random programs |
| `control`, `operand` | controls, and one instruction on many pairs of operands |

A line is one path of one program: the executed instructions and the direction of every branch. Within a folder, a machine code has the name of the first build that gives it. `ct_add128.clang17-O1`, for example, stands for ten builds, all of clang 17 and of clang 18. `programs/corpus.json` lists the builds of each code, and `repairs.tsv` has a line for each build that branches. The names in the other folders come from [ctcycles/assembly.py](../ctcycles/assembly.py). `sweep.2.5x4.4` is a branch of 2 bytes that skips 5 instructions of 4 bytes, with a target of 4 bytes. In `arms.DH.2.6` each arm is a division and a `mulhu` (the letters are in `PARTS`), and the two arms begin at 2 and 6 modulo 8.

`start` is the address of the function modulo 4. The other columns are named after the mode and the extra cycles per fetch: `on.2` holds the cycles with the mode on and two extra cycles. Several counts with commas between them mean that inputs with the same path took different times.

## The other tables

| File | Content |
| --- | --- |
| `verdicts.tsv` | does the secret change the path, and does it change the time? One line for each core, mode and speed |
| `differences.tsv` | for each code of `corpus` that branches on a secret: the difference between two paths with the mode off and on. Where a code has more paths, these are the paths of two chosen secrets. The last column holds one of the words below |
| `repairs.tsv` | for each build that branches: what each repair does to it |
| `dummies.tsv` | for each code that branches on a secret, with the mode and random dummy instructions on: how many real instructions one path executes more (`more`), its cycles (`call`) and the difference to the other path (`on`) with the mode alone, then for the highest and the lowest rate, over 1,000 seeds, its mean cycles, the mean difference, its standard error, how many of 100 guesses from the time of one call name the right path, and the sum of the first 20 differences. The last line is a row of two arms that take the same time without dummy instructions |
| `cores.json`, `statements/`, `cores_second.json` | the proof about the cores with a mode, what it rests on, and the answers of the second check |
| `predictions.tsv` | how many counts the rule and the replay predict, and how many of them are wrong |
| `summary.json` | numbers and lists by name, many of them used in the text |
| `origin.tsv` | for each build of `ct_add128`, plain, with the empty barrier and rewritten: the decisions in the intermediate code and the branches in the machine code |
| `faults.tsv` | the planted faults and what happened to them |
| `formal.json` | the answers of the proof about the multiplier of Hazard3. `FAIL` is the expected answer for `mulh` and `mulhsu`, with operands that show it |

The last column of `differences.tsv` says what the mode does to a difference:

- `exposed`: it is zero only with the mode off.
- `hidden`: it is zero only with the mode on.
- `none`: it is zero in both states.
- `turned`: its sign changes.
- `larger`, `smaller`, `same`: its size changes or not, and its sign stays.
