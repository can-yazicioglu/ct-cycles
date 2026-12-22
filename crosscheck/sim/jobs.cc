#include "jobs.h"

#include <sstream>
#include <stdexcept>

namespace {

uint32_t read_number(std::istream& in) {
  uint32_t value;
  if (!(in >> std::hex >> value)) throw std::runtime_error("number expected");
  return value;
}

Block read_block(std::istream& in) {
  const uint32_t address = read_number(in);
  std::string digits;
  if (!(in >> digits) || digits.size() % 2) throw std::runtime_error("bytes expected");
  Bytes bytes;
  for (size_t i = 0; i < digits.size(); i += 2) {
    bytes.push_back(static_cast<uint8_t>(std::stoul(digits.substr(i, 2), nullptr, 16)));
  }
  return {address, bytes};
}

}  // namespace

Jobs read_jobs(std::istream& text) {
  Jobs jobs;
  Input input;
  std::string line;
  while (std::getline(text, line)) {
    std::istringstream in(line);
    std::string item;
    in >> item;
    if (item == "mode") {
      jobs.mode = read_number(in);
    } else if (item == "entry") {
      jobs.entry = read_number(in);
    } else if (item == "load") {
      jobs.program.push_back(read_block(in));
    } else if (item == "arguments") {
      for (uint32_t& argument : input.arguments) argument = read_number(in);
    } else if (item == "fill") {
      input.fill.push_back(read_block(in));
    } else if (item == "want") {
      input.want.push_back(read_block(in));
    } else if (item == "result") {
      input.result = read_number(in);
    } else if (item == "run") {
      in >> input.name;
      jobs.inputs.push_back(input);
      input = {};
    } else {
      throw std::runtime_error("unknown item: " + line);
    }
  }
  return jobs;
}
