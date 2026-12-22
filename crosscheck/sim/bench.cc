// Test bench: runs one program with a list of inputs and prints the cycles of each timed call.
//
// Usage: <simulator> <start-up program> < <jobs>
//
// jobs.h describes the jobs. One line comes out per input: its name, the control register as read
// back, the cycles of each call.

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
constexpr size_t kCalls = 2;

constexpr int kResetCycles = 8;
constexpr uint64_t kCycleLimit = 200000;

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
// ones before it.
Outcome run(const Bytes& startup, const Jobs& jobs, const Input& input) {
  Memory memory;
  memory.write_bytes(kVectors, startup);
  for (const auto& [address, bytes] : jobs.program) memory.write_bytes(address, bytes);
  memory.write_word(kParameters + 0, jobs.mode, 0xf);
  memory.write_word(kParameters + 4, jobs.entry, 0xf);
  for (int i = 0; i < 4; i++) memory.write_word(kParameters + 8 + 4 * i, input.arguments[i], 0xf);

  std::unique_ptr<Core> core = make_core();
  core->set_reset(true);
  for (int i = 0; i < kResetCycles; i++) {
    core->settle({}, {});
    core->clock_edge();
  }
  core->set_reset(false);

  Outcome outcome;
  Response instruction, data;
  bool running = false;  // from the first mark on
  uint64_t started = 0;
  size_t results = 0;
  for (uint64_t cycle = 0; cycle < kCycleLimit; cycle++) {
    const Requests requests = core->settle(instruction, data);
    if (const char* alarm = core->alarm()) fail(std::string("alarm: ") + alarm);
    if (running && core->asleep()) fail("the core went to sleep");

    // Both ports accept each request in the cycle in which it is made and answer in the next one.
    const Request& fetch = requests.instruction;
    instruction = {fetch.valid, fetch.valid ? memory.read_word(fetch.address) : 0};
    const Request& access = requests.data;
    data = {access.valid, 0};
    if (access.valid && !access.write) data.data = memory.read_word(access.address);
    if (access.valid && access.write) {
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
        case kPrepare:
          for (const auto& [address, bytes] : input.fill) memory.write_bytes(address, bytes);
          break;
        case kResult:
          check_outputs(input, memory, access.data);
          results++;
          break;
        case kDone:
          if (outcome.cycles.size() != kCalls || results != kCalls) fail("a call is missing");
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

void run_all(const Bytes& startup, const Jobs& jobs) {
  for (const Input& input : jobs.inputs) {
    Outcome outcome;
    try {
      outcome = run(startup, jobs, input);
    } catch (const std::exception& error) {
      fail(input.name + ": " + error.what());
    }
    std::cout << input.name << ' ' << std::hex << outcome.mode << std::dec;
    for (uint64_t cycles : outcome.cycles) std::cout << ' ' << cycles;
    std::cout << '\n';
  }
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 2) {
    std::cerr << "usage: " << argv[0] << " <start-up program> < <jobs>\n";
    return 2;
  }
  try {
    std::ifstream file(argv[1], std::ios::binary);
    const Bytes startup{std::istreambuf_iterator<char>(file), {}};
    if (startup.empty()) fail("cannot read the start-up program");
    run_all(startup, read_jobs(std::cin));
  } catch (const std::exception& error) {
    std::cerr << error.what() << "\n";
    return 1;
  }
  return 0;
}
