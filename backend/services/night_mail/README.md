# Night Mail in HomeHub

Open Household → Night Mail on the direct owner site. The same book at
`/night-mail/travels/index.html` serves desktop and mobile. Older games
keep their own saves. This feature does not start a radio or create a
scheduled task on deployment.

## One-time setup

- Use the updated Windows PC supervisor and desktop requirements, including
  pypdf. It needs the existing HomeHub API key in its process environment
  and system trust for the direct HTTPS listener. No password belongs in
  the inbox. Set NIGHT_MAIL_INBOX to an absolute local directory if needed.
  It defaults to the Itineraries directory at the root of the installation drive.
  Opt in before startup with a local NightMail.json containing
  `{"game":""}`. For a one-time import, set game to the absolute local
  path of the desktop edition with its book and first letters. The initial
  import supports a book without radio media. A nonempty server book wins.
  NightMail.seeded acknowledges the one-time import. Continue playing in HomeHub.
- Drop completed PDFs in the inbox, including future bookings. The agent
  checks for changes every 30 seconds while running and retries failed
  deliveries when the original home listener is reachable. Only normalized
  destination stays, opaque grouping keys, flight flags and review status
  go to the listener, plus the optional initial book. PDFs stay on the PC.
  Check Trips for the last delivery. Resolve warnings and use Edit dates
  for an early return. Browser autosaves use revision checks. A conflict
  leaves that window's changes unsaved until resolved.
- Keep the private data/night-mail directory with the server data and
  protect it in backups. One server process owns the receiver. Book and
  accepted media are stored in Night Mail.sqlite3. WorldSky.sqlite3 holds
  a replaceable public cache. Reopening a trip uses its local dates.
  Orbit requests contain UTC ranges and a satellite identifier only.
- On the Linux host use the distribution rtl-sdr utilities and ordinary
  user USB permissions. AIS-catcher is optional for vessels. Connect one
  receiver, keep the computer awake and start a short Aircraft listen.
  Aircraft and vessel counts are valid messages, not unique objects.
  Weather audio and decoded pictures require review before saving.
  An unconfirmed clip is in memory until replaced or the server exits.
  A forecast or chart match never proves reception.

## The Last Sheet · first-person playtest

On the built desktop site, choose **Sail in 3D · Trip 1** or open **Trips**
and choose **Sail in 3D**. It starts the first non-skipped stay on night one,
including a stay that already has a letter. Future and unconfirmed stays
stay locked. Only this first journey has a 3D story. A normal trip selection
still opens the illustrated book. **Trips** also offers illustrated sailing
separately from rereading a letter. The travel listener keeps its small interface.

Board with sound to hear two bells and a burst of static. **M** repeats the
check. Menu reports the last measured game output, which cannot confirm the
speaker volume. Silent play has visual equivalents. You can explicitly
play just a saved clip with effects muted. Master volume zero prevents that too.

- Move the mouse to look. There is no button to hold. Use **Esc** or **P** for
  the menu. **Free cursor** leaves the pointer available. If the browser
  declines pointer capture, moving over the scene still looks around.
  Arrow keys turn the view. **F** faces forward.
- **WASD** walks or steers. **W** gives power, **S** reverses and **Space**
  brakes. **H** steps away from the helm or takes it again. **B** moves
  between cabin and bow. **E** uses the action on screen. **G** asks the cat.
  **C** shows the chart and offers a heading assist when stopped.
- Tune the story radio with **A / D**, the wheel or slider. Take the blank
  lantern sheet from the mill. The cabin lamp reveals its destination. Beyond
  the railway, turn to compare two shore calls and sweep the sign with **L**.
  Use **R** to replay your landing’s rhythm. Slow down to moor. Carry the lamp over the gangplank and choose a window.
  Take a detour, watch the train or sketch a star to change the closing note.
- **R → Night Watch** lists only saved items matched by the book to this
  stay and night. Historical forecasts play on request and can follow the
  player on deck. **R** stops a playing clip. Images use the saved pixels.
  Aircraft and ship charts count messages. One craft can send many. An FM label
  carries no recording. A frequency alone cannot identify a speaker.
  Story calls, water, bells and engine sounds are designed effects. The
  river is fictional. Featured stars use the town and local observing time.
  The 3D game neither operates the receiver nor creates observations.

The 3D playtest writes a separate checkpoint in this browser. A changed
stay selects a different slot. Normal book progress, letters, settings and
receiver content stay in their existing stores. **Sail again** starts the
alternate address. **Restart crossing** asks twice. Either replaces only the
current local 3D checkpoint. A second tab must reopen to pick up newer
progress. Owner lock closes the player and stops media.

Run the regular frontend build to include Three.js from the existing lockfile
and its license. The playtest loads it locally only on request. Missing WebGL 2
or game modules leave a way back to the book. Run the Night Mail unit tests
to exercise a synthetic sailing, owner lock, stale requests and save isolation.

## The first crossing

For the illustrated game open Night Mail from Household. A fresh book starts with the earliest
playable work stay. Use **Board Moth** to sail or **Play silently** to
use visual clues. A classic letter still opens as a letter. Use **Trips →
Sail the first crossing** to start the boat story from the beginning
without resetting the book. The next unsailed stop can already have
a classic letter. Reopen an unfinished crossing to resume it.

1. Turn the cabin dial with the slider or the two buttons. The dial
   plays a story or a kept reel. It never retunes the hardware.
2. Read the clerk’s clue. Tap a landing or steer by holding a side
   of the river. Release to coast. Arrow keys work too. Reduced motion
   jumps between landings. Explore with **Look around**, switch on
   the searchlight, or stop and **Rest**. The boat log keeps finds.
3. At a landing choose a buoy and ring the bell. Listen for a returning
   note or compare the two traces. Change buoy and try again. Moor
   when the gap matches. A wrong turn costs nothing.
4. Work the mechanism on shore. The pattern and rules change with
   the landing. The cat offers a single hint at a time. Turn the paper
   until the real chart shines through. You can stay on the water,
   then open the letter. Each stop lights a window on the trip’s paper.
5. See **How this night works** for the chart and its sources. The
   actual stars and calculated coincidences use the chosen date and
   town. The moon painting uses that date’s estimated illuminated
   fraction. The river, direction of the moon, buildings, whistles,
   bells and characters are illustrations and fiction. No special
   encounter is required. A regular night has its own crossing.

### What changes with a receiver

Keep something in **Receiver**, then play its town and night. The
cabin prefers an unfiled reel for a new crossing. **Choose reel**
also offers the story without hardware. A kept reel changes the
landing. Its busiest second or strongest audio level chooses the
berth by thirds, with the first peak breaking ties. The picture of
lights in the scene shows the same data in time order. Longer samples
use at most 36 groups with each group showing its strongest second.
The lights do not locate transmitters, trace routes or count vehicles.

| Evidence aboard | What you can see or hear | Where the mail goes |
| --- | --- | --- |
| Public weather | The actual kept clip at the dial, with level bars and time | East Light |
| ADS-B | Valid message counts, lights in the sky and available altitude bands | Twin Bridges |
| AIS | Checked reports reflected in buoy lights | Two Lakes |
| RDS | The repeated FM label and program identifier, without program audio | Boat Shed |
| Robot 36 | The actual decoded image in the cabin, in the print and with the letter | Star House |

Music and synthesized effects pause during receiver audio. Muting
keeps every puzzle playable. **Boat log** shows finds and the trip
windows. A letter keeps its own reel during a replay, even with two
stations on the same night. Only finishing a new crossing replaces
the featured stamp. The other kept signals are still in Receiver.

### Save and compatibility notes

Watch for **Saved to HomeHub** before switching devices. The book saves
automatically. Its three rotating revisions keep a matching boat log
in a separate SQLite table in the same transaction. An older server
can still read the original stays, letters and links. On return from
a rollback the current version can rejoin matching logs by stay ID.
Use the current version for sailing. A stale client cannot replace a
saved log with a document missing that progress. The optional JSON
copy excludes media and local reel IDs. Protect the server directory
for full recovery. Avoid opening private copies on shared devices.

An optional single name in `data/night-mail/companion.txt` is read by
the owner’s book only. Use one to twenty letters in UTF-8. No private
name, trip, narrative or receiver sample belongs in the repository.

The crossing rules are in `travels/passage.js`, controls in `voyage.js`,
art in `river.js` and `cabin.js`, generated effects in `foley.js` and
server validation in `crossings.py`. The shared book test exercises the
shipped script order with an isolated travel book and fake receiver.

## Night Watch

1. Open Night Mail while the laptop has internet access, preferably on
   the day of departure. **Trips → Listening plan** previews the cached week
   for an upcoming stay without starting a watch or opening a future chapter.
   The forecast travels with the laptop. Check again in Receiver before listening.
2. Plug the receiver into the laptop. Attach the telescoping rod and
   extend it to about 46 cm upright by a window. Leave the lid open.
   On the direct owner site or the travel hotspot, choose **Receiver →
   Night Watch**. Check USB and confirm the town. A single current stay
   is suggested independently of the story page. Pick Match later when
   unsure. Without a town, scheduled pictures are unavailable.
3. Select the attached antenna and 5 minutes, 1 hour, 3 hours or 8 hours.
   **Until…** also accepts a finish time five minutes to eight hours
   away in the displayed zone. It starts now and ends within about a
   minute of the chosen time. It cannot start a future unattended job.
   Confirm the channels and approximate local finish time. Press **Start
   Night Watch** once. Return to Receiver to check progress or stop.
   Closing the phone or letting its screen sleep does not stop a watch.
   Keep the host on power for long sessions.
4. **Review before Return Home or restarting the service.** Check each
   weather candidate at low volume. Keep clear public forecasts only.
   Skip warnings, tests, interference and anything private. A picture
   needs a successful full decode and your approval. Skip is final for
   that candidate. An interrupted phone connection can resume review on
   the same server. Only kept results survive a server restart.
5. Return Home and open the same book on the desktop. Kept media stays on
   the host. Revisit it in Receiver. Confirm a matching stay for anything
   unassigned. No qualifying signal means no new discovery. A planned
   event or a level meter never adds a recording.

### What the tuner does

One bounded worker shares manual listening's owner authorization, station,
stop event and USB lock. It holds suspend through retunes, then releases
it even on failure. Neither the browser nor a scheduled task runs the
watch. Stop drops the incomplete sample. Completed, validated results
remain available. Time limits include startup and a margin for releasing
the radio, so a watch can finish slightly early. Review blocks a new
watch. A failed optional channel can be skipped if USB remains available.
A power or device failure ends the watch. No captures restart on boot.

| Listen | Antenna and behavior | What reaches the book |
| --- | --- | --- |
| NOAA weather | Telescoping. Tries nearby frequencies first, then rotates through seven channels | Up to two candidate channels ranked by varying voice-band energy. Keep a 15-second WAV after review. A frequency alone cannot prove the station. |
| Aircraft | Short black preferred. The watch also tries 1090 MHz on the other antennas | Busiest retained sample by valid ADS-B message count, with bars and coarse altitude bands. No voices, IDs or routes. |
| Ships | Telescoping. Opt in near navigable water when AIS-catcher is available | One sample of validated AIS position report counts. One vessel may send many. |
| Local FM | Samples different US FM channels for 15 seconds. Tune manually for a known local station | Repeated RDS display label and program code when all four pairs agree at least twice. No program audio or RadioText. The label may change. |
| Picture | Long black whip for 437.550 MHz, telescoping near 51 cm for 145.800 MHz. A reserved pass takes priority over the rotation | Up to three candidates in memory. Only a reviewed 320 × 240 Robot 36 PNG is kept. Sender unconfirmed unless identified separately. |

**Tune manually** remains available for one short sample at a time.
Choose it to try a different weather channel, a familiar FM frequency or
a public picture event the planner missed. Trying the practice picture
exercises the browser decoder only. If no USB is detected, reconnect one
receiver, close other tuner applications, then choose Check USB. Missing
AIS-catcher does not block other channels.

### Forecasts and evidence

The host checks public worldwide [NASA orbit data](https://sscweb.gsfc.nasa.gov/WebServices/REST/)
and the [ARISS picture bulletin](https://www.ariss.org/upcoming-sstv-events.html)
on a throttled background refresh when the book is used. Location, USB
data and travel dates are never included. The separate forecast cache
tries for a week of coverage, then shorter spans. The planner computes
the next 36 hours locally for the selected town. It requires a complete
pass, a peak of at least 15 degrees and an unambiguous supported event
covering the 210-second slot. A missing or unclear bulletin can leave
a pass without automatic picture tuning. A verified, dated fallback
expires with its event. Schedules and orbits can change.

Start before the displayed opportunity and allow time after the peak.
Only one frequency is tuned at once. A different antenna can work poorly.
No automatic antenna switch, Doppler correction, voice identification,
transcription or claim of contact is implied. These are historical
keepsakes for play, never navigation or weather advice.

For maintainers, see `watch.py` for the deadline and queue, `outlook.py`
and `announcements.py` for offline planning, `quality.py` for screening,
`rds.py` for FM metadata, and the travel scripts `watch.js` and
`signals.js` for reconnect, approval and playback. Run the
`test_night_mail*` suites and the Night Mail Vitest suites with synthetic
inputs before changes. A live exercise still needs one physical receiver.

## Portable host

Travel Mode stops the household server. The optional night-mail.service
and night-mail.path are separate systemd user units for an owner-approved
installation. Enable both for sign-in during travel and changes to the
travel marker. No changes to the normal host controls are needed. They
share the original book and owner login. Return Home closes field access
and releases the tuner. Finish any review before returning.

Home Bar uses port 8001. On upgrade, refresh the installed user service
and update the local origin in any night-mail.env override to match.
Local access uses http://127.0.0.1:18001 on the host. Phone control off
the home network requires a reachable private address on the traveling
host, a matching trusted HTTPS certificate and a direct connection.
Use an owner-controlled private network. Do not expose it over hotel
Wi-Fi or forward a public port. Configure only the field service in
~/.config/home-hub/night-mail.env with HOME_HUB_SERVER_TLS_HOST,
HOME_HUB_SERVER_TLS_PORT=18444, HOME_HUB_SERVER_TLS_CERTFILE,
HOME_HUB_SERVER_TLS_KEYFILE and HOME_HUB_OWNER_ALLOWED_ORIGINS containing
the exact HTTPS origin with port 18444 and http://127.0.0.1:18001 separated
by a comma. Home Bar also uses 8444. Upgrade the field environment and
launcher together. Before showing the Wi-Fi code, call
`backend.night_mail_travel.phone_ready(host)` with the field certificate
configured. It verifies HTTPS and compares the served game to the local
copy without following redirects. The phone opens the HTTPS origin. The listener retries if
the configured address comes up after departure. Without this setup the
field app is local only. New PC imports wait for the home listener.
The phone needs no USB driver or location permission.

## Sleep during capture

The receiver requests a temporary systemd sleep inhibitor before opening
the USB device and releases it after tuner shutdown, including on Stop or
failure. No power preferences change. Review and idle time do not hold
the lock. The screen can blank or lock. Keep the lid open. If Ubuntu cannot
grant the hold, Night Mail reports the error before opening the tuner.

## Data credits

Town coordinates and weather channels reuse the bundled post chart.
zones.json indexes those towns using tzfpy and timezone-boundary-builder
data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
The derived zone index is distributed under the
[Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
The global ISS minute track uses [NASA SSCWeb](https://sscweb.gsfc.nasa.gov/)
GEO coordinates from July 1 through December 30, 2026 UTC. orbit.gz
stores third differences of interleaved signed little-endian coordinates.
orbit.sha256 verifies the decoded array. New blocks are checked for
coverage, coordinate system and matching timestamps.
