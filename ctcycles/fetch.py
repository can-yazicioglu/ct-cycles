"""The rule for slower memory: replay a path together with the way the core fetches it.

The costs in rule.py hold while the memory keeps up with the core. When a word takes longer to
arrive, the core waits for words, and the time depends on which words it asked for and when. This
module takes a path and the same costs, adds for each core when it asks for its next word, and
counts cycles. Like rule.py it never sees a measured count.

What it knows about fetching comes from the source code of the cores:
  Ibex, small       rtl/ibex_prefetch_buffer.sv, rtl/ibex_fetch_fifo.sv
  Ibex, opentitan   rtl/ibex_icache.sv, which also does the fetching when the cache is off
  CV32E40S          rtl/cv32e40s_alignment_buffer.sv, rtl/cv32e40s_controller_bypass.sv
  Hazard3           hdl/hazard3_frontend.v
"""
import itertools
from typing import Callable, NamedTuple

from . import cores, isa
from .rule import Registers, duration


class Bus:
    """The instruction memory. It serves one word at a time and takes 1 + wait cycles for it. A core
    may offer its next request while the memory is busy, and then it cannot take it back."""

    def __init__(self, wait):
        self.wait = wait
        self.free = 0         # the cycle from which the memory accepts a request
        self.offered = None   # (stream, word), not accepted yet
        self.accepted = []    # (cycle of the answer, stream, word)
        self.stream = 0       # answers to a request of an older stream are thrown away

    @property
    def outstanding(self):
        return len(self.accepted) + (self.offered is not None)

    def answer(self, now):
        """The word that arrives in this cycle, or None."""
        if self.accepted and self.accepted[0][0] == now:
            _, stream, word = self.accepted.pop(0)
            return word if stream == self.stream else None
        return None

    def offer(self, word):
        self.offered = self.stream, word

    def accept(self, now):
        if self.offered and now >= self.free:
            self.free = now + 1 + self.wait
            self.accepted.append((self.free, *self.offered))
            self.offered = None


class Memory:
    """The machine code, to tell how long the instructions are that a core fetches in vain."""

    def __init__(self, segments):
        self.bytes = {address + n: byte for address, data in segments for n, byte in enumerate(data)}

    def size_at(self, address):
        return 4 if self.bytes.get(address, 0) & 3 == 3 else 2


def last_word(instruction):
    return (instruction.end - 1) // 4


# ---------------------------------------------------------------- Ibex and CV32E40S

class Queue:
    """The fetched words. They wait here until the decoder takes the instructions out of them."""

    def __init__(self, address, memory):
        self.head = address            # the next instruction to be taken out
        self.first = address // 4      # the word with which the fetching began
        self.asked = self.first        # the next word to ask for
        self.received = self.first     # the next word to arrive
        self.left = {}                 # word to the cycle in which it left the queue
        self.memory = memory

    def take(self, instruction, now):
        """The decoder takes the next instruction. In Ibex opentitan a word leaves the queue with the first
        instruction that holds a part of it, in the others with the last."""
        for word in range(instruction.address // 4, last_word(instruction) + 1):
            self.left.setdefault(word, now)
        self.head = instruction.end

    def complete(self):
        """How many whole instructions wait in the queue."""
        count, address = 0, self.head
        while (address + self.memory.size_at(address) - 1) // 4 < self.received:
            address += self.memory.size_at(address)
            count += 1
        return count


def three_words(queue, bus, now):
    """Ibex small keeps up to three words, those on their way included."""
    return queue.asked - queue.head // 4 < 3


def line_buffers(queue, bus, now):
    """Ibex opentitan fetches lines of two words and starts another one while at most two are in use.
    A line is in use until two cycles after its last word has left."""
    second_word = queue.asked % 2 == 1
    lines = range(queue.first // 2, (queue.asked + 1) // 2)
    in_use = sum(now < queue.left.get(2 * line + 1, now) + 2 for line in lines)
    return second_word or in_use <= 2


def running_dry(queue, bus, now):
    """CV32E40S asks when no instruction waits, or when only one does and nothing is on its way."""
    waiting = queue.complete()
    return waiting == 0 or waiting == 1 and bus.outstanding == 0


class Core(NamedTuple):
    asks: Callable              # whether the core asks for another word
    blocks_twice: bool = False  # see replay()


def replay(steps, costs, core, wait, memory):
    """The cycle in which each step begins."""
    bus, queue, registers = Bus(wait), None, Registers(costs)
    redirect = 0, steps[0].instruction.address  # when and where the core fetches anew
    decoder_free = 0                            # when the decoder takes the next instruction
    blocked = None
    begins = []
    for now in itertools.count():
        # The core decides on the state that it had when the cycle began.
        asks = queue is not None and core.asks(queue, bus, now)
        if bus.answer(now) is not None:
            queue.received += 1

        if redirect and redirect[0] == now:
            bus.stream += 1
            queue, asks = Queue(redirect[1], memory), True
            redirect, decoder_free = None, now + 1
        elif now >= decoder_free and not redirect and now != blocked:
            step = steps[len(begins)]
            instruction = step.instruction
            if last_word(instruction) < queue.received:
                begin = now + registers.wait(instruction, now)
                begins.append(begin)
                registers.write(instruction, begin)
                if instruction.kind == "jump":
                    redirect = begin + costs.jump - 1, step.next
                elif instruction.kind == "branch" and (step.taken or costs.untaken_fetches):
                    redirect = begin + (costs.taken if step.taken else costs.untaken) - 1, step.next
                else:
                    decoder_free = begin + duration(instruction, costs)
                # In CV32E40S the decoder compares its last instruction with a load ahead of it even
                # when that instruction is gone. A load that overwrites its own address register
                # then holds up an instruction that arrives exactly one cycle late.
                own = instruction.kind == "load" and instruction.rd == instruction.rs1
                blocked = begin + 2 if core.blocks_twice and own else None
                queue.take(instruction, now)
                if len(begins) == len(steps):
                    return begins

        if asks and bus.offered is None:
            bus.offer(queue.asked)
            queue.asked += 1
        bus.accept(now)


# ---------------------------------------------------------------- Hazard3

class Prediction(NamedTuple):
    """The entry of the branch predictor: the last backward branch that was taken."""
    branch: object
    target: int

    @property
    def last_word(self):
        return last_word(self.branch)


def replay_hazard3(steps, costs, wait, predicts=False, prediction=None):
    """The same for Hazard3, which executes out of a register of three half-words. Words move into it
    from a queue of two. Returns the last state of the predictor, too."""
    bus, registers = Bus(wait), Registers(costs)
    redirect = 0, steps[0].instruction.address
    queue, register = [], 0   # half-words of the waiting words, and half-words in the register
    asked, skip = 0, False    # the next word to ask for, and whether its lower half is not wanted
    halves = {}               # (stream, word) to the number of half-words that are wanted
    crossing = False          # the last word held the first half of the predicted branch
    foreseen = set()          # (stream, word) after which the core went on at the predicted target
    begun = done = None       # when the current instruction begins and ends
    begins = []
    position = 0
    for now in itertools.count():
        full = len(queue) + len(bus.accepted) >= 2
        word = bus.answer(now)
        arrived = None if word is None else halves[bus.stream, word]
        used = 0
        step = steps[position]
        instruction = step.instruction

        if begun is None and not redirect and 2 * register >= instruction.size:
            begun = now + registers.wait(instruction, now)
            begins.append(begun)
            registers.write(instruction, begun)
            expected = instruction.kind == "branch" and (bus.stream, last_word(instruction)) in foreseen
            if instruction.kind == "jump" or instruction.kind == "branch" and step.taken != expected:
                redirect = begun, step.next
            else:
                done = begun if expected else begun + duration(instruction, costs) - 1

        jumps = redirect and redirect[0] <= now
        if jumps:
            if predicts and begun is not None and instruction.kind == "branch":
                backward = step.taken and step.next < instruction.address
                if backward:
                    prediction = Prediction(instruction, step.next)
                elif not step.taken:
                    prediction = None
            bus.stream += 1
            queue, register = [], 0
            asked, skip, crossing = redirect[1] // 4, bool(redirect[1] & 2), False
            position += begun is not None
            redirect = begun = done = None
        else:
            if done == now:
                used = instruction.size // 2
                position += 1
                begun = done = None
            register -= used
            if arrived:
                queue.append(arrived)
            if queue and register <= (1 if queue[0] == 2 else 2):
                register += queue.pop(0)
        if position == len(steps):
            return begins, prediction

        if bus.offered is None and (jumps or not full):
            wanted, here = 1 if skip else 2, (bus.stream, asked)
            following, skip = asked + 1, False
            # The predictor compares the word that the core asks for next. The target of a jump goes
            # straight to the bus and is not compared, unless the bus makes it wait.
            if prediction and not (jumps and now >= bus.free):
                branch = prediction.branch
                split = last_word(branch) != branch.address // 4
                passed = branch.end % 4 == 2 and wanted == 1 and not split
                if crossing or asked == branch.address // 4 and not split and not passed:
                    foreseen.add(here)
                    if branch.end % 4 == 2:
                        wanted -= 1   # nothing after the branch
                    following, skip = prediction.target // 4, bool(prediction.target & 2)
                    crossing = False
                else:
                    crossing = split and asked == branch.address // 4
            halves[here] = wanted
            bus.offer(asked)
            asked = following
        bus.accept(now)


# ---------------------------------------------------------------- a path in its surroundings

CORES = {
    "ibex-small": Core(three_words),
    "ibex-opentitan": Core(line_buffers),
    "cv32e40s": Core(running_dry, blocks_twice=True),
    "cv32e40s-unhardened-pc": Core(running_dry, blocks_twice=True),
}


def surrounded(steps, guest):
    """A path with the instructions of the runner around it: a nop, the store that starts the clock
    and the call before it, and the store that stops the clock after it."""
    base, image = int(guest["address"], 16), bytes.fromhex(guest["image"])
    call, back = int(guest["call_site"], 16), int(guest["return_site"], 16)

    def step(address, following):
        word = int.from_bytes(image[address - base:address - base + 4], "little")
        return isa.Step(isa.decode(word, address), following, False, False)

    return [step(call - 8, call - 4), step(call - 4, call), step(call, steps[0].instruction.address),
            *steps[:-1], steps[-1]._replace(next=back), step(back, back + 4)]


CLOCK_STARTS = 1  # the position of the store that starts the clock in a surrounded path


def timeline(target, costs, wait, path, code, guest):
    """When each step of a surrounded path begins in the last call of a run, counted from the store that
    starts the clock."""
    steps = surrounded(path.steps, guest)
    if target in CORES:
        memory = Memory([(int(guest["address"], 16), bytes.fromhex(guest["image"])), *code.segments])
        begins = replay(steps, costs, CORES[target], wait, memory)
    else:
        begins = prediction = None
        for _ in range(cores.TARGETS[target].calls):  # the branch predictor remembers the call before
            begins, prediction = replay_hazard3(steps, costs, wait, target == "hazard3-default", prediction)
    return [begin - begins[CLOCK_STARTS] for begin in begins]


def predict(target, costs, wait, path, code, guest):
    """The cycles of a path in the last call of a run."""
    return timeline(target, costs, wait, path, code, guest)[-1]
