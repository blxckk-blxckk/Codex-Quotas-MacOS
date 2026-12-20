#pragma once

#define DONE_ANIMATION_MS 4000U
#define DONE_DRAW_MS 500U
#define DONE_CYCLE_MS 2000U
#define DONE_SHAKE_MS 200U

static const uint8_t done_check[] = {
    0x00,0x00,0x00,0x3f,0x00,0x00,0x00,0x3f,0x00,0x00,0x00,0x3f,0x00,0x00,0xe0,0x3f,
    0x00,0x00,0xe0,0x3f,0x00,0x00,0xe0,0x3f,0x00,0x00,0xe0,0x07,0x00,0x00,0xe0,0x07,
    0x00,0x00,0xfc,0x07,0x00,0x00,0xfc,0x00,0x00,0x00,0xfc,0x00,0x3f,0x80,0xff,0x00,
    0x3f,0x80,0xff,0x00,0x3f,0x80,0xff,0x00,0xff,0xf1,0x1f,0x00,0xff,0xf1,0x1f,0x00,
    0xff,0xf1,0x1f,0x00,0xf8,0xff,0x03,0x00,0xf8,0xff,0x03,0x00,0xf8,0xff,0x03,0x00,
    0xc0,0x7f,0x00,0x00,0xc0,0x7f,0x00,0x00,0xc0,0x7f,0x00,0x00,0x00,0x0e,0x00,0x00,
    0x00,0x0e,0x00,0x00,0x00,0x0e,0x00,0x00,
};

static const uint8_t done_star_point[] = {0x01};
static const uint8_t done_star_cross[] = {0x02,0x07,0x02};
static const uint8_t done_star_medium[] = {0x15,0x0e,0x1f,0x0e,0x15};
static const uint8_t done_star_full[] = {0x49,0x2a,0x1c,0x7f,0x1c,0x2a,0x49};

static void draw_done_stars(Canvas* canvas, uint32_t elapsed_ms) {
    static const struct {
        uint8_t x, y;
        uint16_t period, offset;
    } stars[] = {
        {115, 7, 1950, 1450}, {11, 50, 2300, 180}, {21, 34, 2080, 1190},
        {33, 5, 2250, 600},  {109, 38, 1810, 290}, {98, 21, 2450, 1730},
        {10, 16, 2170, 900},
    };
    static const uint8_t* const glyphs[] = {
        done_star_point, done_star_cross, done_star_medium, done_star_full,
    };
    for(size_t i = 0; i < sizeof(stars) / sizeof(stars[0]); i++) {
        const uint32_t period = stars[i].period;
        const uint32_t phase = (elapsed_ms + stars[i].offset) % period;
        const uint32_t envelope = phase <= period / 2 ? phase : period - phase;
        const uint32_t shine = envelope * 200U / period;
        const uint8_t stage = shine < 44 ? 0 : shine < 72 ? 1 : shine < 91 ? 2 : 3;
        const uint8_t size = 1 + 2 * stage;
        const uint8_t inset = 3 - stage;
        canvas_draw_xbm(canvas, stars[i].x + inset, stars[i].y + inset, size, size, glyphs[stage]);
    }
}

static void draw_done_check(Canvas* canvas, uint32_t cycle_ms) {
    enum { CheckX = 49, CheckY = 12, CheckWidth = 30, CheckHeight = 26, RowBytes = 4 };
    if(cycle_ms >= DONE_DRAW_MS) {
        canvas_draw_xbm(canvas, CheckX, CheckY, CheckWidth, CheckHeight, done_check);
        return;
    }

    uint8_t partial[sizeof(done_check)] = {0};
    const unsigned revealed = cycle_ms * 66U / DONE_DRAW_MS;
    for(unsigned y = 0; y < CheckHeight; y++) {
        for(unsigned x = 0; x < CheckWidth; x++) {
            const unsigned index = y * RowBytes + x / 8;
            const uint8_t bit = 1U << (x % 8);
            if(!(done_check[index] & bit)) continue;
            // Project onto the down-right stroke first, then onto the up-right stroke.
            const unsigned step = x < 12 ? x + y - 11U : 36U + x - y;
            if(step < revealed) partial[index] |= bit;
        }
    }
    canvas_draw_xbm(canvas, CheckX, CheckY, CheckWidth, CheckHeight, partial);
}

static void draw_done_animation(Canvas* canvas, uint32_t elapsed_ms) {
    const uint32_t cycle_ms = elapsed_ms % DONE_CYCLE_MS;
    int8_t shake_x = 0;
    if(cycle_ms >= DONE_DRAW_MS && cycle_ms < DONE_DRAW_MS + DONE_SHAKE_MS) {
        static const int8_t shake[] = {-2, 2, -1, 1};
        shake_x = shake[(cycle_ms - DONE_DRAW_MS) / 50U];
        if(elapsed_ms >= DONE_CYCLE_MS) shake_x = -shake_x;
    }

    canvas_clear(canvas);
    canvas_set_bitmap_mode(canvas, true);
    draw_done_check(canvas, cycle_ms);
    draw_done_stars(canvas, elapsed_ms);
    canvas_set_bitmap_mode(canvas, false);
    canvas_set_font(canvas, FontPrimary);
    canvas_draw_str(canvas, 36 + shake_x, 54, "Task Done!");
}
