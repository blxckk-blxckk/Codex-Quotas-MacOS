#pragma once

#include "../flipper/quota_protocol.h"

#define BLE_COMPLETION_ID_SIZE 13

QuotaMessage ble_protocol_feed(
    QuotaParser* parser,
    uint8_t byte,
    QuotaSnapshot* snapshot,
    char event_id[BLE_COMPLETION_ID_SIZE]);
