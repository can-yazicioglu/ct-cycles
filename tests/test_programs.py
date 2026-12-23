"""The stored short programs are what their sources give. For those of the corpus, tools/make_corpus.py checks it."""
import shutil
import sys
import unittest

from ctcycles import programs

sys.path.insert(0, str(programs.ROOT / "tools"))
import make_assembly  # noqa: E402
import make_guest  # noqa: E402


@unittest.skipUnless(shutil.which("clang-18") and shutil.which("ld.lld-18"), "clang-18 or lld-18 is not installed")
class Stored(unittest.TestCase):
    def test_the_start_program(self):
        self.assertTrue((programs.FOLDER / "guest.json").read_text() == make_guest.assembled(), "python3 tools/make_guest.py")

    def test_the_short_programs(self):
        _, text = make_assembly.assembled()
        self.assertTrue((programs.FOLDER / "assembly.json").read_text() == text, "python3 tools/make_assembly.py")


if __name__ == "__main__":
    unittest.main()
