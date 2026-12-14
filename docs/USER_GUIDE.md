# Using FALCON

Open **http://127.0.0.1:8000** on the inference computer (or the private address from
System → Device access). The menu on the left has nine pages.
Every page has a **Help** button next to its title that opens the matching guide. The bar along the top
always shows whether FALCON is observing, how many sensor nodes are online and how many
animal visits are waiting for review. Click any of them to jump there.

## Live

Watch the sensor and check detections while they happen.

1. Choose a source at the top right: a FALCON sensor node (with its own camera, or with
   the IP camera as its picture), or the saved IP camera alone.
2. Press **Start observing**. The picture appears with boxes around detected animals. A
   dot on the picture shows the stream while FALCON observes: green with a slow pulse when
   pictures arrive and nothing needs attention, yellow when one of Live's warnings is up,
   red when the picture has stopped arriving or FALCON cannot be reached. While nothing is
   observed, the node's card shows instead.
3. Detections appear on the right as **cards, one per animal visit**, newest on top.
   A visit is one tracked animal (its frames are grouped, even when the bird flutters
   or the detector misses it for a moment), or one bird call. Each card shows a crop of
   the animal, or a spectrogram for sound, the suggested species, the time, and the
   model score. When the species is unclear the card still leads with the most probable
   name and says what else it could be: **Spotted Owlet**, *or Jungle Owlet*; **Indian
   Pitta**, *or Mangrove Pitta · same genus Pitta*; or just **Unknown bird**. Boxes and
   cards share one colour code: **green** likely, **orange** probable (look-alikes score
   almost the same), **red** a faint best guess (shown with a question mark), **gray**
   unknown. The box shows only the name; the scores are in the card and the side panel.
   Detections that say nothing yet (no species, no group) are kept in the archive but
   not shown on Live; find them on Review with **Show hidden**. The heading counts the
   visits and species of this session.
4. Check each card with one click:

   | Button | Key | Meaning |
   | --- | --- | --- |
   | Confirm | C | The suggested species is right |
   | Correct | R | Choose the right species (type a common or scientific name) |
   | Unsure | U | An animal, but the species is not clear |
   | Discard | D | No animal, or not useful: a duplicate, blurred or empty recording. Removed completely by the next night; Undo works for an hour |
   | Details | Enter | Open the review dialog: evidence and facts on the left, decision on the right |

   Click a card first (or Tab to it) to use the keys. A decision applies to every frame of
   that visit.

   The review dialog keeps everything on one screen: the clip or source frame, a facts
   grid (detector, similarity, gap to the runner-up, genus, box size, track, frames, device,
   weather), the model's top five suggestions as bars, and on the right the decision
   buttons (same keys as the cards, plus **R** for unreviewed), species search, notes and
   Save. **Ctrl+Enter** saves. On a narrow screen the two columns stack.

Below the picture: stream facts (frame rate, resolution, analysis rate and delay, model,
sound format, saved clips, clock), the node's sensor switches, quick camera settings
(focus, brightness, white balance, HDR, flip) and **Station**, one bar with the node's
latest readings. On a phone, full screen shows the bare picture, with the controls in a
menu panel.

**Detection area.** Each video source has a detection area: the part of the picture the
detector looks at. When it is smaller than the picture, Live opens on it, draws its
outline, and offers a **Whole picture** switch to see everything. How large an animal is
and whether it came in over the edge are measured against the area, so a small bird far
from the camera counts as it would in a closer picture. A fresh install uses the whole
picture of an IP camera, with a detector input size of 1280 (which wants a graphics card;
the node's own camera uses 960). To leave out parts that make false detections, such as
the camera's clock or out-of-focus ground, set an area of your own: stop observing, then
in the FALCON folder run

```bash
cd backend && ../.venv/bin/python -m app.storage.cameras area 0.10,0.10,0.90,0.85
```

The four numbers are shares of the whole picture: left, top, right, bottom (0 is the left
or top edge, 1 the right or bottom edge). `... cameras show` prints the area and size in
use, `... cameras area whole` goes back to the whole picture, and `... cameras size 960`
sets a smaller detector size for a computer without a graphics card. Start observing again
and check the outline on Live.

**Stop** ends the observation. FALCON analyzes one source at a time. Every start and
stop is recorded as a **session**; see Summary.

**People are never recorded as observations.** **Mask people** is on by default: a person
in the picture is masked with a gray box in the live picture, in the review images and in
the saved recordings. To see people as filmed (for example while setting up the camera),
turn off **Mask people in video** in Settings. People are still never recorded as
observations.

**Voices.** Recordings stay complete on your computer, voices included. The friends' copy
and the Camtrap DP export go through a speech detector, which silences detected speech; it
can miss some. In an iNaturalist post, **Original** sound has detected speech silenced;
**Improved** leaves the choice to you, with the voice range turned down over the whole
part or left as recorded. The posting page plays exactly what is posted and asks you to
listen first. When the detector is missing or fails, shared copies and the export carry no
sound, and the posting page says the sound was not checked.

**Status line.** One line under the top bar (inside the bar on a wide screen) always says
what is going on: **Connected**, **Loading…** with a thin moving bar while something you
asked for is on its way, **FALCON is slow to answer…** after 5 seconds, **Can't reach
FALCON since** a time when two checks in a row fail, or **This device has no network.**
Short confirmations such as "2 reviews saved" appear there for 3 seconds, and an open
record or the posting panel on a phone shows the same states in its own top bar.

**Recordings.** Each stay at the bowl is one continuous video with sound, from 5 s
before the animal is first seen until 15 s pass without it (files of at most 10 minutes
follow each other without a gap); a calling bird gets one sound recording for the whole
calling stretch. How long they are kept (since release 2.1):

- **Confirm** or **Correct**: record and recording kept for good, unless you later discard
  it.
- **Discard** and **Not an animal**: the recording goes one to two hours after your choice
  (an hourly pass removes what was decided more than an hour ago; until then Undo brings it
  back). The next night at 03:30 the record itself goes completely, with its picture,
  spectrogram and details. A recording that also holds another animal you did not discard
  stays, and in a stay with several animals only the discarded ones go. One line about each
  removed record (names, scores, verdict) stays in FALCON's logs.
- **No decision**, shown or hidden: the visit or sound bout is removed completely 7 days
  after capture.
- **Unsure**: the record, picture and details stay; the recording goes after 60 days.
- **Uncertain sound** is not saved: a sound bout that would only be hidden (Probable,
  cleaned sound disagrees, or a bird not on the regional list) is removed half an hour to an
  hour and a half after the bird stops calling. A bout that becomes Likely is kept as usual.
- **Night pictures below 0.50** are not saved (since release 2.1): a picture visit that ends
  in true night (not twilight) with no species score of 0.50 or more on any frame, and no
  decision of yours, is removed half an hour to an hour and a half after it ends. A stay
  recording goes with it only when every animal in that recording goes too. By day and in
  twilight nothing changes. Each day's count and names stay in FALCON's logs.

What these rules can lose: a real bird that called faintly or only once, and a real night
animal the model scored low. Review what you want to keep within 7 days; a confirmed or
corrected record is never removed by them. Before the first run that deletes, FALCON copies
its database once into `data/backups`.

Hidden (N) and Show hidden (N) show how many hidden records are waiting. System shows the
space used.

*Technical note: sound and picture.* The sensor node sends the camera and the microphone
as two separate streams, so a camera hiccup never interrupts the sound. FALCON lines them
up on the time they arrive, corrected by a small constant for the capture path (sound
about 23 ms from the encoder and sound card, picture about 15 ms from USB and decoding):
estimated once per rig, about 8 ms, no user step. Live warns on its Sound indicator when
the microphone delivers more than 1 % off its rate.

**Friends (view only).** Under System → Device access, invite a friend by name and email;
they get a 10-letter code (shown once) for the view-only page, which shows the live
picture once a second, recognised animals and their video clips (small copies whose sound
has detected speech silenced, or no sound when it could not be checked): no scores, notes,
settings or anything hidden. The friends' picture pauses while a person is in view,
whatever Mask people is set to. **Withdraw** stops an invitation at once; *Who viewed
what* lists sign-ins and clips played. The page runs on this computer (port 8081) and is
not on the internet until a Cloudflare or Tailscale front door is set up.

## Review

Go through everything recorded, in a chosen time window.

- **Filters:** time (last 24 hours, 7 days, 30 days, all, or custom from/to), status
  (To review, Hidden, Confirmed, Verified + unreviewed, Unsure, Discarded, or All), video,
  sound or seen and heard, and species name. **More** adds field-or-test recordings, a single session, a
  minimum model score and **Show hidden (N)**: detections with no species and no group,
  one-frame glimpses, and Probable sound records saved before 12 Dec 2026 (best BirdNET
  confidence under 0.60, or the cleaned sound disagrees; such sound is no longer saved),
  hidden by default; N says how many. Hiding deletes nothing, but every record you have not
  reviewed, hidden or not, is cleared 7 days after capture (see **Recordings** under Live);
  once you review a sound record it is always listed. **Unidentified only** lists just the
  unreviewed picture visits the model gave no species, hidden ones included, so you can
  name them by hand; turn on Show hidden as well to add one-frame glimpses. Night insects
  and the rats and mice removed at night stay out. Status **Hidden** lists only what FALCON
  hid by itself and you have not reviewed (exactly what Show hidden adds to To review);
  the two switches do nothing while it is chosen. Status **Verified + unreviewed** lists
  exactly the visits the Summary counts under that name, and **Seen and heard** (with video
  or sound) lists picture visits during which the same species was heard within 5 seconds.
- **Filters in the address:** every filter is part of the page address, so Back returns
  to the list before, and a list can be bookmarked or kept on the phone's home screen
  (for example *last 24 hours, Purple Sunbird, Confirmed, Seen and heard*). A list opened
  from a Summary number shows the species as a chip beside the search box; its cross
  removes it.
- **One visit at a time:** use the same buttons and keys as on Live. **J** and **K** move
  to the next and previous card.
- **Sound versions:** a sound record offers **Original | Clean | Improved**. Clean is the
  listening filter (a low cut at 250 Hz and steady noise turned down); Improved uses your
  settings from the posting page, shown under the switch. The sound picture shows the
  version you hear, with a line that follows it as it plays. The saved clip is never
  changed.
- **One card per stay:** when several animals are at the water in the same recording,
  Review shows them as one card: a head with the time span, and one row per animal. Each
  animal keeps its own decision. Animals FALCON hid in that stay sit behind the line
  *N more that FALCON hid in this stay*. Every number still counts visits, not cards. In
  the recording every box carries its name, and the chips under the player
  (*Name 09:37*) choose the animal: the recording jumps to it, its box turns bold, and the
  line above the buttons says which animal they act on.
- **Unidentified sound:** a sound gets a bird's name only if that bird is on the regional
  list. Since release 2.1 any other sound is not saved (see **Recordings** under
  Live). Ones saved before are listed as *Unidentified sound*, with BirdNET's guess, under
  Hidden; **Correct** offers the guess first. They ring no bell, cannot be posted until
  you correct them, and are cleared after 7 days if you do not review them.
- **Post to iNaturalist:** a visit you confirmed or corrected to a species can be posted
  to iNaturalist with your own account. Pasting a key from inaturalist.org/users/api_token
  always works; the key lasts 24 hours and FALCON keeps it in memory only, until it
  restarts. **Sign in to iNaturalist** (on this computer, http://localhost:8000) needs an
  iNaturalist application of your own, registered at inaturalist.org/oauth/applications as
  a non-confidential application with the redirect address http://localhost:8000/oauth/cb;
  enter its Application ID once under **Set up sign-in** on the posting page. Open the
  visit with **Post to iNaturalist**, choose 1 to 3 pictures (suggested frames, or frames
  picked from the recording, with an optional crop; one arrow press is one picture) and/or
  include the trimmed sound, check the description, and press **Post**: one press sends
  one observation. Pictures and sound each offer **Original** or **Improved**: four
  sliders for pictures (brightness, contrast, highlights, noise) and for sound (loudness,
  noise, the pitch range kept, voices, with a **Voices** switch). What the panels show and
  play is what Post sends. The description says what recorded the visit and how it was
  identified, then your note, and asks the iNaturalist community to confirm or correct it.
  The page shows how many were posted today out of 20 a day. A posted visit leaves the
  list and says it is already on iNaturalist. If you delete its observation on
  iNaturalist, **Post again** becomes possible: FALCON first reads iNaturalist, and posts
  nothing while the old observation is still there or when it cannot tell (**Check again**
  asks once more). The earlier post stays on record. The location is the node's camera
  spot, shown publicly only as an obscured area.
- **Many at once:** tick cards (or press **Space**), or *Select all on this page*, then use
  the bar that appears: Confirm, Correct, Unsure, Discard, or Reset to "to review". When the list has more pages, *Select all N in this list* takes every page;
  the bar then counts the records as they are saved, and **Undo** takes back the whole
  action.
- Every decision is stored with the time and the previous decision (an audit trail); the
  original model output is never overwritten. Discarded visits are listed under the
  Discarded filter until the next night's run removes them, audit trail included, and are
  never exported.

## Summary

Counts for a report or a field notebook, and the list of observation sessions.

- **Time, Count and Session** at the top choose the period (last 24 hours, 7 days,
  30 days, all time, or custom), what to count (*Verified + unreviewed*, *Verified only*,
  or *Everything except discarded*) and one session or all.
- **Tiles** give the number of animal visits, species, video and sound visits, reviewed
  visits, and visits whose species is still unclear (with their groups: birds, mammals…).
- **Visits per species:** one row per species with visits, how many were reviewed, video
  and sound, and when it was first and last seen.
- **Numbers open their list:** a species' Visits, Video and Sound, and the visit, video
  and sound tiles, open Review with exactly those visits (same time, Count and session,
  nothing hidden), so its total equals the number. With *Everything except discarded*
  the numbers stay plain: Review has no list with exactly those visits. The Summary's own
  choices are in the address too, so Back returns to the same counts.
- **Observation sessions:** one row each time a sensor or camera was started and
  stopped, with start, stop, duration, visits, species, saved clips and three actions:
  **Review** (that session on the Review page), **Camtrap DP** (the Export page with that
  session selected) and **Archive** (every record of that session with its review history).
  **Complete archive** downloads everything since the setup started.

A visit is one tracked animal or one bird call. The same bird can make several visits,
so visits are not a count of individuals. Unreviewed visits are the model's suggestions.

## Sensors

Pair and control the devices that feed FALCON.

- **Add sensor node:** enter the node's address and pairing key (see
  [the sensor node guide](SENSOR_NODE.md)).
- For each node: stream on/off and restart, switches for camera, microphone, weather
  sensor and rain plate, **Observe live**, health (temperature, power, memory, storage,
  Wi-Fi, clock), stream details, weather readings, full **camera picture settings**,
  microphone choice, rescan hardware, restart or shut down the node, rename or forget it.
- **IP camera (RTSP or RTSPS):** save a network camera's address and account. The
  password is encrypted on this computer. Its picture settings stay in the camera's own
  app; the node's **Camera** tab links to the camera's settings page. A node can use the
  IP camera as its picture while it gives the sound and weather. With Mask people off and
  no crop or gray picture, a stay is kept as the camera's own video (H.265 stays H.265),
  with a small 640 px copy for browsers that cannot play it.
- **Start automatically:** after a power cut or restart, FALCON resumes observing by
  itself, with the source that was observing last: the one you last started on Live,
  with its saved settings (for example the node with the IP camera's picture and the
  node's sound). The card under the switch names it. A Stop on Live does not change it. A
  camera that is missing at start is tried again and again; one that rejects its
  password is not.
- **Environmental history:** every weather reading received, including times without
  animals.

## Export

Make a clean dataset for researchers. See [data export](DATA_EXPORT.md) for the format.

1. **Time window:** last 24 hours, 7 days, 30 days, everything, or custom.
2. **What to include:** *Verified only* (best for publication), *Verified + unreviewed*
   (adds machine identifications, marked as such), or *Everything except discarded*.
   Choose video and/or sound detections, clip files and weather readings, and optionally
   a minimum score for unreviewed records.
3. **Dataset details:** site latitude and longitude, contact name and dataset title are
   required by the standard. They are remembered in this browser.
4. The summary shows how many visits, species, sessions, clips and readings will be in
   the package. Press **Download Camtrap DP (.zip)**.

The *Complete FALCON archive* link downloads every field record with its full review
history, for backup.

## Media tests

Try FALCON on a photo, video or sound recording without mixing it into field data.
**Add media**, select it, and press **Analyze recording** (or **Analyze photo**). Results appear on the timeline and in the
list, and can be reviewed like field records. A test session is temporary: **End test
session** removes its uploads and results.

The **Detections** panel beside the player shows what is in the frame at the current
position: the leading name in its certainty colour, the look-alikes under it, one line of
scores (detector, similarity, gap) and the top three suggestions as bars. Under it,
**Recently seen** keeps the last 20 seconds of visits that have left the frame; click one
to jump back to it, or its arrow to review it. The full table of observations is below.

## Species

The local species list that the visual model chooses from, built from iNaturalist
research-grade observations for your region (`make taxa ARGS='--place "Kerala, India"'`).
**Refresh taxa** rebuilds it.

## System

- **Live status:** camera and sound input, inference delay, saved clips, weather freshness,
  and this computer's CPU, GPU, memory and storage.
- **Configuration:** Mask people, Forget scenery, sound analysis on or off, and the site
  location, used for day and night and by BirdNET (it narrows only the birds of the local
  list that are outside North India; every North India bird is listened for all year). The analysis tuning (BioCLIP 2.5, detector 0.50, 3 % picture
  edges ignored, 3 frames a second, thresholds, one recording per stay) is fixed for this rig
  and listed on the page. Saving restarts a running observation so changes apply now.
- **Model status:** which models are loaded and on which device.
- **Device access:** private remote access through Tailscale, phone on home Wi-Fi,
  Friends (view only) and the startup service.

## Help

Everything about FALCON in one place: these guides, the sensor node guide, the parts list,
data export, troubleshooting, how the system works, security and licenses. **Search all
guides** finds any word across them; **On this page** jumps to a section. Under
*Handbooks*, the node build handbook opens as a web page, and both handbooks can be
downloaded as PDF for printing.

**Display** (bottom left) opens a small panel above the button with dark or light theme,
text size and higher contrast.

## Reading the numbers

- *Visual similarity* compares the animal crop with species names. It ranks candidates
  but is **not a probability**.
- *BirdNET confidence* is the sound model's own score for a call.
- Times are the inference computer's clock (UTC in exports). A warning appears if its
  clock was not synchronized.
- A visit is not a count of individuals: the same animal can make several visits.
- *Detector confidence* (for example 0.86) only says how sure the detector is that the box
  holds an animal. It plays no part in naming the species.
- The colour of a box or card is its certainty. **Likely** (green): one species is clearly
  ahead. **Probable** (orange): two or three look-alikes score within the top-two margin of
  each other; the card leads with the best one and lists the others ("Spotted Owlet, or
  Jungle Owlet"), with the genus when they share it. **Possible** (red): the best match is
  below the species threshold, shown as a faint guess with a question mark ("Indian
  Pitta?"). **Unknown** (gray): a living thing, but nothing more is clear.
- *Unknown bird* (or mammal, reptile…) means the strongest candidates agree on the group
  even though the species is unclear. *Unknown organism* means not even that is clear.
- The detector was trained on camera-trap photographs of mammals and birds. Insects and
  other very small animals are often not detected at all, and at night insects are never
  named.
- Rats and mice at night are not kept: between sunset and sunrise, a visit whose card shows
  a rat or mouse name (any rat, mouse or bandicoot-rat, or "Mouse or rat (species
  uncertain)") leaves no record, recording or bell; while it is still going on it is
  hidden as "Rat or mouse at night". A visit whose card shows another name is kept, and so
  is one you confirmed, corrected, marked unsure or posted. Gerbils and jirds are kept.
  System → Rats and mice at night shows how many were not kept on the last two nights. By
  day nothing changes.
- In full darkness (not dawn or dusk), a picture visit where the camera model gave no
  species score on any frame is not kept either, unless you judged or posted it; System →
  Pictures with no score at night counts them.
