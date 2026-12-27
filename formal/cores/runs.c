// Random runs of a pair of cores, 512 at a time, each from the reset on. Usage:
//   runs CIRCUIT CYCLES same STATES    Both copies read the same data. Writes every eighth state to a file, 512 bits for each register.
//   runs CIRCUIT CYCLES other          They read other data, and nearly all addresses are the same. Counts what the outputs of the pair
//                                      say.
// A run ends with the first difference, or when it does something that the claim leaves out. A new one begins in its place.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { WORDS = 8, RUNS = 64 * WORDS };
typedef struct { uint64_t w[WORDS]; } Bits;  // one bit for each run

static uint64_t seed = 88172645463325252u;
static uint64_t draw(void) {
  seed ^= seed << 13, seed ^= seed >> 7, seed ^= seed << 17;
  return seed * 2685821657736338717u;
}
static uint32_t below(uint32_t n) { return (uint32_t)(draw() >> 33) % n; }

// ---------------------------------------------------------------- the circuit, see the format AIGER

static int inputs, registers, outputs, gates;
static uint32_t *next, *start, *output, *left, *right;  // literals: twice the number of a signal, plus 1 for its opposite
static char **input_name, **output_name;
static Bits *signal;                                    // 0, then the inputs, the registers and the gates

static uint32_t number(FILE *file) {
  uint32_t n = 0, shift = 0, byte;
  do byte = (uint32_t)getc(file), n |= (byte & 127) << shift, shift += 7; while (byte & 128);
  return n;
}

static void *space(int n, size_t size) {
  void *memory = calloc((size_t)n + 1, size);
  if (!memory) exit(1);
  return memory;
}

static void read_circuit(const char *path) {
  static char line[1 << 16];
  FILE *file = fopen(path, "rb");
  int all;
  if (!file || fscanf(file, "aig %d %d %d %d %d\n", &all, &inputs, &registers, &outputs, &gates) != 5) exit(1);
  next = space(registers, 4), start = space(registers, 4), output = space(outputs, 4), left = space(gates, 4), right = space(gates, 4);
  input_name = space(inputs, sizeof(char *)), output_name = space(outputs, sizeof(char *)), signal = space(all, sizeof(Bits));
  for (int n = 0; n < registers && fgets(line, sizeof line, file); n++) sscanf(line, "%u %u", &next[n], &start[n]);
  for (int n = 0; n < outputs && fgets(line, sizeof line, file); n++) sscanf(line, "%u", &output[n]);
  for (int n = 0; n < gates; n++) {
    left[n] = 2 * (uint32_t)(1 + inputs + registers + n) - number(file);
    right[n] = left[n] - number(file);
  }
  while (fgets(line, sizeof line, file) && line[0] != 'c') {
    char *name = strchr(line, ' ');
    line[strcspn(line, "\n")] = 0;
    if (line[0] == 'i') input_name[atoi(line + 1)] = strdup(name + 1);
    if (line[0] == 'o') output_name[atoi(line + 1)] = strdup(name + 1);
  }
  fclose(file);
}

static uint64_t value(uint32_t literal, int w) { return signal[literal >> 1].w[w] ^ -(uint64_t)(literal & 1); }

static void evaluate(void) {
  Bits *gate = signal + 1 + inputs + registers;
  for (int n = 0; n < gates; n++)
    for (int w = 0; w < WORDS; w++) gate[n].w[w] = value(left[n], w) & value(right[n], w);
}

static int find(char **names, int count, const char *name, int bit) {
  char wanted[64];
  snprintf(wanted, sizeof wanted, bit < 0 ? "%s" : "%s[%d]", name, bit);
  for (int n = 0; n < count; n++) if (names[n] && !strcmp(names[n], wanted)) return n;
  return -1;
}

// ---------------------------------------------------------------- the programs

// With `other`, addresses come from x0 and x2, which no instruction writes, and branches lead to the next instruction. Only after a jump
// into the middle of a wide instruction the core reads other instructions than these, and a run can end because two addresses differ.
static int same;

static uint32_t destination(void) { uint32_t r = below(32); return !same && r == 2 ? 3 : r; }
static uint32_t base(void) { return same ? below(32) : 2 * below(2); }

static uint32_t narrow(void) {
  uint32_t rd = destination(), rs = 1 + below(31), low = below(8), other = below(8), imm = below(32), any = (uint32_t)draw();
  rd = rd ? rd : 1;
  switch (below(same ? 16 : 12)) {
    case 0: return 0x0001 | rd << 7 | imm << 2;                                 // c.addi
    case 1: return 0x4001 | rd << 7 | imm << 2;                                 // c.li
    case 2: return 0x8002 | rd << 7 | rs << 2;                                  // c.mv
    case 3: return 0x9002 | rd << 7 | rs << 2;                                  // c.add
    case 4: return 0x8c01 | low << 7 | other << 2 | (imm & 3) << 5;             // c.sub, c.xor, c.or, c.and
    case 5: return 0x8001 | low << 7 | imm << 2 | (any & 1) << 10;              // c.srli, c.srai
    case 6: return 0x8801 | low << 7 | (any & 0x107c);                          // c.andi
    case 7: return 0x4002 | rd << 7 | (any & 0x107c);                           // c.lwsp
    case 8: return 0xc002 | rs << 2 | (any & 0x1f80);                           // c.swsp
    case 9: case 10: return 0xc001 | (any & 1) << 13 | low << 7 | (same ? any & 0x1c7c : 0x0008);  // c.beqz, c.bnez, to the next one
    case 11: return 0xa001 | (any & 0x1ffc);                                    // c.j
    case 12: case 13: return 0x4000 | low << 7 | other << 2 | (any & 0x1c60);   // c.lw
    case 14: return 0xc000 | low << 7 | other << 2 | (any & 0x1c60);            // c.sw
    default: return 0x8002 | rs << 7;                                           // c.jr
  }
}

static uint32_t wide(void) {
  static const uint32_t branch[] = {0, 1, 4, 5, 6, 7}, load[] = {0, 1, 2, 4, 5};
  uint32_t rd = destination() << 7, rs1 = below(32) << 15, rs2 = below(32) << 20, any = (uint32_t)draw(), f3 = below(8);
  switch (below(16)) {
    case 0: case 1: case 2: return 0x13 | rd | (f3 == 1 || f3 == 5 ? 0 : f3) << 12 | rs1 | (any & 0xfff00000);  // addi and others
    case 3: case 4: return 0x33 | rd | f3 << 12 | rs1 | rs2;                                                     // add and others
    case 5: case 6: f3 = same ? f3 : f3 & 3; return 0x02000033 | rd | f3 << 12 | rs1 | rs2;                      // mul, div
    case 7: return 0x02004033 | rd | f3 << 12 | base() << 15 | base() << 20;                                     // div, equal operands
    case 8: case 9: return 0x03 | rd | load[below(5)] << 12 | base() << 15 | (any & 0xfff00000);
    case 10: return 0x23 | (any & 0xfe000f80) | below(3) << 12 | base() << 15 | rs2;                             // sb, sh, sw
    case 11: case 12: case 13: return 0x63 | (same ? any & 0xe00 : 0x200) | branch[below(6)] << 12 | rs1 | rs2;  // to the next one
    case 14: return below(2) ? 0x37 | rd | (any & 0xfffff000) : 0x6f | rd | (any & 0xfffff000);                  // lui, jal
    default: return 0x67 | rd | base() << 15 | (any & 0xfff00000);                                               // jalr
  }
}

static uint32_t instruction_word(void) { return below(3) ? narrow() | narrow() << 16 : wide(); }

// ---------------------------------------------------------------- the runs

typedef struct { int bit[32]; } Port;
static Port port(char **names, int count, const char *name) {
  Port p;
  for (int k = 0; k < 32; k++) p.bit[k] = find(names, count, name, k);
  return p;
}

static void put(Port p, int run, uint32_t word) {
  for (int k = 0; k < 32; k++)
    if (word >> k & 1) signal[1 + p.bit[k]].w[run / 64] |= 1ull << run % 64;
}

static unsigned long long count(uint32_t literal) {
  unsigned long long total = 0;
  for (int w = 0; w < WORDS; w++) total += (unsigned)__builtin_popcountll(value(literal, w));
  return total;
}

int main(int argc, char **argv) {
  if (argc < 4) return 2;
  read_circuit(argv[1]);
  long cycles = atol(argv[2]);
  same = !strcmp(argv[3], "same");
  FILE *states = same && argc > 4 ? fopen(argv[4], "wb") : NULL;
  Bits *state = space(registers, sizeof(Bits)), *first = space(registers, sizeof(Bits));

  Port word = port(input_name, inputs, "instr_rdata"), decoded = port(output_name, outputs, "instruction");
  Port load1 = port(input_name, inputs, "load1"), load2 = port(input_name, inputs, "load2");
  Port a1 = port(input_name, inputs, "a1"), a2 = port(input_name, inputs, "a2");
  Port b1 = port(input_name, inputs, "b1"), b2 = port(input_name, inputs, "b2");
  int answer[] = {find(input_name, inputs, "instr_rvalid", -1), find(input_name, inputs, "data_rvalid", -1)};
  int ends = find(output_name, outputs, same ? "left_out" : "apart", -1), differ = find(output_name, outputs, "differ", -1);
  static const char *const counted[] = {"branches", "both_ways", "differ"};
  unsigned long long total[3] = {0}, ended = 0;

  for (int n = 0; n < registers; n++)
    for (int w = 0; w < WORDS; w++) first[n].w[w] = start[n] == 0 ? 0 : start[n] == 1 ? ~0ull : draw();
  memcpy(state, first, (size_t)registers * sizeof(Bits));

  for (long cycle = 0; cycle < cycles; cycle++) {
    for (int n = 0; n < inputs; n++) for (int w = 0; w < WORDS; w++) signal[1 + n].w[w] = draw();
    // In half of the runs an accepted request is answered in the next cycle, in the others later. In all of them the memories accept a
    // request in half of the cycles.
    for (int w = 0; w < WORDS; w++)
      for (int k = 0; k < 2; k++) signal[1 + answer[k]].w[w] = w % 2 ? ~0ull : signal[1 + answer[k]].w[w];
    for (int k = 0; k < 32; k++) memset(&signal[1 + word.bit[k]], 0, sizeof(Bits));
    const Port *data[] = {&load1, &load2, &a1, &a2, &b1, &b2};
    for (int d = 0; d < 6; d++)  // a quarter of the data is 0, so that branches on a comparison with 0 go both ways
      for (int w = 0; w < WORDS && data[d]->bit[0] >= 0; w++) {
        uint64_t zero = draw() & draw();
        for (int k = 0; k < 32; k++) signal[1 + data[d]->bit[k]].w[w] &= ~zero;
      }
    for (int k = 0; k < 32 && same; k++) signal[1 + load2.bit[k]] = signal[1 + load1.bit[k]];
    for (int run = 0; run < RUNS; run++) put(word, run, instruction_word());
    memcpy(signal + 1 + inputs, state, (size_t)registers * sizeof(Bits));
    if (a1.bit[0] >= 0) {
      // Loads, stores and jumps to a register use an address, so both copies read the same there.
      if (!same) evaluate();
      for (int w = 0; w < WORDS; w++) {
        uint64_t b[7], address = ~0ull;
        for (int k = 0; k < 7 && !same; k++) b[k] = value(output[decoded.bit[k]], w);
        if (!same) address = (~b[2] & ~b[3] & ~b[4] & ~b[6]) | (b[2] & ~b[3] & ~b[4] & b[5] & b[6]);  // 0x03, 0x23, 0x67
        for (int k = 0; k < 32; k++) {
          signal[1 + a2.bit[k]].w[w] = (signal[1 + a1.bit[k]].w[w] & address) | (signal[1 + a2.bit[k]].w[w] & ~address);
          if (same) signal[1 + b2.bit[k]].w[w] = signal[1 + b1.bit[k]].w[w];
        }
      }
    }
    evaluate();
    if (states && cycle % 8 == 7) fwrite(state, sizeof(Bits), (size_t)registers, states);
    for (int k = 0; k < 3; k++) total[k] += count(output[find(output_name, outputs, counted[k], -1)]);
    uint64_t over[WORDS];
    for (int w = 0; w < WORDS; w++) {
      over[w] = value(output[ends], w) | (same ? 0 : value(output[differ], w));
      ended += (unsigned)__builtin_popcountll(over[w]);
    }
    for (int n = 0; n < registers; n++)
      for (int w = 0; w < WORDS; w++) state[n].w[w] = (value(next[n], w) & ~over[w]) | (first[n].w[w] & over[w]);
  }
  if (states) fclose(states);
  printf("{\"cycles\": %ld, \"runs\": %llu, \"branches\": %llu, \"branches that went both ways\": %llu, "
         "\"runs with a difference\": %llu}\n", cycles * RUNS, ended + RUNS, total[0], total[1], total[2]);
}
