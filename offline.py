"""Keeps map tiles on this PC. Run it directly to save an area; MeshReplay also uses it while running."""
import argparse, asyncio, math, os
from pathlib import Path
from urllib.parse import quote
import aiohttp
from aiohttp import web

MAPS = Path(__file__).resolve().parent / "maps"
VECTOR_INFO = "https://tiles.openfreemap.org/planet"
TERRAIN = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
FONT = "https://tiles.openfreemap.org/fonts/{stack}/{range}.pbf"
FONTS = ["Noto Sans Regular", "Noto Sans Bold", "Noto Sans Italic"]
RANGES = ["0-255", "256-511", "8192-8447", "9472-9727"]
HEADERS = {"User-Agent": "MeshReplay/1.0 (personal mesh radio viewer)"}
_session, _template = None, None


def session():
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(headers=HEADERS, timeout=aiohttp.ClientTimeout(total=20, connect=4))
    return _session


async def vector_url(z, x, y):
    global _template
    if _template is None:
        async with session().get(VECTOR_INFO) as r:
            r.raise_for_status()
            _template = (await r.json(content_type=None))["tiles"][0]
    return _template.format(z=z, x=x, y=y)


async def fetch(path, url):
    """Return the saved copy, or download and save it. None if neither is possible."""
    if path.exists():
        return path.read_bytes()
    try:
        if callable(url):
            url = await url()
        async with session().get(url) as r:
            if r.status != 200:
                return None
            data = await r.read()
    except Exception:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return data


def vector(z, x, y):
    return fetch(MAPS / "vector" / str(z) / str(x) / f"{y}.pbf", lambda: vector_url(z, x, y))


def terrain(z, x, y):
    return fetch(MAPS / "terrain" / str(z) / str(x) / f"{y}.png", TERRAIN.format(z=z, x=x, y=y))


def font(stack, rng):
    name = next((f for f in FONTS if f == stack.split(",")[0]), None)
    if not name or rng not in RANGES + [f"{i}-{i+255}" for i in range(0, 65536, 256)]:
        return asyncio.sleep(0, None)
    return fetch(MAPS / "fonts" / name / f"{rng}.pbf", FONT.format(stack=quote(name), range=rng))


def add_routes(app):
    def reply(data, kind):
        return web.Response(status=204) if data is None else web.Response(body=data, content_type=kind)

    async def tiles(request):
        i = request.match_info
        z, x, y = int(i["z"]), int(i["x"]), int(i["y"])
        if i["kind"] == "vector":
            return reply(await vector(z, x, y), "application/x-protobuf")
        return reply(await terrain(z, x, y), "image/png")

    async def fonts(request):
        return reply(await font(request.match_info["stack"], request.match_info["range"]), "application/x-protobuf")

    async def close(_):
        if _session and not _session.closed:
            await _session.close()

    app.router.add_get(r"/tiles/{kind:vector|terrain}/{z:\d+}/{x:\d+}/{y:\d+}", tiles)
    app.router.add_get(r"/tiles/font/{stack}/{range:\d+-\d+}", fonts)
    app.on_cleanup.append(close)


def tiles_around(lat, lon, km, z):
    dlat, dlon = km / 111.0, km / (111.0 * math.cos(math.radians(lat)))
    n = 2 ** z

    def xy(la, lo):
        r = math.radians(la)
        return int((lo + 180) / 360 * n), int((1 - math.asinh(math.tan(r)) / math.pi) / 2 * n)

    x0, y0 = xy(lat + dlat, lon - dlon)
    x1, y1 = xy(lat - dlat, lon + dlon)
    return [(z, x % n, y) for x in range(x0, x1 + 1) for y in range(max(y0, 0), min(y1, n - 1) + 1)]


async def save(lat, lon, km):
    jobs = []
    for z in range(0, 15):
        reach = max(km, 200) if z <= 10 else km      # wider at low detail, for the tilted horizon
        area = tiles_around(lat, lon, reach, z)
        jobs += [(vector, t) for t in area]
        if z <= 12:
            jobs += [(terrain, t) for t in area]
    jobs += [(font, (f, r)) for f in FONTS for r in RANGES]
    print(f"Saving {len(jobs)} map pieces within {km} km. Leave this window open.")
    done = failed = 0
    limit = asyncio.Semaphore(6)

    async def one(fn, args):
        nonlocal done, failed
        async with limit:
            if await fn(*args) is None:
                failed += 1
            done += 1
            if done % 250 == 0 or done == len(jobs):
                print(f"  {done} of {len(jobs)}")

    await asyncio.gather(*(one(f, a) for f, a in jobs))
    await session().close()
    size = sum(p.stat().st_size for p in MAPS.rglob("*") if p.is_file()) / 1e6
    if failed:
        print(f"{failed} pieces did not download. Run this again to fill the gaps.")
    else:
        print(f"Done. Your offline map is saved ({size:.0f} MB).")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--km", type=int, default=50)
    a = ap.parse_args()
    asyncio.run(save(a.lat, a.lon, a.km))
