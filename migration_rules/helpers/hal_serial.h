/* ---- Arduino Serial object (C++ only) backed by the HAL UART ---- */
#ifdef __cplusplus
#include "pl_hal.h"
#ifndef PL_SERIAL_DEVICE
#define PL_SERIAL_DEVICE "/dev/ser1" /* override with -DPL_SERIAL_DEVICE=... for your target */
#endif
struct PlSerial_ {
    pl_uart_t *u = nullptr;
    void begin(unsigned long baud) {
        int rc = pl_hal_uart_open(PL_SERIAL_DEVICE, (uint32_t)baud, &u);
        if (rc != PL_OK) { u = nullptr; pl_report_failure("Serial.begin(" PL_SERIAL_DEVICE ")", rc); }
    }
    size_t write(const uint8_t *b, size_t n) {
        if (!u) { pl_report_failure("Serial.write (Serial.begin not successful)", EBADF); return 0; }
        int w = pl_hal_uart_write(u, b, n); return w < 0 ? 0 : (size_t)w;
    }
    size_t write(uint8_t c) { return write(&c, 1); }
    size_t print(const char *s) { return write((const uint8_t *)s, strlen(s)); }
    size_t print(char c) { return write((uint8_t)c); }
    size_t print(long v) { char b[32]; int n = snprintf(b, sizeof b, "%ld", v); return write((const uint8_t *)b, (size_t)n); }
    size_t print(int v) { return print((long)v); }
    size_t print(unsigned long v) { char b[32]; int n = snprintf(b, sizeof b, "%lu", v); return write((const uint8_t *)b, (size_t)n); }
    size_t print(unsigned v) { return print((unsigned long)v); }
    size_t print(double v) { char b[48]; int n = snprintf(b, sizeof b, "%.2f", v); return write((const uint8_t *)b, (size_t)n); }
    template <typename T> size_t println(T v) { size_t n = print(v); return n + write((const uint8_t *)"\r\n", 2); }
    size_t println() { return write((const uint8_t *)"\r\n", 2); }
    int available() { return u ? pl_hal_uart_available(u) : 0; }
    int read() { uint8_t c; if (!u) return -1; return pl_hal_uart_read(u, &c, 1, 0) == 1 ? c : -1; }
};
static PlSerial_ Serial;
#endif
