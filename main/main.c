// Прошивка сниффера D4 CAN (этап 0). См. CLAUDE.md в корне репозитория.
//
// ESP32-C3 + SN65HVD230, TWAI в LISTEN_ONLY + трансивер в standby (RS=1):
// в шину не передаётся вообще ничего, даже ACK. Автоподбор скорости шины
// 500k -> 250k -> 125k -> 1M. Кадры печатаются в формате candump для
// SavvyCAN, служебные строки начинаются с '#'.

#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "board.h"
#include "can_driver.h"
#include "candump.h"
#include "can_stats.h"
#include "battery_adc.h"

#define STATS_PERIOD_MS 5000

void app_main(void) {
    printf("# D4 CAN sniffer v0.1 starting...\n");

    can_driver_rs_init();
    battery_adc_init();

    for (;;) {
        can_baud_t baud = can_driver_autodetect();
        printf("# D4 CAN sniffer ready, bus speed %s\n", can_baud_name(baud));

        TickType_t next_report = xTaskGetTickCount() + pdMS_TO_TICKS(STATS_PERIOD_MS);
        bool bus_off = false;

        while (!bus_off) {
            twai_message_t msg;
            if (can_driver_receive(&msg, pdMS_TO_TICKS(100))) {
                candump_print(&msg);
                can_stats_record(&msg);
            }

            if (can_driver_is_bus_off()) {
                printf("# bus-off detected, re-running autobaud\n");
                bus_off = true;
                break;
            }

            TickType_t now = xTaskGetTickCount();
            if (now >= next_report) {
                printf("# vbat=%.2fV\n", battery_adc_read_voltage());
                can_stats_report(STATS_PERIOD_MS);
                next_report = now + pdMS_TO_TICKS(STATS_PERIOD_MS);
            }
        }

        can_driver_stop_and_uninstall();
    }
}
