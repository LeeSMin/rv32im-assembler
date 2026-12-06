"""RV32IM instruction fields and pseudo-instruction expansion."""

import re

from rv32im.syntax import AssemblyError, require_count

ABI = """zero ra sp gp tp t0 t1 t2 s0 s1 a0 a1 a2 a3 a4 a5
         a6 a7 s2 s3 s4 s5 s6 s7 s8 s9 s10 s11 t3 t4 t5 t6""".split()
REGISTERS = {name: index for index, name in enumerate(ABI)}
REGISTERS.update({f"x{index}": index for index in range(32)})
REGISTERS["fp"] = 8

CSR_NAMES = {
    "mstatus": 0x300, "mie": 0x304, "mtvec": 0x305, "mscratch": 0x340,
    "mepc": 0x341, "mcause": 0x342, "mtval": 0x343, "mip": 0x344, "mhartid": 0xF14,
}
R_TYPE = {
    "add": (0, 0), "sub": (0, 0x20), "sll": (1, 0), "slt": (2, 0),
    "sltu": (3, 0), "xor": (4, 0), "srl": (5, 0), "sra": (5, 0x20),
    "or": (6, 0), "and": (7, 0),
    **{name: (funct3, 1) for funct3, name in enumerate(
        ("mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu")
    )},
}
IMMEDIATE = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
SHIFT = {"slli": (1, 0), "srli": (5, 0), "srai": (5, 0x20)}
LOAD = {"lb": 0, "lh": 1, "lw": 2, "lbu": 4, "lhu": 5}
STORE = {"sb": 0, "sh": 1, "sw": 2}
BRANCH = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}
UPPER = {"lui": 0x37, "auipc": 0x17}
CSR = {"csrrw": 1, "csrrs": 2, "csrrc": 3, "csrrwi": 5, "csrrsi": 6, "csrrci": 7}
FIXED = {
    "ecall": 0x00000073, "ebreak": 0x00100073, "fence": 0x0FF0000F,
    "mret": 0x30200073, "wfi": 0x10500073,
}
REAL_MNEMONICS = (
    R_TYPE.keys() | IMMEDIATE.keys() | SHIFT.keys() | LOAD.keys() | STORE.keys()
    | BRANCH.keys() | UPPER.keys() | CSR.keys() | FIXED.keys() | {"jal", "jalr"}
)
MEMORY = re.compile(r"(.*)\(\s*([A-Za-z0-9]+)\s*\)")

# Integers refer to the original operand positions. Strings are literal operands.
ALIASES = {
    "mv": ("addi", (0, 1, "0")),
    "nop": ("addi", ("x0", "x0", "0")),
    "not": ("xori", (0, 1, "-1")),
    "neg": ("sub", (0, "x0", 1)),
    "j": ("jal", ("x0", 0)),
    "call": ("jal", ("ra", 0)),
    "ret": ("jalr", ("x0", "0(ra)")),
    "beqz": ("beq", (0, "x0", 1)),
    "bnez": ("bne", (0, "x0", 1)),
    "bgtz": ("blt", ("x0", 0, 1)),
    "bltz": ("blt", (0, "x0", 1)),
    "bgt": ("blt", (1, 0, 2)),
    "ble": ("bge", (1, 0, 2)),
    "bgtu": ("bltu", (1, 0, 2)),
    "bleu": ("bgeu", (1, 0, 2)),
    "csrr": ("csrrs", (0, 1, "x0")),
    "csrw": ("csrrw", ("x0", 0, 1)),
    "csrs": ("csrrs", ("x0", 0, 1)),
    "csrsi": ("csrrsi", ("x0", 0, 1)),
    "csrci": ("csrrci", ("x0", 0, 1)),
}
PSEUDO_MNEMONICS = ALIASES.keys() | {"li", "la", "jr"}


def checked(value, lower, upper, field):
    if not lower <= value <= upper:
        raise AssemblyError(f"{field} out of range ({lower}..{upper}): {value}")
    return value


def signed_bits(value, width, field):
    limit = 1 << (width - 1)
    return checked(value, -limit, limit - 1, field) & ((1 << width) - 1)


def data_bits(value, width, field):
    mask = (1 << width) - 1
    return checked(value, -(1 << (width - 1)), mask, field) & mask


def signed_word(value, field):
    bits = data_bits(value, 32, field)
    return bits - (1 << 32) if bits >= (1 << 31) else bits


def register(name):
    try:
        return REGISTERS[name.lower()]
    except KeyError as exc:
        raise AssemblyError(f"invalid register '{name}'") from exc


def expand(mnemonic, operands, pc, size, value):
    if mnemonic in ("li", "la"):
        rd, immediate = operands
        number = value(immediate)
        if mnemonic == "la":
            target = data_bits(number, 32, "la address")
            displacement = signed_word((target - pc) & 0xFFFFFFFF, "la displacement")
            upper_mnemonic = "auipc"
        else:
            displacement = signed_word(number, "li immediate")
            if size == 4:
                return (("addi", (rd, "x0", str(displacement))),)
            upper_mnemonic = "lui"
        high = (displacement + 0x800) >> 12
        low = displacement - (high << 12)
        return ((upper_mnemonic, (rd, str(high))), ("addi", (rd, rd, str(low))))
    if mnemonic == "jr":
        require_count(operands, 1)
        return (("jalr", ("x0", f"0({operands[0]})")),)
    if mnemonic == "jal" and len(operands) == 1:
        return (("jal", ("ra", operands[0])),)
    if mnemonic in ALIASES:
        real, template = ALIASES[mnemonic]
        require_count(operands, sum(isinstance(item, int) for item in template))
        return ((real, tuple(operands[item] if isinstance(item, int) else item
                             for item in template)),)
    return ((mnemonic, operands),)


def i_type(opcode, rd, funct3, rs1, immediate):
    return immediate << 20 | rs1 << 15 | funct3 << 12 | rd << 7 | opcode


def memory_operand(operand, value):
    match = MEMORY.fullmatch(operand)
    if not match:
        raise AssemblyError(f"expected offset(register), got '{operand}'")
    offset = value(match[1].strip() or "0")
    return register(match[2]), signed_bits(offset, 12, "memory offset")


def even_displacement(offset, width, field):
    limit = 1 << (width - 1)
    checked(offset, -limit, limit - 2, field)
    if offset % 2:
        raise AssemblyError(f"{field} must be even: {offset}")
    return offset & ((1 << width) - 1)


def encode(mnemonic, operands, value, offset):
    if mnemonic in FIXED:
        require_count(operands, 0)
        return FIXED[mnemonic]
    if mnemonic in R_TYPE:
        require_count(operands, 3)
        rd, rs1, rs2 = map(register, operands)
        funct3, funct7 = R_TYPE[mnemonic]
        return funct7 << 25 | rs2 << 20 | rs1 << 15 | funct3 << 12 | rd << 7 | 0x33
    if mnemonic in IMMEDIATE:
        require_count(operands, 3)
        rd, rs1, immediate = operands
        bits = signed_bits(value(immediate), 12, "immediate")
        return i_type(0x13, register(rd), IMMEDIATE[mnemonic], register(rs1), bits)
    if mnemonic in SHIFT:
        require_count(operands, 3)
        rd, rs1, immediate = operands
        funct3, funct7 = SHIFT[mnemonic]
        bits = funct7 << 5 | checked(value(immediate), 0, 31, "shift amount")
        return i_type(0x13, register(rd), funct3, register(rs1), bits)
    if mnemonic in LOAD or mnemonic == "jalr":
        require_count(operands, 2)
        rd, memory = operands
        rs1, bits = memory_operand(memory, value)
        opcode, funct3 = (0x67, 0) if mnemonic == "jalr" else (0x03, LOAD[mnemonic])
        return i_type(opcode, register(rd), funct3, rs1, bits)
    if mnemonic in STORE:
        require_count(operands, 2)
        rs2, memory = operands
        rs1, bits = memory_operand(memory, value)
        return (
            (bits >> 5) << 25 | register(rs2) << 20 | rs1 << 15
            | STORE[mnemonic] << 12 | (bits & 31) << 7 | 0x23
        )
    if mnemonic in BRANCH:
        require_count(operands, 3)
        rs1, rs2, target = operands
        bits = even_displacement(offset(target), 13, "branch displacement")
        high = ((bits >> 12) << 6) | ((bits >> 5) & 0x3F)
        low = ((bits >> 1) & 0xF) << 1 | ((bits >> 11) & 1)
        return (
            high << 25 | register(rs2) << 20 | register(rs1) << 15
            | BRANCH[mnemonic] << 12 | low << 7 | 0x63
        )
    if mnemonic in UPPER:
        require_count(operands, 2)
        rd, immediate = operands
        bits = data_bits(value(immediate), 20, "upper immediate")
        return bits << 12 | register(rd) << 7 | UPPER[mnemonic]
    if mnemonic == "jal":
        require_count(operands, 2)
        rd, target = operands
        bits = even_displacement(offset(target), 21, "jump displacement")
        upper = ((bits >> 20) << 19) | (((bits >> 1) & 0x3FF) << 9)
        upper |= ((bits >> 11) & 1) << 8 | ((bits >> 12) & 0xFF)
        return upper << 12 | register(rd) << 7 | 0x6F
    if mnemonic in CSR:
        require_count(operands, 3)
        rd, csr, source = operands
        number = CSR_NAMES.get(csr.lower())
        if number is None:
            number = checked(value(csr), 0, 0xFFF, "CSR number")
        funct3 = CSR[mnemonic]
        rs1 = register(source) if funct3 < 5 else checked(value(source), 0, 31, "CSR immediate")
        return i_type(0x73, register(rd), funct3, rs1, number)
    raise AssemblyError(f"unsupported instruction '{mnemonic}'")
