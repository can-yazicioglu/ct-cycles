// Test bench: runs one program with a list of inputs and prints the cycles of two calls for each.
//
// Usage: <simulator> <start-up program> <delay of fetches> <delay of data> <fetches overlap: 0 or 1>
//        <calls that come first> < <jobs>
//
// The two delays say how many cycles later than in the next one an answer arrives. Every input is
// called twice. The calls that come first take the inputs of the program in turn and fill a cache.
// jobs.h describes the jobs. One line comes out per input: its name, the control register as read
// back, the cycles of its two calls.

#include <algorithm>
#include <deque>
#include <exception>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>

#include "core.h"
#include "jobs.h"
#include "memory.h"

namespace {

// Shared with start/start.S.
constexpr uint32_t kParameters = 0x00210000;
constexpr uint32_t kMarks = 0x00240000;
enum Mark : uint32_t {
  kStart = kMarks + 0,
  kStop = kMarks + 4,
  kMode = kMarks + 8,
  kPrepare = kMarks + 12,
  kResult = kMarks + 16,
  kDone = kMarks + 20,
  kTrap = kMarks + 24,
};
constexpr size_t kCalls = 2;  // of the input that is measured

constexpr int kResetCycles = 8;
constexpr uint64_t kCycleLimit = 200000;

struct Timing {
  size_t fetch_delay, data_delay;
  bool overlap;  // the memory accepts a fetch while the answer to another one is on its way
  size_t calls_first;
};

// One side of the memory. A response is on its way for `delay` cycles before it reaches the core.
class Port {
 public:
  Port(size_t delay, bool overlap) : overlap_(overlap), coming_(delay) {}

  bool accepts() const {
    return overlap_ || std::none_of(coming_.begin(), coming_.end(), [](const Response& r) { return r.valid; });
  }

  // Takes the response to the request of this cycle and returns what the core sees in the next one.
  Response pass(const Response& response) {
    coming_.push_back(response);
    const Response next = coming_.front();
    coming_.pop_front();
    return next;
  }

 private:
  bool overlap_;
  std::deque<Response> coming_;  // one for each cycle, valid or not
};

struct Outcome {
  uint32_t mode = 0;
  std::vector<uint64_t> cycles;
};

[[noreturn]] void fail(const std::string& reason) { throw std::runtime_error(reason); }

void check_outputs(const Input& input, const Memory& memory, uint32_t result) {
  if (input.result && result != *input.result) fail("wrong result");
  for (const auto& [address, bytes] : input.want) {
    if (!memory.holds(address, bytes)) fail("wrong memory content");
  }
}

// Every run starts with a core and a memory that have never been used, so no run can depend on the
// ones before it. It makes these calls one after the other.
Outcome run(const Bytes& startup, const Timing& timing, const Jobs& jobs, const std::vector<const Input*>& calls) {
  Memory memory;
  memory.write_bytes(kVectors, startup);
  for (const auto& [address, bytes] : jobs.program) memory.write_bytes(address, bytes);
  memory.write_word(kParameters + 0, jobs.mode, 0xf);
  memory.write_word(kParameters + 4, jobs.entry, 0xf);
  memory.write_word(kParameters + 24, uint32_t(calls.size()), 0xf);

  std::unique_ptr<Core> core = make_core();
  core->set_reset(true);
  for (int i = 0; i < kResetCycles; i++) {
    core->settle({}, {}, {});
    core->clock_edge();
  }
  core->set_reset(false);

  Outcome outcome;
  Response instruction, data;
  Port fetches(timing.fetch_delay, timing.overlap), accesses(timing.data_delay, false);
  bool running = false;  // from the first mark on
  uint64_t started = 0;
  size_t prepared = 0, results = 0;
  for (uint64_t cycle = 0; cycle < kCycleLimit; cycle++) {
    const Grants grants{fetches.accepts(), accesses.accepts()};
    const Requests requests = core->settle(instruction, data, grants);
    if (const char* alarm = core->alarm()) fail(std::string("alarm: ") + alarm);
    if (running && core->asleep()) fail("the core went to sleep");

    const Request& fetch = requests.instruction;
    const bool fetched = fetch.valid && grants.instruction;
    instruction = fetches.pass({fetched, fetched ? memory.read_word(fetch.address) : 0});
    const Request& access = requests.data;
    const bool accessed = access.valid && grants.data;
    data = accesses.pass({accessed, accessed && !access.write ? memory.read_word(access.address) : 0});
    if (accessed && access.write) {
      switch (access.address) {
        case kStart:
          started = cycle;
          break;
        case kStop:
          outcome.cycles.push_back(cycle - started);
          break;
        case kMode:
          outcome.mode = access.data;
          running = true;
          break;
        case kPrepare: {
          const Input& input = *calls.at(prepared++);
          for (int i = 0; i < 4; i++) memory.write_word(kParameters + 8 + 4 * i, input.arguments[i], 0xf);
          for (const auto& [address, bytes] : input.fill) memory.write_bytes(address, bytes);
          break;
        }
        case kResult:
          check_outputs(*calls.at(results++), memory, access.data);
          break;
        case kDone:
          if (outcome.cycles.size() != calls.size() || results != calls.size()) fail("a call is missing");
          return outcome;
        case kTrap:
          fail("exception with cause " + std::to_string(access.data));
        default:
          memory.write_word(access.address, access.data, access.byte_enable);
      }
    }
    core->clock_edge();
  }
  fail("no end within the cycle limit");
}

void run_all(const Bytes& startup, const Timing& timing, const Jobs& jobs) {
  for (const Input& input : jobs.inputs) {
    std::vector<const Input*> calls;
    while (calls.size() < timing.calls_first) {
      for (const Input& other : jobs.inputs) calls.push_back(&other);
    }
    calls.insert(calls.end(), kCalls, &input);
    Outcome outcome;
    try {
      outcome = run(startup, timing, jobs, calls);
    } catch (const std::exception& error) {
      fail(input.name + ": " + error.what());
    }
    std::cout << input.name << ' ' << std::hex << outcome.mode << std::dec;
    for (auto cycles = outcome.cycles.end() - kCalls; cycles != outcome.cycles.end(); ++cycles) std::cout << ' ' << *cycles;
    std::cout << '\n';
  }
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 6) {
    std::cerr << "usage: " << argv[0]
              << " <start-up program> <delay of fetches> <delay of data> <fetches overlap: 0 or 1>"
                 " <calls that come first> < <jobs>\n";
    return 2;
  }
  try {
    std::ifstream file(argv[1], std::ios::binary);
    const Bytes startup{std::istreambuf_iterator<char>(file), {}};
    if (startup.empty()) fail("cannot read the start-up program");
    run_all(startup, {std::stoul(argv[2]), std::stoul(argv[3]), std::stoul(argv[4]) != 0, std::stoul(argv[5])},
            read_jobs(std::cin));
  } catch (const std::exception& error) {
    std::cerr << error.what() << "\n";
    return 1;
  }
  return 0;
}
