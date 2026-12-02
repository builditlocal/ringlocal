#!/bin/sh
# Listens for Ring motion / doorbell events from ring-mqtt and saves a clip
# of the camera's live stream to /recordings/<camera_id>/<date>/<time>_<event>.mp4
# Clip length and retention are read from /config/settings.env (edited by the
# viewer's Settings page) every time, so changes apply without a restart.
set -u

apk add --no-cache ffmpeg mosquitto-clients tzdata >/dev/null

MQTT_HOST=${MQTT_HOST:-mosquitto}
RTSP_HOST=${RTSP_HOST:-ring-mqtt}
OUT=/recordings
SETTINGS=/config/settings.env
AUTH=""
[ -n "${RTSP_USER:-}" ] && AUTH="${RTSP_USER}:${RTSP_PASS}@"

mkdir -p "$OUT" /tmp/locks
log() { echo "[$(date '+%F %T')] $*"; }

# setting NAME DEFAULT -> whole-number value from settings.env, else default
setting() {
  v=$(grep -E "^$1=[0-9]+[[:space:]]*$" "$SETTINGS" 2>/dev/null | tail -n1 | cut -d= -f2 | tr -d '[:space:]')
  echo "${v:-$2}"
}

record() {
  id=$1; kind=$2
  # one recording per camera at a time
  if ! mkdir "/tmp/locks/$id" 2>/dev/null; then
    log "$id already recording, ignoring $kind"; return
  fi
  secs=$(setting CLIP_SECONDS 60)
  dir="$OUT/$id/$(date +%F)"; mkdir -p "$dir"
  file="$dir/$(date +%H-%M-%S)_$kind.mp4"
  log "START $kind on $id (${secs}s) -> $file"
  # write to .part first so the viewer never shows a half-written clip
  if ffmpeg -nostdin -loglevel error -rtsp_transport tcp \
      -i "rtsp://${AUTH}${RTSP_HOST}:8554/${id}_live" \
      -t "$secs" -c:v copy -c:a aac -movflags +faststart -f mp4 -y "$file.part"; then
    mv "$file.part" "$file" && log "SAVED $file"
  else
    rm -f "$file.part"; log "FAILED $file (see ffmpeg error above)"
  fi
  rmdir "/tmp/locks/$id"
}

# retention cleanup every 10 minutes (RETENTION_DAYS=0 keeps everything)
( while true; do
    days=$(setting RETENTION_DAYS 30)
    if [ "$days" -gt 0 ]; then
      find "$OUT" -type f \( -name '*.mp4' -o -name '*.jpg' \) -mmin +$((days * 1440)) -delete
    fi
    find "$OUT" -type f -name '*.part' -mmin +60 -delete
    find "$OUT" -mindepth 1 -type d -empty -delete
    sleep 600
  done ) &

log "Waiting for Ring events (clip length $(setting CLIP_SECONDS 60)s, keep $(setting RETENTION_DAYS 30) days)..."
while true; do
  # -R skips stale retained messages so old states don't trigger recordings
  mosquitto_sub -h "$MQTT_HOST" -v -R \
      -t 'ring/+/camera/+/motion/state' \
      -t 'ring/+/camera/+/ding/state' |
  while read -r topic state; do
    [ "$state" = "ON" ] || continue
    id=$(echo "$topic" | cut -d/ -f4)
    kind=$(echo "$topic" | cut -d/ -f5)
    record "$id" "$kind" &
  done
  log "Lost MQTT connection, retrying in 5s"
  sleep 5
done
