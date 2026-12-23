// Pins of Ibex.

#include "core.h"
#include "ibex_model.h"

namespace {

using cxxrtl_design::p_ibex__top;

// Multi-bit encodings of on and off, ibex_mubi_t in ibex_pkg.sv.
constexpr uint32_t kOn = 0b0101;
constexpr uint32_t kOff = 0b1010;

// Check bits of a bus word, as in prim_secded_inv_39_32_enc.sv.
uint32_t integrity(uint32_t data) {
  static constexpr uint32_t kMask[7] = {0x2606BD25, 0xDEBA8050, 0x413D89AA, 0x31234ED1,
                                        0xC2C1323B, 0x2DCC624C, 0x98505586};
  static constexpr uint32_t kInverted = 0b0101010;
  uint32_t bits = kInverted;
  for (int i = 0; i < 7; i++) bits ^= uint32_t(__builtin_parity(data & kMask[i])) << i;
  return bits;
}

class Ibex : public Core {
 public:
  Ibex() {
    // The first instruction is fetched 0x80 behind the boot address, which also is the address of
    // the exception table.
    top_.p_boot__addr__i.set<uint32_t>(kVectors);
    top_.p_fetch__enable__i.set<uint32_t>(kOn);
    top_.p_mcounteren__writable__i.set<uint32_t>(kOn);
    top_.p_scan__rst__ni.set<bool>(true);

    // The programs are plain RV32IMC, so the capability mode of this configuration stays off.
    top_.p_cheriot__enable__i.set<uint32_t>(kOff);
    top_.p_cheriot__enable__shadow__i.set<uint32_t>(kOff);
    top_.p_cheriot__enable__cmp__i.set<uint32_t>(kOff);
    top_.p_data__tag__i.set<uint32_t>(kOff);
  }

  void set_reset(bool active) override { top_.p_rst__ni.set<bool>(!active); }

  Requests settle(const Response& instruction, const Response& data, const Grants& grants) override {
    top_.p_instr__gnt__i.set<bool>(grants.instruction);
    top_.p_data__gnt__i.set<bool>(grants.data);

    top_.p_instr__rvalid__i.set<bool>(instruction.valid);
    top_.p_instr__rdata__i.set<uint32_t>(instruction.data);
    top_.p_instr__rdata__intg__i.set<uint32_t>(integrity(instruction.data));

    top_.p_data__rvalid__i.set<bool>(data.valid);
    top_.p_data__rdata__i.set<uint32_t>(data.data);
    top_.p_data__rdata__intg__i.set<uint32_t>(integrity(data.data));

    // A request for a new scrambling key is answered in the next cycle, with the key zero.
    top_.p_scramble__key__valid__i.set<bool>(top_.p_scramble__req__o.get<bool>());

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
    if (top_.p_alert__major__internal__o.get<bool>()) return "alert_major_internal_o";
    if (top_.p_alert__major__bus__o.get<bool>()) return "alert_major_bus_o";
    if (top_.p_alert__minor__o.get<bool>()) return "alert_minor_o";
    if (top_.p_double__fault__seen__o.get<bool>()) return "double_fault_seen_o";
    return nullptr;
  }

  bool asleep() const override { return top_.p_core__sleep__o.get<bool>(); }

 private:
  p_ibex__top top_;
};

}  // namespace

std::unique_ptr<Core> make_core() { return std::make_unique<Ibex>(); }
