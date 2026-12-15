/* ---- Arduino analogWrite() (PWM) via HAL ---- */
#include "pl_hal.h"
#ifndef PL_ARDUINO_PWM_HZ
#define PL_ARDUINO_PWM_HZ 490 /* Arduino Uno default for most pins */
#endif
PL_MAYBE_UNUSED static void pl_arduino_analogWrite(uint8_t pin, int value) {
    if (value < 0) value = 0; if (value > 255) value = 255;
    int rc = pl_hal_pwm_set(pin, PL_ARDUINO_PWM_HZ, (uint32_t)value * 1000u / 255u);
    if (rc != PL_OK) pl_report_failure("analogWrite", rc);
}
