# Third-party material

This repository is under the MIT licence ([LICENSE](LICENSE)). The material below is fetched or installed when a command needs it. It is not part of this repository and keeps its own licence.

| Material | Version | Licence | Used by |
|---|---|---|---|
| [Ibex](https://github.com/lowRISC/ibex) | commit 85b41d5 | Apache-2.0 | `make demo` and everything that simulates |
| [CV32E40S](https://github.com/openhwgroup/cv32e40s) | commit 9d9cae7 | Solderpad Hardware Licence 0.51 or 2.0, as each file says | everything that simulates, except the demo |
| [Hazard3](https://github.com/Wren6991/Hazard3) | commit 8af9929, v1.1.1 | Apache-2.0 | everything that simulates, except the demo, and `make formal` |
| [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu) | commit 3237a07, v0.1.1 | MIT | `make corpus` |
| Clang and LLVM | 15.0.6, 17.0.6 and 23.1.7 | Apache-2.0 with LLVM exception | `make corpus` |
| Clang and LLVM | 18.1.3 of Ubuntu 24.04 | Apache-2.0 with LLVM exception | `make corpus`, `make crosscheck`, and three of the tests |
| [Verilator](https://www.veripool.org/verilator/) | 5.020 of Ubuntu 24.04 | LGPL-3.0 or Artistic-2.0 | everything that simulates |
| [yowasp-yosys](https://pypi.org/project/yowasp-yosys/) with Yosys and SymbiYosys | 0.72.0.0.post1310 | ISC | `make formal`, `make crosscheck` |
| [z3-solver](https://pypi.org/project/z3-solver/) | 5.5.0.0 | MIT | `make formal` |
| [wasmtime](https://pypi.org/project/wasmtime/), [yowasp-runtime](https://pypi.org/project/yowasp-runtime/), [click](https://pypi.org/project/click/), [platformdirs](https://pypi.org/project/platformdirs/) | as in [requirements.txt](requirements.txt) | Apache-2.0 with LLVM exception, ISC, BSD-3-Clause, MIT | needed by yowasp-yosys |

What this repository holds of others:
- [programs/corpus.json](programs/corpus.json) and [programs/corpus_inputs.json](programs/corpus_inputs.json) hold machine code, inputs and expected outputs of constant-time-mcu. Both repositories have the same author and the same licence.
- [formal/prove.py](formal/prove.py) and [crosscheck/cores.py](crosscheck/cores.py) quote single lines of Hazard3 and CV32E40S, because they change them in a copy.
