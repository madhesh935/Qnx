/* ---- Arduino GPIO routed through the PocketLink HAL (explicit errors, never silent) ---- */
#include "pl_hal.h"
#ifndef INPUT
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define HIGH 1
#define LOW 0
#endif
PL_MAYBE_UNUSED static void pl_arduino_pinMode(uint8_t pin, uint8_t mode) {
    int rc = pl_hal_gpio_config(pin, mode == OUTPUT ? PL_GPIO_OUT : (mode == INPUT_PULLUP ? PL_GPIO_IN_PULLUP : PL_GPIO_IN));
    if (rc != PL_OK) pl_report_failure("pinMode", rc);
}
PL_MAYBE_UNUSED static void pl_arduino_digitalWrite(uint8_t pin, uint8_t val) {
    int rc = pl_hal_gpio_write(pin, val ? 1 : 0);
    if (rc != PL_OK) pl_report_failure("digitalWrite", rc);
}
/* Returns -1 on HAL error (Arduino has no error channel; the error is also reported to stderr). */
PL_MAYBE_UNUSED static int pl_arduino_digitalRead(uint8_t pin) {
    int v = 0; int rc = pl_hal_gpio_read(pin, &v);
    if (rc != PL_OK) { pl_report_failure("digitalRead", rc); return -1; }
    return v;
}
