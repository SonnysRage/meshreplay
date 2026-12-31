"""Radio health: our own radio's readings over Bluetooth, and one-off requests to other radios over the mesh."""
import asyncio, json, time
from collections import deque
from pathlib import Path
from aiohttp import web

FILE = Path(__file__).resolve().parent / "telemetry.jsonl"
EVERY = 60              # seconds between readings of our own radio. This uses Bluetooth, not airtime
KEEP = 31 * 86400
WAIT = 20               # seconds to wait for another radio to answer each question
PAUSE = 30              # seconds before the same radio can be asked again
CURVE = [(3300, 0), (3500, 5), (3600, 10), (3700, 25), (3750, 40), (3800, 52), (3900, 68), (4000, 82), (4100, 92), (4180, 100)]


def percent(mv):
    """Roughly how full a one-cell lithium battery is. None if the reading is not one."""
    if not mv or mv < 2500 or mv > 4600:
        return None
    if mv <= CURVE[0][0]:
        return 0
    for (a, pa), (b, pb) in zip(CURVE, CURVE[1:]):
        if mv <= b:
            return round(pa + (pb - pa) * (mv - a) / (b - a))
    return 100


class Telemetry:
    def __init__(self, hub):
        self.hub, self.own, self.others, self.history = hub, {}, {}, []
        self.busy, self.asked, self.saved, self.file = None, {}, 0, FILE
        self.minute = deque(maxlen=200)     # noise at every reading, for the waterfall

    def load(self):
        try:
            since = time.time() - KEEP
            for line in self.file.read_text(encoding="utf-8").splitlines():
                try:
                    e = json.loads(line)
                    if e["t"] > since:
                        self.history.append(e)
                except (ValueError, KeyError, TypeError):
                    pass
            self.file.write_text("".join(json.dumps(e) + "\n" for e in self.history), encoding="utf-8")
        except OSError:
            pass

    def snapshot(self):
        return {"own": self.own, "others": self.others, "busy": self.busy}

    # ---------- our own radio ----------
    async def read_own(self):
        c, got = self.hub.mc.commands, {}
        for name in ("get_stats_core", "get_stats_radio", "get_stats_packets"):
            ask = getattr(c, name, None)            # older library or firmware: leave those readings out
            if ask:
                res = await ask()
                if "reason" not in (res.payload or {}) and res.type.value != "command_error":
                    got.update({k: v for k, v in res.payload.items() if isinstance(v, (int, float))})
        if not got.get("battery_mv"):
            res = await c.get_bat()
            if (res.payload or {}).get("level"):
                got["battery_mv"] = res.payload["level"]
        if got:
            await self.keep(got)

    async def keep(self, got):
        now = int(time.time())
        self.own = {**got, "percent": percent(got.get("battery_mv")), "time": now}
        if got.get("noise_floor") is not None:
            self.minute.append({"t": now, "noise": got["noise_floor"]})
        if now - self.saved >= 300:
            self.saved = now
            e = {"t": now, "mv": got.get("battery_mv"), "noise": got.get("noise_floor"), "sent": got.get("sent"),
                 "rxa": got.get("rx_air_secs"), "txa": got.get("tx_air_secs")}
            self.history = [x for x in self.history if now - x["t"] < KEEP] + [e]
            with open(self.file, "a", encoding="utf-8") as f:
                f.write(json.dumps(e) + "\n")
        await self.hub.push("own", self.own)

    async def run(self):
        while True:
            if self.hub.mc and not self.busy:
                try:
                    await self.read_own()
                except Exception as e:
                    print("Could not read the radio's telemetry:", type(e).__name__, e)
            elif self.own and not self.hub.mc and time.time() - self.own["time"] > 150:
                self.own = {}
                await self.hub.push("own", {})
            await asyncio.sleep(EVERY if self.hub.mc else 5)

    # ---------- other radios ----------
    async def ask(self, key, password=""):
        hub, n = self.hub, self.hub.nodes.get(key)
        if not hub.mc:
            return await hub.push("error", "The radio is not connected.")
        if not n or not n["contact"]:
            return await hub.push("error", "Add this radio to your contacts first.")
        if self.busy:
            return await hub.push("error", "Still waiting for another radio. Try again in a minute.")
        left = PAUSE - (time.time() - self.asked.get(key, 0))
        if left > 0:
            return await hub.push("error", f"Wait {int(left) + 1} seconds before asking again, to save airtime.")
        self.busy = key
        self.asked[key] = time.time()
        await hub.push("tele", self.snapshot())
        out = {"time": int(time.time()), "status": None, "sensors": None, "note": ""}
        try:
            c, needs_login = hub.mc.commands, n["type"] in (2, 3)
            signed = True
            if needs_login:
                res = await c.send_login_sync(key, password[:15], timeout=WAIT)
                signed = res is not None
            if signed:
                if needs_login:
                    st = await c.req_status_sync(key, timeout=WAIT)
                    if st:
                        out["status"] = {k: v for k, v in st.items() if isinstance(v, (int, float))}
                        out["status"]["percent"] = percent(st.get("bat"))
                lpp = await c.req_telemetry_sync(key, timeout=WAIT)
                if lpp:
                    out["sensors"] = [{"type": str(x.get("type", "")), "channel": x.get("channel"), "value": x.get("value")} for x in lpp]
            if not signed:
                out["note"] = "It didn't let us in. The password may be wrong, or it may be out of range."
            elif not out["status"] and not out["sensors"]:
                out["note"] = "No answer. It may be out of range, or its owner may not share telemetry."
        except AttributeError:
            out["note"] = "The MeshCore library on this PC is too old for this."
        except Exception as e:
            print("Telemetry request failed:", type(e).__name__, e)
            out["note"] = "Something went wrong with that request."
        finally:
            self.busy = None
        old = self.others.get(key)
        if out["note"] and old and (old["status"] or old["sensors"]):
            out = {**old, "note": out["note"]}      # keep showing the last good reading
        self.others[key] = out
        await hub.push("tele", self.snapshot())

    def add_routes(self, app):
        async def history(_):
            since = time.time() - 86400
            return web.json_response([e for e in self.history if e["t"] > since], headers={"Cache-Control": "no-store"})
        app.router.add_get("/telemetry", history)
