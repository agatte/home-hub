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
