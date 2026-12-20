#include "quota_protocol.h"

#include <string.h>

int quota_remaining_percent(int used_percent) {
    if(used_percent < 0) return -1;
    if(used_percent >= 100) return 0;
    return 100 - used_percent;
}

static bool read_field(const char** position, int32_t maximum, int32_t* value) {
    const char* field = *position;
    if(*field++ != ' ') return false;

    if(field[0] == '-' && field[1] == '1') {
        *value = -1;
        *position = field + 2;
        return true;
    }

    if(*field < '0' || *field > '9') return false;
    int32_t number = 0;
    do {
        const int32_t digit = *field++ - '0';
        if(number > maximum / 10 || (number == maximum / 10 && digit > maximum % 10)) return false;
        number = number * 10 + digit;
    } while(*field >= '0' && *field <= '9');

    *value = number;
    *position = field;
    return true;
}

static bool copy_title(char* destination, const char* source) {
    const size_t length = strlen(source);
    if(length == 0 || length >= QUOTA_TASK_TITLE_SIZE) return false;
    memcpy(destination, source, length + 1);
    return true;
}

static QuotaMessage parse_line(const char* line, QuotaSnapshot* snapshot) {
    if(strcmp(line, "CQ1?") == 0) return QuotaMessageProbe;
    if(strcmp(line, "CQ1 E") == 0) return QuotaMessageError;
    if(strncmp(line, "CQ1 ", 4) != 0) {
        return QuotaMessageInvalid;
    }

    if(line[4] == 'T') {
        const char* position = line + 5;
        int32_t count;
        int32_t extra;
        if(!read_field(&position, QUOTA_TASK_COUNT, &count) ||
           !read_field(&position, 99, &extra) || *position != '\0' || extra < 0 ||
           (count < 0 && extra != 0)) {
            return QuotaMessageInvalid;
        }
        snapshot->task_count = count;
        snapshot->task_extra = (uint8_t)extra;
        if(count >= 0) memset(snapshot->tasks, 0, sizeof(snapshot->tasks));
        return QuotaMessageTaskSummary;
    }

    if(line[4] == 'X') {
        const char* position = line + 5;
        int32_t index;
        int32_t elapsed;
        if(!read_field(&position, QUOTA_TASK_COUNT - 1, &index) || index < 0 || index >= QUOTA_TASK_COUNT ||
           !read_field(&position, 31536000, &elapsed) || *position++ != ' ') {
            return QuotaMessageInvalid;
        }
        const char state = *position++;
        if((state != 'R' && state != 'W') || *position++ != ' ') {
            return QuotaMessageInvalid;
        }
        if(elapsed < -1 || !copy_title(snapshot->tasks[index].title, position)) {
            return QuotaMessageInvalid;
        }
        snapshot->tasks[index].index = (uint8_t)index;
        snapshot->tasks[index].elapsed_seconds = elapsed;
        snapshot->tasks[index].state = state;
        return QuotaMessageTaskRow;
    }

    if(line[4] == 'C') {
        const char* position = line + 5;
        if(*position++ != ' ') return QuotaMessageInvalid;
        const char status = *position++;
        if((status != 'D' && status != 'S' && status != 'F') || *position++ != ' ' ||
           !copy_title(snapshot->completion_title, position)) {
            return QuotaMessageInvalid;
        }
        snapshot->completion_status = status;
        return QuotaMessageTaskFinished;
    }

    if(line[4] != 'R' && line[4] != 'D') return QuotaMessageInvalid;
    const char* position = line + 5;
    QuotaWindow parsed[2];
    for(size_t i = 0; i < 2; i++) {
        int32_t percent;
        int32_t reset;
        if(!read_field(&position, 999, &percent) ||
           !read_field(&position, QUOTA_MAX_RESET_SECONDS, &reset) ||
           (percent < 0 && reset >= 0)) {
            return QuotaMessageInvalid;
        }
        parsed[i] = (QuotaWindow){.used_percent = percent, .reset_seconds = reset};
    }

    if(*position != '\0') return QuotaMessageInvalid;
    memcpy(snapshot->windows, parsed, sizeof(parsed));
    return line[4] == 'D' ? QuotaMessageDemo : QuotaMessageRead;
}

QuotaMessage quota_parse_byte(QuotaParser* parser, uint8_t byte, QuotaSnapshot* snapshot) {
    if(parser->len >= sizeof(parser->line)) {
        parser->len = 0;
        parser->overflow = true;
    }
    if(byte == '\n') {
        parser->line[parser->len] = '\0';
        const QuotaMessage message =
            parser->overflow ? QuotaMessageInvalid : parse_line(parser->line, snapshot);
        parser->len = 0;
        parser->overflow = false;
        return message;
    }

    if(parser->len == sizeof(parser->line) - 1 || byte < ' ' || byte > '~') {
        parser->overflow = true;
    }
    if(!parser->overflow) parser->line[parser->len++] = byte;
    return QuotaMessageInvalid;
}

