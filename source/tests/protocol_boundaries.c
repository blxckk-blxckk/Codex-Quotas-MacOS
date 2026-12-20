#include "../flipper/quota_protocol.h"
#include "../flipper_ble/ble_protocol.h"

#include <assert.h>
#include <string.h>

static QuotaMessage feed(QuotaParser* parser, QuotaSnapshot* snapshot, const char* text) {
    QuotaMessage message = QuotaMessageInvalid;
    for(; *text; ++text) message = quota_parse_byte(parser, (uint8_t)*text, snapshot);
    return message;
}

int main(void) {
    QuotaParser parser = {0};
    QuotaSnapshot snapshot = {0};
    assert(feed(&parser, &snapshot, "CQ1 R 999 864000 -1 -1\n") == QuotaMessageRead);
    assert(snapshot.windows[0].reset_seconds == QUOTA_MAX_RESET_SECONDS);
    assert(feed(&parser, &snapshot, "CQ1 R 0 864001 -1 -1\n") == QuotaMessageInvalid);
    assert(snapshot.windows[0].used_percent == 999);
    assert(feed(&parser, &snapshot, "CQ1 T 2 99\n") == QuotaMessageTaskSummary);
    assert(snapshot.task_count == 2 && snapshot.task_extra == 99);
    assert(feed(&parser, &snapshot, "CQ1 X 1 31536000 W 012345678901234567890123456789012345678901234567\n") == QuotaMessageTaskRow);
    assert(strlen(snapshot.tasks[1].title) == QUOTA_TASK_TITLE_SIZE - 1);
    assert(feed(&parser, &snapshot, "CQ1 C D 0123456789012345678901234567890123456789012345678\n") == QuotaMessageInvalid);
    for(size_t length = QUOTA_FRAME_SIZE - 2; length <= QUOTA_FRAME_SIZE + 1; length++) {
        for(size_t i = 0; i < length; i++) quota_parse_byte(&parser, 'A', &snapshot);
        assert(feed(&parser, &snapshot, "\n") == QuotaMessageInvalid);
        assert(feed(&parser, &snapshot, "CQ1?\n") == QuotaMessageProbe);
    }
    char id[BLE_COMPLETION_ID_SIZE];
    const char frame[] = "CQB C 000000000001 D Codex task\n";
    for(size_t i = 0; i < sizeof(frame) - 2; i++) {
        assert(ble_protocol_feed(&parser, (uint8_t)frame[i], &snapshot, id) == QuotaMessageInvalid);
    }
    assert(ble_protocol_feed(&parser, '\n', &snapshot, id) == QuotaMessageTaskFinished);
    assert(strcmp(id, "000000000001") == 0);
    return 0;
}
