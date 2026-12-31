"""Made-up mesh, fed through the same code a real radio uses. The people, relays and messages are invented."""


async def load(hub):
    import json, math, random, sys, time
    app = sys.modules["__main__"]
    random.seed(4)
    now = int(time.time())
    hub.status = "Demo - made-up data"
    hub.me = {"name": "Demo Station", "key": "aa" + "0" * 62, "lat": 53.094, "lon": -3.913}
    hub.channels = {"0": "Public", "1": "#test"}
    for key, name, kind, lat, lon in [
        ("11", "Summit Relay", 2, 53.068, -4.076), ("22", "Ridge Relay", 2, 53.128, -3.985),
        ("33", "Coast Relay", 2, 53.270, -3.830), ("44", "Forest Relay", 2, 53.050, -3.730),
        ("55", "Harbour Relay", 2, 53.140, -4.270), ("66", "Island Relay", 2, 53.255, -4.310),
        ("77", "Headland Relay", 2, 53.333, -3.850), ("88", "Moor Relay", 2, 53.090, -3.560),
        ("bb", "Quarry Relay", 2, 52.990, -3.940), ("cc", "Bay Relay", 2, 52.930, -4.130),
        ("dd", "Valley Relay", 2, 53.190, -3.420), ("ee", "Lake Relay", 2, 52.910, -3.600),
        ("a1", "Alex", 1, 53.310, -3.740), ("b2", "Sam", 1, 53.200, -4.330), ("c3", "Morgan", 1, 52.880, -4.210),
        ("d4", "Notice board", 3, 53.225, -4.130)]:
        await hub.add_node(key + "0" * 62, name, kind, lat, lon, True)
    for n in hub.nodes.values():                 # heard at different times, for the marker colours
        n["heard"] = now - random.choice([600, 1800, 9000, 15000, 40000, 70000, 200000])

    # a day of traffic for the time-lapse
    routes = [("Alex", "3322"), ("Alex", "773322"), ("Sam", "665511"), ("Sam", "5511"), ("Morgan", "ccbb"),
              ("Morgan", "ccbb11"), ("Alex", "dd8844"), ("Morgan", "ee44"), ("Sam", "66553322"), ("Alex", "3322")]
    lines = []
    for i in range(240):
        who, path = random.choice(routes)
        lines.append(json.dumps({"t": now - 82800 + i * 340, "k": 5, "n": len(path) // 2, "p": path, "s": 1,
                                 "snr": round(random.uniform(-9, 9), 2), "text": f"{who}: test {i}", "r": random.randint(-118, -72), "ms": random.randint(320, 900)}))
    for i in range(160):                         # and some of the other kinds of packet
        lines.append(json.dumps({"t": now - 82000 + i * 510, "k": random.choice([0, 1, 2, 2, 3, 4, 4, 8]), "n": 0, "p": "", "s": 1,
                                 "snr": round(random.uniform(-9, 9), 2), "r": random.randint(-118, -72), "ms": random.randint(200, 700)}))
    relays = [("11", -88), ("22", -97), ("44", -104), ("55", -113), ("88", -119)]    # recent ones, for the signal waterfall
    for i in range(330):
        last, usual = random.choice(relays)
        r = round(random.gauss(usual, 2.2))
        path = random.choice(["", "33", "77", "3377"]) + last
        lines.append(json.dumps({"t": now - round(10500 * (i / 330) ** 2.2) - 8, "k": random.choice([5, 5, 2, 4, 6]), "n": len(path) // 2,
                                 "p": path, "s": 1, "snr": max(-13, min(12, round((r + 110) / 1.6 + random.uniform(-2, 2), 2))),
                                 "r": r, "ms": random.randint(300, 1100), "f": 1}))
    lines.sort(key=lambda x: json.loads(x)["t"])
    app.LOG.write_text("\n".join(lines) + "\n")

    hear = lambda text, path, snr, ch=0: hub.on_channel(
        {"channel_idx": ch, "text": text, "path_len": len(path) // 2, "path": path, "SNR": snr})
    await hear("Sam: Morning all, clear skies over here", "665511", 4.5)
    await hear("Morgan: Anyone else getting the new relay by the bay?", "ccbb99", -2.25)
    await hub.add_message(chat="ch:0", sender="Demo Station", text="Loud and clear here", mine=True, state="sent",
                          repeats=[hub.resolve("22", 1), hub.resolve("11", 1), hub.resolve("2233", 1)])
    await hear("Test: one two", "44", 8, 1)
    alex = "dm:a1" + "0" * 62
    await hub.add_message(chat=alex, sender="Alex", text="Heading up at two, want to come?", mine=False, hops=2, snr=5.5,
                          path=hub.resolve("3322", 1), origin=[53.310, -3.740])
    await hub.add_message(chat=alex, sender="Demo Station", text="Yes, see you at the car park", mine=True, state="delivered")
    await hear("Alex: Signal is great from the headland today", "773322", 6.75)
    for m, ago in zip(hub.messages, (5400, 4100, 3900, 3000, 1500, 1320, 240)):
        m["time"] = now - ago

    # our own radio's readings
    sent, tele = 0, hub.telemetry
    for i in range(288):
        sent += random.choice([0, 0, 0, 1, 2])
        tele.history.append({"t": now - 86100 + i * 300, "mv": round(4160 - i * 0.9 + 12 * math.sin(i / 9)), "sent": sent,
                             "noise": -112 + round(4 * math.sin(i / 14)), "rxa": i * 14 + sent, "txa": sent // 2})
    tele.own = {"battery_mv": 3912, "percent": 70, "uptime_secs": 186400, "noise_floor": -112, "last_rssi": -94, "last_snr": 6.25,
                "tx_air_secs": 230, "rx_air_secs": 5230, "recv": 18233, "sent": 412, "queue_len": 0, "time": now}
