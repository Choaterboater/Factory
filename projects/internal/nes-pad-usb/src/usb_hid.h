/* USB HID gamepad on the S3's native USB port (TinyUSB, the DevKitC-1 port marked USB). */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"
#include "nes_pad.h"

/* Installs TinyUSB with the gamepad's device, configuration and string descriptors. */
esp_err_t usb_hid_init(void);

/* Records the latest report, which the host gets back on a GET_REPORT request. */
void usb_hid_set_current(const uint8_t report[NES_HID_REPORT_LEN]);

/* Sends a report on the interrupt IN endpoint. Returns true only when the stack accepted it. */
bool usb_hid_send(const uint8_t report[NES_HID_REPORT_LEN]);

/* True once after each time the host configured (mounted) the device; the caller then resets its pipeline. */
bool usb_hid_take_mounted(void);
