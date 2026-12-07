#!/usr/bin/env python3
"""
Collaborative Color Mixing, the Pi side. Run one copy on each of the three Pis:

    python color_mix_pi.py --player 1          # on the first Pi
    python color_mix_pi.py --player 2          # on the second Pi
    python color_mix_pi.py --player 3          # on the third Pi
    python color_mix_pi.py --player 2 --demo   # no sensor: cycle through colors, for testing

Reads the APDS-9960 color sensor and publishes this player's color about 10 times
a second to IDD/<team>/colormix/player<N>. A player only counts as "holding a color"
when something is close to the sensor (its proximity reading). color_mix_display.py
shows all three players and the color they make together.
"""
import argparse
import colorsys
import json
import time

import paho.mqtt.client as mqtt

BROKER, PORT = "farlab.infosci.cornell.edu", 1883
USER, PASSWORD = "idd", "device@theFarm"

parser = argparse.ArgumentParser()
parser.add_argument("--player", type=int, required=True, choices=[1, 2, 3])
parser.add_argument("--team", default="morinmig", help="team name in the MQTT topic")
parser.add_argument("--demo", action="store_true", help="no sensor: publish a slowly changing color")
parser.add_argument("--min-prox", type=int, default=40,
                    help="how close an object must be to count (APDS proximity, 0-255)")
args = parser.parse_args()
TOPIC = f"IDD/{args.team}/colormix/player{args.player}"


def open_sensor():
    import board
    import busio
    from adafruit_apds9960.apds9960 import APDS9960
    sensor = APDS9960(busio.I2C(board.SCL, board.SDA))
    sensor.enable_proximity = True
    sensor.enable_color = True
    sensor.color_gain = 1                   # 4x (0=1x, 1=4x, 2=16x, 3=64x)
    sensor.color_integration_time = 18      # 18 cycles of 2.78 ms = 50 ms: steadier colors, still 10 updates/s
    return sensor


def to_8bit(r, g, b):
    """Scale the raw 16-bit counts so the strongest channel is 255; this keeps the hue and drops brightness."""
    r, g, b = r * 1.2, g * 1.2, b * 1.7       # same boost as pixel_grid_publisher.py: the sensor under-reports blue
    top = max(r, g, b)
    if top <= 0:
        return 0, 0, 0
    return tuple(int(min(255, v * 255 / top)) for v in (r, g, b))


try:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)   # paho-mqtt 2.x
except AttributeError:
    client = mqtt.Client()                                     # paho-mqtt 1.x (requirements-pi.txt)
client.username_pw_set(USER, PASSWORD)
client.connect(BROKER, PORT, 60)
client.loop_start()

sensor = None if args.demo else open_sensor()
print(f"player {args.player} publishing to {TOPIC} ({'demo colors' if args.demo else 'APDS-9960'}), Ctrl-C to stop")

smooth = None
last_print = 0.0
try:
    while True:
        if sensor:
            r, g, b, _clear = sensor.color_data
            prox = sensor.proximity
            rgb = to_8bit(r, g, b)
            present = prox >= args.min_prox
        else:
            hue = (time.time() / (6 + 5 * args.player)) % 1    # each player drifts at its own speed
            rgb = tuple(int(v * 255) for v in colorsys.hsv_to_rgb(hue, 1, 1))
            prox, present = 255, True
        # a little smoothing so the shared screen does not flicker
        smooth = rgb if smooth is None else tuple(0.6 * s + 0.4 * v for s, v in zip(smooth, rgb))
        r, g, b = (int(v) for v in smooth)
        client.publish(TOPIC, json.dumps({"player": args.player, "r": r, "g": g, "b": b,
                                          "present": present, "prox": prox, "t": round(time.time(), 2)}))
        if time.time() - last_print > 0.5:
            print(f"\rRGB({r:3d},{g:3d},{b:3d})  proximity {prox:3d}  {'holding a color' if present else 'nothing close'}   ",
                  end="", flush=True)
            last_print = time.time()
        time.sleep(0.1)
except KeyboardInterrupt:
    print()
finally:
    client.loop_stop()
    client.disconnect()
