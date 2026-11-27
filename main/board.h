#pragma once

// Распиновка ESP32-C3 SuperMini, см. CLAUDE.md -> "Распиновка ESP32-C3 SuperMini"
#define BOARD_CAN_TX_GPIO      GPIO_NUM_4   // -> CTX трансивера
#define BOARD_CAN_RX_GPIO      GPIO_NUM_5   // <- CRX трансивера
#define BOARD_CAN_RS_GPIO      GPIO_NUM_6   // -> RS трансивера (ножка 8 SN65HVD230)
#define BOARD_VBAT_ADC_GPIO    GPIO_NUM_3   // <- делитель напряжения АКБ

// RS=1 -> standby (передатчик выключен, приёмник работает), RS=0 -> нормальный режим.
// Сниффер всегда в standby: вместе с TWAI_MODE_LISTEN_ONLY это гарантирует,
// что в шину не попадёт вообще ничего, даже на уровне физического уровня.
#define BOARD_CAN_RS_STANDBY   1
