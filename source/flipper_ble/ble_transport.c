#include "ble_transport.h"

#include <bt/bt_service/bt.h>
#include <furi_hal_bt.h>
#include <furi_hal_version.h>
#include <furi_ble/profile_interface.h>
#include <profiles/serial_profile.h>
#include <services/serial_service.h>
#include <storage/storage.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define RX_CAPACITY 512
#define BOND_DIRECTORY EXT_PATH("apps_data/codex_quotas_ble")

typedef struct {
    FuriHalBleProfileBase base;
    BleServiceSerial* serial;
} QuotaProfile;

struct QuotaBle {
    FuriThreadId thread;
    uint32_t rx_flag;
    uint32_t state_flag;
    atomic_bool connected;
    atomic_uint reset;
    FuriStreamBuffer* rx;
    Bt* bt;
    QuotaProfile* profile;
};

static const FuriHalBleProfileTemplate quota_profile;

static FuriHalBleProfileBase* start_profile(FuriHalBleProfileParams context) {
    UNUSED(context);
    QuotaProfile* profile = malloc(sizeof(QuotaProfile));
    profile->base.config = &quota_profile;
    profile->serial = ble_svc_serial_start();
    if(!profile->serial) {
        free(profile);
        return NULL;
    }
    return &profile->base;
}

static void stop_profile(FuriHalBleProfileBase* base) {
    QuotaProfile* profile = (QuotaProfile*)base;
    ble_svc_serial_stop(profile->serial);
    free(profile);
}

static void profile_gap(GapConfig* config, FuriHalBleProfileParams context) {
    UNUSED(context);
    ble_profile_serial->get_gap_config(config, NULL);
    // Keep this profile's address and bond separate from the system's serial profile.
    config->mac_address[0] ^= 0x42;
    snprintf(
        config->adv_name + 1, sizeof(config->adv_name) - 1, "CQ-%s", furi_hal_version_get_name_ptr());
    config->pairing_method = GapPairingPinCodeShow;
    config->bonding_mode = true;
}

static const FuriHalBleProfileTemplate quota_profile = {
    .start = start_profile,
    .stop = stop_profile,
    .get_gap_config = profile_gap,
};

static uint16_t serial_event(SerialServiceEvent event, void* context) {
    QuotaBle* ble = context;
    if(event.event == SerialServiceEventTypeDataReceived) {
        if(furi_stream_buffer_spaces_available(ble->rx) < event.data.size ||
           furi_stream_buffer_send(ble->rx, event.data.buffer, event.data.size, 0) != event.data.size) {
            atomic_fetch_or(&ble->reset, QuotaBleResetStream);
        }
        furi_thread_flags_set(ble->thread, ble->rx_flag);
    }
    return (uint16_t)furi_stream_buffer_spaces_available(ble->rx);
}

static void status_changed(BtStatus status, void* context) {
    QuotaBle* ble = context;
    atomic_store(&ble->connected, status == BtStatusConnected);
    if(status != BtStatusConnected) atomic_fetch_or(&ble->reset, QuotaBleResetConnection);
    furi_thread_flags_set(ble->thread, ble->state_flag);
}

QuotaBle* quota_ble_open(FuriThreadId thread, uint32_t rx_flag, uint32_t state_flag) {
    QuotaBle* ble = malloc(sizeof(QuotaBle));
    ble->thread = thread;
    ble->rx_flag = rx_flag;
    ble->state_flag = state_flag;
    atomic_init(&ble->connected, false);
    atomic_init(&ble->reset, QuotaBleResetNone);
    ble->rx = furi_stream_buffer_alloc(RX_CAPACITY, 1);
    ble->bt = furi_record_open(RECORD_BT);
    bt_disconnect(ble->bt);
    Storage* storage = furi_record_open(RECORD_STORAGE);
    storage_simply_mkdir(storage, BOND_DIRECTORY);
    furi_record_close(RECORD_STORAGE);
    bt_keys_storage_set_storage_path(ble->bt, BOND_DIRECTORY "/bluetooth.keys");
    bt_set_status_changed_callback(ble->bt, status_changed, ble);
    ble->profile = (QuotaProfile*)bt_profile_start(ble->bt, &quota_profile, NULL);
    if(ble->profile) {
        ble_svc_serial_set_callbacks(ble->profile->serial, RX_CAPACITY, serial_event, ble);
        furi_hal_bt_start_advertising();
    }
    return ble;
}

bool quota_ble_ready(const QuotaBle* ble) {
    return ble->profile != NULL;
}

bool quota_ble_connected(const QuotaBle* ble) {
    return atomic_load(&ble->connected);
}

QuotaBleReset quota_ble_take_reset(QuotaBle* ble) {
    const QuotaBleReset reset = atomic_exchange(&ble->reset, QuotaBleResetNone);
    if(reset == QuotaBleResetNone) return reset;
    uint8_t discarded[64];
    while(furi_stream_buffer_receive(ble->rx, discarded, sizeof(discarded), 0)) {}
    return reset;
}

size_t quota_ble_read(QuotaBle* ble, uint8_t* buffer, size_t size) {
    const size_t received = furi_stream_buffer_receive(ble->rx, buffer, size, 0);
    if(received && furi_stream_buffer_is_empty(ble->rx) && ble->profile) {
        ble_svc_serial_notify_buffer_is_empty(ble->profile->serial);
    }
    return received;
}

bool quota_ble_write(QuotaBle* ble, const char* data, size_t size) {
    return ble->profile && quota_ble_connected(ble) &&
           ble_svc_serial_update_tx(ble->profile->serial, (uint8_t*)data, size);
}

void quota_ble_close(QuotaBle* ble) {
    bt_set_status_changed_callback(ble->bt, NULL, NULL);
    bt_disconnect(ble->bt);
    bt_keys_storage_set_default_path(ble->bt);
    if(!bt_profile_restore_default(ble->bt)) FURI_LOG_E("Codex BLE", "BT profile restore failed");
    furi_record_close(RECORD_BT);
    furi_stream_buffer_free(ble->rx);
    free(ble);
}
