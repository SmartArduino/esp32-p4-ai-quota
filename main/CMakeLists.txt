idf_component_register(
    SRCS "main.c" "board.c" "net.c" "wifi_ui.c" "ui.c" "font_cn.c" "font_small.c"
         "quota.c" "client.c"
    INCLUDE_DIRS "."
    PRIV_REQUIRES esp_board_manager gen_bmgr_codes gc4023 p4_wireless
                  esp_wifi esp_netif esp_event nvs_flash esp_timer json
                  esp_http_client esp-tls mbedtls esp_rom esp_hw_support lwip)
