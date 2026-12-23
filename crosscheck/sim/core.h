// What the test bench needs from a core. ibex.cc and cv32e40s.cc each implement it once, and every
// simulator is linked with exactly one of them.

#pragma once

#include <cstdint>
#include <memory>

// What a core asks for in a clock cycle. It repeats a request until the memory accepts it.
struct Request {
  bool valid = false;
  bool write = false;
  uint32_t address = 0;
  uint32_t data = 0;
  unsigned byte_enable = 0;
};

// The answer to an earlier request.
struct Response {
  bool valid = false;
  uint32_t data = 0;
};

struct Requests {
  Request instruction;
  Request data;
};

// Whether the memory accepts a request in this cycle.
struct Grants {
  bool instruction = true;
  bool data = true;
};

class Core {
 public:
  virtual ~Core() = default;

  virtual void set_reset(bool active) = 0;

  // First part of a clock cycle: the responses arrive, the logic settles, the requests are read.
  virtual Requests settle(const Response& instruction, const Response& data, const Grants& grants) = 0;

  // Second part of a clock cycle: the rising edge.
  virtual void clock_edge() = 0;

  // Name of an output that reports a problem in the current cycle, or null.
  virtual const char* alarm() const = 0;

  // True if the core wants its clock to be stopped. The models have no clock gate for this, so a
  // program must never let it happen while something is measured.
  virtual bool asleep() const = 0;
};

// Addresses that both cores take as inputs. The start-up program sits there.
constexpr uint32_t kVectors = 0x00200000;
constexpr uint32_t kReset = kVectors + 0x80;

// A core in its state before the first reset.
std::unique_ptr<Core> make_core();
