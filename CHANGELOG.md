# Changelog

What changed in each release of FALCON, newest first. Every line says what you see or what
FALCON now does.

## 2.1 (14 December 2026)

### Camera and node

- **An IP camera can be a node's picture.** A network camera that sends RTSP or RTSPS can
  be the picture of a sensor node while the node gives the sound and the weather. Sensors
  has a Camera tab for it, with links to the camera's own settings page; the password is
  kept encrypted on this computer.
- **Stays kept in the camera's own H.265.** When Mask people is off and the picture is
  neither cropped nor gray, a stay is kept as the camera's own video packets, without
  re-encoding. Next to it FALCON makes a small 640 px copy for browsers that cannot play
  H.265. With Mask people on (the default) the stay is encoded again, with people masked.
- **A node with a USB microphone.** A node uses a USB microphone when one is plugged in,
  and the audio HAT otherwise. A node without a camera works too; Sensors shows no switch
  for a part the node does not have.
- **Detection area.** Each video source has the part of the picture the detector looks
  at. Live opens on that area and draws its outline; the **Whole picture** switch shows
  everything. How large an animal is and how near the edge are measured against the area,
  so a small bird far from the camera counts as it would in a closer picture. The
  detector's input size is set per source too (1280 for an IP camera, which wants a
  graphics card). An IP camera starts with the whole picture; an owner sets an area and a
  size of their own with `python -m app.storage.cameras` (see the user guide).
- **Starts by itself, with the last source.** When FALCON starts again, for example after
  a power cut, it resumes the source that was observing last; the card under **Start
  automatically** names it. A camera that is missing at start is tried again and again; a
  camera that rejects its password is not.

### Live

- A dot on the picture shows the stream while FALCON observes: green with a slow pulse
  when pictures arrive and nothing needs attention, yellow when one of Live's warnings is
  up, red when the picture has stopped arriving or FALCON cannot be reached. It replaces
  the node card while observing; the node card still shows while nothing is observed.
- **Station** shows the node's readings as one bar.
- On a phone, full screen shows the bare picture, with the controls in a menu panel.

### Review

- Every filter is part of the page address, so Back returns to the same list and a list
  can be bookmarked. A species chosen from the Summary shows as a chip beside the search.
- **Seen and heard** lists picture visits during which the same species was heard.
- A sound record offers **Original | Clean | Improved**. The sound picture shows the
  version you hear, and Improved shows its settings under the switch.
- In the frame picker one arrow press is one picture of the recording.
- Spectrograms are gray, with a line that follows the sound as it plays.

### Summary

- Each number opens the Review list behind it, with exactly as many visits as the number.
- Summary and Review count in one pass, so their numbers agree.

### Posting to iNaturalist

- **Sound panel:** Original or Improved, with four sliders (loudness, noise, pitch range,
  voices) and a Voices switch. The player sits right under the sound picture.
- **Picture panel:** Original or Improved, with four sliders (brightness, contrast,
  highlights, noise). What the panel shows is what Post sends.
- **Post again:** a visit can be posted again once its observation has been deleted on
  iNaturalist. FALCON reads iNaturalist first; if the old observation is still there, or
  FALCON cannot tell, nothing is posted. **Check again** asks once more. The earlier post
  stays on record.
- **The description** now reads in short paragraphs: what recorded the visit, how it was
  identified (suggested by BirdNET or the camera model and checked in FALCON's review),
  the facts on one line, then your note. It asks the iNaturalist community to confirm or
  correct the identification. The default note is now two links.

### Sound

- **Recordings now keep voices.** Up to 2.0 FALCON silenced, in the saved sound itself (the
  sound records and the sound of each stay's recording), the seconds in which BirdNET heard
  a human voice. From 2.1 the recordings on your own computer are complete, voices
  included.
- **Speech detector for what you share.** A friends' copy, a Camtrap DP export and an
  iNaturalist post with **Original** sound have detected speech silenced (Silero speech
  detector). A post with **Improved** sound is not checked by the detector: its Voices
  switch turns the voice range down over the whole part, or leaves the sound as recorded.
  The detector can miss speech, so listen before you post; the preview plays exactly what
  is posted. Without the detector file nothing is claimed: shared copies and exports carry
  no sound, and the posting page says the sound was not checked. See
  [docs/model-licenses.md](docs/model-licenses.md) for the file.
- **Clean and Improved.** Clean is the listening filter (a low cut at 250 Hz and steady
  noise turned down). Improved is rendered on the server with the posting page's sliders,
  for the posting page and for Review alike.
- Clean never takes a silenced stretch as its noise sample.

### What FALCON keeps

- Confirmed and corrected records are never removed by these rules.
- **Uncertain sound is not saved.** A sound bout that would only be hidden (Probable, the
  cleaned sound disagrees, or a bird not on the regional list) is removed once it is
  closed. A real bird that called faintly or once can be lost this way.
- **Discards go completely each night.** A discarded record loses its recording one to two
  hours after your choice (Undo works until then) and the record itself in the nightly
  run, after one log line about it.
- **Untouched records, shown or hidden, go after 7 days** (in 2.0 only hidden ones did;
  shown ones lost their recording after 60 days). Review what you want to keep.
- **Night pictures below 0.50 are not saved.** A picture visit that ends in true night
  with no species score of 0.50 or more and no decision of yours is removed once it is
  closed. A real night animal that the model scores low can be lost this way. The rule
  needs the site location; by day and in twilight nothing changes.
- **Still scenery cannot earn a name.** A frame on a spot FALCON knows as scenery does not
  count towards a visit's species, and a track that starts on such a spot does not
  continue a closed visit.
- Before the first run that deletes, FALCON copies the database once into `data/backups`.
  A read-only report shows what the rules would keep and remove.

### Fixed

- A small browser copy of a stay is made with an audio coder that always finishes; when no
  copy can be made, FALCON says so once.
- Phone access: a signed-in phone is never left on the code form, and the form forwards
  at most once in 10 seconds.
- The test suite passes when started from the repository root.
- `make lan` works: on a Windows computer it prints the commands to paste once into
  PowerShell, run as administrator, that let phones on the home network reach FALCON
  inside WSL, with the phone address to open and the commands to undo it.

### Removed

- BirdNET's Human labels are no longer used for privacy: they missed clear speech in
  tests. The speech detector replaces them.
- Code that nothing called.

### Upgrading from 2.0

1. Stop FALCON (`make stop`), get the new code (`git pull`) and run `make install`.
2. Put the speech detector file in `models/silero-vad/silero_vad.jit`. Its source, size and
   SHA-256 are in [docs/model-licenses.md](docs/model-licenses.md). Without it FALCON runs,
   but shared sound stays off and the posting page says the sound was not checked.
3. To use a USB microphone on a node, run `sudo bash node/install.sh` on the node again.
   Its settings and pairing key are kept.
4. Start FALCON again (`make start`).

What happens by itself:

- New tables are added to the database at start.
- Recordings made from now on hold voices; tell the people within earshot of the
  microphone.
- Records you discarded under 2.0 are removed completely on the first nightly run (2.0
  kept their rows), and so are untouched records older than 7 days, shown or hidden. The
  database is copied once into `data/backups` before that run; recordings are not copied.
  Review what you want to keep before you upgrade.
- The rules for uncertain sound and night pictures begin with the first run after the
  upgrade and never touch what was saved before.
- An IP camera is now analyzed at a detector size of 1280 (2.0 used 960). On a computer
  without a graphics card set it back with the cameras command, in `backend/`:
  `python -m app.storage.cameras size 960`.

## 2.0 (26 November 2026)

- One continuous recording per stay with the microphone sound, instead of 10-second clips.
- Review with Confirm, Correct, Unsure, Discard and notes, a Hidden status and a phone
  layout.
- Clearing after 7 days of unreviewed visits that FALCON hid.
- Posting confirmed visits to iNaturalist on your own press, with your own key.
- Sound names limited to the regional bird list, and two-pass listening.
- One status line for loading, slow answers and a lost connection.
- Licence: GNU Affero General Public License, version 3, with additional terms.

## 1.0 (14 November 2026)

The first build: a Raspberry Pi sensor node streaming picture and sound with weather
readings, and an inference computer that finds animals with MegaDetector, suggests the
species with BioCLIP, names bird calls with BirdNET, keeps 10-second clips of each visit,
and exports a Camtrap DP package. Review with confirm, correct, unsure, reject and
discard; control of the node from the web page; private remote access through Tailscale.
Published under the Apache License 2.0.
