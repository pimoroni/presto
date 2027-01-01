# ICON schedule
# NAME LED Clock
# DESC Clock, weather and solar

"""
A three row display:

    1. the time, as a seven segment LED clock
    2. the date and weather (from Open-Meteo)
    3. solar / battery readings from Home Assistant

Copy this file and these fonts to your Presto:

    DSEG7Classic-Regular.af                  (the clock)
    led_clock_icons.af                       (weather icons)
    Roboto-Medium-With-Material-Symbols.af   (text, from the examples folder)

WiFi details come from secrets.py as usual. Also add these to secrets.py, the
location for the weather and the HA details for the bottom row:

    LAT = 51.4779     # your latitude
    LNG = -0.0015     # your longitude
    HA_HOST = "http://192.168.1.24:8123"
    HA_TOKEN = "a long-lived access token (HA profile -> Security)"
"""

import gc
import os
import time

import ntptime
from picovector import ANTIALIAS_BEST, PicoVector, Transform
from presto import Presto

try:
    import requests
except ImportError:
    import urequests as requests

# ---------------------------------------------------------------- settings

# Bottom row: up to three (label, Home Assistant entity id) pairs.
# Find entity ids in HA under Settings -> Devices & services -> Entities.
HA_ITEMS = (
    ("Solar", "sensor.sigen_plant_pv_power"),
    ("Battery", "sensor.sigen_plant_battery_state_of_charge"),
    ("Grid", "sensor.sigen_plant_grid_active_power"),
)

# A (label, entity id) shown as a small line of text along the bottom, or None.
HA_STATUS = ("Predbat", "predbat.status")

TWELVE_HOUR = False     # 12 hour clock, no leading zero
SHOW_SECONDS = True     # small seconds next to the time
BLINK_COLON = True
GHOST_SEGMENTS = True   # faintly show the clock's unlit segments

# Screen brightness, 0.0 to 1.0. The night level is used between sunset and
# sunrise (times come with the weather forecast for LAT/LNG).
BRIGHTNESS_DAY = 0.6
BRIGHTNESS_NIGHT = 0.2

WEATHER_INTERVAL = 15 * 60   # seconds between weather updates
HA_INTERVAL = 30             # seconds between Home Assistant updates
NTP_INTERVAL = 60 * 60       # seconds between clock syncs

CLOCK_COLOUR = (255, 30, 10)
INFO_COLOUR = (255, 170, 40)
POWER_COLOUR = (60, 230, 100)

# ------------------------------------------------------------------- setup

try:
    from secrets import UTC_OFFSET
except ImportError:
    UTC_OFFSET = 0

try:
    from secrets import LAT, LNG
except ImportError:
    LAT = LNG = None    # no weather

try:
    from secrets import HA_HOST, HA_TOKEN
except ImportError:
    HA_HOST = HA_TOKEN = ""

presto = Presto(full_res=True)
display = presto.display
WIDTH, HEIGHT = display.get_bounds()
brightness = BRIGHTNESS_DAY
presto.set_backlight(brightness)

vector = PicoVector(display)
vector.set_antialiasing(ANTIALIAS_BEST)
vector.set_transform(Transform())


def pen(colour, brightness=1.0):
    return display.create_pen(*[int(c * brightness) for c in colour])


BLACK = display.create_pen(0, 0, 0)
CLOCK_PEN = pen(CLOCK_COLOUR)
CLOCK_GHOST = pen(CLOCK_COLOUR, 0.14)
INFO_PEN = pen(INFO_COLOUR)
INFO_DIM = pen(INFO_COLOUR, 0.6)
POWER_PEN = pen(POWER_COLOUR)
POWER_DIM = pen(POWER_COLOUR, 0.6)


def find_font(name):
    for folder in ("", "led_clock/", "/", "/led_clock/"):
        try:
            os.stat(folder + name)
            return folder + name
        except OSError:
            pass
    raise OSError(name + " not found, copy it to your Presto")


FONT_CLOCK = find_font("DSEG7Classic-Regular.af")
FONT_ICONS = find_font("led_clock_icons.af")
FONT_TEXT = find_font("Roboto-Medium-With-Material-Symbols.af")

# DSEG7 is monospaced. Advances as a fraction of the font size: digits (and
# "!", a blank digit) are DIGIT wide, colon and space are NARROW.
DIGIT = 104 / 128
NARROW = 25 / 128

# Layout
MARGIN = 14
if SHOW_SECONDS:
    CLOCK_SIZE = 104
    SECONDS_SIZE = 52
    CLOCK_TOP = 34
else:
    CLOCK_SIZE = 132
    SECONDS_SIZE = 0
    CLOCK_TOP = 22
CLOCK_BOTTOM = 154          # everything above here is redrawn each second

DATE_BASELINE, DATE_SIZE = 196, 36
ICON_SIZE = 104
ICON_TOP = 216
INFO_LEFT = MARGIN + ICON_SIZE + 20
NOW_BASELINE, NOW_SIZE = 262, 42
FORECAST_BASELINE, FORECAST_SIZE = 300, 25

LABEL_BASELINE, LABEL_SIZE = 358, 26
VALUE_BASELINE, VALUE_SIZE = 410, 46
STATUS_BASELINE, STATUS_SIZE = 454, 25

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")

# WMO weather codes up to and including the first number, see
# https://open-meteo.com/en/docs. The letters are the day and night glyphs in
# led_clock_icons.af: A sun, B moon, C sun & cloud, D moon & cloud, E cloud,
# F fog, G drizzle, H rain, I snow, J thunderstorm.
WEATHER_CODES = (
    (0, "Clear", "AB"), (1, "Mostly clear", "AB"), (2, "Partly cloudy", "CD"),
    (3, "Overcast", "EE"), (48, "Fog", "FF"), (57, "Drizzle", "GG"),
    (67, "Rain", "HH"), (77, "Snow", "II"), (82, "Showers", "HH"),
    (86, "Snow showers", "II"), (99, "Thunderstorm", "JJ"),
)

WEATHER_URL = ("http://api.open-meteo.com/v1/forecast?latitude={}&longitude={}"
               "&current=temperature_2m,weather_code,is_day"
               "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset"
               "&timezone=auto&forecast_days=1").format(LAT, LNG)

# ----------------------------------------------------------------- drawing

current_font = None


def use_font(path, size):
    global current_font
    if current_font != path:
        if vector.set_font(path, size) is False:
            raise RuntimeError(path + " is not a font this firmware can load")
        vector.set_font_letter_spacing(100)
        vector.set_font_word_spacing(100)
        current_font = path
    vector.set_font_size(size)


def text(string, x, baseline, size, max_width, align=0):
    # Draw text in the current font, shrunk if needed to fit max_width.
    # align: 0 left, 1 centred on x, 2 right aligned to x.
    vector.set_font_size(size)
    width = vector.measure_text(string)[2]
    if width > max_width:
        size = int(size * max_width / width)
        vector.set_font_size(size)
        width = vector.measure_text(string)[2]
    vector.text(string, int(x - width * align / 2), int(baseline))


def segments(string, x, top, size, ghost):
    # PicoVector positions text by its baseline, segment fonts are `size` tall.
    use_font(FONT_CLOCK, size)
    y = int(top + size * 127 / 128)
    if GHOST_SEGMENTS:
        display.set_pen(CLOCK_GHOST)
        vector.text(ghost, int(x), y)
    display.set_pen(CLOCK_PEN)
    vector.text(string, int(x), y)


def draw_clock(hour, minute, second):
    display.set_pen(BLACK)
    display.rectangle(0, 0, WIDTH, CLOCK_BOTTOM)

    if TWELVE_HOUR:
        hours = "{:2d}".format(hour % 12 or 12).replace(" ", "!")
    else:
        hours = "{:02d}".format(hour)
    colon = ":" if (not BLINK_COLON or second % 2 == 0) else " "
    clock_width = (4 * DIGIT + NARROW) * CLOCK_SIZE
    seconds_width = 2 * DIGIT * SECONDS_SIZE
    x = (WIDTH - clock_width - seconds_width) / 2

    segments("{}{}{:02d}".format(hours, colon, minute), x, CLOCK_TOP, CLOCK_SIZE, "88:88")
    if SHOW_SECONDS:
        segments("{:02d}".format(second), x + clock_width, CLOCK_TOP + CLOCK_SIZE - SECONDS_SIZE, SECONDS_SIZE, "88")


def draw_info(date):
    display.set_pen(BLACK)
    display.rectangle(0, CLOCK_BOTTOM, WIDTH, HEIGHT - CLOCK_BOTTOM)

    # Row 2: the date, then a weather icon beside the current weather and today's forecast
    use_font(FONT_TEXT, DATE_SIZE)
    display.set_pen(INFO_PEN)
    text(date, WIDTH / 2, DATE_BASELINE, DATE_SIZE, WIDTH - MARGIN * 2, 1)

    icon, now, forecast = weather
    if icon:
        use_font(FONT_ICONS, ICON_SIZE)
        display.set_pen(INFO_PEN)
        vector.text(icon, MARGIN, ICON_TOP + ICON_SIZE)

    use_font(FONT_TEXT, NOW_SIZE)
    room = WIDTH - MARGIN - INFO_LEFT
    display.set_pen(INFO_PEN)
    text(now, INFO_LEFT, NOW_BASELINE, NOW_SIZE, room)
    display.set_pen(INFO_DIM)
    text(forecast, INFO_LEFT, FORECAST_BASELINE, FORECAST_SIZE, room)

    # Row 3: Home Assistant readings, in columns
    if readings:
        column = (WIDTH - MARGIN * 2) / len(readings)
        for i, (label, value) in enumerate(readings):
            x = MARGIN + column * (i + 0.5)
            display.set_pen(POWER_DIM)
            text(label, x, LABEL_BASELINE, LABEL_SIZE, column - 12, 1)
            display.set_pen(POWER_PEN)
            text(value, x, VALUE_BASELINE, VALUE_SIZE, column - 12, 1)
    if status:
        display.set_pen(POWER_DIM)
        text(status, WIDTH / 2, STATUS_BASELINE, STATUS_SIZE, WIDTH - MARGIN * 2, 1)


last_info = None


def draw(now):
    global last_info
    year, month, day, hour, minute, second, weekday = now[:7]
    suffix = "th" if 11 <= day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    date = "{} {}{} {}".format(DAYS[weekday], day, suffix, MONTHS[month - 1])

    # The clock is redrawn every second, the rest only when it changes.
    info = (date, weather, readings, status)
    if info != last_info:
        last_info = info
        draw_info(date)
    draw_clock(hour, minute, second)
    presto.update()
    update_brightness(hour, minute)


def update_brightness(hour, minute):
    # Fade towards the day or night level, a little each second.
    global brightness
    target = BRIGHTNESS_DAY
    if daylight and not daylight[0] <= hour * 60 + minute < daylight[1]:
        target = BRIGHTNESS_NIGHT
    if brightness != target:
        if abs(target - brightness) <= 0.02:
            brightness = target
            print("Brightness now", brightness)
        else:
            brightness += 0.02 if target > brightness else -0.02
        presto.set_backlight(brightness)


def show_message(message):
    print(message)
    display.set_pen(BLACK)
    display.clear()
    display.set_pen(INFO_PEN)
    display.text(message, 10, 10, WIDTH - 20, 3)
    presto.update()


# -------------------------------------------------------------------- data

utc_offset = UTC_OFFSET * 3600
daylight = None                      # (sunrise, sunset) in minutes after midnight
weather = ("", "Weather --", "")     # icon, current conditions, forecast
readings = tuple((label, "--") for label, _ in HA_ITEMS[:3])
status = ""


def get_json(url, headers=None):
    response = None
    try:
        response = requests.get(url, headers=headers or {}, timeout=10)
        if response.status_code == 200:
            return response.json()
        print("HTTP {} from {}".format(response.status_code, url))
    except (OSError, ValueError) as e:
        print("Request to {} failed: {}".format(url, e))
    finally:
        if response:
            response.close()
        gc.collect()
    return None


def update_weather():
    global utc_offset, weather, daylight
    if LAT is None or LNG is None:
        weather = ("", "Weather --", "Set LAT and LNG in secrets.py")
        return
    data = get_json(WEATHER_URL)
    if not data:
        return
    try:
        # Open-Meteo works out the timezone (and daylight saving) for LAT/LNG.
        utc_offset = data["utc_offset_seconds"]
        current = data["current"]
        daily = data["daily"]
        code = current["weather_code"]
        summary, icon = "Code {}".format(code), ""
        for limit, name, icons in WEATHER_CODES:
            if code <= limit:
                summary, icon = name, icons[0 if current["is_day"] else 1]
                break
        forecast = "High {:.0f}°  Low {:.0f}°".format(daily["temperature_2m_max"][0], daily["temperature_2m_min"][0])
        rain = daily["precipitation_probability_max"][0]
        if rain is not None:
            forecast += "  Rain {}%".format(rain)
        weather = (icon, "{:.0f}°C  {}".format(current["temperature_2m"], summary), forecast)
        print("Weather:", weather[1], "/", forecast)
        # Times look like "2026-12-01T07:48", in local time.
        daylight = tuple(int(daily[key][0][11:13]) * 60 + int(daily[key][0][14:16]) for key in ("sunrise", "sunset"))
    except (KeyError, IndexError, TypeError, ValueError) as e:
        print("Unexpected weather data:", e)


def format_reading(state, unit):
    try:
        value = float(state)
    except ValueError:
        return "--" if state in ("unavailable", "unknown", "") else state
    if unit == "W" and abs(value) >= 1000:
        value /= 1000
        unit = "kW"
    if unit == "%":
        return "{:.0f}%".format(value)
    if unit == "W":
        return "{:.0f} W".format(value)
    if unit in ("kW", "kWh"):
        return "{:.2f} {}".format(value, unit)
    return "{:.1f} {}".format(value, unit)


def get_reading(entity_id):
    headers = {"Authorization": "Bearer " + HA_TOKEN, "Content-Type": "application/json"}
    data = get_json("{}/api/states/{}".format(HA_HOST, entity_id), headers)
    if not data:
        return "--"
    return format_reading(data.get("state", ""), data.get("attributes", {}).get("unit_of_measurement") or "")


def update_readings():
    global readings, status
    if not HA_HOST or not HA_TOKEN:
        return
    readings = tuple((label, get_reading(entity_id)) for label, entity_id in HA_ITEMS[:3])
    if HA_STATUS:
        status = "{}: {}".format(HA_STATUS[0], get_reading(HA_STATUS[1]))
    print("Home Assistant:", readings, status)


def sync_time():
    try:
        ntptime.settime()
        return True
    except OSError:
        print("Unable to contact NTP server")
        return False


# --------------------------------------------------------------- main loop

show_message("Connecting...")
try:
    presto.connect()
except (ValueError, ImportError) as e:
    while True:
        show_message(str(e))
        time.sleep(5)

show_message("Getting the time...")
while not sync_time():
    time.sleep(2)

last_ntp = time.time()
last_weather = last_readings = None
last_second = None

while True:
    t = time.time()

    if t != last_second:
        last_second = t
        draw(time.gmtime(t + utc_offset))

        # Fetch new data after drawing, so the clock is never showing a stale second for long.
        if last_weather is None or t - last_weather >= WEATHER_INTERVAL:
            last_weather = t
            update_weather()
        elif last_readings is None or t - last_readings >= HA_INTERVAL:
            last_readings = t
            update_readings()
        elif t - last_ntp >= NTP_INTERVAL:
            last_ntp = t
            sync_time()

    time.sleep(0.02)
