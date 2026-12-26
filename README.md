# MeshReplay

A Windows desktop app for a MeshCore companion radio. It records what the radio hears, shows the route each message took on a map, and replays the traffic as a time-lapse.

## Features

- Channel and direct messages, with contacts you can add and remove
- Night-style map with contour lines, an MGRS grid and live grid references
- Signal paths showing which repeaters carried a message
- Time-lapse of everything heard over the last hour, day, week or month
- Message sounds, with a different one for direct messages and an on/off switch
- A simple black-and-white page for reading and sending from an old Kindle on the same Wi-Fi, protected by a PIN

## Setup

1. Install Python 3.12.
2. In this folder, run `pip install -r requirements.txt`.
3. Pair the radio in Windows Bluetooth settings, and disconnect it from your phone.
4. Double-click `MeshReplay.pyw`. If nothing happens, use `Start MeshReplay.bat` to see any errors.

## Your name and location

The first time you open MeshReplay, it asks for your location: move the map until the ring is over where you are, then press **Use this spot**. If your radio reports its own position, that is used instead.

Your name comes from your radio. To change it, open **Contacts > Set my name and location**. This renames the radio itself.

## Other ways to run it

To try it without a radio, run `python app.py --demo`.

For a radio with USB companion firmware, run `python app.py --port COM5`, using your own port.

## Offline map

Map pieces are saved as you look around. To save a whole area in advance:

    python offline.py --lat YOUR_LATITUDE --lon YOUR_LONGITUDE --km 50

## Kindle page

Open **Contacts** in MeshReplay to see the address and PIN, then type the address into the Kindle's web browser. MeshReplay must be running. The page uses plain HTTP, so only use it on a home network you trust.

## Private files

Messages, contacts, the packet log, your location and the Kindle PIN are stored in this folder. `.gitignore` keeps them out of GitHub.

## Credits

- Map drawing: MapLibre GL JS and maplibre-contour (see `licences`)
- Map data: OpenFreeMap, OpenMapTiles and OpenStreetMap contributors
- Terrain: Mapzen / AWS
