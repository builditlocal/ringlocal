# RingLocal

Save clips from your Ring camera on your own computer, and watch them in a simple web page.

When your camera picks up motion, or someone presses the doorbell, RingLocal opens the camera's live view and records a short clip to a folder on your computer. A small web page lists the clips by day so you can play, download or delete them, and choose how long to keep them.

It's put together from existing open-source projects, plus a little glue:

| Part | Project | What it does |
|---|---|---|
| Ring connection | [ring-mqtt](https://github.com/tsightler/ring-mqtt) (built on [ring-client-api](https://github.com/dgreif/ring)) | Signs in to your Ring account, reports motion and doorbell events, and makes each camera's live view available locally |
| Messages | [Eclipse Mosquitto](https://mosquitto.org/) | Passes the events along |
| Recorder | [FFmpeg](https://ffmpeg.org/) + `recorder/record.sh` | Saves a clip from the live view when an event comes in |
| Viewer | `viewer/` (small Python web page) | Browse, play, download and delete clips; change settings |

Video walkthrough: [Build It Local on YouTube](https://www.youtube.com/@builditlocal)

> Not affiliated with or endorsed by Ring LLC or Amazon. RingLocal records your camera's live view; it does not unlock any Ring plan features. It uses ring-mqtt, which relies on Ring's unofficial API, so a change on Ring's side could stop it working.

## What you need

- A Mac (Apple Silicon or Intel). The same files also work on Linux, a Raspberry Pi or a home server with Docker.
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), installed and opened once.
- Your Ring account email and password, and your phone for Ring's sign-in code.

## Setup

1. Download this project (green **Code** button, then **Download ZIP**) and unzip it. Rename the folder from `ringlocal-main` to `ringlocal` and move it into your home folder.
2. Open Terminal and go into the folder:
   ```sh
   cd ~/ringlocal
   ```
3. Run the start script:
   ```sh
   sh start.sh
   ```
   The first time, it asks for your Ring email, your password and the code Ring sends you. You only do this once. It saves a login token in `ring-data/ring-state.json`. **Keep that file private: anyone with it can get into your Ring account.**
4. Open **http://localhost:8090** in your browser.
5. Test it: make sure motion detection is on in the Ring app, then walk past the camera. A clip shows up about a minute later.

## Using the viewer

- **Recordings:** clips grouped by day. Filter by camera, or by motion versus doorbell. Click a clip to play it; the arrow keys move between clips.
- **Settings:** how many days to keep clips (or forever), how long each clip is, and a name for each camera. Older clips are deleted automatically.

Clips are saved as `recordings/<camera id>/<date>/<time>_motion.mp4` (or `_ding.mp4` for the doorbell).

## Keep it running

Recording only works while the computer is on and awake. Locking the screen is fine; sleep stops it.

On a Mac, this keeps it awake while plugged in (the screen still locks and turns off):

```sh
sudo pmset -c sleep 0
```

In Docker Desktop, turn on **Settings → General → Start Docker Desktop when you sign in** so it comes back after a restart.

## Useful commands

```sh
docker compose logs -f recorder    # see events and saved clips
docker compose logs -f ring-mqtt   # Ring connection and camera IDs
docker compose down                # stop everything
sh start.sh                        # start again
```

## Good to know

- The first few seconds after motion are missed while the live view starts.
- Battery-powered cameras drain a bit faster, since every event opens a live view.
- Everything goes through Ring's cloud, so it needs an internet connection.
- The viewer and the live stream are only reachable from the computer running RingLocal.
- Never share `ring-data/ring-state.json`, `ring-data/config.json` or `recorder.env`. They're listed in `.gitignore` so they don't get uploaded by accident.

## License

The RingLocal scripts and viewer are released under the MIT License (see `LICENSE`). ring-mqtt, Mosquitto and FFmpeg are separate projects under their own licenses; RingLocal downloads them as Docker images and doesn't include their code.
