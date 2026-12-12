# SPDX-FileCopyrightText: 2026 Adafruit Industries
#
# SPDX-License-Identifier: MIT-0

"""Newxie Nine static clock: crisp black digits cut out of crawling color static.

Panels show H H : M M : S S, and the last panel shows the month over the day. The static is animated by rotating
palette entries 1-15, while the hue drifts slowly. Index 0 (digit, hinge,
corners) stays black, so the digit edges never move.

Each clock panel has two layers. The bottom one shows the current card from
the sprite sheet. The top one is a TileGrid of 240 one-row tiles over a single
card's bitmap (plus one transparent row), so any panel row can show any row of
the old card, or nothing. A digit change peels the old card up from the bottom
by re-pointing rows only: no pixel copies per frame, and displayio redraws
only the rows that changed.

The top layer uses one bitmap per card rather than the whole sheet because
displayio (11.0.0) narrows tile indexes to 8 bits when drawing, so a TileGrid
over more than 255 tiles shows the wrong tiles.

Time comes from NTP when settings.toml has CIRCUITPY_WIFI_SSID, otherwise from
the RTC as already set (for example from the REPL).
"""

import os
import time

import adafruit_imageload
import adafruit_mpr121
import bitmaptools
import board
import busdisplay
import digitalio
import displayio
import fourwire
import pwmio
import rtc

TILE_W = 135
TILE_H = 240
TILES = 12  # 0-9, colon, blank
COLON = 10
BLANK = 11
LEVELS = 15
HUE_TURNS_PER_SECOND = 0.02
TWELVE_HOUR = True
PEEL_SECONDS = 0.45  # bottom-to-top peel when a digit changes
CURL = 44  # px, height of the curled-up underside above the peel edge
LIP = 2  # px, black line along the top of the curl
SHADOW = 5  # px, black shadow under the peel edge
BLACK_ROW = TILE_H // 2  # the hinge row is black in every tile
CLEAR_ROW = TILE_H  # the extra transparent row of each card bitmap
TRANSPARENT = LEVELS + 1  # palette index of CLEAR_ROW
STATIC_EVERY_PEEL = 2  # while peeling, step static on one panel every N loops
BRIGHTNESS_STEPS = (1.0, 0.5, 0.2, 0.05, 0.0)  # each touch on pad 0 moves to the next
BRIGHTNESS_PAD = 0  # touch pad under panel 1

sheet, _ = adafruit_imageload.load(
    "/clock_digits.bmp", bitmap=displayio.Bitmap, palette=displayio.Palette
)
# Date sheet: 67x120 tiles, day digits 0-9, then month m as tiles 10+2m, 11+2m.
date_sheet, _ = adafruit_imageload.load(
    "/clock_date.bmp", bitmap=displayio.Bitmap, palette=displayio.Palette
)
DATE_TW = 67
DATE_TH = 120


# One bitmap per card for the peel layer: the card's 240 rows plus a
# transparent row, so its row TileGrid has 241 tiles (under the 255 limit).
cards = []
for digit in range(TILES):
    card = displayio.Bitmap(TILE_W, TILE_H + 1, TRANSPARENT + 1)
    bitmaptools.blit(card, sheet, 0, 0, x1=digit * TILE_W, y1=0, x2=(digit + 1) * TILE_W, y2=TILE_H)
    bitmaptools.fill_region(card, 0, CLEAR_ROW, TILE_W, CLEAR_ROW + 1, TRANSPARENT)
    cards.append(card)

# One palette per panel: a palette's "changed" flag is cleared by the first
# display that refreshes it, so a shared palette only animates on panel 1.
def pwm_displays():
    """Rebuild the nine displays with dimmable backlights.

    The board drives every backlight on/off because the ESP32-S3 has only eight
    PWM channels. Panels 1-8 get a 1 kHz PWM backlight here (the panels do not
    dim at the 50 kHz default); the date panel stays on/off. The built-in
    displays stay released until a hard reset, so this runs once from code.py.
    """
    for display in board.DISPLAYS:
        display.backlight.deinit()
    displayio.release_displays()
    backlights = [
        pwmio.PWMOut(pin, frequency=1000)
        for pin in (board.BL1, board.BL2, board.BL3, board.BL4,
                    board.BL5, board.BL6, board.BL7, board.BL8)
    ]
    date_light = digitalio.DigitalInOut(board.BL9)
    date_light.switch_to_output(value=False)
    backlights.append(date_light)
    # ST7789 init from the board definition: reset, wake, 16-bit color,
    # MADCTL, normal mode, MX|MY, inversion on, display on.
    init = bytes((0x01, 0x80, 150, 0x11, 0x80, 255, 0x3A, 0x81, 0x55, 10, 0x36, 1, 0x08,
                  0x13, 0x80, 10, 0x36, 1, 0xC0, 0x21, 0, 0x29, 0x80, 255))
    chip_selects = (board.CS1, board.CS2, board.CS3, board.CS4, board.CS5,
                    board.CS6, board.CS7, board.CS8, board.CS9)
    spi = (board.SPI(), board.SPI2())  # panels 1-5, panels 6-9
    result = []
    for i, cs in enumerate(chip_selects):
        bus = fourwire.FourWire(spi[0 if i < 5 else 1], command=board.TFT_DC,
                                chip_select=cs, baudrate=40000000)
        result.append(busdisplay.BusDisplay(
            bus, init, width=135, height=240, colstart=53, rowstart=40, rotation=180,
            backlight=backlights[i], brightness=1.0, auto_refresh=False))
    return result


displays = pwm_displays()
CLOCK_PANELS = len(displays) - 1  # the last panel shows the date
bases = []  # bottom layer per clock panel: whole card from the sheet
peel_grids = []  # top layer per clock panel: row tiles over the old card
palettes = []
date_grid = None
for index, display in enumerate(displays):
    display.auto_refresh = False
    palette = displayio.Palette(TRANSPARENT + 1)
    palette[0] = 0x000000
    palette.make_transparent(TRANSPARENT)
    palettes.append(palette)
    group = displayio.Group()
    display.root_group = group
    if index == CLOCK_PANELS:
        date_grid = displayio.TileGrid(
            date_sheet,
            pixel_shader=palette,
            width=2,
            height=2,
            tile_width=DATE_TW,
            tile_height=DATE_TH,
        )
        group.append(date_grid)
        continue
    base = displayio.TileGrid(
        sheet, pixel_shader=palette, tile_width=TILE_W, tile_height=TILE_H, default_tile=BLANK
    )
    peel_grid = displayio.TileGrid(
        cards[BLANK],
        pixel_shader=palette,
        width=1,
        height=TILE_H,
        tile_width=TILE_W,
        tile_height=1,
        default_tile=CLEAR_ROW,
    )
    group.append(base)
    group.append(peel_grid)
    bases.append(base)
    peel_grids.append(peel_grid)


def sync_time():
    ssid = os.getenv("CIRCUITPY_WIFI_SSID")
    if not ssid:
        return
    try:
        import adafruit_ntp
        import socketpool
        import wifi

        pool = socketpool.SocketPool(wifi.radio)
        ntp = adafruit_ntp.NTP(pool, tz_offset=int(os.getenv("TZ_OFFSET", -5)), cache_seconds=3600)
        rtc.RTC().datetime = ntp.datetime
        print("NTP time set")
    except Exception as err:  # keep running on the RTC if NTP fails
        print("NTP failed:", err)


def hsv(h, s, v):
    """h in turns (0-1), s and v 0-1, returns 0xRRGGBB."""
    h = (h % 1.0) * 6
    i = int(h)
    f = h - i
    p = v * (1 - s)
    q = v * (1 - s * f)
    t = v * (1 - s * (1 - f))
    r, g, b = ((v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q))[i % 6]
    return (int(r * 255) << 16) | (int(g * 255) << 8) | int(b * 255)


def panel_digits(now):
    hour = now.tm_hour
    if TWELVE_HOUR:
        hour = hour % 12 or 12
    tens = hour // 10 if hour >= 10 or not TWELVE_HOUR else BLANK
    return (
        tens, hour % 10, COLON,
        now.tm_min // 10, now.tm_min % 10, COLON,
        now.tm_sec // 10, now.tm_sec % 10,
    )


def show_date(now):
    month = now.tm_mon - 1
    date_grid[0, 0] = 10 + 2 * month
    date_grid[1, 0] = 11 + 2 * month
    date_grid[0, 1] = now.tm_mday // 10
    date_grid[1, 1] = now.tm_mday % 10


def start_peel(i, old, new):
    # The new card goes underneath; the top layer starts as the whole old card.
    bases[i][0] = new
    grid = peel_grids[i]
    grid.bitmap = cards[old]
    for r in range(TILE_H):
        grid[0, r] = r


def end_peel(i):
    grid = peel_grids[i]
    for r in range(TILE_H):
        if grid[0, r] != CLEAR_ROW:
            grid[0, r] = CLEAR_ROW


def draw_peel(grid, t):
    """Old card (top layer) peeling up from the bottom off the new card.

    t runs 0 to 1. Ease-in so the peel starts slow and snaps off at the top.
    Only rows whose tile index changes are touched, so only they redraw.
    """
    edge = int(TILE_H * (1 - t * t))
    curl = min(CURL, edge)
    top = edge - curl
    for r in range(TILE_H):
        if r < top - LIP:
            want = r
        elif r < top:
            want = BLACK_ROW
        elif r < edge:
            # The lifted part of the old card, mirrored above the edge and
            # squashed 2:1 so it reads as paper rolling up.
            src = edge + 2 * (edge - 1 - r)
            want = src if src < TILE_H else BLACK_ROW
        elif r < edge + SHADOW:
            want = BLACK_ROW
        else:
            want = CLEAR_ROW
        if grid[0, r] != want:
            grid[0, r] = want


def step_static(i, phase, hue):
    # Each static pixel walks through a brightness ramp; neighbors start at
    # random points, so the field shimmers instead of pulsing.
    palette = palettes[i]
    for k in range(1, LEVELS + 1):
        level = ((k + phase) % LEVELS) / (LEVELS - 1)
        palette[k] = hsv(hue + 0.15 * level, 0.85, 0.15 + 0.85 * level)


sync_time()

def set_brightness(level):
    # The date panel's backlight is on/off only, so it is lit only at full brightness.
    for i, display in enumerate(displays):
        display.brightness = level if i < CLOCK_PANELS else (1.0 if level >= 1.0 else 0.0)


touch = adafruit_mpr121.MPR121(board.I2C())
was_touched = False
brightness_step = 0
set_brightness(BRIGHTNESS_STEPS[brightness_step])

digits = [BLANK] * CLOCK_PANELS
peels = [None] * CLOCK_PANELS  # start time while peeling
phases = [i * 5 for i in range(len(displays))]
static_next = 0
shown_date = None
loops = 0
first = True
frames = 0
fps_start = time.monotonic()
while True:
    now = time.monotonic()
    local = time.localtime()
    dirty = set()

    touched = touch[BRIGHTNESS_PAD].value
    if touched and not was_touched:
        brightness_step = (brightness_step + 1) % len(BRIGHTNESS_STEPS)
        set_brightness(BRIGHTNESS_STEPS[brightness_step])
    was_touched = touched

    if (local.tm_mon, local.tm_mday) != shown_date:
        shown_date = (local.tm_mon, local.tm_mday)
        show_date(local)
        dirty.add(CLOCK_PANELS)
    for i, digit in enumerate(panel_digits(local)):
        if digit != digits[i]:
            if first:
                bases[i][0] = digit
            else:
                start_peel(i, digits[i], digit)
                peels[i] = now
            digits[i] = digit
            dirty.add(i)
    first = False

    for i, start in enumerate(peels):
        if start is None:
            continue
        t = (now - start) / PEEL_SECONDS
        if t >= 1:
            end_peel(i)
            peels[i] = None
        else:
            draw_peel(peel_grids[i], t)
        dirty.add(i)

    # A static step redraws a whole panel (about 49 ms), so step one panel per
    # loop in turn, and less often while a peel is running.
    loops += 1
    if not dirty or loops % STATIC_EVERY_PEEL == 0:
        i = static_next
        static_next = (static_next + 1) % len(displays)
        phases[i] += 1
        step_static(i, phases[i], now * HUE_TURNS_PER_SECOND)
        dirty.add(i)

    for i in dirty:
        displays[i].refresh(minimum_frames_per_second=0)

    frames += 1
    elapsed = time.monotonic() - fps_start
    if elapsed >= 5:
        print("loops/s %.1f" % (frames / elapsed))
        frames = 0
        fps_start = time.monotonic()
