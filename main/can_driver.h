#pragma once

#include <stdbool.h>
#include "driver/twai.h"
#include "freertos/FreeRTOS.h"

// Поддерживаемые скорости шины, перебираются в этом порядке.
typedef enum {
    CAN_BAUD_500K = 0,
    CAN_BAUD_250K,
    CAN_BAUD_125K,
    CAN_BAUD_1M,
    CAN_BAUD_COUNT,
} can_baud_t;

const char *can_baud_name(can_baud_t baud);

// Настраивает RS трансивера на GPIO6 как выход и сразу переводит его в
// standby (см. board.h). Вызывать один раз при старте, до всего остального.
void can_driver_rs_init(void);

// Перебирает 500k/250k/125k/1M, пока не найдёт рабочую скорость шины.
// Крутится бесконечно, если шина молчит или скорость не определяется.
// По возвращении драйвер TWAI уже установлен и запущен в LISTEN_ONLY.
can_baud_t can_driver_autodetect(void);

// Принять один кадр, блокируясь не дольше timeout. true, если кадр получен.
bool can_driver_receive(twai_message_t *msg, TickType_t timeout);

// true, если контроллер ушёл в BUS_OFF (шина пропала/сильные помехи).
bool can_driver_is_bus_off(void);

// Останавливает и удаляет текущий драйвер TWAI (перед повторным autodetect).
void can_driver_stop_and_uninstall(void);
