# ct-cycles

Compilers sometimes turn constant-time C back into a branch on the secret. Some RISC-V cores have a mode that gives branches a fixed cost, taken or not. When does this mode hide such a branch, and when does it expose it?

This repository measures the answer in simulations of open cores, cycle by cycle.
