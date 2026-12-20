"""Render the actual firmware screens with U8g2 and synthetic readings.
Based on the GPL-3.0 screenshot renderer by MrOlim7.
"""
from PIL import Image
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
src = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
code = (root / "source/flipper/codex_quotas.c").read_text()
draw = code[code.index("enum {\n    DisplayRemaining"):code.index("static void input_callback")]
before = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "u8g2.h"
#include "quota_protocol.h"
#define FuriThreadId void*
#define FuriMutex void
#define FuriStreamBuffer void
#define FuriWaitForever 0
#define furi_mutex_acquire(a,b) ((void)0)
#define furi_mutex_release(a) ((void)0)
#define CLAMP(x,hi,lo) ((x)<(lo)?(lo):((x)>(hi)?(hi):(x)))
#define STALE_SECONDS 45
#define TASK_STALE_SECONDS 15
#define CODEX_QUOTAS_BLE
#define canvas_set_bitmap_mode u8g2_SetBitmapMode
#define canvas_draw_xbm u8g2_DrawXBM
typedef u8g2_t Canvas;
enum { ColorBlack=1, ColorWhite=0, FontPrimary=1, FontSecondary=2, AlignRight=1, AlignBottom=2, AlignCenter=3 };
#define canvas_clear u8g2_ClearBuffer
#define canvas_draw_box u8g2_DrawBox
#define canvas_draw_frame u8g2_DrawFrame
#define canvas_draw_line u8g2_DrawLine
#define canvas_set_color u8g2_SetDrawColor
#define canvas_draw_str u8g2_DrawUTF8
#define canvas_string_width u8g2_GetUTF8Width
static void canvas_set_font(Canvas* c, int font) {
    u8g2_SetFontMode(c, 1);
    u8g2_SetFont(c, font == FontPrimary ? u8g2_font_helvB08_tr : u8g2_font_haxrcorp4089_tr);
}
static void canvas_draw_str_aligned(Canvas* c,int x,int y,int h,int v,const char* s) {
    (void)v;
    u8g2_DrawUTF8(c, h==AlignRight ? x-u8g2_GetUTF8Width(c,s):h==AlignCenter ? x-u8g2_GetUTF8Width(c,s)/2:x, y, s);
}
'''
animations = '\n'.join(f'#include "{status}_animation.h"' for status in ('done', 'failed', 'stopped'))
after = r'''
static void save(Canvas* canvas, QuotaApp* app, const char* name) {
    u8g2_SetDrawColor(canvas, 1);
    draw_screen(canvas, app);
    const uint8_t* pixels = u8g2_GetBufferPtr(canvas);
    FILE* f = fopen(name, "wb");
    fprintf(f, "P6\n128 64\n255\n");
    for(int y=0;y<64;y++) for(int x=0;x<128;x++) {
        const bool on = pixels[(y/8)*128+x] & (1u<<(y%8));
        const uint8_t fg[] = {42, 23, 16}, bg[] = {255, 139, 45};
        fwrite(on ? fg : bg,1,3,f);
    }
    fclose(f);
}
int main(void) {
    Canvas c;
    u8g2_Setup_ssd1306_128x64_noname_f(&c, U8G2_R0, u8x8_byte_empty, u8x8_dummy_cb);
    QuotaApp app = {.screen = {
        .windows={{27,7320},{64,192300}}, .has_data=1, .linked=1, .usb_enabled=1,
        .tasks_available=1, .task_count=2,
        .tasks={{0, 183, 'R', "Codex task"}, {1, 51, 'W', "Codex task"}},
    }};
    save(&c,&app,"usb-quotas.ppm");
    app.screen.details=1;
    save(&c,&app,"usb-reset.ppm");
    app.screen.details=0;
    app.screen.bluetooth=1;
    app.screen.ble_ready=1;
    app.screen.display_mode=DisplayTasks;
    save(&c,&app,"ble-tasks.ppm");
    app.screen.completion_active=1;
    static const char statuses[] = {'D', 'F', 'S'};
    static const unsigned duration[] = {DONE_ANIMATION_MS, FAILED_ANIMATION_MS, STOPPED_ANIMATION_MS};
    for(size_t i = 0; i < sizeof statuses; i++) {
        app.screen.completion_status=statuses[i];
        for(unsigned t=0; t<duration[i]; t+=FAILED_FRAME_MS) {
            char name[24];
            snprintf(name, sizeof name, "%c-%04u.ppm", statuses[i], t);
            app.screen.animation_age_ms=t;
            save(&c,&app,name);
        }
    }
}

'''
# In ssd1306 framebuffer exports the format is vertical LSB, same as the pixel loop.
with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp)
    (p / "draw.c").write_text(before + animations + "\n" + draw + after)
    f = root / "source/flipper"
    modules = [src / name for name in (
       "u8g2_d_setup.c", "u8g2_d_memory.c", "u8g2_setup.c", "u8g2_font.c", "u8g2_fonts.c",
       "u8g2_bitmap.c", "u8g2_hvline.c", "u8g2_ll_hvline.c", "u8g2_box.c", "u8g2_line.c", "u8g2_buffer.c", "u8g2_intersection.c", "u8x8_string.c", "u8x8_8x8.c",
       "u8x8_setup.c", "u8x8_display.c", "u8x8_cad.c", "u8x8_byte.c", "u8x8_gpio.c",
       "u8x8_d_ssd1306_128x64_noname.c",
    )]
    subprocess.run(["cc", "-O2", "-ffunction-sections", "-fdata-sections", "-Wl,-dead_strip" if sys.platform == "darwin" else "-Wl,--gc-sections",
                    "-I", str(f), "-I", str(src), str(p / "draw.c"),
                    str(f / "quota_protocol.c"), *map(str, modules), "-o", str(p / "render")],
                   check=True)
    subprocess.run([str(p / "render")], cwd=p, check=True)
    def read(path):
        with Image.open(path) as frame:
            return frame.resize((384, 192), Image.Resampling.NEAREST)

    for img in sorted(p.glob("*-*.ppm")):
        if len(img.stem.split("-")[0]) > 1:
            read(img).save(out / (img.stem + ".png"))
    for status, name in (("D", "done"), ("F", "failed"), ("S", "stopped")):
        frames = [read(img) for img in sorted(p.glob(f"{status}-*.ppm"))]
        frames[0].save(out / (name + ".gif"), save_all=True, append_images=frames[1:],
                       duration=[20, 30] * (len(frames) // 2), loop=0)
