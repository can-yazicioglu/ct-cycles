// One flat memory. The instruction port and the data port of a core are two separate paths into it.

#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <stdexcept>
#include <vector>

class Memory {
 public:
  static constexpr uint32_t kSize = 0x00400000;

  Memory() : bytes_(kSize) {}

  void write_bytes(uint32_t address, const std::vector<uint8_t>& bytes) {
    check(address, bytes.size());
    std::copy(bytes.begin(), bytes.end(), bytes_.begin() + address);
  }

  bool holds(uint32_t address, const std::vector<uint8_t>& bytes) const {
    check(address, bytes.size());
    return std::equal(bytes.begin(), bytes.end(), bytes_.begin() + address);
  }

  // Both ports are 32 bits wide, so the two lowest address bits are ignored.
  uint32_t read_word(uint32_t address) const {
    address &= ~3u;
    check(address, 4);
    uint32_t word = 0;
    for (int i = 3; i >= 0; i--) word = word << 8 | bytes_[address + i];
    return word;
  }

  void write_word(uint32_t address, uint32_t word, unsigned byte_enable) {
    address &= ~3u;
    check(address, 4);
    for (int i = 0; i < 4; i++) {
      if (byte_enable >> i & 1) bytes_[address + i] = static_cast<uint8_t>(word >> 8 * i);
    }
  }

 private:
  static void check(uint32_t address, size_t length) {
    if (address >= kSize || length > kSize - address) {
      throw std::runtime_error("access outside of the memory");
    }
  }

  std::vector<uint8_t> bytes_;
};
