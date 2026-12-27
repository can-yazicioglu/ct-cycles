/* Takes a if the lowest bit of choose_a is set, and b if not. For docs/your-function.md. */
unsigned select_word(unsigned choose_a, unsigned a, unsigned b)
{
    unsigned mask = -(choose_a & 1);
#ifdef BARRIER
    __asm__("" : "+r"(mask));   /* hides the mask from the compiler */
#endif
    return (a & mask) | (b & ~mask);
}
