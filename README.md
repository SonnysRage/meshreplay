<p align="center"><img src="static/logo.png" width="120" alt="MeshReplay logo"></p>
<h1 align="center">MeshReplay</h1>
<p align="center"><b>See where your mesh messages really went.</b><br>A Windows desktop app for MeshCore companion radios.</p>
<p align="center">
<img src="https://img.shields.io/badge/Windows-10%20%2F%2011-c9a45c?style=flat-square&labelColor=141311" alt="Windows 10 and 11">
<img src="https://img.shields.io/badge/Python-3.12-c9a45c?style=flat-square&labelColor=141311" alt="Python 3.12">
<img src="https://img.shields.io/badge/radio-MeshCore%20companion-c9a45c?style=flat-square&labelColor=141311" alt="MeshCore companion radio">
<img src="https://img.shields.io/badge/licence-MIT-c9a45c?style=flat-square&labelColor=141311" alt="MIT licence">
</p>

![A day of mesh traffic replayed as arcs on a black radar map with yellow outlines](docs/timelapse.jpg)

MeshReplay connects to your radio over Bluetooth and records what it hears. It draws the route each message took from repeater to repeater, and lets you play back the last hour, day, week or month. You can send messages from it too.

*Every screenshot uses the built-in demo. The people, relays and messages are made up.*

[Features](#features) · [Get started](#get-started) · [Android app](#android-app) · [Kindle page](#kindle-page) · [Offline map](#offline-map) · [Privacy](#privacy) · [Fixes](#if-something-goes-wrong)

## Features

### Follow a message across the map

Click a message to see which repeaters carried it, how far each hop was and the total distance. A dashed arc means a repeater on the way hasn't shared its position.

![A message traced through three relays to your station](docs/path.jpg)

### Replay the traffic

**Time-lapse** plays back every packet your radio recorded. Links go from green to yellow to orange as they get busier, and the busiest repeaters are listed underneath.

On a busy mesh there can be thousands of links, so it starts with the busiest 40. Press **Main links** to switch to 250 or all of them. Point at a repeater to see only its links.

MeshCore packets only carry a short code for each repeater. When several share a code, MeshReplay picks the likeliest one, so some long links may be wrong.

### See how your radio is doing

The **Stats** tab charts packets heard and sent, signal, SNR, noise, airtime and battery over the last 6 hours, day, week or month. Below the chart are the types of packet heard, the repeaters you hear directly and a table of averages, lows and highs. **Save CSV** exports the chart data.

![Charts and tables of packets, signal, noise and battery](docs/stats.jpg)

Your own radio is read over Bluetooth once a minute, which uses no airtime. History only builds up while MeshReplay is open. Airtime by packet type and battery percentage are estimates, and older radio firmware may not report everything.

### Watch signals come in

Click **Battery** or **Noise** at the top of the map for the signal waterfall. Every packet your radio hears shows up as a streak: further right is stronger, green to yellow to white is clearer, and longer streaks took more airtime. The orange line is background noise. Switch between the last 5 minutes, 30 minutes and 3 hours, and point at a streak to see which repeater it came from.

![Packets glowing green and yellow on the signal waterfall, with an orange line for background noise](docs/waterfall.jpg)

It's handy for finding the best spot for a radio or comparing antennas. It only shows the channel your radio is tuned to, so it isn't a full spectrum analyser. LoRa can read signals below the noise, so streaks to the left of the line are normal.

### Check another radio

To check another radio, open **Contacts**, press **Telemetry** next to it, then **Request telemetry**. It has to be in your contacts, and many won't answer: repeaters often need a password, and people have to allow it. Requests use shared airtime, so MeshReplay only sends one when you ask.

### Channels and direct messages

Read and reply to channels and people in one window. Your own messages show how many repeats were heard, or when a direct message was delivered. Right-click a message to reply, copy it or see its details.

If no repeater was heard, or a direct message wasn't delivered, right-click your message and choose **Send again**. On a phone, press and hold it. Within an hour it goes out as the same message, so people who already have it shouldn't see it twice. Your radio can miss a repeat, so "no repeats heard" doesn't always mean it wasn't passed on.

Channel and direct messages have different sounds. Click the bell to choose **All messages**, **Direct messages only** or **Off**.

![A direct message conversation with its signal path](docs/direct.jpg)

### Block people

Right-click a message and choose **Block** to hide everything from that person, with no sound, including on the Kindle page. To undo it, open **Contacts** and scroll down to **Blocked**.

Channel messages only carry a name, so someone who changes theirs could get around a channel block. Direct messages are matched to their radio, so a new name doesn't help there. Blocking only affects what you see: your radio still receives the messages.

### A radar-style map

- Flat and black, with yellow coastlines and borders, faint waves on the sea, and messages and menus styled like a terminal
- County borders for the UK and country borders elsewhere, built in so they work offline
- Roads, lakes and smaller towns that only appear as you zoom in
- Live MGRS grid reference under your mouse

| Marker | Meaning |
|---|---|
| Radio mast | Repeater |
| Radio mast with a base line | Room server |
| Ringed dot | Person |
| Logo in a green ring | You |

Marker colours show when each one was last heard: **white** within an hour, **yellow** within 6 hours, **orange** within a day, and **green** if it was longer ago or isn't known.

## Get started

**You need** Windows 10 or 11, Python 3.12, and a radio running MeshCore **companion** firmware. Other Python 3 versions may work but haven't been tested.

1. **Download it.** Press the green **Code** button, choose **Download ZIP** and unzip it.
2. **Install the parts.** Open a terminal in that folder and run:
   ```
   pip install -r requirements.txt
   ```
3. **Pair your radio** in Windows Bluetooth settings, and disconnect it from your phone. It can only talk to one at a time.
4. **Open MeshReplay** by double-clicking `MeshReplay.pyw`.

No radio yet? Try the demo:

```
python app.py --demo
```

### Set your name and location

The first time it opens, move the map until the ring is over where you are, then press **Use this spot**. If your radio reports its own position, that is used instead.

Your name comes from your radio. You can change it here or later under **Contacts > Set my name and location**. This renames the radio itself.

![Choosing your location with the ring on the map](docs/setup.jpg)

### Other ways to connect

| Command | Use it when |
|---|---|
| `python app.py --port COM5` | your radio has USB companion firmware (use your own port) |
| `python app.py --name MyRadio` | you have more than one radio nearby |

## Android app

Use MeshReplay from your phone while the radio stays connected to your PC: messages, contacts, the map, the time-lapse, stats and the signal waterfall.

![Messages, a signal path and the time-lapse on a phone](docs/phone.jpg)

1. Keep MeshReplay open on the PC, and put the phone on the same Wi-Fi.
2. Download [`MeshReplay.apk`](android/MeshReplay.apk) on the phone and open it. Android will ask you to allow the install.
3. Open the app. It looks for your PC by itself.
4. Type the PIN shown under **Contacts** on the PC. You only need to do this once.

If it can't find the PC, type the address shown under **Contacts**. If Windows Firewall asks, allow Python on **private networks** only.

It needs Android 7 or later and works on your home network, not over the internet. It has no background notifications, so sounds only play while it's open. Anyone on your network with the PIN can use the full app and send messages as you. The connection isn't encrypted, so use it only on a home network you trust.

The source is in [`android`](android), and `build.sh` builds it on Ubuntu 24.04.

## Kindle page

Turn an old Kindle into a message screen. It's plain black and white, checks for new messages every 15 seconds and has one-tap replies.

![Reading and writing messages on a Kindle](docs/kindle.png)

1. Put the Kindle on the same Wi-Fi as your PC and keep MeshReplay open.
2. In MeshReplay, open **Contacts** to find the address and PIN.
3. Type the address into the Kindle's web browser, then enter the PIN.

If Windows Firewall asks, allow Python on **private networks** only. The page isn't encrypted, so use it only on a home network you trust.

## Offline map

The coastlines and borders are built in. The rest of the map saves each piece as you look at it. To save a whole area before you lose your connection:

```
python offline.py --lat YOUR_LATITUDE --lon YOUR_LONGITUDE --km 50
```

A big area can take a while and use a lot of disk space.

## Privacy

There's no account and no tracking. These stay in the MeshReplay folder on your PC, and `.gitignore` keeps them out of GitHub:

| File | What's in it |
|---|---|
| `history.json` | Messages and contacts |
| `packets.jsonl` | Every packet heard, for the time-lapse, stats and signal waterfall |
| `telemetry.jsonl` | Your radio's battery, noise and airtime readings, for the last month |
| `station.json` | Your location, if you set one |
| `blocked.json` | People you've blocked |
| `kindle_pin.json` | The PIN for the phone app and Kindle page |

The app does go online to fetch map pieces, so the map services can see which areas you look at. Messages you send go out over the mesh as normal.

## If something goes wrong

| Problem | Try this |
|---|---|
| Nothing opens | Run `Start MeshReplay.bat`, which shows any error |
| It can't find the radio | Disconnect your phone from the radio, and check it's paired in Windows |
| No sound | Click the bell and check it isn't set to **Off**, then check **System sounds** in the Windows volume mixer |
| The Kindle page won't load | Check both are on the same Wi-Fi and that Python is allowed through the firewall on private networks |
| The phone app can't find the PC | Close MeshReplay on the PC, wait 30 seconds and open it again. Check both are on the same Wi-Fi and that Python is allowed through the firewall on private networks |
| Recording has gaps | It only records while it's open and the PC is awake |

## Credits

- Map drawing by [MapLibre GL JS](https://github.com/maplibre/maplibre-gl-js), with its licence in [`licences`](licences)
- Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, served by [OpenFreeMap](https://openfreemap.org) using [OpenMapTiles](https://openmaptiles.org)
- UK boundaries from the [Office for National Statistics](https://geoportal.statistics.gov.uk), licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Contains OS data © Crown copyright and database right
- Other coastlines and borders from [Natural Earth](https://www.naturalearthdata.com), through [world-atlas](https://github.com/topojson/world-atlas)
- [Cascadia Mono](https://github.com/microsoft/cascadia-code) font, under the SIL Open Font Licence
- Radio connection by the [meshcore](https://pypi.org/project/meshcore/) Python library

MeshReplay is an independent hobby project and isn't an official MeshCore app.

## Licence

[MIT](LICENSE). You're free to use, change and share it, as long as you keep the licence notice. The map library, font and boundary data keep their own licences.
