// Pins of CV32E40S.

#include "core.h"
#include "cv32e40s_model.h"

namespace {

using cxxrtl_design::p_cv32e40s__core;

bool odd_ones(uint32_t bits) { return __builtin_parity(bits); }

// Checksum of a response: one even parity bit per byte. The fifth bit covers the error flag, which
// is always zero here.
uint32_t response_checksum(uint32_t data) {
  uint32_t checksum = 0;
  for (int i = 0; i < 4; i++) checksum |= uint32_t{odd_ones(data >> 8 * i & 0xff)} << i;
  return checksum;
}

class Cv32e40s : public Core {
 public:
  Cv32e40s() {
    top_.p_boot__addr__i.set<uint32_t>(kReset);
    top_.p_mtvec__addr__i.set<uint32_t>(kVectors);
    top_.p_dm__halt__addr__i.set<uint32_t>(kVectors);
    top_.p_dm__exception__addr__i.set<uint32_t>(kVectors);
    top_.p_fetch__enable__i.set<bool>(true);
  }

  void set_reset(bool active) override { top_.p_rst__ni.set<bool>(!active); }

  Requests settle(const Response& instruction, const Response& data, const Grants& grants) override {
    // The core checks the inverted copy of each handshake signal.
    top_.p_instr__gnt__i.set<bool>(grants.instruction);
    top_.p_instr__gntpar__i.set<bool>(!grants.instruction);
    top_.p_data__gnt__i.set<bool>(grants.data);
    top_.p_data__gntpar__i.set<bool>(!grants.data);

    top_.p_instr__rvalid__i.set<bool>(instruction.valid);
    top_.p_instr__rvalidpar__i.set<bool>(!instruction.valid);
    top_.p_instr__rdata__i.set<uint32_t>(instruction.data);
    top_.p_instr__rchk__i.set<uint32_t>(response_checksum(instruction.data));

    top_.p_data__rvalid__i.set<bool>(data.valid);
    top_.p_data__rvalidpar__i.set<bool>(!data.valid);
    top_.p_data__rdata__i.set<uint32_t>(data.data);
    top_.p_data__rchk__i.set<uint32_t>(response_checksum(data.data));

    top_.p_clk__i.set<bool>(false);
    top_.step();

    Requests requests;
    requests.instruction.valid = top_.p_instr__req__o.get<bool>();
    requests.instruction.address = top_.p_instr__addr__o.get<uint32_t>();
    requests.data.valid = top_.p_data__req__o.get<bool>();
    requests.data.write = top_.p_data__we__o.get<bool>();
    requests.data.address = top_.p_data__addr__o.get<uint32_t>();
    requests.data.data = top_.p_data__wdata__o.get<uint32_t>();
    requests.data.byte_enable = top_.p_data__be__o.get<uint32_t>();
    return requests;
  }

  void clock_edge() override {
    top_.p_clk__i.set<bool>(true);
    top_.step();
  }

  const char* alarm() const override {
    if (top_.p_alert__major__o.get<bool>()) return "alert_major_o";
    if (top_.p_alert__minor__o.get<bool>()) return "alert_minor_o";
    return nullptr;
  }

  bool asleep() const override { return top_.p_core__sleep__o.get<bool>(); }

 private:
  p_cv32e40s__core top_;
};

}  // namespace

std::unique_ptr<Core> make_core() { return std::make_unique<Cv32e40s>(); }
