"""Print an instruction of the model the way an assembler programmer writes it."""
REGISTERS = ("zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2", "s0", "s1",
             *(f"a{n}" for n in range(8)), *(f"s{n}" for n in range(2, 12)), "t3", "t4", "t5", "t6")
ZERO, RETURN = 0, 1


def text(i, target=lambda address: f", {address:#x}"):
    """The name and the operands of an instruction. `target` writes where a jump or a branch leads
    to, with the comma before it."""
    rd, rs1, rs2 = (REGISTERS[r] for r in (i.rd, i.rs1, i.rs2))
    if i.kind == "branch":
        to = target(i.address + i.imm)
        if i.rs2 == ZERO and i.name in ("beq", "bne", "blt", "bge"):
            return f"{i.name}z {rs1}{to}"
        if i.rs1 == ZERO and i.name in ("blt", "bge"):
            return f"{'bgtz' if i.name == 'blt' else 'blez'} {rs2}{to}"
        return f"{i.name} {rs1}, {rs2}{to}"
    if i.kind == "load":
        return f"{i.name} {rd}, {i.imm}({rs1})"
    if i.kind == "store":
        return f"{i.name} {rs2}, {i.imm}({rs1})"
    if i.name == "jal":
        to = target(i.address + i.imm)
        name = "j" if i.rd == ZERO else "jal"
        return f"{name} {rd}{to}" if i.rd not in (ZERO, RETURN) else (name + to).replace(",", "", 1)
    if i.name == "jalr":
        if i.rd == ZERO and i.imm == 0:
            return "ret" if i.rs1 == RETURN else f"jr {rs1}"
        return f"jalr {rs1}" if i.rd == RETURN and i.imm == 0 else f"jalr {rd}, {i.imm}({rs1})"
    if i.name in ("lui", "auipc"):
        return f"{i.name} {rd}, {i.imm >> 12:#x}"
    if i.name == "addi":
        if i.rs1 == ZERO:
            return "nop" if i.rd == ZERO else f"li {rd}, {i.imm}"
        if i.imm == 0:
            return f"mv {rd}, {rs1}"
    if i.name == "add" and i.rs1 == ZERO:
        return f"mv {rd}, {rs2}"
    if i.name == "sub" and i.rs1 == ZERO:
        return f"neg {rd}, {rs2}"
    if i.name == "xori" and i.imm == -1:
        return f"not {rd}, {rs1}"
    if i.name == "sltiu" and i.imm == 1:
        return f"seqz {rd}, {rs1}"
    if i.name == "sltu" and i.rs1 == ZERO:
        return f"snez {rd}, {rs2}"
    if i.kind == "alu" and i.name in ("add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and") or \
            i.kind in ("mul", "div"):
        return f"{i.name} {rd}, {rs1}, {rs2}"
    return f"{i.name} {rd}, {rs1}, {i.imm}"
