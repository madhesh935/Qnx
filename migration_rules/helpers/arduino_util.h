/* ---- Arduino utility functions (pure logic, portable) ---- */
#ifndef PL_ARDUINO_UTIL
#define PL_ARDUINO_UTIL
typedef uint8_t byte;
#ifndef boolean
typedef uint8_t boolean;
#endif
#ifndef PROGMEM
#define PROGMEM
#endif
#ifndef F
#define F(s) (s)
#endif
#define pl_constrain(amt, low, high) ((amt) < (low) ? (low) : ((amt) > (high) ? (high) : (amt)))
PL_MAYBE_UNUSED static long pl_map(long x, long in_min, long in_max, long out_min, long out_max) {
    return (x - in_min) * (out_max - out_min) / (in_max - in_min) + out_min;
}
#endif
