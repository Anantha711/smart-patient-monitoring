"""
SMART HEALTHCARE - Patient Monitoring Dashboard (Python)
=========================================================
Reads live sensor data from the Arduino over USB and shows it on a
live dashboard in your web browser.

Setup (one time):
    pip install pyserial

Run:
    python smart_patient_dashboard.py              -> finds the Arduino automatically
    python smart_patient_dashboard.py --port COM3  -> use a specific port
    python smart_patient_dashboard.py --baud 115200
    python smart_patient_dashboard.py --demo       -> simulated data, no Arduino needed
    python smart_patient_dashboard.py --list       -> show available ports

The Arduino should print one line per reading, for example:
    Temp:28.70,Humidity:64.00,Bed:207.93,Door:294.47,Gas:121,Sound:459,Emergency:0

Close the Arduino IDE Serial Monitor before running (only one program can use the port).
Author: Anantha Lakshmi K
"""
import argparse
import json
import math
import queue
import random
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
DEFAULT_PORT_HTTP = 8000

# --------------------------------------------------------------------------
# Shared state: every browser tab gets its own queue of messages
# --------------------------------------------------------------------------
clients = []
clients_lock = threading.Lock()
status = {"type": "status", "connected": False, "demo": False, "port": None}


def broadcast(msg):
    data = json.dumps(msg)
    with clients_lock:
        for q in list(clients):
            try:
                q.put_nowait(data)
            except queue.Full:
                pass


def set_status(**kw):
    status.update(kw)
    broadcast(status)


# --------------------------------------------------------------------------
# Serial reader (Arduino over USB)
# --------------------------------------------------------------------------
def candidate_ports():
    """Likely Arduino ports first. Bluetooth COM ports (e.g. a paired ESP32) are skipped."""
    from serial.tools import list_ports
    ports = [p for p in list_ports.comports()
             if "bluetooth" not in f"{p.description} {p.hwid}".lower()]
    keywords = ("arduino", "ch340", "ch341", "usb serial", "usb-serial", "cp210", "ftdi", "wch", "usb")
    def score(p):
        text = f"{p.description} {p.manufacturer or ''} {p.hwid}".lower()
        return 0 if any(k in text for k in keywords) else 1
    return [p.device for p in sorted(ports, key=score)]


def print_ports():
    try:
        from serial.tools import list_ports
        ports = list(list_ports.comports())
        print("  Serial ports found:" if ports else "  No serial ports found - is the Arduino plugged in?")
        for p in ports:
            print(f"    {p.device:10}  {p.description}")
    except ImportError:
        pass


def serial_worker(port_name, baud):
    try:
        import serial
    except ImportError:
        print("\n[!] pyserial is not installed. Run:  pip install pyserial\n")
        return
    print_ports()
    tried = 0
    while True:
        ports = [port_name] if port_name else candidate_ports()
        if not ports:
            print("[..] No Arduino found. Plug it in - retrying in 3 s")
            set_status(connected=False, port=None)
            time.sleep(3)
            continue
        port = ports[tried % len(ports)]
        try:
            with serial.Serial(port, baud, timeout=1) as ser:
                print(f"[..] Opened {port} @ {baud} baud - waiting for data...")
                last_data = time.time()
                got_data = False
                while True:
                    raw = ser.readline()
                    if raw:
                        line = raw.decode("utf-8", errors="ignore").strip()
                        if line:
                            if not got_data:
                                got_data = True
                                print(f"[OK] Receiving data from Arduino on {port}")
                                set_status(connected=True, port=port)
                            last_data = time.time()
                            print("   ", line)
                            broadcast({"type": "line", "line": line})
                    elif time.time() - last_data > 8:
                        print(f"[!] No data from {port} for 8 s.")
                        print("    Check: correct port? baud rate matches Serial.begin()? Arduino code uploaded?")
                        set_status(connected=False, port=None)
                        tried += 1
                        break
        except Exception as e:
            msg = str(e)
            if "denied" in msg.lower() or "busy" in msg.lower():
                print(f"[!] {port} is busy - close the Arduino IDE Serial Monitor (and any other program using it).")
            else:
                print(f"[!] Could not open {port}: {msg}")
            set_status(connected=False, port=None)
            tried += 1
            time.sleep(3)


# --------------------------------------------------------------------------
# Demo data (no Arduino needed)
# --------------------------------------------------------------------------
def demo_worker():
    set_status(demo=True, connected=False, port=None)
    tick = 0
    while True:
        tick += 1
        emg = 1 if 30 <= tick % 40 < 34 else 0
        bed = 22 + random.random() * 4 if tick % 60 < 40 else 180 + random.random() * 20
        door = 45 + random.random() * 20 if tick % 25 < 3 else 290 + random.random() * 8
        gas = round(120 + math.sin(tick / 7) * 15 + random.random() * 8 + (280 if tick % 50 > 44 else 0))
        sound = round(440 + random.random() * 60 + (300 if tick % 33 < 2 else 0))
        temp = 28.4 + math.sin(tick / 9) * 0.6 + random.random() * 0.2
        hum = 64 + math.sin(tick / 13) * 3
        line = (f"Temp:{temp:.2f},Humidity:{hum:.2f},Bed:{bed:.2f},Door:{door:.2f},"
                f"Gas:{gas},Sound:{sound},Emergency:{emg}")
        broadcast({"type": "line", "line": line})
        time.sleep(1.2)


# --------------------------------------------------------------------------
# Web server: serves the dashboard page and a live data stream
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # keep the console clean

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = DASHBOARD_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = queue.Queue(maxsize=500)
            with clients_lock:
                clients.append(q)
            try:
                self.wfile.write(f"data: {json.dumps(status)}\n\n".encode())
                self.wfile.flush()
                while True:
                    try:
                        data = q.get(timeout=15)
                        self.wfile.write(f"data: {data}\n\n".encode())
                    except queue.Empty:
                        self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            finally:
                with clients_lock:
                    if q in clients:
                        clients.remove(q)
        else:
            self.send_error(404)


def main():
    ap = argparse.ArgumentParser(description="Smart Patient Monitoring Dashboard")
    ap.add_argument("--port", help="Serial port, e.g. COM3 or /dev/ttyUSB0 (auto-detect if omitted)")
    ap.add_argument("--baud", type=int, default=9600, help="Baud rate - must match Serial.begin() (default 9600)")
    ap.add_argument("--demo", action="store_true", help="Run with simulated data")
    ap.add_argument("--list", action="store_true", help="List serial ports and exit")
    ap.add_argument("--http", type=int, default=DEFAULT_PORT_HTTP, help="Dashboard web port (default 8000)")
    ap.add_argument("--no-browser", action="store_true", help="Don't open the browser automatically")
    args = ap.parse_args()

    if args.list:
        from serial.tools import list_ports
        for p in list_ports.comports():
            print(f"{p.device:12}  {p.description}")
        return

    worker = demo_worker if args.demo else (lambda: serial_worker(args.port, args.baud))
    threading.Thread(target=worker, daemon=True).start()

    server = ThreadingHTTPServer((HOST, args.http), Handler)
    server.daemon_threads = True
    url = f"http://{HOST}:{args.http}"
    print("=" * 56)
    print("  SMART HEALTHCARE - Patient Monitoring Dashboard")
    print(f"  Open: {url}")
    print("  Press Ctrl+C to stop")
    print("=" * 56)
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


# --------------------------------------------------------------------------
# Dashboard page (HTML + CSS + JavaScript)
# --------------------------------------------------------------------------
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Smart Patient Monitoring System</title>
<style>
:root{
  --bg:#060a14; --card:rgba(18,26,46,.72); --card2:rgba(26,36,62,.6); --line:rgba(255,255,255,.08);
  --text:#e9eefc; --muted:#8a96b6;
  --ok:#22d3a6; --warn:#fbbf24; --bad:#ff4d6d; --info:#38bdf8;
}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:"Segoe UI",Inter,system-ui,-apple-system,Roboto,Arial,sans-serif;background:var(--bg);color:var(--text);min-height:100vh}
body::before{content:"";position:fixed;inset:0;z-index:-1;background:
  radial-gradient(900px 520px at 5% -10%,rgba(56,189,248,.20),transparent 60%),
  radial-gradient(800px 520px at 100% 0%,rgba(167,139,250,.18),transparent 60%),
  radial-gradient(800px 500px at 50% 120%,rgba(34,211,166,.13),transparent 60%)}
.wrap{max-width:1440px;margin:0 auto;padding:22px 26px 28px}

/* Header */
header{display:flex;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:20px}
.logo{width:52px;height:52px;border-radius:16px;background:linear-gradient(135deg,#38bdf8,#22d3a6);display:grid;place-items:center;box-shadow:0 0 32px rgba(56,189,248,.45)}
.logo svg{width:30px;height:30px}
h1{font-size:26px;font-weight:800;letter-spacing:.4px}
h1 span{background:linear-gradient(90deg,#38bdf8,#22d3a6);-webkit-background-clip:text;background-clip:text;color:transparent}
.sub{font-size:11.5px;color:var(--muted);letter-spacing:2px;text-transform:uppercase;margin-top:3px}
.spacer{flex:1}
.clock{text-align:right;margin-right:6px}
.clock .t{font-size:24px;font-weight:700;font-variant-numeric:tabular-nums}
.clock .d{font-size:12px;color:var(--muted)}
.conn{display:inline-flex;align-items:center;gap:8px;font-size:11.5px;font-weight:800;letter-spacing:1.2px;padding:9px 14px;border-radius:999px;background:rgba(255,77,109,.12);color:var(--bad);border:1px solid rgba(255,77,109,.25)}
.conn.on{background:rgba(34,211,166,.12);color:var(--ok);border-color:rgba(34,211,166,.3)}
.conn.demo{background:rgba(251,191,36,.12);color:var(--warn);border-color:rgba(251,191,36,.3)}
.dot{width:8px;height:8px;border-radius:50%;background:currentColor;box-shadow:0 0 10px currentColor;animation:blink 1.6s infinite}
@keyframes blink{50%{opacity:.3}}
.btn{border:1px solid var(--line);background:rgba(255,255,255,.05);color:var(--text);padding:10px 15px;border-radius:12px;font-weight:650;cursor:pointer;font-size:13px;display:inline-flex;align-items:center;gap:7px;transition:.2s;font-family:inherit}
.btn:hover{background:rgba(255,255,255,.11);transform:translateY(-1px)}
.btn.primary{background:linear-gradient(135deg,#38bdf8,#22d3a6);color:#03121c;border:none;box-shadow:0 6px 22px rgba(56,189,248,.3)}
select.btn{padding:10px 10px}
select.btn option{background:#121a2e}

/* Layout */
.layout{display:grid;grid-template-columns:1fr 340px;gap:18px}
@media(max-width:1150px){.layout{grid-template-columns:1fr}}
.glass{background:var(--card);border:1px solid var(--line);border-radius:20px;backdrop-filter:blur(14px);box-shadow:0 10px 40px rgba(0,0,0,.35)}

/* Status strip */
.strip{display:grid;grid-template-columns:1.5fr 1fr 1fr 1fr;gap:14px;margin-bottom:18px}
@media(max-width:900px){.strip{grid-template-columns:1fr 1fr}}
.tile{padding:16px 18px;display:flex;align-items:center;gap:14px}
.tile .ti{width:46px;height:46px;border-radius:14px;display:grid;place-items:center;font-size:22px;background:var(--card2);flex-shrink:0}
.tile .tl{font-size:11px;color:var(--muted);letter-spacing:1.4px;text-transform:uppercase}
.tile .tv{font-size:18px;font-weight:800;margin-top:3px}
.tile.overall .tv{font-size:20px}
.tile.ok .ti{background:rgba(34,211,166,.15)} .tile.ok .tv{color:var(--ok)}
.tile.warn .ti{background:rgba(251,191,36,.15)} .tile.warn .tv{color:var(--warn)}
.tile.bad .ti{background:rgba(255,77,109,.18)} .tile.bad .tv{color:var(--bad)}
.tile.bad{animation:glowbad 1s infinite alternate}
@keyframes glowbad{to{box-shadow:0 0 30px rgba(255,77,109,.45);border-color:rgba(255,77,109,.6)}}

/* Sensor cards */
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
@media(max-width:1300px){.grid{grid-template-columns:repeat(3,1fr)}}
@media(max-width:800px){.grid{grid-template-columns:repeat(2,1fr)}}
.card{padding:16px 16px 12px;position:relative;overflow:hidden;transition:.3s}
.card::after{content:"";position:absolute;top:0;left:0;right:0;height:3px;background:var(--c);opacity:.9;box-shadow:0 0 16px var(--c)}
.card:hover{transform:translateY(-3px);border-color:color-mix(in srgb,var(--c) 45%,transparent)}
.ch{display:flex;align-items:center;gap:10px}
.ic{width:36px;height:36px;border-radius:11px;display:grid;place-items:center;font-size:18px;background:color-mix(in srgb,var(--c) 16%,transparent)}
.cn{font-size:12px;font-weight:700;letter-spacing:1.1px;text-transform:uppercase;color:#c9d3ee}
.chip{margin-left:auto;font-size:10.5px;font-weight:800;letter-spacing:.8px;padding:4px 9px;border-radius:999px;text-transform:uppercase;white-space:nowrap}
.chip.ok{background:rgba(34,211,166,.14);color:var(--ok)}
.chip.warn{background:rgba(251,191,36,.15);color:var(--warn)}
.chip.bad{background:rgba(255,77,109,.18);color:var(--bad)}
.chip.info{background:rgba(56,189,248,.14);color:var(--info)}
.chip.idle{background:rgba(255,255,255,.07);color:var(--muted)}
.gauge{position:relative;width:150px;height:150px;margin:8px auto 0}
.gauge svg{width:100%;height:100%;transform:rotate(135deg)}
.gauge circle{fill:none;stroke-width:10;stroke-linecap:round}
.gauge .trk{stroke:rgba(255,255,255,.07)}
.gauge .arc{stroke:var(--c);filter:drop-shadow(0 0 6px var(--c));transition:stroke-dasharray .8s cubic-bezier(.2,.8,.2,1)}
.val{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center}
.val b{font-size:28px;font-weight:800;font-variant-numeric:tabular-nums}
.val small{font-size:12px;color:var(--muted);margin-top:2px}
.mm{display:flex;justify-content:space-between;font-size:11px;color:var(--muted);margin:-8px 6px 6px}
.spark{width:100%;height:42px;display:block}

/* Emergency card */
.card.emg{grid-column:span 2}
@media(max-width:1300px){.card.emg{grid-column:span 3}}
@media(max-width:800px){.card.emg{grid-column:span 2}}
.card.emg .big{height:150px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;margin-top:8px}
.sos{width:92px;height:92px;border-radius:50%;display:grid;place-items:center;font-size:20px;font-weight:900;letter-spacing:1px;background:radial-gradient(circle at 35% 30%,#2ee6b6,#0f8f72);box-shadow:0 0 0 8px rgba(34,211,166,.12),0 0 30px rgba(34,211,166,.35);color:#04241c}
.card.emg.active{border-color:rgba(255,77,109,.7);animation:glowbad .6s infinite alternate}
.card.emg.active .sos{background:radial-gradient(circle at 35% 30%,#ff7a90,#c3133a);color:#fff;box-shadow:0 0 0 10px rgba(255,77,109,.18),0 0 40px rgba(255,77,109,.7);animation:beat .6s infinite}
@keyframes beat{50%{transform:scale(1.08)}}
.emgtxt{font-size:13px;font-weight:700;letter-spacing:1px;color:var(--muted)}

/* Sidebar */
.side{display:flex;flex-direction:column;gap:18px}
.panel{padding:18px}
.ph{display:flex;align-items:center;gap:10px;margin-bottom:14px}
.ph h3{font-size:13px;letter-spacing:1.5px;text-transform:uppercase;color:#c9d3ee}
.ph .cnt{margin-left:auto;font-size:11px;color:var(--muted)}
.patient{display:flex;gap:14px;align-items:center}
.avatar{width:58px;height:58px;border-radius:18px;background:linear-gradient(135deg,#a78bfa,#38bdf8);display:grid;place-items:center;font-size:26px;flex-shrink:0}
.pname{font-size:17px;font-weight:800;outline:none;border-radius:6px}
.pmeta{font-size:12.5px;color:var(--muted);margin-top:4px;outline:none}
[contenteditable]:focus{background:rgba(255,255,255,.06)}
.pstats{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-top:14px}
.ps{background:var(--card2);border-radius:12px;padding:9px 10px;text-align:center}
.ps b{display:block;font-size:15px;font-variant-numeric:tabular-nums}
.ps span{font-size:10px;color:var(--muted);letter-spacing:1px;text-transform:uppercase}

/* Room view */
.room{position:relative;height:170px;border-radius:14px;background:linear-gradient(180deg,rgba(255,255,255,.03),rgba(255,255,255,.01));border:1px dashed rgba(255,255,255,.1);overflow:hidden}
.room svg{width:100%;height:100%}
.bedfill{transition:.4s}
.doorfill{transition:.4s}
.legend{display:flex;justify-content:space-between;margin-top:10px;font-size:12px}
.legend div{display:flex;align-items:center;gap:6px;color:var(--muted)}
.legend b{color:var(--text)}

/* Log */
.log{max-height:300px;overflow:auto;display:flex;flex-direction:column;gap:8px;padding-right:4px}
.log::-webkit-scrollbar{width:6px}.log::-webkit-scrollbar-thumb{background:rgba(255,255,255,.12);border-radius:3px}
.ev{display:flex;gap:10px;align-items:flex-start;font-size:12.5px;padding:9px 10px;border-radius:12px;background:var(--card2);border-left:3px solid var(--muted);animation:slide .35s}
.ev.ok{border-color:var(--ok)}.ev.warn{border-color:var(--warn)}.ev.bad{border-color:var(--bad)}.ev.info{border-color:var(--info)}
.ev time{color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.empty{font-size:12.5px;color:var(--muted);text-align:center;padding:16px}
@keyframes slide{from{opacity:0;transform:translateX(10px)}}

footer{text-align:center;font-size:11.5px;color:var(--muted);letter-spacing:1.5px;margin-top:20px;text-transform:uppercase}

/* Emergency overlay */
#alarm{position:fixed;inset:0;display:none;z-index:50;align-items:flex-start;justify-content:center;padding-top:40px;pointer-events:none}
#alarm.show{display:flex}
#alarm::before{content:"";position:absolute;inset:0;box-shadow:inset 0 0 0 6px rgba(255,77,109,.9),inset 0 0 120px rgba(255,77,109,.5);animation:flash .7s infinite alternate}
@keyframes flash{from{opacity:.35}to{opacity:1}}
.alarmbox{pointer-events:auto;position:relative;background:linear-gradient(135deg,#ff4d6d,#c3133a);color:#fff;border-radius:20px;padding:18px 24px;display:flex;align-items:center;gap:18px;box-shadow:0 20px 60px rgba(255,77,109,.55)}
.alarmbox .ai{font-size:36px;animation:beat .6s infinite}
.alarmbox h2{font-size:20px;letter-spacing:1px}
.alarmbox p{font-size:13px;opacity:.9;margin-top:2px}
.alarmbox .btn{background:#fff;color:#c3133a;border:none}

/* Settings modal */
#settings{position:fixed;inset:0;background:rgba(3,6,14,.7);backdrop-filter:blur(6px);display:none;align-items:center;justify-content:center;z-index:60}
#settings.show{display:flex}
.modal{width:min(560px,92vw);padding:22px}
.modal h3{font-size:16px;margin-bottom:4px}
.modal .hint{font-size:12px;color:var(--muted);margin-bottom:16px}
.fields{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.fields label{font-size:11.5px;color:var(--muted);display:flex;flex-direction:column;gap:5px}
.fields input{background:var(--card2);border:1px solid var(--line);border-radius:10px;padding:9px 10px;color:var(--text);font-size:14px;font-family:inherit}
.mfoot{display:flex;justify-content:flex-end;gap:10px;margin-top:18px}

#toast{position:fixed;bottom:22px;left:50%;transform:translateX(-50%) translateY(20px);background:#1b2541;border:1px solid var(--line);padding:12px 18px;border-radius:12px;font-size:13px;opacity:0;transition:.3s;z-index:70}
#toast.show{opacity:1;transform:translateX(-50%) translateY(0)}
</style>
</head>
<body>
<div class="wrap">

  <header>
    <div class="logo"><svg viewBox="0 0 24 24" fill="none" stroke="#04131d" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l2-5 4 10 2-5h6"/></svg></div>
    <div>
      <h1>SMART <span>HEALTHCARE</span></h1>
      <div class="sub">Patient Monitoring System · Live Dashboard</div>
    </div>
    <div class="spacer"></div>
    <div class="clock"><div class="t" id="clk">--:--:--</div><div class="d" id="dt">--</div></div>
    <span class="conn" id="conn"><span class="dot"></span><span id="connTxt">DISCONNECTED</span></span>
    <button class="btn" id="csvBtn" title="Download recorded data">⬇ CSV</button>
    <button class="btn" id="setBtn" title="Alert thresholds">⚙</button>
  </header>

  <div class="layout">
    <main>
      <div class="strip">
        <div class="glass tile overall ok" id="tOverall"><div class="ti">🛡️</div><div><div class="tl">Overall Status</div><div class="tv" id="vOverall">Waiting for data</div></div></div>
        <div class="glass tile" id="tBed"><div class="ti">🛏️</div><div><div class="tl">Patient</div><div class="tv" id="vBed">--</div></div></div>
        <div class="glass tile" id="tDoor"><div class="ti">🚪</div><div><div class="tl">Door</div><div class="tv" id="vDoor">--</div></div></div>
        <div class="glass tile" id="tAir"><div class="ti">🌬️</div><div><div class="tl">Room Air</div><div class="tv" id="vAir">--</div></div></div>
      </div>
      <div class="grid" id="grid"></div>
    </main>

    <aside class="side">
      <div class="glass panel">
        <div class="ph"><h3>Patient</h3><span class="cnt">click to edit</span></div>
        <div class="patient">
          <div class="avatar">🧑‍⚕️</div>
          <div>
            <div class="pname" id="pName" contenteditable="true" spellcheck="false">Patient Name</div>
            <div class="pmeta" id="pMeta" contenteditable="true" spellcheck="false">Room 101 · Bed A</div>
          </div>
        </div>
        <div class="pstats">
          <div class="ps"><b id="sUp">00:00</b><span>Uptime</span></div>
          <div class="ps"><b id="sCnt">0</b><span>Readings</span></div>
          <div class="ps"><b id="sAl">0</b><span>Alerts</span></div>
        </div>
      </div>

      <div class="glass panel">
        <div class="ph"><h3>Room View</h3><span class="cnt" id="lastUpd">no data yet</span></div>
        <div class="room">
          <svg viewBox="0 0 300 170">
            <!-- walls -->
            <rect x="12" y="12" width="276" height="146" rx="10" fill="none" stroke="rgba(255,255,255,.12)" stroke-width="2"/>
            <!-- door -->
            <g id="doorG">
              <rect x="236" y="120" width="40" height="38" fill="none"/>
              <path id="doorPath" class="doorfill" d="M240 158 L240 118 L276 118" fill="none" stroke="#60a5fa" stroke-width="4" stroke-linecap="round"/>
              <path id="doorWave" d="M226 132 q-8 6 0 12 M218 128 q-14 10 0 20" fill="none" stroke="#60a5fa" stroke-width="2.4" stroke-linecap="round" opacity="0"/>
              <text x="256" y="110" fill="#8a96b6" font-size="10" text-anchor="middle">DOOR</text>
            </g>
            <!-- bed -->
            <g>
              <rect x="36" y="40" width="130" height="78" rx="12" fill="rgba(255,255,255,.04)" stroke="rgba(255,255,255,.18)" stroke-width="2"/>
              <rect x="44" y="50" width="30" height="58" rx="8" fill="rgba(255,255,255,.12)"/>
              <g id="patientG" class="bedfill">
                <circle cx="92" cy="79" r="11" fill="#22d3a6"/>
                <rect x="106" y="66" width="52" height="26" rx="12" fill="#22d3a6" opacity=".75"/>
              </g>
              <text x="101" y="134" fill="#8a96b6" font-size="10" text-anchor="middle">BED</text>
            </g>
            <!-- sensors -->
            <circle cx="166" cy="30" r="4" fill="#22d3a6"><animate attributeName="opacity" values="1;.2;1" dur="1.6s" repeatCount="indefinite"/></circle>
            <circle cx="282" cy="96" r="4" fill="#60a5fa"><animate attributeName="opacity" values="1;.2;1" dur="1.6s" repeatCount="indefinite"/></circle>
          </svg>
        </div>
        <div class="legend">
          <div>Bed: <b id="lgBed">--</b></div>
          <div>Door: <b id="lgDoor">--</b></div>
        </div>
      </div>

      <div class="glass panel">
        <div class="ph"><h3>Event Log</h3><span class="cnt" id="evCnt">0 events</span></div>
        <div class="log" id="log"><div class="empty">Events will appear here</div></div>
      </div>
    </aside>
  </div>

  <footer>Biomedical Engineering · Smart Patient Care Prototype</footer>
</div>

<div id="alarm">
  <div class="alarmbox">
    <div class="ai">🚨</div>
    <div><h2>EMERGENCY ALERT</h2><p id="alarmTxt">Patient pressed the emergency button</p></div>
    <button class="btn" id="ackBtn">Acknowledge</button>
  </div>
</div>

<div id="settings">
  <div class="glass modal">
    <h3>⚙ Alert Thresholds</h3>
    <div class="hint">Adjust these to match how your sensors are placed. Saved in this browser.</div>
    <div class="fields" id="fields"></div>
    <div class="mfoot">
      <button class="btn" id="setReset">Reset</button>
      <button class="btn primary" id="setSave">Save</button>
    </div>
  </div>
</div>

<div id="toast"></div>

<script>
/* ===================== CONFIG ===================== */
const DEFAULTS = {
  tempLow:18, tempHigh:35,
  humLow:25,  humHigh:75,
  gasWarn:300, gasDanger:500,
  soundWarn:600, soundDanger:800,
  bedInBelow:50,      // patient is "in bed" when bed distance is BELOW this (cm)
  doorNearBelow:100   // "movement at door" when door distance is BELOW this (cm)
};
const LABELS = {
  tempLow:'Temperature low (°C)', tempHigh:'Temperature high (°C)',
  humLow:'Humidity low (%)', humHigh:'Humidity high (%)',
  gasWarn:'Gas warning level', gasDanger:'Gas danger level',
  soundWarn:'Sound warning level', soundDanger:'Sound danger level',
  bedInBelow:'Patient in bed if bed distance < (cm)', doorNearBelow:'Door movement if distance < (cm)'
};
let S = {...DEFAULTS};
try{ Object.assign(S, JSON.parse(localStorage.getItem('spm-settings')||'{}')); }catch(e){}

const SENSORS = [
  {id:'temp',  name:'Temperature',  unit:'°C', min:0, max:50,   c:'#38bdf8', icon:'🌡️', dec:1},
  {id:'hum',   name:'Humidity',     unit:'%',  min:0, max:100,  c:'#a78bfa', icon:'💧', dec:1},
  {id:'gas',   name:'Gas Level',    unit:'level', min:0, max:1023, c:'#f472b6', icon:'💨', dec:0},
  {id:'sound', name:'Sound Level',  unit:'level', min:0, max:1023, c:'#fbbf24', icon:'🔊', dec:0},
  {id:'bed',   name:'Bed Distance', unit:'cm', min:0, max:400,  c:'#22d3a6', icon:'🛏️', dec:1},
  {id:'door',  name:'Door Distance',unit:'cm', min:0, max:400,  c:'#60a5fa', icon:'🚪', dec:1},
];
// Keys accepted from the Arduino line, e.g. "Temp:28.7,Humidity:64,Bed:207.9,Door:294.4,Gas:121,Sound:459,Emergency:0"
const KEYMAP = {temp:'temp',temperature:'temp',t:'temp',hum:'hum',humidity:'hum',h:'hum',bed:'bed',door:'door',
  gas:'gas',smoke:'gas',sound:'sound',noise:'sound',emergency:'emg',emg:'emg',button:'emg'};

/* ===================== BUILD CARDS ===================== */
const R = 58, C = 2*Math.PI*R, ARC = C*0.75;
const grid = document.getElementById('grid');
const hist = {}; const cards = {};
SENSORS.forEach(s=>{
  hist[s.id] = [];
  const el = document.createElement('div');
  el.className = 'glass card'; el.style.setProperty('--c', s.c);
  el.innerHTML = `
    <div class="ch"><div class="ic">${s.icon}</div><div class="cn">${s.name}</div><span class="chip idle">No data</span></div>
    <div class="gauge"><svg viewBox="0 0 140 140">
      <circle class="trk" cx="70" cy="70" r="${R}" stroke-dasharray="${ARC} ${C}"/>
      <circle class="arc" cx="70" cy="70" r="${R}" stroke-dasharray="0 ${C}"/></svg>
      <div class="val"><b>--</b><small>${s.unit}</small></div></div>
    <div class="mm"><span>${s.min}</span><span>${s.max}</span></div>
    <canvas class="spark"></canvas>`;
  grid.appendChild(el);
  cards[s.id] = {el, arc:el.querySelector('.arc'), val:el.querySelector('.val b'), chip:el.querySelector('.chip'), spark:el.querySelector('.spark')};
});
// Emergency card
const emgCard = document.createElement('div');
emgCard.className = 'glass card emg'; emgCard.style.setProperty('--c','#ff4d6d');
emgCard.innerHTML = `<div class="ch"><div class="ic">🚨</div><div class="cn">Emergency</div><span class="chip idle">No data</span></div>
  <div class="big"><div class="sos">SOS</div><div class="emgtxt">Button not pressed</div></div>`;
grid.appendChild(emgCard);
const emgChip = emgCard.querySelector('.chip'), emgTxt = emgCard.querySelector('.emgtxt');

/* ===================== STATE ===================== */
const state = {}; let readings = 0, alerts = 0, startT = Date.now(), lastData = 0;
let prev = {bedIn:null, doorMove:null, emg:0, status:{}};
const rec = [];

/* ===================== HELPERS ===================== */
const $ = id => document.getElementById(id);
const fmtT = d => d.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit',second:'2-digit'});
function toast(msg){ const t=$('toast'); t.textContent=msg; t.classList.add('show'); clearTimeout(t._h); t._h=setTimeout(()=>t.classList.remove('show'),3000); }
function setChip(el, cls, txt){ el.className='chip '+cls; el.textContent=txt; }
function logEv(cls, msg){
  const log=$('log'); if(log.querySelector('.empty')) log.innerHTML='';
  const d=document.createElement('div'); d.className='ev '+cls;
  d.innerHTML=`<time>${fmtT(new Date())}</time><span>${msg}</span>`;
  log.prepend(d); while(log.children.length>60) log.lastChild.remove();
  $('evCnt').textContent = log.children.length+' events';
}

function statusOf(id, v){
  if(v==null || typeof v!=='number' || isNaN(v)) return ['idle','No data'];
  switch(id){
    case 'temp': return v>S.tempHigh?['bad','Too hot']:v<S.tempLow?['warn','Too cold']:['ok','Normal'];
    case 'hum':  return v>S.humHigh?['warn','Humid']:v<S.humLow?['warn','Dry']:['ok','Normal'];
    case 'gas':  return v>=S.gasDanger?['bad','Danger']:v>=S.gasWarn?['warn','Elevated']:['ok','Clean air'];
    case 'sound':return v>=S.soundDanger?['bad','Very loud']:v>=S.soundWarn?['warn','Noisy']:['ok','Quiet'];
    case 'bed':  return v<=0?['warn','No echo']:v<S.bedInBelow?['ok','In bed']:['warn','Out of bed'];
    case 'door': return v<=0?['warn','No echo']:v<S.doorNearBelow?['info','Movement']:['ok','Clear'];
  }
  return ['ok','Normal'];
}

function drawSpark(s){
  const cv=cards[s.id].spark, h=hist[s.id]; const dpr=window.devicePixelRatio||1;
  const w=cv.clientWidth, hh=cv.clientHeight; if(!w) return;
  cv.width=w*dpr; cv.height=hh*dpr; const g=cv.getContext('2d'); g.scale(dpr,dpr);
  if(h.length<2) return;
  let lo=Math.min(...h), hi=Math.max(...h); if(hi-lo<1e-6){hi+=1;lo-=1;}
  const pts=h.map((v,i)=>[i/(h.length-1)*w, hh-4-(v-lo)/(hi-lo)*(hh-10)]);
  const grad=g.createLinearGradient(0,0,0,hh); grad.addColorStop(0,s.c+'55'); grad.addColorStop(1,s.c+'00');
  g.beginPath(); g.moveTo(pts[0][0],hh); pts.forEach(p=>g.lineTo(p[0],p[1])); g.lineTo(w,hh); g.closePath(); g.fillStyle=grad; g.fill();
  g.beginPath(); pts.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])); g.strokeStyle=s.c; g.lineWidth=2; g.lineJoin='round'; g.stroke();
  const l=pts[pts.length-1]; g.beginPath(); g.arc(l[0]-2,l[1],3,0,7); g.fillStyle='#fff'; g.fill();
}

/* ===================== UPDATE ===================== */
function update(d){
  Object.assign(state, d); readings++; lastData=Date.now();
  const row={time:new Date().toISOString()};
  SENSORS.forEach(s=>{
    const v=state[s.id]; const c=cards[s.id];
    if(!(s.id in d)) return;
    row[s.id]=v;
    const isNum = typeof v==='number' && !isNaN(v);
    const noEcho = (s.id==='bed'||s.id==='door') && (!isNum || v<=0);
    c.val.textContent = noEcho ? 'NO ECHO' : isNum ? v.toFixed(s.dec) : String(v);
    c.val.style.fontSize = noEcho ? '20px' : '';
    const frac = isNum && !noEcho ? Math.max(0,Math.min(1,(v-s.min)/(s.max-s.min))) : 0;
    c.arc.setAttribute('stroke-dasharray', `${ARC*frac} ${C}`);
    const [cls,txt]=statusOf(s.id, noEcho?0:v); setChip(c.chip, cls, txt);
    if(isNum && !noEcho){ hist[s.id].push(v); if(hist[s.id].length>60) hist[s.id].shift(); drawSpark(s); }
    // log status changes for key sensors
    if(['temp','gas','sound','hum'].includes(s.id) && prev.status[s.id] && prev.status[s.id]!==cls && cls!=='idle'){
      logEv(cls, `${s.icon} ${s.name}: ${txt} (${isNum?v.toFixed(s.dec):v}${s.unit.startsWith('°')||s.unit==='%'?s.unit:''})`);
    }
    prev.status[s.id]=cls;
  });
  if('emg' in d){ row.emg=d.emg; setEmergency(+d.emg===1); }
  rec.push(row); if(rec.length>20000) rec.shift();
  refreshTiles();
}

function refreshTiles(){
  // Patient / bed
  const bedV=state.bed;
  if(typeof bedV==='number'){
    const inBed = bedV>0 && bedV<S.bedInBelow;
    $('vBed').textContent = bedV<=0 ? 'Check sensor' : inBed ? 'In bed' : 'Out of bed';
    $('tBed').className='glass tile '+(inBed?'ok':'warn');
    $('lgBed').textContent = inBed?'Occupied':'Empty';
    $('patientG').style.opacity = inBed?1:0.12;
    if(prev.bedIn!==null && prev.bedIn!==inBed && bedV>0) logEv(inBed?'ok':'warn', inBed?'🛏️ Patient returned to bed':'🛏️ Patient left the bed');
    if(bedV>0) prev.bedIn=inBed;
  }
  // Door
  const dV=state.door;
  if(typeof dV==='number'){
    const move = dV>0 && dV<S.doorNearBelow;
    $('vDoor').textContent = move ? 'Movement' : dV<=0 ? 'No echo' : 'Clear';
    $('tDoor').className='glass tile '+(move?'warn':'ok');
    $('lgDoor').textContent = move?'Movement':'Clear';
    $('doorWave').setAttribute('opacity', move?1:0);
    if(prev.doorMove!==null && prev.doorMove!==move && move) logEv('info','🚪 Movement detected at the door');
    prev.doorMove=move;
  }
  // Air
  const g=statusOf('gas',state.gas)[0], t=statusOf('temp',state.temp)[0], h=statusOf('hum',state.hum)[0];
  const airWorst = [g,t,h].includes('bad')?'bad':[g,t,h].includes('warn')?'warn':'ok';
  $('vAir').textContent = airWorst==='bad'?'Unsafe':airWorst==='warn'?'Check':'Good';
  $('tAir').className='glass tile '+airWorst;
  // Overall
  const all = SENSORS.map(s=>statusOf(s.id,state[s.id])[0]);
  let o='ok', txt='All Normal';
  if(+state.emg===1){o='bad';txt='EMERGENCY';}
  else if(all.includes('bad')){o='bad';txt='Critical';}
  else if(all.includes('warn')){o='warn';txt='Attention Needed';}
  $('tOverall').className='glass tile overall '+o; $('vOverall').textContent=txt;
  $('sCnt').textContent=readings; $('sAl').textContent=alerts;
}

/* ===================== EMERGENCY ===================== */
let audioCtx=null, beepTimer=null, acked=false;
function beep(){
  if(!audioCtx) return;
  const o=audioCtx.createOscillator(), g=audioCtx.createGain();
  o.type='square'; o.frequency.value=880; g.gain.value=0.08;
  o.connect(g); g.connect(audioCtx.destination); o.start(); o.stop(audioCtx.currentTime+0.25);
}
function setEmergency(on){
  emgCard.classList.toggle('active', on);
  setChip(emgChip, on?'bad':'ok', on?'ALERT':'Normal');
  emgTxt.textContent = on ? 'BUTTON PRESSED!' : 'Button not pressed';
  emgTxt.style.color = on ? 'var(--bad)' : '';
  if(on && !prev.emg){
    alerts++; acked=false; logEv('bad','🚨 EMERGENCY button pressed');
    $('alarmTxt').textContent = `${$('pName').textContent} (${$('pMeta').textContent}) pressed the emergency button at ${fmtT(new Date())}`;
  }
  if(!on && prev.emg){ logEv('ok','✅ Emergency cleared'); }
  $('alarm').classList.toggle('show', on && !acked);
  if(on && !acked){ if(!beepTimer){ beep(); beepTimer=setInterval(beep,700);} }
  else { clearInterval(beepTimer); beepTimer=null; }
  prev.emg = on?1:0;
}
$('ackBtn').onclick=()=>{ acked=true; $('alarm').classList.remove('show'); clearInterval(beepTimer); beepTimer=null; logEv('info','👩‍⚕️ Alert acknowledged by caregiver'); };

/* ===================== PARSER ===================== */
function parseLine(line){
  if(/emergency\s*alert/i.test(line)){ update({emg:1}); return; }
  const out={};
  line.split(/[,;|]/).forEach(p=>{
    const m=p.split(/[:=]/); if(m.length<2) return;
    const k=m[0].trim().toLowerCase().replace(/[^a-z]/g,''); const key=KEYMAP[k]; if(!key) return;
    const raw=m[1].trim(); const v=parseFloat(raw); out[key]=isNaN(v)?0:v;
  });
  if(Object.keys(out).length) update(out);
}

/* ===================== LIVE DATA FROM PYTHON ===================== */
function setConn(mode, port){
  const c=$('conn');
  c.className='conn'+(mode==='on'?' on':mode==='demo'?' demo':'');
  $('connTxt').textContent = mode==='on'?('ARDUINO CONNECTED'+(port?' · '+port:'')):mode==='demo'?'DEMO DATA':'WAITING FOR ARDUINO';
}
function ensureAudio(){ try{ audioCtx = audioCtx || new (window.AudioContext||window.webkitAudioContext)(); audioCtx.resume(); }catch(e){} }
document.addEventListener('click', ensureAudio);   // browsers allow sound only after one click
let lastMode=null;
function startStream(){
  const es = new EventSource('/stream');
  es.onmessage = e=>{
    const m = JSON.parse(e.data);
    if(m.type==='status'){
      const mode = m.demo?'demo':m.connected?'on':'off';
      if(mode!==lastMode){
        setConn(mode, m.port);
        if(mode==='on') { logEv('ok','🔌 Arduino connected on '+m.port); toast('Arduino connected on '+m.port); }
        if(mode==='demo') logEv('info','▶ Demo mode (simulated data)');
        if(mode==='off' && lastMode) logEv('warn','⚠️ Arduino disconnected, retrying…');
        lastMode=mode;
      }
    } else if(m.type==='line'){ parseLine(m.line); }
  };
  es.onerror = ()=>{ setConn('off'); };
}
setConn('off'); startStream();

/* ===================== CSV EXPORT ===================== */
$('csvBtn').onclick=()=>{
  if(!rec.length) return toast('No data recorded yet');
  const cols=['time','temp','hum','bed','door','gas','sound','emg'];
  let last={}; const lines=[cols.join(',')];
  rec.forEach(r=>{ last={...last,...r}; lines.push(cols.map(c=>last[c]??'').join(',')); });
  const a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/csv'}));
  a.download='patient-data-'+new Date().toISOString().slice(0,19).replace(/[:T]/g,'-')+'.csv'; a.click();
};

/* ===================== SETTINGS ===================== */
function buildFields(){
  $('fields').innerHTML = Object.keys(DEFAULTS).map(k=>`<label>${LABELS[k]}<input type="number" step="any" id="f_${k}" value="${S[k]}"></label>`).join('');
}
$('setBtn').onclick=()=>{ buildFields(); $('settings').classList.add('show'); };
$('settings').onclick=e=>{ if(e.target.id==='settings') $('settings').classList.remove('show'); };
$('setReset').onclick=()=>{ S={...DEFAULTS}; buildFields(); };
$('setSave').onclick=()=>{
  Object.keys(DEFAULTS).forEach(k=>{ const v=parseFloat($('f_'+k).value); if(!isNaN(v)) S[k]=v; });
  try{ localStorage.setItem('spm-settings', JSON.stringify(S)); }catch(e){}
  $('settings').classList.remove('show'); toast('Thresholds saved'); refreshTiles();
};

/* Patient details remembered */
['pName','pMeta'].forEach(id=>{
  try{ const v=localStorage.getItem('spm-'+id); if(v) $(id).textContent=v; }catch(e){}
  $(id).addEventListener('input',()=>{ try{ localStorage.setItem('spm-'+id,$(id).textContent); }catch(e){} });
});

/* ===================== CLOCK / UPTIME ===================== */
setInterval(()=>{
  const n=new Date(); $('clk').textContent=fmtT(n);
  $('dt').textContent=n.toLocaleDateString([], {weekday:'short',day:'numeric',month:'short',year:'numeric'});
  const up=Math.floor((Date.now()-startT)/1000); const hh=Math.floor(up/3600), mm=Math.floor(up%3600/60), ss=up%60;
  $('sUp').textContent = hh? `${hh}:${String(mm).padStart(2,'0')}` : `${String(mm).padStart(2,'0')}:${String(ss).padStart(2,'0')}`;
  $('lastUpd').textContent = lastData ? 'updated '+Math.max(0,Math.round((Date.now()-lastData)/1000))+'s ago' : 'no data yet';
},1000);
window.addEventListener('resize',()=>SENSORS.forEach(drawSpark));

</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
