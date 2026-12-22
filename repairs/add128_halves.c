/* ct_add128 of the corpus with the lower word added in two halves of 32 bits. Each half leaves
   its carry in the upper part of a 64-bit number, so nothing is compared. */
#include <stdint.h>

void ct_add128(uint64_t *x, const uint64_t *y)
{
    uint64_t low = (x[0] & 0xffffffff) + (y[0] & 0xffffffff);
    uint64_t high = (x[0] >> 32) + (y[0] >> 32) + (low >> 32);
    x[0] = high << 32 | (low & 0xffffffff);
    x[1] += y[1] + (high >> 32);
}
