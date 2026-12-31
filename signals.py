"""Signal waterfall: how strong each packet was, and the background noise, over the last few minutes or hours."""
import asyncio, json, time
from collections import deque
from aiohttp import web

SPANS = (5, 30, 180)        # minutes that can be shown
MOST = 3000


def view(hub, e, seen=None):
    """One packet as the waterfall shows it. None if the radio did not say how strong it was."""
    if e.get("r") is None:
        return None
    tag, size, by, guess = "", e.get("s") or 1, None, False
    flooded = e["f"] if "f" in e else e.get("k") in (4, 5, 6)
    if e.get("n") and e.get("p") and flooded:       # flooded, so the last hop is who we really heard
        tag = e["p"][-2 * size:]
        seen = {} if seen is None else seen
        if (tag, size) not in seen:
            seen[tag, size] = hub.resolve(tag, size)[-1]
        by, guess = seen[tag, size]["name"] or f"Unknown {tag}", seen[tag, size]["guess"]
    who, text = e.get("who"), e.get("text") or ""
    if ": " in text:
        who, text = text.split(": ", 1)
    if hub.blocked and hub.is_blocked(who, e.get("key", "")):
        who, text = None, ""
    if not by and not e.get("n"):
        by = who or "Someone nearby"
    return {"t": e["t"], "k": e.get("k"), "r": e["r"], "snr": e.get("snr"), "ms": e.get("ms"), "by": by,
            "guess": guess, "hops": e.get("n") or 0, "who": who, "text": text}


def recent(log, since):
    out = deque(maxlen=MOST)
    if log.exists():
        with open(log, encoding="utf-8") as f:
            for line in deque(f, maxlen=20000):
                try:
                    e = json.loads(line)
                    if e["t"] >= since and e.get("r") is not None:
                        out.append(e)
                except (ValueError, KeyError, TypeError):
                    pass
    return list(out)


def add_routes(app, hub, log):
    async def signals(request):
        try:
            minutes = int(request.query.get("minutes", "5"))
        except ValueError:
            minutes = 5
        if minutes not in SPANS:
            minutes = 5
        since = time.time() - minutes * 60
        packets, seen = await asyncio.to_thread(recent, log(), since), {}
        # one noise reading from before the start, so the line begins at the top edge
        noise = {e["t"]: e["noise"] for e in list(hub.telemetry.history) + list(hub.telemetry.minute)
                 if e.get("noise") is not None and e["t"] > since - 400}
        return web.json_response({"packets": [view(hub, e, seen) for e in packets], "noise": sorted(noise.items())},
                                 headers={"Cache-Control": "no-store"})
    app.router.add_get("/signals", signals)
