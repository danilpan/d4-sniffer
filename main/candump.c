#include "candump.h"

#include <inttypes.h>
#include <stdio.h>
#include "esp_timer.h"

void candump_print(const twai_message_t *msg) {
    int64_t us = esp_timer_get_time();
    int64_t sec = us / 1000000;
    int64_t usec = us % 1000000;
    int id_width = msg->extd ? 8 : 3;

    if (msg->rtr) {
        printf("(%lld.%06lld) can0 %0*" PRIX32 "#R%d\n",
               sec, usec, id_width, msg->identifier, msg->data_length_code);
        return;
    }

    char data_hex[17] = {0};
    int len = msg->data_length_code > 8 ? 8 : msg->data_length_code;
    for (int i = 0; i < len; i++) {
        snprintf(&data_hex[i * 2], 3, "%02X", msg->data[i]);
    }

    printf("(%lld.%06lld) can0 %0*" PRIX32 "#%s\n", sec, usec, id_width, msg->identifier, data_hex);
}
