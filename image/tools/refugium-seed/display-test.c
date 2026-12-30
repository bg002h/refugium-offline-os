/* Drive the real pages with real key events and record every line they draw. */
#define _GNU_SOURCE
#include <cairo/cairo.h>
#include <stdio.h>
#include <string.h>
#include <wayland-client.h>

static char drawn[4096];
static int text_failures;
static void record(cairo_t *cr, const char *line);

#define wl_surface_attach(...) ((void)0)
#define wl_surface_damage(...) ((void)0)
#define wl_surface_commit(...) ((void)0)
#define cairo_show_text(cr, line) record(cr, line)
/* Measure with the font that the stick carries. */
#define cairo_select_font_face(cr, name, slant, weight) (cairo_select_font_face)(cr, "DejaVu Sans", slant, weight)
#define main seed_main
#include "display.c"
#undef main
#undef cairo_show_text

static void record(cairo_t *cr, const char *line) {
    cairo_text_extents_t size;
    double x, y;
    cairo_get_current_point(cr, &x, &y);
    cairo_text_extents(cr, line, &size);
    if (x + size.x_advance > WIDTH - 16) {
        fprintf(stderr, "too wide by %.0f: %s\n", x + size.x_advance - (WIDTH - 16), line);
        text_failures++;
    }
    strncat(drawn, line, sizeof(drawn) - strlen(drawn) - 2);
    strcat(drawn, "\n");
}

static void draw(void) {
    drawn[0] = 0;
    dirty = true;
    frames[0].busy = false;
    paint();
}

static void press(uint32_t key) {
    on_key(NULL, NULL, 0, 0, key, WL_KEYBOARD_KEY_STATE_PRESSED);
    draw();
}

static void expect(const char *line) {
    if (strstr(drawn, line)) return;
    fprintf(stderr, "missing: %s\non the page:\n%s\n", line, drawn);
    text_failures++;
}

static void expect_page(enum page page) {
    if (flow.page == page) return;
    fprintf(stderr, "page %d, expected %d\n", flow.page, page);
    text_failures++;
}

/* The words 0, 1, 2 and so on stand for a phrase. Nothing here is a real seed. */
static void start_check(size_t count) {
    flow.count = count;
    for (size_t i = 0; i < count; i++) flow.words[i] = i;
    change(PHRASE);
    draw();
    press(KEY_ENTER);
    expect_page(CHECK_SIZE);
}

static void answer(size_t count) {
    while (flow.page == CHECK) {
        unsigned index = flow.words[flow.positions[flow.check_index]];
        flow.used = seed_word_len(index);
        memcpy(flow.input, seed_word(index), flow.used);
        press(KEY_ENTER);
        if (flow.notice) break;
        count--;
    }
    expect_page(COMPLETE);
    if (count) { fprintf(stderr, "the check asked for another number of words\n"); text_failures++; }
}

int main(void) {
    frames[0].pixels = calloc(1, FRAME);
    frames[1].busy = true;
    configured = true;
    keys = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
    struct xkb_rule_names names = { .layout = "us" };
    struct xkb_keymap *map = xkb_keymap_new_from_names(keys, &names, XKB_KEYMAP_COMPILE_NO_FLAGS);
    if (!frames[0].pixels || !map) return 1;
    key_state = xkb_state_new(map);

    draw();
    expect("Would you like a 12 or 24 word seed phrase?");
    press(KEY_2); press(KEY_4); press(KEY_ENTER);
    expect_page(METHOD);
    expect("This program cannot tell whether a draw was made up.");

    /* Every method's page fits, at both lengths. */
    for (flow.count = 12; flow.count <= 24; flow.count += 12) {
        for (flow.method = 1; flow.method <= 4; flow.method++) {
            change(ENTROPY);
            draw();
            expect("Your input is hidden.");
        }
    }

    /* A repeating draw is refused and cleared. */
    flow.count = 12;
    flow.method = 2;
    change(ENTROPY);
    for (int i = 0; i < 25; i++) { press(KEY_1); press(KEY_2); }
    press(KEY_ENTER);
    expect_page(ENTROPY);
    expect("This draw repeats itself. Make a fresh draw with real dice, coins or pills.");
    expect("0 characters entered");

    /* The key after the last one that fits says so, and changes nothing. */
    for (int i = 0; i < 1024; i++) press(KEY_1);
    expect("1024 characters entered");
    if (flow.notice) { fprintf(stderr, "notice before the limit\n"); text_failures++; }
    press(KEY_1);
    expect("1024 characters entered");
    expect("Full at 1024 characters. Later keys are not added: cross out those rolls.");
    press(KEY_BACKSPACE);
    expect("1023 characters entered");
    if (flow.notice) { fprintf(stderr, "notice after making room\n"); text_failures++; }

    /* Enter alone checks every word, in order. So does A. */
    for (size_t count = 12; count <= 24; count += 12) {
        for (int letter = 0; letter < 2; letter++) {
            start_check(count);
            expect("Press Enter to check every word (recommended).");
            expect("A mistake on paper in a word that is not checked is not found.");
            if (letter) press(KEY_A);
            press(KEY_ENTER);
            expect_page(CHECK);
            if (flow.check_count != count || flow.positions[count - 1] != count - 1) {
                fprintf(stderr, "Enter did not choose every word\n");
                text_failures++;
            }
            answer(count);
            expect(count == 12 ? "Backup check passed for all 12 words."
                               : "Backup check passed for all 24 words.");
        }
    }

    /* A smaller check says how many words it left out. */
    start_check(24);
    press(KEY_4); press(KEY_ENTER);
    expect_page(CHECK);
    answer(4);
    expect("4 of 24 words checked. The other 20 were not checked.");
    if (strstr(drawn, "passed")) { fprintf(stderr, "a part check says passed\n"); text_failures++; }
    start_check(12);
    press(KEY_1); press(KEY_2); press(KEY_ENTER);
    answer(12);
    expect("Backup check passed for all 12 words.");

    /* Other counts are refused. */
    for (int key = KEY_1; key <= KEY_3; key++) {
        start_check(24);
        press(key); press(KEY_ENTER);
        expect_page(CHECK_SIZE);
        expect("Press Enter for every word, or type a number from 4 to 12.");
    }
    start_check(24);
    press(KEY_1); press(KEY_3); press(KEY_ENTER);
    expect_page(CHECK_SIZE);

    /* A wrong word stays on its position and passes nothing. */
    start_check(24);
    press(KEY_ENTER);
    press(KEY_Z); press(KEY_ENTER);
    expect_page(CHECK);
    expect("That word did not match. Check your backup and try again.");

    /* The first letters of the right word are not that word. */
    start_check(24);
    press(KEY_ENTER);
    press(KEY_A); press(KEY_ENTER);
    expect("That word did not match. Check your backup and try again.");

    if (text_failures) return 1;
    puts("display: every page and check passed");
    return 0;
}
