#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define QUOTA_FRAME_SIZE 192
#define QUOTA_MAX_RESET_SECONDS 864000
#define QUOTA_TASK_COUNT 2
#define QUOTA_TASK_TITLE_SIZE 49

typedef struct {
    int16_t used_percent;
    int32_t reset_seconds;
} QuotaWindow;

typedef struct {
    uint8_t index;
    int32_t elapsed_seconds;
    char state;
    char title[QUOTA_TASK_TITLE_SIZE];
} QuotaTask;

typedef struct {
    QuotaWindow windows[2];
    int8_t task_count;
    uint8_t task_extra;
    QuotaTask tasks[QUOTA_TASK_COUNT];
    char completion_status;
    char completion_title[QUOTA_TASK_TITLE_SIZE];
} QuotaSnapshot;

typedef enum {
    QuotaMessageInvalid,
    QuotaMessageRead,
    QuotaMessageDemo,
    QuotaMessageError,
    QuotaMessageProbe,
    QuotaMessageTaskSummary,
    QuotaMessageTaskRow,
    QuotaMessageTaskFinished,
} QuotaMessage;

typedef struct {
    char line[QUOTA_FRAME_SIZE];
    size_t len;
    bool overflow;
} QuotaParser;

QuotaMessage quota_parse_byte(QuotaParser* parser, uint8_t byte, QuotaSnapshot* snapshot);
int quota_remaining_percent(int used_percent);

