#include "board.h"
#include "client.h"
#include "net.h"
#include "ui.h"
#include "esp_log.h"
#include "nvs_flash.h"

void app_main(void)
{
    // Preserve existing flash data on incompatible NVS layouts.
    esp_err_t err = nvs_flash_init();
    if (err != ESP_OK) ESP_LOGW("quota", "NVS unavailable: %s", esp_err_to_name(err));
    ESP_ERROR_CHECK(board_init());
    ESP_ERROR_CHECK(client_start() ? ESP_OK : ESP_ERR_NO_MEM);
    if (board_lock(0)) {
        ui_start();
        board_unlock();
    }
    if (!net_start()) ESP_LOGW("quota", "Wi-Fi unavailable, local demo remains available");
}
