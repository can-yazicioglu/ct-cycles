// Test bench for one core, driven through the ports of rtl/core_port_*.sv.
//
// It reads a job from standard input: the guest program that calls the measured function, then for
// every cell the code of the function and its runs. A run is a list of calls, and each call has its
// own arguments, buffers and expected outputs.
// Each run starts on a fresh model of the core, from reset, so nothing carries over from one run to
// the next. The later calls of a run show what a cache or a branch predictor remembers.
//
// The clock is read outside the core. A count is the number of cycles between the moments in
// which the memory accepts two marker stores, one right before the call and one right after it.

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "Vcore_port.h"
#include "layout.h"
#include "verilated.h"

namespace {

using Bytes = std::vector<uint8_t>;

struct Options {
  uint32_t mode = 0;       // value written to the control register that holds the timing mode
  unsigned wait = 0;       // extra cycles for every instruction fetch
  bool overlap = false;    // accept a fetch in every cycle, even while others are on their way
  unsigned data_wait = 0;  // extra cycles for every load and store
  uint32_t delay = 1;      // turns of the start-up loop, long enough for a cache to clear itself
  int seed = 0;            // 0 starts every register at zero, anything else at random values
  bool trace = false;      // print every retired instruction with its cycle
};

struct Segment {
  uint32_t address;
  Bytes bytes;
};

struct Guest {
  Segment image;
  uint32_t call_site = 0, return_site = 0;
};

struct Cell {
  std::string name;
  uint32_t entry = 0;
  std::vector<Segment> code;
};

struct Input {
  std::string name;
  uint32_t args[4] = {0, 0, 0, 0};
  bool returns = false;
  uint32_t result = 0;
  std::vector<Segment> fill, want;
};

struct Call {
  uint64_t cycles = 0;
  uint64_t instructions = 0;
  uint64_t trace_hash = 0xcbf29ce484222325;  // FNV-1a over the retired addresses
};

struct Outcome {
  uint32_t mode = 0;
  std::vector<Call> calls;
  std::string problem;  // empty when the run is valid
};

class Memory {
 public:
  Memory() : ram_(RAM_SIZE, 0) {}

  void load(const Segment& s) {
    if (s.address < RAM_BASE || s.address + s.bytes.size() > RAM_BASE + RAM_SIZE)
      throw std::runtime_error("segment outside the memory");
    std::copy(s.bytes.begin(), s.bytes.end(), ram_.begin() + (s.address - RAM_BASE));
  }

  bool holds(const Segment& s) const {
    return std::equal(s.bytes.begin(), s.bytes.end(), ram_.begin() + (s.address - RAM_BASE));
  }

  uint32_t read(uint32_t address) const {
    const uint32_t at = (address & ~3u) - RAM_BASE;
    if (at >= RAM_SIZE) return 0;
    return ram_[at] | ram_[at + 1] << 8 | ram_[at + 2] << 16 | uint32_t(ram_[at + 3]) << 24;
  }

  void write(uint32_t address, uint32_t data, unsigned byte_enable) {
    const uint32_t at = (address & ~3u) - RAM_BASE;
    if (at >= RAM_SIZE) return;
    for (int i = 0; i < 4; i++)
      if (byte_enable >> i & 1) ram_[at + i] = uint8_t(data >> 8 * i);
  }

  void write_word(uint32_t address, uint32_t data) { write(address, data, 0xf); }

 private:
  Bytes ram_;
};

// One memory port. A transfer that is accepted in one cycle is answered 1 + wait cycles later. The
// next one can be accepted in the cycle of the answer, or in any cycle if transfers may overlap.
class Port {
 public:
  explicit Port(unsigned wait, bool overlap = false) : wait_(wait), overlap_(overlap) {}

  bool answers() const { return !open_.empty() && open_.front().left == 0; }
  bool grants() const { return overlap_ || open_.empty() || answers(); }
  uint32_t address() const { return open_.front().address; }

  void clock(bool request, uint32_t address) {
    const bool accepted = request && grants();
    if (answers()) open_.pop_front();
    for (Transfer& transfer : open_) transfer.left--;
    if (accepted) open_.push_back({address, wait_});
  }

 private:
  struct Transfer {
    uint32_t address;
    unsigned left;  // cycles until the one of the answer
  };

  unsigned wait_;
  bool overlap_;
  std::deque<Transfer> open_;
};

class Run {
 public:
  Run(const Options& options, const Guest& guest, const Cell& cell, const std::vector<Input>& inputs)
      : options_(options), guest_(guest), cell_(cell), inputs_(inputs),
        instr_(options.wait, options.overlap), data_(options.data_wait) {
    // Ibex looks for this switch and would print the names of its memories if a random start value
    // happened to set it.
    const char* arguments[] = {"bench", "+show_mem_paths=0"};
    context_.commandArgs(2, arguments);
    context_.randReset(options.seed ? 2 : 0);
    context_.randSeed(options.seed ? options.seed : 1);
    core_ = std::make_unique<Vcore_port>(&context_);
    memory_.load(guest.image);
    for (const Segment& s : cell.code) memory_.load(s);
    memory_.write_word(CALL_BLOCK + CALL_MODE, options.mode);
    memory_.write_word(CALL_BLOCK + CALL_DELAY, options.delay);
  }

  Outcome go() {
    // The reset needs a falling edge while the clock runs. Some registers behind a clock gate
    // miss a reset that is active from the start.
    for (unsigned cycle = 0; cycle < 10; cycle++) step(cycle < 2 || cycle >= 8);
    const uint64_t limit = 200000 + 4ull * options_.delay * (4 + options_.wait);
    while (!done_ && outcome_.problem.empty()) {
      step(true);
      if (cycle_ > limit) fail("no end after " + std::to_string(cycle_) + " cycles");
    }
    core_->final();
    return outcome_;
  }

 private:
  void fail(const std::string& what) {
    if (outcome_.problem.empty()) outcome_.problem = what;
  }

  // One clock cycle. The inputs of the core are set while the clock is low, from the state that
  // the memory had after the last edge, so no answer depends on a request of the same cycle.
  void step(bool reset_released) {
    Vcore_port& c = *core_;
    c.rst_ni = reset_released;
    c.instr_gnt_i = instr_.grants();
    c.instr_rvalid_i = instr_.answers();
    c.instr_rdata_i = instr_.answers() ? memory_.read(instr_.address()) : 0;
    c.data_gnt_i = data_.grants();
    c.data_rvalid_i = data_.answers();
    c.data_rdata_i = data_.answers() ? memory_.read(data_.address()) : 0;
    c.clk_i = 0;
    c.eval();
    context_.timeInc(1);

    const bool instr_request = c.instr_req_o && reset_released;
    const uint32_t instr_address = c.instr_addr_o;
    const bool data_request = c.data_req_o && reset_released;
    const uint32_t data_address = c.data_addr_o;
    const bool data_write = c.data_we_o;
    const unsigned data_enable = c.data_be_o;
    const uint32_t write_data = c.data_wdata_o;  // belongs to the store accepted one cycle ago
    const bool retired = c.retire_o && reset_released;
    const uint32_t retired_pc = c.retire_pc_o;
    if (reset_released && cycle_ > 10 && c.alert_o) fail("the core raised an alert");

    c.clk_i = 1;
    c.eval();
    context_.timeInc(1);

    if (store_pending_) finish_store(write_data);
    store_pending_ = data_request && data_.grants() && data_write;
    if (store_pending_) {
      store_address_ = data_address;
      store_enable_ = data_enable;
      if (data_address == MMIO + MMIO_MARK) mark();
    }
    if (retired) retire(retired_pc);
    instr_.clock(instr_request, instr_address);
    data_.clock(data_request, data_address);
    cycle_++;
  }

  void finish_store(uint32_t data) {
    switch (store_address_) {
      case MMIO + MMIO_MODE: outcome_.mode = data; break;
      case MMIO + MMIO_READY: prepare(); break;
      case MMIO + MMIO_MARK: break;
      case MMIO + MMIO_RESULT: check(data); break;
      case MMIO + MMIO_TRAP: fail("trap"); break;
      default: memory_.write(store_address_, data, store_enable_);
    }
  }

  void prepare() {
    if (outcome_.calls.size() == inputs_.size()) {
      done_ = true;
      return;
    }
    outcome_.calls.emplace_back();
    for (const Segment& s : input().fill) memory_.load(s);
    memory_.write_word(CALL_BLOCK + CALL_TARGET, cell_.entry);
    for (int i = 0; i < 4; i++) memory_.write_word(CALL_BLOCK + CALL_ARGS + 4 * i, input().args[i]);
  }

  // The input of the current call.
  const Input& input() const { return inputs_[outcome_.calls.size() - 1]; }

  void mark() {
    marks_++;
    if (marks_ % 2 == 1) started_ = cycle_;
    else outcome_.calls.back().cycles = cycle_ - started_;
  }

  void retire(uint32_t pc) {
    if (pc == guest_.call_site) {
      inside_ = true;
    } else if (pc == guest_.return_site) {
      inside_ = false;
    } else if (inside_) {
      Call& call = outcome_.calls.back();
      call.instructions++;
      for (int i = 0; i < 4; i++)
        call.trace_hash = (call.trace_hash ^ (pc >> 8 * i & 0xff)) * 0x100000001b3;
      if (options_.trace)
        std::printf("trace %s %s %zu %llu %08x\n", cell_.name.c_str(), input().name.c_str(),
                    outcome_.calls.size(), static_cast<unsigned long long>(cycle_ - started_), pc);
    }
  }

  void check(uint32_t result) {
    if (input().returns && result != input().result) fail("wrong result");
    for (const Segment& s : input().want)
      if (!memory_.holds(s)) fail("wrong buffer");
  }

  const Options& options_;
  const Guest& guest_;
  const Cell& cell_;
  const std::vector<Input>& inputs_;

  VerilatedContext context_;
  std::unique_ptr<Vcore_port> core_;
  Memory memory_;
  Port instr_, data_;

  uint64_t cycle_ = 0, started_ = 0;
  unsigned marks_ = 0;
  bool inside_ = false, done_ = false;
  bool store_pending_ = false;
  uint32_t store_address_ = 0;
  unsigned store_enable_ = 0;
  Outcome outcome_;
};

Bytes parse_bytes(const std::string& hex) {
  if (hex.size() % 2) throw std::runtime_error("odd number of hex digits");
  Bytes out;
  for (size_t i = 0; i < hex.size(); i += 2)
    out.push_back(uint8_t(std::stoul(hex.substr(i, 2), nullptr, 16)));
  return out;
}

uint32_t parse_word(const std::string& hex) { return uint32_t(std::stoul(hex, nullptr, 16)); }

Segment parse_segment(std::istringstream& line) {
  std::string address, bytes;
  line >> address >> bytes;
  return {parse_word(address), parse_bytes(bytes)};
}

void report(const Cell& cell, const std::string& name, const Outcome& outcome) {
  std::printf("%s %s %x", cell.name.c_str(), name.c_str(), outcome.mode);
  for (const Call& c : outcome.calls)
    std::printf(" %llu:%llu:%016llx", static_cast<unsigned long long>(c.cycles),
                static_cast<unsigned long long>(c.instructions),
                static_cast<unsigned long long>(c.trace_hash));
  std::printf(" %s\n", outcome.problem.empty() ? "ok" : ("FAILED: " + outcome.problem).c_str());
}

// The job is a list of lines. The first word says what the line holds. An input is one call, and a
// run makes the calls that were listed since the last one. It carries the name of its first input.
int run_job(const Options& options, std::istream& job) {
  Guest guest;
  Cell cell;
  std::vector<Input> inputs;
  bool valid = true;
  std::string text;
  while (std::getline(job, text)) {
    std::istringstream line(text);
    std::string word, a, b, c, d, result;
    line >> word;
    if (word == "guest") {
      guest.image = parse_segment(line);
      line >> a >> b;
      guest.call_site = parse_word(a);
      guest.return_site = parse_word(b);
    } else if (word == "cell") {
      cell = Cell();
      line >> cell.name >> a;
      cell.entry = parse_word(a);
    } else if (word == "load") {
      cell.code.push_back(parse_segment(line));
    } else if (word == "input") {
      Input& input = inputs.emplace_back();
      line >> input.name >> a >> b >> c >> d >> result;
      input.args[0] = parse_word(a);
      input.args[1] = parse_word(b);
      input.args[2] = parse_word(c);
      input.args[3] = parse_word(d);
      input.returns = result != "-";
      if (input.returns) input.result = parse_word(result);
    } else if (word == "fill") {
      inputs.back().fill.push_back(parse_segment(line));
    } else if (word == "want") {
      inputs.back().want.push_back(parse_segment(line));
    } else if (word == "run") {
      const Outcome outcome = Run(options, guest, cell, inputs).go();
      valid &= outcome.problem.empty();
      report(cell, inputs.front().name, outcome);
      inputs.clear();
    } else if (!word.empty()) {
      throw std::runtime_error("unknown word in the job: " + word);
    }
  }
  return valid ? 0 : 1;
}

}  // namespace

int main(int argc, char** argv) {
  Options options;
  for (int i = 1; i < argc; i++) {
    const std::string name = argv[i];
    if (name == "--trace" || name == "--overlap") {
      (name == "--trace" ? options.trace : options.overlap) = true;
      continue;
    }
    if (i + 1 == argc) {
      std::cerr << "missing value for " << name << "\n";
      return 2;
    }
    const unsigned long value = std::stoul(argv[++i], nullptr, 0);
    if (name == "--mode") options.mode = uint32_t(value);
    else if (name == "--wait") options.wait = unsigned(value);
    else if (name == "--data-wait") options.data_wait = unsigned(value);
    else if (name == "--delay") options.delay = uint32_t(value);
    else if (name == "--seed") options.seed = int(value);
    else {
      std::cerr << "unknown option " << name << "\n";
      return 2;
    }
  }
  try {
    return run_job(options, std::cin);
  } catch (const std::exception& e) {
    std::cerr << "bench: " << e.what() << "\n";
    return 2;
  }
}
