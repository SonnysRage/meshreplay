"""The home Wi-Fi port, protected by a PIN. It has two things on it:
a plain black-and-white page for an old Kindle, and the full window (/app) for the Android app."""
import hashlib, hmac, ipaddress, json, secrets, socket, time
from html import escape
from pathlib import Path
from urllib.parse import quote
from aiohttp import web

PORT = 8766
KEYS = Path(__file__).resolve().parent / "kindle_pin.json"
QUICK = ["Received, thanks", "Yes", "No", "On my way", "Home now", "All OK here", "Radio check, can anyone hear me?"]
CSS = """*{box-sizing:border-box}body{margin:0;background:#fff;color:#000;font:24px/1.35 Helvetica,Arial,sans-serif}
a{color:#000;text-decoration:none}.top{background:#000;color:#fff;padding:12px 14px;font-weight:bold;font-size:26px;overflow:hidden}
.top a{color:#fff}.right{float:right}.pad{padding:12px 14px}.row{display:block;padding:14px;border-bottom:2px solid #000}
.name{font-weight:bold}.when{float:right;font-size:19px;padding-left:10px}.text{word-wrap:break-word}.small{font-size:19px}
.me{border-left:12px solid #000}.btn,button{display:block;width:100%;margin:0 0 12px;padding:15px;border:3px solid #000;background:#fff;color:#000;font:bold 24px Helvetica,Arial,sans-serif;text-align:center;-webkit-appearance:none;border-radius:0}
.dark{background:#000;color:#fff}input[type=text],input[type=tel],textarea{width:100%;padding:12px;margin:0 0 12px;border:3px solid #000;font:26px Helvetica,Arial,sans-serif;-webkit-appearance:none;border-radius:0}
.note{border:3px solid #000;padding:12px;margin:0 0 12px;font-weight:bold}"""


def load_keys():
    try:
        k = json.loads(KEYS.read_text(encoding="utf-8"))
        if k["pin"] and k["key"]:
            return k
    except (OSError, ValueError, KeyError, TypeError):
        pass
    k = {"pin": f"{secrets.randbelow(10**6):06d}", "key": secrets.token_hex(32)}
    KEYS.write_text(json.dumps(k), encoding="utf-8")
    return k


def lan_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))         # sends nothing, just asks which network card would be used
            return s.getsockname()[0]
        except OSError:
            return None


def page(title, body, script=""):
    return web.Response(content_type="text/html", charset="utf-8", headers={"Cache-Control": "no-store"}, text=(
        '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{CSS}</style></head><body>{body}{script}</body></html>"))


def watch(version):
    """Old-browser script: ask every 15 seconds, redraw only when something changed (saves e-ink flashing)."""
    return ('<script type="text/javascript">setInterval(function(){var x=new XMLHttpRequest();x.open("GET","/v?"+new Date().getTime(),true);'
            'x.onreadystatechange=function(){if(x.readyState==4&&x.status==200&&x.responseText!="' + version + '")location.reload(true)};'
            'x.send(null)},15000)</script><noscript><meta http-equiv="refresh" content="30"></noscript>')


def when(t):
    day = time.strftime("%d %b ", time.localtime(t)) if time.localtime(t)[:3] != time.localtime()[:3] else ""
    return day + time.strftime("%H:%M", time.localtime(t))


def make_app(hub):
    keys = load_keys()
    session = hmac.new(keys["key"].encode(), b"session" + keys["pin"].encode(), hashlib.sha256).hexdigest()
    stamp = hmac.new(keys["key"].encode(), b"form" + keys["pin"].encode(), hashlib.sha256).hexdigest()
    wrong = []                                  # times of recent wrong PINs
    sent = {}                                   # form ids already used, so a reload cannot send twice

    def names():
        out = {f"ch:{i}": n for i, n in hub.channels.items()}
        for n in hub.nodes.values():
            if n.get("contact") and n.get("type") in (1, 3) and not hub.is_blocked(key=n["key"]):
                out[f"dm:{n['key']}"] = n["name"] or n["key"][:8]
        for m in hub.visible():
            if m["chat"].startswith("dm:") and m["chat"] not in out and not m["mine"]:
                out[m["chat"]] = m["sender"]
        return out

    def version():
        seen = hub.visible()
        m = seen[-1] if seen else {"id": 0}
        states = sum(1 for x in seen[-30:] if x.get("state") == "delivered") + sum(len(x["repeats"]) for x in seen[-30:])
        return f"{m['id']}.{len(seen)}.{states}.{int(bool(hub.status.startswith(('Connected', 'Demo'))))}"

    def foot():
        ok = hub.status.startswith(("Connected", "Demo"))
        return "" if ok else f'<div class="pad"><div class="note">Radio: {escape(hub.status)}</div></div>'

    @web.middleware
    async def guard(request, handler):
        try:
            ip = ipaddress.ip_address(request.remote)
            ipaddress.ip_address(request.host.rsplit(":", 1)[0])     # must be opened by number, not a web name
        except ValueError:
            raise web.HTTPForbidden()
        if not (ip.is_private or ip.is_loopback):
            raise web.HTTPForbidden()
        if request.path not in ("/pin", "/hello", "/login") and not hmac.compare_digest(request.cookies.get("k", ""), session):
            if request.path in ("/v", "/ws", "/log", "/telemetry", "/stats"):
                raise web.HTTPForbidden()
            raise web.HTTPFound("/pin")
        return await handler(request)

    async def check_pin(request):
        """200 if the PIN is right, 403 if wrong, 429 if there have been too many wrong tries."""
        now = time.monotonic()
        wrong[:] = [t for t in wrong if now - t < 600]
        given = str((await request.post()).get("pin", "")).strip()
        if len(wrong) >= 5:
            return 429
        if hmac.compare_digest(given.encode(), keys["pin"].encode()):
            wrong.clear()
            return 200
        wrong.append(now)
        return 403

    async def hello(request):
        """Lets the phone app find this PC, and prove it is the same one before handing over its key."""
        n = request.query.get("n", "")[:64]
        proof = hmac.new(session.encode(), b"hello" + n.encode(), hashlib.sha256).hexdigest()
        return web.Response(text="MeshReplay " + proof, headers={"Cache-Control": "no-store"})

    async def login(request):
        code = await check_pin(request)
        return web.Response(status=code, text=session if code == 200 else "", headers={"Cache-Control": "no-store"})

    async def pin(request):
        note = ""
        if request.method == "POST":
            code = await check_pin(request)
            if code == 429:
                note = "Too many wrong tries. Wait 10 minutes."
            elif code == 200:
                r = web.HTTPFound("/")
                r.set_cookie("k", session, max_age=60 * 60 * 24 * 365, httponly=True)
                raise r
            else:
                note = "That PIN is not right."
        return page("MeshReplay", '<div class="top">MESHREPLAY</div><div class="pad">'
                    + (f'<div class="note">{note}</div>' if note else "")
                    + '<p>Type the PIN shown under Contacts in MeshReplay on your PC.</p><form method="post" action="/pin">'
                      '<input type="tel" name="pin" maxlength="6" autocomplete="off"><button class="dark">Open</button></form></div>')

    async def home(_):
        last = {}
        for m in hub.visible():
            last[m["chat"]] = m
        every = names()
        shown = sorted((c for c in every if c in last), key=lambda c: -last[c]["time"])
        shown += [c for c in every if c not in last and c.startswith("ch:")]
        rows = ""
        for c in shown:
            m = last.get(c)
            rows += (f'<a class="row" href="/chat?c={quote(c)}"><span class="when">{when(m["time"]) if m else ""}</span>'
                     f'<div class="name">{escape(every[c])}{" (direct)" if c.startswith("dm:") else ""}</div>'
                     + (f'<div class="text">{escape("You" if m["mine"] else m["sender"])}: {escape(m["text"][:70])}</div>' if m else '<div class="small">Quiet so far</div>') + "</a>")
        return page("MeshReplay", f'<div class="top"><a class="right" href="/people">People</a>MESHREPLAY</div>{foot()}{rows}', watch(version()))

    async def people(_):
        rows = "".join(f'<a class="row name" href="/chat?c={quote(c)}">{escape(n)}</a>'
                       for c, n in sorted(names().items(), key=lambda x: x[1].lower()) if c.startswith("dm:"))
        return page("People", '<div class="top"><a href="/">&lsaquo; Back</a></div>' + (rows or '<div class="pad">No contacts yet. Add them on your PC.</div>'))

    def chosen(c):
        every = names()
        if c not in every:
            raise web.HTTPFound("/")
        return every[c]

    async def chat(request):
        c = request.query.get("c", "")
        name = chosen(c)
        rows = ""
        for m in [m for m in hub.visible() if m["chat"] == c][-15:][::-1]:       # newest first, so no scrolling
            info = ""
            if m["mine"]:
                n = len(m["repeats"])
                info = "Delivered" if m.get("state") == "delivered" else f"Heard {n} repeat{'s' if n != 1 else ''}" if n else "Sent"
            rows += (f'<div class="row{" me" if m["mine"] else ""}"><span class="when">{when(m["time"])}</span>'
                     f'<div class="name">{escape("You" if m["mine"] else m["sender"])}</div><div class="text">{escape(m["text"])}</div>'
                     + (f'<div class="small">{info}</div>' if info else "") + "</div>")
        return page(name, f'<div class="top"><a href="/">&lsaquo; {escape(name[:26])}</a></div>{foot()}'
                    f'<div class="pad" style="padding-bottom:0"><a class="btn dark" href="/write?c={quote(c)}">Write a message</a></div>'
                    + (rows or '<div class="pad">No messages yet.</div>'), watch(version()))

    def form(c, name, text="", note=""):
        hidden = (f'<input type="hidden" name="c" value="{escape(c)}"><input type="hidden" name="s" value="{stamp}">'
                  f'<input type="hidden" name="id" value="{secrets.token_hex(8)}">')
        quick = "".join(f'<button name="quick" value="{i}">{escape(q)}</button>' for i, q in enumerate(QUICK))
        return page("Write", f'<div class="top"><a href="/chat?c={quote(c)}">&lsaquo; To {escape(name[:24])}</a></div><div class="pad">'
                    + (f'<div class="note">{escape(note)}</div>' if note else "")
                    + f'<form method="post" action="/send">{hidden}<input type="text" name="text" maxlength="130" autocomplete="off" value="{escape(text)}">'
                      f'<button class="dark">Send</button></form><p class="small">Or tap one to send it straight away:</p>'
                      f'<form method="post" action="/send">{hidden}{quick}</form></div>')

    async def write(request):
        c = request.query.get("c", "")
        return form(c, chosen(c))

    async def send(request):
        d = await request.post()
        if not hmac.compare_digest(str(d.get("s", "")), stamp):
            raise web.HTTPForbidden()
        c = str(d.get("c", ""))
        name = chosen(c)
        back = web.HTTPFound(f"/chat?c={quote(c)}")
        q = str(d.get("quick", ""))
        text = QUICK[int(q)] if q.isdigit() and int(q) < len(QUICK) else str(d.get("text", "")).strip()
        if not text:
            return form(c, name, note="Type a message first.")
        if len(text.encode()) > 130:
            return form(c, name, text, "Too long. Keep it under 130 characters.")
        one = str(d.get("id", ""))
        if one in sent:
            raise back
        sent[one] = True
        while len(sent) > 200:
            sent.pop(next(iter(sent)))
        try:
            done = await hub.send(c, text)
        except Exception as e:
            print("Kindle send failed:", e)
            done = None
        if not done:
            return form(c, name, text, "Not sent. Is the radio connected?")
        raise back

    async def changed(_):
        return web.Response(text=version(), headers={"Cache-Control": "no-store"})

    app = web.Application(middlewares=[guard], client_max_size=8192)
    app.router.add_route("*", "/pin", pin)
    app.router.add_get("/hello", hello)
    app.router.add_post("/login", login)
    hub.share(app)                              # /app and what it needs
    app.router.add_get("/", home)
    app.router.add_get("/people", people)
    app.router.add_get("/chat", chat)
    app.router.add_get("/write", write)
    app.router.add_post("/send", send)
    app.router.add_get("/v", changed)
    return app, keys["pin"]


async def start(hub):
    """Open the Kindle page. Any trouble here must never stop the main app."""
    try:
        app, pin = make_app(hub)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", PORT).start()
        hub.kindle = {"port": PORT, "pin": pin}
        return runner
    except Exception as e:
        print("The Kindle page could not start:", e)
