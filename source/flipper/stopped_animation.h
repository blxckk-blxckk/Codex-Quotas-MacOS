#pragma once

#define STOPPED_ANIMATION_MS 4000U
#define STOPPED_CYCLE_MS 2000U
#define STOPPED_MERGE_MS 600U
#define STOPPED_FILL_MS 300U
#define STOPPED_SHAKE_MS 200U

// The circle from the Lopaka pause bitmap, with just the two bars removed.
static const uint8_t stopped_circle[] = {
    0x00,0xfc,0x0f,0x00, 0x00,0xfc,0x0f,0x00, 0xc0,0x03,0xf0,0x00, 0xc0,0x03,0xf0,0x00,
    0x30,0x00,0x00,0x03, 0x30,0x00,0x00,0x03, 0x0c,0x00,0x00,0x0c, 0x0c,0x00,0x00,0x0c,
    0x0c,0x00,0x00,0x0c, 0x0c,0x00,0x00,0x0c, 0x03,0x00,0x00,0x30, 0x03,0x00,0x00,0x30,
    0x03,0x00,0x00,0x30, 0x03,0x00,0x00,0x30, 0x03,0x00,0x00,0x30, 0x03,0x00,0x00,0x30,
    0x03,0x00,0x00,0x30, 0x03,0x00,0x00,0x30, 0x03,0x00,0x00,0x30, 0x03,0x00,0x00,0x30,
    0x0c,0x00,0x00,0x0c, 0x0c,0x00,0x00,0x0c, 0x0c,0x00,0x00,0x0c, 0x0c,0x00,0x00,0x0c,
    0x30,0x00,0x00,0x03, 0x30,0x00,0x00,0x03, 0xc0,0x03,0xf0,0x00, 0xc0,0x03,0xf0,0x00,
    0x00,0xfc,0x0f,0x00, 0x00,0xfc,0x0f,0x00, 0x00,0x00,0x00,0x00, 0x00,0x00,0x00,0x00,
};

static void draw_stopped_animation(Canvas* canvas, uint32_t elapsed_ms) {
    enum { CircleX = 49, CircleY = 11, BarsX = 57, BarsY = 19, BarHeight = 14 };
    const uint32_t cycle_ms = elapsed_ms % STOPPED_CYCLE_MS;
    canvas_clear(canvas);
    canvas_set_color(canvas, ColorBlack);
    canvas_set_bitmap_mode(canvas, true);
    canvas_draw_xbm(canvas, CircleX, CircleY, 30, 32, stopped_circle);
    canvas_set_bitmap_mode(canvas, false);

    if(cycle_ms >= STOPPED_MERGE_MS) {
        canvas_draw_box(canvas, BarsX, BarsY, BarHeight, BarHeight);
    } else {
        const uint8_t left = BarsX + (cycle_ms >= 350U ? 1U : 0U);
        const uint8_t right = BarsX + 8U - (cycle_ms >= 450U ? 1U : 0U);
        canvas_draw_box(canvas, left, BarsY, 6, BarHeight);
        canvas_draw_box(canvas, right, BarsY, 6, BarHeight);
        if(cycle_ms < STOPPED_FILL_MS) {
            const uint8_t fill = cycle_ms * 10U / STOPPED_FILL_MS;
            canvas_set_color(canvas, ColorWhite);
            canvas_draw_box(canvas, left + 2, BarsY + 2 + fill, 2, 10 - fill);
            canvas_draw_box(canvas, right + 2, BarsY + 2 + fill, 2, 10 - fill);
            canvas_set_color(canvas, ColorBlack);
        }
    }

    int8_t shake_x = 0;
    if(cycle_ms >= STOPPED_MERGE_MS && cycle_ms < STOPPED_MERGE_MS + STOPPED_SHAKE_MS) {
        static const int8_t shake[] = {-2, 2, -1, 1};
        shake_x = shake[(cycle_ms - STOPPED_MERGE_MS) / 50U];
        if(elapsed_ms >= STOPPED_CYCLE_MS) shake_x = -shake_x;
    }
    canvas_set_font(canvas, FontPrimary);
    canvas_draw_str(canvas, 28 + shake_x, 57, "Task Stopped!");
}
