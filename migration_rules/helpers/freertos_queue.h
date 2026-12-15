/* ---- FreeRTOS queues on mutex + condition variable (copy-by-value semantics preserved).
 * Timeouts use CLOCK_REALTIME with pthread_cond_timedwait; wall-clock jumps can affect them -> manual review. ---- */
struct pl_queue_s { pthread_mutex_t m; pthread_cond_t ne, nf; uint8_t *buf; size_t isz; UBaseType_t len, head, tail, count; };
typedef struct pl_queue_s *QueueHandle_t;
PL_MAYBE_UNUSED static QueueHandle_t pl_xQueueCreate(UBaseType_t len, UBaseType_t item_size) {
    struct pl_queue_s *q = (struct pl_queue_s *)calloc(1, sizeof *q);
    if (!q) return NULL;
    q->buf = (uint8_t *)malloc((size_t)len * item_size);
    if (!q->buf) { free(q); return NULL; }
    q->isz = item_size; q->len = len;
    pthread_mutex_init(&q->m, NULL); pthread_cond_init(&q->ne, NULL); pthread_cond_init(&q->nf, NULL);
    return q;
}
PL_MAYBE_UNUSED static BaseType_t pl_xQueueSend(QueueHandle_t q, const void *item, TickType_t ticks) {
    struct timespec dl; if (ticks != portMAX_DELAY) dl = pl_deadline_from_ticks(ticks);
    pthread_mutex_lock(&q->m);
    while (q->count == q->len) {
        if (ticks == 0) { pthread_mutex_unlock(&q->m); return errQUEUE_FULL; }
        int rc = (ticks == portMAX_DELAY) ? pthread_cond_wait(&q->nf, &q->m) : pthread_cond_timedwait(&q->nf, &q->m, &dl);
        if (rc == ETIMEDOUT) { pthread_mutex_unlock(&q->m); return errQUEUE_FULL; }
    }
    memcpy(q->buf + (size_t)q->tail * q->isz, item, q->isz);
    q->tail = (q->tail + 1) % q->len; q->count++;
    pthread_cond_signal(&q->ne); pthread_mutex_unlock(&q->m);
    return pdPASS;
}
PL_MAYBE_UNUSED static BaseType_t pl_xQueueReceive(QueueHandle_t q, void *item, TickType_t ticks) {
    struct timespec dl; if (ticks != portMAX_DELAY) dl = pl_deadline_from_ticks(ticks);
    pthread_mutex_lock(&q->m);
    while (q->count == 0) {
        if (ticks == 0) { pthread_mutex_unlock(&q->m); return pdFALSE; }
        int rc = (ticks == portMAX_DELAY) ? pthread_cond_wait(&q->ne, &q->m) : pthread_cond_timedwait(&q->ne, &q->m, &dl);
        if (rc == ETIMEDOUT) { pthread_mutex_unlock(&q->m); return pdFALSE; }
    }
    memcpy(item, q->buf + (size_t)q->head * q->isz, q->isz);
    q->head = (q->head + 1) % q->len; q->count--;
    pthread_cond_signal(&q->nf); pthread_mutex_unlock(&q->m);
    return pdPASS;
}
PL_MAYBE_UNUSED static UBaseType_t pl_uxQueueMessagesWaiting(QueueHandle_t q) {
    pthread_mutex_lock(&q->m); UBaseType_t c = q->count; pthread_mutex_unlock(&q->m); return c;
}
PL_MAYBE_UNUSED static void pl_vQueueDelete(QueueHandle_t q) { if (q) { free(q->buf); pthread_mutex_destroy(&q->m); free(q); } }
