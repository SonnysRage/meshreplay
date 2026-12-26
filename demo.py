"""Made-up mesh, fed through the same code a real radio uses."""


async def load(hub):
    import random, time, sys
    app = sys.modules["__main__"]
    random.seed(4)
    paths = ["11", "2211", "332211", "44", "3322", "99" "11", "3311"]
    now = int(time.time())
    app.LOG.write_text("".join(__import__("json").dumps(
        {"t": now - 3600 + i * 30, "k": 5, "n": len(p) // 2, "p": p, "s": 1, "snr": 5, "text": "Demo Friend: test %d" % i}) + "\n"
        for i, p in enumerate(random.choice(paths) for _ in range(120))))
    hub.status = "Demo - made-up data"
    hub.me = {"name": "Demo Station", "key": "aa" + "0" * 62, "lat": 52.206, "lon": 0.123}
    hub.channels = {"0": "Public", "1": "#test"}
    for key, name, kind, lat, lon in [
        ("11", "Demo Hill repeater", 2, 52.250, 0.165), ("22", "Demo Moor repeater", 2, 52.345, 0.195),
        ("33", "Demo Peak repeater", 2, 52.455, 0.205), ("44", "Demo Town repeater", 2, 52.120, -0.025),
        ("55", "Demo Friend", 1, 52.543, 0.201)]:
        await hub.add_node(key + "0" * 62, name, kind, lat, lon, True)
    await hub.on_channel({"channel_idx": 0, "text": "Demo Walker: morning all", "path_len": 1, "path": "44", "SNR": 6.5})
    await hub.on_channel({"channel_idx": 0, "text": "Demo Friend: hello, how is the signal?",
                          "path_len": 4, "path": "33229911", "SNR": -4.25})
    await hub.add_message(chat="ch:0", sender="Demo Station", text="Loud and clear here", mine=True,
                          state="sent", repeats=[hub.resolve("11", 1)])
