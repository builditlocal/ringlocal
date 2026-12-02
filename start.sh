#!/bin/sh
# One-step setup and start. Run from this folder:  sh start.sh
set -e
cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker isn't installed (or isn't running yet)."
  echo "Install Docker Desktop from https://www.docker.com/products/docker-desktop/ , open it once, then run this again."
  exit 1
fi

mkdir -p recordings ring-data config

# Your own random password for the local live stream, created once.
if [ ! -f recorder.env ]; then
  PASS=$(LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 20)
  TZNAME=$(readlink /etc/localtime 2>/dev/null | sed 's#.*zoneinfo/##')
  printf 'RTSP_USER=ringlocal\nRTSP_PASS=%s\nTZ=%s\n' "$PASS" "${TZNAME:-UTC}" > recorder.env
  cat > ring-data/config.json <<EOF
{
  "mqtt_url": "mqtt://mosquitto:1883",
  "mqtt_options": "",
  "livestream_user": "ringlocal",
  "livestream_pass": "$PASS",
  "disarm_code": "",
  "enable_cameras": true,
  "enable_modes": false,
  "enable_panic": false,
  "location_ids": [],
  "hass_topic": "homeassistant/status",
  "ring_topic": "ring"
}
EOF
  echo "Created recorder.env and ring-data/config.json with a new stream password."
fi

if [ ! -f ring-data/ring-state.json ]; then
  echo
  echo "First run: sign in to Ring (email, password, then the code Ring sends you)."
  docker run -it --rm -v "$PWD/ring-data:/data" \
    --entrypoint /app/ring-mqtt/init-ring-mqtt.js tsightler/ring-mqtt
fi

docker compose pull
docker compose up -d
echo
echo "Running. Clips will be saved in: $PWD/recordings"
echo "Open the viewer at:  http://localhost:8090"
