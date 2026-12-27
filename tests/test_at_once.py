"""Two commands at once. The second one waits until the first has the source code or the simulator that both need."""
import fcntl
import subprocess
import sys
import unittest

from ctcycles import cores


class TwoAtOnce(unittest.TestCase):
    def second_command_waits(self, lock, code):
        lock.parent.mkdir(exist_ok=True)
        with lock.open("w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            second = subprocess.Popen([sys.executable, "-c", code], cwd=cores.ROOT, stdout=subprocess.DEVNULL)
            with self.assertRaises(subprocess.TimeoutExpired):
                second.wait(3)
        self.assertEqual(second.wait(), 0)

    def test_download(self):
        self.second_command_waits(cores.THIRD_PARTY / "ibex.lock",
                                  "import sys; sys.path.insert(0, 'tools'); import download; download.download('ibex')")

    def test_build(self):
        self.second_command_waits(cores.BUILD / "ibex-opentitan.lock", "from ctcycles import cores; cores.build('ibex-opentitan')")
