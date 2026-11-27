#pragma once

#include "driver/twai.h"

// Печатает кадр на stdout в формате candump: "(sec.usec) can0 ID#DATA",
// совместимом с импортом в SavvyCAN. Служебные строки программы начинаются
// с '#', поэтому candump-кадры (начинаются с '(') легко отделить grep'ом.
void candump_print(const twai_message_t *msg);
