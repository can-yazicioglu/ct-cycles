/* Takes a for every bit of the secret that is set, and b for the others, and adds them up. For docs/your-function.md. */
unsigned sum_of_chosen(unsigned secret, unsigned a, unsigned b)
{
    unsigned sum = 0;
    for (int bit = 0; bit < 32; bit++) {
        unsigned mask = -(secret >> bit & 1);
        sum += (a & mask) | (b & ~mask);
    }
    return sum;
}
