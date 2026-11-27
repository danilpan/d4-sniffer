#include "can_driver.h"
#include "board.h"

#include <stdio.h>
#include "driver/gpio.h"
#include "freertos/task.h"

// Окно наблюдения на одну пробуемую скорость и минимум кадров без ошибок,
// чтобы считать скорость найденной. При неверной скорости TWAI_ALERT_BUS_ERROR
// прилетает почти сразу (битовые/стаффинг/CRC ошибки на каждом кадре), так что
// ложное срабатывание практически исключено.
#define PROBE_WINDOW_MS   400
#define PROBE_MIN_FRAMES  3
#define PROBE_POLL_MS     20

static const can_baud_t kProbeOrder[CAN_BAUD_COUNT] = {
    CAN_BAUD_500K, CAN_BAUD_250K, CAN_BAUD_125K, CAN_BAUD_1M,
};

const char *can_baud_name(can_baud_t baud) {
    switch (baud) {
        case CAN_BAUD_500K: return "500k";
        case CAN_BAUD_250K: return "250k";
        case CAN_BAUD_125K: return "125k";
        case CAN_BAUD_1M:   return "1M";
        default:            return "?";
    }
}

static twai_timing_config_t timing_for(can_baud_t baud) {
    switch (baud) {
        case CAN_BAUD_500K: return (twai_timing_config_t)TWAI_TIMING_CONFIG_500KBITS();
        case CAN_BAUD_250K: return (twai_timing_config_t)TWAI_TIMING_CONFIG_250KBITS();
        case CAN_BAUD_125K: return (twai_timing_config_t)TWAI_TIMING_CONFIG_125KBITS();
        case CAN_BAUD_1M:   return (twai_timing_config_t)TWAI_TIMING_CONFIG_1MBITS();
        default:            return (twai_timing_config_t)TWAI_TIMING_CONFIG_500KBITS();
    }
}

void can_driver_rs_init(void) {
    gpio_config_t cfg = {
        .pin_bit_mask = 1ULL << BOARD_CAN_RS_GPIO,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&cfg);
    gpio_set_level(BOARD_CAN_RS_GPIO, BOARD_CAN_RS_STANDBY);
}

// Пробует одну скорость: ставит драйвер, слушает окно PROBE_WINDOW_MS.
// Принимает скорость, если набралось >= PROBE_MIN_FRAMES кадров и не было
// ни одной шинной ошибки. Если скорость не подошла - сама снимает драйвер.
static bool probe_one(can_baud_t baud) {
    twai_general_config_t g_config =
        TWAI_GENERAL_CONFIG_DEFAULT(BOARD_CAN_TX_GPIO, BOARD_CAN_RX_GPIO, TWAI_MODE_LISTEN_ONLY);
    twai_timing_config_t t_config = timing_for(baud);
    twai_filter_config_t f_config = TWAI_FILTER_CONFIG_ACCEPT_ALL();

    if (twai_driver_install(&g_config, &t_config, &f_config) != ESP_OK) {
        return false;
    }
    if (twai_start() != ESP_OK) {
        twai_driver_uninstall();
        return false;
    }

    uint32_t prev_alerts;
    twai_reconfigure_alerts(TWAI_ALERT_BUS_ERROR | TWAI_ALERT_BUS_OFF, &prev_alerts);

    int frames_ok = 0;
    bool error_seen = false;
    TickType_t deadline = xTaskGetTickCount() + pdMS_TO_TICKS(PROBE_WINDOW_MS);

    while (xTaskGetTickCount() < deadline) {
        twai_message_t msg;
        if (twai_receive(&msg, pdMS_TO_TICKS(PROBE_POLL_MS)) == ESP_OK) {
            frames_ok++;
        }

        uint32_t alerts = 0;
        if (twai_read_alerts(&alerts, 0) == ESP_OK &&
            (alerts & (TWAI_ALERT_BUS_ERROR | TWAI_ALERT_BUS_OFF))) {
            error_seen = true;
            break;
        }

        if (frames_ok >= PROBE_MIN_FRAMES) {
            break;
        }
    }

    bool accepted = !error_seen && frames_ok >= PROBE_MIN_FRAMES;
    if (!accepted) {
        twai_stop();
        twai_driver_uninstall();
    }
    return accepted;
}

can_baud_t can_driver_autodetect(void) {
    for (;;) {
        for (size_t i = 0; i < CAN_BAUD_COUNT; i++) {
            can_baud_t baud = kProbeOrder[i];
            printf("# autobaud: probing %s\n", can_baud_name(baud));
            if (probe_one(baud)) {
                printf("# autobaud: locked %s\n", can_baud_name(baud));
                return baud;
            }
        }
        printf("# autobaud: no valid bus speed found, retrying\n");
    }
}

bool can_driver_receive(twai_message_t *msg, TickType_t timeout) {
    return twai_receive(msg, timeout) == ESP_OK;
}

bool can_driver_is_bus_off(void) {
    twai_status_info_t info;
    if (twai_get_status_info(&info) != ESP_OK) {
        return false;
    }
    return info.state == TWAI_STATE_BUS_OFF;
}

void can_driver_stop_and_uninstall(void) {
    twai_stop();
    twai_driver_uninstall();
}
