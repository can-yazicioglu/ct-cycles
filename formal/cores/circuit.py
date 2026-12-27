"""Two copies of a core side by side, as a file of gates and registers.

Yosys reads the source files at the pinned commits together with pair_ibex.sv or pair_cv32e40s.sv and writes registers of one
bit, AND gates and inverters (the format AIGER). The source files are only read. Copies of them in the build folder get small
changes: more output ports of the core, so that the pair can speak about its state. On Ibex another start value of the register
that holds the mode bit, because a proof that begins with a reset cannot wait for software to set it. On CV32E40S control
registers whose clock always runs and that keep their value, where the core stops their clock.
"""
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
from ctcycles import cores  # noqa: E402

BUILD = ROOT / "build/formal/cores"
YOSYS = (sys.executable, "-c", "import sys, yowasp_yosys as yosys; sys.exit(yosys.run_yosys(sys.argv[1:]))")


class Core(NamedTuple):
    """How to read one core. All paths are relative to its source code, only those in `own` to this repository."""
    source: str         # its folder in third_party/
    pair: str           # the two copies
    top: str            # the file whose module gets more output ports
    ports_before: str   # the text in front of which they are written
    shown: dict         # port: (width, expression)
    libraries: tuple    # folders in which other modules are looked up
    includes: tuple
    files: tuple = ()   # files that are read in addition
    own: tuple = ()
    patches: tuple = ()  # (file, old text, new text)
    defines: tuple = ()


# An instruction that may trap or wait, touches a control register or stands for several others, and `fence.i`. The claim leaves
# these out. On CV32E40S the double moves cm.mvsa01 and cm.mva01s are part of it.
IBEX_OTHER = ("instr_valid_id & (instr_rdata_id[6:0] == 7'h73 | instr_rdata_id[6:0] == 7'h0f & instr_rdata_id[14:12] != 3'd0"
              " | illegal_insn_id | instr_gets_expanded_id != INSTR_NOT_EXPANDED)")
CV32E40S_OTHER = ("id_ex_pipe.instr_valid & (id_ex_pipe.sys_en | id_ex_pipe.csr_en | id_ex_pipe.illegal_insn)"
                  " | if_id_pipe.instr_valid & ~ctrl_fsm.kill_id & (if_id_pipe.instr_meta.tbljmp | if_id_pipe.instr_meta.pushpop)")

# How far a `jal` leads, from its word.
JUMP = "{{{{12{{{0}[31]}}}}, {0}[19:12], {0}[20], {0}[30:21], 1'b0}}"


def ibex(mode=1, cache=0, dummies=0, branch_target_unit=1):
    """Ibex in its configuration `opentitan`, with these bits of cpuctrlsts set from the start. The bits for the rate of the dummy
    instructions are 0, which is the highest rate."""
    start = f"8'b0000_0{dummies}{mode}{cache}"
    return Core(
        source="ibex", pair="pair_ibex.sv", top="rtl/ibex_core.sv",
        ports_before="  output logic                         alert_minor_o,\n",
        shown={
            "s_mode": (1, "data_ind_timing"),
            "s_instruction": (32, "instr_rdata_id"),
            "s_branch": (1, "instr_valid_id & instr_rdata_id[6:0] == 7'h63"),
            # With the mode on, a branch compares in its first cycle and goes on in its second one.
            "s_taken": (1, "data_ind_timing ? id_stage_i.g_sec_branch_taken.branch_taken_q : branch_decision"),
            "s_to_target": (32, "pc_id + {{20{instr_rdata_id[31]}}, instr_rdata_id[7], instr_rdata_id[30:25], instr_rdata_id[11:8], 1'b0}"),
            "s_to_next": (32, "pc_id + (instr_is_compressed_id ? 32'd2 : 32'd4)"),
            "s_jump_to": (32, f"instr_rdata_id[6:0] == 7'h6f ? pc_id + {JUMP.format('instr_rdata_id')} : branch_target_ex"),
            "s_branch_goes": (1, "pc_set & pc_mux_id == PC_JUMP & instr_rdata_id[6:0] == 7'h63"),
            "s_jump_goes": (1, "pc_set & pc_mux_id == PC_JUMP & instr_rdata_id[6:0] != 7'h63"),
            "s_goes_to": (32, "branch_target_ex"),
            "s_waits": (1, "id_stage_i.stall_ld_hz"),
            "s_access": (1, "lsu_req"),
            "s_address": (32, "alu_adder_result_ex"),
            "s_other": (1, IBEX_OTHER)},
        libraries=("rtl", "vendor/lowrisc_ip/ip/prim/rtl", "vendor/lowrisc_ip/ip/prim_generic/rtl"),
        includes=("vendor/lowrisc_ip/ip/prim/rtl", "vendor/lowrisc_ip/dv/sv/dv_utils"),
        defines=(f"-D BRANCH_TARGET_UNIT=1'b{branch_target_unit}",),
        patches=(("rtl/ibex_cs_registers.sv",
                  "    .ResetValue('0)\n  ) u_cpuctrlsts_part_csr (", f"    .ResetValue({start})\n  ) u_cpuctrlsts_part_csr ("),))


def cv32e40s(mode=1):
    """CV32E40S with its default parameters, but without debug support. After a reset PC hardening is on, and the mode as well."""
    return Core(
        source="cv32e40s", pair="pair_cv32e40s.sv", top="rtl/cv32e40s_core.sv",
        ports_before="  output logic                          core_sleep_o\n);",
        shown={
            "s_mode": (1, "xsecure_ctrl.cpuctrl.dataindtiming"),
            # A branch goes on from the execute stage, a jump from the decode stage. An older branch goes first.
            "s_branch": (1, "id_ex_pipe.instr_valid & id_ex_pipe.alu_en & id_ex_pipe.alu_bch"),
            "s_taken": (1, "ex_stage_i.alu_cmp_result"),
            "s_to_target": (32, "id_ex_pipe.operand_c"),
            "s_to_next": (32, "id_ex_pipe.pc_next"),
            "s_jump_to": (32, "if_id_pipe.instr.bus_resp.rdata[6:0] == 7'h6f ? if_id_pipe.pc + "
                              f"{JUMP.format('if_id_pipe.instr.bus_resp.rdata')} : jump_target_id"),
            "s_branch_goes": (1, "ctrl_fsm.pc_set & ctrl_fsm.pc_mux == PC_BRANCH"),
            "s_jump_goes": (1, "ctrl_fsm.pc_set & ctrl_fsm.pc_mux == PC_JUMP"),
            "s_goes_to": (32, "ctrl_fsm.pc_mux == PC_BRANCH ? branch_target_ex : jump_target_id"),
            "s_waits": (1, "ctrl_fsm.pc_mux == PC_JUMP & ctrl_byp.jalr_stall"),
            "s_access": (1, "lsu_valid_ex"),
            "s_address": (32, "id_ex_pipe.alu_operand_a + id_ex_pipe.alu_operand_b"),
            "s_in_execute": (1, "id_ex_pipe.instr_valid"), "s_divides": (1, "id_ex_pipe.div_en"),
            "s_with_sign": (1, "id_ex_pipe.div_operator == DIV_DIV | id_ex_pipe.div_operator == DIV_REM"),
            "s_divisor": (32, "id_ex_pipe.muldiv_operand_b"),
            "s_divider": (2, "ex_stage_i.div.div_i.state"), "s_count": (6, "ex_stage_i.div.div_i.cnt_q"),
            "s_other": (1, CV32E40S_OTHER)},
        libraries=("rtl", "rtl/include"), includes=("rtl/include",),
        files=("bhv/cv32e40s_sim_sffr.sv", "bhv/cv32e40s_sim_sffs.sv"), own=("crosscheck/rtl/cv32e40s_clock_gate.sv",),
        # The control registers have a clock of their own that runs only when they are written. Here it is an enable.
        patches=(("rtl/include/cv32e40s_pkg.sv", "  dataindtiming : 1'b1,\n  default:", f"  dataindtiming : 1'b{mode},\n  default:"),
                 ("rtl/cv32e40s_csr.sv", "assign rdata_d    =  wr_data_i;", "assign rdata_d    = wr_en_i ?  wr_data_i : rdata_q;"),
                 ("rtl/cv32e40s_csr.sv", "assign shadow_d   = ~wr_data_i;", "assign shadow_d   = wr_en_i ? ~wr_data_i : shadow_q;")))


CORES = {
    "ibex-opentitan": ibex(),
    "ibex-opentitan-cache": ibex(cache=1),
    "ibex-opentitan-dummies": ibex(dummies=1),
    "ibex-opentitan-cache-and-dummies": ibex(cache=1, dummies=1),
    "cv32e40s": cv32e40s(),
}
# Here the claim is wrong, and random runs have to show it. The last one has the mode on. It is the configuration of issue 2509
# of Ibex, in which a branch behind a load can cause a fetch from an address computed from the compared values.
CONTROLS = {
    "ibex-opentitan-mode-off": ibex(mode=0),
    "cv32e40s-mode-off": cv32e40s(mode=0),
    "ibex-without-branch-target-unit": ibex(branch_target_unit=0),
}


def changed(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f"this text has to occur once: {old}")
    return text.replace(old, new)


def copies(core, tree, folder):
    """The changed copies of source files, written to the build folder."""
    texts = {core.top: (tree / core.top).read_text()}
    ports = "".join(f"  output logic [{width - 1}:0] {port},\n" for port, (width, _) in core.shown.items())
    texts[core.top] = changed(texts[core.top], core.ports_before, ports + core.ports_before)
    before, after = texts[core.top].rsplit("endmodule", 1)
    wires = "".join(f"  assign {port} = {expression};\n" for port, (_, expression) in core.shown.items())
    texts[core.top] = f"{before}{wires}endmodule{after}"
    for name, old, new in core.patches:
        texts[name] = changed(texts.get(name) or (tree / name).read_text(), old, new)
    paths = []
    for name, text in texts.items():
        paths.append(folder / Path(name).name)
        paths[-1].write_text(text)
    return paths


def build(name, core):
    """Write the circuit of a pair and return its path."""
    cores.check_source(core.source, json.loads((ROOT / "config/sources.json").read_text())[core.source]["commit"])
    folder, tree = BUILD / name, (ROOT / "third_party" / core.source).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    folder = folder.resolve()  # Yosys runs in a sandbox that does not follow links
    circuit = folder / "pair.aig"
    read = ["read_slang --threads 1 --std latest --libext .sv --top pair", *core.defines,
            *(f"-y {tree / path}" for path in core.libraries), *(f"-I {tree / path}" for path in core.includes),
            *map(str, copies(core, tree, folder)), *(str(tree / path) for path in core.files),
            *(str(ROOT / path) for path in core.own), str(HERE / core.pair)]
    script = folder / "pair.ys"
    script.write_text(" ".join(read) + f"""
hierarchy -check -top pair
flatten
setundef -undriven -anyseq
setundef -anyseq
memory_map
opt_expr
opt_dff -nodffe -nosdff
opt_clean
simplemap t:$dff t:$dffe t:$adff t:$adffe
techmap -map {HERE / 'after_reset.v'}
opt -full
setundef -undriven -anyseq
setundef -anyseq
dffunmap
techmap
opt -fast
simplemap
dffunmap
aigmap
opt_clean
stat
write_aiger -symbols {circuit}
""")
    done = subprocess.run([*YOSYS, "-s", script], capture_output=True, text=True)
    (folder / "pair.log").write_text(done.stdout + done.stderr)
    if done.returncode:
        raise SystemExit((done.stdout + done.stderr)[-3000:])
    return circuit


if __name__ == "__main__":
    for wanted, description in (CORES | CONTROLS).items():
        path = build(wanted, description)
        print(wanted, re.search(rb"aig .*", path.read_bytes()[:80])[0].decode())
