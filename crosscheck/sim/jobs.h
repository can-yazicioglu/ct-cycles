// What the test bench is told to run. run.py writes the text that is read here.
//
// The text has one item per line, all numbers are hexadecimal:
//   mode <value>               value for the control register
//   entry <address>            entry address of the function
//   load <address> <bytes>     part of the program
//   arguments <a0> <a1> <a2> <a3>
//   fill <address> <bytes>     buffer to write before each call
//   want <address> <bytes>     what the memory must hold after each call
//   result <value>             what a0 must hold after each call
//   run <name>                 end of an input
// The first three kinds describe the program and come before the first input.

#pragma once

#include <cstdint>
#include <istream>
#include <optional>
#include <string>
#include <utility>
#include <vector>

using Bytes = std::vector<uint8_t>;
using Block = std::pair<uint32_t, Bytes>;  // address and content

struct Input {
  std::string name;
  uint32_t arguments[4] = {};
  std::vector<Block> fill;
  std::vector<Block> want;
  std::optional<uint32_t> result;
};

struct Jobs {
  uint32_t mode = 0;
  uint32_t entry = 0;
  std::vector<Block> program;
  std::vector<Input> inputs;
};

Jobs read_jobs(std::istream& text);
