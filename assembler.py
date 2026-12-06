"""Assemble one RV32IM source file into a DE10-Lite memory image."""

import argparse
import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from rv32im.encoding import (
    PSEUDO_MNEMONICS,
    REAL_MNEMONICS,
    checked,
    data_bits,
    encode,
    expand,
    signed_word,
)
from rv32im.syntax import (
    IDENTIFIER,
    AssemblyError,
    SourceLine,
    UndefinedSymbol,
    evaluate,
    parse_line,
    quoted_value,
    require_count,
)

TEXT_START = 0x00010000
STACK_TOP = 0x00040000
SDRAM_END = 0x04000000
SECTIONS = (".text", ".data", ".bss")
DATA_WIDTH = {".byte": 1, ".half": 2, ".word": 4}
BUILTINS = {"TEXT_START", "_data_start", "_bss_start", "_bss_end", "_stack_top"}


@dataclass(frozen=True)
class Placement:
    line: SourceLine
    address: int
    size: int
    encoded_string: bytes = b""


@dataclass(frozen=True)
class Assembly:
    image: bytes
    listing: str
    symbols: dict[str, int]


def align(address, boundary):
    return (address + boundary - 1) & -boundary


def source_error(filename, number, error):
    return AssemblyError(f"{filename}:{number}: {error}")


def lookup_symbol(symbols, name):
    try:
        return symbols[name]
    except KeyError as exc:
        raise UndefinedSymbol(name) from exc


def collect_sections(source, filename):
    sections = {name: [] for name in SECTIONS}
    definitions = {name: None for name in BUILTINS}
    constants = {}
    globals_ = {}
    current_section = ".text"

    def define(name, line):
        if name in definitions:
            raise AssemblyError(f"duplicate or reserved symbol '{name}'")
        definitions[name] = line

    for number, original in enumerate(source.splitlines(), 1):
        try:
            line = parse_line(number, original)
            for label in line.labels:
                define(label, line)
            mnemonic, operands = line.mnemonic, line.operands
            if mnemonic in SECTIONS or mnemonic in (".equ", ".globl", ".global"):
                if line.labels:
                    sections[current_section].append(replace(line, mnemonic="", operands=()))
                if mnemonic in SECTIONS:
                    require_count(operands, 0)
                    current_section = mnemonic
                elif mnemonic == ".equ":
                    require_count(operands, 2)
                    name, expression = operands
                    if not re.fullmatch(IDENTIFIER, name):
                        raise AssemblyError(f"invalid constant name '{name}'")
                    define(name, line)
                    constants[name] = (expression, line)
                else:
                    require_count(operands, 1)
                    if not re.fullmatch(IDENTIFIER, operands[0]):
                        raise AssemblyError(f"invalid global symbol '{operands[0]}'")
                    globals_[operands[0]] = line
            elif mnemonic or line.labels:
                sections[current_section].append(line)
        except AssemblyError as exc:
            raise source_error(filename, number, exc) from exc

    for name, line in globals_.items():
        if name not in definitions:
            raise source_error(filename, line.number, UndefinedSymbol(name))
    return sections, constants, globals_


def resolve_constants(definitions, filename):
    values = {"TEXT_START": TEXT_START, "_stack_top": STACK_TOP}
    active = set()

    def resolve(name):
        if name in values:
            return values[name]
        if name not in definitions:
            raise UndefinedSymbol(name)
        if name in active:
            raise AssemblyError(f"circular .equ definition involving '{name}'")
        active.add(name)
        expression, _ = definitions[name]
        try:
            values[name], _ = evaluate(expression, resolve)
        finally:
            active.remove(name)
        return values[name]

    for name, (_, line) in definitions.items():
        try:
            resolve(name)
        except RecursionError as exc:
            raise source_error(filename, line.number, ".equ nesting is too deep") from exc
        except AssemblyError as exc:
            raise source_error(filename, line.number, exc) from exc
    return values


def measure(line, address, section, absolute_values):
    mnemonic, operands = line.mnemonic, line.operands

    def absolute(expression):
        return evaluate(expression, lambda name: lookup_symbol(absolute_values, name))[0]

    if not mnemonic:
        return Placement(line, address, 0)
    if mnemonic == ".space":
        require_count(operands, 1)
        size = checked(absolute(operands[0]), 0, SDRAM_END, ".space size")
        return Placement(line, address, size)
    if mnemonic == ".align":
        require_count(operands, 1)
        exponent = checked(absolute(operands[0]), 0, 31, ".align exponent")
        return Placement(line, address, align(address, 1 << exponent) - address)
    if section == ".bss":
        raise AssemblyError(f"'{mnemonic}' is not allowed in .bss; use .space or .align")
    if mnemonic in DATA_WIDTH:
        width = DATA_WIDTH[mnemonic]
        if not operands:
            raise AssemblyError(f"'{mnemonic}' requires at least one value")
        if address % width:
            raise AssemblyError(f"'{mnemonic}' needs {width}-byte alignment at 0x{address:08X}")
        return Placement(line, address, width * len(operands))
    if mnemonic in (".ascii", ".asciz"):
        if not operands:
            raise AssemblyError(f"'{mnemonic}' requires at least one string")
        terminator = b"\0" if mnemonic == ".asciz" else b""
        payload = b"".join(quoted_value(item, '"').encode("utf-8") + terminator for item in operands)
        return Placement(line, address, len(payload), payload)
    if mnemonic not in REAL_MNEMONICS and mnemonic not in PSEUDO_MNEMONICS:
        raise AssemblyError(f"unsupported instruction or directive '{mnemonic}'")
    if section != ".text" or address % 4:
        raise AssemblyError("instructions require 4-byte alignment in .text")
    if mnemonic in ("li", "la"):
        require_count(operands, 2)
        if mnemonic == "li":
            try:
                integer = signed_word(absolute(operands[1]), "li immediate")
            except UndefinedSymbol:
                # A label or section boundary is resolved by the end of pass 1.
                return Placement(line, address, 8)
            if -2048 <= integer <= 2047:
                return Placement(line, address, 4)
        return Placement(line, address, 8)
    return Placement(line, address, 4)


def layout(sections, absolute_values, filename):
    symbols = dict(absolute_values)
    regions = {"TEXT_START": "T", "_data_start": "D", "_bss_start": "B", "_bss_end": "B"}
    placements = {name: [] for name in SECTIONS}
    starts = {".text": TEXT_START}
    address = TEXT_START
    for section in SECTIONS:
        starts[section] = address
        for line in sections[section]:
            try:
                for label in line.labels:
                    symbols[label] = address
                    regions[label] = section[1].upper()
                placement = measure(line, address, section, absolute_values)
                placements[section].append(placement)
                address += placement.size
                if address > SDRAM_END:
                    raise AssemblyError("section exceeds the DE10-Lite SDRAM range")
            except AssemblyError as exc:
                raise source_error(filename, line.number, exc) from exc
        if section != ".bss":
            address = align(address, 16)

    symbols.update(_data_start=starts[".data"], _bss_start=starts[".bss"], _bss_end=address)
    return placements, starts, symbols, regions


def emit(placements, starts, symbols, regions, globals_, filename, with_listing):
    image = bytearray()
    listing = []
    address_names = regions.keys() | BUILTINS

    def expression(text):
        return evaluate(text, lambda name: lookup_symbol(symbols, name), address_names)

    def value(text):
        return expression(text)[0]

    for section in SECTIONS[:2]:
        image.extend(bytes(starts[section] - TEXT_START - len(image)))
        for placement in placements[section]:
            line, address, size, payload = (
                placement.line, placement.address, placement.size, placement.encoded_string
            )
            mnemonic, operands = line.mnemonic, line.operands
            try:
                if mnemonic in (".space", ".align"):
                    image.extend(bytes(size))
                elif mnemonic in (".ascii", ".asciz"):
                    image.extend(payload)
                elif mnemonic in DATA_WIDTH:
                    width = DATA_WIDTH[mnemonic]
                    for operand in operands:
                        bits = data_bits(value(operand), width * 8, mnemonic + " value")
                        image.extend(bits.to_bytes(width, "little"))
                elif mnemonic:
                    instructions = expand(mnemonic, operands, address, size, value)
                    if 4 * len(instructions) != size:
                        raise AssemblyError("instruction size changed between passes")
                    for index, (real_mnemonic, real_operands) in enumerate(instructions):
                        pc = address + index * 4

                        def displacement(target):
                            number, uses_address = expression(target)
                            return number - pc if uses_address else number

                        word = encode(real_mnemonic, real_operands, value, displacement)
                        image.extend(word.to_bytes(4, "little"))
                        if with_listing:
                            original = line.original.strip() if not index else ""
                            listing.append(f"{pc:08X}  {word:08X}  {original}".rstrip())
                if with_listing and mnemonic.startswith("."):
                    listing.append(f"{address:08X}  {'':8}  {line.original.strip()}")
            except AssemblyError as exc:
                raise source_error(filename, line.number, exc) from exc

    if with_listing:
        listing.extend(("", "SYMBOLS"))
        for name, address in sorted(symbols.items()):
            section = regions.get(name, "=")
            global_flag = " G" if name in globals_ else ""
            displayed = f"{address & 0xFFFFFFFF:08X}"
            listing.append(f"{name:20} {displayed} {section}{global_flag}")
    return Assembly(bytes(image), "\n".join(listing) + "\n" if with_listing else "", symbols)


def assemble(source, filename="<input>", *, with_listing=False):
    sections, definitions, globals_ = collect_sections(source, filename)
    constants = resolve_constants(definitions, filename)
    placements, starts, symbols, regions = layout(sections, constants, filename)
    return emit(placements, starts, symbols, regions, globals_, filename, with_listing)


def write_outputs(outputs):
    staged = []
    try:
        for path, content in outputs:
            with NamedTemporaryFile(dir=path.parent, prefix=".assembler-", delete=False) as handle:
                staged.append((Path(handle.name), path))
                handle.write(content)
        for temporary, path in staged:
            temporary.replace(path)
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="assembly source file")
    parser.add_argument("-o", "--output", type=Path, help="destination for the .bin image")
    parser.add_argument("--listing", action="store_true", help="write a matching .lst file")
    args = parser.parse_args(argv)
    binary = args.output if args.output is not None else args.source.with_suffix(".bin")
    listing = binary.with_suffix(".lst")
    try:
        paths = [args.source.resolve(), binary.resolve()]
        if args.listing:
            paths.append(listing.resolve())
        if len(set(paths)) != len(paths):
            raise AssemblyError("source and output paths must be different")
        source = args.source.read_text(encoding="utf-8-sig")
        result = assemble(source, str(args.source), with_listing=args.listing)
        outputs = [(binary, result.image)]
        if args.listing:
            outputs.insert(0, (listing, result.listing.encode("utf-8")))
        write_outputs(outputs)
    except (AssemblyError, OSError, UnicodeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
