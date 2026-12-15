/* PocketLink Hardware Abstraction Layer.
 *
 * Portable interfaces for GPIO, UART, SPI, I2C, PWM, ADC, timers, threading and synchronisation.
 * Every operation returns PL_OK (0) or a NEGATIVE PL_ERR_* code. Unsupported operations return
 * PL_ERR_UNSUPPORTED explicitly - they are never faked.
 *
 * Backends (select exactly one at build time):
 *   pl_hal_posix.c                 : real timers, threads, mutexes, UART (termios). No MCU peripherals.
 *   pl_hal_posix.c -DPL_HAL_SIMULATION : adds an IN-MEMORY SIMULATION of GPIO/ADC/PWM.
 *                                     Output is labelled "simulation"; it is NOT physical hardware execution.
 * A physical GPIO/SPI/I2C/PWM/ADC backend for a given QNX BSP must be written and verified on the device.
 */
#ifndef PL_HAL_H
#define PL_HAL_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif

#define PL_OK 0
#define PL_ERR_UNSUPPORTED (-95) /* ENOTSUP-like */
#define PL_ERR_INVALID (-22)
#define PL_ERR_IO (-5)
#define PL_ERR_TIMEOUT (-110)

typedef enum { PL_GPIO_IN = 0, PL_GPIO_OUT = 1, PL_GPIO_IN_PULLUP = 2 } pl_gpio_mode_t;

const char *pl_hal_backend_name(void);   /* "posix" or "simulation" */
int pl_hal_is_simulation(void);          /* 1 when peripherals are simulated in memory */

/* GPIO */
int pl_hal_gpio_config(uint32_t pin, pl_gpio_mode_t mode);
int pl_hal_gpio_write(uint32_t pin, int level);
int pl_hal_gpio_read(uint32_t pin, int *level);
/* ADC: raw value and resolution in bits */
int pl_hal_adc_read(uint32_t channel, int *raw, int *bits);
/* PWM: frequency in Hz, duty in permille (0..1000) */
int pl_hal_pwm_set(uint32_t channel, uint32_t freq_hz, uint32_t duty_permille);
/* SPI / I2C */
int pl_hal_spi_transfer(uint32_t bus, const uint8_t *tx, uint8_t *rx, size_t n);
int pl_hal_i2c_write(uint32_t bus, uint8_t addr, const uint8_t *data, size_t n);
int pl_hal_i2c_read(uint32_t bus, uint8_t addr, uint8_t *data, size_t n);

/* UART (backed by termios on POSIX/QNX serial device nodes) */
typedef struct pl_uart pl_uart_t;
int pl_hal_uart_open(const char *device, uint32_t baud, pl_uart_t **out);
int pl_hal_uart_write(pl_uart_t *u, const uint8_t *buf, size_t n);              /* bytes written or <0 */
int pl_hal_uart_read(pl_uart_t *u, uint8_t *buf, size_t n, uint32_t timeout_ms); /* bytes read or <0 */
int pl_hal_uart_available(pl_uart_t *u);
void pl_hal_uart_close(pl_uart_t *u);

/* Timers */
uint64_t pl_hal_time_ns(void);             /* CLOCK_MONOTONIC */
int pl_hal_sleep_ns(uint64_t ns);          /* relative sleep, EINTR-safe */
int pl_hal_sleep_until_ns(uint64_t abs_ns);/* absolute CLOCK_MONOTONIC sleep */

/* Threading and synchronisation */
typedef struct pl_thread pl_thread_t;
typedef struct pl_mutex pl_mutex_t;
int pl_hal_thread_create(pl_thread_t **t, void *(*fn)(void *), void *arg, int priority /* <=0: default policy */);
int pl_hal_thread_join(pl_thread_t *t, void **ret);
int pl_hal_mutex_create(pl_mutex_t **m);
int pl_hal_mutex_lock(pl_mutex_t *m);
int pl_hal_mutex_unlock(pl_mutex_t *m);
void pl_hal_mutex_destroy(pl_mutex_t *m);

#ifdef __cplusplus
}
#endif
#endif
