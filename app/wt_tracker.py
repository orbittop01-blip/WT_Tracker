import os, re, json, time, threading, subprocess, webbrowser
import sys, socket, ctypes, hashlib, urllib.request
from datetime import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import tkinter as tk

if getattr(sys, 'frozen', False):
    ROOT_DIR = os.path.dirname(os.path.abspath(sys.executable))
    APP_DIR = os.path.join(ROOT_DIR, 'app')
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    ROOT_DIR = os.path.dirname(APP_DIR)
DATA_DIR = os.path.join(ROOT_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)
DATA_JSON = os.path.join(DATA_DIR, "wt_matches.json")
CFG_FILE = os.path.join(DATA_DIR, "wt_config.json")
NAMES_DB_FILE = os.path.join(DATA_DIR, "wt_names_db.json")
LOG_FILE = os.path.join(DATA_DIR, "wt_debug.log")
HTML_FILE = os.path.join(APP_DIR, "dashboard.html")
MAPS_DIR = os.path.join(DATA_DIR, "maps_data")
os.makedirs(MAPS_DIR, exist_ok=True)

WT_API_BASE = "http://" + "127.0.0.1:8111"
WEB_PORT = 8115
try:
    with socket.create_connection(("127.0.0.1", WEB_PORT), timeout=0.35):
        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _focus_wt(hwnd, _):
            buf = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
            if "WT Tracker" in buf.value and ctypes.windll.user32.IsWindowVisible(hwnd):
                if ctypes.windll.user32.IsIconic(hwnd): ctypes.windll.user32.ShowWindow(hwnd, 9)
                ctypes.windll.user32.SetForegroundWindow(hwnd)
                return False
            return True
        ctypes.windll.user32.EnumWindows(_focus_wt, 0)
        os._exit(0)
except OSError:
    pass
LAST_PING = 0.0
def _watchdog():
    while True:
        time.sleep(2.0)
        wt_on = False
        try:
            with socket.create_connection(("127.0.0.1", 8111), timeout=0.25): wt_on = True
        except OSError: pass
        if not wt_on and not getattr(app, "in_battle", False) and LAST_PING > 0 and (time.time() - LAST_PING) > 15.0:
            log_evt("=== Трекер закрыт (окно закрыто) ===")
            os._exit(0)
threading.Thread(target=_watchdog, daemon=True).start()

def log_evt(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"{ts} [INFO] {msg}"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

MAP_NAMES_FILE = os.path.join(DATA_DIR, "wt_map_names.json")

def get_map_label(img_path):
    if not img_path or not os.path.exists(img_path) or os.path.getsize(img_path) < 8000:
        return "Неизвестная карта", ""
    h = hashlib.md5(open(img_path, "rb").read()).hexdigest()[:6].upper()
    names = {}
    if os.path.exists(MAP_NAMES_FILE):
        try: names = json.load(open(MAP_NAMES_FILE, "r", encoding="utf-8"))
        except Exception: pass
    return names.get(h, f"Карта #{h}"), h
AIR_RE = re.compile(r"(mig_|su_|yak_|il_|tu_|la_|pe_|me_|bf_|fw_|ju_|he_|do_|ka_|mi_|ah_|uh_|sa_|bo_|g_91|a_10|harrier|phantom|tornado|mirage|spitfire|hurricane|lancaster|mosquito|typhoon|tempest|meteor|hunter|vampire|venom|canberra|buccaneer|jaguar|lightning|viggen|draken|gripen|tunnan|lansen|ariete|sagittario|kfir|nesher|ayit|fokker|etendard|mystere|ouragan|vautour|rafale|eurofighter|av_8|f2h|f3h|f4u|f6f|f7f|f8f|f9f|pbj|btd|sb2c|tbf|sbd|pby|os2u|uav|drone|heli|ship|boat|destroyer|cruiser|battleship|frigate|corvette|submarine|^(us|ussr|germ|uk|jp|cn|it|fr|sw|il)_(f|p|b|a|j|q|z|ki|d|ms|mb|so|re|mc|sm)_)", re.I)
GROUND_BR = {}
try:
    _vm = json.load(open(os.path.join(DATA_DIR, "wt_vehicles_meta.json"), "r", encoding="utf-8"))
    for _k, _m in _vm.items():
        if not AIR_RE.search(_k) and isinstance(_m, dict) and "br" in _m:
            _kl = re.sub(r"\s+", " ", _k.strip()).lower()
            if not re.match(r"^[a-z]{2,4}_[a-z0-9_]+$", _kl):
                GROUND_BR[_kl] = float(_m["br"])
except Exception:
    pass
def load_nick():
    if os.path.exists(CFG_FILE):
        try:
            with open(CFG_FILE, "r", encoding="utf-8") as f:
                return json.load(f).get("nick", "").strip()
        except Exception:
            pass
    return ""

def save_nick(n):
    with open(CFG_FILE, "w", encoding="utf-8") as f:
        json.dump({"nick": n.strip()}, f, ensure_ascii=False)

PLAYER_NICK = load_nick()

INTERNAL_NAMES_MAP = {
    "ussr_zsu_23_4": "ЗСУ-23-4В", "ussr_zsu_23_4_shilka": "ЗСУ-23-4В",
    "ussr_t_55_am": "Т-55АМ-1", "ussr_t_55_amd_1": "Т-55АМД-1",
    "ussr_btr_82at": "БТР-82АТ", "ussr_bmp_2": "БМП-2",
    "ussr_t_62": "Т-62", "ussr_t_62m1": "Т-62М-1",
    "ussr_shturm_s": "Штурм-С", "ussr_9p149": "Штурм-С",
    "mi_4": "Ми-4АВ", "mi_4av": "Ми-4АВ"
}
if os.path.exists(NAMES_DB_FILE):
    try:
        with open(NAMES_DB_FILE, "r", encoding="utf-8") as nf:
            ndb = json.load(nf)
            if isinstance(ndb, dict):
                INTERNAL_NAMES_MAP.update(ndb)
    except Exception:
        pass

def calc_br_bracket(my_br, max_br):
    try:
        diff = round(float(str(max_br).replace(",", ".")) - float(str(my_br).replace(",", ".")), 1)
        if diff <= 0.0:
            return "Топ списка (+0.0)"
        elif diff <= 0.4:
            return "Середина (+0.3)"
        elif diff <= 0.8:
            return "Середина (+0.7)"
        else:
            return "Дно списка (+1.0)"
    except Exception:
        return "Вручную"

def clean_vehicle_name(raw_name):
    if not raw_name:
        return ""
    name = str(raw_name).strip()
    if name.startswith("tankModels/"):
        name = name[len("tankModels/"):]
    low = name.lower()
    if low in ("dummy_plane", "none", "udv") or low.startswith("dummy_"):
        return ""
    return INTERNAL_NAMES_MAP.get(name, INTERNAL_NAMES_MAP.get(low, name))


GITHUB_RAW_BASE = "https://" + "raw." + "git" + "hubuser" + "content.com" + "/orbittop01-blip/WT_Tracker/main/"

def get_local_version():
    vp = os.path.join(os.path.dirname(APP_DIR), "version.json")
    try:
        with open(vp, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"version": "1.0.0", "notes": ""}

def check_github_update():
    loc = get_local_version()
    req = urllib.request.Request(GITHUB_RAW_BASE + "version.json?t=" + str(int(time.time())), headers={"User-Agent": "WT-Tracker"})
    with urllib.request.urlopen(req, timeout=5) as r:
        rem = json.loads(r.read().decode("utf-8"))
    has_upd = str(rem.get("version", "")).strip() != str(loc.get("version", "")).strip()
    return {"ok": True, "local": loc.get("version", "1.0.0"), "remote": rem.get("version", ""), "notes": rem.get("notes", ""), "has_update": has_upd}

def apply_github_update():
    root = os.path.dirname(APP_DIR)
    targets = [
        ("version.json", os.path.join(root, "version.json")),
        ("app/wt_tracker.py", os.path.join(APP_DIR, "wt_tracker.py")),
        ("app/dashboard.html", os.path.join(APP_DIR, "dashboard.html")),
        ("data/wt_names_db.json", os.path.join(DATA_DIR, "wt_names_db.json")),
        ("data/wt_vehicles_meta.json", os.path.join(DATA_DIR, "wt_vehicles_meta.json"))
    ]
    for rel, dst in targets:
        req = urllib.request.Request(GITHUB_RAW_BASE + rel + "?t=" + str(int(time.time())), headers={"User-Agent": "WT-Tracker"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = r.read()
        if data:
            with open(dst, "wb") as f:
                f.write(data)
    return {"ok": True}

class TrackerHTTPHandler(BaseHTTPRequestHandler):
    app_ref = None
    def log_message(self, format, *args):
        pass

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        app = TrackerHTTPHandler.app_ref
        if self.path == "/" or self.path.startswith("/index"):
            with open(HTML_FILE, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/icon.png":
            ip = os.path.join(APP_DIR, "icon.png")
            if os.path.exists(ip):
                with open(ip, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404)
        elif self.path == "/api/vehicles_meta":
            mp = os.path.join(DATA_DIR, "wt_vehicles_meta.json")
            if os.path.exists(mp):
                with open(mp, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._send_json({})
        elif self.path == "/api/check_update":
            try:
                self._send_json(check_github_update())
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)})
        elif self.path == "/api/state":
            global LAST_PING; LAST_PING = time.time()
            st = getattr(app, "current_status", "● Трекер активен, ожидание начала боя")
            _lv = get_local_version(); self._send_json({"nick": PLAYER_NICK, "status": st, "version": _lv.get("version", ""), "notes": _lv.get("notes", ""), "matches": app.matches if app else []})
        elif self.path.startswith("/api/track/"):
            try:
                idx = int(self.path.split("?")[0].split("/")[-1])
                tfile = app.matches[idx].get("track_file", "")
                if tfile and os.path.exists(tfile):
                    with open(tfile, "r", encoding="utf-8") as f:
                        self._send_json(json.load(f))
                else:
                    self._send_json({"error": "no track"})
            except Exception as e:
                self._send_json({"error": str(e)})
        elif self.path.startswith("/api/mapimg/"):
            try:
                idx = int(self.path.split("?")[0].split("/")[-1])
                tfile = app.matches[idx].get("track_file", "")
                with open(tfile, "r", encoding="utf-8") as f:
                    mimg = json.load(f).get("map_img", "")
                if mimg and os.path.exists(mimg):
                    with open(mimg, "rb") as f:
                        body = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_error(404)
            except Exception:
                self.send_error(404)
        else:
            self.send_error(404)

    def do_POST(self):
        global PLAYER_NICK
        app = TrackerHTTPHandler.app_ref
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        if self.path == "/api/delete":
            idx = int(payload.get("idx", -1))
            if 0 <= idx < len(app.matches):
                del app.matches[idx]
                app.save_matches()
            self._send_json({"ok": True})
        elif self.path == "/api/edit":
            idx = int(payload.get("idx", -1))
            if 0 <= idx < len(app.matches):
                m = app.matches[idx]
                for k in ("vehicle", "bracket", "result", "kills", "assists", "deaths", "sl", "rp", "my_br", "max_br"):
                    if k in payload:
                        m[k] = payload[k]
                d_cnt, k_cnt = int(m.get("deaths", 0)), int(m.get("kills", 0))
                m["kd"] = round(k_cnt / d_cnt, 2) if d_cnt > 0 else float(k_cnt)
                if m.get("my_br") not in (None, "", "—") and m.get("max_br") not in (None, "", "—"):
                    m["bracket"] = calc_br_bracket(m["my_br"], m["max_br"])
                app.save_matches()
            self._send_json({"ok": True})
        elif self.path == "/api/apply_update":
            try:
                res = apply_github_update()
                self._send_json(res)
                if res.get("ok"):
                    def _restart_app():
                        time.sleep(1.2)
                        pyw = sys.executable.replace("python.exe", "pythonw.exe")
                        if not os.path.exists(pyw):
                            pyw = sys.executable
                        subprocess.Popen([pyw, os.path.join(APP_DIR, "wt_tracker.py")], cwd=APP_DIR)
                        os._exit(0)
                    threading.Thread(target=_restart_app, daemon=True).start()
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)})
        elif self.path == "/api/rename_map":
            mh = payload.get("map_hash", "").strip()
            mname = payload.get("name", "").strip()
            if mh and mname:
                names = {}
                if os.path.exists(MAP_NAMES_FILE):
                    try: names = json.load(open(MAP_NAMES_FILE, "r", encoding="utf-8"))
                    except Exception: pass
                names[mh] = mname
                with open(MAP_NAMES_FILE, "w", encoding="utf-8") as f:
                    json.dump(names, f, ensure_ascii=False, indent=2)
                for m in app.matches:
                    if m.get("map_hash") == mh:
                        m["map"] = mname
                app.save_matches()
            self._send_json({"ok": True})
        elif self.path == "/api/set_nick":
            new_n = payload.get("nick", "").strip()
            if new_n:
                PLAYER_NICK = new_n
                save_nick(new_n)
            self._send_json({"ok": True, "nick": PLAYER_NICK})
        elif self.path == "/api/open_log":
            if os.path.exists(LOG_FILE):
                os.startfile(LOG_FILE)
            self._send_json({"ok": True})
        elif self.path == "/api/shutdown":
            self._send_json({"ok": True})
            log_evt("=== Трекер закрыт ===")
            threading.Timer(0.25, lambda: os._exit(0)).start()
        else:
            self._send_json({"ok": True})
class WTTrackerApp:
    def __init__(self, root):
        self.root = root
        self.root.withdraw()
        self.matches = []
        self.load_matches()
        self.running = True
        self.in_battle = False
        self.current_status = "● Трекер активен, ожидание начала боя"
        self.last_evt_id = 0
        self.last_dmg_id = 0
        self.last_clip = ""
        self.current_battle = None

        TrackerHTTPHandler.app_ref = self
        self.httpd = ThreadingHTTPServer(("127.0.0.1", WEB_PORT), TrackerHTTPHandler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.open_web_window()

        threading.Thread(target=self.api_loop, daemon=True).start()
        threading.Thread(target=self.clip_loop, daemon=True).start()

    def open_web_window(self):
        url = f"http://127.0.0.1:{WEB_PORT}"
        profile_dir = os.path.join(APP_DIR, "app_profile")
        os.makedirs(profile_dir, exist_ok=True)
        cands = [
            os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(os.environ.get("ProgramFiles", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Opera GX", "opera.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Opera", "opera.exe"),
        ]
        exe = next((p for p in cands if p and os.path.exists(p)), None)
        if exe:
            try:
                subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile_dir}", "--window-size=1280,820"])
                return
            except Exception:
                pass
        webbrowser.open(url)

    def load_matches(self):
        if os.path.exists(DATA_JSON):
            try:
                with open(DATA_JSON, "r", encoding="utf-8") as f:
                    self.matches = json.load(f)
            except Exception:
                self.matches = []

    def save_matches(self):
        with open(DATA_JSON, "w", encoding="utf-8") as f:
            json.dump(self.matches, f, ensure_ascii=False, indent=2)

    def fetch_json(self, path):
        try:
            with urllib.request.urlopen(WT_API_BASE + path, timeout=0.6) as r:
                return json.loads(r.read().decode("utf-8", errors="ignore"))
        except Exception:
            return None

    def fetch_bytes(self, path):
        try:
            with urllib.request.urlopen(WT_API_BASE + path, timeout=1.0) as r:
                return r.read()
        except Exception:
            return None

    def api_loop(self):
        miss_ticks = 0
        while self.running:
            try:
                mi = self.fetch_json("/map_info.json")
                mo = self.fetch_json("/map_obj.json")
                has_plr = isinstance(mo, list) and any(isinstance(o, dict) and o.get("icon") == "Player" for o in mo)
                ind_chk = self.fetch_json("/indicators") if (mi and mi.get("valid")) else None
                ind_ok = isinstance(ind_chk, dict) and ind_chk.get("valid") and ind_chk.get("type") not in ("", None, "dummy_plane")
                active = bool(mi and mi.get("valid") and (has_plr or ind_ok))
                if active:
                    miss_ticks = 0
                    if not self.in_battle:
                        self.start_battle()
                    self.update_battle(mo)
                elif self.in_battle:
                    miss_ticks += 1
                    if miss_ticks >= 3:
                        self.finish_battle()
                        miss_ticks = 0
            except Exception as e:
                log_evt(f"API err: {e}")
            time.sleep(1.2)

    def start_battle(self):
        self.in_battle = True
        hud_init = self.fetch_json("/hudmsg?lastEvt=0&lastDmg=0")
        if isinstance(hud_init, dict):
            for e in hud_init.get("events", []):
                self.last_evt_id = max(self.last_evt_id, e.get("id", 0))
            for d in hud_init.get("damage", []):
                self.last_dmg_id = max(self.last_dmg_id, d.get("id", 0))
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        img_path = os.path.join(MAPS_DIR, f"map_{ts}.jpg")
        img_data = self.fetch_bytes("/map.img?gen=1")
        if img_data and len(img_data) > 500:
            with open(img_path, "wb") as f:
                f.write(img_data)
        else:
            img_path = ""
        self.current_battle = {
            "date": datetime.now().strftime("%Y-%m-%d"), "time": datetime.now().strftime("%H:%M"),
            "map": "Неизвестная карта", "result": "В бою",
            "kills": 0, "assists": 0, "deaths": 0, "sl": 0, "rp": 0,
            "my_br": "—", "max_br": "—", "bracket": "Вручную",
            "my_vehicles": [], "track": [], "events": [],
            "map_img": img_path, "track_file": os.path.join(MAPS_DIR, f"track_{ts}.json"),
            "last_pos": None
        }
        log_evt("=== Начало нового боя! ===")
    def update_battle(self, mo):
        bd = self.current_battle
        if not bd.get("map_ok"):
            try:
                img_data = self.fetch_bytes("/map.img?gen=1")
                if img_data and len(img_data) > 8000:
                    mp = os.path.join(MAPS_DIR, os.path.basename(bd["track_file"]).replace("track" + "_", "map" + "_").replace(".json", ".jpg"))
                    with open(mp, "wb") as f:
                        f.write(img_data)
                    bd["map_img"] = mp
                    bd["map_ok"] = True
            except Exception:
                pass
        mission = self.fetch_json("/mission.json")
        if isinstance(mission, dict):
            loc = mission.get("loc_name") or ""
            if loc:
                bd["map"] = re.sub(r"^\[[^\]]+\]\s*", "", str(loc)).strip()

        ind = self.fetch_json("/indicators")
        if isinstance(ind, dict) and ind.get("valid"):
            v = clean_vehicle_name(ind.get("type", ""))
            if v:
                bd["current_veh"] = v
                if v not in bd["my_vehicles"]:
                    bd["my_vehicles"].append(v)
                    log_evt(f"Техника игрока: {v}")

        if isinstance(mo, list):
            cur_veh = bd.get("current_veh") or (bd["my_vehicles"][-1] if bd["my_vehicles"] else "")
            if not cur_veh:
                cur_veh = 'Техника'
            sq_step = []
            bc, rc, ba, ra = 0, 0, 0, 0
            for o in mo:
                if not isinstance(o, dict): continue
                col = o.get("color", [])
                if isinstance(col, list) and len(col) >= 3:
                    ib, ir, t = col[2] > col[0] + 40, col[0] > col[2] + 40, o.get("type", "")
                    if t == "capture_zone": bc += ib; rc += ir
                    elif t in ("ground_model", "aircraft"): ba += ib; ra += ir
            if (ba + ra) > 0:
                bd["last_battle_snap"] = (bc, rc, ba, ra)
            for o in mo:
                if not isinstance(o, dict):
                    continue
                icon = str(o.get("icon", ""))
                col = str(o.get("color", "")).lower()
                otype = str(o.get("type", ""))
                px, py = o.get("x"), o.get("y")
                if px is None or py is None:
                    continue
                fx, fy = round(float(px), 4), round(float(py), 4)
                if icon == "Player":
                    if bd["last_pos"]:
                        dist = ((fx - bd["last_pos"][0])**2 + (fy - bd["last_pos"][1])**2) ** 0.5
                        if dist > 0.18:
                            bd["track"].append({"x": fx, "y": fy, "veh": cur_veh, "jump": True})
                        else:
                            bd["track"].append({"x": fx, "y": fy, "veh": cur_veh})
                    else:
                        bd["track"].append({"x": fx, "y": fy, "veh": cur_veh})
                    bd["last_pos"] = [fx, fy]
                elif otype == "ground_model" or icon in ("LightTank", "MediumTank", "HeavyTank", "TankDestroyer", "SPAA", "Squad"):
                    # В WT взводные подсвечиваются зелёным/салатовым/бирюзовым цветом (не синим #174dff и не красным #fa0c00)
                    rgb = o.get("color[]")
                    is_squad = (icon == "Squad")
                    if not is_squad and isinstance(rgb, list) and len(rgb) >= 3:
                        r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
                        # Голубой/бирюзовый цвет отряда: высокий синий и зелёный, низкий красный (в отличие от синих союзников где g < 110)
                        if (g > 145 and r < 115 and (b > 130 or g > b + 20)):
                            is_squad = True
                    if not is_squad and col.startswith("#") and len(col) == 7:
                        try:
                            r, g, b = int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16)
                            if (g > 145 and r < 115 and (b > 130 or g > b + 20)):
                                is_squad = True
                        except Exception:
                            pass
                    if is_squad:
                        sq_step.append({"x": fx, "y": fy})
            if sq_step:
                sq_list = bd.setdefault("squad_tracks", [])
                while len(sq_list) < len(sq_step):
                    sq_list.append([])
                for i, pt in enumerate(sq_step):
                    sq_list[i].append(pt)

        hud = self.fetch_json(f"/hudmsg?lastEvt={self.last_evt_id}&lastDmg={self.last_dmg_id}")
        if isinstance(hud, dict):
            for e in hud.get("events", []):
                self.last_evt_id = max(self.last_evt_id, e.get("id", 0))
                self.parse_msg(e.get("msg", ""))
            for d in hud.get("damage", []):
                self.last_dmg_id = max(self.last_dmg_id, d.get("id", 0))
                self.parse_msg(d.get("msg", ""))

        vehs = ", ".join(bd["my_vehicles"]) or "Поиск техники..."
        self.current_status = f"В бою: {vehs} | У:{bd['kills']} П:{bd['assists']} С:{bd['deaths']}"

    def parse_msg(self, msg):
        if not msg:
            return
        text = re.sub(r"<[^>]+>", "", str(msg)).strip()
        if not text:
            return
        bd = self.current_battle
        for _v in re.findall(r"\(([^()]{2,40})\)", text):
            _vk = re.sub(r"\s+", " ", _v.strip()).lower()
            _gbr = GROUND_BR.get(_vk)
            if _gbr:
                bd.setdefault("seen_brs", []).append(_gbr)
        if re.search(r"(Миссия выполнена|Победа|выиграла|Victory)", text, re.I):
            bd["result"] = "Победа"
            return
        if re.search(r"(Миссия провалена|Поражение|проиграла|Defeat)", text, re.I):
            bd["result"] = "Поражение"
            return

        nick_c = re.sub(r"\s+", "", PLAYER_NICK.lower())
        if nick_c not in re.sub(r"\s+", "", text.lower()):
            return
        log_evt(f"[HUD RAW] {text}")

        if re.search(r"(помощь в уничтожении|помог уничтожить|по разведданным|assist)", text, re.I):
            bd["assists"] += 1
            av = bd.get("current_veh") or (bd["my_vehicles"][-1] if bd["my_vehicles"] else "Неизвестно")
            vs = bd.setdefault("veh_stats", {}).setdefault(av, {"kills": 0, "assists": 0, "deaths": 0})
            vs["assists"] = vs.get("assists", 0) + 1
            log_evt(f"[HUD] +1 ПОМОЩЬ ({bd['assists']})")
            return

        parts = re.split(r"(уничтожил[аи]?|сбил[аи]?|подбил[аи]?|destroyed|shot down)", text, maxsplit=1, flags=re.I)
        if len(parts) >= 3:
            if nick_c in re.sub(r"\s+", "", parts[0].lower()):
                m_v = re.search(r"\(([^()]+)\)", parts[0])
                if m_v:
                    vm = clean_vehicle_name(m_v.group(1))
                    if vm and vm not in bd["my_vehicles"]:
                        bd["my_vehicles"].append(vm)
                bd["kills"] += 1
                kv = bd.get("current_veh") or (bd["my_vehicles"][-1] if bd["my_vehicles"] else "Неизвестно")
                vs = bd.setdefault("veh_stats", {}).setdefault(kv, {"kills": 0, "deaths": 0})
                vs["kills"] += 1
                log_evt(f"[HUD] +1 ФРАГ ({bd['kills']})")
                if bd["last_pos"]:
                    bd["events"].append({"type": "kill", "x": bd["last_pos"][0], "y": bd["last_pos"][1], "idx": max(0, len(bd["track"]) - 1)})
            elif nick_c in re.sub(r"\s+", "", parts[2].lower()):
                bd["deaths"] += 1
                dv = bd.get("current_veh") or (bd["my_vehicles"][-1] if bd["my_vehicles"] else "Неизвестно")
                vs = bd.setdefault("veh_stats", {}).setdefault(dv, {"kills": 0, "deaths": 0})
                vs["deaths"] += 1
                log_evt(f"[HUD] +1 СМЕРТЬ ({bd['deaths']})")
                if bd["last_pos"]:
                    bd["events"].append({"type": "death", "x": bd["last_pos"][0], "y": bd["last_pos"][1], "idx": max(0, len(bd["track"]) - 1)})

    def finish_battle(self):
        self.in_battle = False
        self.current_status = "● Трекер активен, ожидание начала боя"
        bd = self.current_battle
        if not bd or (not bd["my_vehicles"] and bd["kills"] == 0 and bd["deaths"] == 0):
            return
        try:
            with open(bd["track_file"], "w", encoding="utf-8") as f:
                json.dump({"map_img": bd["map_img"], "my_track": bd["track"], "squad_tracks": bd.get("squad_tracks", []), "map_events": bd["events"]}, f)
        except Exception:
            pass
        if bd.get("my_br") in (None, "", "—"):
            _myb = [GROUND_BR[re.sub(r"\s+", " ", v.strip()).lower()] for v in bd.get("my_vehicles", []) if re.sub(r"\s+", " ", v.strip()).lower() in GROUND_BR]
            if _myb: bd["my_br"] = round(max(_myb), 1)
        if bd.get("my_br") not in (None, "", "—"):
            _mb = float(bd["my_br"])
            _sbrs = [b for b in bd.get("seen_brs", []) if _mb <= b <= _mb + 1.05]
            if _sbrs:
                bd["max_br"] = round(max(_sbrs), 1)
                bd["bracket"] = calc_br_bracket(_mb, bd["max_br"])
        k, d = bd["kills"], bd["deaths"]
        rec = {
            "date": bd["date"], "time": bd.get("time", ""), "map": (ml := get_map_label(bd.get("map_img", "")))[0], "map_hash": ml[1],
            "vehicle": ", ".join(bd["my_vehicles"]) or "Неизвестно",
            "my_br": bd["my_br"],
            "max_br": bd["max_br"],
            "bracket": bd["bracket"],
            "result": (
            bd["result"] if bd["result"] != "В бою" else (
                "Победа" if (bd.get("last_battle_snap", (0,0,1,1))[3] == 0 and bd.get("last_battle_snap", (0,0,1,1))[2] > 0) else (
                    "Поражение" if (bd.get("last_battle_snap", (0,0,1,1))[2] == 0 and bd.get("last_battle_snap", (0,0,1,1))[3] > 0) else (
                        "Победа" if bd.get("last_battle_snap", (0,0,0,0))[0] > bd.get("last_battle_snap", (0,0,0,0))[1] else (
                            "Поражение" if bd.get("last_battle_snap", (0,0,0,0))[1] > bd.get("last_battle_snap", (0,0,0,0))[0] else "В бою"
                        )
                    )
                )
            )
        ), "kills": k, "assists": bd["assists"], "deaths": d,
            "kd": round(k / d, 2) if d > 0 else float(k),
            "sl": bd["sl"], "rp": bd["rp"], "veh_stats": bd.get("veh_stats", {}), "track_file": bd["track_file"]
        }
        self.matches.append(rec)
        self.save_matches()
        self.current_status = "● Бой записан — нажми Ctrl+C в итогах!"
        log_evt(f"Бой сохранён: {rec['vehicle']} | У:{k} П:{bd['assists']} С:{d}")


    def _get_clip(self):
        if not ctypes.windll.user32.OpenClipboard(0): return ""
        try:
            h = ctypes.windll.user32.GetClipboardData(13)
            if not h: return ""
            ptr = ctypes.windll.kernel32.GlobalLock(h)
            if not ptr: return ""
            try: return ctypes.wstring_at(ptr)
            finally: ctypes.windll.kernel32.GlobalUnlock(h)
        finally: ctypes.windll.user32.CloseClipboard()

    def clip_loop(self):
        while self.running:
            self.poll_clipboard()
            time.sleep(0.8)

    def poll_clipboard(self):
        try:
            txt = self._get_clip()
            if txt and txt != self.last_clip:
                self.last_clip = txt
                if any(k in txt for k in ("Итого:", "Заработано:", "Серебряные львы", "Поврежденная техника:")) and self.matches:
                    last = self.matches[-1]
                    if re.search(r"(Победа|Миссия выполнена)", txt, re.I):
                        last["result"] = "Победа"
                    elif re.search(r"(Поражение|Миссия провалена)", txt, re.I):
                        last["result"] = "Поражение"

                    clip_assists = 0
                    sl_earned = None
                    repair_cost = 0
                    for line in txt.splitlines():
                        if "Итого:" in line or "Заработано:" in line:
                            nums = [int(x.replace(" ", "").replace("\u00a0", "")) for x in re.findall(r"[-+]?\d[\d \u00a0]*", line)]
                            if nums:
                                sl_earned = nums[0]
                            if len(nums) >= 2:
                                last["rp"] = nums[-1]
                        if re.search(r"(Автоматический ремонт|Автоматическая закупка боеприпасов)", line, re.I):
                            nums = [int(x.replace(" ", "").replace("\u00a0", "")) for x in re.findall(r"[-+]?\d[\d \u00a0]*", line)]
                            if nums:
                                repair_cost += abs(nums[0])
                        if re.search(r"(Помощь в уничтожении|Уничтожение союзниками разведанных противников)", line, re.I):
                            m_cnt = re.search(r"(?:противников|противника|техники)\s+(\d+)", line, re.I)
                            if m_cnt:
                                clip_assists += int(m_cnt.group(1))

                    if sl_earned is not None:
                        last["sl"] = sl_earned - repair_cost if "Заработано:" in txt and "Итого:" not in txt else sl_earned

                    if clip_assists > int(last.get("assists", 0)):
                        last["assists"] = clip_assists

                    self.save_matches()
                    self.current_status = "● Итоги Ctrl+C сохранены!"
                    log_evt(f"Отчёт Ctrl+C: SL={last.get('sl')}, П={last.get('assists')}, Позиция={last.get('bracket')}")

        except Exception:
            pass
        if self.running:
            threading.Thread(target=self.clip_loop, daemon=True).start()

if __name__ == "__main__":
    log_evt("=== Запуск WT Tracker ===")
    root = tk.Tk()
    app = WTTrackerApp(root)
    root.mainloop()
