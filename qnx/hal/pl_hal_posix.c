/* PocketLink HAL - POSIX/QNX backend (see pl_hal.h for the contract). */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "pl_hal.h"
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

struct pl_uart { int fd; };
struct pl_thread { pthread_t th; };
struct pl_mutex { pthread_mutex_t m; };

#ifdef PL_HAL_SIMULATION
const char *pl_hal_backend_name(void) { return "simulation"; }
int pl_hal_is_simulation(void) { return 1; }
#define SIM_PINS 64
static struct { int mode; int level; } sim_gpio[SIM_PINS];
static uint32_t sim_pwm[SIM_PINS];
int pl_hal_gpio_config(uint32_t pin, pl_gpio_mode_t mode) {
    if (pin >= SIM_PINS) return PL_ERR_INVALID;
    sim_gpio[pin].mode = (int)mode; if (mode == PL_GPIO_IN_PULLUP) sim_gpio[pin].level = 1;
    fprintf(stderr, "[SIMULATION] gpio %u configured mode=%d\n", pin, (int)mode); return PL_OK;
}
int pl_hal_gpio_write(uint32_t pin, int level) {
    if (pin >= SIM_PINS) return PL_ERR_INVALID;
    if (sim_gpio[pin].mode != PL_GPIO_OUT) return PL_ERR_INVALID;
    sim_gpio[pin].level = level ? 1 : 0;
    fprintf(stderr, "[SIMULATION] gpio %u <- %d (no physical pin was driven)\n", pin, level ? 1 : 0); return PL_OK;
}
int pl_hal_gpio_read(uint32_t pin, int *level) {
    if (pin >= SIM_PINS || !level) return PL_ERR_INVALID;
    *level = sim_gpio[pin].level; return PL_OK;
}
int pl_hal_adc_read(uint32_t ch, int *raw, int *bits) {
    if (ch >= SIM_PINS || !raw || !bits) return PL_ERR_INVALID;
    *raw = (int)((ch * 37u + (uint32_t)(pl_hal_time_ns() / 1000000ull)) % 4096u); *bits = 12; /* deterministic fake ramp */
    return PL_OK;
}
int pl_hal_pwm_set(uint32_t ch, uint32_t f, uint32_t d) {
    if (ch >= SIM_PINS || d > 1000) return PL_ERR_INVALID;
    sim_pwm[ch] = d; fprintf(stderr, "[SIMULATION] pwm %u %u Hz duty %u/1000\n", ch, f, d); return PL_OK;
}
#else
const char *pl_hal_backend_name(void) { return "posix"; }
int pl_hal_is_simulation(void) { return 0; }
int pl_hal_gpio_config(uint32_t pin, pl_gpio_mode_t mode) { (void)pin; (void)mode; return PL_ERR_UNSUPPORTED; }
int pl_hal_gpio_write(uint32_t pin, int level) { (void)pin; (void)level; return PL_ERR_UNSUPPORTED; }
int pl_hal_gpio_read(uint32_t pin, int *level) { (void)pin; (void)level; return PL_ERR_UNSUPPORTED; }
int pl_hal_adc_read(uint32_t ch, int *raw, int *bits) { (void)ch; (void)raw; (void)bits; return PL_ERR_UNSUPPORTED; }
int pl_hal_pwm_set(uint32_t ch, uint32_t f, uint32_t d) { (void)ch; (void)f; (void)d; return PL_ERR_UNSUPPORTED; }
#endif
int pl_hal_spi_transfer(uint32_t bus, const uint8_t *tx, uint8_t *rx, size_t n) { (void)bus; (void)tx; (void)rx; (void)n; return PL_ERR_UNSUPPORTED; }
int pl_hal_i2c_write(uint32_t bus, uint8_t a, const uint8_t *d, size_t n) { (void)bus; (void)a; (void)d; (void)n; return PL_ERR_UNSUPPORTED; }
int pl_hal_i2c_read(uint32_t bus, uint8_t a, uint8_t *d, size_t n) { (void)bus; (void)a; (void)d; (void)n; return PL_ERR_UNSUPPORTED; }

static speed_t baud_const(uint32_t b) {
    switch (b) { case 9600: return B9600; case 19200: return B19200; case 38400: return B38400;
                 case 57600: return B57600; case 115200: return B115200; default: return 0; }
}
int pl_hal_uart_open(const char *device, uint32_t baud, pl_uart_t **out) {
    if (!device || !out) return PL_ERR_INVALID;
    speed_t sp = baud_const(baud); if (!sp) return PL_ERR_INVALID;
    int fd = open(device, O_RDWR | O_NOCTTY);
    if (fd < 0) return -errno;
    struct termios t;
    if (tcgetattr(fd, &t) != 0) { int e = errno; close(fd); return -e; }
    cfmakeraw(&t); cfsetispeed(&t, sp); cfsetospeed(&t, sp); t.c_cflag |= (CLOCAL | CREAD);
    if (tcsetattr(fd, TCSANOW, &t) != 0) { int e = errno; close(fd); return -e; }
    pl_uart_t *u = (pl_uart_t *)malloc(sizeof *u); if (!u) { close(fd); return PL_ERR_IO; }
    u->fd = fd; *out = u; return PL_OK;
}
int pl_hal_uart_write(pl_uart_t *u, const uint8_t *buf, size_t n) {
    if (!u) return PL_ERR_INVALID;
    size_t done = 0;
    while (done < n) { ssize_t w = write(u->fd, buf + done, n - done); if (w < 0) { if (errno == EINTR) continue; return -errno; } done += (size_t)w; }
    return (int)done;
}
int pl_hal_uart_read(pl_uart_t *u, uint8_t *buf, size_t n, uint32_t timeout_ms) {
    if (!u) return PL_ERR_INVALID;
    fd_set fs; FD_ZERO(&fs); FD_SET(u->fd, &fs);
    struct timeval tv = { (time_t)(timeout_ms / 1000), (suseconds_t)((timeout_ms % 1000) * 1000) };
    int r = select(u->fd + 1, &fs, NULL, NULL, &tv);
    if (r < 0) return -errno;
    if (r == 0) return 0;
    ssize_t k = read(u->fd, buf, n); return k < 0 ? -errno : (int)k;
}
int pl_hal_uart_available(pl_uart_t *u) {
    int n = 0; if (!u) return 0;
#ifdef FIONREAD
    if (ioctl(u->fd, FIONREAD, &n) != 0) return 0;
#endif
    return n;
}
void pl_hal_uart_close(pl_uart_t *u) { if (u) { close(u->fd); free(u); } }

uint64_t pl_hal_time_ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (uint64_t)t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec; }
int pl_hal_sleep_ns(uint64_t ns) {
    struct timespec r = { (time_t)(ns / 1000000000ull), (long)(ns % 1000000000ull) }, rem;
    while (nanosleep(&r, &rem) == -1) { if (errno != EINTR) return -errno; r = rem; } return PL_OK;
}
int pl_hal_sleep_until_ns(uint64_t abs_ns) {
    struct timespec t = { (time_t)(abs_ns / 1000000000ull), (long)(abs_ns % 1000000000ull) };
    int rc; while ((rc = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &t, NULL)) == EINTR) {}
    return rc == 0 ? PL_OK : -rc;
}
int pl_hal_thread_create(pl_thread_t **t, void *(*fn)(void *), void *arg, int prio) {
    pl_thread_t *x = (pl_thread_t *)calloc(1, sizeof *x); if (!x) return PL_ERR_IO;
    pthread_attr_t a; pthread_attr_init(&a);
    if (prio > 0) { struct sched_param sp; sp.sched_priority = prio;
        pthread_attr_setinheritsched(&a, PTHREAD_EXPLICIT_SCHED); pthread_attr_setschedpolicy(&a, SCHED_FIFO); pthread_attr_setschedparam(&a, &sp); }
    int rc = pthread_create(&x->th, &a, fn, arg); pthread_attr_destroy(&a);
    if (rc != 0) { free(x); return -rc; } /* e.g. -EPERM when real-time priority is not permitted: reported, not hidden */
    *t = x; return PL_OK;
}
int pl_hal_thread_join(pl_thread_t *t, void **ret) { int rc = pthread_join(t->th, ret); free(t); return rc == 0 ? PL_OK : -rc; }
int pl_hal_mutex_create(pl_mutex_t **m) {
    pl_mutex_t *x = (pl_mutex_t *)malloc(sizeof *x); if (!x) return PL_ERR_IO;
    pthread_mutexattr_t a; pthread_mutexattr_init(&a);
#ifdef PTHREAD_PRIO_INHERIT
    pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_INHERIT);
#endif
    int rc = pthread_mutex_init(&x->m, &a); pthread_mutexattr_destroy(&a);
    if (rc) { free(x); return -rc; } *m = x; return PL_OK;
}
int pl_hal_mutex_lock(pl_mutex_t *m) { return -pthread_mutex_lock(&m->m); }
int pl_hal_mutex_unlock(pl_mutex_t *m) { return -pthread_mutex_unlock(&m->m); }
void pl_hal_mutex_destroy(pl_mutex_t *m) { if (m) { pthread_mutex_destroy(&m->m); free(m); } }
