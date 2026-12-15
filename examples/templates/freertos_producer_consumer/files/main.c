/* Example FreeRTOS application: producer/consumer with a periodic task.
 * Use Migration Studio (FreeRTOS -> QNX/POSIX) to port it. */
#include "FreeRTOS.h"
#include "task.h"
#include "queue.h"
#include "semphr.h"
#include <stdio.h>

#define configTICK_RATE_HZ ((TickType_t)1000)

static QueueHandle_t q;
static SemaphoreHandle_t done;

static void producer(void *arg) {
    (void)arg;
    TickType_t last = xTaskGetTickCount();
    for (int i = 0; i < 5; i++) {
        xQueueSend(q, &i, portMAX_DELAY);
        vTaskDelayUntil(&last, pdMS_TO_TICKS(20));
    }
    vTaskDelete(NULL);
}

static void consumer(void *arg) {
    (void)arg;
    int v, n = 0;
    while (n < 5) {
        if (xQueueReceive(q, &v, pdMS_TO_TICKS(500)) == pdTRUE) { printf("consumer got %d\n", v); n++; }
        else { printf("consumer timeout\n"); break; }
    }
    xSemaphoreGive(done);
    vTaskDelete(NULL);
}

int main(void) {
    q = xQueueCreate(4, sizeof(int));
    done = xSemaphoreCreateBinary();
    xTaskCreate(consumer, "cons", 256, NULL, 2, NULL);
    xTaskCreate(producer, "prod", 256, NULL, 1, NULL);
    if (xSemaphoreTake(done, pdMS_TO_TICKS(2000)) == pdTRUE) printf("all items consumed\n");
    else printf("timeout waiting for consumer\n");
    return 0;
}
