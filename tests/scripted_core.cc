// A core that plays a script, to try the alarms of the second test bench without a simulator. The variable SCRIPT holds one
// word for each cycle: a store is address=data in hexadecimal digits, "alert" and "sleep" are what the core reports.

#include <cstdlib>
#include <sstream>
#include <string>
#include <vector>

#include "core.h"

namespace {

class ScriptedCore : public Core {
 public:
  ScriptedCore() {
    std::istringstream script(std::getenv("SCRIPT"));
    for (std::string word; script >> word;) words_.push_back(word);
  }

  void set_reset(bool active) override { reset_ = active; }

  // The memory of the test accepts every request at once.
  Requests settle(const Response&, const Response&, const Grants&) override {
    Requests requests;
    const std::string word = now();
    if (const size_t sign = word.find('='); sign != std::string::npos) {
      requests.data = {true, true, number(word.substr(0, sign)), number(word.substr(sign + 1)), 0xf};
    }
    return requests;
  }

  void clock_edge() override { next_ += !reset_; }
  const char* alarm() const override { return now() == "alert" ? "alert" : nullptr; }
  bool asleep() const override { return now() == "sleep"; }

 private:
  static uint32_t number(const std::string& digits) { return static_cast<uint32_t>(std::stoul(digits, nullptr, 16)); }

  // Nothing happens during the reset and after the last word.
  std::string now() const { return !reset_ && next_ < words_.size() ? words_[next_] : ""; }

  std::vector<std::string> words_;
  size_t next_ = 0;
  bool reset_ = true;
};

}  // namespace

std::unique_ptr<Core> make_core() { return std::make_unique<ScriptedCore>(); }
