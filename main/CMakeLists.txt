idf_component_register(
    SRCS "main.c" "can_driver.c" "candump.c" "can_stats.c" "battery_adc.c"
    INCLUDE_DIRS "."
    REQUIRES driver esp_driver_gpio esp_adc esp_timer
)
