#include "quota_protocol.h"

#ifdef CODEX_QUOTAS_BLE
#include "../flipper_ble/ble_protocol.h"
#include "../flipper_ble/ble_transport.h"
#endif

#include <cli/cli_vcp.h>
#include <furi.h>
#include <furi_hal_usb.h>
#include <furi_hal_usb_cdc.h>
#include <gui/gui.h>
#include <gui/view_port.h>
#include <notification/notification_messages.h>
#include <stdio.h>
#include <string.h>

#include "done_animation.h"
#include "failed_animation.h"
#include "stopped_animation.h"

#define USB_DATA_PORT 1
#define STALE_SECONDS 45
#define TASK_STALE_SECONDS 15

static const NotificationSequence task_finished_vibration = {
    &message_vibro_on,
    &message_delay_100,
    &message_vibro_off,
    NULL,
};
static const NotificationSequence drain_notifications = {NULL};

enum {
    DisplayRemaining,
    DisplayUsed,
    DisplayTasks,
    DisplayCount,
};

enum {
    QuotaEventExit = 1U << 0,
    QuotaEventToggle = 1U << 1,
    QuotaEventUsbRx = 1U << 2,
    QuotaEventUsbDown = 1U << 3,
    QuotaEventUsbUp = 1U << 4,
    QuotaEventLanguage = 1U << 5,
    QuotaEventNextView = 1U << 6,
    QuotaEventPreviousView = 1U << 7,
#ifdef CODEX_QUOTAS_BLE
    QuotaEventBleRx = 1U << 8,
    QuotaEventBleState = 1U << 9,
#endif
};

typedef struct {
    QuotaWindow windows[2];
    QuotaTask tasks[QUOTA_TASK_COUNT];
    uint32_t age_seconds;
    uint32_t tasks_age_seconds;
    uint32_t animation_age_ms;
    uint8_t task_count;
    uint8_t task_extra;
    uint8_t display_mode;
    char completion_status;
    bool details;
    bool french;
    bool usb_enabled;
    bool linked;
    bool has_data;
    bool demo;
    bool source_error;
    bool tasks_available;
    bool completion_active;
#ifdef CODEX_QUOTAS_BLE
    bool select_transport;
    bool bluetooth;
    bool ble_ready;
    bool ble_radio_connected;
#endif
} QuotaScreen;

typedef struct {
    FuriThreadId thread;
    FuriMutex* screen_mutex;
    QuotaScreen screen;
} QuotaApp;

static const char* localized(bool french, const char* english, const char* francais) {
    return french ? francais : english;
}

static void format_reset(char* buffer, size_t size, QuotaWindow window, const QuotaScreen* screen) {
    const int32_t reset = window.reset_seconds;
    const uint32_t age = screen->age_seconds;
    if(reset < 0) {
        snprintf(buffer, size, "--");
    } else if(age >= (uint32_t)reset) {
        snprintf(buffer, size, "%s", localized(screen->french, "Checking", "A verifier"));
    } else {
        const unsigned minutes = ((unsigned)reset - age + 59) / 60;
        if(minutes >= 1440) {
            snprintf(
                buffer, size, "%u%c %uh", minutes / 1440, screen->french ? 'j' : 'd',
                (minutes / 60) % 24);
        } else if(minutes >= 60) {
            snprintf(buffer, size, "%uh %02u", minutes / 60, minutes % 60);
        } else {
            snprintf(buffer, size, "%u min", minutes);
        }
    }
}

static void draw_quota(
    Canvas* canvas,
    const char* label,
    QuotaWindow window,
    const QuotaScreen* screen,
    uint8_t y) {
    char value[16];
    canvas_draw_str(canvas, 4, y, label);
    const int percent = screen->display_mode == DisplayUsed ? window.used_percent :
                                                               quota_remaining_percent(window.used_percent);

    if(screen->details) {
        format_reset(value, sizeof(value), window, screen);
    } else if(percent < 0) {
        snprintf(value, sizeof(value), "--");
    } else {
        snprintf(value, sizeof(value), "%d%%", percent);
    }
    canvas_draw_str_aligned(canvas, 124, y, AlignRight, AlignBottom, value);

    if(screen->details) {
        canvas_draw_line(canvas, 4, y + 3, 123, y + 3);
    } else {
        const int bar_percent = CLAMP(percent, 100, 0);
        const unsigned fill = (116U * (unsigned)bar_percent + 50) / 100;
        canvas_draw_frame(canvas, 4, y + 1, 120, 7);
        if(fill > 0) canvas_draw_box(canvas, 6, y + 3, fill, 3);
    }
}

static const char* link_status(const QuotaScreen* screen) {
    const bool french = screen->french;
    const char* last_reading = localized(french, "Last reading", "Derniere lecture");
#ifdef CODEX_QUOTAS_BLE
    if(screen->bluetooth) {
        if(!screen->ble_ready) return "Bluetooth unavailable";
        if(!screen->linked) {
            if(screen->ble_radio_connected) return "BLE connecting";
            return screen->has_data ? "BLE offline" : "Waiting for Mac";
        }
        if(!screen->has_data) return screen->source_error ? "BLE no quotas" : "BLE connected";
        if(screen->source_error || screen->age_seconds > STALE_SECONDS) {
            return "BLE stale";
        }
        return "BLE live";
    }
#endif
    if(!screen->usb_enabled) return localized(french, "Waiting for USB", "Attente USB");
    if(screen->has_data && screen->demo) {
        if(screen->linked && screen->age_seconds <= STALE_SECONDS) {
            return localized(french, "Demo mode", "Mode demo");
        }
        return localized(french, "Demo offline", "Demo hors ligne");
    }
    if(!screen->linked) {
        return screen->has_data ? localized(french, "Offline", "Hors ligne") :
                                  localized(french, "Connect to Mac", "Branche le Mac");
    }
    if(screen->source_error) {
        return screen->has_data ? last_reading :
                                  localized(french, "Quotas unavailable", "Quotas absents");
    }
    if(!screen->has_data) return localized(french, "Waiting for relay", "Attente du relais");
    if(screen->age_seconds > STALE_SECONDS) return last_reading;
    return localized(french, "Live", "En direct");
}

static void format_elapsed(char* buffer, size_t size, QuotaTask task, const QuotaScreen* screen) {
    if(task.elapsed_seconds < 0) {
        snprintf(buffer, size, "%s", localized(screen->french, "time ?", "temps ?"));
        return;
    }
    const uint32_t seconds = (uint32_t)task.elapsed_seconds + screen->tasks_age_seconds;
    if(seconds >= 3600) {
        snprintf(
            buffer, size, "%uh %02um", (unsigned int)(seconds / 3600),
            (unsigned int)((seconds / 60) % 60));
    } else {
        snprintf(
            buffer, size, "%um %02us", (unsigned int)(seconds / 60),
            (unsigned int)(seconds % 60));
    }
}

static void copy_visible_text(char* output, size_t size, const char* input) {
    if(size == 0) return;
    size_t length = strlen(input);
    if(length >= size) length = size - 1;
    memcpy(output, input, length);
    output[length] = '\0';
    if(strlen(input) > length && length > 3) {
        output[length - 1] = '.';
        output[length - 2] = '.';
        output[length - 3] = '.';
    }
}

static void draw_completion(Canvas* canvas, const QuotaScreen* screen) {
    if(screen->completion_status == 'F') {
        draw_failed_animation(canvas, screen->animation_age_ms);
        return;
    }
    if(screen->completion_status == 'D') {
        draw_done_animation(canvas, screen->animation_age_ms);
        return;
    }
    draw_stopped_animation(canvas, screen->animation_age_ms);
}

static void draw_tasks(Canvas* canvas, const QuotaScreen* screen) {
    const bool tasks_fresh = screen->tasks_available && screen->tasks_age_seconds <= TASK_STALE_SECONDS;
    canvas_clear(canvas);
    canvas_draw_box(canvas, 0, 0, 128, 13);
    canvas_set_color(canvas, ColorWhite);
    canvas_set_font(canvas, FontPrimary);
    canvas_draw_str(canvas, 4, 10, localized(screen->french, "Codex tasks", "Taches Codex"));
    if(tasks_fresh && screen->task_extra > 0) {
        char more[8];
        snprintf(more, sizeof(more), "+%u", screen->task_extra);
        canvas_draw_str_aligned(canvas, 124, 10, AlignRight, AlignBottom, more);
    }
    canvas_set_color(canvas, ColorBlack);

    canvas_set_font(canvas, FontSecondary);
    canvas_draw_str(canvas, 4, 22, localized(screen->french, "5 h used", "Utilise 5 h"));
    char percent[12];
    if(screen->windows[0].used_percent < 0) {
        snprintf(percent, sizeof(percent), "--");
    } else {
        snprintf(percent, sizeof(percent), "%d%%", screen->windows[0].used_percent);
    }
    canvas_draw_str_aligned(canvas, 124, 22, AlignRight, AlignBottom, percent);
    const int used = screen->windows[0].used_percent;
    if(used >= 0) {
        const unsigned fill = (116U * (unsigned)CLAMP(used, 100, 0) + 50) / 100;
        canvas_draw_frame(canvas, 4, 24, 120, 7);
        if(fill > 0) canvas_draw_box(canvas, 6, 26, fill, 3);
    }

    if(!tasks_fresh) {
        canvas_draw_str_aligned(
            canvas, 64, 46, AlignCenter, AlignBottom,
            localized(screen->french, "Task status unavailable", "Taches indisponibles"));
    } else if(screen->task_count == 0) {
        canvas_draw_str_aligned(
            canvas, 64, 46, AlignCenter, AlignBottom,
            localized(screen->french, "No active Codex tasks", "Aucune tache Codex"));
    } else if(screen->task_count == 1) {
        char title[QUOTA_TASK_TITLE_SIZE];
        char elapsed[18];
        format_elapsed(elapsed, sizeof(elapsed), screen->tasks[0], screen);
        canvas_set_font(canvas, FontPrimary);
        size_t title_limit = sizeof(title);
        do {
            copy_visible_text(title, title_limit--, screen->tasks[0].title);
        } while(canvas_string_width(canvas, title) > 120 && title_limit > 4);
        canvas_draw_str_aligned(canvas, 64, 43, AlignCenter, AlignBottom, title);

        if(screen->tasks[0].state == 'W') {
            canvas_set_font(canvas, FontSecondary);
            canvas_draw_str(canvas, 4, 55, localized(screen->french, "Waiting for approval", "En attente"));
            canvas_draw_str_aligned(canvas, 124, 55, AlignRight, AlignBottom, elapsed);
        } else {
            char label[28];
            snprintf(label, sizeof(label), "%s %s", localized(screen->french, "Elapsed", "Ecoule"), elapsed);
            canvas_draw_str_aligned(canvas, 64, 55, AlignCenter, AlignBottom, label);
        }
    } else {
        for(uint8_t i = 0; i < screen->task_count && i < QUOTA_TASK_COUNT; i++) {
            const uint8_t y = (uint8_t)(40 + i * 10);
            char title[13];
            char elapsed[18];
            copy_visible_text(title, sizeof(title), screen->tasks[i].title);
            format_elapsed(elapsed, sizeof(elapsed), screen->tasks[i], screen);
            canvas_draw_str(canvas, 4, y, screen->tasks[i].state == 'W' ? "!" : "");
            canvas_draw_str(canvas, 11, y, title);
            canvas_draw_str_aligned(canvas, 124, y, AlignRight, AlignBottom, elapsed);
        }
    }

    canvas_set_font(canvas, FontSecondary);
    canvas_draw_str(canvas, 4, 63, link_status(screen));
    canvas_draw_str_aligned(canvas, 124, 63, AlignRight, AlignBottom, "L/R Mode");
}

static void draw_screen(Canvas* canvas, void* context) {
    QuotaApp* app = context;
    furi_mutex_acquire(app->screen_mutex, FuriWaitForever);
    const QuotaScreen screen = app->screen;
    furi_mutex_release(app->screen_mutex);

#ifdef CODEX_QUOTAS_BLE
    if(screen.select_transport) {
        canvas_clear(canvas);
        canvas_set_font(canvas, FontPrimary);
        canvas_draw_str_aligned(canvas, 64, 13, AlignCenter, AlignBottom, "Codex Quotas");
        canvas_set_font(canvas, FontSecondary);
        canvas_draw_str_aligned(canvas, 64, 29, AlignCenter, AlignBottom, "Choose connection");
        canvas_draw_str_aligned(
            canvas, 64, 47, AlignCenter, AlignBottom,
            screen.bluetooth ? "USB     [Bluetooth]" : "[USB]     Bluetooth");
        canvas_draw_str_aligned(canvas, 64, 62, AlignCenter, AlignBottom, "L/R Select   OK Open");
        return;
    }
#endif
    if(screen.display_mode == DisplayTasks && screen.completion_active) {
        draw_completion(canvas, &screen);
        return;
    }
    if(screen.display_mode == DisplayTasks && !screen.details) {
        draw_tasks(canvas, &screen);
        return;
    }

    canvas_clear(canvas);
    canvas_draw_box(canvas, 0, 0, 128, 13);
    canvas_set_color(canvas, ColorWhite);
    canvas_set_font(canvas, FontPrimary);
    canvas_draw_str(
        canvas, 4, 10, screen.details ? localized(screen.french, "Time to reset", "Avant le reset") :
                                         "Codex / Work");
    if(!screen.details) {
        canvas_set_font(canvas, FontSecondary);
        canvas_draw_str_aligned(
            canvas, 124, 10, AlignRight, AlignBottom,
            screen.display_mode == DisplayUsed ? localized(screen.french, "Used", "Utilise") :
                                                 localized(screen.french, "Remaining", "Restant"));
    }
    canvas_set_color(canvas, ColorBlack);

    canvas_set_font(canvas, FontSecondary);
    draw_quota(canvas, localized(screen.french, "5 h quota", "Quota 5 h"), screen.windows[0], &screen, 22);
    draw_quota(
        canvas, localized(screen.french, "Weekly quota", "Quota semaine"), screen.windows[1], &screen, 43);

    canvas_draw_line(canvas, 0, 53, 127, 53);
    canvas_draw_str(canvas, 4, 63, link_status(&screen));
    canvas_draw_str_aligned(
        canvas, 124, 63, AlignRight, AlignBottom, screen.details ? "OK Quotas" : "OK Reset");
}

static void input_callback(InputEvent* event, void* context) {
    QuotaApp* app = context;
    if(event->type == InputTypeShort && event->key == InputKeyOk) {
        furi_thread_flags_set(app->thread, QuotaEventToggle);
    } else if(event->type == InputTypeLong && event->key == InputKeyOk) {
        furi_thread_flags_set(app->thread, QuotaEventLanguage);
    } else if(event->type == InputTypeShort && event->key == InputKeyRight) {
        furi_thread_flags_set(app->thread, QuotaEventNextView);
    } else if(event->type == InputTypeShort && event->key == InputKeyLeft) {
        furi_thread_flags_set(app->thread, QuotaEventPreviousView);
    } else if(event->type == InputTypePress && event->key == InputKeyBack) {
        furi_thread_flags_set(app->thread, QuotaEventExit);
    }
}

static void usb_rx(void* context) {
    QuotaApp* app = context;
    furi_thread_flags_set(app->thread, QuotaEventUsbRx);
}

static void usb_state(void* context, CdcState state) {
    QuotaApp* app = context;
    if(state == CdcStateDisconnected) furi_thread_flags_set(app->thread, QuotaEventUsbDown);
}

static void usb_control(void* context, CdcCtrlLine state) {
    QuotaApp* app = context;
    furi_thread_flags_set(app->thread, state & CdcCtrlLineDTR ? QuotaEventUsbUp : QuotaEventUsbDown);
}

static CdcCallbacks usb_callbacks = {
    .rx_ep_callback = usb_rx,
    .state_callback = usb_state,
    .ctrl_line_callback = usb_control,
};

int32_t codex_quotas_app(void* context) {
    UNUSED(context);
    QuotaApp app = {
        .thread = furi_thread_get_current_id(),
        .screen_mutex = furi_mutex_alloc(FuriMutexTypeNormal),
    };
    QuotaScreen screen = {.windows = {{-1, -1}, {-1, -1}}};
    CliVcp* cli = furi_record_open(RECORD_CLI_VCP);
    NotificationApp* notifications = furi_record_open(RECORD_NOTIFICATION);
    app.screen = screen;

    Gui* gui = furi_record_open(RECORD_GUI);
    ViewPort* view = view_port_alloc();
    view_port_draw_callback_set(view, draw_screen, &app);
    view_port_input_callback_set(view, input_callback, &app);
    gui_add_view_port(gui, view, GuiLayerFullscreen);
#ifdef CODEX_QUOTAS_BLE
    QuotaBle* ble = NULL;
    bool ble_session_ready = false;
    char last_completion_id[BLE_COMPLETION_ID_SIZE] = {0};
    screen.select_transport = true;
    screen.bluetooth = true;
    furi_mutex_acquire(app.screen_mutex, FuriWaitForever);
    app.screen = screen;
    furi_mutex_release(app.screen_mutex);
    view_port_update(view);
    while(screen.select_transport) {
        const uint32_t choice = furi_thread_flags_wait(
            QuotaEventExit | QuotaEventToggle | QuotaEventNextView | QuotaEventPreviousView,
            FuriFlagWaitAny,
            FuriWaitForever);
        if(choice & QuotaEventExit) goto cleanup;
        if(choice & (QuotaEventNextView | QuotaEventPreviousView)) screen.bluetooth = !screen.bluetooth;
        if(choice & QuotaEventToggle) screen.select_transport = false;
        furi_mutex_acquire(app.screen_mutex, FuriWaitForever);
        app.screen = screen;
        furi_mutex_release(app.screen_mutex);
        view_port_update(view);
    }
    if(screen.bluetooth) {
        ble = quota_ble_open(app.thread, QuotaEventBleRx, QuotaEventBleState);
        screen.ble_ready = quota_ble_ready(ble);
    } else
#endif
    // Closing the console lets its RPC session release the USB mode lock.
    cli_vcp_disable(cli);

    bool usb_session_ready = false;
    QuotaParser parser = {0};
    QuotaSnapshot snapshot = {.task_count = -1};
    uint32_t received_at = 0;
    uint32_t tasks_received_at = 0;
    uint32_t completion_received_at = 0;
    uint32_t last_paint = furi_get_tick();
    const uint32_t second = furi_kernel_get_tick_frequency();
    uint32_t last_usb_attempt = last_paint - second;
    const uint32_t events = QuotaEventExit | QuotaEventToggle | QuotaEventUsbRx | QuotaEventUsbDown |
                            QuotaEventUsbUp |
                            QuotaEventLanguage | QuotaEventNextView | QuotaEventPreviousView
#ifdef CODEX_QUOTAS_BLE
                            | QuotaEventBleRx | QuotaEventBleState
#endif
        ;

    while(true) {
        bool event_driven = screen.usb_enabled;
#ifdef CODEX_QUOTAS_BLE
        event_driven |= ble != NULL;
#endif
        // Transport callbacks wake the app for data and link changes.
        uint32_t wait_ms = screen.completion_active ? FAILED_FRAME_MS : 200U;
        if(event_driven && !screen.completion_active) {
            const uint32_t age = furi_get_tick() - last_paint;
            wait_ms = age >= second ? 0U : ((second - age) * 1000U + second - 1) / second;
        }
        const uint32_t timeout = furi_ms_to_ticks(wait_ms);
        const uint32_t result = furi_thread_flags_wait(events, FuriFlagWaitAny, timeout);
        const uint32_t flags = (result & FuriFlagError) ? 0 : result;
        if(flags & QuotaEventExit) break;
        if((flags & QuotaEventToggle) && screen.display_mode != DisplayTasks) {
            screen.details = !screen.details;
        }
        if(flags & QuotaEventLanguage) screen.french = !screen.french;
        if(flags & QuotaEventNextView) {
            screen.display_mode = (screen.display_mode + 1) % DisplayCount;
            screen.details = false;
        }
        if(flags & QuotaEventPreviousView) {
            screen.display_mode = (screen.display_mode + DisplayCount - 1) % DisplayCount;
            screen.details = false;
        }

        bool repaint = (flags & (QuotaEventToggle | QuotaEventNextView | QuotaEventPreviousView |
                                 QuotaEventLanguage)) != 0;
        const uint32_t tick = furi_get_tick();
        if(!screen.usb_enabled && tick - last_usb_attempt >= second
#ifdef CODEX_QUOTAS_BLE
           && !ble
#endif
        ) {
            last_usb_attempt = tick;
            if(furi_hal_usb_set_config(&usb_cdc_dual, NULL)) {
                furi_hal_cdc_set_callbacks(USB_DATA_PORT, &usb_callbacks, &app);
                screen.usb_enabled = true;
                repaint = true;
            }
        }

        const bool usb_connected = screen.usb_enabled &&
                                   (furi_hal_cdc_get_ctrl_line_state(USB_DATA_PORT) & CdcCtrlLineDTR);
        if(!usb_connected || (flags & QuotaEventUsbDown)) usb_session_ready = false;
        bool linked = usb_connected && usb_session_ready;
#ifdef CODEX_QUOTAS_BLE
        if(ble) {
            const bool radio = quota_ble_connected(ble);
            repaint |= radio != screen.ble_radio_connected;
            screen.ble_radio_connected = radio;
            const QuotaBleReset reset = quota_ble_take_reset(ble);
            if(reset != QuotaBleResetNone) {
                parser = (QuotaParser){0};
                if(reset & QuotaBleResetConnection) {
                    ble_session_ready = false;
                    screen.completion_active = false;
                }
                screen.tasks_available = false;
                repaint = true;
            }
            linked = radio && ble_session_ready;
        }
#endif
        repaint = repaint || screen.linked != linked;
        if((flags & QuotaEventUsbDown) || (screen.linked && !linked)) {
            parser = (QuotaParser){0};
            screen.source_error = screen.has_data;
            screen.tasks_available = false;
        }
        screen.linked = linked;

        {
            uint8_t data[CDC_DATA_SZ];
            size_t count = 0;
            bool receive = usb_connected;
#ifdef CODEX_QUOTAS_BLE
            if(ble && (flags & QuotaEventBleRx)) {
                count = quota_ble_read(ble, data, sizeof(data));
                receive = screen.ble_radio_connected;
                if(count == sizeof(data)) furi_thread_flags_set(app.thread, QuotaEventBleRx);
            } else
#endif
            if(screen.usb_enabled && (flags & QuotaEventUsbRx)) {
                count = furi_hal_cdc_receive(USB_DATA_PORT, data, sizeof(data));
            }
            for(size_t i = 0; i < count && receive; i++) {
                QuotaMessage message;
#ifdef CODEX_QUOTAS_BLE
                char event_id[BLE_COMPLETION_ID_SIZE];
                if(ble) {
                    message = ble_protocol_feed(&parser, data[i], &snapshot, event_id);
                    if(!ble_session_ready && message != QuotaMessageProbe) continue;
                } else
#endif
                {
                    message = quota_parse_byte(&parser, data[i], &snapshot);
                    if(!usb_session_ready && message != QuotaMessageProbe) continue;
                }
                if(message == QuotaMessageProbe) {
                    screen.tasks_available = false;
                    snapshot.task_count = -1;
                    uint8_t reply[] = "CQ1 READY\n";
#ifdef CODEX_QUOTAS_BLE
                    if(ble) {
                        ble_session_ready = quota_ble_write(ble, (const char*)reply, sizeof(reply) - 1);
                        screen.linked = ble_session_ready;
                        repaint = true;
                    } else
#endif
                    {
                        furi_hal_cdc_send(USB_DATA_PORT, reply, sizeof(reply) - 1);
                        usb_session_ready = true;
                        screen.linked = true;
                        repaint = true;
                    }
                } else if(message == QuotaMessageError) {
                    screen.source_error = true;
                    repaint = true;
                } else if(message == QuotaMessageRead || message == QuotaMessageDemo) {
                    if(snapshot.windows[0].used_percent >= 0 || snapshot.windows[1].used_percent >= 0) {
                        memcpy(screen.windows, snapshot.windows, sizeof(screen.windows));
                        received_at = furi_get_tick();
                        screen.age_seconds = 0;
                        screen.has_data = true;
                        screen.demo = (message == QuotaMessageDemo);
                        screen.source_error = false;
                    } else {
                        screen.source_error = true;
                    }
                    repaint = true;
                } else if(message == QuotaMessageTaskSummary) {
                    screen.tasks_available = snapshot.task_count == 0;
                    memset(screen.tasks, 0, sizeof(screen.tasks));
                    if(snapshot.task_count >= 0) {
                        screen.task_count = (uint8_t)snapshot.task_count;
                        screen.task_extra = snapshot.task_extra;
                    }
                    tasks_received_at = furi_get_tick();
                    screen.tasks_age_seconds = 0;
                    repaint = true;
                } else if(message == QuotaMessageTaskRow) {
                    if(snapshot.task_count > 0) {
                        bool complete = true;
                        for(size_t index = 0; index < screen.task_count; index++) {
                            complete &= snapshot.tasks[index].title[0] != '\0';
                        }
                        if(complete) {
                            memcpy(screen.tasks, snapshot.tasks, sizeof(screen.tasks));
                            screen.tasks_available = true;
                            repaint = true;
                        }
                    }
                } else if(message == QuotaMessageTaskFinished) {
#ifdef CODEX_QUOTAS_BLE
                    if(ble) {
                        char ack[20];
                        snprintf(ack, sizeof(ack), "CQB A %s\n", event_id);
                        quota_ble_write(ble, ack, strlen(ack));
                        if(strcmp(event_id, last_completion_id) == 0) continue;
                        memcpy(last_completion_id, event_id, sizeof(last_completion_id));
                    }
#endif
                    notification_message(notifications, &task_finished_vibration);
                    screen.completion_status = snapshot.completion_status;
                    screen.completion_active = true;
                    completion_received_at = furi_get_tick();
                    screen.animation_age_ms = 0;
                    repaint = true;
                }
            }
        }

        const uint32_t now = furi_get_tick();
        if(screen.has_data) {
            const uint32_t age = (now - received_at) / second;
            if(age > screen.age_seconds) screen.age_seconds = age;
        }
        if(screen.tasks_available) {
            const uint32_t age = (now - tasks_received_at) / second;
            if(age > screen.tasks_age_seconds) screen.tasks_age_seconds = age;
        }
        if(screen.completion_active) {
            uint32_t duration_ms = STOPPED_ANIMATION_MS;
            if(screen.completion_status == 'F') duration_ms = FAILED_ANIMATION_MS;
            if(screen.completion_status == 'D') duration_ms = DONE_ANIMATION_MS;
            const uint32_t next_age_ms = (uint64_t)(now - completion_received_at) * 1000U / second;
            repaint |= next_age_ms / FAILED_FRAME_MS != screen.animation_age_ms / FAILED_FRAME_MS;
            screen.animation_age_ms = next_age_ms;
            if(next_age_ms >= duration_ms) {
                screen.completion_active = false;
                repaint = true;
            }
        }
        if(repaint || now - last_paint >= second) {
            furi_mutex_acquire(app.screen_mutex, FuriWaitForever);
            app.screen = screen;
            furi_mutex_release(app.screen_mutex);
            view_port_update(view);
            last_paint = now;
        }
    }

#ifdef CODEX_QUOTAS_BLE
cleanup:
    if(ble) quota_ble_close(ble);
#endif
    gui_remove_view_port(gui, view);
    view_port_free(view);
    furi_record_close(RECORD_GUI);
    if(screen.usb_enabled) {
        furi_hal_cdc_set_callbacks(USB_DATA_PORT, NULL, NULL);
    }
#ifdef CODEX_QUOTAS_BLE
    if(!screen.bluetooth && !screen.select_transport)
#endif
    {
        furi_hal_usb_set_config(&usb_cdc_single, NULL);
        cli_vcp_enable(cli);
    }
    furi_record_close(RECORD_CLI_VCP);
    // Wait for queued notifications that reference this app before unloading it.
    notification_message_block(notifications, &drain_notifications);
    furi_record_close(RECORD_NOTIFICATION);
    furi_mutex_free(app.screen_mutex);
    return 0;
}

