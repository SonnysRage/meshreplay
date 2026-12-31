"""MeshReplay - records what a MeshCore companion radio hears and replays it on a map."""
import argparse, asyncio, json, math, re, subprocess, sys, time, webbrowser, os
from urllib.parse import urlparse, parse_qs
from collections import deque
from pathlib import Path
from aiohttp import web, WSMsgType, ClientSession, ClientTimeout
import offline, kindle, stats, signals
from telemetry import Telemetry
try:
    import winsound
except ImportError:      # not Windows: the page plays the sound itself
    winsound = None

HERE = Path(__file__).resolve().parent
if sys.stdout is None:      # started from the desktop icon: no console, so keep a small log instead
    sys.stdout = sys.stderr = open(HERE / "meshreplay.log", "w", encoding="utf-8", buffering=1)
DATA = HERE / "history.json"
LOG = HERE / "packets.jsonl"        # one line for every packet heard
BLOCKED = HERE / "blocked.json"      # people whose messages are hidden
SOUND = HERE / "sound_mode"         # which messages make a sound: all, direct or off
MUTE = HERE / "sound_off"           # left by older versions when the sound was off
START = HERE / "station.json"        # where you are, if the radio does not report a position
PORT = 8765
ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}


def build():
    """Changes whenever the app's files are updated."""
    return max(int((HERE / f).stat().st_mtime) for f in ("app.py", "kindle.py", "offline.py", "telemetry.py", "stats.py", "signals.py", "static/index.html"))


BUILD = build()


class Hub:
    def __init__(self):
        self.mc = None
        self.sockets = set()
        self.status = "Starting"
        self.me = {"name": "", "key": "", "lat": 0, "lon": 0}
        self.nodes = {}                     # public key -> node
        self.channels = {}                  # idx -> name
        self.messages = []
        self.radio_log = deque(maxlen=200)  # recent direct-message packets
        self.pending = []                   # our channel sends awaiting repeats
        self.acks = {}
        self.next_id = 1
        self.sound = "off" if MUTE.exists() else "all"
        try:
            mode = SOUND.read_text(encoding="utf-8").strip()
            if mode in ("all", "direct", "off"):
                self.sound = mode
        except OSError:
            pass
        self.last_ping = {}
        self.kindle = None
        self.quitting = False
        self.telemetry = Telemetry(self)
        self.jobs = set()
        self.radio = {}                     # frequency, bandwidth and so on, for working out airtime
        self.blocked = []                   # [{"name": ..., "key": public key or ""}]
        try:
            self.blocked = [{"name": str(b["name"]), "key": str(b["key"])} for b in json.loads(BLOCKED.read_text(encoding="utf-8"))]
        except FileNotFoundError:
            pass
        except Exception as e:
            print("Could not read the block list:", e)
        self.place()
        if DATA.exists():
            try:
                saved = json.loads(DATA.read_text(encoding="utf-8"))
                self.messages = saved.get("messages", [])
                self.nodes = saved.get("nodes", {})
                self.next_id = 1 + max([m["id"] for m in self.messages], default=0)
            except Exception as e:
                print("Could not read history:", e)

    def save(self):
        tmp = DATA.with_suffix(".tmp")
        tmp.write_text(json.dumps({"messages": self.messages[-1000:], "nodes": self.nodes}), encoding="utf-8")
        os.replace(tmp, DATA)

    async def push(self, kind, data):
        for ws in list(self.sockets):
            try:
                await ws.send_json({"t": kind, "d": data})
            except Exception:
                self.sockets.discard(ws)

    def snapshot(self):
        return {"build": BUILD, "status": self.status, "me": self.me, "nodes": list(self.nodes.values()),
                "channels": self.channels, "messages": self.visible()[-300:], "blocked": self.blocked,
                "sound": self.sound if winsound else None, "telemetry": self.telemetry.snapshot(),
                "kindle": self.kindle and {**self.kindle, "ip": kindle.lan_address()}}

    def place(self):
        """Use the radio's own position if it has one, otherwise the one set in the app."""
        self.me["own"] = bool(self.me["lat"] or self.me["lon"])
        if not self.me["own"] and START.exists():
            try:
                spot = json.loads(START.read_text(encoding="utf-8"))
                self.me.update(lat=float(spot["lat"]), lon=float(spot["lon"]))
            except (OSError, ValueError, KeyError, TypeError) as e:
                print("Could not read station.json:", e)

    async def set_station(self, name="", lat=None, lon=None):
        if lat is not None and lon is not None and not self.me.get("own"):
            lat, lon = float(lat), float(lon)
            if not (-85 <= lat <= 85 and -180 <= lon <= 180):
                return await self.push("error", "That location is not valid.")
            START.write_text(json.dumps({"lat": round(lat, 5), "lon": round(lon, 5)}), encoding="utf-8")
            self.me.update(lat=lat, lon=lon)
            await self.push("me", self.me)
        name = name.strip()
        if name and name != self.me["name"]:
            if len(name.encode()) > 31:
                return await self.push("error", "That name is too long. Keep it under 32 characters.")
            if not self.mc:
                return await self.push("error", "Connect the radio first, then set its name.")
            from meshcore import EventType
            res = await self.mc.commands.set_name(name)
            if res.type == EventType.ERROR:
                return await self.push("error", "The radio would not accept that name.")
            self.me["name"] = name
            await self.push("me", self.me)
            await self.push("note", "Name saved to your radio. Announce yourself so others see it.")

    # ---------- blocking ----------
    def is_blocked(self, name="", key=""):
        """Channel messages only carry a name; direct ones also carry a key, so a new name does not get round it."""
        name = (name or "").strip().casefold()
        for b in self.blocked:
            if key and b["key"] and (b["key"].startswith(key) or key.startswith(b["key"])):
                return True
            now = self.nodes.get(b["key"], {}).get("name") or ""
            if name and name in (b["name"].strip().casefold(), now.strip().casefold()):
                return True
        return False

    def hidden(self, m):
        name = "" if m["mine"] else m["sender"]
        return self.is_blocked(name, m["chat"][3:] if m["chat"].startswith("dm:") else "")

    def visible(self):
        return [m for m in self.messages if not self.hidden(m)] if self.blocked else self.messages

    async def set_blocked(self, name, key, wanted):
        name, key = name.strip(), key.strip().lower()
        if not name and not key:
            return
        if wanted:
            if not key:                     # only tie it to a radio if the name is not shared
                same = [n["key"] for n in self.nodes.values() if n["name"] == name and n["type"] == 1]
                key = same[0] if len(same) == 1 else ""
            if not self.is_blocked(name, key):
                self.blocked.append({"name": name, "key": key})
        else:
            self.blocked = [b for b in self.blocked if (b["name"], b["key"]) != (name, key)]
        BLOCKED.write_text(json.dumps(self.blocked), encoding="utf-8")
        await self.push("all", self.snapshot())

    def ping(self, direct=False):
        """Play the message sound through Windows, so the browser cannot block it."""
        now = time.monotonic()
        if self.sound == "off" or (self.sound == "direct" and not direct) or not winsound or now - self.last_ping.get(direct, -9) < 1.5:
            return
        self.last_ping[direct] = now
        try:
            winsound.PlaySound(str(HERE / "static" / ("direct.wav" if direct else "ping.wav")),
                               winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except RuntimeError as e:
            print("Could not play the sound:", e)

    async def set_sound(self, mode):
        if mode not in ("all", "direct", "off"):
            return
        self.sound = mode
        SOUND.write_text(mode, encoding="utf-8")
        await self.push("sound", mode)
        self.last_ping = {}                 # play what they have just chosen
        self.ping(mode == "direct")
        if mode == "all":
            asyncio.get_running_loop().call_later(1.8, self.ping, True)

    async def set_status(self, text):
        self.status = text
        print(text)
        await self.push("status", text)

    async def add_node(self, key, name=None, kind=None, lat=None, lon=None, contact=None):
        n = self.nodes.setdefault(key, {"key": key, "name": key[:6], "type": 0, "lat": 0, "lon": 0, "contact": False})
        if name: n["name"] = name
        if kind is not None: n["type"] = kind
        if lat or lon: n["lat"], n["lon"] = lat or 0, lon or 0
        if contact is not None: n["contact"] = contact
        else: n["heard"] = int(time.time())
        await self.push("node", n)

    # ---------- routes ----------
    def resolve(self, path_hex, hash_size):
        """Turn hop hashes into repeaters. Works back from us, picking the closest match each step."""
        if not path_hex:
            return []
        step = hash_size * 2
        hops = [path_hex[i:i + step] for i in range(0, len(path_hex), step)]
        here = (self.me["lat"], self.me["lon"])
        out = []
        for h in reversed(hops):
            found = [n for n in self.nodes.values() if n["type"] in (2, 3) and n["key"].startswith(h)]
            placed = [n for n in found if n["lat"] or n["lon"]]
            hop = {"hash": h, "name": None, "lat": 0, "lon": 0, "guess": len(found) > 1}
            if placed:
                best = min(placed, key=lambda n: distance(here, (n["lat"], n["lon"])) if any(here) else 0)
                hop.update(name=best["name"], lat=best["lat"], lon=best["lon"])
                here = (best["lat"], best["lon"])
            elif found:
                hop["name"] = found[0]["name"]
            out.append(hop)
        return out[::-1]

    async def add_message(self, **m):
        m.setdefault("path", None)
        m.setdefault("repeats", [])
        m.update(id=self.next_id, time=int(time.time()))
        self.next_id += 1
        self.messages.append(m)
        self.save()
        if self.hidden(m):                  # kept in the history, in case they are unblocked later
            return m
        if not m["mine"]:
            self.ping(m["chat"].startswith("dm:"))
        await self.push("message", m)
        return m

    async def changed(self, m):
        self.save()
        await self.push("update", m)

    # ---------- things the radio tells us ----------
    async def on_channel(self, p):
        text = p.get("text", "")
        sender, sep, body = text.partition(": ")
        if not sep:
            sender, body = "?", text
        hops = None
        n = p.get("path_len", 255)
        if n == 0:
            hops = []
        elif p.get("path"):
            size = len(p["path"]) // (2 * n) if n != 255 else 1
            hops = self.resolve(p["path"], max(size, 1))
        src = next((x for x in self.nodes.values() if x["name"] == sender and (x["lat"] or x["lon"])), None)
        await self.add_message(chat=f"ch:{p['channel_idx']}", sender=sender, text=body, mine=False,
                               path=hops, hops=None if n == 255 else n, snr=p.get("SNR"),
                               origin=[src["lat"], src["lon"]] if src else None)

    async def on_direct(self, p):
        prefix = p["pubkey_prefix"]
        node = next((x for x in self.nodes.values() if x["key"].startswith(prefix)), None)
        n = p.get("path_len", 255)
        hops = [] if n == 0 else None
        if n not in (0, 255) and self.me["key"]:
            now = time.time()
            for entry in reversed(self.radio_log):
                if (now - entry["at"] < 180 and entry["dest"] == self.me["key"][:2]
                        and entry["src"] == prefix[:2] and entry["len"] == n):
                    hops = self.resolve(entry["path"], entry["size"])
                    break
        await self.add_message(chat=f"dm:{node['key'] if node else prefix}", sender=node["name"] if node else prefix,
                               text=p.get("text", ""), mine=False, path=hops, hops=None if n == 255 else n,
                               snr=p.get("SNR"),
                               origin=[node["lat"], node["lon"]] if node and (node["lat"] or node["lon"]) else None)

    def record(self, p):
        kind = p.get("payload_type")
        if kind is None:
            return
        e = {"t": int(time.time()), "k": kind, "n": p.get("path_len", 0), "p": p.get("path", ""),
             "s": p.get("path_hash_size", 1), "snr": p.get("snr")}
        if p.get("rssi") is not None:
            e["r"] = p["rssi"]
        ms = stats.airtime(p.get("payload_length"), self.radio.get("sf"), self.radio.get("bw"), self.radio.get("cr"))
        if ms:
            e["ms"] = ms
        if p.get("route_type") in (0, 1, 2, 3):
            e["f"] = int(p["route_type"] < 2)       # 1: flooded, 0: sent along a set route
        if kind == 4 and p.get("adv_key"):
            e.update(key=p["adv_key"], who=p.get("adv_name"), ll=[p.get("adv_lat") or 0, p.get("adv_lon") or 0])
        elif p.get("message"):
            e["text"] = p["message"]
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(e) + "\n")
        return e

    def replay(self, hours=0, limit=20000):
        """Recorded packets, with routes worked out using every repeater known by now."""
        if not LOG.exists():
            return []
        since = time.time() - hours * 3600 if hours else 0
        names = {n["name"]: n for n in self.nodes.values() if n["lat"] or n["lon"]}
        out = []
        with open(LOG, encoding="utf-8") as f:
            for line in deque(f, maxlen=limit):
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e["t"] < since:
                    continue
                size = e.get("s") or 1
                hops = self.resolve(e.get("p", ""), size) if e.get("n") else []
                who, ll, text = e.get("who"), e.get("ll"), e.get("text", "")
                if ": " in text:
                    who, text = text.split(": ", 1)
                    src = names.get(who)
                    ll = [src["lat"], src["lon"]] if src else None
                if self.blocked and self.is_blocked(who):
                    who, text = None, ""    # the route still counts, the words do not show
                node = self.nodes.get(e.get("key", ""))
                if node and not (ll and any(ll)) and (node["lat"] or node["lon"]):
                    ll = [node["lat"], node["lon"]]
                out.append({"t": e["t"], "k": e["k"], "hops": hops, "snr": e.get("snr"), "who": who,
                            "ll": ll if ll and any(ll) else None, "text": text})
        return out

    async def on_radio(self, p):
        heard = self.record(p)
        kind = p.get("payload_type")
        size = p.get("path_hash_size", 1)
        if kind == 4 and p.get("adv_key"):           # advert: learn where nodes are
            await self.add_node(p["adv_key"], p.get("adv_name"), p.get("adv_type"),
                                p.get("adv_lat"), p.get("adv_lon"))
        elif kind == 2:                              # direct text message packet
            body = p.get("pkt_payload") or b""
            if len(body) > 2:
                self.radio_log.append({"at": time.time(), "dest": f"{body[0]:02x}", "src": f"{body[1]:02x}",
                                       "path": p.get("path", ""), "len": p.get("path_len", 0), "size": size})
        elif kind == 5 and p.get("message") and p.get("path"):   # did a repeater echo one of ours?
            now = time.time()
            self.pending = [x for x in self.pending if now - x["at"] < 120]
            for x in self.pending:
                if p["message"] == x["wire"] and p.get("sender_timestamp") == x["stamp"]:
                    hops = self.resolve(p["path"], size)
                    if hops not in x["msg"]["repeats"]:
                        x["msg"]["repeats"].append(hops)
                        await self.changed(x["msg"])

        seen = signals.view(self, heard) if heard else None     # last, so a new advert's name is already known
        if seen:
            await self.push("heard", seen)

    async def on_ack(self, p):
        m = self.acks.pop(p.get("code"), None)
        if m:
            m["state"] = "delivered"
            await self.changed(m)

    # ---------- sending ----------
    async def send(self, chat, text):
        text = text.strip()
        if not text:
            return
        if len(text.encode()) > 130:
            return await self.push("error", "That message is too long. Keep it under 130 characters.")
        if not self.mc:
            return await self.push("error", "The radio is not connected.")
        from meshcore import EventType
        kind, _, target = chat.partition(":")
        stamp = int(time.time())
        if kind == "ch":
            res = await self.mc.commands.send_chan_msg(int(target), text, stamp)
        else:
            res = await self.mc.commands.send_msg(target, text, stamp)
        if res.type == EventType.ERROR:
            return await self.push("error", "The radio would not send that message.")
        m = await self.add_message(chat=chat, sender=self.me["name"], text=text, mine=True, state="sent", stamp=stamp)
        if kind == "ch":
            self.pending.append({"at": time.time(), "stamp": stamp, "wire": f"{self.me['name']}: {text}", "msg": m})
        else:
            code = res.payload.get("expected_ack")
            if code:
                self.acks[code.hex() if isinstance(code, bytes) else code] = m
        return m

    async def resend(self, number):
        """Send one of our own messages again, when no repeater was heard or it was not delivered."""
        m = next((x for x in self.messages if x["id"] == number and x["mine"]), None)
        if not m:
            return await self.push("error", "That message is no longer here.")
        if m["repeats"] or m.get("state") == "delivered":
            return await self.push("error", "That message already got through.")
        if not self.mc:
            return await self.push("error", "The radio is not connected.")
        now = time.time()
        left = 10 - (now - m.get("again", m["time"]))
        if left > 0:
            return await self.push("error", f"Give it {int(left) + 1} more seconds first, in case a repeat is on its way.")
        from meshcore import EventType
        kind, _, target = m["chat"].partition(":")
        # The same time stamp makes it the same message, so anyone who did get it the first time will not see it twice.
        # Not after an hour, or from a different radio: then it goes as a new one.
        stamp, tries = m.get("stamp"), m.get("tries", 0) + 1
        if not stamp or now - stamp > 3600 or m["sender"] != self.me["name"]:
            stamp = int(now)
        old = m.get("again")
        m["again"] = int(now)               # set first, so a double tap cannot send it twice
        if kind == "ch":
            res = await self.mc.commands.send_chan_msg(int(target), m["text"], stamp)
        else:
            if len(target) == 64:           # the saved route may be what failed, so let every repeater try
                await self.mc.commands.reset_path(target)
            res = await self.mc.commands.send_msg(target, m["text"], stamp, attempt=tries % 4)
        if res.type == EventType.ERROR:
            m.pop("again") if old is None else m.update(again=old)
            return await self.push("error", "The radio would not send that message.")
        m.update(stamp=stamp, tries=tries, sender=self.me["name"])
        if kind == "ch":
            self.pending = [x for x in self.pending if x["msg"] is not m]
            self.pending.append({"at": now, "stamp": stamp, "wire": f"{self.me['name']}: {m['text']}", "msg": m})
        else:
            code = res.payload.get("expected_ack")
            if code:
                self.acks[code.hex() if isinstance(code, bytes) else code] = m
        await self.changed(m)

    # ---------- contacts ----------
    async def refresh_contacts(self):
        if not self.mc:
            return
        await self.mc.commands.get_contacts()
        for key, c in self.mc.contacts.items():
            n = self.nodes.get(key)
            if not n or not n["contact"]:
                await self.add_node(key, c.get("adv_name"), c.get("type"), c.get("adv_lat"), c.get("adv_lon"), True)

    async def add_contact(self, key="", link=""):
        if not self.mc:
            return await self.push("error", "The radio is not connected.")
        from meshcore import EventType
        link = link.strip()
        kind, name = 1, None
        if link:
            url = urlparse(link)
            query = parse_qs(url.query)
            body = link.split("://", 1)[-1]
            if "public_key" in query:
                key = query["public_key"][0].lower()
                name = query.get("name", [None])[0]
                kind = int(query.get("type", ["1"])[0])
            elif re.fullmatch(r"[0-9a-fA-F]{64}", link):
                key = link.lower()
            elif link.startswith("meshcore://") and re.fullmatch(r"(?:[0-9a-fA-F]{2}){40,}", body):
                res = await self.mc.commands.import_contact(bytes.fromhex(body))
                if res.type == EventType.ERROR:
                    return await self.push("error", "The radio would not accept that link.")
                await asyncio.sleep(1)
                await self.refresh_contacts()
                return await self.push("note", "Contact added")
            else:
                return await self.push("error", "That does not look like a contact link or public key.")
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            return await self.push("error", "That public key is not the right length.")
        n = self.nodes.get(key, {})
        name = name or n.get("name") or key[:8]
        kind = n.get("type") or kind
        contact = {"public_key": key, "type": kind, "flags": 0, "out_path": "", "out_path_len": -1,
                   "out_path_hash_mode": 0, "adv_name": name.encode()[:31].decode("utf-8", "ignore"),
                   "last_advert": int(n.get("heard") or time.time()),
                   "adv_lat": n.get("lat", 0), "adv_lon": n.get("lon", 0)}
        res = await self.mc.commands.add_contact(contact)
        if res.type == EventType.ERROR:
            return await self.push("error", "The radio would not add it. Its contact list may be full.")
        await self.add_node(key, name, kind, contact=True)
        self.save()
        await self.push("note", f"{name} added")

    async def remove_contact(self, key):
        if not self.mc:
            return await self.push("error", "The radio is not connected.")
        from meshcore import EventType
        n = self.nodes.get(key)
        if not n or not n["contact"]:
            return
        res = await self.mc.commands.remove_contact(key)
        if res.type == EventType.ERROR:
            return await self.push("error", "The radio would not remove that contact.")
        self.mc.contacts.pop(key, None)          # or the next refresh would bring it back
        n["contact"] = False
        self.save()
        await self.push("node", n)
        await self.push("note", f"{n['name']} removed")

    async def announce(self):
        if not self.mc:
            return await self.push("error", "The radio is not connected.")
        from meshcore import EventType
        res = await self.mc.commands.send_advert(flood=True)
        if res.type == EventType.ERROR:
            return await self.push("error", "The radio would not send your advert.")
        await self.push("note", "Advert sent. Others can now add you.")

    # ---------- connection ----------
    async def run_radio(self, args):
        from meshcore import MeshCore, EventType
        while True:
            mc = None
            try:
                if args.port:
                    await self.set_status(f"Connecting on {args.port}")
                    mc = await MeshCore.create_serial(args.port)
                else:
                    from bleak import BleakScanner
                    await self.set_status("Searching for your radio")
                    found = await BleakScanner.discover(timeout=8)
                    radios = [d for d in found if (d.name or "").startswith("MeshCore")
                              and args.name.lower() in d.name.lower()]
                    if not radios:
                        raise RuntimeError("No MeshCore radio found. Is your phone disconnected from it?")
                    await self.set_status(f"Connecting to {radios[0].name}")
                    mc = await MeshCore.create_ble(device=radios[0], pin=args.pin)
                if mc is None:
                    raise RuntimeError("The radio did not answer")
                await self.session(mc, EventType)
                await self.set_status("Radio disconnected")
            except Exception as e:
                await self.set_status(f"Not connected: {e}")
            finally:
                self.mc = None
                if mc:
                    try:
                        await mc.disconnect()
                    except Exception:
                        pass
            await asyncio.sleep(6)

    async def session(self, mc, EventType):
        gone = asyncio.Event()

        def on(kind, fn):
            async def wrapped(event):
                try:
                    await fn(event.payload)
                except Exception as e:
                    print("Error handling", kind, e)
            mc.subscribe(kind, wrapped)

        async def lost(_):
            gone.set()

        info = mc.self_info
        self.me = {"name": info.get("name", ""), "key": info.get("public_key", ""),
                   "lat": info.get("adv_lat", 0), "lon": info.get("adv_lon", 0)}
        self.place()
        await self.push("me", self.me)
        self.radio = {k: info.get("radio_" + k) for k in ("freq", "bw", "sf", "cr")}
        await mc.commands.set_time(int(time.time()))

        await mc.ensure_contacts()
        for n in self.nodes.values():
            n["contact"] = False            # the radio is the truth about who is a contact
        for key, c in mc.contacts.items():
            await self.add_node(key, c.get("adv_name"), c.get("type"), c.get("adv_lat"), c.get("adv_lon"), True)

        mc.set_decrypt_channel_logs(True)   # lets us see the route each channel message took
        self.channels = {}
        for i in range(8):
            res = await mc.commands.get_channel(i)
            if res.type == EventType.CHANNEL_INFO and res.payload.get("channel_name"):
                self.channels[str(i)] = res.payload["channel_name"]
        await self.push("channels", self.channels)

        on(EventType.CHANNEL_MSG_RECV, self.on_channel)
        on(EventType.CONTACT_MSG_RECV, self.on_direct)
        on(EventType.RX_LOG_DATA, self.on_radio)
        on(EventType.ACK, self.on_ack)
        mc.subscribe(EventType.DISCONNECTED, lost)
        await mc.start_auto_message_fetching()
        self.mc = mc
        self.save()
        await self.set_status("Connected")
        await gone.wait()


def distance(a, b):
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians(a[0])))


async def quit_when_closed(hub, grace=20):
    """Return once the window has been shut for a while, so the radio is freed for the phone."""
    seen, empty = False, 0
    while empty < grace and not hub.quitting:
        await asyncio.sleep(1)
        if hub.sockets:
            seen, empty = True, 0
        elif seen:
            empty += 1


def make_app(hub):
    async def index(_):
        return web.FileResponse(HERE / "static" / "index.html")

    async def socket(request):
        allowed = ORIGINS if request.app is app else {f"http://{request.host}"}
        if request.headers.get("Origin") not in allowed:   # stop other web pages driving the radio
            raise web.HTTPForbidden()
        if hub.quitting:
            raise web.HTTPServiceUnavailable()
        ws = web.WebSocketResponse(heartbeat=30)
        await ws.prepare(request)
        hub.sockets.add(ws)
        await ws.send_json({"t": "all", "d": hub.snapshot()})
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    d = json.loads(msg.data)
                    if d["t"] == "send":
                        await hub.send(d["chat"], d["text"])
                    elif d["t"] == "resend":
                        await hub.resend(d.get("id"))
                    elif d["t"] == "add":
                        await hub.add_contact(d.get("key", ""), d.get("link", ""))
                    elif d["t"] == "remove":
                        await hub.remove_contact(d.get("key", ""))
                    elif d["t"] == "advert":
                        await hub.announce()
                    elif d["t"] == "station":
                        await hub.set_station(str(d.get("name", "")), d.get("lat"), d.get("lon"))
                    elif d["t"] == "block":
                        await hub.set_blocked(str(d.get("name", "")), str(d.get("key", "")), bool(d.get("on")))
                    elif d["t"] == "telemetry":     # takes a while, so do not hold up other messages
                        job = asyncio.create_task(hub.telemetry.ask(str(d.get("key", "")), str(d.get("password", ""))))
                        hub.jobs.add(job)
                        job.add_done_callback(hub.jobs.discard)
                    elif d["t"] == "sound":
                        await hub.set_sound(d.get("mode"))
                    elif d["t"] == "contacts":
                        await hub.refresh_contacts()
                except Exception as e:
                    await hub.push("error", f"That did not work: {e}")
        hub.sockets.discard(ws)
        return ws

    async def log(request):
        try:
            hours = float(request.query.get("hours", "0"))
        except ValueError:
            hours = 0
        return web.json_response(hub.replay(hours))

    async def handover(request):
        """A newly opened copy asks us to make way. Only agree if the app has been updated since we started."""
        if request.headers.get("X-MeshReplay") != "handover":     # other web pages cannot send this header
            raise web.HTTPForbidden()
        if build() == BUILD:
            return web.Response(status=409)
        hub.quitting = True
        for ws in list(hub.sockets):
            asyncio.create_task(ws.close())
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_post("/handover", handover)
    app.router.add_get("/log", log)
    app.router.add_get("/", index)
    app.router.add_get("/ws", socket)
    app.router.add_static("/static", HERE / "static")
    offline.add_routes(app)
    hub.telemetry.add_routes(app)
    stats.add_routes(app, hub, lambda: LOG)
    signals.add_routes(app, hub, lambda: LOG)

    def share(other):
        """Lend the full window to the home Wi-Fi port, for the phone app. That port checks the PIN first."""
        other.router.add_get("/app", index)
        other.router.add_get("/ws", socket)
        other.router.add_get("/log", log)
        other.router.add_static("/static", HERE / "static")
        offline.add_routes(other)
        hub.telemetry.add_routes(other)
        stats.add_routes(other, hub, lambda: LOG)
        signals.add_routes(other, hub, lambda: LOG)

    hub.share = share
    return app


async def replace_old_copy():
    """True if an out-of-date copy was running and has agreed to close."""
    try:
        async with ClientSession(timeout=ClientTimeout(total=5)) as s:
            async with s.post(f"http://127.0.0.1:{PORT}/handover", headers={"X-MeshReplay": "handover"}) as r:
                return r.status == 200
    except Exception:
        return False


def open_window():
    url = f"http://127.0.0.1:{PORT}"
    for root in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if root:
            edge = Path(root) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if edge.exists():
                subprocess.Popen([str(edge), f"--app={url}/?icon=2"])
                return
    webbrowser.open(url)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", help="USB serial port, e.g. COM5 (USB companion firmware only)")
    ap.add_argument("--name", default="", help="part of the radio's name, if you have more than one")
    ap.add_argument("--pin", help="Bluetooth PIN (normally pair in Windows settings instead)")
    ap.add_argument("--demo", action="store_true", help="made-up data, no radio needed")
    ap.add_argument("--no-window", action="store_true")
    args = ap.parse_args()
    hub = Hub()
    if args.demo:
        global DATA, LOG
        DATA = HERE / "demo_history.json"
        LOG = HERE / "demo_packets.jsonl"
        hub = Hub()
        hub.messages, hub.nodes, hub.next_id = [], {}, 1
        from demo import load
        await load(hub)
    runner = web.AppRunner(make_app(hub))
    await runner.setup()
    for attempt in range(40):
        try:
            await web.TCPSite(runner, "127.0.0.1", PORT).start()
            break
        except OSError:
            if attempt == 0 and not await replace_old_copy():
                print("MeshReplay is already running.")
                open_window()
                return
            await asyncio.sleep(0.5)
    else:
        print("The old copy did not close. Restart the PC and try again.")
        return
    reader = await kindle.start(hub)
    if not args.demo:
        hub.telemetry.load()
        hub.jobs.add(asyncio.create_task(hub.telemetry.run()))
    if not args.no_window:
        open_window()
    work = asyncio.create_task(asyncio.Event().wait() if args.demo else hub.run_radio(args))
    if args.no_window:
        await work
        return
    await quit_when_closed(hub)
    work.cancel()                       # disconnects the radio on the way out
    try:
        await work
    except asyncio.CancelledError:
        pass
    if reader:
        await reader.cleanup()
    await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
