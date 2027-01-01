# Home Hub — Project Spec

> A personal command center that runs your apartment — lights, music, routines — learns how you live, and comes alive for the moments that matter.

## Product Experience Contract — August 14, 2026

This section is the authoritative cross-system product contract. Subsystem
specifications provide implementation detail, but they do not override these
policies. Status labels mean:

- **SHIPPED/CURRENT** — capability exists in committed code. This is not proof
  that it is deployed, configured, healthy, or producing useful evidence in
  production; those claims require live verification.
- **DECIDED TARGET** — product behavior Anthony chose, whether or not an
  implementation exists.
- **RESEARCH NEEDED** — direction is agreed, but feasibility or a safe path is
  unresolved.
- **DEFERRED** — retained intentionally, but not in the near-term roadmap.

### Product model

**DECIDED TARGET.** Home Hub coordinates three layers:

1. **Context** — home/away, authoritative room, activity/media, time, weather,
   season, temporary Mood Context, guests, and scheduled events.
2. **Intent** — arriving, cooking, watching, quiet relaxing, listening,
   working, Winding Down, Sleeping, waking, socializing, or hosting an event.
3. **Response** — lights/scenes, music/ambience, chime/TTS/Alexa,
   notifications, and controlled devices.

The apartment should feel alive because Home Hub notices, interprets,
responds, and occasionally invites Anthony into a decision. “Alive” does not
mean random output or constant light movement.

**DECIDED TARGET.** Runtime status must distinguish three concepts that are
currently overloaded by the legacy `idle` mode:

1. **House state** — `Away`, `Home`, `Winding Down`, or `Sleeping`. House state
   answers whether the apartment is occupied/awake and which overnight or
   absence policy is authoritative. `Away` means the apartment is unoccupied
   and normal autonomous actuation is suppressed; `Home` is the occupied,
   awake baseline. `Winding Down` and `Sleeping` remain distinct states with
   their own contracts below.
2. **Activity** — what Home Hub is actually optimizing the environment for:
   `General` when Anthony is home and awake but no stronger activity is known,
   plus specific activities such as `Working`, `Gaming`, `Watching`,
   `Cooking`, `Relax`, and `Social`. A specific activity owns the environment
   only when its evidence has earned that authority.
3. **Inferred context** — softer, bounded hypotheses such as `Getting Ready`,
   `Heading to Kitchen`, `Returning to Desk`, `Sitting on Couch`, or
   `Late-Night Kitchen Visit`. These are not peer activity modes and must not
   silently claim the same authority as Working/Gaming/Watching/etc. Surface
   them as secondary context (for example, `Likely: Getting Ready`) and begin
   observationally; an inference may later earn narrowly scoped reversible
   actions after measured reliability.

**DECIDED TARGET.** `idle` is an internal detector/evidence condition, not a
user-facing house state or activity. A device reporting `idle` means only that
the device currently has no meaningful semantic activity; it does not prove
that the apartment is Away, Home, or Sleeping. Apartment absence is owned by
the explicit away/presence lifecycle. When Home Hub has credible evidence that
Anthony is home and awake but no stronger activity is established, the
user-facing state is `Home` with `General` activity and a deliberate
general-home response. Initial, stale, or otherwise untrusted `idle` evidence
must retain conservative behavior and must not relight the apartment overnight.

**DECIDED TARGET - 2026-09-08 (desk visual comfort).** Visual comfort is a
cross-Activity product invariant, not a separate semantic mode. While Home and
awake at the desk, internal detector `idle` still projects to `General` and must
not select a legacy uniform high-output lighting personality merely because no
stronger software semantic is recognized. Activity may shape atmosphere, but
L2/L5 glare balance, monitor/room contrast, and other eye-comfort boundaries
must remain comfortable across General, Watching, Working, Gaming, and other
eligible activities. The clear-housing L5 remains fixture-specifically
subordinate rather than brightness-mirrored to shaded L2. Display brightness
and warmth should be driven primarily by time, ambient/viewing conditions, and
physical desk context, with Activity making only bounded adjustments.
ScreenSync remains subordinate to these comfort boundaries and should represent
the perceived screen composition rather than amplify tiny saturated accents.
Desktop Watching is deliberately brightness-first during `day`: retain the
canonical neutral Watching/day color temperature and let bedroom ambient
lux/weather set useful brightness. L2 is the diffuse room-light lever;
glare-prone L5 may dim in bright daylight but must not lift above its canonical
daytime level. **DECIDED TARGET - 2026-12-01 (#370):** Fresh, source-qualified
desktop Desk Watching also stays brightness-first in `evening`: use authored
warm period CT and the existing L2 diffuse fill envelope, with L5 subordinate.
Screen saturation and dark frames must not replace useful functional light.
Use the existing schedule-aware day-to-evening ramp; current hard fixture
and user ceilings still take precedence. Keep queued writes tied to their
original physical receipt; an acknowledged Desk-only target remains eligible
only while independently fresh Desk qualification holds.
Unknown/Bed/projector contexts retain their existing cinematic envelope;
`night` and `late_night` retain representative ScreenSync color. Software
activity alone cannot establish Desk. This local candidate is not deployed or
physically accepted.
[#244](https://github.com/agatte/home-hub/issues/244) is the acceptance tracker;
#143, #136, #242, and #243 own the bounded implementation lanes.

### Portable host lifecycle

**SHIPPED/CURRENT — hardened 2026-09-02.** Latitude portability is a host
lifecycle authority above House State and Activity. Host state is `HOME`,
`TRAVEL`, or the transitional `RETURNING_HOME`. `TRAVEL` persists via
`~/.local/state/home-hub/travel-mode`; beginning Return Home atomically moves
that authority to `returning-home` so the core backend may boot without ever
advertising HOME prematurely.

Return Home is a local two-phase transaction. Apartment-network presence is
required unless explicitly forced. While `RETURNING_HOME`, backend bootstrap
arms a host-owned suppression that generic camera, geofence, process, or manual
presence cannot release. A localhost-only prepare endpoint durably writes a
transaction-tagged Home while that hold remains armed. Same-transaction retries
are fenced: a newer LEAVE is preserved as the winning occupancy event rather
than being overwritten by an old Return Home retry.

The durable `returning-home` marker carries the reconciliation identity, so an
interrupted Return Home always retries the same transaction. After hostctl proves
that transaction durably resolved, a localhost-only activation step releases the
host hold while `RETURNING_HOME` is still published. If Home is still current it
also releases Away suppression and may run best-effort arrival effects; if a
newer LEAVE won, ordinary Away suppression remains authoritative. Only successful
activation removes the marker and publishes `HOME`; dependent services are then
restored. A definitive prepare failure restores `TRAVEL`; ambiguous prepare or
activation remains `RETURNING_HOME` for retry. Post-publication service failures
are degraded HOME and never roll the host back to TRAVEL. Tunnel, Latitude
streaming, kiosk recycle, and kiosk restoration happen only after activation.
Pre-travel Latitude fusion context is not resurrected;
Latitude physical authority must be earned again from genuinely fresh post-return
observations. `home-hub-ambient.service` remains parked, and deploy/restart
tooling refuses both `TRAVEL` and `RETURNING_HOME`.

**OPT-IN Latitude power policy (authorized 2026-10-10).** The Latitude remains
the HomeHub backend host, but Anthony may use it as a travel laptop. The reviewed
[power policy](LATITUDE_POWER_POLICY.md) preserves HOME sleep/lid protection and
restores normal laptop blanking, locking and suspend only after Travel stops the
core services. Return Home restores the saved desktop policy and blocks system
sleep before backend startup. Installation and real suspend/resume acceptance
are separate from code publication; ordinary House State Away never arms this
power switch. Docker services also pause while the whole laptop is suspended.

**Travel and host placement (2026-12-29, #145).** The Latitude still hosts
HomeHub and now travels with the owner. The MacBook no longer works. When
the Latitude leaves the apartment, the home network can lose access to
HomeHub. The September DNS checks below cover name resolution on two
clients. They give no guarantee of server availability.

Travel Mode (#149) gates the HomeHub systemd user services and kiosk.
Pi-hole, Unbound and Uptime Kuma run in Docker with independent restart
policies. The Travel marker does not stop them. Repeated or interrupted
returns still need verification.

A [dedicated mini PC](audits/HARDWARE_PURCHASE_DISCUSSION_2026_10_24.md)
that stays home takes priority over buying a travel receiver. No model or
migration is approved. Account for the laptop camera and host-local
services before moving the server.

Basic apartment internet should still fail safely if the Latitude or its Docker
stack is unavailable. The Windows desktop currently receives Google Wifi
`192.168.86.1` as DNS and resolved normally during the 2026-09-02 real
Latitude-away window. A controlled 2026-09-04 outage then stopped only the
`pihole` container: direct DNS to `192.168.86.210` timed out while Google Wifi
resolved four unique cache-miss wildcard names, ordinary system DNS resolved
after a client-cache flush, and HTTPS returned 200. Pi-hole was restored
immediately and direct DNS recovered. A second controlled outage then verified
the same contract from Anthony's iPhone on Project Mercury with cellular data
and iCloud Private Relay disabled: fresh `wikipedia.org` and `python.org` loads
both succeeded while Pi-hole was confirmed down. Pi-hole was restored
immediately afterward and direct DNS recovered. This is sufficient
representative-client evidence that ordinary apartment DNS is not dependent on
Pi-hole availability. The first controlled test also exposed #224: HomeHub
`/health` can retain `devices.pihole=true` from stale cached state after current
Pi-hole reachability is lost.

A future decision to move the core off the Latitude would still have a real
sensing seam: `CameraService` currently runs in-process with the backend and
feeds `PresenceFusion` directly, while the off-host camera observation API is
scoped to the Windows `desktop` source. That migration work is now deferred,
not part of the accepted current-hardware solution.

### Everything Presence Lite viewer and zone editor (#137)

Settings → Automation → Everything Presence Lite opens an owner-only placement
view. Set `PRESENCE_LITE_HOST` to a private IPv4 address on the trusted LAN.
Blank disables the connection. The ESPHome native client requires a compatible
Lite on port 6053. This version supports the local unencrypted device API only.
Use the configured owner HTTPS address or local loopback. Guest, tunnel and
unauthenticated requests cannot read `GET /api/owner/presence-lite`.

A visible viewer requests snapshots twice a second. The first request starts a
shared, read-only subscription. Closing the panel clears the display. The
server normally disconnects after five idle seconds, on owner expiry or when leaving the
eligible Home state. The viewer keeps no tracking history and cannot start
at boot or affect lighting. Pausing it does not power down the sensor.
On Lite 1.6.0, a quiet but connected device can go minutes between reports.
After ten seconds label the last illuminance with its age, then hide it at
ten minutes. Never renew a coordinate, trial or editor permission this way.

The owner can explicitly start a **Room trial** from a live viewer with two
distinct configured occupancy zones on Lite 1.6.0. This keeps the same subscription
open for up to 15 minutes even with the page closed. Check or stop it from Room
trial in the same owner session. The trial ends on stop, expiry, session loss,
mode change, departure from eligible Home state, disconnect or service restart.
No auto-resume. The trial uses the outlines read at start. Stop before editing.
The owner-only GET and POST at `/api/owner/presence-lite/shadow` return
status, remaining time, a radar label and approximate totals. Two fresh
positions must agree for this baseline. All trial state clears at the end.

Only an explicit `combined: true` on start adds a side-by-side comparison.
It reads existing camera decisions in memory and compares them with Lite
zone flags and fresh coordinates. A second fresh track clearly outside both
zones can be tolerated. Desk takes priority. Competing locations are flagged.
Last-known labels expire within six seconds of observation and count as
unknown. Totals measure evidence coverage, never accuracy. The current
activity mode is context only. Two agreeing illuminance updates less than
ten seconds apart give a diagnostic band (low up to 20 lx, bright from
180 lx, mid between). It expires ten seconds after the last update.
No frames, trails or source details are returned by the comparison.
Neither trial identifies people, proves posture or controls automation.

**Optional Lite brightness.** Under Everything Presence Lite the signed-in
owner can confirm a separate switch at `/api/owner/presence-lite/brightness`.
Default off. Save only `lite_brightness.enabled`. A missing or unreadable
preference never starts a connection. When enabled, a separate read-only
subscription runs at Home while awake. It retains only the light reading
and its timing and band in memory. It never starts a viewer or trial.
Discard other reports. Clear the reading on disconnect, Sleep, Away, Travel,
return hold or disable. Keep the setting independent of camera consent.

For 1.6.0 use the unique illuminance sensor in lx. The first reading can
be cached. Wait for a distinct value and a stable band for 30 seconds.
An unchanged value cannot extend the ten-minute limit since the last change.
Age measures receipt by HomeHub. Dark begins at 9 lx or less and ends at
15 lx. Bright begins at 45 lx or more and ends at 32 lx. These are starter
thresholds. Brighten or dim up to 10% **from the scene level**, respectively.
The middle band uses the scene level. Existing limits still apply.

Only automatic Relax selected by the physical Couch rule may use this
input. Require a matching, live Latitude YOLO Couch observation under
eight seconds old without a competing Desktop report. On the existing
lighting pass, replace the camera curve for the living room lamp and
kitchen pendants (L1, L3, L4) when already targeted on. Recheck evidence
and lamp ownership at acceptance. Never infer presence, wake a lamp,
alter a scene or manual hold, adjust the bedroom, or start a separate
lighting pass from Lite. If unavailable, keep the existing calibrated
camera fallback or normal scene brightness. Navigation, gaming, learning
and the room trial keep their existing inputs.

The map uses sensor-relative millimeters. Slots can switch people. Both axes
must be fresh within three seconds. Occupancy describes the most recent report,
which may include the sensor's off delay. An empty rectangle is unconfigured.
Do not infer a departure from missing positions. Lux is the device's own reading,
independent of camera brightness. Firmware without Assumed Present exposes no
such signal. Before naming zones, check orientation, seated stillness, passing
traffic, several people, empty-room behavior and network loss.

Legacy devices report rectangular boundaries. For polygon-only firmware,
the ordinary viewer reduces occupancy outlines to setup flags in memory.
An unreadable outline means setup is unknown. During an
Assumed Present hold the sensor may keep its last zone occupied. Suppress
positions until the hold ends and both axes report again. A missing hold
report does not prove that the firmware lacks this feature. Small shifts in
reported position do not establish movement between rooms.

**Edit zones** opens a private layout for the active owner on Lite 1.6.0.
The separate uncached `GET /api/owner/presence-lite/layout` reads four occupancy
and two entry outlines. A reported empty initial text permits a first outline.
A missing report does not. Coordinates stay in sensor-relative millimetres.
Room labels are suggestions. Drafts live in the open panel only. The preview
checks whether a reported position falls in a shape, independently of firmware
occupancy and holds. Closing, hiding or locking the panel discards drafts.

Review and confirm one replacement at a time. Only an explicit same-origin
owner `POST /api/owner/presence-lite/zone` can submit a simple polygon with
3–20 distinct corners. HomeHub checks the device, latest layout and active
owner again before sending. A matching live value confirms the sensor response,
not persistence after a power cycle. On uncertainty, reopen and inspect the
layout before making another change. There is no automatic retry, erase,
entry/exit switch, firmware update or automatic room assignment. Outlines
are private and are not written to HomeHub history.

Check a seated baseline, a walk through the kitchen and an actual exit
before comparing a hold with camera observations. Measure total clear time
from the physical exit, including device delays. Do not infer playback,
identity, or continued presence from a missing target or silent connection.

### Camera location and posture (#80)

A person can be visible without a known location. A Bed location never
proves that someone is reclining, asleep or awake. The following inventory
covers both active consumers and the historical bedroom rules.

| Consumer | Current behavior |
| --- | --- |
| Desktop camera agent and camera observation route | A close face can establish Desk. A calibrated distant pose can establish Bed. A newly published zone needs support in that frame as well as a settled location. A person without a room can still count as present. A pending pose without a confirmed person leaves presence unknown. |
| Latitude camera and fallback | Latitude observes the living area and can identify Couch. Current Couch posture is suppressed. Old Desk and Bed crop constants remain for compatibility. A raw camera fallback cannot supply a Bed and posture pair. |
| PresenceFusion, camera status, light adjustment history, automation and screen sync | Take location and posture from the same winning observation. For normal decisions keep the location window of five minutes and limit posture to eight seconds from capture, including delivery time. A frontal Desktop Desk can carry upright or slouched. A Desktop Bed carries no posture. A separate diagnostic posture may come from older senders. |
| Desk guards, lighting output checks, living room context, transit and kitchen | Keep the separate physical presence and conflict checks. A legacy conflicting Bed report can still block Desk. The longer location window grants no extra screen control. |
| Working composition and static light calculator | Bed alone can lower the two bedroom lamps in Working or Idle after dark. The older calculation for explicitly reclining in Bed is kept for historical tests. |
| Watching, settings and startup | A selected projector limit may lower the corresponding lamp ceiling at Bed. Keep selected keys on save, even at factory values. For old rows that expanded missing fields to defaults, only a distinct saved value shows a choice. Leave the reclined-only ambient setting dormant. See #154 for room acceptance. |
| Mode history, predictor and comfort study | Mode transitions still use Latitude enrichment. Older Desk, Bed and posture labels remain readable. The light adjustment context is fused separately. The comfort study grants no light control. |
| Navigation capture and replay | Use one checkpoint and a bounded remaining life per camera. [Replay compatibility](replay/NAVIGATION_V1.md#camera-timing-and-older-checkpoints) describes which historical checkpoints can be interpreted. |
| Historical Relax and Watching sleep rules | The periodic loop calls neither rule. Constants, the legacy setting, direct calculation tests and expiry of an already saved sleep stamp remain compatible. Changing the old flag cannot enable a rule. Wind-down and morning decisions stay with #138 and #139. |

**Camera startup and reporting.** A failed or held start keeps a fixed
reason for this service run. Starting the service later is separate from
having current observations. A transient missing or pending open gets one
early watchdog check after 15 seconds, then the usual five-minute cadence.
Keep one pending open, preserve bounded escalation for a persistent wedge,
and recheck the same service and reason after waits. Reattach both navigation
consumers on recovery and discard their earlier arming evidence. Preserve
accepted leases and their original release deadlines.
During an opt-out, keep a pending service or an unconfirmed driver
release visible even after navigating away and back. Before restarting,
check the saved preference, completed shutdown and Lite preference.
Leave an uncertain opt-out in place for review.

Settings → Automation → Camera detection checks Desktop and Latitude
separately. Current means a determinate report up to eight seconds old,
including delivery time. A negative counts. A heartbeat, a retained room
or an unavailable detector cannot substitute. These labels neither grant
lighting authority nor prove the state of a physical camera light.

**Latitude calibration.** A person without a room can count as present
without qualifying for calibration. A new Couch candidate needs 15 seconds
of support. With fusion available, calibration also requires a positive
Latitude Couch report no more than eight seconds old at submission. A
Desktop or Lite report cannot satisfy that check. The dashboard lets the
owner refresh detection and explains a refusal using a known error code.
A rejected calibration does not authorize a camera restart or another try.

The camera's brightness number is the mean grayscale value on a 0–255
scale. The Lite measures illuminance in lux. Keep them separate. The
camera preview uses a calibrated living-room sample up to 30 seconds old
and a positive baseline. Paused, disabled, unavailable, uncalibrated or
out-of-window data gives a neutral multiplier. The preview is the camera
curve alone. Mode, weather, lamp limits and manual control can all affect
the final result. A missing, unreadable or incompatible brightness setting
cannot provide calibration. Keep detection available on a usable handle
and show the specific reason. Never retry a driver write to obtain proof.
The Lite comparison has no lighting authority.

Scene furniture in Apartment Canvas, sleep records, audio descriptions,
peripheral names and activity or emotion examples grant no camera authority.
Desktop location belongs to #201, seated posture calibration to #56 and a
future calibrated Bed lighting policy to #202. This work enables no new
collection, recording or whole-room lighting policy.

### Optional camera analysis cutoff (#402, #749)

Keep optional recording disabled, including when legacy capture flags are set.
The camera path must not open a capture file. Direct offline writer tests
do not qualify a disk sink for camera use. The independent presence detector
and its Sleep and wake controls remain separate.

For synthetic in-memory analysis, pin the owner before capture. Discard
expired offers and invalidate pending work on handle replacement, Sleep or
stop. Wake cannot restore old work. Prepare derived results without holding
the camera or publication lock. Only the final in-memory append under the
same lock as generation revocation commits a result. An earlier check does
not authorize a later file write. Release frame references before preparing
results and before waiting for the next worker command.

Cancellation prevents delivery. A blocked native operation may still hold
its input until it returns. Require independent lifetime and disk review,
isolated Linux checks and operator-present hardware verification before
enabling optional recording.

### Autonomy, trust, and interaction

**SHIPPED/CURRENT.** Committed code contains confidence fusion, fixed
auto-apply thresholds, rule and brightness suggestions, acceptance/dismissal
records, notifier surfaces, manual-override tracking, and several learned or
adaptive lanes. Their current production health and whether feedback changes
future behavior require the production/autonomy evidence audit. A committed
confidence threshold is a mechanism, not proof that an action has earned
autonomy.

**DECIDED TARGET.** Autonomy is consequence-based, not governed by one
universal confidence threshold:

- Low-consequence, reversible lighting may auto-apply on strong direct
  evidence.
- Starting or changing music is more intrusive and needs stronger context or
  a demonstrated learned preference.
- Spoken Alexa interruptions are rate-limited and normally use the opt-in
  suggestion interaction below.
- Device shutdown, especially the projector, needs explicit intent, a visible
  timer, or sustained multi-signal evidence.

Each action in each context follows its own trust ladder: suggest a specific
action; record acceptance, rejection, correction, and later manual behavior;
graduate only after repeated success; measure quick reversals after automatic
application; and demote to suggestion-only when errors rise. Feedback must
alter future policy, not merely resolve a notification row.

**DECIDED TARGET.** Use three recognizable sounds:

1. **Arrival chime** — warm acknowledgment that arrival was noticed.
2. **Suggestion chime** — subtle signal that an optional idea is available.
3. **Warning chime** — rare, reserved for a real problem needing attention.

For an uncertain but useful suggestion, play the suggestion chime without
unexpected speech. Anthony may ask, “Alexa, ask Home Hub what is it?” Home Hub
then gives one concise contextual suggestion and accepts an answer to accept,
reject, modify, defer, or show it on the dashboard. No answer means no action;
ntfy and the dashboard remain secondary records. Do not repeat the same
unresolved suggestion in the same context. Working does not globally suppress
relevant chimes; Sleeping suppresses normal prompts, and Winding Down permits
only relevant ones. Low-consequence, high-confidence actions may remain
silent.

### Sensor and room authority

**SHIPPED/CURRENT — reconciled 2026-08-30.** Physical room authority is
source-qualified. The Latitude `CameraService` uses YOLO26n-pose/OpenVINO as
the real-person authority gate. MediaPipe cannot create presence by itself;
after YOLO confirms a person, a strong face or valid MediaPipe pose may
supply supporting `couch` localization; the old recent-face anchor is not
required once YOLO has established real-person authority. Latitude Couch posture is currently
suppressed upstream because there is no approved Couch-posture consumer. YOLO confidence `<=0.01`, model
unavailability, or inference failure is **unknown**, not absence. Present
promotion uses the validated `0.25` threshold with a three-frame positive dwell.

The Windows Desktop camera is the bedroom locator. A close accepted face is
calibrated immediate `desk` evidence; distant pose geometry may commit `bed`
after three frames when shoulder scale/location and landmark visibility agree.
Ambiguous geometry abstains. Bed is a physical zone only; it does not infer
Sleeping, Watching, Working, or bed posture.

`PresenceFusion` resolves trustworthy physical-source conflicts by freshness.
Transit/DeskExit consume strong physical zones; unknown Latitude authority may
hold existing physical context and blocks new path-light arming rather than
manufacturing an empty-room transition. The post-deploy real-room Couch and Bed
acceptance checks remain tracked in #198 and #201.

**SHIPPED/CURRENT — reconciled 2026-08-31.** Accepted Latitude Watching can
own the laptop ScreenSync source through fresh process/activity context, but
it does not create physical presence. Media/process evidence is never Couch,
face, posture, or strong-presence authority; physical Couch authority remains
with the YOLO-gated Latitude camera path.

**SHADOW-ONLY.** The living-room `CapabilitySnapshot -> DecisionContext` gate
remains computation/observability only. It evaluates physical/source evidence,
policy vetoes, and current light owners with stable reason codes, but grants no
write permission and does not select scenes, change Activity, or call apartment
writers. Future Scene Curator/autonomy must graduate separately.

### Arrival

**SHIPPED/CURRENT.** The committed arrival path releases away suppression,
reapplies lighting, can speak a welcome line, applies a staged VibeRouter plan,
and notifies. Issue [#107](https://github.com/agatte/home-hub/issues/107)
contains the shipped and remaining history. Live geofence and device health
still require verification.

**DECIDED TARGET.** Evening arrival plays the subtle arrival chime, silently
acknowledges detected presence, establishes an atmosphere influenced by time
and weather, applies any explicitly staged Mood Context or vibe, and may offer
music or ambience according to context and earned preference. Arrival is an
experience, not only a static mode switch.

### Mood Context

**Current behavior.** Personalization accepts feedback without a camera.
The page reads saved preferences when opened. Estimates and history are
requested separately. A fresh estimate is paired only if the owner checks
the box to include it. Enabling optional estimates can still record samples
independently of this page. Neither feedback nor facial estimates change the
lights or the current activity. Explicit text requests remain separate.
[Personalization](PERSONALITY_LAYER.md) describes the controls and the
limits of the available evidence.

**DECIDED TARGET.** Product terminology is **Mood Context**, a temporary,
practical preference with six states:

- Upbeat / energetic
- Calm / cozy
- Down / reflective
- Stressed / overwhelmed
- Focused
- Neutral / no preference

Anthony normally volunteers Mood Context through Alexa or the dashboard.
Facial and behavioral evidence may support a gentle question—such as “Want
something cozy tonight?”, “Feel like something more upbeat?”, or “Keep things
quiet for now?”—but must not silently assert a strong emotional conclusion.
Mood Context expires after a reasonable time or major context change; it is not
a permanent automation mode.

**DECIDED TARGET.** Calibration pairs an explicit self-report with a frozen
20–30 minute evidence window ending before the prompt appears. The summary
includes distribution/median, variability/trend, face-visibility coverage,
source camera, authoritative room, activity, music, weather, and time, and it
excludes behavior while Anthony reads or submits the form. Retained atmosphere,
accepted scenes, stopped audio, and changed music are more important outcome
signals than detector correlation alone.

### Everyday living-room intelligence — first product vertical slice

**DECIDED TARGET.** After the production/autonomy evidence audit, this is the
first end-to-end product experience to implement. Blocker-level
capability-health or degraded-context defects identified by that audit must be
addressed before the affected living-room behavior; non-blocking P1 work may
proceed alongside the slice.

- **Quiet couch:** with couch presence and no music/video, choose a relaxed
  living-room scene influenced by time, weather, season, and Mood Context.
  Keep audio off unless Anthony accepts a suggestion or the specific policy
  has earned autonomy.
- **Listening couch:** with music but no video, lighting may become more
  expressive and colorful while remaining intentionally composed. Use music
  energy/genre/album palette plus Mood Context, time, weather, and season;
  protect kitchen and path task lighting.
- **Settled couch:** after 15–30 minutes on the couch without media, maintain a
  chill atmosphere and optionally offer high-quality weather ambience when
  compatible. Down/reflective plus rain or storms strongly favors rain/storm
  ambience; upbeat favors music and a vivid but tasteful scene.

### Scene Curator and evolving atmosphere

**SHIPPED/CURRENT.** Scene Browser shows manual choices from presets, saved
scenes and the Hue bridge. A stale or unavailable bridge list leaves local
choices available. The bridge list cannot establish which individual lamps
will accept an action. Existing mode and time overrides, Relax drift,
weather overlays and brightness suggestions retain their own rules.

The optional living room curator ranks three atmospheres for a qualifying
`physical_context_relax` session. The current pool includes Moss & Ember,
Rainy Forest and Listening Glow. Ranking uses the period, available weather
and music context, recent use and a stable priority. The
`LIVING_ROOM_ATMOSPHERE_ENABLED` setting defaults to false. This pool is
separate from the manual scene list. Broader ranking and scoped feedback
remain with [#130](https://github.com/agatte/home-hub/issues/130).

**DECIDED TARGET.** The Scene Curator classifies scenes by room, intent,
Mood Context compatibility, time, weather, season/holiday,
energy/stimulation, and functional versus aesthetic role. Selection priority
is: safety/task lighting; authoritative room/activity; Mood Context; weather,
time, and season; then variation and recent-use avoidance.

Long sessions keep one recognizable identity while evolving slowly: brighter
and more neutral in late afternoon, warmer through golden hour, richer and
somewhat dimmer in evening, softer and less stimulating late, and deliberate
toward bedtime during Winding Down. Use slow crossfades, avoid abrupt
clock-boundary swaps, and do not reset the entire atmosphere on every
recalculation. Seasonal and Hue holiday scenes enter eligible pools during
their seasons; functional minima still win, while a scheduled event overlay
may make the matching holiday pool dominant.

**DECIDED TARGET.** Scene feedback applies immediately to the session and
teaches future selection with preserved scope:

- “I don’t like this scene” is a strong broad down-rank; repeated explicit
  dislike may exclude it from automatic selection.
- “This isn’t right right now” is context-local.
- “Too bright/colorful/warm/stimulating” corrects that attribute in context.
- Manual replacement without explanation is weak implicit negative evidence.

A brief follow-up may distinguish “never” from “not for relaxing.” One
rejection never permanently blacklists a scene; repeated explicit feedback is
stronger, and seasonal scenes can return in a later season unless globally
disliked.

### Weather ambience

**SHIPPED/CURRENT.** Weather-reactive lighting and Sonos ambient playback exist
in committed code, with streams and local-file fallbacks. Current policy is
broader than the decided target, and production source quality/health is not
established. Issue [#79](https://github.com/agatte/home-hub/issues/79) tracks
Sonos-side stream-health observability.

**DECIDED TARGET.** Automatic weather ambience is primarily a Relax/living-room
behavior. Do not auto-play poor short loops during working, gaming, cooking, or
unrelated contexts. Prefer curated long-form recordings or reliable streams;
fall silent when no quality source is available. Stopping a source teaches a
source/context preference rather than globally disabling weather awareness.

**RESEARCH NEEDED.** Higher-quality weather-audio sources and any YouTube
playback path; issue [#40](https://github.com/agatte/home-hub/issues/40) is the
existing YouTube/Sonos research tracker.

### Music Curator

**SHIPPED/CURRENT.** Home Hub can import an Apple Music XML library, map and
play supported Sonos favorites/playlists, generate Last.fm/iTunes-metadata
recommendations, and choose among playable mappings with a contextual bandit.
Apple Search API promotional preview URLs may remain catalog metadata, but Home
Hub does not play them as entertainment or treat them as analyzable audio.
It cannot arbitrarily browse Apple Music and reliably queue any catalog item.

**DECIDED TARGET - 2026-09-16.** Music intelligence is one shared system, not
separate Game Day, Social, gaming, mood, and recommendation engines. Those
contexts supply source-qualified facts through adapters; the shared core turns
that context into musical intent, combines it with Anthony's taste/familiarity
evidence, verifies real provider candidates, uses learned preference evidence,
and only then hands an allowed candidate to the existing playback boundary.
Sonos is a playback surface, not the conceptual music catalog. AI/model vendors
and music-analysis models remain replaceable behind provider-neutral
interfaces; no generic language model may fabricate a playable provider item.

**IMPLEMENTED/SHADOW (#260).** Shadow discovery may add source-qualified semantic
ranking evidence through a provider-neutral `MusicSemanticAnalyzer`. The first
adapter uses bounded/cached Last.fm artist and representative-track top tags;
deterministic intent presets cover existing contexts such as Game Day, Social,
gaming, energetic, relax, and Valheim/Norse-style requests. Semantic fit is
explainable ranking evidence only: canonical taste rejection remains
suppressive, novelty policy remains separate, and missing/provider-failed
semantic evidence preserves the prior discovery ranking unchanged.

**IMPLEMENTED/SHADOW (#261/#263).** The Music page exposes a deliberate
non-actuating Discovery Lab for human evaluation. Explicit `Fits me`,
`Interesting`, and `Not for me` judgments are durable, provider-qualified
feedback events with context/provenance and idempotency protection; passive
viewing is never preference evidence. These events feed the canonical taste
snapshot and therefore later shadow ranking, but do not write MusicBandit
rewards or authorize playback. Artist-level feedback changes affinity only: it
never makes unseen tracks familiar, and a later contradictory judgment remains
in history and can reverse earlier ranking/suppression rather than deleting it.

**IMPLEMENTED/SHADOW (#264).** Game Day, Social, and Gaming can resolve current
source-qualified HomeHub facts into the same discovery engine used by the
manual Discovery Lab. Game Day consumes held Game Day state/cache plus persisted
stakes/team-form facts without initiating ESPN refreshes; Social uses bounded
session-phase and current Sonos facts; Gaming requires fresh Desktop foreground
game authority before a specific game identity such as Valheim may specialize
semantic intent. A merely running/background or stale game process remains
generic Gaming context. Live-context status is read-only and live preview is
explicit, suggestion-only, and non-actuating; durable explicit feedback still
feeds the canonical taste snapshot and is applied on the next preview. Existing
Game Day playback policy, MusicMapper/Sonos ownership, DND, Sleeping, Away, and
all actuator gates remain authoritative.

**IMPLEMENTED/SHADOW (#265).** Explicit user music requests now resolve through
one provider-neutral suggestion contract rather than Alexa- or UI-specific music
semantics. Strict familiarity requests return only provider-verified Sonos
favorites that the canonical taste snapshot classifies as familiar/proven; the
system abstains instead of relabeling exploratory identities. Explicit “new
music” requests use the existing taste-adjacent discovery engine with elevated
but bounded exploration. Ordinary mood/recommendation requests (for example,
“I’m feeling energetic”) remain familiarity-heavy, targeting roughly five
verified familiar/proven suggestions per one exploratory artist cluster at a
six-result request size. Results expose resolved kind, mode, policy, semantic
intent, rationale, source/provenance, and remain suggestion-only with no Sonos,
MusicMapper, queue, or MusicBandit mutation. This is the music-domain target
that shared command ingress (#262) may call later; #262 still owns Alexa/text/
voice transport and command routing.

**IMPLEMENTED/SHADOW (#266).** MusicBandit and canonical Music Intelligence now
have explicit evidence ownership. Durable `SonosPlaybackEvent` rows are the
canonical preference evidence consumed by `MusicTasteSnapshot`; the
`MusicBandit` posterior is a derived Thompson-sampling selection model over that
same history and is therefore not blended back into taste or injected into
curator context. This prevents one play/skip from influencing the same shared
ranking twice and prevents prior-only/cold bandit arms from manufacturing
familiarity. `MusicMapper` continues to use MusicBandit for context/weather-aware
playlist selection, and the curator may consult posterior means only as a
read-only fallback when canonical taste is unavailable. Explicit #263 feedback
remains separate evidence and never becomes a bandit reward.

**IMPLEMENTED/SHADOW (#267).** Provider/catalog verification and HomeHub playback
capability are now separate facts. `VerifiedMusicCandidate` retains provider
identity verification for compatibility but exposes explicit catalog verification,
playback capability, adapter, and playback reference. Sonos favorites/playlists are
playback-capable only when the Sonos service exposes the same supported resolution
path used by `play_favorite()`; Apple Music shortcut containers with no resolved
resource are explicitly unsupported even if they expose a display URI. Last.fm +
iTunes discovery tracks are catalog-verified metadata identities only and are
reported as `metadata_only`, with no Sonos playback adapter/reference. Discovery
and the Music page may recommend/explain those tracks, but future assisted playback
must require the stronger playback-capable predicate. No new playback path, queue
mutation, provider credentials, or autonomy is introduced by this boundary.

**IMPLEMENTED/SHADOW (#268).** Recommendation trust is now an explicit,
provider-qualified policy over canonical taste evidence, durable human approval,
and #267 playback capability. Familiar/request results expose `suggestion_only`,
`approved`, or `proven` with reasons and a separate future-playback-eligibility
flag. Approval is append-only evidence for one exact provider identity and can be
revoked without deleting history; a single approval never fabricates familiarity
or upgrades a candidate to `proven`. Independent canonical taste evidence is
required for `proven`, while rejection or explicit revocation demotes safely.
Approval is accepted only for currently verified candidates with a supported
playback adapter/reference. If an approved candidate later disappears from the
live catalog, its stored provider-qualified identity remains revocable. Last.fm
and iTunes metadata-only discovery remains `suggestion_only` even after positive
taste feedback because it has no supported HomeHub playback path. The Music page
can record approval/revocation and explain trust state, but this slice remains
non-actuating: no Sonos play/queue calls, MusicMapper mutation, bandit reward,
provider credential change, or autonomous playback is introduced.

**IMPLEMENTED/SHADOW (#271).** Provider-backed playback capability now uses
a provider-neutral composite catalog plus SoCo's built-in Apple Music ShareLink
adapter, not a second Apple credential. The existing iTunes discovery source
already returns Apple's numeric track ID and `music.apple.com` track URL. Exact
URL canonicalization to `song:<provider_id>` proves provider identity, but does
**not** by itself prove this Sonos household can queue/play the item. Exact
matches remain `pending_verification`, expose no playback adapter/reference, and
cannot become playback-eligible until a durable live proof exists for the same
Sonos household. The durable capability marker is
`app_settings["music_apple_sharelink_capability"]`; it must contain
`verified=true` plus the exact Sonos `household_id`, so proof from another
household cannot silently carry over. The accepted live proof passed on 2026-09-17 for household
`Sonos_p0ke6wBJuuyNazhLDovfrhTRSM`: Apple track `1713833576` (AJR ? ?Bang!?)
was appended at queue position 101 and audibly confirmed by Anthony during a
~15-second run. Cleanup removed only that append and restored queue 101 -> 100,
volume 25 -> 15, NORMAL play mode, STOPPED transport, and the prior fireplace
URI. The household-scoped capability marker records `verified=true` plus audible
user confirmation. #271 is deployed in production at `896df94`. Missing, malformed, mismatched, or non-Sonos
cases remain metadata-only. Trust events re-verify the exact `(provider,
provider_id)` through Apple's public lookup endpoint rather than rediscovering by
title. `SonosService.play_apple_music_share_link` requires the same exact numeric
ID/URL match, enqueues first, preserves the existing queue/play mode, and only
then jumps to the returned queue position. It has no REST route, automatic
caller, or title/URI fallback. `/api/music/catalog/status` reports
`credentials_required=false` and `queue_test_required` until household proof,
then `live_verified`; the endpoint itself remains non-actuating. Production
research confirmed SoCo 0.31's direct Apple Music SMAPI `getAppLink` call is
rejected server-side before any token or link state is created; that credential
path is abandoned rather than worked around. No provider credential is required
or stored by #271.


**DECIDED TARGET.** Anthony is familiarity-heavy. Ordinary discovery should
default to roughly one unfamiliar selection per four or five familiar ones and
expand outward from demonstrated taste rather than maximize novelty. Explicit
requests such as "play new music" may raise the exploration budget, while
requests such as "I'm feeling energetic" should convert the requested mood into
structured musical intent and use the same taste/catalog pipeline. Gaming may
add semantic context such as Valheim -> Norse/Viking/folk/ritual/epic without
requiring a hard-coded playlist per game. Game Day and Social are initial
consumers of the same architecture.

**DECIDED TARGET.** Familiarity is identity-specific. A familiar artist can
make an unfamiliar track adjacent or promising, but does not make the track
itself familiar. Artist-level discovery should prefer coherent evidence across
multiple tracks because a useful new artist is one where several songs may fit,
not merely one isolated recommendation. Quick/repeated skips, full listens,
manual replay/selection, saves/favorites, explicit feedback, "what is this?",
and early stops of Home Hub-started music contribute with source/context
provenance; ambiguous actions must not be overlearned. `MusicBandit` remains the
learned selection model for mapped favorites, while the durable playback events
that train it are the canonical shared preference evidence; the derived posterior
must not be counted again as independent taste evidence.

**DECIDED TARGET.** Autonomy graduates by consequence and evidence: shadow
curation first, recommendation/approval next, narrow assisted playback only for
approved/proven candidates, controlled exploration when explicitly requested,
and a trusted contextual/session DJ only after real evidence. DND, Sleeping,
Away, lifecycle, ownership, and playback-safety gates remain authoritative.

**LIVE VERIFIED (#271).** The accepted Apple Music ShareLink proof used exact
Apple track `1713833576` (AJR ? ?Bang!?) on the Living Room Sonos. The first
~3-second transport-only probe was explicitly rejected as insufficient because
Anthony heard nothing. The accepted rerun temporarily raised volume 15 -> 25,
played for ~15 seconds, and Anthony audibly confirmed the track. Cleanup removed
only the appended queue item and restored queue 101 -> 100, volume 25 -> 15,
`NORMAL` play mode, STOPPED transport, and the prior fireplace URI. The non-secret
capability marker is household-scoped and records audible user confirmation; it
does not itself start playback. #272 now owns the first narrow assisted-playback
authority path; controlled discovery/session-DJ behavior stays later under #254.
Representative audio access for semantic analysis/embeddings remains separate research.

**DEPLOYED / PHYSICALLY ACCEPTED (#272, closed 2026-09-18).** The first assisted-playback slice is an
explicit-action authority, not an autonomous DJ. The caller supplies only a
durable `client_event_id` plus exact `(provider, provider_id)`; HomeHub re-resolves
the candidate, current approval/proven trust, provider capability, house/lifecycle
state, and Sonos ownership at execution time. No caller-supplied trust, URI, title,
mode, or stale preview context can grant playback authority. The first supported
adapter is exact Apple Music ShareLink tracks only; Sonos favorite/playlist
containers are deliberately excluded because their existing playback path clears
and shuffles the queue. Assisted playback requires Home/Awake, DND off, no
Travel/Return hold, no active TTS or ambient Sonos owner, connected Sonos with a
closed breaker, STOPPED/NO_MEDIA transport with no loaded track, and NORMAL play
mode. Any existing/paused/manual playback is treated as user ownership and is not
replaced. The historically deployed #272/#278 path required a music-volume curve and never
wrote Sonos volume. Physical acceptance on 2026-09-17/18 proved that
treating any nonzero volume below the mode target as acceptable is not sufficient:
two runs at volume 15 reached Sonos PLAYING but were inaudible to Anthony, while the
earlier #271 capability proof was audible at 25. **LIVE VERIFIED/DEPLOYED (#278):**
the historically accepted assisted playback path therefore required the
stopped speaker to already equal the current mode/time volume target. Above-target
requests were suppressed; below-target requests failed closed as
`sonos_volume_below_playback_floor`. On 2026-09-18 the accepted Working/late-night
run used the exact target volume 10, verified AJR `Bang!` was PLAYING with advancing
position before returning `played`, and Anthony audibly confirmed the result.

**Accepted explicit intent (#375; local implementation, physical acceptance pending).**
Operator-initiated Sonos Prepare preview/confirm and approved Apple Music Play
are independent of activity, including internal idle while physically Home. The
shared manual policy requires the automation house state to be Home and the away
manager to explicitly report not Away; hard Away, Travel/Returning Home, Sleeping,
DND, TTS, ambient, unavailable authority and manual/owner takeover still block.
No Listening activity, house-state change or autonomous permission is created.
Explicit Play admits an already unmuted, nonzero current volume up to **30 day,
25 evening, 18 night/late_night**; unknown time authority fails closed. The UI
consumes the backend manual policy and reports current volume versus ceiling.
This replaces the historical exact-mode-target/floor rule for explicit requests
only; quiet playback remains possible and audibility needs physical acceptance.
Activity transitions alone do not invalidate intent; an Away/Sleeping revision
prevents old intent reviving after a round trip. Ownership, source/queue, manual
intent, lifecycle and volume checks continue through enqueue and verified start.
Prepare remains a read-only preview followed by a single-use, 45-second,
source-fingerprinted discard confirmation with an empty queue. Play requires a
separate confirmation, an empty queue/unloaded source, and the existing guarded
append/proof contract. Nonempty/unknown queues or loaded/unknown sources refuse
without writes; failed appends remain retained rather than cleared.
The #375 diagnostic-only improvement is deployed in `a78f11a7`: the
operator-confirmed read-only Music Preview returned `source_stopped_but_loaded`
for a STOPPED speaker with retained source evidence. It reports only safe
allowlisted reasons; no automatic unload occurred. STOPPED alone does not
prove an unloaded source or identify which source field is populated.

**Accepted STOPPED-source preparation (#375, deployed in `6654f1e4`).**
The kiosk-authenticated, single-use 45-second preview/confirm flow admits
verified stopped, nonqueue Sonos music transports only when queue identity and
revision, coordinator, empty queue, NORMAL mode, positive volume, unmuted state,
and source/ownership/policy fingerprints pass rechecks before the write.
Preview displays a generic stopped-source label rather than URI or unverified
title. A second, explicitly labeled user confirmation discards that source via
a verified empty SetAVTransportURI; it never Stops, Plays, clears a queue,
adjusts volume/mute, or changes lifecycle/activity. The paused-track flow is
separate and unchanged. There is no atomic Sonos compare-and-clear primitive
against outside controller races; this is bounded best-effort manual authority,
not permission for autonomous cleanup.

**Observed HTTP source and accepted follow-up (2026-10-11/12, #375 / PR #388).**
The initial stopped-source release refused direct HTTP despite matching
CurrentURI/TrackURI and music metadata because its allowlist excluded HTTP.
The merged [PR #388](https://github.com/agatte/home-hub/pull/388) added
strict qualification: matching HTTP CurrentURI, TrackURI and a DIDL musicTrack
audio resource/protocol. Unverified streams, unsafe ownership, and lifecycle
conditions still refuse without writes. PR #388 was deployed as build
4451e814; the operator subsequently confirmed Preview, separately confirmed
source unload (Sonos unloaded and ready), and audible playback of an explicitly
approved Apple Music track on 2026-10-12. These are dated acceptances, not
permission for autonomous or unguarded playback. A later diagnostic-only
zero-volume ordering correction is tracked under
[#392](https://github.com/agatte/home-hub/issues/392).
Neither action runs without its separate user confirmation; neither automatically
clears an existing queue, writes volume/mute, or changes modes. Play starts only
the explicitly approved track after the guarded verification path.
Auto-selected music retains its conservative mode-dependent policy.

**DEPLOYED (#274 foundation; partial #273 adoption, build `7f309a3`).** HomeHub now has one durable
audio-ownership authority with separate queue/source, transport, volume, and
temporary-interruption dimensions. A lease is evidence-backed and persisted in
`app_settings`; restart recovery restores provenance but never infers ownership
from a title, elapsed time, or silence. Authenticated/manual REST, guest, and
WebSocket Sonos actions—including TTS interruption/restore transactions—run lease
invalidation and their complete Sonos transaction under the shared authority lock;
confirmed off-dashboard skips invalidate queue/transport ownership as well.
Manual volume changes invalidate volume/interruption ownership without
unnecessarily surrendering an otherwise valid queue/source lease.

MusicMapper is the first consumer. Mode auto-play may acquire queue/source +
transport ownership only when fresh Sonos evidence is physically neutral:
STOPPED/NO_MEDIA, NORMAL play mode, an empty queue, and no unrelated loaded
source. STOPPED alone is explicitly not permission; stale SHUFFLE, a retained
ambient/source URI, a nonempty queue, paused playback, or unavailable proof
fails safe to suggestion/no actuation. The initial queue replacement is guarded
by both the central lease and a final exact Sonos preflight fingerprint so a
manual change between inspection and mutation wins.

After a successful mode auto-play, HomeHub persists the exact owning mode/favorite
plus Sonos queue UID, UpdateID, queue size, first-item fingerprint, play mode,
transport state, source URI, active queue track, and active track URI. Sonos'
whole-second polling cannot reliably distinguish a natural queue advance from a
physical/Sonos-app Next or Previous at a track boundary. HomeHub therefore never
renews destructive cleanup authority across an off-dashboard PLAYING-to-PLAYING
title change: any such boundary invalidates queue/transport ownership before the
older 10-second/80% heuristic is used for preference logging. This is deliberately
fail-closed; it can surrender ownership on a genuine natural advance, but it cannot
misclassify a human navigation as still HomeHub-owned.

The exact fingerprint is durable provenance, not permission for destructive
mode-exit cleanup. Sonos exposes no conditional/CAS Stop or Clear, so a physical
Next/Previous can still win in the gap after any final proof but before a Stop or
Clear command. **This slice therefore never stops or clears Sonos on MusicMapper
mode exit or restart recovery.** It retires the mode lease and leaves the physical
speaker untouched. #273 remains open both for safe stale-queue release and for a
stronger provider/device signal that can preserve long-running mode ownership
across natural track changes without guessing. Volume is never changed as part of
mode-lease retirement.

**#275 learning provenance contract (2026-09-21).** Ordinary MusicMapper
auto-play uses the exact shared-audio lease id as its durable learning-session
identity. The `auto_play` row is a neutral session-start record, not positive
preference evidence. HomeHub emits one `owned_retained` positive event only after
60 seconds and only if the same queue/source + transport lease is still valid and
fresh Sonos evidence still matches the owned queue/source/track in PLAYING state.
Pause, stop, manual source replacement, or other takeover therefore earns no
passive positive. A Next/Previous skip captures the eligible session before manual
lease invalidation and may penalize only that exact originating
favorite/container; learner code never infers ownership from event adjacency.
The 60-second timer is intentionally process-local and is not reconstructed after
restart, so a deploy/crash during a session cannot synthesize a positive reward.
Historical playback rows retain NULL session provenance; no migration backfills
invented ownership. Explicit/manual play and explicit feedback remain separate,
strong evidence.

Manual REST, guest, and WebSocket actions perform lease invalidation and the
corresponding Sonos read/write transaction under the same shared authority lock,
so automation cannot reacquire ownership in the gap between human intent and the
device mutation. Ownership-sensitive synchronous SoCo writes also defer task
cancellation until their worker thread has actually settled; a timeout may still
report failure, but it cannot release the authority boundary while a stale write
continues in the background. TTS, mode-volume ramps, Game Day, and
assisted-cleanup remain separate #274 consumers until they adopt the same contract.

**IMPLEMENTED, DEPLOYED, AND PHYSICALLY ACCEPTED
(#279 Ambient adoption).** Ambient consumes the central #274 authority for
queue/source, transport, and volume. The original adoption baseline shipped at
`fa72619`; the production startup-settle correction described below shipped at
`eb96147` on 2026-09-18 and passed instrumented plus user-audible physical
acceptance. A new Ambient
start is allowed only from fresh neutral Sonos evidence: STOPPED/NO_MEDIA,
NORMAL play mode, empty queue, unmuted, and no unrelated loaded source. Arbitrary
PAUSED playback and stale source/play-mode residue (including the production
`fireplace.mp3` + SHUFFLE reproduction) are not treated as idle permission.
The exact preflight is re-read inside the same settled Sonos mutation before
`play_uri`. Sonos accepting that command is **not** proof that transport has
already reached PLAYING: production showed the target URI can appear with stale
STOPPED evidence, or the complete preflight can remain visible briefly, before
the accepted command later becomes audible. The initiating verification wait is
therefore bounded, but ambiguous startup never releases queue/source or transport
ownership. Ambient retains the lease and a tracked pending-start reconciler until
fresh evidence proves PLAYING, proves foreign/manual source takeover, proves a
terminal state after target progress was actually observed, or shutdown/manual
invalidation retires the claim. Cumulative TRANSITIONING/PLAYING progress is
carried across verifier samples into the reconciler; a later stale STOPPED sample
cannot erase that progress. Ownership-evidence reads also share one settled
in-flight SoCo read so a short caller timeout cannot accumulate abandoned sync
workers.

Successful playback persists the resulting source/transport/volume fingerprint
in the Ambient lease. Ambient-owned Sonos mutations also use a process-local
physical-mutation fence: the final evidence read, lifecycle/
shutdown guard, and synchronous Sonos write occur under that fence. Graceful
shutdown acquires the same fence before latching terminal shutdown state, so a
guarded Ambient mutation either completes before shutdown begins or observes the
latched shutdown state and performs no device write. Manual/external Sonos
controls do not use this Ambient fence and therefore remain able to take over.

While Ambient is active, source or transport mismatch retires the Ambient lease
and leaves the physical speaker untouched. A manual volume/mute change yields
only Ambient's volume dimension; source/transport may remain Ambient-owned, but
follow-me/config volume writes stop. Ambient volume ramps are stepwise guarded,
and lifecycle/DND/mode eligibility is re-checked immediately before each
autonomous source or volume mutation, so a newer manual or stronger policy
decision prevents later steps. Away, Sleeping, DND, and the existing
suppressed-mode policy remain stronger than Ambient ownership. Public Ambient
play/pause/resume/stop intents are serialized so overlapping controls cannot
leave persisted "playing" state without a matching lease/task. If Pause/Stop
arrives while startup is still settling, Ambient first uses an exact conditional
pause as the post-Play cleanup barrier and keeps ownership until that result is
reconciled. A newer Play or same-sound Resume that arrives while this cleanup is
already in flight is recorded as replay intent and is conditionally
replaced/replayed under the retained lease once fresh evidence is available;
temporary post-pause evidence timeout/staleness or a reconciler exception cannot
silently drop that newer intent. Unexpected reconciler failures re-arm the
pending monitor rather than stranding a live lease without an observer.

Ambient pause may retain a **process-local exact paused fingerprint** only after
HomeHub itself conditionally paused the still-owned Ambient source. Post-pause
proof must match the complete pre-pause queue/source/play-mode fingerprint with
only the expected `PLAYING -> PAUSED_PLAYBACK` transport transition allowed;
even a same-URI queue generation/source replacement destroys the resumable
claim. The paused claim also records exactly which ownership dimensions
survived: if a prior or in-flight manual volume/mute action surrendered Ambient
volume ownership, Resume re-acquires only source/transport and never writes or
later ramps volume. Resume may re-acquire only if every relevant source,
transport, volume, mute, queue, and play-mode field still matches; any
intervening change destroys the claim.
That paused claim is never reconstructed after backend restart. Graceful
shutdown uses a dedicated no-device-mutation abandonment path: it cancels local
Ambient work, retires the lease, persists Ambient as not playing, and does not
pause/replace/adjust Sonos. Startup likewise never infers ownership from the
retained physical source.

STOPPED/PAUSED is no longer an automatic loop/restart signal. Internet-radio and
long-form files remain the preferred continuous Ambient sources; a finite local
fallback is one-shot if it reaches STOPPED. This intentionally trades automatic
short-file looping for manual-takeover safety. Ambient also does not attempt to
clear a retained direct-media URI on release because Sonos exposes no proven
conditional/CAS source-clear primitive; stale physical residue is left visible
for later safe arbitration rather than guessed away.

A durable `music_assisted_playback_events` ledger claims each `client_event_id`
before device I/O, so retries and restarts cannot double-play the same request.
After the claim, live lifecycle/ownership and exact trust/capability are re-read
immediately before actuation; a new revoke or changed authority suppresses. After
ShareLink enqueue, the low-level executor fingerprints the exact appended queue
object and Sonos queue generation. Sonos exposes that newly appended item as the
current STOPPED track before Play; the post-enqueue authority guard therefore permits
a loaded track only when a dedicated internal media-URI read resolves to the same
exact Apple `song:<provider_id>` already authorized for this request. A different,
missing, or paused loaded item remains `sonos_busy`. After the final async
lifecycle/DND/TTS/ambient guard returns, the explicit HomeHub
request owns one bounded transport transaction and there is deliberately no further
`await`. The synchronous Sonos UPnP transaction has a shared 3-second network
budget. It first proves the expected queue/idle ownership, performs non-audible
queue-source/track selection, then re-proves prepared source/track, queue
generation/object identity, NORMAL mode, STOPPED transport, mute, and under #278 volume still exactly equal to the guard-observed mode target
immediately before `Play`. This catches
external Sonos actions that win during setup without exposing the backend to SoCo's
20-second default timeout. Sonos does not expose a conditional/CAS Play action, so
a truly simultaneous controller command after that final proof is serialized
against the already-authorized explicit HomeHub request rather than guessed around. The
execution handoff remains `MusicAssistedPlaybackService -> MusicMapper ->
SonosService`; Music Intelligence does not become a parallel Sonos writer. A
**DEPLOYED / PHYSICALLY ACCEPTED (#278, closed 2026-09-18):** the low-level executor does not treat the
UPnP `Play` response as physical success. After `Play`, it polls for at most six
seconds and requires the same queue generation/object, queue source and track
number, NORMAL play mode, unchanged guarded volume/mute, PLAYING transport, and
at least one second of reported playback-position advancement. Only then does a
successful explicit play commit the assisted `played` result and exactly one
canonical `sonos_playback_events` manual-play row in the same SQLite transaction
for the established taste/bandit evidence path. If one expected append exists but
startup cannot be verified, the request is `failed` with
`playback_start_unverified` and emits no learning row. A Play command may already
have been accepted in that case; #278 deliberately does **not** issue Stop or delete
the append afterward because Sonos exposes no conditional Stop/CAS primitive and a
concurrent manual takeover could otherwise be interrupted. General conditional
transport/queue cleanup belongs to #274. Request/source/result provenance stays in
the assisted ledger. Failed ShareLink playback never writes volume. If enqueue
succeeds but playback cannot be verified, the append is retained and reported rather
than automatically deleted: a concurrent Sonos-app queue edit makes positional
cleanup unsafe. Any ambiguity is left untouched and recorded rather than guessed.
If the process dies after device actuation but before that completion transaction,
the durable claim remains pending; the next retry terminalizes it as `indeterminate`
and never replays or fabricates learning evidence. No contextual auto-play, new-music
exploration, queue continuation, or session DJ behavior is enabled by this slice.

**DECIDED TARGET (#461, 2026-11-25):** the separate explicit owner-selected
listening session may lower a positive, unmuted Sonos volume to the current
time-period ceiling before starting a verified mix or supported favorite.
Night/late-night ceiling is 18, evening 25, day 30. Preserve lower positive
volume; never automatically raise zero, unmute, restore upward, or retry an
uncertain write. This supersedes the no-volume-write rule for selected
listening starts only, not the single-track assisted ledger above or any
autonomous playback. Require the existing shared audio writer authority
(including volume), unchanged source/queue/device evidence, current lifecycle
and owner intent, and exact readback before further playback writes.
Actual audible start and continuation remain separate physical acceptance gates.

### Desk, kitchen, Winding Down, and mornings

**DECIDED TARGET.** Late-night desk work remains a core success case; do not add
break reminders. Calibrate the two desk fixtures perceptually, not by identical
numeric output: the shaded left lamp is visually dimmer; the translucent right
lamp is brighter and glare-prone. Balance perceived output earlier, shift the
left lamp into the primary functional role through evening, and make the right
lamp a dimmer, warmer accent with a glare ceiling late at night. Lux/weather
boosts must not multiply the two fixtures identically. Calibration should
measure low/medium/high response and apparent color rather than assume equal
Hue brightness produces equal perceived output.

**DECIDED TARGET.** Kitchen behavior is task-oriented. Trial bounded inference
from living-room movement toward the kitchen, recent room/transit history,
darkness, return evidence, and manual corrections. Brighten functional kitchen
lights for a likely dark-room visit, preserve task minima regardless of the
living-room scene, and fade gently on return. Measure missed visits, false
activations, premature fades, and corrections; do not grow inference
indefinitely.

**RESEARCH NEEDED.** Kitchen inference reliability before purchasing hardware.
If the bounded trial is inadequate, use a motion/occupancy sensor fallback.

**DECIDED TARGET.** **Winding Down** and **Sleeping** are distinct. Winding Down
is a manually initiated Alexa/dashboard evening-intent overlay that preserves
the underlying activity while Anthony may still watch the projector, use the
desktop, listen, or move around. It gradually warms/dims the bedroom, reduces
stimulation, adjusts music, suppresses unrelated prompts, preserves warm path
lighting, arms projector shutdown, and makes the later Sleeping transition
smooth. Sleeping is the final overnight state.

**DECIDED TARGET.** Sleeping describes the house state. Background media,
an unexpected PC wake or an open application cannot end it. Wake rules
depend on how Sleep started.

**Manual Sleep · December 29, 2026.** When the owner selects Sleep, keep it
until an explicit wake action such as Auto. Keyboard or mouse input, a
process report and background automation cannot release it. Both cameras
must stop on Sleep entry without waiting for lighting or the next ordinary
settings refresh. Check both camera indicators separately after deployment.

**Automatically detected Sleep.** Sleeping -> Home uses source-qualified wake
authority. Explicit human wake intent (for example Sleeping -> Auto or an
intentional Good Morning action) establishes Home immediately. Fresh Apple
Watch / Apple Health evidence that strongly indicates wake may establish Home
immediately once its real-world freshness/reliability is validated. Fresh
trustworthy semantic activity may also establish Home immediately only when its
evidence implies contemporaneous human interaction. For Desktop
Working/Gaming/Watching, that proof is device-qualified intentional Raw Input
from the wired desk devices (Keychron K10 `05AC:024F` key-down, or wired gaming
mouse `258A:0036` button/scroll action) after Sleeping began. Mouse movement,
Windows' aggregate last-input clock, and the
Logitech Unifying wireless receiver (`046D:C52B`) are weak context only and
cannot wake Sleeping. Passive Latitude playback, PC/device wake, network/device
heartbeats, stale semantics, and similar residue abstain. The resulting awake
baseline is Home + General unless a stronger fresh activity has already earned
authority.

**DECIDED TARGET - 2026-09-05.** Manual Sleeping remains the normal/primary
entry path. Apple Watch / Apple Health is the intended overnight physiological
sleep/wake evidence lane and begins in observation/confirmation mode. After
several representative nights establish real delivery latency, false-positive
behavior, brief-wake behavior, and sleep/wake freshness, sustained Watch sleep
evidence plus compatible inactive/bedtime context may graduate to automatic
Sleeping as a fallback for nights when Anthony falls asleep without manually
selecting Sleeping. Strong current human interaction vetoes a pending automatic
sleep transition; passive media does not. Higher-consequence actions such as PC
or projector shutdown require separate validated policy rather than inheriting
sleep-stage authority automatically. Cameras remain off during established
Sleeping for privacy.

The first projector behavior is a visible default timer (for example, 60
minutes) when Winding Down starts, adjustable/cancelable through Alexa or the
dashboard. Sleeping may shut down the projector immediately only through the
safest supported sequence. Later, sustained multi-signal sleep evidence may
trigger a subtle warning and projector shutdown that cancels on movement,
response, or activity.

**RESEARCH NEEDED.** Projector safe shutdown and smart-outlet integration. Do
not cut outlet power until the projector’s normal shutdown and cooling needs
are known.

**DECIDED TARGET.** Morning detection is staged: movement after a real Sleeping
session brings only gentle path light; continued activity, phone/desktop use,
or “Good morning” confirms waking; confirmed wake gradually brightens the
apartment and enables kitchen task lighting; a brief overnight wake remains
dim and returns to Sleeping. After confirmation, one suggestion chime may make
a concise brief available with weather, schedule/calendar, current commute
versus normal, and a useful leave-time adjustment—one useful sentence, not a
long report.

**DECIDED TARGET.** Explicitly leaving Sleeping for Auto is itself a strong
wake signal. Home Hub must immediately transition the house to `Home` and
restore the `General` awake baseline rather than leaving the apartment dark
while activity classification settles. A fresh trustworthy interactive
activity may replace `General` immediately; otherwise stronger activity takes
over through its normal evidence/dwell rules. The confirmed-awake authority
must survive ordinary backend restarts until an authoritative Sleeping or Away
transition clears it.

**DECIDED TARGET - 2026-09-05.** House=`Home` after a wake and a confirmed
Morning are separate decisions. A brief 03:00 wake may legitimately become Home
with subdued time-appropriate General/Working/Watching behavior and later return
to Sleeping; it must not automatically launch the full Morning experience.
Issue #139 owns sustained/confirmed Morning behavior after wake.

**DECIDED PHASE-1 ARCHITECTURE - 2026-09-05.** Apple Watch sleep evidence is
bridged from the iPhone HealthKit store by a small read-only native iOS client.
The client reads only `sleepAnalysis`, uses HealthKit observer/background
delivery plus an anchored query for changed/deleted samples, and POSTs evidence
(not house-state commands) to `/api/sleep/evidence`. HomeHub stores bounded
stage/timing/source-revision provenance in a 30-day shadow-calibration table;
raw review remains localhost-only. Calibration remains source-qualified so Apple
Sleep and third-party HealthKit writers such as AutoSleep can be compared rather
than pre-whitelisted. iOS Shortcuts `Find Health Samples` is useful
for bootstrap/backfill experiments but is not the delivery-latency authority,
because Sleep automations are schedule/alarm lifecycle triggers rather than a
per-HealthKit-sample observer. Full contract: `docs/APPLE_HEALTH_SLEEP.md`.

**CALIBRATION STILL REQUIRED.** Observe several representative nights before
granting Apple Health automatic Sleeping or wake authority. Measure native
observer latency, sample freshness/gaps, false sleep while interactive, brief
overnight wake/return behavior, and agreement with manual Sleeping/explicit
wake. Higher-consequence shutdown actions remain separately gated.

### Social, guests, and privacy

**SHIPPED/CURRENT.** Social is manually startable; guest pages can select
safelisted light scenes, choose mapped Sonos vibes, adjust brightness/effects,
hand control back, and view Wi-Fi/Home Bar/plant information.

**Hosting (#140, #141).** An accepted owner Social request opens or reuses
the party. A guest lighting or music change never opens ordering. Social
uses normal lighting and music rules. The host can explicitly play a Sonos
favorite and ends ordering separately in Home Bar. Start a curated menu
before Social to limit the choices. Household offers a Wi-Fi code followed
by one fresh guest invitation per phone. Only the invited gateway session
can place an order and read its own ticket. A gateway restart requires
fresh invitations. Live phone and device acceptance stays separate from CI.

Current guest
lighting is direct last-write-wins and there is no generic event record, guest
music request queue, lighting queue, Showcase Mode, or hybrid Social detector.

**DECIDED TARGET.** Social stays manually startable and may auto-apply only on
strong hybrid evidence: sustained two-or-more faces on the Latitude, or
alternating multi-speaker conversation supported by presence/movement. One
visible person plus continuous speech, phone calls, gaming voice chat, or
Anthony’s speech alone is insufficient. Known desktop voice-chat/microphone
contexts veto audio-only inference; ambiguous cases use the suggestion chime.

During Social, disable personal Mood Context inference/calibration and private
prompts; use welcoming expressive lights and familiar music; protect kitchen
and path lighting; reduce individual-habit automation; avoid automatic
projector/bedtime behavior; and transition back gradually after guests leave.
Strong Social evidence may eventually auto-change both lights and music.

**RESEARCH NEEDED.** Multi-speaker Social detection that distinguishes guests
from calls and gaming chat. Existing issue
[#35](https://github.com/agatte/home-hub/issues/35) covers multi-face detection
and an audio fallback but needs reconciliation with the hybrid policy above.

### Events, Tonight at Anthony’s, and Home Bar

**DECIDED TARGET.** Special events are dominant overlays on Social, not a new
fundamental mode per holiday. Templates for Christmas, Thanksgiving,
birthdays, casual hangouts, game nights, and similar occasions generate a
complete editable draft: title, time, guest count, lighting, music, guest-page
content, food/drinks, and reminders. One shared event record coordinates Home
Hub, Home Bar, Alexa reminders, guest pages, lighting, and music.

Create events by dashboard or natural Alexa request; Alexa asks only essential
follow-ups (normally guest count), while the dashboard is the full editor and
Alexa can create, confirm, remind, and operate. Plan quietly when more than a
week away; confirm the atmosphere/food/drink shortlist at 3–7 days; consolidate
shopping and ingredient gaps at 1–2 days; compress the flow inside 24 hours;
and issue concrete preparation reminders a few hours before. Prepare
automatically before start, but require start confirmation unless multiple
guests are confidently detected near the scheduled time. Pause, end, or revert
must remain one action away.

**DECIDED TARGET.** The per-event guest page becomes **Tonight at Anthony’s**:
event identity and visual design, now-playing artwork, upcoming requests and
song search, controlled lighting, food/drink/house notes, and Wi-Fi. Music
requests normally auto-join with duplicate handling, requester attribution,
unlimited guest adds, and host remove/reorder/lock; familiar/event music fills
gaps.

Lighting requests are queued instead of direct last-write-wins. Use visible
short leases, coalesce duplicates, limit each guest’s immediate pending light
choices, preserve task minima, and give the host skip/reorder/lock/baseline
controls. **Showcase Mode** is an explicit “show me the lights” session with
fair rapid rotation, 10–20 second holds, temporary dramatic effects, and
automatic baseline restoration.

Home Bar recommendations fit the event, use inventory when possible, share
ingredients across drinks, expose missing supplies, include nonalcoholic
options when appropriate, and feed the event shopping/reminder plan.

**DECIDED TARGET (#232, 2026-09-04).** `Mercury_Guest` remains Google
Guest Wi-Fi's isolated `192.168.87.0/24` visitor subnet; do not share the
Latitude/HomeHub device into it. Guest phones keep ordinary internet and the
router's Pi-hole filtering, while HomeHub access crosses only a dedicated
HTTPS guest gateway. That gateway binds loopback, uses one-use short-lived
invites plus revocable HttpOnly/Secure sessions, and forwards only visitor UI
assets and explicit `/api/guest/*` capabilities. Generic HomeHub APIs,
settings, sensing/camera, diagnostics, host controls, and ordinary WebSocket
state remain outside the guest boundary. Travel Mode suppresses the gateway.

**RESEARCH NEEDED.** Arbitrary Apple Music-to-Sonos guest requests and richer
Home Bar APIs for event-aware drink planning.

### Deferred directions

**DEFERRED.** Broad device expansion, local-voice replacement of Alexa,
generic multi-user behavior, and speculative wellness analytics remain outside
the near-term vertical slices unless separately promoted through this spec.

## Vision

Home Hub is an always-on personal command center built for one apartment and
one person. It coordinates the apartment around Context → Intent → Response so
ordinary life feels attentive rather than static. It earns autonomy per action
and context; it does not pursue undifferentiated “full autopilot.”

The dashboard isn't a boring control panel. It's a living interface with bold, mode-aware themed backgrounds — a retro pixel art landscape during gaming, a scrolling pixel city during working, flowing aurora borealis for relax, a 3D moon scene over a city silhouette while sleeping. It shows everything at a glance: current mode, light colors, now playing, weather, upcoming routines. It's also a hub for other personal projects (plant tracking app, future bar app) with animated widget cards that link out to each one.

Lights and music remain the sensory foundation. Presence, weather, Mood
Context, Alexa, guests, events, and learning exist to make those responses more
appropriate—not to maximize automation for its own sake.

## Goals

- **Lights and music first** — These are the foundation. Everything else builds on getting light control and mode-aware music playback working flawlessly
- **Always-on command center** — Runs 24/7 on a dedicated foldable laptop (1080p landscape), always displaying the dashboard. Also works cleanly on mobile
- **Earned automation** — Automate reversible actions when evidence and
  outcomes justify it; suggest first for intrusive or uncertain actions and
  demote policies that produce corrections
- **Observable trust** — Record source freshness, room authority, reasons,
  feedback, graduation state, and reversals so autonomy can be audited
- **Bold, living UI** — Animated backgrounds that change with mode and time of day. Not a generic dashboard — a visual experience that reflects what's happening in the apartment
- **Voice control** — the authenticated custom Alexa Skill and iOS Shortcuts provide hands-free mode switching, music control, arrival geofences, and natural-language vibe requests
- **Game day magic** — Colts games become a synchronized experience: lights, sound, TTS celebrations, and a premium live stadium/field scoreboard presentation
- **Hub for everything** — Widget cards for plant app, future bar app, and other projects. The dashboard is the home screen for your digital life
- **Personal, not generic** — Every rule, mode, animation, and routine is tuned for one person's actual apartment and habits

## Current State

> **SHIPPED/CURRENT evidence boundary (reviewed August 14, 2026):** This section
> inventories capabilities found in committed code and incorporates dated
> deployment notes already present in repository documentation. It does not
> assert that a capability is currently running, configured, healthy, or
> effective in production. The next roadmap step is a read-only
> production/autonomy evidence audit.

### Lighting

- HomeHub uses [verified local Hue HTTPS](HUE_HTTPS.md) for basic v1 light control, CLIP v2 scenes, effects, native gradients and EventStream. The six assigned lights use 0.5 s polling or 5 s while the stream is healthy. Pairing another light in Hue makes it discoverable without granting any writer access.
- **Bedroom Gradient** is an optional side-wall accent. The authenticated owner selects an eligible light from the current inventory without entering an ID. Its binding verifies the bridge, device, Zigbee endpoint, light resource and reported gradient capability. The lamp has its own manual hold, power, brightness and color controls. Watching and Sleeping request Off. ScreenSync, guest scenes, generic effects, linked desk changes, grouped On, raw light commands and learning keep their existing targets. See [linking, use and recovery](HUE_HTTPS.md#bedroom-gradient).
- **Installed fixture inventory:** L1 living-room shaded lamp; L2/L5 bedroom desk lamps; L3/L4 paired kitchen pendants; and L6 / **Plant Wash**, a Hue Play Light Bar with stable Hue/v1 ID `6`. Plant Wash is horizontal on the back edge of the rear/taller living-room plant stand, aimed upward with a slight left bias toward the couch/plant mass. Partial housing visibility is accepted because the stand frame is thin and open; couch, kitchen/island, and entry glare tests passed. Real-room calibration disproved the original 10–20% assumption: teal/blue-violet at approximately 70–75% is the successful architectural reference, saturated deep blue is too dominant for ordinary scenes, and amber/burgundy is accepted after dark. L1 remains the warm anchor in colorful scenes.
- **Color temperature (CT/mirek) support** — first-class parameter alongside HSB for precise Kelvin control (2000K–6500K)
- Time-based automation: wake, daytime, evening, night periods with separate weekday/weekend schedules
- Activity-driven modes: gaming, working, watching, relax, cooking, social — each with per-light state definitions
- **Gaming Director target** — Gaming remains one Activity; the active game is subordinate context. `GAMING_EXPERIENCE_SPEC.md` owns the detailed target: daytime prioritizes useful neutral light, weekend/evening/night progressively permit more game-specific expression, profiles are stable by default, and trustworthy game events may add only bounded reactions. Implementation is tracked by #105/#203/#204/#205.
- **Colorspace exclusivity** — CT and HSB are never mixed in the command sent to the bridge. `hue_service.set_light` emits `sat=0` before `ct` (bridge is JSON-order-sensitive) and drops any stray `hue`/`sat` in the payload when `ct` is present. Prevents residual HSB on the bridge (or a learner overlay) from tinting "white" CT commands — the fix for the "greenish bedroom" bug.
- **Kitchen pair rule** — L3 (kitchen front) and L4 (kitchen back) always match `bri` + `hue/sat` + on/off in **functional** modes (working, gaming, watching, cooking) and in the 6 **guest party scenes** (`house_party`, `neon_tokyo`, `arcade`, `miami_vice`, `northern_lights`, `sunset_strip`) — identical pendants over a shared island shouldn't read as two different colors. **Relax** and custom non-party aesthetic scenes may diverge for intentional depth.
- **Post-sunset warmth cutoff** — no CT-mode light drops below `ct=333` (~3000K) in evening/night across any mode. Watching loses true D65 bias-light color accuracy after sunset in favor of room-wide evening consistency; gaming HSB tightens brightness caps progressively.
- **Science-based per-mode lighting** — each mode uses distinct per-light variation: working uses CT-mode clean whites with strong task/ambient hierarchy; Gaming uses a neutral functional daytime base and time-aware game-specific HSB/CT accents under `GAMING_EXPERIENCE_SPEC.md`; Relax uses warm amber/biophilic gradients; Watching is projector-friendly and warm after sunset; Cooking uses neutral 3500K kitchen peak for accurate food color.
- **Mode-specific transition speeds** — gaming snaps (0.5s), relax fades gently (4s), watching cinematic (3s), cooking quick (1s), sleeping gradual (5s) via MODE_TRANSITION_TIME
- **Scene drift** — subtle random perturbation (±15 bri, ±1500 hue) every 30min during long sessions with 10s imperceptible transitions. **Relax-only**: drift is aesthetic variation and would make paired lights in functional modes look randomly unequal, so it's gated to relax.
- **Effect reconciliation** — `_reconcile_effect` helper applies state FIRST, then stops/starts v2 effects with a 0.5s bridge-processing guard. Order matters: stopping an effect before the new brightness target is on the bridge produces a brightness pop to 100% (the old mode-switch "flash" bug).
- **Polling in-flight window** — `hue_service` tracks per-light deadlines; the polling loop skips broadcasting `light_update` for a light that was just written until its transition + 0.5s buffer elapses. Prevents the UI from bouncing back to stale mid-transition reads. A 3s max-age clamp inside the poll loop force-clears any deadline that ends up further in the future than that — covers the "bridge ack'd the write but the bulb is unreachable so it never transitioned" case, which otherwise would mute polling on that light until the natural deadline expired. The same inflight check is honored by the v2 EventStream dispatcher so a stream echo from the user's own slider drag doesn't snap the UI back mid-drag.
- **v2 EventStream push** — `HueV2Service.event_stream_loop` subscribes to `/eventstream/clip/v2` through its own verified HTTPS pool. An authenticated 200 event stream moves polling to the slower cadence. Light power and level updates use the existing `light_update` path. Color and color temperature use polling. The 90 s handshake and silence limits restore normal polling on a stalled connection. Bedroom Gradient uses the separate owner-only readback path.
- **Mode scene overrides** — eligible modes can recall a mapped Hue scene or curated preset for the period. Social uses its own room palette before scene lookup. A saved Social mapping does not change those lamps.
- **20 curated scenes** across 7 categories (functional, cozy, moody, vibrant, nature, entertainment, social) using color harmony theory. Existing L1–L5 values remain unchanged; L6 has an explicit conservative off target until individual presets receive real-room calibration. This explicit target also keeps effect release resolvable after a clean restart.
- **Custom scene CRUD** — user-created scenes persisted to SQLite with category and optional paired effect
- **Effect auto-activation** — Relax and Watching are static across day/evening/night/late-night: neither mode autonomously starts a Hue dynamic effect, including weather-driven effects. Dynamic effects remain explicitly callable by the user. Other automatic weather effects retain reviewed L1–L5 scope. L6 never joins merely because Hue v2 discovers another mapped light. Candle remains retired from auto-map (2026-05-09). Gaming no longer auto-runs effects (they compete with screen sync and read as "RGB gamer strip").
- Native Hue scenes and dynamic effects (candlelight, fireplace, sparkle, prism, glisten, opal) with 5-min cache on bridge scene fetches
- Social mode — "Velvet Speakeasy" single static palette (dusty rose statement on L1 + cognac amber L2 + matched burnt-orange kitchen pendants). Sub-styles removed in favor of a grown-up cocktail-lounge aesthetic tuned for small hangouts.
- Relax mode — "Moss & Candlelight" biophilic palette: warm ember on living-room lamps (L1/L2), muted moss/sage kitchen pendants (L3/L4), and a calibrated palette-specific architectural wash on L6. The living-room atmosphere curator owns L1/L3/L4/L6 while preserving manual per-light ownership. **Relax is static by policy:** no autonomous Hue dynamic effect runs in any time period or because of weather; explicit user-requested effects remain available. Late-night variants use the accepted amber/burgundy Plant Wash direction.
- **Automatic kitchen color.** The Relax palette above describes the authored scene. Ordinary automatic Relax, including drift, and automatic Rust keep L3 and L4 warm white (`ct=400`) at the computed level when on. A failed scene recall uses that same fallback. An active mapped scene or Do Not Disturb stops drift. Explicit mode requests, successful scenes and individually held lights retain their own colors. Effects keep their colors while they own a lamp. During the legacy dim-warm wake step, a thunderstorm may lower brightness while preserving the kitchen hue. The optional Latitude video path can still send screen colors.
- **Watching refresh.** For each bedroom lamp, preserve the last accepted desktop video color and level through a routine refresh in the same session, room and time period. Respect pauses and the current projector limits when handing a lamp back. A rejected target cannot seed the next frame. A location change can still change the limit.
- **Screen sync for Gaming and Watching** — Desktop capture targets bedroom L2/L5. Generic Gaming deliberately ignores sampled RGB and holds its canonical period-specific state on those fixtures; Rust is the game-specific exception, holding a fixed ember color while screen luminance drives bounded brightness and the Rust event service may apply bounded damage/under-fire treatment. League champion ownership can temporarily exclude owned lights from generic ScreenSync. Watching retains dynamic RGB translation with period/zone-specific caps and bedroom-lux/weather envelope logic. L6 remains excluded from ScreenSync unless a later audited design explicitly changes its architectural role.
- **Gaming/day functional surround:** after palette/profile resolution and the ordinary mode/weather brightness composition, a brightness-only overlay protects L1 and paired L3/L4 during dark daytime conditions. At the default `1.0x` Gaming brightness, clouds floor them at `155/50`, rain at `170/70`, and thunderstorms at `180/75`; credible dark Latitude lux may lift them further within nominal `190/85` lift caps. The floors and lift caps scale with the configured Gaming brightness multiplier, preserving that user control. The overlay is strictly lift-only: it never reduces a brighter upstream state, and bright or contradictory lux never cancels a weather floor. It never changes hue/saturation or L2/L5, and does not run in evening/night/late-night.
- Manual override with a 4-hour auto-timeout. Autonomous overrides expire on
  schedule. Explicit user choices expire only when a fresh non-idle semantic
  mode is available to replace them; stale/absent desktop evidence must not
  expose old idle state. Sleeping remains persistent until manually cleared.
- Legacy functional daytime `idle` currently uses CT-only neutral white
  (`ct=250`), not an HSB tint. Under the decided product model above, `idle`
  remains detector/internal terminology rather than the target user-facing
  house/activity state.
- Transit lighting is presence-edge-triggered: one activation per confirmed
  presence session, latched after activation/timeout until fresh strong
  presence re-arms it.
- Configurable per-mode brightness multipliers

### Audio & Music

- Sonos Era 100 control: play/pause, volume, next/prev, favorites
- Mode-to-playlist mapping — each activity mode can auto-play a Sonos favorite
- Smart auto-play: plays mapped favorite when Sonos is idle on mode change, suggests via toast if busy
- **Music → Find music** (#254, #274, #461). From a direct signed-in owner session, submit a song, artist or album to search the US Apple Music catalog. Select an artist or album to see songs. **Playlists** searches saved Sonos playlists and supported favorites by name. Leave it blank to browse up to 100. Household also links here. No import or new favorite is required.
- Apple receives the submitted catalog terms and exact lookups for song lists and playback checks. HomeHub keeps up to 32 sets of choices in server memory for two minutes each. Typing and switching tabs send nothing. There is no search history, artwork or preview download in this flow. Private Apple library search and Apple catalog playlist search are outside this feature. XML import remains available for an optional taste profile.
- Only explicit **Play now** and **Add to queue** actions can change Sonos from a search result. They share one use per selection and a combined 20 requests per hour per client. The owner-only Add endpoint accepts a single song, Sonos playlist or favorite and submits one addition. It never sends Stop, Play, seek, volume or mode commands. An uncertain response consumes the selection. Check the queue before another attempt. Pick a song, the first two to five displayed songs for an artist, or a complete verified album of at most 16 tracks. Longer or partial albums allow individual song selection. Recheck the exact selection and current speaker, source, queue and owner before acting. Apple playback also requires the existing household verification.
- Direct manual verification supports up to 2,048 tracks, subject to the speaker response, size and time limits. Automatic refill retains its 512-track ceiling. Refuse a known overflow before a write. An opaque favorite may expand beyond the limit after Sonos accepts it. Report that separately and stop without retrying.
- Play now can reuse an exact Apple song or a contiguous match for the complete saved Sonos playlist. For a cloud favorite, Search and Household can replay the last verified queued copy only while the speaker, queue revision, row digest and exact live container still match the in-memory record. A replay can differ from the provider's latest contents. Restarting HomeHub loses that record. Without proof of a queued copy, Play now may add music. Never infer a match from titles or remove earlier entries.
- Direct Play requires positive volume and an unmuted speaker. An individual catalog song keeps the existing Sonos shuffle and repeat settings and verifies the selected track and mode through startup. For a shuffled single song, verify the exact song, prior rows in order and retained source. If the previous rows fail to align, reread the same queue version once. A different position requires two identical snapshots and a unique new match. Only the reported slot can tolerate settling metadata with unchanged resources. Never repeat the add. This grants no continuation. Subsequent playback follows Sonos settings. Ordered album and artist groups (even a single-row group) still require Normal mode. Manual Sonos playlists and favorites in Search, Household and listening choices preserve shuffle and repeat. A shuffled insertion must match one contiguous block with all prior entries in order, the retained cursor accounted for and the saved playlist resources verified when enumerable. If the reported position fails alignment, read the same revision once more without repeating the add. A corrected position requires two identical reads and exactly one gap of the reported length in prior resource order, with every prior row preserved apart from native renumbering. Reject ambiguous gaps. For cloud favorites, this verifies the insertion from the exact live container and its receipt, not the contents against an independent track list. Settling metadata is allowed only at the reported position with unchanged resources. For Play now, start at the first verified track of the selection. Sonos may play earlier queue entries next. No continuation under shuffle or repeat. It may stop a playing queue, append, reduce volume to the existing ceiling and switch to the selection. It never clears the queue, raises volume, starts a continuation or retries an uncertain command. A failure can leave the prior source stopped or songs queued. Check Sonos before trying again if the outcome is uncertain, including error 800. Success requires advancing playback.
- Music and Household compare saved Sonos results locally. A matching title suggests a possible alternative only. An error 800 during an addition can flag the saved entry for two minutes in the same owner session. Verified playback clears the hint. No added provider lookups, retries, edits, remapping or automatic playback. Results can be cached. Check the queue after an uncertain write and compare against fresh Sonos search before saving another version.
- The six signed-in owner mood buttons share 12 previews per minute. Free-form previews keep the six-per-hour limit. Familiar suggestions still require eligible evidence. The music buttons skip obvious soundscape favorites and rank matching titles and aliases first for moods, ahead of neutral titles and then conflicting titles. This is a title hint, not audio analysis. **Something new** uses discovery only and explains missing sources or results. A preview sends no playback command.
- Music discovery via Last.fm similar artists + iTunes Search metadata; promotional preview playback is retired
- Recommendation feedback system (like/dismiss with scoring)
- TTS via edge-tts with duck-and-resume (pauses music, plays speech, resumes)

### Automation

- PC activity detection (psutil process monitoring for games/media; gaming uses static known binaries plus cached Steam library manifest executable discovery)
- **DECIDED TARGET - 2026-09-09.** Desktop Gaming process authority requires a verified game in the foreground. A merely-running background game is context only.
- **PROVISIONAL CONTINUITY - 2026-12-01.** Established Gaming or Watching holds for 180 seconds after its last independently qualifying foreground intent (300 seconds for Watching at night). Foreground return renews that mode; unrelated input, background processes, pause grace and synthesized sticky evidence do not. Continuous departure is bounded even when competing candidates alternate. On expiry, release to internal idle if no specific replacement has earned its own dwell; retain only the independently observed candidate dwell for a subsequent neutral-to-specific acquisition. Unsupported observation gaps do not count as dwell. Safety idle/sleep evidence remains independent, and uncommitted foreground Watching retains its 10-second entry dwell. Held Gaming retains its committed game identity across neutral foreground changes. Active neutral desktop input with valid, fresh detection and receipt timestamps vetoes the ambient Relax soft default without supplying room or wake authority.
- **Desk gameplay (#715).** Ten seconds of sustained, verified foreground gameplay can take over from Watching (including its night hold), Working or internal idle. The Gaming departure window remains unchanged. The opt-in Windows Desk Monitor compares recent screen colors and actual Hue reports during play without changing authority.
  - Before sharing your display, open `scripts/Desk Monitor.vbs` on Windows. The existing desktop virtual environment needs Tk and Windows must trust the direct HomeHub HTTPS certificate. Sign in using the existing owner password. Only this process keeps the session cookie and it requests sign-out on normal exit. No password is saved.
  - Use borderless play on the primary display. Share the display with Skydive if desired. A game-only capture can omit the panel. Open the launcher again to close it or let it expire after 15 minutes.
  - Foreground, pending and committed reflect the last activity report (on mode change or every 15 seconds). A brief pending state can fall between reports. Screen shows the faster frame signal. Compare Screen and Hue readback left to right (physical top to bottom). Hue shows Bridge reports, including power and brightness, sampled about every two seconds. A blank strip can mean white light or missing data. Check the age, status and reason. Transitions can trail the screen. HomeHub substitutes neighboring pixels under the panel before color analysis. No separate video capture or recording is needed.
- **Desk atmosphere (#715).** Roll out the server before the Windows producer. The optional `desk_frame.edges` pair carries trimmed left and right RGB triples. `highlight` identifies a local accent confirmed across consecutive foreground samples. When a large foreground game or video is eligible, Windows can check for a matching highlight locally about half a second before the normal color sample. This extra observation sends no request, saves no image and adds no history fields. The regular sample still determines the outgoing colors and must independently pass the foreground checks. Legacy frames keep the prior palette and lamp behavior.
  - In automatic desktop Gaming and Watching, only a qualified Desk with an activated linked gradient can tint the shade and glass from the scene edges. Respect individual holds, authored game profiles, projection, schedules and existing comfort limits. Keep the shade useful and the glass subordinate. The tint itself has no power command. An unobtrusive or neutral scene returns to the normal white targets.
  - The most visible upper stops can follow a sustained patch of bright, distinctive color. Active highlight levels at normal mode scale for evening, night and late night are about 42/24/17% in Gaming and 32/21/15% in Watching. Day retains the existing envelope. A visual cue does not identify a game event or start a native effect. No audio input or speaker activity is added.
- **Glass brightness (#715).** After a confirmed Desk location, ordinary Gaming and Working retain the period's Desk ceiling on the glass lamp when location becomes unknown, even after the 30-second grace period or source loss. A positive location elsewhere supersedes it. This in-memory limit can only reduce brightness. It does not extend attendance, screen access, or any permission to turn on a lamp. Manual lamp control retains priority.
- **Valheim fire trial (#715).** Deploy the backend before updating Windows. Two matching foreground fire samples let the agent send an optional Gaming fire flag `valheim_fire`. An established flame can survive up to two consecutive weak core samples with matching body and rim color. A missing flame body ends the cue. If a separate item wins one accent sample, matching strong flame bodies and cores in the preview, regular sample and established hold can preserve Fire without extending its deadline. After a successful foreground Valheim Gaming report, the next capture waits until both 2.5 seconds from capture and 2 seconds from the response have elapsed. There are no catch-up requests. During ordinary Gaming, an admitted frame can request native Fire only on the enrolled, already lit gradient with explicit start and stop support. Nominal gradient brightness follows Day, Evening, Night and Late Night at 100%, 95%, 90% and 85%. When a Fire start goes unconfirmed, a later qualified frame can verify the same pending request at its exact brightness on the same fixture. This avoids restarting a running effect. A stored cleanup marker alone cannot grant control. Unsupported lamps retain the 0.8 second orange fade with the bottom scene color. During Day, a qualified fire frame caps the shade at 208/254 (about 82%) even on neutral edges, preserves lower levels and leaves the glass unchanged. Evening, Night and Late Night cap tinted shade/glass at approximately 67/16%, 44/10% and 31/8% respectively, subject to existing comfort floors and dimming. The first admitted ordinary picture resumes the current palette after verified effect release. Expiry can only stop a marked effect and use the existing guarded handback. If disconnected, check again after 10, 30 and 60 seconds. On restart, the enabled automation loop schedules a delayed check for the same enrollment. If recovery fails, release remains pending until another authorized command. Manual Off takes priority. Frames never send power. Desk diagnostics expose only confirmed fire or no_effect status for that fixture and suppress stale gradient points during Fire.
- **Desk history (#715, #14).** The server can collect a reading every five seconds without an open dashboard or Windows overlay. Recording starts only when `HOME_HUB_DESK_HISTORY_ENABLED=true`. A separate local SQLite store provides the last seven days. Missing samples remain gaps. In Journal → Time Machine, expand Desk lighting to inspect the latest sample within 12 seconds at or before the cursor on that day.
  - Use the timestamp and separate freshness signals. An accepted color request may be unchanged. Hue reports the bridge state and does not measure visible illumination. Screen swatches are top to bottom. Bedroom Gradient reports its physical top last. Foreground labels distinguish Valheim, League of Legends and Rust when a recent desktop report identifies the game. The diagnostic store excludes raw titles, executable names, images, audio and credentials.
  - A separate optional Windows reader can query only live desk state and bounded history via direct HTTPS. Its Windows user profile protects a dedicated credential. Provision the public certificate fingerprint independently, then configure only the matching verifier on the server. Keep both out of version control. Disable reader access by clearing `HOME_HUB_DESK_READ_SHA256` and restarting through the approved service workflow. Turn off the recording flag to stop collection. Existing history is not erased by disabling access.
- Ambient/audio monitoring from the Blue Yeti, including YAMNet shadow
  classifications. The former audio-triggered Social gate was abandoned on
  May 9, 2026; Social is manually startable in current code.
- **DECIDED TARGET - 2026-09-09.** When YAMNet is configured, authoritative HomeHub Gaming may suspend only YAMNet inference/model state; the supervisor, microphone/RMS lane, ScreenSync, camera, display, peripherals, sleep watcher, and activity detector stay alive. Desired classifier state follows backend authoritative/manual mode, never an unaccepted local process candidate, and desktop agent health exposes desired/actual classifier state plus transition reason.
- Camera-based physical presence is source-qualified. Latitude real-person authority is YOLO26n-pose/OpenVINO-gated; MediaPipe may add supporting Couch localization only after YOLO confirms a person. The desktop pc_agent independently provides calibrated Desk/Bed/abstain observations to `PresenceFusion`.
- **DECIDED TARGET - 2026-09-05.** `AwayManager` is the sole Away/Home occupancy lifecycle owner. Strong fresh physical person evidence from either trusted camera establishes/retains Home through `AwayManager` regardless of whether the person is Anthony or a guest; `Away` means the apartment is unoccupied, not merely that Anthony's phone left. A valid ARRIVE establishes Home immediately even before camera confirmation. A LEAVE is strong departure evidence, but only fresh physical person evidence generated after that departure event may contradict/reverse it; stale pre-LEAVE camera evidence does not. Weak software/device activity (process modes, Latitude playback, PC wake, Sonos, screen/network heartbeats) has no occupancy authority, and camera/device absence alone never establishes Away. Every accepted Away/Home transition must update persisted occupancy and AutomationEngine suppression together so runtime and restart state cannot diverge. Arrival/welcome effects remain downstream of that lifecycle decision.
- **DECIDED TARGET - 2026-09-06.** Soft external-off reacquisition is a bounded Home lifecycle transaction, not generic permission for sensors to fight intentional darkness. While already Home, an explicit Auto request may release only a soft `_external_off_detected` latch when fresh trusted physical presence exists; a genuine apartment-level physical absence -> strong-presence edge may do the same only when the explicit negative observation is still inside the strong-presence freshness window. Camera startup/silence, stale or ambiguous readings, continuous presence, repeated heartbeats, and duplicate/jitter ARRIVE events while already Home do not count as reacquisition. Hard Away/RETURNING_HOME holds, Sleeping, DND, and active manual authority remain blockers. An accepted release immediately reapplies the current automatic authority with a forced resend so detector `idle` renders the Home + General/time-appropriate baseline rather than leaving the bridge dark; stronger fresh semantic activity remains eligible to refine that baseline normally.
- Mode priority system: pregameday (6) = gameday (6) > gaming (5) > social (4) > watching (3) = cooking (3) > working (2) > idle (1) > sleeping (0)
- Morning routine: weather (NWS API) + commute (Google Maps) TTS at configurable time
- Evening wind-down: dims lights, activates candlelight, lowers volume, TTS announcement
- All routine config persisted to SQLite, hot-reloadable
- Do Not Disturb (`POST/DELETE /api/automation/dnd`, default 2h) locks autonomous changes for a finite window. `AutomationEngine.is_dnd_active()` gates `report_activity`, `set_manual_override`/`clear_override` (autonomous sources only — user-source `api:<ip>` still passes), late-night rescue, zone+posture rule, behavioral predictor toast, music auto-play / weather suggestion, and morning + sunrise + winddown routines. Persisted to `app_settings["dnd_state"]`, restored on boot, auto-cleared in `run_loop` once expiry passes
- Apartment Logbook (`backend/services/journal_service.py`, scheduled at 02:00 daily) reads activity / light / sonos / scene events for the previous local calendar day and writes Markdown to `data/journal/YYYY-MM-DD.md`. Surfaced at `/journal` (date rail + markdown render); intentionally excluded from `FloatingNav`. Pure read; no actuation. Endpoints: `GET /api/journal/entries`, `GET /api/journal/{date}`, `POST /api/journal/generate/{date}`

### ML Operational Status

The ML layer has landed in code (`backend/services/ml/`, ~2,092 LOC across 8 services), but components sit in three distinct states. Spec entries elsewhere use these labels consistently.

**Active in the committed architecture** (designed to affect behavior when
deployed and healthy; production status requires live verification):
- `LightingPreferenceLearner` — EMA-based (α=0.3) per-light preference overlay on `ACTIVITY_LIGHT_STATES`. Overlay applications are logged as `ml_decisions` rows with `decision_source="lighting_learner"` so the Analytics dashboard can audit when the learner is actually changing a value
- `MusicBandit` — Thompson sampling for mode → Sonos favorite selection
- `CameraService` — Latitude webcam owner and YOLO26n-pose/OpenVINO person-authority gate, with MediaPipe supporting localization/diagnostics. Present promotion uses the validated 0.25 threshold with three-frame positive dwell; `<=0.01`, model unavailability, or inference failure is unknown/blinded rather than absence. Explicit absence retains downstream debounce. The service also captures calibrated ambient lux for the standard `relax` multiplier; gaming/watching use the distinct bedroom-lux screen-sync envelope where supported.
- Desktop ScreenSync color picker — deterministic 8-cluster K-means with prevalence-led representative-color selection. Chromatic clusters must beat the neutral/dark share of the sampled frame before they can own the output, so tiny saturated accents cannot repaint the room; sticky bias then stabilizes genuinely chromatic scenes.
- `MLDecisionLogger` — every mode decision logged to `ml_decisions` with source + factors. Live `decision_source` values: `fusion`, `ml`, `rule_engine`, `process`, `camera`, `audio_ml`, `lighting_learner`, `zone_posture_rule`, `manual`. Each fusion voter writes its own per-arrival shadow row (`applied=False, broadcast=False`); `compute_per_source_metrics` and the analytics constellation read from those rows directly. **Truth-tagging** (`on_mode_change` callback): two-pass backfill — non-predictor rows tagged with the *leaving* mode (the mode that was active during the just-ended window); `decision_source='ml'` predictor rows tagged with the *entering* mode on idle → predictable-mode transitions (since predictor logs only during idle and forecasts the next non-idle mode). Both backfills cap at 2h to avoid mislabeling overnight gaps
- **Nightly fusion weight tuning** — `fusion_weight_tuning` ScheduledTask runs daily at 3:30 AM (30 min before `ml_nightly_training` at 4:00 AM). `MLDecisionLogger.compute_accuracy_by_source(days=14)` walks fusion decisions where `factors.signal_details` is present and computes per-source accuracy; `ConfidenceFusion.update_weights_from_accuracy()` normalizes those values into new weights. Sources without usable samples fall back to `DEFAULT_WEIGHTS`. Manual trigger via `POST /api/learning/retune-weights` returns before/after weights for validation

**Shadow in the committed architecture** (designed to log without authority;
production freshness requires live verification):
- `ConfidenceFusion` — **4-signal** weighted ensemble (process / camera / audio_ml / rule_engine) computing every automation tick and broadcasting to the analytics dashboard. Fusion is strictly shadow-only: `auto_apply` and `can_override` remain computed diagnostic outputs, but neither can call `set_manual_override` or otherwise actuate a production mode. Every result is logged as `applied=False`, with former actuation eligibility retained as shadow telemetry. Any future actuation authority requires a separate, explicitly approved gate and implementation change. The behavioral lane was removed 2026-04-27 after the LightGBM predictor collapsed to a single output class (898/898 over 9 days, 0.64% real accuracy); the old phone-presence lane was removed 2026-04-28 with the original home/away implementation. The later explicit `AwayManager` is separate from fusion. Default weights renormalized to preserve relative ratios: process 0.438, camera 0.250, audio_ml 0.187, rule_engine 0.125. During 22:00–06:00 local, the process-detection lane is decayed by `LATE_NIGHT_PROCESS_WEIGHT_FACTOR = 0.6` so stale dev tools left open don't dominate the ensemble. Rule-engine vote stays fresh during manual overrides (`b8c285a`, 2026-04-29) — the prior `not self._manual_override` call-site guard had silenced the lane through any override (sleeping, winddown's relax, late-night rescue), permanently parking it in fusion's `never_reported` list; `check_rules()` already gates the nudge path on `current_mode==idle` internally, so the outer guard was redundant for nudges and wrong for the fusion-voter contract
- `BehavioralPredictor` (LightGBM, 7-class: gaming / working / watching / relax / social / cooking / idle) — runs in shadow on the Latitude, writes to `ml_decisions` with `decision_source="ml"`. Idle-gated: predictor logs only when `automation_engine._current_mode == "idle"`; each row's `predicted_mode` is a forecast of the next non-idle mode out of idle. Promotion is gated on `compute_prediction_diversity()` — the saved model must produce diverse outputs (≥2 modes, top-mode share ≤95% over the last 7 days) before `POST /api/learning/predictor/promote` returns 200. Calibration shipped 2026-04-28 (commit `82c72ed`): closed a train/serve feature-parity bug, lowered `SUGGEST_THRESHOLD` 0.70→0.30 to surface diverse predictions, plumbed full per-class probability distribution into shadow-log `factors.distribution`, added a stale-label-encoder gate. Class-balanced training shipped 2026-05-06 (`d3e1c7f`): `_train_sync` now computes inverse-frequency sample weights via sklearn's "balanced" formula and passes them to `lgb.Dataset(weight=...)` so minority modes don't get starved by working-class dominance; also logs per-class val accuracy to journalctl. Predictor-specific truth-tagging shipped same day (`80e8db7`): `MLDecisionLogger.on_mode_change` now tags `decision_source='ml'` rows with the *entering* mode on idle → predictable-mode transitions (instead of the leaving mode = always `idle`), so the standard `predicted_mode == actual_mode` accuracy query produces correct numbers. Historical backlog re-tagged via `scripts/migrations/2026-05-06-backfill-ml-predictor-actual-mode.py`. Auto-demote logic for a promoted-then-degenerate predictor is live (4/27 audit follow-up). 2026-05-06 smoke test against the next-mode JOIN against `activity_events` showed 72% accuracy at conf≥0.8 across 129 samples — well above the 28.3% no-skill baseline; minority classes (watching/relax) still at 0% pre-tuning, watching the next nightly retrain to see if class weights move them.
- `AudioClassifier` (YAMNet, 521 AudioSet classes → 9 Home Hub scenes) — **Social-gate abandoned 2026-05-09 (option C).** 14-day re-evaluation across 838,629 production rows confirmed the 5/03 36h finding: `speech_multiple` MAX observed 0.088 (never close to the 0.80 threshold), 0 firings including the 5/02 + 5/06 guest-visit ground-truth windows. Option A (retarget to `speech_single` + RMS floor) was rejected — `speech_single ≥ 0.80` fires ~7,000/day with 3.4% overlap into solo working windows, and RMS doesn't disambiguate 1-vs-2 speakers. Option B (retrain YAMNet) was rejected — wrong tool architecturally. The `speech_multiple` entry was removed from `MODE_THRESHOLDS` in `audio_classifier.py`; the score is still emitted into `all_scores` for analytics. Audio_ml lane stays in v3 fusion for `silence→quiet` and `game_audio→watching` gates. Replacement direction (deferred — separate plan): camera multi-face detection extending the existing MediaPipe pipeline; SpeechBrain embeddings + clustering as a fallback if camera coverage gaps surface.

### Dashboard — Themed Backgrounds

- **Per-mode themed backgrounds** — each mode has a distinct visual scene:
  - **Gaming**: `PixelScene.svelte` — code-drawn retro pixel art landscape (480×270 scaled 4×) with parallax mountains, walking sprites, twinkling stars, floating particles, shooting stars
  - **Working**: `ParallaxScene.svelte` — AI-generated pixel art city street (PNG sprite sheet) with JS-driven parallax scroll, code-drawn sky gradient synced to weather/time of day
  - **Relax**: `AuroraScene.svelte` — simplex noise-driven aurora borealis curtains with twinkling stars and treeline silhouette
  - **Sleeping**: `MoonScene.svelte` — Three.js/Threlte 3D scene with orbiting moon, GLSL sky shader, procedural city silhouette with flickering windows, star field
  - **Other modes**: `GenerativeCanvas.svelte` — three-layer system (gradient mesh blobs + flow-field particles + geometric overlay) as fallback
- All scenes react to music (Sonos playing = faster motion, brighter effects)
- `ModeBackground.svelte` routes the active mode to its scene component; only one scene renders at a time
- **Scene RAF loops pause on `document.visibilitychange`** — `scene-utils.js` `createAnimationLoop` (Aurora, Pixel, City) + bespoke handlers in `GenerativeCanvas.svelte` and `ParallaxScene.svelte` cancel their `requestAnimationFrame` when the tab is hidden / kiosk screen blanks, and re-prime on resume so `dt` doesn't jump. `MoonScene` (Threlte `useTask`) is the one exception — only mounts in sleeping mode where the kiosk is dark anyway
- **No sidebar** — floating glassmorphic bottom pill bar (Home, Music, Analytics, Settings) + mode overlay (Bebas Neue 36px all-caps mode name with character-stagger animation) + Now Playing chip that opens the global music-player overlay
- **Glass cards** — all widgets use `backdrop-filter: blur(12px)` with staggered entrance animations
- **Single-primary-action cards** — across HomeHub, when a card has one clear deeper action, the entire card surface is the mouse/touch target and supports Enter/Space. The shared `ActionableWidget` wrapper owns this behavior and ignores nested interactive controls. Home dashboard Bar, Guest WiFi, Plants, and Network use it; cards with multiple independent controls (Sonos, Ambient, Routines, recommendations, scene controls, etc.) keep those controls explicit instead of making the whole card fire one action.
- **Auto-hide on idle** — after 60s of no interaction, cards fade out leaving just the background scene + mode name. Tap anywhere to wake.
- **Weather widget** - NWS current conditions remain display-compatible with a 5-minute cache, but weather authority is anchored to configured home coordinates. NWS `/points` derives forecast/grid/station metadata; configured trusted stations such as nearby KUMP are preferred only while their source observation is fresh and usable, with point-associated stations as fallbacks. Raw grid `skyCover` is provenance/context rather than a direct lighting command. Active severe alerts are queried for the home point and can independently override ordinary conditions. Stale ordinary weather remains displayable but is neutral for actuation. Indoor room lux remains the higher-authority brightness signal.
- **Vital Signs Strip** — always-visible 22px strip at the kiosk bottom. `VitalStrip.svelte` polls `GET /api/vitals` every 30s, which re-projects already-shipped surfaces (Hue / Sonos circuit-breaker state, fusion `_last_fusion_result`, Pi-hole `get_summary`, `psutil` mem/disk/CPU-temp, WS client count) into per-metric `{value, status: ok|warn|error}` chips with a roll-up status. Collapsed → overall dot only; expanded → all chips with mode-aware tinting (orange = warn, red = error). `FloatingNav` shifted up to `bottom: 36px` (mobile `28px`) to clear the strip
- Four pages: Home (controls + weather + scenes), Music (discovery + mapping), Analytics (live decision pipeline with fusion ring + per-signal gauge cards + collapsible historical analytics), Settings (configuration). Plus a hidden `/journal` route (Apartment Logbook — date rail + Markdown render of the nightly summaries; excluded from `FloatingNav`). Guest WiFi credentials surface via the `GuestWifiWidget` tile on Home, which opens a fullscreen modal with the WiFi `WIFI:` URI QR plus a smaller URL QR pointing at `/guest` (two-scan flow — join then info)
- **Guest mini-app** at `/guest/*` ? a separate visitor surface with its own bottom-tab nav (`GuestBottomNav`: Home / WiFi / Bar / Plants / Vibe), independent of the kiosk. The isolated public path is a separate loopback guest-gateway process rather than Google Shared Devices or the main LAN trust bypass. The kiosk first shows the standard Wi-Fi QR for the configured guest SSID, then mints a short-lived one-use HTTPS invite QR; the gateway converts that invite into a revocable HttpOnly/Secure guest session. Its proxy surface is restricted to guest UI assets and an explicit `/api/guest/*` allowlist. Guest frontend pages no longer initialize the normal HomeHub WebSocket/stores or call generic `/api/sonos/*`, `/api/lights/*`, `/api/bar/*`, or `/api/plants/*`; bounded guest wrappers provide live room state, current album art, Bar/Plants summaries, safelisted scenes/vibes, brightness, kitchen L3/L4, Sonos play/pause/next and bounded volume, toast, effects, and guest-owned handback.
- Real-time WebSocket sync — changes from Alexa, Hue app, or physical switches reflected instantly
- PWA-capable for phone/tablet kiosk mode
- Optimistic updates for responsive feel
- Music suggestion toasts on mode change
- Typography: Bebas Neue (display/mode headlines) + Source Sans 3 (body/UI)

### Network & DNS

- **Pi-hole v6** running in Docker (host networking) on the Latitude for network-wide DNS ad blocking
- DNS upstream: **Unbound** recursive resolver (DNSSEC-validating, `mvance/unbound`) on `127.0.0.1#5335` — Pi-hole forwards here instead of to Google/Cloudflare; Unbound walks the DNS tree from root servers. Defined in `docker/pihole/docker-compose.yml` (bridge network, publishes `127.0.0.1:5335:53` so only Pi-hole can reach it). Query path: clients → Pi-hole :53 → Unbound 127.0.0.1#5335 → root servers.
- Curated blocklists cover ads, malware, phishing, tracking, and Windows telemetry. After the 2026-09-04 HaGeZi legacy-feed cleanup, gravity contained about 785k effective unique blocked domains; counts are upstream-dependent and change over time. HaGeZi TIF remains disabled because it caused false positives on email click-trackers. A 191-domain anudeepND functionality allow-adlist is active (antigravity source).
- Local DNS records exist in Pi-hole (`homehub.lan`, `pihole.lan`, `hue.lan`, `sonos.lan`, `desktop.lan`, `tablet.lan`) but **do NOT resolve through the Google Wifi router** (post-2026-06 migration: the router proxies DNS and answers `.lan` with an authoritative NXDOMAIN, never forwarding it upstream). They resolve only for devices pointed directly at Pi-hole (`192.168.86.210`). The working zero-config hostname is **mDNS**: `homehub-dashboard.local:8000` (avahi on the Latitude). Don't add `.local` records to Pi-hole — mDNS owns that TLD.
- Dashboard Network widget showing real-time stats (block percentage, total queries, blocklist size, active clients)
- Settings page management for local DNS records, blocklists (add/remove, one-click bulk add), and **allowlist** (exact-domain exceptions — add/remove false-positive domains)
- Network-wide DNS via the personal Google Wifi router (post-2026-06 migration; no per-device config needed). Google Wifi proxies DNS, so clients see `.86.1` and per-device Pi-hole attribution is lost. As accepted under #229 on 2026-09-04, Google Wifi uses Pi-hole `192.168.86.210` as its primary upstream DNS and `8.8.8.8` as the independent secondary fallback.
- **Google Guest Wi-Fi (#232, 2026-09-04):** `Mercury_Guest` is enabled and a real iPhone received `192.168.87.20` / gateway `192.168.87.1`, proving a distinct `192.168.87.0/24` guest subnet. Normal internet worked, a known Pi-hole-blocked hostname remained blocked, and both `192.168.86.210:8000/guest` and the main HomeHub surface were unreachable with no Google Shared Devices configured. Preserve that isolation; guest HomeHub access uses the dedicated HTTPS gateway above rather than sharing the Latitude.
- **Always-home reliability checkpoint (#145, 2026-09-04):** the Windows desktop currently receives only `192.168.86.1` as Wi-Fi DNS. The 2026-09-02 real-away test showed that this desktop still resolved through Google Wifi while the Latitude/backend was physically absent. A controlled 2026-09-04 Pi-hole outage then proved the same path with direct evidence: `.210` timed out while `192.168.86.1` resolved four unique cache-miss names, ordinary system DNS still resolved after a client-cache flush, and HTTPS returned 200. This disproves the old assumption that Latitude/Pi-hole removal necessarily kills DNS for this client, but it does **not** prove router-wide behavior for every apartment device. A second controlled stop used Anthony's iPhone on Project Mercury with cellular data and iCloud Private Relay disabled; fresh Wikipedia and Python.org loads both succeeded while Pi-hole was confirmed down. Pi-hole was restored immediately. The ordinary apartment DNS fail-safe acceptance was satisfied and #145 is closed; #229 later restored Pi-hole as Google Wifi’s primary upstream while retaining the independent public-DNS fallback.
- Pi-hole admin UI at `http://localhost:8080/admin` (loopback-only since 2026-06-01; reach from another machine via SSH tunnel: `ssh -L 8080:localhost:8080 homehub`)

### Known Issues & Pain Points

**Automation timing:**
- ~~Evening transition is too abrupt~~ — fixed: 30-minute gradual lerp before winddown_start_hour
- ~~Evening wind-down triggers at fixed time regardless of activity~~ — fixed: delays 30 min and retries up to 4x if gaming/watching/social. "working" was later removed from the skip set (April 19) — late-night dev sessions are exactly when winddown should fire, not when it should defer
- ~~Clearing override at 12:45 AM left lights in gaming/night's deep-blue ambient glow because gaming has no `late_night` state — forced manual relax every night~~ — fixed: three-layer autopilot cascade. (1) `javaw.exe` removed from `GAME_PROCESSES` (it had been silently forcing "gaming" on any JVM process). (2) Winddown enabled at 22:00 weekdays so the transition is proactive. (3) Late-night rescue in `run_loop` auto-applies relax after 23:00 when no override is set, detected mode is working/idle, and Sonos isn't playing — covers the edge after winddown's 4h override expires. Plan at `.claude/plans/let-s-look-at-the-serene-leaf.md`
- ~~Mode detection has noticeable lag between activity start and mode switch~~ — fixed: dropped PC agent POLL_INTERVAL from 15s to 5s (worst-case 5s, average ~2.5s). The backend processes activity reports synchronously on POST, so the polling interval was the entire lag budget.
- ~~Original welcome-home sequence reliability (ICMP, ARP, and phone-presence fusion)~~ — **historical path retired 2026-04-28** (`b8fdbfe`) after phantom-away failures. `presence_service.py`, the `away` mode, and the fusion presence lane were removed. A later design restored explicit apartment-empty state through `AwayManager` and authenticated iOS geofence webhooks; that committed path is described under Automation and Arrival, but its live reliability still requires verification.

**Lighting mode-switch quality (April 2026):**
- ~~"Greenish bedroom" in working mode~~ — fixed: Hue bridge stored residual HSB on CT-mode lights (either cached from a prior HSB mode or injected by the LightingPreferenceLearner overlay). `hue_service.set_light` now always emits `sat=0` before `ct` in the JSON body and drops any stray `hue`/`sat` when `ct` is present — the bridge is key-order-sensitive and rejects `sat=0` that follows `ct`.
- ~~Kitchen lights drifted to random different brightness~~ — fixed: scene drift is now relax-only (was applied to all active modes, producing independent ±15 bri deltas on paired L3/L4). Kitchen pairing is the baseline expectation in working/gaming/watching/cooking.
- ~~Brightness pop/flash when effects stop/start on mode change~~ — fixed: new `_reconcile_effect` helper applies state to the bridge FIRST (establishing the brightness target), then stops the old effect and starts the new one with a 0.5s guard. Previously the effect was stopped before the target was on the bridge, so the bridge defaulted to 100% brightness until the next command landed.
- ~~UI bounces back to old light values mid-transition~~ — fixed: `hue_service` tracks per-light in-flight deadlines (transition time + 0.5s buffer); the polling loop skips broadcasting `light_update` for a light that was just written so the frontend doesn't receive stale mid-transition reads.
- ~~Monitor-ambient contrast too aggressive for eyes during gaming at night~~ — fixed: raised screen-sync `MODE_MIN_BRIGHTNESS` for gaming from 50 to 85 so L2 (bedroom lamp) never drops below a comfortable bias level regardless of screen content. Gaming-night L2 fallback bumped to 140 for non-sync moments. **Follow-up 2026-05-06:** floor raised again 85 → 130 after a heavy-rain day with persistent dim-screen scenes. Same pass extended `LUX_CURVE` with a (20.0, 1.30) low anchor and lifted (40.0, 1.15) → (40.0, 1.20) so overcast rooms get +20–30% brightness instead of saturating at +15%.
- ~~Per-mode lighting felt arbitrary and inconsistent~~ — fixed: full ACTIVITY_LIGHT_STATES redesign anchored on IES 1:3 monitor-ambient contrast for work, D65 bias for daytime watching, kitchen functional pairing, post-sunset ct≥333 strict cutoff. Plan at `.claude/plans/let-s-take-a-look-foamy-ripple.md`.

**Music:**
- ~~Mode-to-playlist mapping is too rigid~~ — fixed: vibe tagging supports multiple favorites per mode with energetic/focus/mellow/background/hype tags
- ~~Auto-play is unreliable — sometimes doesn't trigger, sometimes plays when unwanted~~ — fixed: queue-based playback for cloud favorites with DIDL metadata, graceful failure for unsupported "shortcut" favorites (Apple Music artist/station containers without playable URIs), and the music page UI now flags those unsupported favorites in the mode→playlist mapper so they can't be silently mapped
- Sonos favorites are limiting — can't express "high energy electronic" as a vibe, only specific playlists
- Last.fm recommendations aren't useful — poor relevance to actual taste

**UI:**
- ~~Too many taps for common actions~~ — fixed: quick action pill buttons + scene browser with category tabs
- ~~Visual design feels generic and unpolished~~ — fixed: themed mode backgrounds (pixel art, parallax city, aurora, 3D moon), glass cards, Bebas Neue typography
- ~~Hard to read at a glance~~ — fixed: mode overlay with large mode name, weather widget, Now Playing chip + global player overlay
- Mobile experience could use more polish
- ~~Three-page layout doesn't serve command center vision~~ — fixed: full-screen layout with floating nav, no sidebar

**Infrastructure (from April 2026 audit):**
- ~~CORS allows all origins~~ — fixed: locked to specific LAN IPs (localhost, Latitude, dev machine, tablet)
- ~~No tests~~ — fixed: pytest suite with 101 tests across 8 files (automation engine, music mapper, scheduler, weather, pihole, API routes, WebSocket). GitHub Actions CI runs full suite on push
- ~~No rate limiting~~ — partial: slowapi per-route limits (10/min on override/TTS, 5/min on file import). The `120/min` global default is **NOT active** — `SlowAPIMiddleware` is intentionally not registered (a 2026-06-01 attempt was reverted; on a flat trust-the-room LAN it would throttle the kiosk/dev devices, not just guests, and there's no internet path). Only the explicitly `@limiter.limit`-decorated routes are enforced.
- ~~No log rotation~~ — fixed: RotatingFileHandler (5MB per file, 3 backups, 20MB max)
- ~~WebSocket crashes on malformed JSON~~ — fixed: try-catch guard around json.loads()
- ~~No database backup automation~~ — fixed: daily verified SQLite backup cron on Latitude (4:30 AM, 7-day retention). Because the active DB uses DELETE journaling and continuous writes made online `.backup` thrash, the backup script briefly quiesces only `home-hub.service`, writes atomically to a partial file, requires `PRAGMA quick_check`, restarts the backend, and requires `/health` before reporting success.
  This covers the local producer only. [Recovery acceptance](https://github.com/agatte/home-hub/issues/97)
  requires independent restore evidence. The database excludes host configuration,
  credentials, unpublished Windows work, Vault content and private Canvas assets.
- ~~Systemd service files not version-controlled~~ — fixed: `deployment/` dir with service units + kiosk desktop entry
- ~~Dead frontend code (Sidebar, Header, modeIcon)~~ — fixed: deleted
- ~~Weather widget shows current temp as high/low~~ — fixed: fetches daily range from NWS 7-day forecast
- ~~No structured logging~~ — fixed: python-json-logger (JSON to file for machine parsing, text to console for humans)
- ~~No uptime monitoring~~ — fixed: Uptime Kuma on port 3002 monitoring Home Hub backend + Pi-hole health, with alerting
- ~~No bundle analysis~~ — fixed: vite-plugin-visualizer (`npm run analyze` generates interactive treemap)
- ~~No authentication on API endpoints~~ — fixed: `require_api_key` gates writes in `backend/api/auth.py`. Normal localhost, configured trusted-LAN, and private-LAN callers bypass before key validation; other callers require `X-API-Key` matching `HOME_HUB_API_KEY`, and only those non-bypassed callers receive 503 when it is unset. Tunnel-origin requests are handled separately with two-token checks.

**Structural / tech debt:**
- `automation_engine.py` is a 1,944-LOC single-file monolith. Mode rules, effect reconciliation, fusion wiring, learner overlay application, and the 60s loop all live in one module. Refactor candidate — split into `mode_resolver`, `light_applicator`, `effect_reconciler`, `engine_loop`
- Apple Music XML upload (`POST /api/music/import`) has no enforced size limit. A multi-GB library file could OOM the backend before the parser rejects it
- ~~Zero authentication middleware anywhere~~ — fixed: `require_api_key` is a global write-endpoint gate (see "No authentication on API endpoints" above). The LAN bypass remains distinct from Cloudflare Tunnel traffic: cloudflared reaches the service through loopback, while the local tunnel proxy injects `X-Tunnel-Origin: cloudflare` so tunneled writes skip bypasses and undergo the applicable two-token checks.
- ~~`EventLogger` swallows exceptions silently~~ — fixed: `_drop_count` dict tracks per-family (mode/light/scene/sonos) drop counts, surfaced in `/health` JSON under `event_logger_drops` so Uptime Kuma can alert on growth
- ~~Automation-triggered light changes aren't logged to `light_adjustments`~~ — fixed: `_apply_uniform` and `_apply_per_light` in `automation_engine.py` now call `log_light_adjustment(trigger="automation")` with before/after values when state actually changes (dedup check prevents hot-path spam)
- ~~Celebration light steps bypass EventLogger~~ — fixed: `CelebrationOrchestrator._run_light_steps` now mirrors successful `set_light` to `log_light_adjustment(trigger=f"celebration:{sequence_key}")` (commit `34fc550`). DB primary, journalctl corroboration. Closed memory: `project_celebration_no_event_log.md`
- ~~`LightingPreferenceLearner.get_overlay` merges learned deltas invisibly~~ — fixed: when the overlay actually changes a value, an `ml_decisions` row is written with `decision_source="lighting_learner"` and the per-light deltas in `factors`

**Open bugs (from April 2026 audit):**
- ~~GenerativeCanvas store subscriptions may leak memory~~ — false positive: subscriptions are manual `subscribe()` calls with proper `onDestroy` cleanup (lines 218-224)
- ~~Silent API error swallowing~~ — fixed: `api.js` now uses `safeFetch()` wrapper that pushes errors to an `errors` store. `ErrorToast.svelte` renders red toasts in bottom-left with 5s auto-dismiss
- ~~Per-light manual override has no per-entry expiration~~ — fixed: the 60s automation loop now sweeps `_manual_light_overrides`, dropping entries older than `_override_timeout_hours` (same 4h window as the mode-level override). Expiration logs at INFO
- ~~Scene override silent failure~~ — fixed: both the v2 `activate_scene` path and the preset fallback are wrapped in try/except. On total failure the engine emits a `scene_failed` WebSocket event (`{mode, time_period, scene_id, source, reason}`) and falls through to the hardcoded `ACTIVITY_LIGHT_STATES` path instead of leaving lights stale
- ~~WebSocket unknown-type messages silently dropped~~ — fixed: the frontend dispatcher in `stores/init.js` now has a `default` branch that `console.warn`s the unknown type + payload so mismatched server/frontend builds are visible in DevTools

**Ambient intelligence features (April 2026):**
- ~~Now Playing Ambient Typography~~ — shipped: `NowPlayingIdle.svelte` fills kiosk with giant song title/artist when idle + Sonos playing; album art as blurred ambient glow
- ~~Sunrise Alarm Light Ramp~~ — shipped: 30-min bedroom lamp warm-up (CT 500→250, bri 1→150) before morning routine via ScheduledTask
- ~~Weather-Reactive Lighting~~ — shipped: noticeable light adjustments across all active modes (thunderstorm=purple+sparkle, rain=cool, golden_hour=warm, overcast=dim+warm, snow=bright+cool+opal). Candle was removed from the rain overlay 2026-05-09 alongside its retirement from EFFECT_AUTO_MAP. NWS alert override ensures storms are detected even when observation stations lag. Weather-driven music suggestions broadcast via WebSocket during rain/storm/snow
- ~~Weather-Reactive Ambient Sound~~ — shipped: `AmbientSoundService` auto-plays a matching ambient bed on Sonos when weather class changes. Browser `<audio>` fallback was removed in July 2026; ambient sound is Sonos-only and fails silent when Sonos is unavailable or busy. Manual pause/stop of auto-started ambient learns the rejection by disabling the current mode auto-play or weather-reactive ambient. 2026-05-26 upgrade adds **internet-radio nature streams** as the preferred source over the committed loop files: a curated `ambient_streams` app_setting (`{wclass: [{id, label, url}]}`, seeded from `DEFAULT_STREAM_LIBRARY`) plays via Sonos `play_uri(force_radio=True)`. A background health probe (2xx + `audio/*`, 5-min TTL cache, off the mode-change hot path) picks a live stream; if none is healthy the committed loop file (`rain.mp3`, …) is the automatic fallback. SSRF-safe: only the exact curated stream URLs are registered to the Sonos play_uri allowlist. Classes without a reliable 24/7 stream (thunderstorm/snow/wind/fireplace) fall back to files. **Per-class source as of 2026-05-26:** rain = live stream (*Nature Radio Rain*) → file fallback; thunderstorm / wind / snow = curated long-form loops; `nature` = manual-pick stream (*Real World Sounds*). The thunderstorm/wind/snow loops are **Public-Domain field recordings hand-placed in `data/ambient/` on the Latitude** (gitignored — not in the repo, re-fetchable per memory `project_ambient_weather_loop_sources`): thunderstorm = 25-min rain+thunder, wind+snow = a shared "Cold Winter Wind" bed (snow is silent → its real ambience is winter wind). These shadow the short committed loops via the `data/ambient/` > `static/ambient/` scan priority. No dedicated thunderstorm/wind/snow internet-radio stream exists — verified 2026-05-26 across internet-radio.com, SHOUTcast, rcast, TuneIn (rain+thunder hits were podcasts or subscription-gated)

---

## System Architecture

### Current Architecture

```
Browser / Phone (PWA)
        |  WebSocket + REST
        v
   FastAPI Backend (port 8000, async)
   ├── HueService (v1 HTTPS) ──────> Hue Bridge (basic control, 0.5s polling; 5s when v2 stream active)
   ├── HueV2Service (CLIP v2) ─────> Hue Bridge (native scenes, effects, SSE EventStream push)
   ├── SonosService (SoCo/UPnP) ──> Sonos Era 100 (2s polling)
   ├── TTSService (edge-tts) ──────> generates MP3 → Sonos plays URL
   ├── AutomationEngine ───────────> time + activity → light state
   │   └── mode-change callbacks ──> MusicMapper, AmbientSound, MLLogger, ModeVolumeService, CameraService, BarApp, LoLChampionService, NotifierService
   ├── ML Services ────────────────> see docs/ML_SPEC.md
   │   ├── MLDecisionLogger ───────> logs every mode decision with reasoning
   │   ├── ConfidenceFusion ───────> 4-lane weighted ensemble (process/camera/audio_ml/rule_engine)
   │   ├── BehavioralPredictor ────> LightGBM mode prediction (shadow mode, 7-class)
   │   ├── AudioClassifier ────────> YAMNet audio scene classification (shadow mode)
   │   ├── CameraService ──────────> YOLO person authority + MediaPipe Couch localization + lux
   │   ├── LightingPreferenceLearner > EMA-based adaptive per-light prefs
   │   ├── MusicBandit ────────────> Thompson-sampling playlist selection
   │   ├── FeatureBuilder ─────────> temporal + behavioral feature extraction (training + runtime)
   │   └── ModelManager ───────────> model persistence + nightly retraining (4 AM)
   ├── EmotionService ─────────────> MediaPipe FaceLandmarker blendshapes → mood vector (Phase A shadow, opt-in). See docs/PERSONALITY_LAYER.md.
   ├── MusicMapper ────────────────> mode change → smart Sonos auto-play
   ├── EventQueryService ──────────> aggregation over event tables (patterns, timeline)
   ├── RuleEngineService ──────────> learns time-based mode patterns → nudge suggestions
   ├── WeatherService ------------> configured-home NWS point/station/grid authority + source freshness + independent severe alerts
   ├── ScreenSyncService (mss) ────> dominant screen color → bedroom pair or living/kitchen targets
   ├── LoLChampionService ─────────> League of Legends champion → bedroom lamp color (gaming mode only)
   ├── TransitLightingService ─────> camera absent → brief L1 navigation brightness (kitchen pair ceded to DeskExitKitchen in productive evening/night)
   ├── DeskExitKitchenService ─────> productive evening/night + sustained desk-loss → kitchen pair (L3/L4) brightens, holds until return
   ├── Scheduler ──────────────────> morning routine, evening wind-down
   ├── LibraryImportService ───────> Apple Music XML → taste profile
   ├── RecommendationService ──────> Last.fm + iTunes → discovery feed
   ├── WebSocketManager ───────────> bidirectional real-time sync
   ├── PiholeService (httpx) ────────> Pi-hole v6 API (DNS stats, blocklists, local DNS, allowlist)
   ├── SQLite (aiosqlite + SQLAlchemy async)
   └── Serves SvelteKit static build from frontend-svelte/build/ (via FRONTEND_BUILD env)

Pi-hole (Docker container, host networking, same machine)
   └── pihole/pihole:latest ───────> DNS on :53 (LAN-wide), web admin on :8080 (loopback-only; SSH tunnel)
       ├── Network-wide ad/malware/tracking blocking (2M+ domains)
       ├── Local DNS (homehub.lan etc.) — Pi-hole resolves them but Google Wifi NXDOMAINs .lan; use mDNS homehub-dashboard.local
       └── Upstream → Unbound 127.0.0.1#5335 (DNSSEC recursive; mvance/unbound, loopback-only)

Uptime Kuma (Docker bridge, host port 3002)
   └── Use the Latitude LAN address for Home Hub HTTP :8000/health and Pi-hole DNS :53.
       The Pi-hole admin UI on host loopback :8080 is unavailable from the bridge.
       └── Alerting via Telegram/Pushover on downtime

PC Agent (supervised on the dev machine only, 2026-04-19+)
   ├── activity_detector.py     ON dev machine (192.168.86.30) ──> POST http://192.168.86.210:8000/api/automation/activity
   │                            (psutil process detection)
   ├── ambient_monitor.py       ON dev machine (192.168.86.30) ──> POST http://192.168.86.210:8000/api/learning/audio-decision
   │                            (Blue Yeti PyAudio RMS + YAMNet shadow classifier — --classifier --shadow.
   │                             Social-gate abandoned 2026-05-09; mode-report POSTs to /api/automation/activity
   │                             removed 2026-05-16 after the rogue source=ambient idle reports were displacing
   │                             rescue overrides via the priority guard. Service now publishes ML decisions only.)
   ├── screen_sync_agent.py     ON dev machine (192.168.86.30) ──> POST http://192.168.86.210:8000/api/automation/screen-color
   ├── monitor_brightness.py    ON dev machine (192.168.86.30) ──> WS sub ws://192.168.86.210:8000/ws + GET /api/camera/status
   │                            (Windows-only, 2026-05-28+. Subscribes to `mode_update` for instant reaction, polls
   │                             lux every 30s. Drops monitor backlight via DDC/CI (screen-brightness-control) on
   │                             a mode x time_period curve with +/-10% lux modulation. The former Nixeus also accepted
   │                             hardware color-temperature presets through VCP 0x14; after the move to a Samsung
   │                             Odyssey G50F, the current monitor reports no usable `monitorcontrol` color presets,
   │                             so automatic warmth is presently unavailable rather than silently assumed working.
   │                             The older Windows-Night-Light registry path remains abandoned because Windows caches
   │                             that state in-memory. #242 owns current-G50F capability discovery, read-after-write
   │                             brightness verification, monitor-native warming where supported, and comfort retuning.)
   ├── emotion_capture.py       ON dev machine (192.168.86.30) ──> POST http://192.168.86.210:8000/api/personality/blendshape
   ├── latitude_streaming_detector.py ON Latitude ──> POST http://localhost:8000/api/automation/activity
   │                            (Stremio/media playback-active detector via MPRIS/PipeWire; emits device=latitude; active watching asserts couch presence + starts laptop loopback)
   │                            (FaceLandmarker blendshapes → EmotionService mood vector + presence observation.
   │                             Opt-in via desktop_emotion_enabled / desktop_presence_enabled. EmotionService
   │                             prefers desktop reading within 30s freshness. Shipped 2026-05-18.
   │                             Also: bedroom lux sampler (D4). Every ~25s, briefly switches from
   │                             auto-exposure to the calibrated fixed exposure (from desktop_lux_calibration_config),
   │                             reads gray.mean(), restores auto, verifies recovery on the same handle, and POSTs to
   │                             POST http://192.168.86.210:8000/api/camera/desktop/lux. Self-calibration via
   │                             search_exposure + _run_lux_calibration runs when desktop_lux_calibrate_requested
   │                             is set. Uses CAP_DSHOW per project_desktop_webcam_dshow.md.)
   └── sleep_watcher.py         ON dev machine (Windows-only)
                                (Suspends the PC 60min after sleeping mode is set; cancels on any non-sleeping
                                 mode change. Registered by supervisor on win32 only.

                                 Latitude built-in mic no longer runs ambient_monitor — systemd unit disabled
                                 because RMS in the corner environment was false-latching social mode. Blue Yeti
                                 is the sole audio source.)
```

**Deployment note:** As of 2026-04-11 the "dedicated laptop" from the
Target Architecture is real — a Dell Latitude 7420 running Ubuntu
24.04 LTS at 192.168.86.210. The FastAPI backend and Firefox kiosk run there as systemd user services +
GNOME autostart. The former Latitude microphone ambient-monitor path is
disabled; the Windows Blue Yeti agent is the active audio source. The Windows dev machine (192.168.86.30) stays as a
workstation for code editing + `git push`, and runs the PC activity
detector pointed at the Latitude. See the Deployment section below
and `CLAUDE.md` for operational details.

### Deferred Architecture Reference

> **DEFERRED.** This two-process/cloud-database diagram is an early 2026
> architecture north star, not the current target roadmap. The shipped design
> keeps ML services embedded in the FastAPI process, and the retained SQLite
> database no longer has a volume-driven migration plan. New implementation
> architecture must follow the Product Experience Contract and be justified by
> the relevant vertical slice.

```
┌─────────────────────────────────────────────────────────────────────┐
│  Dedicated Laptop (always-on, 1080p landscape)                      │
│                                                                     │
│  ┌───────────────────────────────────────────────────────────────┐  │
│  │  FastAPI Server (port 8000)                                   │  │
│  │  ├── Device Services (Hue, Sonos, TTS, ScreenSync)           │  │
│  │  ├── AutomationEngine (time + activity + learned rules)       │  │
│  │  ├── MusicMapper (vibe-based, multi-playlist)                 │  │
│  │  ├── Scheduler (routines)                                     │  │
│  │  ├── EventLogger → writes all events to DB                    │  │
│  │  ├── WebSocketManager                                         │  │
│  │  └── Serves SvelteKit static build                            │  │
│  └──────────────┬────────────────────────────────────────────────┘  │
│                 │ shared database                                    │
│  ┌──────────────▼────────────────────────────────────────────────┐  │
│  │  Learning Engine (separate process)                            │  │
│  │  ├── Reads event tables (activity, lights, playback, etc.)    │  │
│  │  ├── Pattern detection (time, day-of-week, sequences)         │  │
│  │  ├── Rule generator (auto-apply when >90% confidence)         │  │
│  │  ├── Internal API (main server queries for predictions)       │  │
│  │  └── Writes learned_rules + predictions back to DB            │  │
│  └───────────────────────────────────────────────────────────────┘  │
│                                                                     │
│  Full-screen browser → SvelteKit + Threlte (Three.js) dashboard    │
└──────────────────────────────────┬──────────────────────────────────┘
                                   │ LAN (WiFi)
          ┌────────────────────────┼────────────────────────┐
          │                        │                        │
   ┌──────▼──────┐    ┌───────────▼────────┐    ┌──────────▼───────┐
   │ Gaming PC   │    │ Hue Bridge         │    │ Sonos Era 100    │
   │ (WiFi, USB  │    │ (Zigbee → lights)  │    │ (UPnP)          │
   │  adapter)   │    │                    │    │                  │
   │ PC Agent ───┼──> │                    │    │                  │
   │ POST /api/  │    └────────────────────┘    └──────────────────┘
   └─────────────┘
          │
   ┌──────▼──────┐         ┌───────────────────┐
   │ Phone (PWA) │         │ Alexa Echo         │
   │ Mobile view │         │                    │
   └─────────────┘         │ ← Custom Skill     │
                           └───────────────────┘

External APIs (cloud):
   ├── NWS API (weather + alerts, api.weather.gov)
   ├── Google Maps (commute)
   ├── Last.fm (music discovery)
   ├── iTunes Search (previews)
   ├── ESPN (game day, future)
   ├── Apple Music API (dynamic playlists, future, $99/yr)
   └── PostgreSQL (cloud-hosted, Supabase free tier)
```

### Key Architecture Decisions

- **Two-process learning engine — DEFERRED:** An early design proposed a
  separate learner process. Current ML services are embedded in FastAPI; no
  split is planned without a measured reliability or resource driver.
- **Database migration path:** SQLite now → cloud PostgreSQL (Supabase free tier) if event volume ever forces it. **Deprioritized 2026-06-09:** the nightly per-table retention sweep (90-day rolling; `ml_decisions` capped at 21 days, ~1.1–1.2 GB plateau) removed the forcing function — no migration is planned absent a new driver. SQLAlchemy abstraction keeps the switch straightforward if revisited; `models.py` ↔ raw-migration schema drift (GH#29) is the prerequisite either way.
- **Frontend rewrite (complete):** React 18 → SvelteKit + Threlte (Three.js). Parity-pass rewrite landed in commit `b96d062` as part of Phase 2a; the React tree was deleted after a clean burn-in cycle. Subsequently redesigned as "Living Ink" — generative canvas background, glassmorphic cards, floating nav, Bebas Neue + Source Sans 3 typography. Backend serves the static build via the `FRONTEND_BUILD` env var (default `frontend-svelte/build`).
- **PC Agent over network:** Gaming PC (WiFi via TP-Link USB adapter since the 2026-06 Google Wifi migration — formerly wired ethernet) POSTs to laptop (WiFi). Same router, same subnet. Static IP or mDNS for discovery. NB: the desktop's MAC (and thus its `192.168.86.30` DHCP reservation) travels with the USB adapter, not the motherboard.
- **Voice/tunnel control:** The authenticated Custom Alexa Skill + Cloudflare Tunnel are live for structured voice control; the iOS Shortcut `home hub vibe` also uses the tunnel for natural-language vibe requests and staged arrival moods. Fauxmo/WeMo emulation was retired on 2026-09-08 after #53 confirmed it was disabled and redundant.

### Tech Stack

**Current:**

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.8+, FastAPI, uvicorn, async/await |
| Database | SQLite via aiosqlite + SQLAlchemy 2.0 async ORM |
| Frontend | SvelteKit 2 + Svelte 4, Threlte 7 (Three.js), Vite 5, Svelte writable stores, Lucide icons, simplex-noise |
| Hue (v1) | HTTPX over verified local HTTPS for basic controls and polling |
| Hue (v2) | CLIP via HTTPX, with the same confirmed bridge identity and Hue CA roots for REST and SSE |
| Sonos | SoCo library (UPnP, zero-auth, SSDP discovery) |
| TTS | edge-tts (Microsoft neural voices), gTTS fallback |
| Screen Sync | mss (screen capture), RGB→HSB conversion |
| PC Agent | psutil (process detection), PyAudio (ambient noise) |
| DNS / Ad Blocking | Pi-hole v6 (Docker, host networking), session-based REST API |
| Config | pydantic-settings, python-dotenv |
| Timezone | America/Indiana/Indianapolis |

**Target (additions/changes):**

| Layer | Technology | Notes |
|-------|-----------|-------|
| Database | PostgreSQL (Supabase) | Deprioritized 2026-06-09 — retention sweep removed the volume driver; see "Database migration path" above |
| Voice Control | Custom Alexa Skill + Lambda, iOS Shortcuts | Authenticated tunneled structured commands and Siri text capture |
| Tunnel | Cloudflare Tunnel (free) | For Alexa Skill and authenticated iOS Shortcut webhooks → local API |
| Learning | Separate Python process, scikit-learn or rule-based | Reads events, writes predictions |
| External Widgets | HTTP polling or WebSocket to plant app / bar app | Status data for dashboard cards |

### Database Schema

**app_settings** — Key-value config store
| Column | Type | Notes |
|--------|------|-------|
| key | String(100) | PK. Config key identifier |
| value | JSON | Serialized config object |
| updated_at | DateTime | UTC, auto-updated |

Keys in use: `morning_routine_config`, `time_schedule_config`, `mode_brightness_config`, `mode_volume_curves`, `watching_posture_config`, `camera_enabled`, `lux_calibration_config`, `dnd_state`, `override_state`, `guest_vibe_playlists`, `champion_color_map` (League champion → RGB palette consumed by `LoLChampionService`; seeded via `scripts/seed_champion_colors.py`). The middle pair carries runtime state across restarts: `dnd_state` is `{enabled, expiry_utc, duration_minutes}`, and `override_state` is `{manual_override, override_mode, override_time_utc, zone_posture_last_fired_utc}` — restored at boot by `automation.load_dnd_state()` / `load_override_state()`, with override drops past the 4h timeout (sleeping exempt). `mode_volume_curves` is `{mode: {day, evening, night, fade_duration_s}}` driving `ModeVolumeService`'s per-mode Sonos fade on transition. `guest_vibe_playlists` is `{hype, singalong, throwback}` → Sonos favorite title; missing keys fall back to `GUEST_VIBE_DEFAULTS` in `routes/guest.py`.

Additional keys:
- `audio_ownership_leases` - versioned durable Sonos ownership authority state (generation, active multidimensional leases, evidence/provenance, last manual invalidation). Rehydrated on backend restart but never treated as sufficient permission without fresh Sonos evidence.
- `scheduler_task_state` — `{task_name: {last_run, last_status, last_error}}`; mirrors `AsyncScheduler.get_tasks()` so `/health.scheduler_tasks` survives deploys. Written from `_run_callback`'s finally block.
- `ambient_config` — Sonos-only ambient-sound config (`sonos_enabled`, `sonos_present_volume`, `sonos_away_volume`, mode auto-play and weather-reactive preferences); written via `/api/ambient/*`.
- `ambient_streams` — curated internet-radio nature streams `{wclass: [{id, label, url}]}`. Weather-class keys (rain/thunderstorm/snow/wind) auto-play with a health check (file fallback when down); other keys manual-pick. Hand-edit; seeded from `DEFAULT_STREAM_LIBRARY`; play via `play_uri(force_radio=True)`.
- `screen_sync_laptop_enabled` — `{enabled: bool}`; laptop screen→bedroom-lamp sync toggle, independent of `camera_enabled`.
- `away_state` — `{away, since_utc, source}`; the AwayManager's persisted away/home occupancy state (D2/D6, GH#107). Restored at boot by `away_manager.load_state()` — a restart while away re-arms the run_loop suppression. Written on every geofence leave/arrive.
- `away_config` — away/home behavior knobs: `{welcome_tts: bool (default true), welcome_tts_text, pause_music_on_leave: bool (default true)}`. Hand-edit; welcome TTS is additionally suppressed during DND/sleeping/late_night regardless of the flag.
- `rust_lighting_config` — runtime tuning for the **Rust** per-game lighting profile (the bedroom lamps' luma-driven brightness). Shape: `{"envelope": {light_id: {period: [floor, cap]}}, "ember": {hue, sat}, "luma": {dark, bright}}`. Live-editable via `GET`/`PUT /api/automation/rust-lighting` (partial-merge + validate/clamp; applies on the next screen-color frame ~2.5s, **no redeploy**) and restored at boot into `ScreenSyncService`. Defaults live in `screen_sync.py` (`RUST_BRI_ENVELOPE` etc.). This is the no-deploy "a tad dimmer/brighter" tuning loop; from the desktop, `curl -X PUT http://192.168.86.210:8000/api/automation/rust-lighting -H 'Content-Type: application/json' -d '{"envelope":{"2":{"night":[50,170]}}}'` (RFC1918 LAN auto-bypasses the API key).
- `rust_event_config` — runtime feel knobs for the **Rust Phase 2** damage reactions (L2/L5 flinch + under-fire glow). The desktop agent detects Rust's red edge-vignette (`compute_vignette_score` in `screen_sync_agent.py`) and POSTs `/api/automation/rust-event {type:"damage", score}`; `RustEventService` fires a cooldown-gated red flinch + holds a danger-red tint while damage continues. Shape: `{enabled, damage_threshold, flinch_cooldown_s, release_s, flinch_hue/sat/dip_factor/hold_s, tint_hue/sat/bri_factor}`. Live-editable via `GET`/`PUT /api/automation/rust-event-config` (partial-merge + clamp, **no redeploy**), restored at boot. `damage_threshold` is the main live-tune (Rust's vignette intensity vs the gate).
- `camera_wedge_last_restart` — `{at, detail}`; last camera-watchdog process-restart escalation, rate-limited to ≤1/hr so an orphaned `/dev/video0` fd surviving in-process respawn can't boot-loop the service. Written by `camera_service._escalate_camera_wedge_restart`.
- `desktop_lux_calibration_config` — `{exposure, baseline_lux, target_lux, calibrated_at}`; bedroom webcam calibration result from the desktop Brio (D4). Written by `POST /api/camera/desktop/lux/calibration`; read at boot by `bootstrap.py` to seed `app.state.bedroom_lux` (`LuxChannel`). The `exposure` value is used by `emotion_capture.py` for each brief fixed-exposure lux read; normal presence capture stays on auto exposure, and the handle is recycled only when recovery is unreadable or collapses toward black. A replacement handle remains non-authoritative for presence until two consecutive actual inference frames clear the post-reopen brightness gate; only one additional recycle is allowed before persistent darkness becomes open-handle abstention until recovery or lifecycle reset. Empty dict until the bedroom webcam is calibrated.
- `desktop_lux_calibrate_requested` — `{requested: bool}`; flag set by `POST /api/camera/desktop/lux/calibrate/request` and cleared when the agent POSTs its calibration result. Polled every 30s by `emotion_capture.py` so calibration can be triggered server-side without a separate UI flow.
- Personality bundle (`personality_enabled`, `emotion_enabled`, `desktop_emotion_enabled`, `desktop_presence_enabled`, `mood_ring_enabled`, `mood_ring_light_id`, `mood_calibration_bias`, `vibe_daily_cost_cap_usd`, `pending_arrival_vibe`) — master kill switch + sub-toggles for the AI Personality Layer, plus VibeRouter daily cost cap and one-shot staged arrival command (spec: `docs/PERSONALITY_LAYER.md`).
- `mood_calibration_nudge_state` — `{last_nudge_at_utc, last_nudge_bucket}`; `CalibrationNudgeService` cross-bucket rate-limit (≥4h between nudges), survives restart so a deploy mid-day doesn't reset the gate.
- `gameday_playoff_state` — cached playoff/standings context; refreshed by the `playoff_state_refresh` ScheduledTask (Tue 06:00 in-season), read at boot (spec: `docs/GAMEDAY_SPEC.md`).
- `gameday_team_form` — recent Colts form/record context the `CelebrationOrchestrator` folds into TTS line selection (spec: `docs/GAMEDAY_SPEC.md`).

**living_room_decision_records** — Shadow living-room explainability
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| evaluated_at | DateTime | UTC evaluation/checkpoint time, indexed |
| behavior | String(100) | Shadow behavior identifier |
| outcome | String(30) | eligible, degraded_skip, or safe_fallback |
| reason_codes | JSON | Stable blocking/veto reason-code list |
| snapshot_version | String(80) | living_room_capability_snapshot.v1 |
| snapshot | JSON | Exact typed capability snapshot |
| decision | JSON | Exact living_room_decision_context.v1 result |
| semantic_fingerprint | String(64) | Timestamp/age-insensitive SHA-256 dedup key |

Rows are written on semantic change plus one unchanged checkpoint every 15
minutes, bounded by the existing 90-day retention_sweep. No backfill is
required; startup Base.metadata.create_all creates the additive table after
deployment. This code has not yet been deployed.

**scenes** — User-created light presets
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| name | String(100) | Unique scene name |
| light_states | JSON | Per-light state objects (supports hue/sat/bri and ct) |
| category | String(50) | Scene category: custom, functional, cozy, moody, vibrant, nature, entertainment, social |
| effect | String(50) | Optional paired Hue effect (candle, fire, glisten, etc.) |
| created_at | DateTime | UTC |

**mode_playlists** — Activity mode → Sonos favorite mapping
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| mode | String(50) | gaming, working, watching, social, relax, cooking |
| favorite_title | String(200) | Sonos favorite name |
| vibe | String(50) | Single vibe tag: energetic, focus, mellow, background, hype |
| vibe_tags | JSON | Array of vibe descriptors e.g. `["high energy", "electronic", "instrumental"]` |
| auto_play | Boolean | Auto-start on mode change |
| priority | Integer | Playback priority — higher wins when multiple favorites match a vibe (default 0) |
| created_at | DateTime | UTC |

**music_artists** — Library import data
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| name | String(200) | Unique artist name |
| genres | JSON | Array of genre tags |
| play_count | Integer | From Apple Music library |
| track_count | Integer | Tracks in library |
| rating_avg | Float | User rating average |
| source | String(20) | "import" or "discovery" |
| similar_artists | JSON | Array of similar artist names |
| similar_fetched_at | DateTime | Last.fm sync timestamp |
| created_at | DateTime | UTC |

**taste_profile** — Aggregated music profile (singleton)
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| genre_distribution | JSON | Genre → percentage mapping |
| top_artists | JSON | Top N artists by play count |
| mode_genre_map | JSON | Mode → genre list mapping |
| import_track_count | Integer | Total tracks imported |
| import_artist_count | Integer | Total unique artists |
| last_import_at | DateTime | Last library import |
| created_at | DateTime | UTC |

**recommendations** — Music recommendations
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| artist_name | String(200) | Artist |
| track_name | String(300) | Nullable |
| album_name | String(300) | Nullable |
| preview_url | String(500) | iTunes 30s preview |
| artwork_url | String(500) | Album artwork |
| itunes_url | String(500) | iTunes link |
| source_mode | String(50) | Mode this rec is for |
| reason | String(500) | Why recommended |
| score | Float | Confidence score |
| status | String(20) | pending, liked, dismissed |
| created_at | DateTime | UTC |

**recommendation_feedback** — User feedback on recs
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| recommendation_id | Integer | FK → recommendations.id |
| action | String(20) | "liked" or "dismissed" |
| created_at | DateTime | UTC |

**activity_events** — Mode transition log (learning input)
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| timestamp | DateTime | UTC, indexed — when the transition was logged |
| mode | String(50) | Mode that was activated |
| previous_mode | String(50) | Mode before transition |
| source | String(30) | What triggered: time, process, ambient, manual, alexa, learned |
| duration_seconds | Integer | Filled in when the *next* event arrives |
| zone | String(20) | **Latitude CameraService enrichment only** at the moment of the transition: current live values are `couch`/null. `EventLogger._snapshot_camera_state()` reads `camera_service.zone` directly, not `PresenceFusion`, so current Desktop `desk`/`bed` localization is **not** written into this column. Historical rows from the former Latitude bedroom placement may show `desk`/`bed`; older backfills may also reflect nearby camera decision history. |
| posture | String(20) | **Latitude CameraService enrichment only.** Couch posture is currently suppressed upstream because there is no approved Couch-posture consumer, so new live rows are normally null. The current Desktop Bed classifier intentionally does not infer Bed posture and is not read by this EventLogger field. Historical rows may retain `upright`/`reclined`. |
| audio_class | String(40) | YAMNet top class from the most recent `audio_ml` `ml_decisions` row within ±60s (`silence`/`speech_single`/`speech_multiple`/`music`/`mechanical_noise`/`doorbell`/`game_audio`/null). |
| lux | Float | Camera EMA lux at the moment of the transition. Backfill source = `ambient_lux` from the same camera frame; live writes use `camera_service.ema_lux`. |

**light_adjustments** — Manual light change log
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| light_id | String(10) | Which light |
| trigger | String(20) | manual, automation, scene, override |
| on | Boolean | Nullable |
| bri | Integer | Nullable |
| hue | Integer | Nullable |
| sat | Integer | Nullable |
| mode_at_time | String(50) | Active mode when change happened |
| weather_class | String(20) | Nullable — resolved at log time via `EventLogger._resolve_weather_class()`. Values: `clear`/`clouds`/`rain`/`thunderstorm`/`snow`/`golden_hour`. NULL on pre-migration rows; `LightingPreferenceLearner.recalculate` folds NULL → `any` bucket. Added 2026-05-18. |
| created_at | DateTime | UTC |

**sonos_playback_events** — Playback session log
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| artist | String(200) | Nullable |
| track | String(300) | Nullable |
| favorite_title | String(200) | Nullable — which favorite was playing |
| event_type | String(30) | play, pause, skip, volume, auto_play, owned_retained, suggestion |
| triggered_by | String(30) | manual, auto, owned_session, suggestion_accepted |
| mode_at_time | String(50) | Active mode when playback started |
| started_at | DateTime | UTC |
| ended_at | DateTime | UTC, nullable |
| duration_seconds | Integer | Computed on end |
| skipped | Boolean | Was track skipped before finishing |
| weather_class | String(20) | Nullable — Phase B (2026-05-12). Weather class at log time (thunderstorm/rain/snow/clouds/golden_hour/clear/any). Used by bandit nightly retrain to rebuild weather-aware arms. None on pre-migration rows |
| session_id | String(64) | Nullable — #275 exact HomeHub-owned playback session identity; for MusicMapper auto-play this is the shared #274 lease id. Historical/unscoped rows remain NULL. |
| ownership_lease_id | String(64) | Nullable — exact shared-audio lease that authorized the scoped playback event; must match the session origin for passive learning. |

### Additional Live Tables (Phase 3 + ML)

**mode_scene_overrides** — Maps mode+time to a Hue scene, overriding default ACTIVITY_LIGHT_STATES
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| mode | String(50) | Activity mode (gaming, working, etc.) |
| time_period | String(20) | day, evening, or night |
| scene_id | String(200) | Preset name or bridge UUID |
| scene_source | String(20) | "preset" or "bridge" |
| scene_name | String(200) | Display name |
| created_at | DateTime | UTC |

**learned_rules** — Frequency-based rules learned from activity event patterns
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| day_of_week | Integer | 0=Monday, 6=Sunday |
| hour | Integer | 0-23, local time (Indiana) |
| predicted_mode | String(50) | Mode to suggest (gaming, working, etc.) |
| confidence | Float | 0.0-1.0, percentage of events matching this mode at this slot |
| sample_count | Integer | Total events at this time slot |
| enabled | Boolean | User can disable individual rules |
| created_at | DateTime | UTC |
| updated_at | DateTime | UTC |

UniqueConstraint on (day_of_week, hour). Rules regenerated every 6 hours from 30 days of activity_events. Minimum thresholds: 70% confidence, 3 samples. Idle is excluded as a prediction target ("you're usually idle" isn't a useful nudge).

**rule_suggestions** — Persistent record of every rule-suggestion fire (Phase 3c.2) and brightness-preference candidates (2026-05-18)
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| rule_id | Integer | Nullable FK → learned_rules.id, no CASCADE (history outlives rule deletion). NULL for `kind='brightness'` rows — those have no `LearnedRule` backing them. |
| fired_at | DateTime | UTC, indexed |
| predicted_mode | String(50) | Captured at fire time |
| confidence | Float | 0.0-1.0, captured at fire time |
| sample_count | Integer | Captured at fire time |
| current_mode_at_fire | String(50) | Nullable — typically `idle` (today's only gate) |
| status | String(20) | `pending`, `accepted`, `dismissed`, `expired`, `superseded` |
| resolved_at | DateTime | Nullable, UTC; set on status transition out of `pending` |
| resolved_source | String(100) | `user_accept:<remote-ip>`, `user_dismiss:<remote-ip>`, `auto_expire`, `superseded_by:<new_id>` |
| kind | String(20) | `mode` (default, legacy rule-engine nudge) or `brightness` (LightingLearner scanner candidate). Added 2026-05-18. |
| payload | Text | Nullable. For `kind='brightness'`: `{light_id, mode, period, weather_class, suggested_bri, suggested_multiplier, sample_count, distinct_days}` plus optional room/zone target fields. NULL on `kind='mode'` rows. |

Composite index on (status, fired_at) for "latest pending" lookup + history queries. Pending rows older than 60min are auto-expired on the 60s automation tick. Boot-time `restore_pending_on_boot()` re-broadcasts an unresolved pending suggestion so a deploy mid-banner doesn't drop the kiosk's Home card.

**ml_decisions** — ML decision log (every mode decision with reasoning)
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| timestamp | DateTime | UTC, indexed |
| predicted_mode | String(50) | Mode the system chose |
| actual_mode | String(50) | Nullable, backfilled on next mode change |
| applied | Boolean | Whether the prediction was acted upon |
| confidence | Float | Nullable, prediction confidence |
| decision_source | String(30) | One of: `fusion`, `ml`, `rule_engine`, `process`, `camera`, `audio_ml`, `lighting_learner`, `zone_posture_rule` (dormant since 2026-05-27 — historical rows only), `manual` |
| factors | JSON | Nullable, reasoning chain for explainability |
| quarantined | Boolean | Defaults to false. Retain untrusted decisions for review and exclude them from trust-filtered learning. |

**ml_metrics** — Daily aggregate ML performance metrics
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| date | Date | Indexed |
| metric_name | String(50) | Nightly names are `accuracy_process`, `accuracy_audio_ml`, and `accuracy_rule_engine` |
| value | Float | Metric value |
| extra | JSON | `{samples, correct, window_days}` for accuracy rows |

The `fusion_weight_tuning` task in `backend/bootstrap.py` runs at 3:30 AM.
For each eligible source with data, `MLDecisionLogger.persist_accuracy_metrics()`
replaces the row for that UTC date and metric name. Older `accuracy_camera`
rows can remain, but the current writer excludes the camera from mode accuracy.

For both tables, `init_db()` creates missing tables from `backend/models.py` before
applying migrations. SQLAlchemy supplies the timestamp and quarantine defaults
for new decisions. On older tables the upgrade adds `quarantined` with a SQLite
default of zero. The duplicate SQL creation path allows null timestamps, adds
database defaults and explicitly requests `AUTOINCREMENT` on both tables.
[Issue #29](https://github.com/agatte/home-hub/issues/29) tracks retirement of
that fallback after a separate production schema check.

**mood_samples** — AI Personality Layer (Phase A) shadow log
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| timestamp | DateTime | UTC, indexed |
| valence | Float | [-1, 1] |
| arousal | Float | [-1, 1] |
| focus | Float | [0, 1] |
| confidence | Float | Upstream face confidence at the time of extraction |
| factors | JSON | `{face_confidence, audio_arousal, top_blendshapes: [...]}`; `audio_arousal` always null in Phase A (face-only) |

Rolling 7-day retention pruned at boot from `_run_migrations`. One row per
`PERSIST_INTERVAL_S` (10s) when `emotion_enabled=true` and a confident face
is being seen.

**mood_calibration** — User self-report against detector reading
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| timestamp | DateTime | UTC, indexed |
| self_valence | Float | User-reported [-1, 1] |
| self_arousal | Float | User-reported [-1, 1] |
| self_focus | Float | User-reported [0, 1] |
| detected_valence | Float | Nullable; detector reading at submit time |
| detected_arousal | Float | Nullable |
| detected_focus | Float | Nullable |
| detected_confidence | Float | Nullable |

Persistent (no retention sweep). Per-axis bias auto-refits on POST `/api/personality/calibration`
once ≥10 rows with `detected_valence IS NOT NULL` exist; result written to
`app_settings["mood_calibration_bias"]`.

**vibe_requests** — Phase C `/api/personality/vibe` VibeRouter request log
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| timestamp | DateTime | UTC, indexed |
| transcript | String(500) | Free-form request text from Siri/iOS Shortcut, future Alexa, or API callers |
| response | JSON | Nullable; VibeRouter structured response such as `{mode, scene_id, acknowledgement, confidence, parser, staged}` |
| applied | Boolean | Whether the response was actuated |
| cache_hit | Boolean | Reserved for 24h SHA256 transcript cache; deterministic rule hits may be uncached |
| cost_usd | Float | Estimated OpenAI token cost for this plan. Local rules and cache hits cost 0 |
| latency_ms | Float | Nullable |
| source | String(50) | Caller attribution (`ios_shortcut:vibe`, `alexa:vibe`, `api`) |

Phase A created this table forward-compatibly; Phase C v1 now writes rows from `VibeRouter` for both immediate and staged-arrival requests. Current response payloads are constrained to validated modes/scenes (`{mode, scene_id, acknowledgement, confidence, parser, staged}`), not arbitrary generated light payloads. Persistent (no retention sweep) for cost auditing and request traceability.

### Future Database Tables

Not yet in `backend/models.py`. Listed here so the schema shape is decided when they land.

**routine_executions** — Routine run log
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| routine_name | String(50) | morning_routine, winddown_routine |
| status | String(20) | success, partial_failure, skipped, error |
| error_message | String(500) | Nullable |
| executed_at | DateTime | UTC |

**user_interactions** — Dashboard action log
| Column | Type | Notes |
|--------|------|-------|
| id | Integer | PK, auto-increment |
| action | String(50) | page_view, mode_override, light_tap, quick_action, etc. |
| detail | JSON | Action-specific data |
| page | String(50) | Which page/section |
| created_at | DateTime | UTC |

*(Phase 4 Game Day shipped 2026-05-07 without new DB tables — `GameDayService` is in-memory + ESPN polling, `CelebrationOrchestrator` is callback-driven. The `game_schedule` and `celebration_log` tables originally projected here weren't built. Celebration writes DO land in `light_adjustments` as of commit `34fc550` with `trigger="celebration:<key>"`, queryable via `WHERE trigger LIKE 'celebration:%'`.)*

**Data retention policy:** Per-table rolling window enforced by the nightly `retention_sweep` ScheduledTask (03:00). `activity_events`, `light_adjustments`, `sonos_playback_events`, and `scene_activations` are pruned at **90 days**. `ml_decisions` is pruned at **21 days** — it logs ~75k rows/day (one shadow row per fusion lane per poll) and would reach ~4.6 GB at 90 days; the 21-day window still covers the 14-day span the fusion weight-tuner reads. Older data aggregation into daily/weekly summaries is deferred (`event_summaries` table not yet built — target state, not current).

### WebSocket Protocol

**Endpoint:** `ws://host:8000/ws`

All messages are JSON with `type` + `data` fields.

#### Server → Client

| Type | Trigger | Data |
|------|---------|------|
| `connection_status` | On connect | `{hue: bool, sonos: bool, build_id: str}` |
| `mode_update` | On connect + mode change | `{mode, source, manual_override, time_period}` |
| `light_update` | Polling detects change | `{light_id, name, on, bri, hue, sat, ct, colormode, reachable}` |
| `sonos_update` | Polling detects change | `{state, track, artist, album, art_url, volume, mute}` |
| `music_auto_played` | Auto-play triggered | `{mode, title}` |
| `music_suggestion` | Sonos busy, playlist available | `{mode, title, message}` |
| `mode_suggestion` | Rule engine nudge (idle + rule matches) | `{rule_id, predicted_mode, confidence, sample_count, message}` |
| `mode_suggestion_dismissed` | User dismissed nudge | `{}` |
| `brightness_suggestion` | LightingLearner scanner emits a weather-aware brightness candidate only while the matching mode/period/weather/zone context is active; scanner requires at least 5 collapsed manual adjustment moments across at least 3 local days | `{id, kind, payload: {light_id, mode, period, weather_class, suggested_bri, suggested_multiplier, sample_count, distinct_days}, status, fired_at, confidence, sample_count}` |
| `brightness_suggestion_dismissed` | Brightness suggestion resolved (accepted or dismissed) — optimistic dismiss so all open dashboards drop the card together | `{id}` |
| `notification` | Routine notices require an eligible mode change. A relative brightness change of at least 15% can add an explanation. Operational alerts and suggestions have separate rules below. The Windows toast consumes the broadcast. A configured phone channel receives a separate request. Optional `actions[]` describes suggestion buttons. | `{title, subtitle, factors[{lane, label, value, impact}], output_delta, mode_changed, brightness_shifted, old_mode, new_mode, timestamp, correlation_id, actions?[{label, url, method, headers}], suggestion_id?, kind?}` |

`build_id` is the short git SHA of the running backend, computed once at startup. The frontend stashes the first one it sees per page session and reloads `window.location` if a later `connection_status` (after a WS reconnect, e.g. post-deploy) reports a different value. This is what makes the kiosk dashboard auto-refresh after `scripts/deploy.sh` instead of needing a manual F5.

#### Client → Server

| Type | Data |
|------|------|
| `light_command` | `{light_id, on?, bri?, hue?, sat?, transitiontime?}` |
| `sonos_command` | `{action: play\|pause\|next\|previous\|volume, volume?}` |

#### Future Message Types

**Server → Client (new):**

| Type | Trigger | Data |
|------|---------|------|
| ~~`learning_nudge`~~ | Shipped as `mode_suggestion` above | — |
| `alexa_command` | Voice command received | `{command, source: "alexa:<intent>", result}` |
| `game_update` | ESPN poll detects change | `{score_home, score_away, quarter, clock, possession, down, distance}` |
| `celebration` | Scoring play detected | `{play_type: "touchdown"\|"field_goal"\|"big_play"\|"turnover", description}` |
| `game_status` | Game state change | `{status: "upcoming"\|"active"\|"halftime"\|"final", opponent, kickoff_time}` |
| `widget_data` | External app status update | `{app: "plant"\|"bar", data: {...}}` |
| `animation_trigger` | Backend triggers a visual event | `{animation: "celebration_burst"\|"mode_transition", params: {...}}` |

**Client → Server (new):**

| Type | Data |
|------|------|
| `quick_action` | `{action: "movie_night"\|"bedtime"\|"leaving"\|"game_day"}` |
| `nudge_response` | `{nudge_id, accepted: bool}` |
| `interaction_log` | `{action, detail, page}` — for learning system |

### API Routes

**Prefix:** All REST endpoints use `/api/` (flat, no versioning — single client, single developer). Health at `/health` (no prefix).

#### System

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | System status, `build_id` (running SHA), device connectivity, circuit breakers, ML predictor health, heartbeat tasks, scheduler tasks (cron-style: `retention_sweep`, `fusion_weight_tuning`, `predictor_auto_demote_check`, `journal_nightly`, `morning_routine`, `winddown_routine`, `sunrise_ramp`, `ml_nightly_training` with `last_run`, `last_status`, `last_error`), event logger drops, WebSocket client count |

#### Lights — `/api/lights/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/lights` | The fixed light inventory |
| GET | `/api/lights/{id}` | Single light state |
| PUT | `/api/lights/{id}` | Set light state (`on, bri, hue, sat, ct, transitiontime`) |
| POST | `/api/lights/all` | Per-light results for the fixed inventory. A pure Off with optional transition also includes a linked Bedroom Gradient. |
| GET | `/api/lighting/fixtures` | Direct owner discovery and observed state. Pairing, listing and refreshing make no light changes. |
| PUT | `/api/lighting/fixtures/bedroom-gradient` | Link or unlink one eligible fixture by the returned opaque token. No Bridge write. |
| PUT | `/api/lighting/fixtures/bedroom-gradient/state` | Power, level, one color, a multi-stop gradient or explicit release of the manual hold. Requires the current owner session and binding. |

#### Scenes & Effects — `/api/scenes/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/scenes` | List all scenes (curated presets + custom + bridge native) |
| POST | `/api/scenes/{id}/activate` | Activate scene (routes curated, custom, or bridge by ID) |
| POST | `/api/scenes/custom` | Create custom scene |
| GET | `/api/scenes/custom` | List custom scenes |
| PUT | `/api/scenes/custom/{id}` | Update custom scene |
| DELETE | `/api/scenes/custom/{id}` | Delete custom scene |
| GET | `/api/scenes/effects` | List available dynamic effects |
| POST | `/api/scenes/effects/{name}` | Apply effect to all lights |
| POST | `/api/scenes/effects/{name}/light/{id}` | Apply effect to single light |

#### Automation — `/api/automation/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/automation/camera-sleep` | Uncached camera stop flag. Windows closes on Sleep notifications and polls this local endpoint as a fallback. Only a fresh awake response permits capture. Update the server first. |
| GET | `/api/automation/status` | Current mode, source, override state, `time_period` (day/evening/night/late_night) |
| GET | `/api/automation/config` | Automation toggles |
| PUT | `/api/automation/config` | Update automation config |
| GET | `/api/automation/schedule` | Time-based schedule (weekday/weekend) |
| PUT | `/api/automation/schedule` | Update schedule |
| GET | `/api/automation/mode-brightness` | Per-mode brightness multipliers |
| PUT | `/api/automation/mode-brightness` | Update multipliers |
| GET | `/api/automation/mode-volume` | Per-mode Sonos volume curves (defaults + persisted overrides) |
| PUT | `/api/automation/mode-volume` | Update per-mode volume curves (`{mode: {day, evening, night, fade_duration_s}}`) |
| POST | `/api/automation/activity` | Report activity (`{mode, source}`) |
| POST | `/api/automation/override` | Manual mode override |

The authenticated automation router also exposes read-only
GET /api/automation/living-room-context and
GET /api/automation/living-room-context/history?limit=50 (accepted range
1–100). The current endpoint returns the exact already-evaluated snapshot and
decision plus evaluator age and recorder health. GET /api/automation/pipeline
includes the same current envelope. /health includes a non-sensitive gate
summary; ordinary absence, stale evidence, away, DND, sleeping, and ownership
vetoes do not degrade backend health. Only evaluator or recorder malfunction
contributes degradation.

#### Sonos — `/api/sonos/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/sonos/status` | Current playback state |
| GET | `/api/sonos/ownership` | Read-only #274 ownership registry diagnostics: version/generation, active leases, last manual invalidation |
| POST | `/api/sonos/play` | Resume playback |
| POST | `/api/sonos/smart-play` | Resume if track loaded, else play first favorite (used by Alexa `PlayMusicIntent`) |
| POST | `/api/sonos/pause` | Pause playback |
| POST | `/api/sonos/next` | Next track |
| POST | `/api/sonos/previous` | Previous track |
| POST | `/api/sonos/volume` | Set volume (`{volume: 0-100}`) |
| POST | `/api/sonos/tts` | Text-to-speech (`{text, volume?}`) |
| GET | `/api/sonos/favorites` | List Sonos favorites |
| POST | `/api/sonos/favorites/{title}/play` | Play favorite by name |
| GET | `/api/sonos/queue` | **(future)** Current play queue |
| POST | `/api/sonos/queue/reorder` | **(future)** Reorder queue items |

#### Music — `/api/music/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/music/mode-playlists` | All mode→vibe mappings + favorites |
| PUT | `/api/music/mode-playlists/{mode}` | Set mapping (`{favorite_title, auto_play, vibe_tags}`) |
| DELETE | `/api/music/mode-playlists/{mode}` | Remove mapping |
| POST | `/api/music/search` | Direct owner, 30/min. Submit `kind` (song, artist, album, playlist) and `term` up to 120 characters. Only playlist accepts a blank term. |
| POST | `/api/music/search/tracks` | Direct owner, 30/min. Submit the result token and zero-based album or artist index for a new song list. Direct catalog operations share an 18-call/min budget across clients, including lookups before Play. |
| POST | `/api/music/search/play` | Direct owner, 20/hour. Redeem one visible result by token and index or the verified `group` on a song list. No caller-supplied URI. |
| POST | `/api/music/import` | Optional Apple Music XML for taste analysis (multipart) |
| GET | `/api/music/profile` | Taste profile |
| GET | `/api/music/catalog/status` | Read-only provider/playback capability; Apple Music ShareLink reports no second credential required plus `queue_test_required` vs household-scoped `live_verified`, and remains non-actuating |
| GET | `/api/music/assisted-playback/status` | Explicit-only assisted authority/capability; no actuation |
| POST | `/api/music/assisted-playback` | Strict-auth explicit exact approved/proven Apple track request keyed by durable `client_event_id`; full lifecycle/ownership/trust re-check plus post-enqueue pre-play guard |
| GET | `/api/music/recommendations?mode=` | Get pending recommendations |
| POST | `/api/music/recommendations/generate?mode=` | Generate new recs |
| POST | `/api/music/recommendations/{id}/feedback` | Like/dismiss (`{action}`) |
| GET | `/api/music/bandit-status` | Music bandit arm landscape — arm counts + top picks grouped by `(mode, weather_class)` (Phase B, 2026-05-12) |

#### Weather — `/api/weather/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/weather` | Current weather conditions (cached 5 min from NWS API) |
| GET | `/api/weather/alerts` | Active NWS severe weather alerts for the configured home point |

#### Routines — `/api/routines/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/routines` | All routine configs |
| PUT | `/api/routines/morning/config` | Update morning config |
| PUT | `/api/routines/winddown/config` | Update winddown config |
| POST | `/api/routines/morning/test` | Test morning routine |
| POST | `/api/routines/winddown/test` | Test winddown routine |
| POST | `/api/routines/morning/toggle` | Toggle morning on/off |

#### Quick Actions — `/api/actions/` **(future)**

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/actions` | List available quick actions |
| POST | `/api/actions/{name}/execute` | Execute quick action (movie_night, bedtime, leaving, game_day) |
| PUT | `/api/actions/{name}` | Configure what a quick action does (mode + lights + music combo) |

#### Learning — `/api/learning/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/learning/status` | ML model health, lighting learner + behavioral predictor status |
| GET | `/api/learning/decisions` | Recent ML decisions with reasoning (`?limit=20`) |
| GET | `/api/learning/accuracy` | Prediction accuracy over time window (`?days=7`) |
| GET | `/api/learning/override-rate` | User override rate (7d + 30d). Primary Phase 3 autonomy gate metric (<2/day, 30d). `?window_minutes=5` tunes the "override" window |
| GET | `/api/learning/compare` | A/B accuracy of fusion vs rule-engine vs process-priority on the same backfilled row set (`?days=14`) |
| GET | `/api/learning/lighting` | Current learned lighting preferences |
| POST | `/api/learning/lighting/recalculate` | Trigger immediate lighting preference recalculation |
| GET | `/api/learning/predictor` | Behavioral predictor detailed status |
| POST | `/api/learning/predictor/promote` | Promote predictor from shadow to active |
| POST | `/api/learning/predictor/demote` | Demote predictor back to shadow mode |
| POST | `/api/learning/retrain` | Trigger immediate retrain of all ML models |
| POST | `/api/learning/retune-weights` | Manually trigger the fusion weight-tuning job (normally 3:30 AM cron) |
| DELETE | `/api/learning/reset` | Wipe all ML models and decision/metric tables |

#### Remediation — `/api/remediation/`

Bounded auto-remediation for the source-trust watchdog (camera lux decoupling etc.). Propose-only unless `REMEDIATION_AUTONOMOUS=true`; the `homehub-remediator` agent drives it via the MCP `remediate`/`get_remediation_status` tools. Autonomous dispatch requires a committed `remediation_log` reservation. Pending, executed and failed attempts count toward both limits. A missed completion can leave an attempt pending. The response reports `audit_confirmed` separately from the handler result. The `RemediationStatusCard` (Settings → Learning) polls `/status`. Proposals respect DND (push suppressed, audit row still written). Full design: memory `project_source_trust_watchdog`.

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/remediation/status` | Mode badge (propose-only / autonomous / disabled), attempts and confirmed executions in the last 24 hours, ceiling, recent history and result badges. Unavailable counts or history are null |
| POST | `/api/remediation/action` | Execute (or propose) one whitelisted fix — recover camera, recalibrate lux, set source trust, clear stuck override/DND. API-key gated; 1800s per-action cooldown |

#### Events — `/api/events/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/events/summary` | Aggregated stats across all event tables (mode counts, light/sonos/scene breakdown) |
| GET | `/api/events/activity` | Paginated activity history with mode/source filters |
| GET | `/api/events/patterns` | Time-based pattern analysis (dominant mode by hour, day+hour, override rate) |
| GET | `/api/events/timeline` | Chronological mode timeline for visualization |
| GET | `/api/events/lights` | Light adjustment history with light_id/trigger filters |
| GET | `/api/events/sonos` | Sonos event history with event_type filter |

#### Rules — `/api/rules/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/rules/` | List all learned rules |
| GET | `/api/rules/status` | Engine status + latest pending suggestion (DB-backed) |
| GET | `/api/rules/suggestions?status=&limit=` | Recent rule-suggestion fires (history), newest first, limit ≤ 200 |
| POST | `/api/rules/regenerate` | Force rule regeneration from event data |
| PATCH | `/api/rules/{id}` | Enable/disable a learned rule |
| DELETE | `/api/rules/{id}` | Delete a learned rule |
| POST | `/api/rules/suggestion/accept` | Accept latest pending suggestion → set_manual_override. Returns 410 Gone when the row was auto-expired/superseded between WS broadcast and click (UI dismisses silently) |
| POST | `/api/rules/suggestion/dismiss` | Dismiss latest pending suggestion (idempotent; 200 on no-op) |
| POST | `/api/rules/brightness-suggestion/accept/{id}` | Accept a brightness suggestion by id only if the live context still matches → immediately applies target brightness, calls `LightingPreferenceLearner.write_learned_pref` for the bucket in `payload`, and broadcasts `brightness_suggestion_dismissed`. Returns 410 Gone when the row was auto-expired/superseded or the context no longer matches. |
| POST | `/api/rules/brightness-suggestion/dismiss/{id}` | Dismiss a brightness suggestion by id (idempotent; 200 on no-op). Broadcasts `brightness_suggestion_dismissed`. |

#### Camera — `/api/camera/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/camera/status` | Latitude camera status: enabled/paused, last detection, `detection_source` (`yolo` when promoted; legacy `face`/`pose` when authority is disabled), confidence, `presence_authority_ready`, YOLO enabled/init diagnostics, Latitude `zone` (`couch`/None), posture/candidate state, EMA lux/baseline/multiplier/exposure; plus nested `presence` from `PresenceFusion`, including source-qualified Desktop `desk`/`bed` observations and the effective fused zone |
| GET | `/api/camera/snapshot?annotate=<bool>` | Returns a single JPEG frame from the webcam. When `annotate=true`, overlays the face bounding box, torso pose skeleton, and current lux/multiplier readout. Opt-in (requires camera enabled); never persists frames to disk |
| POST | `/api/camera/enable` | Toggle camera on/off (`{enabled: bool}`); persists to `camera_enabled` setting |
| POST | `/api/camera/calibrate` | Latitude only. Sit on the couch for ~20 seconds in comfortable light before calibrating. V4L2 verifies manual mode and absolute exposure in 100 µs units before saving `exposure_units=v4l2_100us` and measured `baseline_lux` in `lux_calibration_config`. Recheck on startup, wake and recovery. Untagged legacy settings require a fresh calibration on V4L2. Until verified the multiplier stays neutral. |
| POST | `/api/camera/observation` | Ingest one `PresenceReading` from an off-host source (desktop pc_agent, ~2s cadence) → `PresenceFusion.on_observation`. Validates `source` against `KNOWN_SOURCES`; best-effort (drops silently pre-init). Client `captured_at` is **clamped to server now** when >2s in the future (`clamp_client_timestamp`, added 2026-06-07 after a fast desktop CMOS clock wedged the lane) — journal warning `clamped future timestamp` means the agent's clock is skewed |
| POST | `/api/camera/desktop/lux` | Ingest one ambient-lux sample (`{ambient_lux, captured_at?}`) from the desktop bedroom webcam (D4). Best-effort; drops silently if the channel isn't initialized. Called ~every 25s by `emotion_capture.py` after a brief fixed-exposure sample; auto exposure is restored and verified on the same handle, with reopen only on recovery failure. A reopened handle must pass the two-frame auto-exposure recovery gate before Desktop presence inference resumes; dark recovery is capped at one additional recycle and otherwise abstains. `captured_at` server-clamped like `/observation` |
| GET | `/api/camera/desktop/lux` | Bedroom lux channel snapshot — `{ema_lux, baseline_lux, calibrated, last_update}` from `app.state.bedroom_lux` |
| POST | `/api/camera/desktop/lux/calibrate/request` | Flag a bedroom-lux calibration run for the desktop agent (persists `desktop_lux_calibrate_requested`). Agent picks it up on its next 30s settings poll and runs the exposure search |
| GET | `/api/camera/desktop/lux/calibrate/pending` | Polled by the desktop agent — `{pending: bool}` so it knows when to run calibration |
| GET | `/api/camera/desktop/lux/calibration` | Return persisted `desktop_lux_calibration_config` `{exposure, baseline_lux, target_lux, calibrated_at}` — agent loads `exposure` for each brief fixed-exposure sample |
| POST | `/api/camera/desktop/lux/calibration` | Persist a calibration result (`{exposure, baseline_lux, target_lux?}`); applies baseline immediately to the live `LuxChannel` and clears the pending flag |

#### Guest — `/api/guest/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/guest/wifi` | Returns `{configured, ssid, password, security, qr_payload}` or `{configured: false}` when env vars unset. `qr_payload` is the standard `WIFI:T:<security>;S:<ssid>;P:<password>;H:false;;` URI consumed by `qrcode.toDataURL()`. Credentials live in `.env` as `GUEST_WIFI_SSID` / `GUEST_WIFI_PASSWORD` / `GUEST_WIFI_SECURITY` (default `WPA`); the route escapes `\;,":` per the WiFi-URI spec. Read-only; no auth — the LAN already gates this |
| GET | `/api/guest/scenes` | Lists the 6 safelisted party scenes (`party|neon|miami|arcade|aurora|sunset`) with their `display_name` + per-light states pulled straight from `SCENE_PRESETS` so the frontend can render a 4-dot color preview via `lightStateToCSS` (no Python-side color math). Single source of truth for the picker; missing keys silently filtered |
| POST | `/api/guest/scene/{name}` | Activates the curated preset mapped to `name` via `GUEST_SCENE_WHITELIST` (party→house_party, neon→neon_tokyo, miami→miami_vice, arcade→arcade, aurora→northern_lights, sunset→sunset_strip). Uses `_activate_scene_safely` from `routes/scenes.py`. Requests a guest hold (party→social, others→relax). A scene can land with `status="partial"` and `hold_applied=false` if the engine does not confirm that hold. Global 15s scene-cooldown returns 429 with `Retry-After`; 400 on unknown name; 503 on disconnected Hue bridge. RFC1918 LAN bypass keeps writes auth-free for visitors |
| GET | `/api/guest/vibes` | Lists the 3 music tiles (`hype|singalong|throwback`) with their friendly labels + currently-resolved Sonos favorite title (read via `_resolve_vibe_mapping` which merges `app_settings["guest_vibe_playlists"]` over `GUEST_VIBE_DEFAULTS`). Frontend renders these on the Vibe page below "Set the Mood" |
| POST | `/api/guest/vibe/{name}` | Switches Sonos to the favorite mapped to this vibe via `SonosService.play_favorite` (case-insensitive title match). Requests a `social` guest hold. The response reports `hold_applied` separately from playback and returns `status="partial"` if the hold is unconfirmed. Independent 15s vibe-cooldown (separate from scene cooldown — lights and music are unrelated controls). 400 on unknown name; 502 if the favorite isn't found on the speaker; 503 on disconnected Sonos |
| POST | `/api/guest/scene/{name}/reset` | Re-applies the baseline preset for an already-active guest scene via `_activate_scene_safely`, stopping any v2 effect overlay first. Skips the 15s scene-cooldown — this isn't a new pick. Used by the frontend's "Reset" button to undo guest tuning (effect/kitchen/brightness) without changing the scene |
| POST | `/api/guest/effect/{name}` | Layer a v2 effect overlay on the active scene (`name ∈ {candle, sparkle, stop}`). All-lights only; calls `hue_v2.set_effect_all` (or `stop_effect_all` for `stop`). Bypasses `EffectManager` so the engine's reconciliation state lags — that's the established guest-route pattern. 3s cooldown returns 429+`Retry-After`; mutual exclusivity is enforced client-side. Frontend's `+Candle` / `+Sparkle` chips |
| POST | `/api/guest/brightness/{direction}` | Bumps every on-light's brightness ±10% multiplicatively (`max(20, round(current × 0.10))` floor for perceptibility). Clamped to `min(254, floor(254 × mode_brightness_config[current_mode]))`. Off-lights skipped — guests can't turn lights on via this knob. Stamps `_manual_light_overrides` so engine reconciliation respects the change. 0.8s throttle returns 429. Only confirmed changes enter `updated` and acquire a manual hold. Off, unavailable and already limited lights can leave `updated` empty. Rejected writes appear in `failed` with partial success or return HTTP 502 when none succeed |
| POST | `/api/guest/handback` | Clears any guest-set manual override and returns to host automation via `automation.clear_override(source="guest_handback")`. No cooldown — pressing twice is a harmless no-op on an already-cleared override. The source tag distinguishes "guest pressed Hand It Back" from `source=api:<LAN-IP>` (host kiosk Auto button) in journalctl |
| POST | `/api/guest/toast` | Speaks a guest-submitted toast (`message ≤120 chars` + optional `name ≤30 chars`) through Sonos with a sparkle flourish. Composes `"From {name}: {message}"` if name provided. Wraps `TTSService.speak` (which already duck-and-resumes Sonos); starts sparkle before speak, stops it in `finally`. Trust-the-room v1: no profanity filter, no host-approval gate — just 60s global cooldown and the length cap. 422 on Pydantic validation; 429 with `Retry-After` on cooldown; 503 if TTS or Sonos can't run. Edge case: if a guest had +Sparkle as a scene overlay before the toast, the post-toast stop will end their overlay (re-tap +Sparkle to restore) |

#### Game Day — `/api/gameday/` **(shipped 2026-05-07)**

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/gameday/state` | Current `GameDayState` snapshot or `{"status": "no-game"}` |
| GET | `/api/gameday/schedule` | Next 5 scheduled / in-progress Colts games |
| POST | `/api/gameday/test/{event}` | Auth-gated. Fires a synthetic `PlayEvent` through `register_on_play_event` subscribers — exercises the full pipeline (orchestrator → lights + TTS + WS). `event ∈ {touchdown, field_goal, kickoff, end_of_game_win, end_of_game_loss}` |

WS broadcasts: `gameday_state` (every poll cycle when there's an active game), `gameday_play` (per new scoring play), `gameday_celebration` (when CelebrationOrchestrator fires a sequence). Mode-flip auto-fires at T-30 pre-kickoff via `automation.set_manual_override("gameday", source="gameday:auto")`; T+30 post-game auto-clear conditional on `automation.override_source` still being `gameday:auto` (skips if user overrode mid-game). Originally projected `/status`, `/mode`, `/celebrations`, `/config` endpoints weren't needed — mode flips ride the standard `/api/automation/override`, celebration history is journalctl-only (see retention note above), config is hardcoded in `CelebrationOrchestrator.SEQUENCES`.

#### Personality — `/api/personality/` **(Phase A live 2026-05-18)**

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/personality/mood/current` | Live mood vector `{valence, arousal, focus, confidence, ts, factors, preview_hsv}`; returns `{vector: null, reason}` when stale, disabled, or no fresh face |
| GET | `/api/personality/mood/history?hours=N` | Up to 168h (7-day) of `mood_samples` rows for plotting; capped at the rolling-retention window |
| POST | `/api/personality/calibration` | Submit self-report `{self_valence, self_arousal, self_focus, detected_*}`. Triggers `_maybe_refit_bias` — at ≥10 paired samples writes `mood_calibration_bias` to app_settings (per-axis mean(self - detected), clamped) |
| GET | `/api/personality/calibration/history?limit=N` | Self-report rows newest-first, limit ≤ 500 |
| GET | `/api/personality/settings` | All five sub-toggles + current `calibration_bias` (read-only snapshot) |
| POST | `/api/personality/settings` | Partial-update any of `personality_enabled`, `emotion_enabled`, `mood_ring_enabled`, `mood_ring_light_id`. Flipping `emotion_enabled` calls `EmotionService.set_enabled(...)` which lazy-loads FaceLandmarker on first true-flip |
| POST | `/api/personality/blendshape` | Ingest a desktop-captured FaceLandmarker reading (`{blendshapes: dict[str,float], face_confidence, source, timestamp?}`) → `EmotionService.on_blendshape` (GH#64, shipped 2026-05-18). Validates per-value [0,1] bounds; client `timestamp` clamped to server now when >2s in the future (`clamp_client_timestamp` — see `/api/camera/observation`) |
| POST | `/api/personality/vibe` | Natural-language vibe request `{transcript, timing}`. `timing="arrival_if_away"` applies immediately when home or stages to `app_settings.pending_arrival_vibe` while away; after a geofence-arrive event, `AwayManager._on_arrive()` applies and clears the staged vibe. Trusted camera observations reconcile occupancy through `AwayManager`; `AutomationEngine.signal_presence(...)` remains the runtime suppression-release mechanism behind accepted lifecycle decisions. Deterministic rules map common phrases to existing modes/curated scenes first; optional OpenAI fallback is restricted to [validated lighting intents](PERSONALITY_LAYER.md#lighting-intent-provider). Tunnel callers require both `X-API-Key` and `X-Skill-Token`; iOS Shortcut source is `X-Source: ios_shortcut:vibe` |

Backs the hidden `/personality` SvelteKit page (same hidden-from-FloatingNav pattern as `/journal`) and the Siri/iOS Shortcut `home hub vibe` text workflow. Full spec: `docs/PERSONALITY_LAYER.md`.

#### Apple Health sleep evidence - `/api/sleep/` **(Phase 1 shadow/calibration)**

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/sleep/evidence` | Authenticated batch ingest of bounded Apple Health `sleepAnalysis` stage/timing/source-revision evidence plus HealthKit deletion UUIDs. This is the only sleep-evidence path allowlisted through the public Cloudflare tunnel; tunnel callers still require `X-API-Key` + `X-Skill-Token`. Retries are UUID-idempotent. **Shadow only:** this route never changes House state or activity. |
| GET | `/api/sleep/evidence/recent?hours=N&limit=N` | Localhost-only raw calibration review with stage counts and diagnostic native-observer/network latency/freshness buckets. Deliberately absent from the public tunnel allowlist. |

Raw Apple Health calibration rows retain for 30 days from first HomeHub receipt, so retries cannot extend the privacy window. `first_client_kind` preserves whether a sample first arrived via native observer or Shortcut/manual backfill; native observer timing is tracked separately so a backfill cannot contaminate the delivery-latency measurement. Implausibly future native client clocks are flagged and excluded from latency aggregates. Full client/privacy contract: `docs/APPLE_HEALTH_SLEEP.md`.

#### Widgets — `/api/widgets/` **(future)**

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/widgets` | All registered external app widgets |
| GET | `/api/widgets/{app}/status` | Current status from external app (plant, bar) |
| PUT | `/api/widgets/{app}/config` | Widget display config (polling URL, refresh interval) |

### Service Interfaces

#### HueService
Uses the local HTTPS v1 adapter for the fixed light inventory. Polls every 0.5 s, or every 5 s when the v2 EventStream is open, and broadcasts changes via WebSocket. Whole-home power observation also checks the exact linked Bedroom Gradient endpoint.

| Method | Signature | Purpose |
|--------|-----------|---------|
| `connect` | `() → None` | Establish bridge connection |
| `get_all_lights` | `() → list[dict]` | All light states |
| `get_light` | `(light_id: str) → Optional[dict]` | Single light |
| `set_light` | `(light_id: str, state: dict) → bool` | Set light state |
| `set_all_lights` | `(state: dict) → bool` | Set all lights |
| `flash_lights` | `(hue, sat, bri, duration, flash_count) → bool` | Celebration flash |
| `poll_state_loop` | `(ws_manager) → None` | Background polling coroutine |

#### HueV2Service
Native scenes, effects and EventStream push use CLIP API v2. The fixed v1↔v2 mapping excludes new discoveries. A separate owner inventory joins current v1 and v2 reports for Bedroom Gradient. HTTPX clients use the same verified bridge identity for REST and SSE.

| Method | Signature | Purpose |
|--------|-----------|---------|
| `connect` | `() → None` | Initialize both clients, build ID mapping |
| `get_scenes` | `() → list[dict]` | List bridge scenes |
| `activate_scene` | `(scene_id: str) → bool` | Activate by UUID |
| `set_effect` | `(v1_light_id: str, effect: str) → bool` | Apply to one light |
| `set_effect_all` | `(effect: str) → bool` | Apply to every dynamically mapped bridge light (currently L1–L6) |
| `stop_effect` | `(v1_light_id: str) → bool` | Stop on one light |
| `stop_effect_all` | `() → bool` | Stop effects on every dynamically mapped bridge light (currently L1–L6) |
| `v1_to_v2_id` | `(v1_id: str) → Optional[str]` | ID conversion |
| `event_stream_loop` | `(ws_manager, hue_v1_service) → None` | SSE consumer — broadcasts on/bri changes via `light_update` at ~150ms latency, ignores color/ct events (v1 polling covers them) |

#### SonosService
UPnP control via SoCo. Polls every 2s, broadcasts changes.

| Method | Signature | Purpose |
|--------|-----------|---------|
| `discover` | `() → None` | SSDP or IP connect |
| `get_status` | `() → dict` | Playback state |
| `play/pause/next_track/previous_track` | `() → bool` | Transport controls |
| `set_volume` | `(volume: int) → bool` | 0-100 |
| `play_uri` | `(uri: str, volume?: int) → bool` | Play HTTP URL |
| `play_favorite` | `(title: str, expected_queue_evidence?: dict) → bool` | Play by name; when #274 evidence is supplied, re-check the exact neutral queue/source fingerprint immediately before destructive queue replacement |
| `get_queue_ownership_evidence` | `() → Optional[dict]` | Fresh queue/source/transport fingerprint for #274 provenance and final preflight; unavailable evidence fails closed |
| `play_apple_music_share_link` | `(provider_id: str, share_url: str, expected_queue_size?: int, before_play?: async guard) -> bool` | Low-level exact Apple Music ShareLink queue/play primitive. Requires `song:<provider_id>` canonical match, appends without changing play mode, supports a final caller-supplied pre-play authority guard, and uses a shared 3-second final UPnP budget to recheck the appended queue-object fingerprint/generation, idle transport, mute, and guarded volume immediately before positional playback. **#278 deployed/physically accepted:** expected-queue callers return success only after a bounded post-Play proof keeps the exact queue/source/track/volume ownership and observes PLAYING position advance by at least one second. Failed/aborted appends remain retained rather than risking deletion from a concurrently edited user queue. No title/URI fallback or second Apple credential. |
| `get_queue_context` | `() -> dict` | Fresh read-only play-mode/queue-size facts used by #272 ownership policy; failures return unavailable rather than guessing. |
| `get_favorites` | `() → list[dict]` | List favorites |
| `get_current_playback_snapshot` | `() → Optional[soco.snapshot.Snapshot]` | For duck-and-resume; captures even when idle; None = capture failed |
| `restore_playback` | `(snapshot: Optional[Snapshot]) → None` | Resume from snapshot (queue pos + seek + play_mode, or stream URI + metadata; parks idle transport) |

#### AutomationEngine
Core brain — combines time rules with activity detection.

| Method | Signature | Purpose |
|--------|-----------|---------|
| `report_activity` | `(mode: str, source: str, factors=None) → None` | Process activity report |
| `set_manual_override` | `(mode: str, source: str = "internal") → None` | Override (4h timeout, except `sleeping`); persists to `app_settings["override_state"]`. Wipes `_manual_light_overrides` only when `source` is user-initiated (api/manual/guest/rule_suggestion_accept); autonomous sources in `PRESERVE_PER_LIGHT_OVERRIDE_SOURCES` (winddown, late-night rescue, fusion, predictor, zone+posture rule) keep manual brightness stamps so user slider drags survive routine mode pushes |
| `clear_override` | `(source: str = "internal") → None` | Clear manual override; persists cleared state. Same preserve gate as `set_manual_override`: `timeout_4h` keeps per-light stamps; user-initiated `api:*` clears them |
| `mark_light_manual` | `(light_id: str) → None` | Stamp `_manual_light_overrides[light_id]` so reconcile and screen-sync skip this light. Called from REST `PUT /api/lights/{id}` and the WS `light_command` handler. 4h auto-expiry sweep runs in `run_loop` |
| `load_override_state` | `() → None` | Restore override + zone+posture fire-stamp at boot; called from `bootstrap.py` |
| `register_on_mode_change` | `(callback: async (str) → None) → None` | Subscribe to mode changes |
| `run_loop` | `() → None` | Background loop (60s interval) |
| `update_schedule_config` | `(config) → None` | Hot-reload schedule |
| `update_mode_brightness` | `(brightness: dict) → None` | Hot-reload brightness |

**Late-night rescue** — inside `run_loop`, after the external-off check and before time-based application: if `_get_time_period() == "late_night"` (23:00+), no manual override is active, `_current_mode ∈ {"working", "idle"}`, and `_sonos_is_playing()` returns False, the engine auto-applies `set_manual_override("relax")`. Respects real entertainment modes (gaming, watching, social, sleeping) and music playback as intentional signals. Complements the winddown routine (which runs at 22:00 and sets a 4h override) by covering the 02:00+ edge after that override expires.

**Rescue priority floor** (added 2026-05-16) — `RESCUE_OVERRIDE_SOURCES = {"late_night_rescue", "zone_posture_rule", "watching_sleep_guard"}`. These sources push manual-only target modes (`relax`, `sleeping`) whose default `MODE_PRIORITY` is 0. The displacement guard in `report_activity` computes the override's effective priority as `max(MODE_PRIORITY.get(target, 0), MODE_PRIORITY["idle"])` when the source is in this set — so an `idle (p=1)` sensor report can't silently undo the rescue (`1 > 1` is False), while real activity (`working` p=2, `watching` p=3, `gaming` p=5) still displaces. Bug fixed by this floor: 2026-05-15 night, a rogue `source=ambient` idle POST every 60s displaced the `late_night_rescue → relax` override 47 times across 47 minutes (4-h apartment-stuck-in-idle). The ambient-monitor mode-POST path was the trigger and is gone (see PC Agent section); the floor exists for defense-in-depth against any future source that might post idle/sleeping.

**Sleeping floor** (added 2026-06-03; authority hardened 2026-09-05 and device-qualified after the 2026-09-07 overnight regression) - `MODE_PRIORITY["sleeping"] = 0`, so Sleeping needs an explicit protection above ordinary priority comparison. Non-override Sleeping wakes automatically only from source-qualified interactive Desktop evidence: `source=process`, `device=desktop`, activity in Working/Gaming/Watching, a fresh client detection timestamp, and less than 15 seconds since intentional Raw Input from an approved wired desk device. The current trusted actions are a Keychron K10 (`VID_05AC&PID_024F`) key-down or a wired gaming mouse (`VID_258A&PID_0036`) button/scroll action; mouse movement is never wake evidence. Windows `GetLastInputInfo` remains useful for ordinary activity classification but is not Sleeping wake authority because it aggregates every keyboard/mouse; in particular, the Logitech Unifying receiver (`VID_046D&PID_C52B`) used by wireless bed peripherals must never earn wake authority. The inferred trusted input must be demonstrably newer than the Sleeping transition, with a one-second quantization margin. Passive Latitude playback, missing/stale/skewed detection time, missing/invalid trusted Raw Input, wireless/global input alone, idle/sleeping reports, and non-process sources abstain. Only an explicit user action may release manual Sleep. DND and hard Away/RETURNING_HOME holds still win. If trusted-input tracking is unavailable, automatic process wake fails closed; explicit Auto/Good Morning remains authoritative. Cameras remain off during established Sleeping and are not required for this wake path. This floor is deliberately **not** subject to `SOURCE_STALE_SECONDS`, so Sleeping persists when the owning sleep detector goes quiet.

**Override persistence** - `_manual_override` / `_override_mode` / `_override_time`, the restart-durable `_home_awake_confirmed` latch, and autonomous-rule refractory stamps are written to `app_settings["override_state"]` and restored at boot. Explicit Sleeping -> Auto and accepted interactive Desktop wake persist `_home_awake_confirmed=true`; authoritative Sleeping/Away clears it; before AwayManager is allowed to persist Home, the cleared latch is durably written while Away/RETURNING_HOME suppression still holds so an old wake cannot resurrect after a crash or later restart. Older saved payloads without the field safely default to false. Existing override timeout rules remain unchanged (Sleeping exempt; expired autonomous overrides drop, expired user overrides wait for a fresh replacement).

#### LoLChampionService
Drives the bedroom lamps (L2 fabric-shade, L5 clear-glass) to the active League of Legends champion's signature color while gaming mode is in an in-match window. PC agent's `activity_detector` polls the LoL Live Client Data API at `https://127.0.0.1:2999/liveclientdata/activeplayer` when a LoL process is running (5s tick, 30s cache) and appends a `champion` factor to the activity report; the backend service maps champion → RGB via the `champion_color_map` app_setting, converts to Hue HSB via the shared `color_utils.rgb_to_hue_hsb` helper (same per-light sat boost + L5 luma compensation as `ScreenSyncService`), and writes directly through `HueService.set_light`. Skips screen-sync on owned lights via `is_owning(light_id)` consulted in the screen-color route. Clears on mode change leaving gaming (registered callback).

| Method | Signature | Purpose |
|--------|-----------|---------|
| `on_activity_report` | `(report: ActivityReport) → None` | Hooked from `/api/automation/activity`; resolves champion factor + applies color when mode is gaming |
| `apply` | `(champion_name: str) → None` | Look up color in `champion_color_map`, write to L2+L5 |
| `clear` | `() → None` | Drop ownership stamps; screen-sync resumes |
| `on_mode_change` | `(mode: str) → None` | Mode-change callback registered in bootstrap; clears when leaving gaming |
| `is_owning` | `(light_id: str) → bool` | Consulted by the screen-color route to skip champion-owned lights |
| `active_lights` | `() → set[str]` | All light ids currently driven |

#### MusicMapper
Maps modes to Sonos favorites with vibe-based matching and smart auto-play logic.

| Method | Signature | Purpose |
|--------|-----------|---------|
| `load_from_db` | `() → None` | Load persisted mappings |
| `set_mapping` | `(mode, favorite_title, auto_play, vibe_tags) → None` | Upsert with vibe tags |
| `remove_mapping` | `(mode: str) → bool` | Delete |
| `get_best_match` | `(mode: str) → Optional[str]` | Pick highest-priority matching favorite for mode |
| `on_mode_change` | `(mode: str) → Optional[dict]` | Smart play/suggest — plays if idle, suggests if busy |

### Additional Services

#### EventLogger (live)
Middleware service that intercepts all state changes and writes to event tables. Wired into `routes/lights.py` and `routes/music.py`. `log_routine` and `log_interaction` are designed but unused — the `routine_executions` and `user_interactions` tables don't exist yet (see Future Database Tables). Exception handling at `event_logger.py:83-84` is fire-and-forget and currently silent on DB errors — tracked in Known Issues.

| Method | Signature | Purpose |
|--------|-----------|---------|
| `log_mode_change` | `(mode, previous, source) → None` | Write to activity_events |
| `log_light_adjustment` | `(light_id, state, trigger) → None` | Write to light_adjustments (auto-resolves `weather_class` via injected `WeatherService`; inject via `set_weather_service()` at boot) |
| `log_playback` | `(track_info, trigger, mode) → None` | Write to sonos_playback_events |
| `log_routine` | `(name, status, error?) → None` | Write to routine_executions |
| `log_interaction` | `(action, detail, page) → None` | Write to user_interactions |
| `flush` | `() → None` | Batch-write buffered events to DB |

**Implementation note:** Events are buffered in memory and flushed every 5 seconds or when buffer exceeds 50 items. This avoids write contention on SQLite and reduces Postgres round-trips.

#### RuleEngineService (live) + LearningEngine (future separate process)
`RuleEngineService` is live in-process: regenerates `LearnedRule` rows every 6 hours from 30 days of `activity_events` (70%+ confidence, 3+ samples), drives the nudge WebSocket messages, exposes 7 endpoints under `/api/rules/`. As of 2026-04-28 (`7b64644`) it also feeds the confidence fusion ensemble: each `check_rules` match calls `fusion.report_signal("rule_engine", ...)` and writes a per-vote `ml_decisions` row with `decision_source="rule_engine"` (`applied=False, broadcast=False`). The process lane got the same per-vote `ml_decisions` row treatment on 2026-04-29 (`86aa880`): `AutomationEngine.report_activity()` now calls `ml_logger.log_decision(decision_source="process", ...)` immediately after `fusion.report_signal("process", ...)`, so per-source accuracy and the analytics constellation see the process voter directly instead of having to reconstruct it from `factors.signal_details` on fusion rows. Two safety layers on rule_engine: row-level filter on `mode in VALID_MODES` so retired modes can't seed rules; an `_BLACKOUT_SLOTS` constant covering M-F 8am-4:59pm (Anthony's TQL office hours) suppresses both rule generation and voting in those slots. Defensive `VALID_MODES` guard in `check_rules` for future bridge-mode retirements.

The table below is the **target separate-process design** — still aspirational; kept as a north star for when event volume justifies splitting out of the main process.

| Method | Signature | Purpose |
|--------|-----------|---------|
| `analyze_patterns` | `() → list[Pattern]` | Scan recent events for recurring behavior |
| `generate_rules` | `(patterns) → list[Rule]` | Convert patterns to actionable rules |
| `evaluate_rules` | `() → None` | Update confidence scores based on new data |
| `predict` | `(context: dict) → Optional[Action]` | What should happen given current context? |
| `get_active_rules` | `() → list[Rule]` | Rules with confidence > 0.9 |

**Internal API (FastAPI, separate port e.g. 8001):**
- `GET /predict?mode=idle&hour=20&day=5` → `{action: "set_mode", value: "gaming", confidence: 0.93}`
- `GET /rules` → list of learned rules
- `GET /patterns` → detected patterns for dashboard display
- `GET /status` → engine health, last analysis time, data freshness

#### FauxmoService (retired 2026-09-08)
The local WeMo-emulation voice path was removed under #53 after a current-state audit confirmed production had it disabled, no current voice behavior depended on it, and the authenticated Custom Alexa Skill already covered the active voice surface. Do not restore unauthenticated LAN write emulation merely for lower latency; add bounded intents to the Custom Skill when a missing voice action is actually needed.

#### EmotionService (Phase A live 2026-05-18)
Subscribes to MediaPipe FaceLandmarker blendshape callbacks from `camera_service` when `emotion_enabled` is true (the FaceLandmarker pass is a parallel conditional detector — does **not** replace the YOLO real-person authority gate). Projects 52 ARKit blendshapes (`mouthSmileLeft/Right`, `browDownLeft/Right`, `cheekSquintLeft/Right`, `eyeBlinkLeft/Right`, `eyeSquintLeft/Right`, `eyeLookInLeft/Right`, `browInnerUp`, `browOuterUpLeft/Right`, `jawOpen`, `mouthPressLeft/Right`, `mouthFrownLeft/Right`, `noseSneerLeft/Right`) to a continuous `(valence, arousal, focus)` triple via the hand-tuned `_BLENDSHAPE_COEFFS` table — interpretable, not a black box. Smooths the result with α=0.3 EMA (matches `LightingPreferenceLearner`). Persists every 10s to `mood_samples`.

| Method | Signature | Purpose |
|--------|-----------|---------|
| `start` | `(emotion_enabled: bool) → None` | Load bias from `mood_calibration_bias`; if enabled, register the blendshape callback and start the persist poll loop |
| `close` | `() → None` | Cancel poll task; clear cache |
| `set_enabled` | `(enabled: bool) → None` | Runtime toggle; propagates to `camera_service.set_emotion_enabled` (lazy-loads FaceLandmarker model on first true-flip) |
| `on_blendshape` | `(blendshapes, face_confidence, ts) → None` | Per-frame callback; gates on `face_confidence ≥ 0.30`, skips if mode==sleeping, applies bias, EMA-smooths, caches `_last_vector` |
| `get_current` | `() → Optional[dict]` | Live snapshot; returns None if stale (>30s) or never seen |
| `poll_loop` | `() → None` | Every 10s persist a `mood_samples` row when the last vector is fresh |
| `health_status` | `() → dict` | HealthTrackable surface; always `is_shadow=True` in Phase A |

Phase A emotion sensing is **shadow-log only** — no actuation. Phase B
(MoodRingLight, GH#58) gates on Spearman ρ > 0.4 across 30+ paired calibration
samples per axis; the retired external checkback evaluator is historical
provenance, not a required workflow. Phase C v1 shipped `VibeRouter` +
`/api/personality/vibe` for Siri/text commands, with deterministic routing
first and optional backend-side OpenAI fallback; Alexa `VibeIntent` and
passive suggestions remain future. Phase D (cost dashboard + dismiss kill
switch, GH#60) hardens before mainstream use. Full design:
`docs/PERSONALITY_LAYER.md`.

#### GameDayService + CelebrationOrchestrator (shipped 2026-05-07)
ESPN polling, play detection, and celebration orchestration. See `docs/GAMEDAY_SPEC.md` for the full interface contracts (`GameDayService`, `CelebrationOrchestrator`, `PlayEvent`, `GameDayState`) and the "Game Day Engine — shipped 2026-05-07" section below for the architecture summary.

#### NotifierService (shipped 2026-05-17)
The service broadcasts a `notification` message for the Windows desktop toast
and can request a phone notification through ntfy. Dispatch alone cannot
establish receipt, display or acknowledgement. The dashboard has separate
views for suggestions, health and remediation.

Routine notifications require a mode change. The mode callback and a
five-second poll compare the current state with the latest snapshot. A
relative change of at least 15% in average commanded brightness can appear
in the mode notice. A brightness change alone updates the snapshot silently,
so small shifts do not accumulate across polls. Learned suggestions and
operational alerts follow separate paths.

The "why" — top-3 factors — comes from flattening `engine._last_fusion_result.signals[].factors[]` across lanes and re-sorting by `impact` desc. No new reasoning logic; the fusion lanes were already computing those factors for analytics, the notifier is just the surface that puts them in front of a human.

| Method | Signature | Purpose |
|--------|-----------|---------|
| `on_mode_change` | `(new_mode, **kwargs) → None` | Checks whether a mode change warrants a notice |
| `poll_loop` | `() → None` | Checks for a missed mode change and updates the brightness baseline every five seconds |
| `emit_synthetic` | `(title, body) → dict` | Verification path used by `POST /api/notification/test` — bypasses gating, exercises full dispatch |
| `emit_alert` | `(*, title, body, kind, force) → bool` | Operational alerts use the same dispatcher. DND suppresses them unless forced. Callers own deduplication and recovery. |
| `close` | `() → None` | Releases the httpx client on shutdown |

The routine path skips the first 30 seconds after startup and seeds the
first snapshot silently. DND, changes within the ten-second suppression
window, and sources equal to `manual` or beginning with `api:`, `alexa:`
or `guest:` can suppress notices. Suppressed changes advance the baseline
without a delayed send. A manual change can start the ten-second window.

**Config:** `NTFY_TOPIC` doubles as the auth boundary on hosted ntfy.sh (topic name = secret). Unset → desktop toast still works, phone push silently skipped. `NTFY_SERVER` defaults to `https://ntfy.sh`; override for self-hosting.

**Desktop wiring (2026-05-17).** The `desktop_notifier.py` widget is PyInstaller-built (`--onefile --windowed`) via `scripts/build_desktop_notifier.ps1` and installed to `%LOCALAPPDATA%\HomeHub\HomeHubNotifier.exe`. Autostart is a dedicated Task Scheduler entry `"Home Hub Desktop Notifier"` (At-Logon for the desktop user, `RestartCount=3` on crash, working-directory pinned to the install path so `logs\desktop_notifier.log` lives alongside the exe rather than in the repo). Kept separate from the PC Agent Supervisor because PyQt6 requires the main thread — the supervisor's thread-per-agent model can't host it.

#### AgentHealthMonitor (shipped 2026-06-03)
The server checks for missed desktop supervisor reports every minute.
Monitoring starts after the first desktop report. More than five minutes
of silence can trigger an alert. Sleeping or the external Off flag can
suppress it. A later report can trigger a recovery notice even when a
child is still hung. The recovery log can include whole minutes between
reports within the same backend lifetime. Unreliable intervals remain
unknown. A stopped or hung agent has a separate three-minute threshold
and clears silently on a healthy report.

`GET /api/automation/agent-health` reports current watchdog status and
distinguishes desktop and Latitude reports. The monitor also publishes
its own heartbeat for `/health`. [#74](https://github.com/agatte/home-hub/issues/74)
tracks the evidence needed to distinguish an outage from a restart.

#### LatitudeStreamingDetector (shipped 2026-07-04; authority retraction hardened 2026-09-05)
Standalone systemd user service on the Latitude (`home-hub-latitude-streaming.service`). Polls MPRIS and PipeWire via `gdbus`/`wpctl`; reports `mode=watching`, `source=process`, `device=latitude` only when media playback is active. A merely open Stremio window is not enough. On playback stop, reports `idle` after a short dwell so brief pauses/buffering do not churn the room. Health posts to `/api/automation/agent-health` with `origin=latitude` so it does not overwrite or reset desktop-supervisor watchdog state.

**Authority retraction contract.** Latitude `idle` is a device-scoped retraction of positive media intent, never global apartment Idle. If `process:latitude` owns raw authoritative Watching when that accepted semantic retracts, AutomationEngine immediately hands raw automatic authority to the highest-priority remaining fresh accepted process semantic, using recency as the established tiebreaker. If none remains, raw `idle` projects to House=`Home` + Activity=`General` and time-of-day lighting. Stale remaining semantics are ineligible. The retracted Latitude owner/freshness stamp cannot hold another source behind `SOURCE_STALE_SECONDS`, repeated retractions are idempotent, and periodic reconciliation cannot reapply ownerless Watching. Manual overrides, Sleeping, DND, Away/RETURNING_HOME, external-off suppression, and other protected ownership keep their authority; the stale underlying process owner is still cleaned so it cannot reappear when protection later releases. ConfidenceFusion remains shadow-only.

---

## Developer Guide

> **Audience:** HomeHub implementers, including native Codex. Start with
> [AGENTS.md](../AGENTS.md) and [current execution guidance](EXECUTION_MAP.md).
> This specification governs product behavior regardless of execution surface.

### Pattern 1: Adding a Mode-Change Listener

The `AutomationEngine` exposes a callback system for reacting to mode changes. MusicMapper uses this for auto-play; other lifecycle-aware services register through the same callback pattern.

```python
# 1. Define an async callback in your service
async def on_mode_change(mode: str) -> None:
    """Called by AutomationEngine whenever the active mode changes.

    Args:
        mode: One of gaming, watching, working, social, idle, relax, cooking, sleeping
    """
    if mode == "gaming":
        await do_something()

# 2. Register through backend/bootstrap.py's composition/lifecycle path,
#    AFTER automation engine is created
automation.register_on_mode_change(my_service.on_mode_change)
```

**Important:** Callbacks are async and called in registration order. Keep them fast — long-running work should be dispatched as background tasks.

### Pattern 2: Adding a New Backend Service

All services follow the same lifecycle pattern. Here's the complete template:

```python
# backend/services/new_service.py
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class NewService:
    """One-line description of what this service does."""

    def __init__(self, ws_manager, hue_service=None, sonos_service=None):
        """Accept only the dependencies this service actually needs."""
        self._ws_manager = ws_manager
        self._hue = hue_service
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    async def connect(self) -> None:
        """Initialize connections. Called once during app lifespan startup."""
        try:
            # Setup logic here
            self._connected = True
            logger.info("NewService connected")
        except Exception as e:
            logger.error("NewService connection failed: %s", e, exc_info=True)
            self._connected = False

    async def poll_state_loop(self, ws_manager) -> None:
        """Background loop that polls for state changes and broadcasts via WebSocket.

        Only implement if this service needs to detect external changes.
        """
        while True:
            try:
                new_state = await self._check_state()
                if new_state != self._last_state:
                    await ws_manager.broadcast("new_service_update", new_state)
                    self._last_state = new_state
            except Exception as e:
                logger.error("NewService poll error: %s", e)
            await asyncio.sleep(2)  # Poll interval in seconds

    async def close(self) -> None:
        """Cleanup. Called during app lifespan shutdown."""
        self._connected = False
```

**Registration in `backend/bootstrap.py`'s composition/lifecycle path:**

```python
# In `backend/bootstrap.py`'s lifespan() async context manager:

# 1. Create service
new_service = NewService(ws_manager=ws_manager, hue_service=hue_service)
await new_service.connect()
app.state.new_service = new_service

# 2. Start background poll (if applicable)
if new_service.connected:
    tasks.append(asyncio.create_task(new_service.poll_state_loop(ws_manager)))

# 3. Register mode-change callback (if applicable)
automation.register_on_mode_change(new_service.on_mode_change)
```

### Pattern 3: Adding API Routes

All routes go in `backend/api/routes/` as separate files per domain. Follow this template:

```python
# backend/api/routes/new_feature.py
from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api/new-feature", tags=["new-feature"])


class NewFeatureRequest(BaseModel):
    """Use Pydantic models for all request/response bodies."""
    name: str
    value: int


@router.get("/")
async def get_status(request: Request):
    """GET endpoints return current state."""
    service = request.app.state.new_service
    return {"status": "ok", "data": service.get_state()}


@router.post("/{id}/action")
async def perform_action(id: str, body: NewFeatureRequest, request: Request):
    """POST endpoints perform actions. Return result."""
    service = request.app.state.new_service
    result = await service.do_action(id, body.name, body.value)
    return {"status": "ok" if result else "error"}
```

**Registration in `main.py`:**
```python
from backend.api.routes.new_feature import router as new_feature_router
app.include_router(new_feature_router)
# MUST be registered BEFORE the frontend catch-all route
```

**Conventions:**
- Prefix: `/api/{domain}/`
- GET for reads, POST for actions, PUT for updates, DELETE for removals
- Always return `{"status": "ok"}` or `{"status": "error", "detail": "..."}`
- Access services via `request.app.state.{service_name}`
- Use Pydantic models for request/response validation

### Pattern 4: Adding WebSocket Message Types

**Server → Client broadcast:**
```python
# In any service that needs to push updates:
await self._ws_manager.broadcast("new_event_type", {
    "key": "value",
    "timestamp": datetime.utcnow().isoformat()
})
```

**Client → Server handling in `main.py` WebSocket handler:**
```python
# In the websocket_endpoint function:
elif data["type"] == "new_command":
    result = await app.state.new_service.handle_command(data["data"])
    # Optionally broadcast result to all clients
    await ws_manager.broadcast("new_command_result", result)
```

**Naming convention:** `{domain}_{event}` — e.g., `light_update`, `sonos_update`, `game_update`, `learning_nudge`.

### Pattern 5: Adding an Activity Detector

Standalone scripts that POST mode changes. Can run on any machine on the LAN.

```python
# backend/services/pc_agent/new_detector.py
import requests
import time
import logging

logger = logging.getLogger(__name__)

SERVER_URL = "http://192.168.86.XXX:8000"  # Laptop IP
POLL_INTERVAL = 15  # seconds


def detect_mode() -> str:
    """Return detected mode or 'idle' if nothing detected."""
    # Detection logic here
    return "idle"


def main():
    while True:
        try:
            mode = detect_mode()
            requests.post(
                f"{SERVER_URL}/api/automation/activity",
                json={"mode": mode, "source": "new_detector"},
                timeout=5,
            )
        except Exception as e:
            logger.error("Failed to report activity: %s", e)
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
```

**Mode priority (engine enforces automatically):** pregameday (6) = gameday (6) > gaming (5) > social (4) > watching (3) = cooking (3) > working (2) > idle (1) > sleeping (0)

### Pattern 6: Adding a Scheduled Routine

```python
# 1. Create the routine service in backend/services/
class NewRoutineService:
    async def execute(self) -> bool:
        """Run the routine. Return True on success."""
        try:
            # Routine logic
            return True
        except Exception as e:
            logger.error("Routine failed: %s", e, exc_info=True)
            return False

# 2. Register through backend/bootstrap.py's composition/lifecycle path:
from backend.services.scheduler import ScheduledTask

routine = NewRoutineService(sonos_service, tts_service)  # inject deps

task = ScheduledTask(
    name="new_routine",
    hour=12, minute=0,
    weekdays=[0, 1, 2, 3, 4],  # Mon-Fri (0=Monday)
    callback=routine.execute,
    enabled=True,
)
scheduler.add_task(task)
```

**Conventions:**
- Routine configs persisted in `app_settings` table (key: `{routine_name}_config`)
- Always log execution to `routine_executions` table (via EventLogger)
- Expose test endpoint: `POST /api/routines/{name}/test`

### Pattern 7: Adding Light States for a New Mode

Define per-light states in `automation_engine.py` → `ACTIVITY_LIGHT_STATES`. A few invariants from the April 2026 lighting redesign must hold:

1. **One colorspace per state dict.** Functional modes (working, watching, cooking) use `ct` only. Aesthetic modes (gaming, relax, social) use `hue`/`sat` only. Never mix — `hue_service.set_light` will drop stray `hue`/`sat` from CT commands anyway (colorspace exclusivity), but keeping it clean in the state dict avoids confusion.
2. **Kitchen pair in functional modes and party scenes.** L3 (kitchen front) and L4 (kitchen back) must have matching `bri` + `hue/sat` + on/off state in working, gaming, watching, cooking, and in the 6 guest party scenes (`house_party`, `neon_tokyo`, `arcade`, `miami_vice`, `northern_lights`, `sunset_strip`). They may have slight `ct` variance for depth in functional modes. In relax and custom non-party aesthetic scenes, they're free to diverge.
3. **Post-sunset warmth cutoff.** Evening and night periods must not emit `ct<333` (cooler than ~3000K). Watching's D65 (6500K) bias is a daytime-only exception; evening and night warm to 3000K or warmer.
4. **Night working contrast target.** If the mode is meant to co-exist with an active monitor at night, keep ambient visible enough to hit IES 1:3 contrast (desk lamp at ~2700K/bri=130, living room ambient at ~2200K/bri=60 for the current apartment).

```python
"new_mode": {
    "day": {
        "1": {"on": True, "bri": 180, "ct": 233},    # Living room: ambient fill (4300K)
        "2": {"on": True, "bri": 254, "ct": 210},    # Bedroom/desk: dominant (4800K)
        "3": {"on": True, "bri": 140, "ct": 250},    # Kitchen front (4000K)
        "4": {"on": True, "bri": 140, "ct": 250},    # Kitchen back: PAIRED with L3
    },
    "evening": { ... },  # ct>=333 (strict cutoff), reduced bri
    "night":   { ... },  # Dim ambient + adequate desk, kitchen often OFF
}
```

**How it works:** The engine first checks `mode_scene_overrides` table for user-mapped Hue scenes, then falls through to `ACTIVITY_LIGHT_STATES`. Time period (day/evening/night from schedule config) + current mode determines the per-light states. `LightingPreferenceLearner.get_overlay` merges learned per-property values on top (but CT-vs-HSB exclusivity is enforced at the `set_light` layer, so learner overlays can't tint a CT command). Brightness multipliers apply on top of that. `MODE_TRANSITION_TIME` controls fade speed per mode. Scene drift (relax-only) adds ±15 bri / ±1500 hue perturbation every 30min during long sessions. `_reconcile_effect` runs AFTER `_apply_state` so effect changes don't pop brightness.

### Pattern 8: Adding Event Logging

All user-facing actions should be logged for the learning system. Use the EventLogger service:

```python
# In any route or service:
event_logger = request.app.state.event_logger

# Log a mode change
await event_logger.log_mode_change(
    mode="gaming",
    previous="idle",
    source="manual"  # or "process", "ambient", "alexa", "learned"
)

# Log a light adjustment
await event_logger.log_light_adjustment(
    light_id="1",
    state={"on": True, "bri": 200},
    trigger="manual"  # or "automation", "scene", "override"
)

# Log a user interaction
await event_logger.log_interaction(
    action="quick_action",
    detail={"action_name": "movie_night"},
    page="home"
)
```

**Convention:** Every POST/PUT route that changes state should log the action. The EventLogger buffers writes and flushes in batches.

### Pattern 9: Adding a Dashboard Widget for an External App

External apps expose a status endpoint. Home Hub polls it and displays the data as a widget card.

**Backend:**
```python
# Widget config stored in app_settings:
{
    "app": "plant",
    "status_url": "http://localhost:3001/api/status",
    "poll_interval_seconds": 300,  # 5 minutes
    "display": {
        "title": "Plants",
        "icon": "leaf",
        "link": "http://localhost:3001"
    }
}
```

The widget poller fetches status from each registered app and broadcasts via WebSocket:
```python
await ws_manager.broadcast("widget_data", {
    "app": "plant",
    "data": {"needs_water": 3, "healthy": 8, "next_care": "Water the fern"}
})
```

**Frontend (SvelteKit):**
Widget cards on the home page subscribe to `widget_data` WebSocket events and render app-specific cards with animated icons. Tapping opens the full external app in a new tab.

### Pattern 10: Themed Mode Backgrounds

Each mode has a dedicated background scene. `ModeBackground.svelte` routes the active mode to the appropriate component — only one scene renders at a time.

```
frontend-svelte/src/lib/backgrounds/
├── PixelScene.svelte           ← Gaming: code-drawn pixel art (480×270 scaled 4×)
├── ParallaxScene.svelte        ← Working: AI-generated PNG with JS parallax scroll
├── AuroraScene.svelte          ← Relax: simplex noise aurora curtains
├── MoonScene.svelte            ← Sleeping: Threlte 3D moon + city scene
├── GenerativeCanvas.svelte     ← Fallback: gradient blobs + particles + geometric overlay
├── scene-utils.js              ← Shared: stars, rain, snow, canvas init
└── layer-config.js             ← ParallaxScene layer definitions per mode
```

**How routing works:**
- `ModeBackground.svelte` checks `$automation.mode` and renders the matching scene
- Sleeping → MoonScene (Three.js), Gaming → PixelScene, Working → ParallaxScene, Relax → AuroraScene
- All other modes (idle, social, watching, cooking) → GenerativeCanvas
- All scenes subscribe to `sonos` store for music reactivity (speed boost, brightness pulse)
- Scene components are destroyed on mode change (Svelte lifecycle), so only one runs at a time

**Adding a new mode scene:**
1. Create `NewScene.svelte` in `backgrounds/` — standalone component with its own canvas/animation
2. Add routing in `ModeBackground.svelte`: `{:else if mode === 'newmode'} <NewScene />`
3. For sprite-sheet scenes: add PNG to `static/backgrounds/newmode/`, define layers in `layer-config.js`

---

## Target Features

### Dashboard Redesign — "Living Ink" (Complete)

The dashboard has been redesigned as a living, data-reactive interface:

- ✓ **Full-screen layout** — No sidebar. Floating glassmorphic bottom pill bar (3 Lucide icons). Mode overlay with Bebas Neue 36px all-caps mode name + character-stagger animation.
- ✓ **Themed mode backgrounds** — per-mode illustrated scenes: pixel art landscape (gaming), parallax city street (working), aurora borealis (relax), 3D moon scene (sleeping), gradient blobs + particles fallback (other modes). All react to music playback.
- ✓ **Glass card widgets** — `backdrop-filter: blur(12px)`, staggered entrance animations, hover states. Home page: Now Playing strip, Quick Actions, Mode, Weather, Lights, Scenes, Routines.
- ✓ **Auto-hide on idle** — Cards fade out after 60s, leaving just generative art + mode name. "Tap to wake" hint.
- ✓ **Weather widget** — NWS API current conditions (temp, feels-like, humidity, wind, hi/lo) + active severe weather alerts.
- ✓ **Scene browser** — 20 curated scenes organized by category tabs (functional, cozy, moody, vibrant, nature, entertainment, social) + Effects tab + Hue Scenes tab.
- ✓ **One-tap quick actions** — Lucide icon pill buttons for Movie, Relax, Party, Bedtime, Auto, All Off.
- ✓ **Now Playing chip + player overlay** — Fixed bottom-right chip shows album art + track, pulses when playing, and opens `MusicPlayerOverlay.svelte` in-place. The overlay blurs/dims the current page, reuses the Sonos store + `sonosCommand` path for previous/play-pause/next/volume, supports Escape/backdrop/close dismissal, and keeps `/music` as the deeper discovery/settings page via an "Open Music" link.
- ✓ **Plant app widget** — polls the external Vercel-hosted plant care app, shows total / needs-water / overdue counts + next watering. Tapping anywhere on the Plants card opens the full plant app inside a fullscreen iframe modal layered over the dashboard (no new tab — the kiosk Firefox stays on the dashboard).
- ✓ **Recommendation card QR modal** — on the music page, the "Open in Apple Music" action on each recommendation card opens an in-dashboard modal showing a client-side-generated QR code for the track's `itunes_url`. Anthony scans with his phone; iOS opens it in the native Apple Music app where Add-to-Library actually works. No `target="_blank"`, no kiosk lockout.
- ✓ **Auto-reload on backend deploys** — the WebSocket `connection_status` message carries a `build_id` (short git SHA). When `scripts/deploy.sh` restarts the backend, the kiosk's WS reconnects, sees a new `build_id`, and calls `window.location.reload()`. Eliminates the manual F5 dance after every deploy. Override state (manual mode + zone+posture rule fire-stamp) also persists to `app_settings["override_state"]` so a deploy mid-`relax` doesn't briefly flip to the raw PC-agent mode while the engine re-derives.
- ✓ **Custom scene builder UI** — `CustomSceneEditor.svelte` opens from the scene browser's "New" button; per-light color and effect picker, save/update/delete via the existing `/api/scenes/custom` CRUD endpoints.
- **Remaining:** Bar app widget (future).

### Lighting Improvements (Mostly Complete)

- ✓ **Gradual transitions** — 30-minute evening→night lerp plus morning brightness/CT ramp. `f41bcda` keeps the morning path in CT space (`ct=400→250`) instead of interpolating HSB hue through green/cyan.
- ✓ **Activity-aware evening** — Wind-down delays and retries if gaming/watching/social/working
- ✓ **CT (color temperature) support** — mirek values (153=6500K → 500=2000K) as first-class parameter
- ✓ **20 curated scenes** — per-light color harmony (analogous, complementary, triadic), paired effects
- ✓ **Custom scene CRUD** — save/load/update/delete with category and effect
- ✓ **Effect policy** — Relax and Watching remain static in every period; manual effect commands remain available. Party scenes use static palettes only (bridge effects flatten per-light HSB to their own color base — incompatible with custom palettes).
- ✓ **Science-based night work** — desk lamp at 3200K + dim ambient fill (contrast-optimized)
- **Remaining:** per-room mode overrides

### Music Curator Direction

- **OWNER DECISION, NOT YET IMPLEMENTED (#586):** An authenticated owner-selected
  Music Play is manual playback in occupied modes, including Sleeping and Winding
  Down. It does not change house mode or authorize automatic playback. Preserve an
  existing ordinary queue and start the first newly appended selected item; refuse
  when its identity, capacity, lifecycle, source or interruption safety cannot be
  verified. For an unmuted speaker at zero volume, raise volume to the period
  target (day 30, evening 25, night or late night 18); preserve positive volume
  at or below that target and lower higher volume to it. This decision does
  not change #272 assisted/autonomous policy or authorize queue cleanup.
- **SHIPPED/CURRENT:** shared taste/familiarity, explainable semantic discovery,
  explicit feedback, request/context adapters, trust approval/revocation, guarded
  Sonos favorite/playlist playback, and the MusicBandit evidence path. The current
  `/music` page is a temporary functional shell; #270 owns the later application-
  wide premium UX redesign.
- **IMPLEMENTED/SHADOW (#271):** a composite catalog can verify exact Apple/iTunes
  discovery identities through Sonos' built-in Apple Music ShareLink format while
  preserving the numeric provider ID and re-verifying trust by exact lookup. Exact
  matches stay `pending_verification` until a durable live proof exists for the same
  Sonos household; only then are they playback-capable. The low-level exact
  ShareLink queue/play adapter preserves the existing queue/play mode, has no
  route/autonomous caller, and requires no second Apple credential. The 2026-09-17
  live proof passed cleanly and the household-scoped marker is persisted; production
  contains the accepted #272/#278 exact-ownership + verified-start path. The
  accepted 2026-09-18 deployment `7f309a3` also includes the #274 central ownership
  foundation and first partial #273 MusicMapper adoption. #272/#278 are closed
  after Anthony audibly confirmed AJR `Bang!` at the exact allowed mode target
  with verified PLAYING position advancement.
- **DEPLOYED / PHYSICALLY ACCEPTED (#272):** explicit exact-track assisted playback has
  durable idempotency plus trust, lifecycle, ownership, queue-mode, ambient/TTS,
  exact-current-mode-volume, and verified-start gates. It routes through MusicMapper
  to the exact Apple ShareLink executor; no autonomous context playback is enabled.
  Controlled exploration and contextual/session DJ remain later.

### Intelligence and earned autonomy

- **SHIPPED/CURRENT (committed code):** event tables, rule and brightness
  suggestions, confidence fusion, override analysis endpoints, shadow
  predictors, adaptive lighting, and a music bandit. Some originally projected
  tables and interaction telemetry were not built.
- **RESEARCH NEEDED:** the production/autonomy evidence audit must establish
  real auto-apply volume, source health, confidence distributions, vetoes,
  suggestion outcomes, correction rates, and whether accepted/rejected
  feedback changes later behavior.
- **DECIDED TARGET:** replace the old universal-threshold “autopilot” framing
  with the action-specific trust ladder in the Product Experience Contract.
  No action graduates merely because a model or fixed confidence threshold
  exists.

### Voice Control (Alexa)

**Phase 1 — Fauxmo (retired 2026-09-08):**
- Historical local WeMo emulation for simple Alexa on/off commands.
- #53 confirmed production already had it disabled with no active listeners or current behavior dependency.
- Retired rather than revived because the authenticated Custom Skill covers the active voice surface without maintaining a second unauthenticated LAN write path.

**Phase 2 — Custom Alexa Skill + Cloudflare Tunnel (✓ shipped):**
- Invocation: `home hub` (since 2026-05-16). Originally `command center` from 2026-05-05 launch because `home hub` appeared to collide with Alexa's smart-home category — confirmed 2026-05-16 that this was an Alexa+ side-effect, not the literal phrase. Fallback if voice routing ever regresses: `the home hub` → `home hub apartment` → `command home` → revert to `command center`. See `alexa_skill/README.md` §"Invocation name history"
- AWS Lambda (`home-hub-skill` in `us-east-1`) → Cloudflare Tunnel (`home-hub.gatte-home.com`) → tunnel proxy (`backend/api/tunnel_proxy.py` on `127.0.0.1:8002`) → main backend on `127.0.0.1:8000`
- Tunnel-origin auth: `X-Tunnel-Origin: cloudflare` header injected by tunnel proxy forces require_api_key to demand BOTH `X-API-Key` AND `X-Skill-Token` (skips loopback/RFC1918 bypass). This applies to Alexa and iOS Shortcut tunnel calls.
- Source attribution: lambda sets `X-Source: alexa:<intent>` on every API call (set by a `ContextVar` in the dispatcher, read by `_call_homehub`); the vibe Shortcut sets `X-Source: ios_shortcut:vibe` directly. Backend write routes call `source_from_request(request, fallback=...)` from `backend.api.auth` and tag the resulting `activity_events` / `light_adjustments` / `sonos_playback_events` / `scene_activations` row accordingly. Without this, tunneled Alexa traffic was indistinguishable from any other LAN write — every row landed as `api:127.0.0.1`. **Latent gap closed 2026-05-07 (commit `31a1edf`):** `set_manual_override` accepted a `source` kwarg for journalctl + cooldown logic but its `log_mode_change` call hardcoded `source="manual"`, flattening every override write in `activity_events` to `"manual"` regardless of caller. Pre-fix `activity_events` rows where `source="manual"` are unreliable — they could be Alexa, guest, dashboard, or autonomous (winddown / late_night_rescue / fusion). See memory `project_override_caller_telemetry.md`
- iOS Shortcut shipped: `home hub vibe` prompts for text, then POSTs `https://home-hub.gatte-home.com/api/personality/vibe` with headers `Content-Type: application/json`, `X-API-Key`, `X-Skill-Token`, `X-Source: ios_shortcut:vibe` and JSON body `{ "transcript": <Ask for Input>, "timing": "arrival_if_away" }`. End with `Show Result` so Siri reports success instead of a generic Shortcuts error.
- Intents shipped: `SetModeIntent`, `PlayMusicIntent`, `PauseMusicIntent`, `ReleaseOverrideIntent` (auto override clear — carved out because single-token slot values misroute reliably), `AdjustBrightnessIntent` (±10% relative bump via new `/api/lights/brightness/{up\|down}`), `SetEffectIntent` + `StopEffectIntent` (candle/fire/sparkle/prism/glisten/opal), `ActivateSceneIntent` (6-scene safelist mirroring `/guest`: party/neon/miami/arcade/aurora/sunset), `EnableDNDIntent` + `DisableDNDIntent` (default 2h window), `AdjustVolumeIntent` (±5 Sonos volume via new `/api/sonos/volume/{up\|down}`), `NextTrackIntent` + `PreviousTrackIntent`, `WhatModeIntent` + `WhatsPlayingIntent` (read-only status queries), plus built-ins (`AMAZON.HelpIntent`, `AMAZON.CancelIntent`, `AMAZON.StopIntent`). See `alexa_skill/` for code + manifest + setup README
- **Critical: requires Alexa+ (Amazon's generative-AI tier) to be DISABLED.** Alexa+'s LLM routing intercepts custom skills and falls back to smart-home. See `alexa_skill/README.md` "Critical prerequisite" section
- Routing gotchas (sample collisions): when two custom intents could plausibly share a verb pattern (e.g. "turn on {X}"), the same shape must exist on every colliding intent so NLU disambiguates by slot-type validity — otherwise the lone owner raw-fills the slot and the handler hits a dead-end clarify prompt. SetModeIntent therefore mirrors SetEffectIntent's "turn on {Mode}" pattern
- Slot id vs value: when a slot type's `id` differs from its `name.value` (currently HOMEHUB_SCENE: spoken "party" → id "house_party"), Lambda must read the resolved id for backend lookups. `_resolved_slot()` in `lambda_function.py` returns `(id, value)` for that path; `_slot_value()` is fine for slot types where id == value name (HOMEHUB_MODE, HOMEHUB_EFFECT, HOMEHUB_DIRECTION, HOMEHUB_VOLUME_DIRECTION)
- Slot names are globally unique to one type: a slot **name** can bind to only one slot type across the whole skill model. AdjustBrightnessIntent's `Direction → HOMEHUB_DIRECTION` forced AdjustVolumeIntent to use the distinct name `VolumeDirection → HOMEHUB_VOLUME_DIRECTION`; reusing `Direction` failed Build Model
- Volume token hijack (unfixable from the skill side): Alexa's wake-word router intercepts "louder", "quieter", "softer", "volume up", "volume down", "make it louder" before any custom skill receives the utterance. AdjustVolumeIntent samples must use up/down + a music/song anchor ("turn the music up", "music down", "bump the song up"). Lambda also raw-maps the louder/quieter family to up/down for utterances that *do* slip through inside longer skill-directed phrases
- Future intents (deferred): absolute volume ("set volume to 5"), DND/weather status queries, missing-slot reprompts, routine triggers, favorite-by-name play, custom-scene-by-name activation

### Game Day Engine — shipped 2026-05-07

See `docs/GAMEDAY_SPEC.md` for the full spec; this section is the architecture summary.

- ✓ **ESPN API integration** — `GameDayService` polls `site.api.espn.com/apis/site/v2/sports/football/nfl/...` (no auth, no key) for the Colts schedule (15-min cache) and live play-by-play (10s during in-progress, 60s during pregame/final).
- ✓ **Play detection** — Diffs `summary.scoringPlays[]` per tick; emits `PlayEvent` for new TDs/FGs/kickoffs through `register_on_play_event` subscribers. Best-effort regex parse of player/kicker/yards from ESPN play text (validated against real 2025 Colts game data — handles both canonical and abbreviated formats).
- ✓ **Celebration orchestration** — `CelebrationOrchestrator` subscribes; runs custom light sequences (Colts blue/white pulse rotation for TD, single-pulse-flash for FG, baseline activation for kickoff, win/loss split for end-of-game) with 8s cooldown. Lighting-curator-reviewed palette.
- ✓ **GameDay page** — #277 promoted the accepted reference-derived stadium/fascia presentation to canonical `/gameday`; `/gameday/prototype` is now a noindex alias to the same shared `GameDayStadiumView`, so the two routes cannot visually drift. Live score, clock, possession, and current-drive typography render transparently onto the physical front fascia through the existing `gameday` Svelte store.
- ✓ **Legacy 3D renderer** — The earlier Threlte `FootballField` remains historical implementation context; it is not the current visual-design authority. See `docs/GAMEDAY_SPEC.md` for the accepted presentation baseline and renderer history.
- ✓ **Mode auto-flip** — T-30 pre-kickoff sets gameday override (`source="gameday:auto"`); T+30 post-game conditionally clears only if user didn't override mid-game (verified via `automation.override_source`, a property added in Slice A).
- ✓ **Dynamic celebration TTS volume** — `celebration_volume_policy.py` reads game state (WPA primary, margin+time fallback) × apartment context (sleeping/DND/late-night/camera-absent) to scale Sonos volume `5-50` or suppress entirely. See GAMEDAY_SPEC.md §9.
- ✓ **Pre-game ambient mode** — shipped: T-60 `pregameday` lighting build, T-30 handoff to `gameday`, and stakes-aware TTS/hype policy. Reopened #9 owns the later #274/#276 safety hardening that must re-check lifecycle + Sonos ownership after TTS/gap and immediately before destructive hype playback.
- **Commercial-break detection** — deferred to v2 (would require a separate ESPN signal not currently exposed).

#### Game Day Architecture

```
ESPN API (polling) → GameDayEngine service
                      ├── game state tracking (score, quarter, possession)
                      ├── play detection (TD, FG, big play, turnover)
                      ├── CelebrationOrchestrator
                      │   ├── HueService.flash_lights() (blue/white sequences)
                      │   ├── HueV2Service.set_effect_all() (dynamic effects)
                      │   ├── TTSService.speak() ("Touchdown Colts!")
                      │   └── cooldown timer (prevent overlapping celebrations)
                      └── WebSocket broadcasts
                          ├── game_update (score, clock, drive)
                          ├── celebration (type, metadata)
                          └── game_status (active/inactive/upcoming)
```

New database tables:
**No new database tables were built.** `GameDayService` is in-memory + ESPN polling; `CelebrationOrchestrator` is callback-driven. Celebration writes land in `light_adjustments` as of commit `34fc550` with `trigger="celebration:<key>"`, queryable via `WHERE trigger LIKE 'celebration:%'`. Schedule is fetched live from ESPN and cached in-process; there is no persisted `game_schedule` table.

Registers as a mode-change callback + runs its own ESPN polling loop.

### External Project Integration

- **Plant app widget** — Shows live status from the plant tracking web app (needs water count, next care action). Animated card on dashboard. Tapping anywhere on the Plants card opens the full plant app in a fullscreen iframe modal portaled to `document.body` — the dashboard SPA stays loaded underneath, and a fixed close button (plus ESC and backdrop click) always returns to it. This avoids the kiosk-Firefox lockout that `target="_blank"` would cause.
- **Bar app widget** (future) — Recipe/inventory app. Widget shows tonight's cocktail suggestion based on current inventory. "Hosting mode" button sets mood lighting + playlist + shows recipe cards. Deeply tied to Home Hub for the hosting experience.

---

## Deployment

### Production hosts and services

**Primary host.** The Latitude runs the backend and the kiosk. The laptop
travels with the owner (#145). See #149 for Travel Mode and Return Home.
Use [#666](https://github.com/agatte/home-hub/issues/666) to find the
last verified release before preparing another.

**Service inventory** on the Latitude. Check current state separately
before each release.

- `home-hub.service` (systemd user unit) — FastAPI backend via
  `venv/bin/python run.py`, `Restart=on-failure`, `loginctl enable-linger`
  for boot-time start without login
- `home-hub-guest-gateway.service` provides invitation-based guest access.
  Preserve its state and check for active visits before an interruption.
- `home-hub-ambient.service` (systemd user unit) — ambient noise
  monitor. Keep this service inactive. The laptop microphone previously
  caused false Social detections. Desktop audio runs separately.
- The installed Latitude streaming and tunnel units can start on a
  matching deployment change. A kiosk timer update can enable the timer.
  Check the intended services and any holds before release.
- **Pi-hole + Unbound** (Docker, same compose file at
  `docker/pihole/docker-compose.yml`) — Pi-hole v6 on host networking
  (DNS :53 LAN-wide, web admin :8080 loopback-only — admin via SSH tunnel); Unbound DNSSEC-validating recursive resolver
  (`mvance/unbound`) on a bridge network, published at `127.0.0.1:5335`
  (host loopback only). Pi-hole forwards upstream queries to Unbound, not
  Google/Cloudflare. Config persisted in `docker/pihole/etc-pihole/`.
  Requires `docker/pihole/.env` with `PIHOLE_PASSWORD` for `docker compose
  up` — **missing it blanks the admin password on container recreate**.
  systemd-resolved DNS stub disabled (`DNSStubListener=no`) to free port 53.
- **Firefox kiosk** — auto-launches on GNOME login via
  `~/.config/autostart/home-hub-kiosk.desktop`, displays
  `http://localhost:8000` fullscreen on the built-in laptop display.
  Uses deb Firefox from Mozilla's official apt repo, **not** the
  Ubuntu snap (snap Firefox + Wayland + `--kiosk` produces a black
  screen)

**Current split-host architecture.** The Windows gaming/dev machine
stays Anthony's workstation for code editing, tests, `git push`,
and production desktop sensing/agents. The backend remains on the Latitude.
The desktop runs:

- **PC Agent Supervisor** via Windows Task Scheduler (`"Home Hub Agent
  Supervisor"`) starts after sign-in and has a watchdog. The supervisor
  runs the configured agents, including Night Mail when enabled.
  The heartbeat monitor can recycle the process when an agent stalls. A running scheduled
  task alone cannot confirm recovery. Check the active source, fresh reports
  and the affected capability. [#674](https://github.com/agatte/home-hub/issues/674)
  tracks recovery evidence.
- **Desktop Notifier** via Windows Task Scheduler (`"Home Hub Desktop
  Notifier"`, At-Logon trigger for the dev-machine user,
  `RestartCount=3 / RestartInterval=1m`). Runs the PyInstaller-built
  `HomeHubNotifier.exe` from `%LOCALAPPDATA%\HomeHub\` and subscribes
  to the server WebSocket for `notification` events. Kept
  separate from the PC Agent Supervisor (PyQt6 must own the main
  thread). See [#563](https://github.com/agatte/home-hub/issues/563) for
  restart and sleep evidence.

For the original host configuration and incident timeline, see the
[archived deployment notes](https://github.com/agatte/home-hub/blob/e3d023a50d06dcb911294e6fefa157a694349e9c/docs/PROJECT_SPEC.md#deployment).

The Latitude database is authoritative for the running home. Keep test
fixtures separate. An older local client configuration grants no production
access. Keep secrets and operator handoffs outside the repository.

### Deployment workflow

Follow [deploy-home](../.agents/skills/deploy-home/SKILL.md) for the
routine and owner-run procedures and [homehub-diagnose](../.agents/skills/homehub-diagnose/SKILL.md)
for live evidence. [#666](https://github.com/agatte/home-hub/issues/666)
records outstanding handoffs and verified releases. Windows activation
is separate and follows the verified server release when both are needed.

### Production Git checkout contract (#282)

Latitude runs the last deployed revision of `master`. The permanent
`origin` and `origin/master` upstream may know about newer commits. Do not
pull in the background. A clean tracked tree and zero local-only commits
are required. A positive count of remote-only commits is expected while a
release is pending. The backend captures its build identity on startup.
When a release intentionally leaves the backend running, verify its unchanged
startup SHA separately from the new checkout and marker.

At release time `scripts/deploy.sh` fetches and checks the requested target
before advancing the checkout. It compares against `.last-deployed-sha` to
select installs, builds and service restarts. Review the output of the actual
failed stage and any rollback. A failed build can leave files newer than the
running service. Keep the existing ambient service state unless its change
is specifically authorized.

### Secondary access

A phone or another browser on the home network can open the dashboard.
Access depends on the operation. See [route guards](https://github.com/agatte/home-hub/blob/master/backend/api/auth.py)
and the dependency on each route. The guest gateway has its own limited
surface. Travel requires a direct local session on the host.

### Cloud services used

Local controls and internet-backed features have different dependencies.
Weather, astronomical data, commute estimates, discovery, streaming and
game data can be unavailable independently. Report the affected feature
and verify the local devices separately.

---

## Roadmap

This August 14, 2026 plan explains the original priorities. For current
work and holds, use the [execution map](EXECUTION_MAP.md#current-gate-aware-routing)
and the latest decisions on the linked issues.

1. **Documentation reconciliation — prior pass completed August 1, 2026;
   refreshed August 14, 2026:** this contract is canonical and the supporting
   documentation was aligned without runtime changes.
2. **Production/autonomy evidence audit — completed August 1, 2026:** see the dated read-only snapshot [`audits/PRODUCTION_AUTONOMY_EVIDENCE_AUDIT_2026_08_01.md`](audits/PRODUCTION_AUTONOMY_EVIDENCE_AUDIT_2026_08_01.md). Incident P1 capability-health and degraded-context work remains audit-informed blocker or parallel work. The next bounded implementation gate is the shadow-only living-room `CapabilitySnapshot → DecisionContext` gate; it must not enable new actuation.
3. **Incident P1 capability health and degraded-context observability — supporting/parallel:** expose
   desktop activity, desk presence, bedroom lux, audio, screen sync, and
   living-room presence health; normalize user actor/intent attribution; and
   show signal freshness plus actuator ownership in “why this mode.” This is
   the P1 work from
   [INCIDENT_2026_07_DESKTOP_INACTIVE_LIGHTING.md](INCIDENT_2026_07_DESKTOP_INACTIVE_LIGHTING.md),
   with related existing gaps in [#74](https://github.com/agatte/home-hub/issues/74),
   [#81](https://github.com/agatte/home-hub/issues/81),
   [#109](https://github.com/agatte/home-hub/issues/109), and
   [#110](https://github.com/agatte/home-hub/issues/110). The audit determines
   which gaps are actual blockers; blocker-level observability or
   degraded-context defects must be addressed before the affected living-room
   behavior, while non-blocking P1 improvements may proceed in parallel or
   alongside the slice. #131 owns the action-specific autonomy/feedback
   contract; #116/#117 remain focused evidence work.
4. **First product vertical slice — everyday living-room intelligence:** room
   authority, quiet/listening/settled couch contexts, the Scene Curator,
   evolving scene pools, consequence-based trust, Mood Context prompts, and
   Relax-only quality weather ambience. #129 owns this vertical slice, with
   #130 Scene Curator and #131 feedback; #134/#135 provide weather/music
   support.
5. **Later product vertical slices:** Winding Down and staged mornings; Music
   Curator; then Social/events and guest experience. #138/#139 own Winding
   Down/Morning, #135 Music Curator, #35/#107/#140/#141 Social/events, and #80
   removes dormant bed-path assumptions. Reliability/lifecycle work is indexed
   by #142: #143 playback truth, #144 reacquisition, #145 portable-host/DNS,
   #146 FaceLandmarker recovery, and #149 HOME/TRAVEL host lifecycle.

Do not design all later implementation architectures prematurely. Each slice
earns its architecture from measured evidence and the action-specific policy.

## Delivery History (Historical)

The phase headings below record earlier delivery and planning history. They do
not set current priority and do not override the Roadmap or Product Experience
Contract.

### Phase 1: Core Fix & Foundation (Now — April 2026)

- ✓ Fix automation timing: gradual evening transitions (30-min lerp before winddown_start_hour)
- ✓ Activity-aware wind-down: delays 30 min and retries up to 4x if gaming/watching/social/working
- ✓ Add vibe tagging to mode-playlist mapping (multiple favorites per mode with vibe column)
- ✓ Event logging tables live: `activity_events`, `light_adjustments`, `sonos_playback_events`, `scene_activations`, plus `learned_rules` / `ml_decisions` / `ml_metrics` added alongside the Phase 3 + ML work. `EventLogger` service wired into `routes/lights.py` and `routes/music.py`
- ✓ Fix music auto-play reliability
- ✓ Deploy server to dedicated laptop, confirm always-on stability (Dell Latitude 7420, Ubuntu 24.04, 2026-04-11 — systemd user services, Firefox kiosk auto-launch, parallel-forever dev→prod workflow via `scripts/deploy.sh`)

### Phase 2: Dashboard Redesign (Complete — April 2026)

- ✓ Sidebar navigation layout → replaced by floating bottom nav in Living Ink redesign
- ✓ Widget-based home page (mode, lights, music, routines, weather, scenes)
- ✓ Quick action buttons (Lucide icon pills)
- ✓ Mobile-responsive layout
- ✓ Sleeping-mode Threlte animated background (stack validator)
- ✓ SvelteKit + Threlte frontend rewrite (Phase 2a parity pass — commit `b96d062`)
- ✓ **Living Ink frontend redesign** — generative canvas background (Perlin noise, data-reactive to Hue lights + Sonos), glassmorphic cards, Bebas Neue typography, mode overlay with character-stagger animation, Now Playing chip + global player overlay, 60s auto-hide on idle
- ✓ **Weather widget** — NWS API current conditions (5-min cache) + severe weather alerts (2-min cache) + sunrise/sunset from sunrise-sunset.org
- ✓ **20 curated scenes** — color harmony theory (analogous, complementary, triadic), per-light states, 7 categories
- ✓ **Custom scene CRUD** — save/load/delete user scenes with category + effect
- ✓ **CT (color temperature) support** — mirek parameter throughout stack for precise Kelvin control
- ✓ **Effect auto-activation** — EFFECT_AUTO_MAP by mode + time period
- ✓ **Science-based night work lighting** — per-light variation with 3200K desk lamp + ambient fill, mode-specific transitions, scene drift, mode→scene overrides
- ✓ **Plant app widget** — polls the external Vercel-hosted plant care app, shows total / needs-water / overdue counts + next watering, and opens the full app in an in-dashboard iframe modal
- ✓ **Pi-hole DNS ad blocker** — Pi-hole v6 in Docker (host networking) on the Latitude, 2M+ domains blocked across curated blocklists (HaGeZi TIF disabled — false positives on email trackers; anudeepND functionality allow-adlist active), DNS upstream is a local **Unbound** DNSSEC-validating recursive resolver (`127.0.0.1#5335`, sidecar in same compose file), Network widget on dashboard, local DNS records in Pi-hole (homehub.lan, etc. — but post-2026-06 Google Wifi migration the router NXDOMAINs `.lan`, so use mDNS `homehub-dashboard.local`), Settings page management for DNS records, blocklists, and exact-domain allowlist, network-wide DNS via the Google Wifi router (no per-device config)
- ✓ **Test suite expansion** — 101 tests across 8 files (automation, music mapper, scheduler, weather, pihole, API routes, WebSocket). GitHub Actions CI runs full suite on push
- ✓ **Observability tooling** — python-json-logger (structured JSON to file), Uptime Kuma monitoring on port 3002 (Home Hub + Pi-hole health checks with alerting), vite-plugin-visualizer for bundle analysis
- ✓ **Ops tooling** — py-spy for production profiling, httpie for readable API testing (requirements-ops.txt on Latitude)

### Phase 2a: Post-Cutover Cleanup (Complete)

The SvelteKit parity pass shipped in commit `b96d062` and the React tree
was retained briefly as rollback insurance. After a clean burn-in window
(2026-04-07 evening → 2026-04-08 morning) crossing both the 22:00
winddown routine and the 06:40 morning routine — automation, WebSocket,
Sonos, Hue, and the Threlte sleeping background all verified — the
cleanup landed:

- `frontend/` deleted (entire React tree)
- `experiments/threlte-sleeping/` deleted (`MoonScene.svelte` lives in
  `frontend-svelte/src/lib/backgrounds/` now)
- `backend/main.py` `/assets` mount branch dropped; only `/_app` remains
- `FRONTEND_BUILD` defaults flipped to `frontend-svelte/build` in
  `backend/config.py` and `.env.example`
- `CLAUDE.md` + `README.md` refreshed: commands, tech stack table,
  file-structure tree, architecture diagram
- Bonus fixes bundled in: `sw.js` precache shell (`/index.html` → `/`),
  `Slider.svelte` a11y label association, and `winddown_routine.py`'s
  stale `sonos.speaker` attribute (now uses `await sonos.set_volume()`)

### Phase 3: Intelligence & Voice (Complete — April 2026)

- ✓ **Event Query API** (Phase 3a) — 6 endpoints under `/api/events/` for aggregation, pattern detection, filtering, and timeline visualization over all 4 event tables
- ✓ **Rule Engine v1** (Phase 3b) — `RuleEngineService` learns time-based mode patterns from 30 days of activity events (70%+ confidence, 3+ samples). Regenerates every 6h. `LearnedRule` table with day_of_week + hour → predicted_mode. 7 REST endpoints under `/api/rules/`
- ✓ **Nudge Notification System** (Phase 3c) — `mode_suggestion` WebSocket message when idle and a rule matches. `ModeSuggestionToast.svelte` with accept/dismiss buttons.
- ✓ **Persistent Suggestion Surface + History** (Phase 3c.2, May 2026) — `rule_suggestions` table records every fire (`pending`/`accepted`/`dismissed`/`expired`/`superseded`); `ModeSuggestionCard.svelte` renders an inline banner on the Home dashboard above the widget grid until resolved (toast suppresses on `/` to avoid duplication, stays for cross-page coverage). 60-minute server-side auto-expiry on the 60s automation tick; boot-time `restore_pending_on_boot()` re-broadcasts so deploys don't drop the active card. Settings page surfaces a `RuleSuggestionHistoryCard` showing the last 50 fires with status pills.
- ✓ **Analytics Dashboard Page** (Phase 3d) — `/analytics` route. Originally mode distribution donut, quick stats, hourly patterns, learned rules, recent activity, top Sonos/scenes. Redesigned April 15 as a live decision pipeline dashboard: SVG confidence ring at top showing fused confidence (0-100%), 5 signal cards (process, camera, audio ML, behavioral predictor, rule engine) with animated confidence bars and agreement indicators, output card showing effective mode + lights, decision history. Historical analytics moved to a collapsible section below.
- ~~Fauxmo Alexa integration~~ — **Retired 2026-09-08 under #53.** Production already had the feature disabled with no listeners; the authenticated Custom Alexa Skill covers the current voice surface. The old emulated WeMo service, dependency, health/config plumbing, and dormant LAN write path were removed rather than revived.
- ~~**WiFi Presence Detection**~~ (Phase 3e) — **Retired 2026-04-28** (`b8fdbfe`). iOS Shortcut webhooks flapped despite three rounds of mitigation; ARP probing alone wasn't worth the plumbing. Home/away as a concept is gone — Hue native geofencing handles arrivals/departures outside Home Hub. See git history for the original implementation.
- Override pattern analysis tracked via `override_rate` in patterns API. v1 was nudge-only; auto-apply shipped April 15 via confidence fusion (Phase 4.5 ML Phase 3)

### Phase 4: Game Day (May 2026, ahead of schedule)

Originally targeted July–August 2026. Phase A + Phase B both shipped in early May; preseason 2026-08-13 is now a tuning-and-validation window rather than a build window.

- ✓ **Phase A complete (2026-05-06)** — spec, interface contracts, mockup placeholder. See `docs/GAMEDAY_SPEC.md`. v1 scope: TD + FG + kickoff + end-of-game. Pre-game ambient + commercial deferred to v2. Mode trigger: auto-flip 30 min pre-kickoff via ESPN schedule + manual override. Mode integration: first-class, priority 6 (top auto-detected slot).
- ✓ **Phase B complete (2026-05-07)** — full worktree-fleet experiment validated end-to-end (see `docs/AGENT_STRATEGY.md` Part 4 for retrospective):
  - Slice A: `GameDayService` with ESPN polling, `/api/gameday/*` routes, T-30 pre-kickoff auto-flip, T+30 post-game auto-clear that no-ops if user manually overrode mid-game, real-fixture parser test against 2025-09-07 Colts game.
  - Slice B: `CelebrationOrchestrator` with custom light + TTS sequences for TD/FG/kickoff/end-of-game; 8s cooldown; lighting-curator-reviewed Colts-blue palette; `_COLTS_BLUE_SAT=215` matching gaming-retune precedent.
  - Slice C: SvelteKit `/gameday` page + Svelte store + WS subscription; preserved field-bleed layout; in-game and no-game branches.
  - Slice D: pure Threlte `FootballField` component — top-down low-poly field, vertical yard lines, Colts-blue + neutral endzone tints, ball marker easing toward possession-derived position, HTML scoreboard overlay.
  - Integration: `bootstrap.py` wires both services + registers callbacks; `init.js` central WS dispatcher routes `gameday_state`/`gameday_play`/`gameday_celebration` into the store; `+page.svelte` imports the FootballField component.
  - **Dynamic celebration TTS volume** (Decision 1.8, also 2026-05-07): `celebration_volume_policy.py` is a pure function that scales Sonos volume by WPA (when ESPN's win-probability has indexed the play) or margin+time fallback, with apartment-context modifiers (sleeping/DND/late-night/camera-absent suppressions or caps) and silent on losing blowouts. WPA is sourced from ESPN's `summary.winprobability[]` array, sign-flipped for away games. See GAMEDAY_SPEC.md §9.
- ✓ **Phase C complete (2026-05-07)** — `gameday` added to FloatingNav (Trophy icon between Music and Analytics), MODE_CONFIG entry in `theme.js` with Colts blue (#003594) + silver/gold generative palette, `HOMEHUB_MODE` Alexa slot + lambda `VALID_MODES` + disambiguation prompt. Synonyms: "game day", "colts", "colts game", "football", "football mode". Verified end-to-end via Alexa: "set relax mode" round-tripped to `activity_events` with `source=alexa:SetModeIntent` (the verification surfaced and led to fixing a latent source-attribution bug in `set_manual_override` — see commit `31a1edf`).
- **Live preseason validation 2026-08-13** — first real Colts game. Synthetic test endpoint (`POST /api/gameday/test/{event}`) exercises the full pipeline today; preseason is for iterating on palette/TTS/timings against reality with the lighting-curator subagent.

### Phase 4.5: Machine Learning (April-September 2026)

ML capabilities to replace hardcoded rules with learned behavior and add new
sensing (camera, audio classification). Full specification in **`docs/ML_SPEC.md`**.

- ✓ **ML Phase 1 (Code complete):** Behavioral mode prediction (LightGBM, **shadow mode — not yet promoted, pending ~500 activity events**), adaptive lighting preferences (EMA — **active**), ML decision logger, model manager (nightly retraining at 4 AM), feature builder, full `/api/learning/` REST API, `ml_decisions` + `ml_metrics` DB tables. Original Phase 1 exit criteria ("audio classifier active, behavioral outperforming rules") are not yet met — both predictors sit in shadow mode
- ✓ **ML Phase 2 (Code complete; sensing authority updated 2026-08-30):** Smart screen sync K-means (**active**), music selection bandit Thompson sampling (**active**), YAMNet audio scene classification (**shadow mode**), Latitude YOLO26n-pose/OpenVINO person authority (**active when enabled**) with MediaPipe supporting Couch localization, and source-qualified Desktop Desk/Bed localization. Desktop Bed supplies location under #201. See [camera location and posture](#camera-location-and-posture-80) for active and historical uses. The standard camera-lux multiplier is active for `relax` only; gaming/watching have a distinct bedroom-lux screen-sync envelope where supported, and working has no standard camera-lux multiplier.
- **Historical Relax rule.** The original bedroom camera provided both Bed
  and posture. Current Desktop Bed cannot trigger Relax or Watching sleep.
  Keep this record separate from any future sleep
  inference design.
- **ML Phase 3 (historical April–May snapshot):** ✓ Confidence fusion — **4-signal** weighted ensemble (`ConfidenceFusion`) combining process detection, camera, audio classifier, and rule engine. Behavioral predictor lane stripped 2026-04-27 after a single-class collapse audit; presence lane removed 2026-04-28 with the original home/away retirement. Weights renormalized to `process 0.438 / camera 0.250 / audio_ml 0.187 / rule_engine 0.125`. Auto-apply at 95%+ when idle and stale-process override at high agreement were historical actuation paths; the current authority contract is shadow-only as documented above. ✓ Live pipeline dashboard with SVG confidence ring and per-signal gauge cards. ✓ **Nightly accuracy-driven weight-learning shipped** — `fusion_weight_tuning` ScheduledTask at 3:30 AM derives per-source accuracy from `MLDecision.factors.signal_details` over 14 days, calls `update_weights_from_accuracy()`, and persists per-source rows to `ml_metrics` (`561d4f1`, 2026-04-28). Manual trigger at `POST /api/learning/retune-weights`. ✓ **Override rate + A/B comparison endpoints shipped** — `/api/learning/override-rate` (7d + 30d windows) was treated as the primary autonomy gate metric; `/api/learning/compare` runs fusion vs rule-engine-only vs priority-only on the same backfilled rows. ✓ **Predictor calibration shipped 2026-04-28** (`82c72ed`) — train/serve feature parity (4 features no longer default to 0 at inference), `SUGGEST_THRESHOLD` 0.70→0.30, full-class softmax distribution logged into `MLDecision.factors.distribution`, stale-encoder gate refuses to load models whose `label_encoder` references retired modes. ✓ **Rule-engine fusion vote stays fresh during manual overrides** (`b8c285a`, 2026-04-29). ✓ **Rule-engine fusion lane verified end-to-end and bootstrap guardrail added** (`7282b11`, 2026-05-03) — after the 4/29 fix, prod still showed `never_reported=["rule_engine"]` on the old PID. A test rule inserted into the live slot fired correctly on the new PID (DIAG entry → MATCH → `report_signal ok` → `log_decision ok`), confirming the wiring is sound; the silence on the older process remains unexplained but is no longer reproducible. The DIAG logs were replaced with a single WARN at the MATCH point that fires only if `_fusion is None or _ml_logger is None`, so any future bootstrap wiring drift surfaces immediately in journalctl instead of silently parking the lane in `never_reported`. ✓ **Predictor class-balanced training shipped 2026-05-06** (`d3e1c7f`) — inverse-frequency sample weights in `_train_sync` so minority classes (watching/relax/gaming) aren't starved by working-class dominance; per-class val accuracy logged to journalctl per retrain. ✓ **Predictor truth-tagging architectural fix shipped 2026-05-06** (`80e8db7`) — predictor is idle-gated, so the prior "tag with leaving mode" semantic produced `actual_mode='idle'` for every predictor row, making the standard accuracy query report 0% on a 72%-accurate model. New predictor-specific path in `MLDecisionLogger.on_mode_change` tags ml-source rows with the entering mode on idle → predictable-mode transitions; historical backlog re-tagged via one-shot SQL migration. Its former remaining-work and threshold-lowering claims are superseded by the August 1 roadmap snapshot; the August 14, 2026 Product Experience Contract and Roadmap are current.
- All inference remains local to HomeHub-controlled hosts (Latitude and/or Windows desktop as appropriate), privacy-first, with no cloud inference requirement; fallbacks and authority degradation are subsystem-specific rather than a blanket silent fallback.

### Superseded Phase 5 planning band

The former “Polish & Expand” list mixed shipped work, research, and unranked
ideas. It is superseded by the August 1, 2026 roadmap snapshot and the current
August 14, 2026 Roadmap. Retained ideas and issue links live in
[Future_Development.md](Future_Development.md); cross-system policy remains in
this document.

## Technical Limitations & Constraints

- **Hue bridge identity** — a missing trust chain or conflicting retained ID stops Hue access. Use the [read-only migration check](HUE_HTTPS.md) before a rollout.
- **Sonos UPnP** — No authentication, but also no encryption. LAN-only by design.
- **SoCo Apple Music support** — Can play individual tracks and queue cloud favorites via `add_to_queue` (v0.26.0+). Apple Music *shortcut* favorites (artist/station containers) have no static URI and cannot be queued via SoCo — those are flagged in the mode→playlist mapper UI. Cannot browse the Apple Music catalog; that requires the $99/year Apple Music API. Now Playing metadata for plain HTTP streams (iTunes previews, TTS MP3s) is populated via DIDL-Lite envelope (shipped Phase A, 2026-05-12).
- **SQLite concurrency** — Single-writer. Fine for one user, but event logging at high frequency (every light poll) may need batching or a write queue.
- **Screen capture for ScreenSync requires `mss` on the Windows desktop agent.** The central backend may remain headless Linux (as it already is); the desktop capture agent posts color/luma to the backend over HTTP. A future central-host move would therefore need endpoint/reconnect compatibility, not Windows screen capture on the new server.
- **Edge-tts requires internet** — TTS falls back to gTTS (also internet). No offline TTS option currently.
- **1080p landscape primary** — Animated backgrounds and layout designed for this resolution. Must degrade gracefully on mobile.
- **Indiana timezone** — America/Indiana/Indianapolis has unique DST rules. All scheduling must use this timezone explicitly.
- **Google Wifi DNS model (post-2026-06 migration)** — the apartment runs behind a self-owned Google Wifi (`192.168.86.0/24`, double-NAT). Google Wifi proxies DNS, so clients see `.86.1` and per-device Pi-hole attribution is lost. Accepted #229 topology (2026-09-04): primary upstream DNS is Pi-hole `192.168.86.210`; secondary is `8.8.8.8`. Repeated router-path tests matched Pi-hole blocking with 0/20 sampled secondary leaks while Pi-hole was healthy; a controlled Pi-hole outage then proved fresh DNS continued through the secondary resolver, and filtering resumed after recovery. The router answers `.lan` with authoritative NXDOMAIN, so `.lan` names resolve only for clients pointed directly at Pi-hole. The working zero-config hostname is mDNS (`homehub-dashboard.local:8000`, avahi on the Latitude); never put `.local` records in Pi-hole. On iPhone/Safari, iCloud Private Relay can bypass local DNS; for Project Mercury, disable the per-network **Limit IP Address Tracking** setting when Pi-hole filtering is desired.
- **Google Guest Wi-Fi boundary (#232)** ? `Mercury_Guest` is isolated on `192.168.87.0/24` and still inherits router/Pi-hole DNS filtering. Do not add the Latitude as a Google Shared Device. Guest app reachability is intentionally internet-mediated through the separate loopback guest gateway and one-use invitation/session flow; the Settings Network & Guest Access surface must distinguish local gateway health from successful public Cloudflare/DNS reachability before reporting the guest app ready or minting a QR.
- **Pi-hole on same machine** — Pi-hole Docker runs on the Latitude alongside Home Hub. Direct Pi-hole clients lose that resolver when the Latitude/Docker stack is absent, but Google Wifi now uses `192.168.86.210` only as its primary upstream and keeps `8.8.8.8` as independent fallback. Controlled desktop and iPhone outage tests plus the #229 primary/fallback validation proved ordinary DNS survives Pi-hole loss and filtering resumes after recovery.

## Non-Goals

- **Not a multi-user platform** — No user accounts or multi-tenant identity model. Write endpoints still use API-key gating with trusted-LAN bypass.
- **Not a generic smart home hub** — No support for arbitrary device types, protocols, or brands beyond Hue and Sonos
- **Not a full smart home OS** — Not replacing Home Assistant, HomeKit, or SmartThings. This is a personal dashboard and automation layer.
- **Not an Alexa replacement** — Alexa handles general voice commands. Home Hub extends it through the authenticated Custom Skill.
- **Not a sports app** — Game Day is for the Colts experience, not a general sports tracker
- **Not a music streaming service** — Sonos and Apple Music handle playback. Home Hub orchestrates what plays and when.

## Household hosting (#140)

Home Bar owns menu, Last Call and closure. Invited pages refresh notices independently of ticket progress. Household shows live party and guest connection counts. Owner playback under /api/music/hosting uses explicit favorite identity, queue-preserving selection, current manual authority and time-of-day volume limits. Social selection alone does not confirm playback.

Only the directly loaded signed-in HTTPS Household document permits a local microphone check. It requires explicit activation during Social, expires after 90 seconds and retains or uploads no audio. The optional meter preview uses a locally selected browser input and shows what a sustained rise could mean without requesting a volume change. Music alone can cause a rise. The separate adjustment button can request one increase of up to two points. The server checks party, playback, mute, expected level and cap again. Last Call prevents a lift. No continuous monitoring or source separation.

When Sonos is paused, Household offers explicit resume or a selected party favorite. Only a unique match to an automatic Social mapping is preselected. The hosting reads accept HomeHub’s authenticated same-origin browser GET policy. Commands keep their existing owner checks.
