# LED Clock

![The clock showing the time, date, weather and solar readings](screenshot.png)

*Preview rendered on a computer, with sample data.*

A three row display for the [Pimoroni Presto](https://shop.pimoroni.com/products/presto):

1. **Time**, as a seven segment LED clock
2. **Date and weather**, from [Open-Meteo](https://open-meteo.com/) (no API key needed)
3. **Solar, battery and grid power**, from [Home Assistant](https://www.home-assistant.io/), with a small status line underneath

The screen dims between sunset and sunrise, and the clock reconnects by itself if the WiFi drops.

## What you need

- A Presto running Pimoroni's MicroPython firmware (tested with v2.0.0)
- A WiFi connection
- [Thonny](https://thonny.org/) or [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html), to copy files to the Presto
- Optional: Home Assistant, for the bottom row. Without it the readings show `--`

## Install

### 1. Edit `secrets.py`

Add your details to `secrets.py` on your Presto:

```python
WIFI_SSID = "your network"
WIFI_PASSWORD = "your password"

# Location for the weather, time zone and night dimming
LAT = 51.4779
LNG = -0.0015

# Optional, for the bottom row
HA_HOST = "http://192.168.1.24:8123"
HA_TOKEN = "your long-lived access token"
```

- Use an IP address for `HA_HOST`, as `.local` names may not work on the Presto. Reserve that address in your router so it doesn't change.
- Create the token in Home Assistant under your profile -> Security -> Long-lived access tokens.
- Keep your real `secrets.py` out of git.

### 2. Choose your sensors

The defaults at the top of `led_clock.py` are for a Sigenergy system and [Predbat](https://github.com/springfall2008/batpred). Change them to match yours:

```python
HA_ITEMS = (
    ("Solar", "sensor.sigen_plant_pv_power"),
    ("Battery", "sensor.sigen_plant_battery_state_of_charge"),
    ("Grid", "sensor.sigen_plant_grid_active_power"),
)

HA_STATUS = ("Predbat", "predbat.status")    # or None
```

Find entity ids in Home Assistant under Settings -> Devices & services -> Entities. Up to three items fit.

### 3. Copy the files

Copy these to the top level of your Presto's file system:

| File | Purpose |
| --- | --- |
| `led_clock.py` | The clock |
| `DSEG7Classic-Regular.af` | Seven segment font |
| `led_clock_icons.af` | Weather icons |
| `../Roboto-Medium-With-Material-Symbols.af` | Text font, from the `examples` folder |
| `main.py` | Optional: starts the clock on power-up |

With mpremote, from this folder:

```sh
mpremote cp led_clock.py DSEG7Classic-Regular.af led_clock_icons.af ../Roboto-Medium-With-Material-Symbols.af :
```

To start the clock on power-up, also copy `main.py`. **This replaces the Presto's existing `main.py`**, which is normally the app launcher, so back that up first if you want to keep it:

```sh
mpremote cp :main.py main_backup.py
mpremote cp main.py :
```

If you keep the launcher, choose "LED Clock" from its menu instead.

### 4. Restart

Press the reset button. The clock appears once it has connected to WiFi and fetched the time.

## Settings

These are at the top of `led_clock.py`:

| Setting | Default | |
| --- | --- | --- |
| `TWELVE_HOUR` | `False` | 12 hour clock |
| `SHOW_SECONDS` | `True` | Small seconds next to the time |
| `BLINK_COLON` | `True` | Blink the colon each second |
| `GHOST_SEGMENTS` | `True` | Faintly show unlit segments |
| `BRIGHTNESS_DAY` | `0.6` | Screen brightness, 0.0 to 1.0 |
| `BRIGHTNESS_NIGHT` | `0.2` | Brightness between sunset and sunrise |
| `WEATHER_INTERVAL` | 15 minutes | Time between weather updates |
| `HA_INTERVAL` | 30 seconds | Time between Home Assistant updates |
| `CLOCK_COLOUR`, `INFO_COLOUR`, `POWER_COLOUR` | red, amber, green | Colour of each row, as (red, green, blue) |

## Troubleshooting

| You see | Try |
| --- | --- |
| "Offline, reconnecting..." | The WiFi has dropped. It retries every 30 seconds. If it happens often, move the Presto closer to your router |
| "No answer from Home Assistant" | Check Home Assistant is running and `HA_HOST` is right |
| `--` for all readings, without either message above | Check `HA_HOST` and `HA_TOKEN` are set in `secrets.py`, and that the token is valid |
| `--` for one reading | Check its entity id, and that the sensor is available in Home Assistant |
| Dimmed weather | It is out of date: the Presto is offline, or hasn't had an update for 45 minutes |
| "Set LAT and LNG in secrets.py" | Add your location to `secrets.py` |
| Stuck on "Connecting..." | Check `WIFI_SSID` and `WIFI_PASSWORD` |
| Presto freezes while copying files | This can happen if the clock was running. Press reset and try again |

The clock also logs its WiFi signal strength, updates and errors over USB, which you can read in Thonny or with `mpremote`.

## Credits

- Seven segment font: [DSEG](https://github.com/keshikan/DSEG) by keshikan, under the SIL Open Font License 1.1 (see `DSEG-LICENSE.txt`)
- Weather data: [Open-Meteo](https://open-meteo.com/)
