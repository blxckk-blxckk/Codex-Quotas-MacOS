#include "ble_protocol.h"

#include <string.h>

QuotaMessage ble_protocol_feed(
    QuotaParser* parser,
    uint8_t byte,
    QuotaSnapshot* snapshot,
    char event_id[BLE_COMPLETION_ID_SIZE]) {
    bool wrapped = false;
    event_id[0] = '\0';
    if(byte == '\n' && !parser->overflow && parser->len > 19 &&
       parser->len < sizeof(parser->line) &&
       memcmp(parser->line, "CQB C ", 6) == 0 && parser->line[18] == ' ') {
        const char* id = parser->line + 6;
        for(size_t i = 0; i < BLE_COMPLETION_ID_SIZE - 1; i++) {
            if(!memchr("0123456789abcdef", id[i], 16)) {
                parser->len = 0;
                return QuotaMessageInvalid;
            }
        }
        memcpy(event_id, id, BLE_COMPLETION_ID_SIZE - 1);
        event_id[BLE_COMPLETION_ID_SIZE - 1] = '\0';
        memcpy(parser->line, "CQ1 C ", 6);
        memmove(parser->line + 6, parser->line + 19, parser->len - 19);
        parser->len -= 13;
        wrapped = true;
    }

    if(byte == '\n' && !wrapped && !parser->overflow && parser->len >= 5 &&
       memcmp(parser->line, "CQ1 C", 5) == 0) {
        parser->overflow = true;
    }
    QuotaMessage message = quota_parse_byte(parser, byte, snapshot);
    if(message != QuotaMessageTaskFinished) event_id[0] = '\0';
    return message;
}
