"""Figures for the Stats screen: worked out from the recorded packets and our own radio's readings."""
import asyncio, json, math, time
from collections import Counter, deque
from aiohttp import web

RANGES = {6: 600, 24: 1800, 168: 10800, 720: 43200}     # hours shown -> seconds in each step of the chart
KINDS = {5: "Channel messages", 6: "Channel data", 2: "Direct messages", 4: "Adverts", 3: "Acknowledgements",
         0: "Requests", 1: "Replies", 7: "Logins", 8: "Paths", 9: "Traces", 11: "Control"}


def airtime(size, sf, bw, cr):
    """Milliseconds a LoRa packet is on air. bw is in kHz, cr is 5 to 8. An estimate: assumes a 16-symbol preamble."""
    if not (size and sf and bw and 5 <= (cr or 0) <= 8):
        return None
    symbol = 2 ** sf / bw
    slow = 1 if symbol >= 16 else 0
    n = 8 + max(math.ceil((8 * size - 4 * sf + 28 + 16) / (4 * (sf - 2 * slow))) * cr, 0)
    return round((16 + 4.25 + n) * symbol, 1)


def average(v):
    return round(sum(v) / len(v), 2) if v else None


def read(log, since):
    out = []
    if log.exists():
        with open(log, encoding="utf-8") as f:
            for line in deque(f, maxlen=150000):
                try:
                    e = json.loads(line)
                    if e["t"] >= since:
                        out.append(e)
                except (ValueError, KeyError, TypeError):
                    pass
    return out


def summary(v, latest=None):
    """Latest, 1 hour average, 24 hour average, low and high from (time, value) pairs."""
    now = time.time()
    day = [(t, x) for t, x in v if x is not None and t > now - 86400]
    if not day:
        return None
    all_ = [x for _, x in day]
    return {"latest": day[-1][1] if latest is None else latest, "hour": average([x for t, x in day if t > now - 3600]),
            "day": average(all_), "low": min(all_), "high": max(all_)}


def work_out(packets, readings, hours):
    now = time.time()
    step = RANGES[hours]
    count = round(hours * 3600 / step)
    start = now - count * step
    heard, snr, rssi, noise, volts = ([[] for _ in range(count)] for _ in range(5))
    put = lambda where, t, x: where[int((t - start) // step)].append(x) if x is not None and start <= t < now else None
    kinds, ms, near, near_snr = Counter(), Counter(), Counter(), {}
    timed = 0
    for e in packets:
        if not start <= e["t"] < now:
            continue
        put(heard, e["t"], 1)
        put(snr, e["t"], e.get("snr"))
        put(rssi, e["t"], e.get("r"))
        name = KINDS.get(e.get("k"), "Other")
        kinds[name] += 1
        if e.get("ms"):
            ms[name] += e["ms"]
            timed += 1
        if e.get("n") and e.get("p") and e.get("k") in (4, 5, 6):    # flooded, so the last hop is who we really heard
            last = (e["p"][-2 * (e.get("s") or 1):], e.get("s") or 1)
            near[last] += 1
            if e.get("snr") is not None:
                near_snr.setdefault(last, []).append(e["snr"])
    # counters in the radio only go up, so the difference between two readings is what happened in between
    sent, busy, own = ([[0, 0] for _ in range(count)] for _ in range(3))
    for a, b in zip(readings, readings[1:]):
        gap = b["t"] - a["t"]
        i = int((b["t"] - start) // step)
        if not (0 < gap <= 1200 and 0 <= i < count):
            continue
        for key, where in (("sent", sent), ("rxa", busy), ("txa", own)):
            if a.get(key) is not None and b.get(key) is not None:
                where[i][0] += b[key] - a[key] if b[key] >= a[key] else b[key]     # it restarted
                where[i][1] += gap
    for e in readings:
        put(noise, e["t"], e.get("noise"))
        put(volts, e["t"], e.get("mv") and e["mv"] / 1000)
    series = {
        "heard": [round(len(x) * 3600 / step, 1) if x else None for x in heard],
        "sent": [round(a * 3600 / s, 1) if s else None for a, s in sent],
        "rssi": [average(x) for x in rssi], "snr": [average(x) for x in snr],
        "noise": [average(x) for x in noise], "battery": [average(x) for x in volts],
        "rxair": [min(100, round(a * 100 / s, 2)) if s else None for a, s in busy],
        "txair": [min(100, round(a * 100 / s, 2)) if s else None for a, s in own]}
    return {"start": start, "step": step, "hours": hours, "series": series, "total": sum(kinds.values()), "timed": timed,
            "kinds": [{"name": k, "count": n, "ms": round(ms[k])} for k, n in kinds.most_common()],
            "near": [(k, n, average(near_snr.get(k, []))) for k, n in near.most_common(40)]}


def table(packets, readings):
    now = time.time()
    per = Counter(int((now - e["t"]) // 3600) for e in packets if 0 <= now - e["t"] < 86400)
    rate = [(now - h * 3600 - 1, n) for h, n in sorted(per.items(), reverse=True)]
    rows = [("Signal of packets", "dBm", summary([(e["t"], e.get("r")) for e in packets])),
            ("SNR of packets", "dB", summary([(e["t"], e.get("snr")) for e in packets])),
            ("Background noise", "dBm", summary([(e["t"], e.get("noise")) for e in readings])),
            ("Battery", "V", summary([(e["t"], e["mv"] / 1000 if e.get("mv") else None) for e in readings])),
            ("Packets heard per hour", "", summary(rate, per.get(0, 0)))]
    return [{"name": n, "unit": u, **s} for n, u, s in rows if s]


def add_routes(app, hub, log):
    async def stats(request):
        try:
            hours = int(request.query.get("hours", "24"))
        except ValueError:
            hours = 24
        if hours not in RANGES:
            hours = 24
        readings = list(hub.telemetry.history)

        def job():
            packets = read(log(), time.time() - max(hours, 24) * 3600)
            return {**work_out(packets, readings, hours), "table": table(packets, readings)}
        out = await asyncio.to_thread(job)
        near = {}
        for (tag, size), n, snr in out["near"]:
            hop = hub.resolve(tag, size)[-1]
            name = hop["name"] or f"Unknown ({tag})"
            old = near.get(name)
            if old:                             # the same repeater, heard with short and long tags
                if snr is not None:
                    old["snr"] = snr if old["snr"] is None else round((old["snr"] * old["count"] + snr * n) / (old["count"] + n), 2)
                old["count"] += n
            else:
                near[name] = {"name": name, "count": n, "snr": snr, "guess": hop["guess"]}
        out["near"] = sorted(near.values(), key=lambda x: -x["count"])[:10]
        out["radio"] = hub.radio
        return web.json_response(out, headers={"Cache-Control": "no-store"})
    app.router.add_get("/stats", stats)
