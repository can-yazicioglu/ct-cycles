"""Read what this project needs from a 32-bit little-endian ELF file."""
import struct
from typing import NamedTuple


class Symbol(NamedTuple):
    name: str
    address: int
    size: int
    section: str = ""


class Elf:
    def __init__(self, data):
        if data[:6] != b"\x7fELF\x01\x01":
            raise ValueError("not a 32-bit little-endian ELF file")
        self.data = data
        self.entry, _, section_table = struct.unpack_from("<3I", data, 24)
        section_count, = struct.unpack_from("<H", data, 48)
        name_section, = struct.unpack_from("<H", data, 50)
        self._sections = [struct.unpack_from("<10I", data, section_table + 40 * i)
                          for i in range(section_count)]
        self._names = self._sections[name_section][4]

    @classmethod
    def read(cls, path):
        with open(path, "rb") as f:
            return cls(f.read())

    def loaded(self):
        """The parts of the file that belong into memory, as (address, bytes)."""
        out = []
        for _, kind, flags, address, offset, size, _, _, _, _ in self._sections:
            if flags & 2 and size:
                out.append((address, self.data[offset:offset + size] if kind != 8 else bytes(size)))
        return out

    def _text(self, offset):
        return self.data[offset:self.data.index(b"\0", offset)].decode()

    def _section_name(self, number):
        return self._text(self._names + self._sections[number][0]) if number < len(self._sections) else ""

    def named_sections(self):
        """The bytes in the file of every section that is loaded, by section name."""
        return {self._section_name(number): self.data[offset:offset + size]
                for number, (_, kind, flags, _, offset, size, *_) in enumerate(self._sections) if flags & 2 and kind != 8}

    def symbols(self):
        """Every named symbol that is defined in the file, by name. Of two with the same name the last one counts."""
        out = {}
        for _, kind, _, _, offset, size, link, _, _, _ in self._sections:
            if kind != 2:
                continue
            names = self._sections[link][4]
            for at in range(offset, offset + size, 16):
                name, value, length, _, _, section = struct.unpack_from("<IIIBBH", self.data, at)
                text = self._text(names + name)
                if text and section:
                    out[text] = Symbol(text, value, length, self._section_name(section))
        return out
