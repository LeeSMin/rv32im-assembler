import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from assembler import AssemblyError, assemble
from rv32im.encoding import REAL_MNEMONICS


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".work"


def word_at(result, offset=0):
    return int.from_bytes(result.image[offset:offset + 4], "little")


GOLDEN_WORDS = (
    ("add x1,x2,x3", 0x003100B3), ("sub x1,x2,x3", 0x403100B3),
    ("sll x1,x2,x3", 0x003110B3), ("slt x1,x2,x3", 0x003120B3),
    ("sltu x1,x2,x3", 0x003130B3), ("xor x1,x2,x3", 0x003140B3),
    ("srl x1,x2,x3", 0x003150B3), ("sra x1,x2,x3", 0x403150B3),
    ("or x1,x2,x3", 0x003160B3), ("and x1,x2,x3", 0x003170B3),
    ("mul x1,x2,x3", 0x023100B3), ("mulh x1,x2,x3", 0x023110B3),
    ("mulhsu x1,x2,x3", 0x023120B3), ("mulhu x1,x2,x3", 0x023130B3),
    ("div x1,x2,x3", 0x023140B3), ("divu x1,x2,x3", 0x023150B3),
    ("rem x1,x2,x3", 0x023160B3), ("remu x1,x2,x3", 0x023170B3),
    ("addi x1,x2,-1", 0xFFF10093), ("slti x1,x2,-1", 0xFFF12093),
    ("sltiu x1,x2,-1", 0xFFF13093), ("xori x1,x2,-1", 0xFFF14093),
    ("ori x1,x2,-1", 0xFFF16093), ("andi x1,x2,-1", 0xFFF17093),
    ("slli x1,x2,31", 0x01F11093), ("srli x1,x2,31", 0x01F15093),
    ("srai x1,x2,31", 0x41F15093),
    ("lb x1,-1(x2)", 0xFFF10083), ("lh x1,-1(x2)", 0xFFF11083),
    ("lw x1,-1(x2)", 0xFFF12083), ("lbu x1,-1(x2)", 0xFFF14083),
    ("lhu x1,-1(x2)", 0xFFF15083), ("jalr x1,-1(x2)", 0xFFF100E7),
    ("sb x3,-8(x2)", 0xFE310C23), ("sh x3,-8(x2)", 0xFE311C23),
    ("sw x3,-8(x2)", 0xFE312C23),
    ("beq x2,x3,8", 0x00310463), ("bne x2,x3,8", 0x00311463),
    ("blt x2,x3,8", 0x00314463), ("bge x2,x3,8", 0x00315463),
    ("bltu x2,x3,8", 0x00316463), ("bgeu x2,x3,8", 0x00317463),
    ("lui x1,0xABCDE", 0xABCDE0B7), ("auipc x1,0xABCDE", 0xABCDE097),
    ("jal x1,8", 0x008000EF),
    ("ecall", 0x00000073), ("ebreak", 0x00100073), ("fence", 0x0FF0000F),
    ("mret", 0x30200073), ("wfi", 0x10500073),
    ("csrrw x1,mstatus,x3", 0x300190F3), ("csrrs x1,mstatus,x3", 0x3001A0F3),
    ("csrrc x1,mstatus,x3", 0x3001B0F3), ("csrrwi x1,0x300,3", 0x3001D0F3),
    ("csrrsi x1,0x300,3", 0x3001E0F3), ("csrrci x1,0x300,3", 0x3001F0F3),
)


class EncodingTests(unittest.TestCase):
    def test_all_56_real_mnemonics(self):
        self.assertEqual(len(GOLDEN_WORDS), 56)
        self.assertEqual({line.split()[0] for line, _ in GOLDEN_WORDS}, REAL_MNEMONICS)
        for line, expected in GOLDEN_WORDS:
            with self.subTest(line=line):
                self.assertEqual(word_at(assemble(line)), expected)

    def test_aliases_and_branch_operand_order(self):
        aliases = (
            ("mv t0, t1", "addi t0,t1,0"), ("nop", "addi x0,x0,0"),
            ("not t0,t1", "xori t0,t1,-1"), ("neg t0,t1", "sub t0,x0,t1"),
            ("j 8", "jal x0,8"), ("jr a0", "jalr x0,(a0)"),
            ("jal 8", "jal ra,8"), ("call 8", "jal ra,8"), ("ret", "jalr x0,0(ra)"),
            ("beqz a0,8", "beq a0,x0,8"), ("bnez a0,8", "bne a0,x0,8"),
            ("bgtz a0,8", "blt x0,a0,8"), ("bltz a0,8", "blt a0,x0,8"),
            ("bgt a0,a1,8", "blt a1,a0,8"), ("ble a0,a1,8", "bge a1,a0,8"),
            ("bgtu a0,a1,8", "bltu a1,a0,8"), ("bleu a0,a1,8", "bgeu a1,a0,8"),
            ("csrr a0,mcause", "csrrs a0,0x342,x0"), ("csrw mtvec,a0", "csrrw x0,0x305,a0"),
            ("csrs mie,a0", "csrrs x0,0x304,a0"), ("csrsi mstatus,8", "csrrsi x0,0x300,8"),
            ("csrci mstatus,8", "csrrci x0,0x300,8"),
        )
        for alias, real in aliases:
            with self.subTest(alias=alias):
                self.assertEqual(assemble(alias).image, assemble(real).image)

    def test_signed_immediate_and_offset_boundaries(self):
        cases = (
            ("addi a0,zero,-2048", 0x80000513), ("addi a0,zero,2047", 0x7FF00513),
            ("lw t0,-2048(sp)", 0x80012283), ("lw t0,2047(sp)", 0x7FF12283),
            ("sw t0,8(sp)", 0x00512423),
            ("beq zero,zero,-4096", 0x80000063), ("beq zero,zero,4094", 0x7E000FE3),
            ("jal ra,-1048576", 0x800000EF), ("jal ra,1048574", 0x7FFFF0EF),
        )
        for instruction, expected in cases:
            with self.subTest(instruction=instruction):
                self.assertEqual(word_at(assemble(instruction)), expected)

    def test_li_places_symbol_after_exact_expansion(self):
        cases = (
            ("-2048", (0x80000293,)), ("2047", (0x7FF00293,)),
            ("2048", (0x000012B7, 0x80028293)), ("-2049", (0xFFFFF2B7, 0x7FF28293)),
            ("0x12345FFF", (0x123462B7, 0xFFF28293)), ("0x80000000", (0x800002B7, 0x00028293)),
            ("0xFFFFFFFF", (0xFFF00293,)), ("0x7FFFFFFF", (0x800002B7, 0xFFF28293)),
            ("0x1000", (0x000012B7, 0x00028293)),
        )
        for immediate, words in cases:
            with self.subTest(immediate=immediate):
                result = assemble(f"li t0,{immediate}\nnext: nop")
                self.assertEqual(result.symbols["next"], 0x10000 + 4 * len(words))
                self.assertEqual(tuple(word_at(result, 4 * index) for index in range(len(words))), words)

    def test_la_uses_auipc_address_in_both_directions(self):
        source = "back: nop\nla t0, forward\n.space 2040\nforward: la t1, back"
        result = assemble(source, with_listing=True)
        self.assertEqual(result.symbols["forward"], 0x10804)
        self.assertEqual(word_at(result, 4), 0x00001297)
        self.assertEqual(word_at(result, 8), 0x80028293)
        self.assertEqual(word_at(result, 0x804), 0xFFFFF317)
        self.assertEqual(word_at(result, 0x808), 0x7FC30313)
        self.assertIn("00010004  00001297  la t0, forward", result.listing)
        self.assertIn("00010008  80028293", result.listing)

    def test_la_reaches_an_unsigned_32_bit_equ_address(self):
        result = assemble(".equ LEDR, 0xFF200000\nla t0,LEDR")
        self.assertEqual(word_at(result), 0xFF1F0297)
        self.assertEqual(word_at(result, 4), 0x00028293)

    def test_forward_and_backward_control_flow(self):
        source = "head: bne a0, a1, end\nli a0,0\nend: jal head\nj head"
        result = assemble(source)
        self.assertEqual(result.symbols["end"], 0x10008)
        self.assertEqual(word_at(result), 0x00B51463)
        self.assertEqual(word_at(result, 8), 0xFF9FF0EF)
        self.assertEqual(word_at(result, 12), 0xFF5FF06F)

    def test_csr_symbolic_and_numeric_operands(self):
        result = assemble("csrr a0,mhartid\ncsrrsi x0,0xfff,31\n")
        self.assertEqual(word_at(result), 0xF1402573)
        self.assertEqual(word_at(result, 4), 0xFFFFE073)


class LayoutTests(unittest.TestCase):
    def test_repeated_sections_and_absolute_alignment(self):
        source = """
.data
first: .byte -1, 'A'
.bss
reserved: .space 3
.text
start: nop
.data
.align 5
table: .half -2, 0xA001
.word end
.text
end: ret
.bss
.align 4
buffer: .space 5
.global start
"""
        result = assemble(source, with_listing=True)
        self.assertEqual(result.symbols["_data_start"], 0x10010)
        self.assertEqual(result.symbols["table"], 0x10020)
        self.assertEqual(result.symbols["_bss_start"], 0x10030)
        self.assertEqual(result.symbols["buffer"], 0x10040)
        self.assertEqual(result.symbols["_bss_end"], 0x10045)
        self.assertEqual(result.image[8:16], bytes(8))
        self.assertEqual(result.image[16:32], b"\xffA" + bytes(14))
        self.assertEqual(result.image[32:], bytes.fromhex("feff01a004000100"))
        self.assertRegex(result.listing, r"start\s+00010000 T G")
        self.assertRegex(result.listing, r"reserved\s+00010030 B")

    def test_forward_absolute_equ_and_symbolic_li(self):
        source = """
li a0, FROM_LATER
li a1, table
la a2, _bss_end
.equ FROM_LATER, (1 << SHIFT) | 0b11
.equ SHIFT, 4
.data
table: .word TEXT_START, _stack_top, _bss_start
.bss
.space 7
"""
        result = assemble(source)
        self.assertEqual(word_at(result), 0x01300513)
        self.assertEqual(word_at(result, 4), 0x000105B7)
        self.assertEqual(word_at(result, 8), 0x02058593)
        self.assertEqual(result.symbols["_bss_end"], 0x10037)
        self.assertEqual(result.image[32:], bytes.fromhex("000001000000040030000100"))

    def test_quotes_comments_strings_and_expression_operators(self):
        source = r"""
.equ MASK, (1 << 16) | (1 << 18)
.data
.word MASK, 0x80000000 | 16, 120 * 512 / 4, -'a' + 10, -5 / 2
.ascii "#|,()\"\\"
.asciz "A\n\t\b\0", "B"
.byte '#', ',', '\'', 0055 # trailing comment
"""
        result = assemble(source)
        self.assertEqual(result.image[:20], bytes.fromhex("0000050010000080003c0000a9fffffffeffffff"))
        self.assertEqual(result.image[20:], b'#|,()"\\A\n\t\b\0\0B\0#,\x277')

    def test_listing_shows_expanded_words_and_padding(self):
        source = """
.equ LEDR, 0xFF200000
.globl _start
_start: li sp,_stack_top
li t0,LEDR
la t0,count
loop: lw t0,0(t0)
addi t0,t0,1
sw t0,0(t0)
sw t0,0(t0)
j loop
.data
count: .word 0
"""
        result = assemble(source, with_listing=True)
        self.assertEqual(result.symbols["count"], 0x10030)
        self.assertEqual(word_at(result), 0x00040137)
        self.assertEqual(word_at(result, 16), 0x00000297)
        self.assertEqual(word_at(result, 20), 0x02028293)
        self.assertEqual(result.image[44:52], bytes(8))
        self.assertIn("00010004  00010113", result.listing)


class ErrorTests(unittest.TestCase):
    def test_source_errors_include_filename_and_line(self):
        cases = (
            ("jal missing", "undefined symbol"),
            ("again: nop\nagain: nop", "duplicate or reserved symbol"),
            ("TEXT_START: nop", "duplicate or reserved symbol"),
            ("addi x32,x0,1", "invalid register"),
            ("addi a0,x0", "expected 3 operand"),
            ("lw a0,+2048(sp)", "memory offset out of range"),
            ("addi a0,x0,-2049", "immediate out of range"),
            ("srai a0,a0,32", "shift amount out of range"),
            ("beq x0,x0,3", "must be even"),
            ("beq x0,x0,4096", "branch displacement out of range"),
            ("jal ra,1048576", "jump displacement out of range"),
            ("li a0,0x100000000", "li immediate out of range"),
            ("csrrw x0,0x1000,a0", "CSR number out of range"),
            ("csrsi mstatus,32", "CSR immediate out of range"),
            (".align -1", ".align exponent out of range"),
            (".byte 0\n.half 0", "needs 2-byte alignment"),
            (".byte 0\nnop", "4-byte alignment"),
            (".bss\n.word 0", "not allowed in .bss"),
            ("fadd.s x0,x0,x0", "unsupported instruction or directive"),
            (".section .text", "unsupported instruction or directive"),
            ("li a0,0xZZ", "unexpected token"),
            ("li a0,1 / 0", "division by zero"),
            ("li a0,1 << -1", "shift count"),
            (".equ A,B\n.equ B,A\nli a0,A", "circular .equ"),
            ('.ascii "unclosed', "unterminated"),
            (".word 0x100000000", ".word value out of range"),
            ("addi a0,,1", "empty operand"),
            (".globl missing", "undefined symbol"),
        )
        for source, message in cases:
            with self.subTest(source=source):
                with self.assertRaises(AssemblyError) as raised:
                    assemble(source, "bad.s")
                self.assertRegex(str(raised.exception), r"^bad\.s:[12]: ")
                self.assertIn(message, str(raised.exception))

    def test_failed_command_creates_no_output_and_preserves_existing_output(self):
        WORK.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=WORK) as directory:
            source = Path(directory) / "invalid.s"
            source.write_text("nop\nj missing\n", encoding="utf-8")
            command = [sys.executable, "-B", str(ROOT / "assembler.py"), str(source), "--listing"]
            run = subprocess.run(command, capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 1)
            self.assertIn(":2: undefined symbol 'missing'", run.stderr)
            binary = source.with_suffix(".bin")
            self.assertFalse(binary.exists())
            self.assertFalse(source.with_suffix(".lst").exists())
            binary.write_bytes(b"existing")
            run = subprocess.run(command, capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 1)
            self.assertEqual(binary.read_bytes(), b"existing")


class ExampleTests(unittest.TestCase):
    def test_original_zip_examples_assemble(self):
        for index, size in enumerate((716, 796, 884, 2380), 1):
            path = ROOT / "examples" / f"asm_example{index}.s"
            with self.subTest(example=path.name):
                result = assemble(path.read_text(encoding="utf-8"), path.name, with_listing=True)
                self.assertEqual(result.symbols["_start"], 0x10000)
                self.assertEqual(len(result.image), size)
                self.assertIn("SYMBOLS", result.listing)

    def test_pdf_switch_led_example_assembles_through_cli(self):
        source = ROOT / "examples" / "switch_led.s"
        WORK.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=WORK) as directory:
            output = Path(directory) / "switch.bin"
            run = subprocess.run(
                [sys.executable, "-B", str(ROOT / "assembler.py"), str(source),
                 "--listing", "--output", str(output)],
                capture_output=True, text=True, check=False,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(len(output.read_bytes()), 68)
            self.assertIn("SYMBOLS", output.with_suffix(".lst").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
