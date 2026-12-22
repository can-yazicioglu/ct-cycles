/* ct_add128 of the corpus with the carry computed by logic operations. The top bit of the sum
   says enough: a carry leaves it if both top bits are set, or if one of them is set and the top
   bit of the sum is not. */
#include <stdint.h>

void ct_add128(uint64_t *x, const uint64_t *y)
{
    uint64_t a = x[0], b = y[0], sum = a + b;
    uint64_t carry = ((a & b) | ((a | b) & ~sum)) >> 63;
    x[0] = sum;
    x[1] += y[1] + carry;
}
