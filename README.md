# RingLocal — save Ring motion & doorbell clips without a subscription

Built only from existing free projects:

| Piece | Project | Job |
|---|---|---|
| Ring bridge | [tsightler/ring-mqtt](https://github.com/tsightler/ring-mqtt) (uses [dgreif/ring-client-api](https://github.com/dgreif/ring)) | Signs in to Ring, publishes motion/ding events, turns each camera's live view into a local RTSP stream |
| Event bus | [eclipse-mosquitto](https://hub.docker.com/_/eclipse-mosquitto) | Carries the events |
| Recorder | ffmpeg + `recorder/record.sh` (~70 lines of glue) | On each event, records the live stream to an MP4 |
| Feit camera | [Frigate](https://github.com/blakeblackshear/frigate) (includes [go2rtc](https://github.com/AlexxIT/go2rtc) with Tuya support) | Streams the Feit floodlight, spots people/cars, records them; `recorder/frigate_clips.sh` copies each clip into `recordings/feit/` |
| Viewer | `viewer/` (small Python web app) | Browse/play/download/delete clips, change settings — http://localhost:8090 |

## How it works
Ring only stores event videos for Protect subscribers, but Live View is free.
When a camera reports motion or a doorbell press, the recorder opens that
camera's live stream and saves `CLIP_SECONDS` of it locally.

## Setup (Mac)
1. Install **Docker Desktop** and start it.
2. In Terminal:
   ```sh
   cd ~/Library/Mobile\ Documents/com~apple~CloudDocs/RingLocal
   sh start.sh
   ```
3. First run asks for your Ring email, password and 2FA code (once only).
   It stores a refresh token in `ring-data/ring-state.json` — treat that file like a password.

Clips land in `recordings/<camera_id>/<YYYY-MM-DD>/<HH-MM-SS>_motion.mp4` (or `_ding.mp4`).

## Feit floodlight camera (via Tuya Smart + Frigate) — currently OFF
RingLocal is set to Ring only. The Feit setup below is kept for later; when ready, follow the steps and start it with `docker compose --profile feit up -d` instead of step 6.

1. Install the **Tuya Smart** app (not Smart Life) and create an account.
2. In the **Feit Electric** app, remove the floodlight camera.
3. Reset the camera (hold its reset button until it beeps / the light flashes), then in Tuya Smart: **+ → Add Manually → Security & Video Surveillance → Smart Camera** and follow the QR-code pairing.
4. In Tuya Smart, open the camera → ✎ (top right) → **Device Information** → copy the **Virtual ID**.
5. Open `frigate.env` in TextEdit and fill in your Tuya Smart email, password and the Virtual ID. Save.
6. Run `docker compose up -d`.

Frigate records only when it sees a **person or car**; each activity (plus 5 s before and after) is copied to `recordings/feit/<date>/<time>_person.mp4` (or `_car`) within about a minute and appears in the viewer.
Frigate's own UI (live view, detection tuning, zones) is at http://localhost:8971 — the first-start admin password is in `docker compose logs frigate`.

If your Tuya password contains `& # + % ?` characters, the stream URL may break — change the password or ask for help encoding it.

## Viewer & settings
Open **http://localhost:8090** in Safari or Chrome.
- **Recordings** — clips grouped by day, filter by camera or Motion/Doorbell, click to play (← → for newer/older), download or delete.
- **Settings** — how many days to keep clips (or Forever), clip length, and friendly camera names. Saved to `config/settings.env`; the recorder picks changes up automatically (retention is enforced every 10 minutes).

To open it from your phone on home Wi-Fi, change `"127.0.0.1:8090:8090"` to `"8090:8090"` in `docker-compose.yml`, run `docker compose up -d`, then visit `http://<your-mac-name>.local:8090`. There's no password, so anyone on your Wi-Fi could then see the clips.

## Useful commands
```sh
docker compose logs -f recorder    # see events and saved files
docker compose logs -f ring-mqtt   # Ring connection / camera IDs
docker compose logs -f frigate     # Feit camera stream / detections
docker compose down                # stop everything
```
Watch a camera live in VLC: `rtsp://ringlocal:<RTSP_PASS>@localhost:8554/<camera_id>_live`

## Limitations to know
- **First few seconds are missed.** The stream takes ~3–6 s to start after motion fires; nothing before the event is captured.
- **The Mac must be on and awake** with Docker running (System Settings → prevent sleep, or run this on an always-on machine/NAS/Raspberry Pi — the same files work there).
- **Battery cameras** drain faster, since every event now starts a live stream.
- Events and video go through Ring's cloud; if your internet is down, nothing records.
- This folder is in iCloud Drive, so clips also sync to iCloud and count against that storage. Move the folder out of iCloud if you don't want that.
- ring-mqtt's author notes the project isn't intended to replace Ring Protect; it relies on Ring's unofficial API, which Ring can change.
