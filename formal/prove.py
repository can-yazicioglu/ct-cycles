#!/usr/bin/env python3
"""Prove which multiplications of Hazard3's sequential circuit take a time without data.

Simulation can only try some operands. Here a solver compares two copies of the circuit for all
operands and for every sequence of operations (see pair.sv):
  always     With one or two bits per cycle mul and mulhu always take the same time. Proved by induction, for runs of any length.
  reached    A mul or mulhu does get to its last step. Otherwise the proof above would be empty.
  one        One operation after a reset, with one bit per cycle, followed for 45 cycles. For mul and mulhu no two pairs of
             operands take different times. For mulh and mulhsu the solver answers with two that do, and
             tests/test_formal.py shows the same in simulation.
The solver reads the source file of the pinned commit. This script only adds output ports to a copy
of it, so that pair.sv can speak about the state. Writes results/formal.json.

Usage: python3 formal/prove.py [--check]      (needs the packages in requirements.txt)
"""
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from ctcycles import cores  # noqa: E402

HAZARD3 = cores.HAZARD3 / "hdl"
OUTPUT = ROOT / "results/formal.json"

MUL, MULH, MULHSU, MULHU = 0b000, 0b001, 0b010, 0b011   # M_OP_* in hazard3_ops.vh
NAMES = {MUL: "mul", MULH: "mulh", MULHSU: "mulhsu", MULHU: "mulhu"}

# Port of the copy, width, and the register that it shows.
STATE = (("s_ctr", 6, "ctr"), ("s_pre", 1, "sign_preadj_done"), ("s_post", 1, "sign_postadj_done"),
         ("s_carry", 1, "sign_postadj_carry"), ("s_neg_a", 1, "op_a_neg_r"), ("s_neg_b", 1, "op_b_neg_r"),
         ("s_op", 3, "op_r"), ("s_b", 32, "op_b_r"), ("s_acc", 64, "accum"))


def with_state_ports(text):
    """The circuit with its registers as additional outputs. Nothing else changes."""
    ports = "".join(f",\n\toutput wire [{width - 1}:0] {port}" for port, width, _ in STATE)
    text, count = re.subn(r"(output wire\s+result_vld)\n\);", rf"\1{ports}\n);", text)
    assert count == 1
    wires = "".join(f"assign {port} = {register};\n" for port, _, register in STATE)
    head, end = text.rsplit("endmodule", 1)
    return f"{head}{wires}endmodule{end}"


def run(name, mode, depth, free, unroll, defines=()):
    """One question to the solver. Returns its answer and the folder with its files."""
    folder = ROOT / "build/formal" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "circuit.v").write_text(with_state_ports((HAZARD3 / "arith/hazard3_muldiv_seq.v").read_text()))
    mask = sum(1 << operation for operation in free)
    headers = "\n".join(str(p) for p in sorted(HAZARD3.glob("*.vh")))
    options = " ".join(f"-D{d}" for d in (f"FREE=8'd{mask}", f"UNROLL={unroll}", *defines))
    (folder / "job.sby").write_text(f"""[options]
mode {mode}
depth {depth}
[engines]
smtbmc z3
[script]
read_verilog -formal -sv {options} pair.sv
read_verilog -formal -sv circuit.v
prep -flatten -top pair
[files]
{HERE / 'pair.sv'}
{folder / 'circuit.v'}
{headers}
""")
    tools = Path(sys.executable).parent
    done = subprocess.run([tools / "yowasp-sby", "--yosys", "yowasp-yosys", "--smtbmc", "yowasp-yosys-smtbmc",
                           "-f", "job.sby"], cwd=folder, capture_output=True, text=True,
                          env={"PATH": f"{tools}:/usr/bin:/bin", "HOME": str(Path.home())})
    answer = re.search(r"DONE \((\w+)", done.stdout)
    if not answer:
        raise SystemExit(done.stdout[-3000:] + done.stderr[-3000:])
    return answer.group(1), folder / "job"


def values_at(vcd, wanted, time):
    """The values of top level signals in a trace file at one moment."""
    names, values, now, scopes = {}, {}, 0, 0
    for line in vcd.read_text().splitlines():
        part = line.split()
        if line.startswith("$scope"):
            scopes += 1
        elif line.startswith("$upscope"):
            scopes -= 1
        elif line.startswith("$var") and scopes == 1 and part[4].split("[")[0] in wanted:
            names[part[3]] = part[4].split("[")[0]
        elif line.startswith("#"):
            now = int(line[1:])
        elif now <= time and line[:1] == "b" and part[1] in names:
            values[names[part[1]]] = int(part[0][1:], 2)
    return [values[name] for name in wanted]


def operands_that_differ(operation):
    """Two pairs of operands for which one operation after a reset takes different times."""
    answer, folder = run(NAMES[operation], "bmc", 45, (operation,), 1, ("ONE_OPERATION",))
    if answer != "FAIL":
        return answer, None
    # The operation begins with the second clock edge. The solver's trace has one edge every 10 units.
    a1, b1, a2, b2 = values_at(folder / "engine_0/trace.vcd", ("a1", "b1", "a2", "b2"), 10)
    return answer, [[f"{a1:08x}", f"{b1:08x}"], [f"{a2:08x}", f"{b2:08x}"]]


def answers():
    unsigned = MUL, MULHU
    out = {"source": "hazard3_muldiv_seq.v"}
    for unroll in (1, 2):  # the values in the files config_*.vh of Hazard3
        out[f"always, {unroll} bit per cycle"] = run(f"always{unroll}", "prove", 3, unsigned, unroll,
                                                     ("INVARIANTS",))[0]
        out[f"reached, {unroll} bit per cycle"] = run(f"reached{unroll}", "cover", 45, unsigned, unroll,
                                                      ("REACHED",))[0]
    for operation in unsigned:
        out[f"one {NAMES[operation]}"] = operands_that_differ(operation)[0]
    for operation in (MULH, MULHSU):
        answer, pairs = operands_that_differ(operation)
        out[f"one {NAMES[operation]}"] = answer
        out[f"operands of {NAMES[operation]}"] = pairs
    return out


def main():
    cores.check_source("hazard3", json.loads((ROOT / "config/sources.json").read_text())["hazard3"]["commit"])
    print("asking the solver eight questions, which takes one to three minutes", flush=True)
    text = json.dumps(answers(), indent=1) + "\n"
    if "--check" not in sys.argv:
        OUTPUT.write_text(text)
        print(text, end="")
    elif OUTPUT.read_text() != text:
        raise SystemExit("formal.json differs from the new answers")
    else:
        print("formal.json: identical")


if __name__ == "__main__":
    main()
