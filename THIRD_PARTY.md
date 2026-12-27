# Third-party material

This repository is under the MIT licence ([LICENSE](LICENSE)). The cores, programs and tools below are not part of this repository and keep their own licences. The commands download the cores, the programs, three of the compilers and what the set-up of constant-time-mcu asks for. The other tools have to be installed before, as the top of the [Makefile](Makefile) says. The licences named here are those of the files that are used. The downloads hold more.

**Cores and programs**
- [Ibex](https://github.com/lowRISC/ibex), commit 85b41d5: Apache-2.0, and Solderpad Hardware Licence 0.51 for the files in `vendor/pulp_common_cells`. Used by everything that simulates, `make proof` and `make proof-check`.
- [CV32E40S](https://github.com/openhwfoundation/cv32e40s), commit 9d9cae7: Solderpad Hardware Licence 0.51 or 2.0 or Apache-2.0, as each file says. Used by everything that simulates, except `make demo`, and by `make proof` and `make proof-check`.
- [Hazard3](https://github.com/Wren6991/Hazard3), commit 8af9929, v1.1.1: Apache-2.0. Used by `make formal` and by everything that simulates, except `make demo` and `make crosscheck`.
- [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu), commit 3237a07, v0.1.1: MIT. Used by `make corpus` and `make faults`. Its set-up also fetches files of Kyber (CC0-1.0 or Apache-2.0), OpenSSL and BoringSSL (Apache-2.0), Mbed TLS (Apache-2.0 or GPL-2.0-or-later) and mlkem-native (Apache-2.0, ISC or MIT).

**Tools**
- Clang and LLVM 15.0.6, 17.0.6 and 23.1.7: Apache-2.0 with LLVM exception. Used by `make corpus` and `make faults`.
- Clang and LLVM 18.1.3 of Ubuntu 24.04: the same licence. Used by `make corpus`, `make faults`, `make fresh`, `make crosscheck`, `tools/check_function.py` and some of the tests.
- [Verilator](https://www.veripool.org/verilator/) 5.020 of Ubuntu 24.04: LGPL-3.0 or Artistic-2.0. Used by everything that simulates, except `make crosscheck`.
- [yowasp-yosys](https://pypi.org/project/yowasp-yosys/) 0.72.0.0.post1310 with Yosys, SymbiYosys and the front end [sv-elab](https://github.com/povik/sv-elab), formerly yosys-slang: ISC, and [slang](https://github.com/MikePopoloski/slang) in it: MIT. Used by `make formal`, `make proof`, `make proof-check`, `make crosscheck` and `make faults`.
- [z3-solver](https://pypi.org/project/z3-solver/) 5.5.0.0: MIT. Used by `make formal`, `make proof-check` and `make faults`.
- [python-sat](https://pypi.org/project/python-sat/) 1.9.dev27 with the solver [CaDiCaL](https://github.com/arminbiere/cadical) 1.5.3: MIT, both. [NumPy](https://pypi.org/project/numpy/) 2.5.5: BSD-3-Clause, with parts under 0BSD, MIT, Zlib and CC0-1.0. [six](https://pypi.org/project/six/) 1.17.0: MIT. Used by `make proof` and `make faults`.
- Valgrind of Ubuntu 24.04 (GPL-2.0-or-later) and the Python packages in `requirements.lock` of constant-time-mcu, which its set-up asks for. Used by `make corpus`, the packages also by `make faults`.
- Packages that yowasp-yosys needs, in the versions of [requirements.txt](requirements.txt): [wasmtime](https://pypi.org/project/wasmtime/) (Apache-2.0 with LLVM exception), [yowasp-runtime](https://pypi.org/project/yowasp-runtime/) (ISC), [click](https://pypi.org/project/click/) (BSD-3-Clause) and [platformdirs](https://pypi.org/project/platformdirs/) (MIT).

**What this repository holds of others**
- [programs/corpus.json](programs/corpus.json) and [programs/corpus_inputs.json](programs/corpus_inputs.json) hold machine code, inputs and expected outputs of constant-time-mcu. Both repositories have the same author and the same licence.
- [formal/prove.py](formal/prove.py), [formal/cores/circuit.py](formal/cores/circuit.py) and [crosscheck/cores.py](crosscheck/cores.py) quote single lines of Hazard3, Ibex and CV32E40S, because they change them in a copy.
