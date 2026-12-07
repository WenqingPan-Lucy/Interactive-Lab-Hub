#!/usr/bin/env python3
"""
Collaborative Color Mixing, the shared screen. Run it on a laptop or on one of the Pis,
then open http://<that machine's address>:8080 in a browser and make it full screen.

    python color_mix_display.py                     # listens on IDD/morinmig/colormix/+
    python color_mix_display.py --team otherteam --port 8080

It subscribes to the three players' topics (see color_mix_pi.py) and shows each
player's color plus the color they make together. The mix is the average of every
player who is holding something up, like shining three colored lights on one spot.
A player who has sent nothing for 3 seconds shows as offline.
"""
import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import paho.mqtt.client as mqtt

BROKER, PORT = "farlab.infosci.cornell.edu", 1883
USER, PASSWORD = "idd", "device@theFarm"
OFFLINE_AFTER = 3.0     # seconds without a message

parser = argparse.ArgumentParser()
parser.add_argument("--team", default="morinmig", help="team name in the MQTT topic")
parser.add_argument("--port", type=int, default=8080, help="web page port")
args = parser.parse_args()
TOPIC = f"IDD/{args.team}/colormix/+"

players = {}            # player number -> latest message plus the time it arrived
lock = threading.Lock()


def on_connect(client, userdata, flags, rc, properties=None):     # works with paho-mqtt 1.x and 2.x
    client.subscribe(TOPIC)
    print(f"connected to {BROKER}, listening on {TOPIC}", flush=True)


def on_message(client, userdata, msg):
    try:
        d = json.loads(msg.payload)
        n = int(d["player"])
    except (ValueError, KeyError, TypeError):
        return
    with lock:
        players[n] = {"r": int(d["r"]), "g": int(d["g"]), "b": int(d["b"]),
                      "present": bool(d.get("present", True)), "seen": time.time()}


def state():
    now, out, active = time.time(), {}, []
    with lock:
        for n in (1, 2, 3):
            p = players.get(n)
            online = p is not None and now - p["seen"] < OFFLINE_AFTER
            holding = online and p["present"]
            out[n] = {"online": online, "holding": holding,
                      **({k: p[k] for k in "rgb"} if online else {})}
            if holding:
                active.append(p)
    mix = None
    if active:
        mix = {k: round(sum(p[k] for p in active) / len(active)) for k in "rgb"}
    return {"players": out, "mix": mix, "count": len(active)}


PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Color Mix</title>
<style>
  body { margin: 0; min-height: 100vh; background: #141418; color: #eee; font: 18px system-ui, sans-serif;
         display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 28px; }
  h1 { margin: 0; font-weight: 600; letter-spacing: .02em; }
  .row { display: flex; align-items: center; justify-content: center; gap: 20px; flex-wrap: wrap; padding: 0 16px; }
  .tile { display: flex; flex-direction: column; align-items: center; gap: 10px; width: 170px; }
  .swatch { width: 150px; height: 150px; border-radius: 50%; background: #2a2a31;
            border: 3px solid #3a3a44; transition: background .15s; }
  .mix .swatch { width: 260px; height: 260px; }
  .mix { width: 290px; }
  .name { font-weight: 600; }
  .info { color: #a7a7b3; font-size: 15px; text-align: center; min-height: 2.6em; }
  .op { font-size: 44px; color: #6b6b78; }
</style></head>
<body>
  <h1>Color Mix</h1>
  <div class="row">
    <div class="tile" id="p1"><div class="swatch"></div><div class="name">Player 1</div><div class="info"></div></div>
    <div class="op">+</div>
    <div class="tile" id="p2"><div class="swatch"></div><div class="name">Player 2</div><div class="info"></div></div>
    <div class="op">+</div>
    <div class="tile" id="p3"><div class="swatch"></div><div class="name">Player 3</div><div class="info"></div></div>
    <div class="op">=</div>
    <div class="tile mix" id="mix"><div class="swatch"></div><div class="name">Mixed color</div><div class="info"></div></div>
  </div>
<script>
const hex = c => "#" + [c.r, c.g, c.b].map(v => v.toString(16).padStart(2, "0")).join("").toUpperCase();
function show(el, color, text) {
  el.querySelector(".swatch").style.background = color ? hex(color) : "#2a2a31";
  el.querySelector(".info").textContent = text;
}
async function tick() {
  try {
    const s = await (await fetch("/state", {cache: "no-store"})).json();
    for (const n of [1, 2, 3]) {
      const p = s.players[n], el = document.getElementById("p" + n);
      if (!p.online) show(el, null, "offline");
      else if (!p.holding) show(el, null, "hold a color up");
      else show(el, p, `${hex(p)}\\nRGB ${p.r}, ${p.g}, ${p.b}`);
    }
    show(document.getElementById("mix"), s.mix,
         s.mix ? `${hex(s.mix)}  (mix of ${s.count})` : "waiting for colors");
  } catch (e) { /* server restarting; try again next tick */ }
}
document.querySelectorAll(".info").forEach(e => e.style.whiteSpace = "pre-line");
setInterval(tick, 150); tick();
</script>
</body></html>"""


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/state":
            body, kind = json.dumps(state()).encode(), "application/json"
        elif self.path == "/":
            body, kind = PAGE.encode(), "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


try:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)   # paho-mqtt 2.x
except AttributeError:
    client = mqtt.Client()                                     # paho-mqtt 1.x (requirements-pi.txt)
client.username_pw_set(USER, PASSWORD)
client.on_connect = on_connect
client.on_message = on_message
client.connect(BROKER, PORT, 60)
client.loop_start()

print(f"shared screen on http://<this machine>:{args.port}  (Ctrl-C to stop)", flush=True)
try:
    ThreadingHTTPServer(("0.0.0.0", args.port), Page).serve_forever()
except KeyboardInterrupt:
    pass
finally:
    client.loop_stop()
    client.disconnect()
