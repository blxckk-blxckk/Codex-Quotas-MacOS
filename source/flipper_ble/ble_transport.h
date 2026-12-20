#pragma once

#include <furi.h>

typedef struct QuotaBle QuotaBle;

typedef enum {
    QuotaBleResetNone = 0,
    QuotaBleResetStream = 1,
    QuotaBleResetConnection = 2,
} QuotaBleReset;

QuotaBle* quota_ble_open(FuriThreadId thread, uint32_t rx_flag, uint32_t state_flag);
bool quota_ble_ready(const QuotaBle* ble);
bool quota_ble_connected(const QuotaBle* ble);
QuotaBleReset quota_ble_take_reset(QuotaBle* ble);
size_t quota_ble_read(QuotaBle* ble, uint8_t* buffer, size_t size);
bool quota_ble_write(QuotaBle* ble, const char* data, size_t size);
void quota_ble_close(QuotaBle* ble);
