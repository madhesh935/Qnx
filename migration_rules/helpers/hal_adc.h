/* ---- Arduino analogRead() via HAL ADC; result scaled to Arduino's 10-bit range ---- */
#include "pl_hal.h"
#ifndef A0
#define A0 0
#define A1 1
#define A2 2
#define A3 3
#define A4 4
#define A5 5
#define A6 6
#define A7 7
#endif
/* Returns -1 on HAL error. Resolution differences are scaled, not hidden: see bits reported by the HAL. */
PL_MAYBE_UNUSED static int pl_arduino_analogRead(uint8_t pin) {
    int raw = 0, bits = 0; int rc = pl_hal_adc_read(pin, &raw, &bits);
    if (rc != PL_OK) { pl_report_failure("analogRead", rc); return -1; }
    if (bits > 10) return raw >> (bits - 10);
    if (bits < 10) return raw << (10 - bits);
    return raw;
}
