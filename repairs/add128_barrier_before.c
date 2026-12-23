/* ct_add128 of the corpus with the barrier in front of the comparison instead of behind it. This is
   no repair: clang keeps the branch in all 20 builds. docs/repairs.md says why. */
#include <stdint.h>

static inline uint64_t barrier(uint64_t x)
{
    __asm__("" : "+r"(x));
    return x;
}

void ct_add128(uint64_t *x, const uint64_t *y)
{
    x[0] += y[0];
    uint64_t carry = barrier(x[0]) < barrier(y[0]);
    x[1] += y[1] + carry;
}
