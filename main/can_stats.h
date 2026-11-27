#pragma once

#include "driver/twai.h"

// Учитывает принятый кадр в статистике по ID.
void can_stats_record(const twai_message_t *msg);

// Печатает служебные строки ('#...') со сводкой за прошедшие elapsed_ms
// и сбрасывает счётчики "с последнего отчёта". Вызывать раз в ~5с.
void can_stats_report(uint32_t elapsed_ms);
