#include "usb_hid.h"

#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

#include "class/hid/hid_device.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "freertos/FreeRTOS.h"
#include "tinyusb.h"
#include "tinyusb_default_config.h"

static const char *TAG = "usb_hid";

#define HID_EP_IN 0x81
#define HID_EP_SIZE 8 /* the report is 3 bytes */
#define CONFIG_TOTAL_LEN (TUD_CONFIG_DESC_LEN + TUD_HID_DESC_LEN)

enum { STR_LANG, STR_MANUFACTURER, STR_PRODUCT, STR_SERIAL, STR_HID, STR_COUNT };

static char s_serial[13]; /* the chip's base MAC as 12 hex digits, filled in usb_hid_init */

static const char *s_strings[STR_COUNT] = {
    [STR_LANG] = (const char[]){0x09, 0x04}, /* English (0x0409) */
    [STR_MANUFACTURER] = "Factory",
    [STR_PRODUCT] = "NES Pad USB",
    [STR_SERIAL] = s_serial,
    [STR_HID] = "NES Pad USB gamepad",
};

/* One configuration, one HID interface, interrupt IN endpoint polled every NES_HID_POLL_MS (1 ms = 1 kHz). */
static const uint8_t s_config_desc[] = {
    TUD_CONFIG_DESCRIPTOR(1, 1, 0, CONFIG_TOTAL_LEN, 0, 100),
    TUD_HID_DESCRIPTOR(0, STR_HID, HID_ITF_PROTOCOL_NONE, NES_HID_REPORT_DESC_LEN, HID_EP_IN,
                       HID_EP_SIZE, NES_HID_POLL_MS),
};

static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static uint8_t s_current[NES_HID_REPORT_LEN];
static atomic_bool s_mounted_flag;

/* Runs in the TinyUSB task. TINYUSB_EVENT_ATTACHED comes from esp_tinyusb's own tud_mount_cb (it defines that
 * callback, so the app cannot); the pad task does the actual reset so the pipeline is only touched by it. */
static void usb_event(tinyusb_event_t *event, void *arg)
{
    (void)arg;
    if (event->id == TINYUSB_EVENT_ATTACHED) {
        atomic_store(&s_mounted_flag, true);
        ESP_LOGI(TAG, "mounted by the host");
    } else if (event->id == TINYUSB_EVENT_DETACHED) {
        ESP_LOGI(TAG, "unmounted");
    }
}

uint8_t const *tud_hid_descriptor_report_cb(uint8_t instance)
{
    (void)instance;
    return nes_hid_report_descriptor;
}

uint16_t tud_hid_get_report_cb(uint8_t instance, uint8_t report_id, hid_report_type_t report_type,
                               uint8_t *buffer, uint16_t reqlen)
{
    (void)instance;
    (void)report_id;
    if (report_type != HID_REPORT_TYPE_INPUT || reqlen < NES_HID_REPORT_LEN) return 0;
    taskENTER_CRITICAL(&s_lock);
    memcpy(buffer, s_current, NES_HID_REPORT_LEN);
    taskEXIT_CRITICAL(&s_lock);
    return NES_HID_REPORT_LEN;
}

void tud_hid_set_report_cb(uint8_t instance, uint8_t report_id, hid_report_type_t report_type,
                           uint8_t const *buffer, uint16_t bufsize)
{
    /* The gamepad has no output or feature reports. */
    (void)instance;
    (void)report_id;
    (void)report_type;
    (void)buffer;
    (void)bufsize;
}

esp_err_t usb_hid_init(void)
{
    uint8_t mac[6];
    esp_err_t err = esp_efuse_mac_get_default(mac);
    if (err != ESP_OK) return err;
    snprintf(s_serial, sizeof s_serial, "%02X%02X%02X%02X%02X%02X", mac[0], mac[1], mac[2], mac[3], mac[4],
             mac[5]);

    tinyusb_config_t cfg = TINYUSB_DEFAULT_CONFIG(usb_event);
    cfg.descriptor.device = NULL; /* component default: Espressif VID, TinyUSB default PID, strings 1..3 */
    cfg.descriptor.full_speed_config = s_config_desc;
    cfg.descriptor.string = s_strings;
    cfg.descriptor.string_count = STR_COUNT;
#if (TUD_OPT_HIGH_SPEED)
    cfg.descriptor.high_speed_config = s_config_desc;
#endif
    return tinyusb_driver_install(&cfg);
}

void usb_hid_set_current(const uint8_t report[NES_HID_REPORT_LEN])
{
    taskENTER_CRITICAL(&s_lock);
    memcpy(s_current, report, NES_HID_REPORT_LEN);
    taskEXIT_CRITICAL(&s_lock);
}

bool usb_hid_send(const uint8_t report[NES_HID_REPORT_LEN])
{
    if (!tud_mounted() || !tud_hid_ready()) return false;
    return tud_hid_report(0, report, NES_HID_REPORT_LEN);
}

bool usb_hid_take_mounted(void)
{
    return atomic_exchange(&s_mounted_flag, false);
}
