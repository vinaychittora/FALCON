# Operation, data and troubleshooting

Day-to-day use is in the [user guide](USER_GUIDE.md). This page covers where data lives,
backups, and what to do when something goes wrong.

## Where things are stored

Everything private is under `data/` on the inference computer. Treat the whole folder
as private and never put it in Git.

| Location | Contents |
| --- | --- |
| `data/falcon.sqlite3` (+ `-wal`, `-shm`) | The authority: observations, reviews and their audit trail, clip records, sessions, sensor readings, paired nodes, camera profile |
| `data/evidence/` | Saved recordings: one video per stay with sound (MP4) and sound records (WAV) |
| `data/samples/` | Media test uploads (originals) |
| `data/settings.json` | Analysis settings, including the optional site location |
| `data/private/camera.key` | Key that encrypts camera passwords and node pairing keys |
| `data/private/appliance.json` | Automatic start on or off (its `source` is only the fallback while no source is recorded) |
| `data/state/last-source.json` | The field source that last started observing (`camera` or `node:<id>`, no secret); the automatic start resumes it while it still exists |
| `data/private/server.log` | Log of a server started with `make start` |
| `data/logs/*.jsonl` | Append-only compatibility copies of observations and reviews; `retention.jsonl` lists every recording removed |
| `data/taxa/` | Local species list and iNaturalist response cache |
| `models/` | Downloaded model weights (can be downloaded again), and the speech detector file placed by hand (`models/silero-vad/`) |

On a sensor node: settings in `/etc/falcon-node/node.conf`, switches and camera settings in
`/var/lib/falcon-node/state.json`, and readings not yet collected in
`/var/lib/falcon-node/spool.sqlite3`.

## What is kept

- Each stay of an animal is one continuous video with the microphone sound, from 5 seconds
  before the first detection until 15 seconds pass with nothing detected, in parts of at
  most 10 minutes. A sound record covers the stretch in which a bird keeps calling, by the
  same rule.
- Retention runs once a day at 22:00 UTC (03:30 in India), whatever the computer's own
  time zone, with an hourly pass in between (rules since 12 Dec 2026):
  - **Confirm** or **Correct**: record and recording kept for good.
  - **Discard** / **Not an animal**: the hourly pass removes the recording once the
    decision is an hour old (until then Undo brings it back); the daily run then removes
    the record completely. A recording another kept record uses stays. One line per
    removed record goes to `data/logs/discarded-records.jsonl` first.
  - No decision, shown or hidden: the whole visit or sound bout is removed 7 days after
    capture.
  - **Unsure**: the recording goes after 60 days; the record, picture and details stay.
  - Uncertain sound (a bout that would only be hidden) is removed by the hourly pass once
    the bout is closed; `data/logs/sound-not-saved.jsonl` has one line a day with the
    count and names.
  - Night pictures below 0.50 (since 13 Dec 2026): a picture visit closed in true night
    (`sun_phase` "night", twilight excluded) whose best species score is below 0.50 and
    whose records are all unreviewed is removed by the hourly pass 30 minutes after it
    closed, with its stay recording only when every record in it goes. Visits closed
    before `data/logs/night-floor-since.txt` stay. One line per visit (pass
    `night-floor`) goes to `retention.jsonl` first; `data/logs/night-pictures-not-saved.jsonl`
    has one line a day. Floor and night test are constants in `services/retention.py`.
  - The very first run only writes a report (`data/logs/retention-dry-run.json`). Before
    the first run that deletes, the database is copied once to `data/backups/`.
  - `python -m app.services.retention report` (in `backend/`) prints, read only, what the
    next runs would remove.
- What these rules can lose: a real bird that called faintly or once, and a real night
  animal the model scored low. A confirmed or corrected record is never removed by them.
- Sound that leaves the computer: the friends' copy (made the first time a friend opens a
  clip, `*.shared.mp4` beside the recording) and the Camtrap DP export have detected speech
  silenced; the recordings themselves stay complete. The *Complete FALCON archive* keeps
  complete sound and is for your own keeping, not for sharing.
- A stay from an IP camera with Mask people off is kept as the camera's own video packets;
  a small 640 px copy (`*.small.mp4`, about 5 MB a minute) beside it plays in browsers
  that cannot play H.265.
- Media tests are temporary: **End test session** removes that session's uploads and results.
- At start-up, half-written temporary files from a power cut are removed; a clip that was
  completely written is kept and marked partial.

## Backup and restore

1. Stop observing, then `make stop`.
2. Copy the whole `data/` folder to private storage (an encrypted disk). Include
   `data/private/camera.key`; without it saved camera passwords and node pairing keys cannot
   be unlocked (re-enter them, or pair the node again).
3. `make start`.

To restore, stop FALCON, put the folder back with owner-only permissions, and start. Do not
copy the database while FALCON is running: the WAL file holds recent changes.

The *Complete FALCON archive* (Export page) is a portable copy of all field records, clips
and review history with checksums, which is useful as an extra backup.

## Clocks

Detections are timed by the inference computer's clock; weather readings by the node's
clock, which FALCON corrects automatically when the node has no internet. Keep the
inference computer on network time (`timedatectl` shows "System clock synchronized: yes").
A session started without a synchronized clock is marked in the data and in exports.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| The page does not load | `make status`; `make start`. Under the service: `systemctl --user status falcon.service`. |
| Port 8000 already in use | Another FALCON (or `make dev`) is running. Stop it first. |
| The friends' view page | It runs beside FALCON and listens only on 127.0.0.1 port 8081. Set `FALCON_REMOTE_VIEW_ENABLED=0` in the environment FALCON starts with to switch it off. |
| "Build the local species list" | `make taxa`, or **Species → Refresh taxa** while nothing is being analyzed. |
| Live picture never appears | Check the source on **Sensors** (node streaming? camera address and password?). The status bar shows "Reconnecting" while FALCON retries. |
| "Another analysis is running" | FALCON analyzes one source at a time. Stop the live observation or pause the media test. |
| No bird calls | Check the sound on **System → Live status**. Low-quality camera audio (8 kHz) limits BirdNET. |
| Recordings are not being saved | The Live page shows why; usually low disk space. |
| Sensor node offline | See the node checks in [SENSOR_NODE.md](SENSOR_NODE.md#checks-and-troubleshooting). |
| GPU out of memory | FALCON falls back to the CPU at a lower rate. Choose BioCLIP 2 instead of 2.5 in **System → Configuration**. |
| Startup failure | Read `data/private/server.log` (manual start) or `journalctl --user -u falcon.service`. Remove passwords, locations and paths before sharing a log. |

`make test`, `make lint` and `make build` check the software. They do not measure
species accuracy or long-term field reliability; see `docs/validation/` for the
measurements made so far.
