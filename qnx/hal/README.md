# PocketLink HAL

`pl_hal.h` defines portable GPIO / UART / SPI / I2C / PWM / ADC / timer / thread / mutex interfaces.

| Backend | File | What is real | What is not |
|---|---|---|---|
| `posix` (default) | `pl_hal_posix.c` | timers, threads (SCHED_FIFO when permitted), mutexes (priority inheritance), UART via termios | GPIO/ADC/PWM/SPI/I2C return `PL_ERR_UNSUPPORTED` |
| `simulation` | `pl_hal_posix.c -DPL_HAL_SIMULATION` | same as above | GPIO/ADC/PWM are **in-memory simulations**, labelled `[SIMULATION]`; never physical hardware |

No physical QNX GPIO/PWM/SPI/I2C backend is shipped: those depend on the BSP's resource managers and must be
written and verified on the actual device (see `hardware_profiles/qnx_raspberry_pi5.json`, status *driver required*).
