# Apple Replay sync (#431)

[Capture-first milestone #431](https://github.com/agatte/home-hub/issues/431) · [Music Intelligence parent #254](https://github.com/agatte/home-hub/issues/254)

The owner’s one-time retrieval returned HTTP 200 and 100 ordered items with unique
Apple song IDs. The first three titles matched the owner’s screenshot. The
implementation uses the Apple Music page’s serialized playlist and track
descriptors. The checked-in test constructs an invented playlist from that
structure. The private playlist still needs a separately authorized operational
witness.

## Behavior

- The backend starts its Replay task after startup is ready, only when
  `APPLE_REPLAY_SYNC_ENABLED=true` and the separately provisioned private
  file `data/apple_replay_url` supplies a valid link. Accepted URLs are annual
  `https://music.apple.com/<storefront>/playlist/replay-<year>/pl.rp-<id>` links
  without query, fragment, user information or explicit port. Retrieval allows one
  direct TLS request with a 15-second total deadline, up to 4 MiB of HTML and no
  redirects. An accepted page identifies the same playlist and contains one
  complete ordered list of 100 unique exact IDs and song metadata.
- A valid refresh is due seven days after the last success. The backend checks
  on startup and hourly, so an overdue run catches up. Failed attempts retry
  after at least one day. The attempt is claimed in SQLite before retrieval.
  Failed retrieval or validation leaves the last complete snapshot intact.
  The freshness window is 21 days after its last successful verification.
- The existing `app_settings` row `apple_replay_rank_capture_v1` holds the
  latest song IDs, titles and artists, a hashed playlist identity and year,
  refresh timestamps, and the four most recent changes in rank order. An
  unchanged refresh advances verification time and adds no rank history or
  weight. A successful replacement after a grant or year change starts a new
  history. The annual share link stays in the private grant file. SQLite and
  application logs omit the link and the fetched HTML. The existing privileged
  SELECT-only endpoint at `/api/debug/query` can read the stored ranks, and full
  SQLite backups retain them. Those database backups omit the raw grant URL.
- Canonical taste can apply up to 0.15 of rank preference to an existing exact
  iTunes song identity with matching title and artist. A rejection of that
  track, an explicit rejection of that artist, or a negative preference blocks
  the bonus. Feedback on other tracks still contributes to ordinary artist
  preference.
  Rank contributes zero behavioral weight, familiarity, artist depth, context,
  and playback trust. The integration writes no listening, feedback, approval,
  bandit, or presence events and issues no playback commands.
  Shared discovery, live-context, music-request and curator previews publish
  their existing preferences, scores and reasons computed without Replay. The
  order and selection of returned suggestions can still reflect learned taste.
- The configured year is pinned until the owner supplies another grant.
  The process reads the grant at startup. Deletion or replacement takes effect
  on restart. A grant for a different playlist or year has to produce a
  complete snapshot before its ranks affect taste. Restarting with the flag off
  or the grant absent disables the Replay task and taste reader. Local captures
  and backups stay in place. Apple-side unsharing can surface as a refresh
  failure within the existing freshness window. Local data removal requires
  separate approval.

## Operator validation after separate approval

1. The owner creates `data/apple_replay_url` as a regular file owned by the
   HomeHub service account on the Latitude, with mode 0600 or stricter, and
   puts the bare annual share link on one line. The POSIX reader refuses
   symlinks and checks ownership and mode on the opened file before reading.
   Windows development validation uses disposable regular-file fixtures and
   leaves ACL enforcement unverified. Set `APPLE_REPLAY_SYNC_ENABLED=true` in the
   service settings. Keep the link out of shell history, process arguments,
   screenshots, application logs, and issue comments. Start the approved build
   through the existing deployment procedure.
2. Witness normal startup and `Apple Replay refresh succeeded; ranks changed`
   in the service journal. In a read-only SQLite session on the service's
   database, use the query below to confirm the selected year, 100 unique IDs,
   and one rank history entry for a new grant. Compare the first three ranks
   against Apple Music on the owner's screen. Record only the success time,
   counts, and whether rank order matched.
   Confirm the canonical taste match for an already known exact candidate and
   check that it carries no new playback eligibility.
3. Leave the process running through the next real due window. Witness a second
   successful refresh at least seven days after the first, allowing up to one
   hour for the normal check. An unchanged order should keep the history length
   and preference steady. A changed order should append one bounded history
   entry and give each track its new rank. Confirm that logs and health output
   omit the link and song data.
4. During an approved rollback or revocation check, turn the flag off, remove
   the grant, and restart. Confirm that there is no Replay task or fresh rank
   contribution. Check that the stored row’s refresh timestamp stops advancing.

```sql
SELECT json_extract(value, '$.good.year') AS year,
       json_extract(value, '$.good.checked_at') AS checked_at,
       json_array_length(value, '$.good.rank_history') AS rank_snapshots,
       json_array_length(value, '$.good.tracks') AS track_count,
       (SELECT count(DISTINCT json_extract(track.value, '$.track_id'))
        FROM json_each(app_settings.value, '$.good.tracks') AS track) AS unique_ids
FROM app_settings
WHERE key = 'apple_replay_rank_capture_v1';
```

For the private visual comparison, select `$.good.tracks[0].title` through
`$.good.tracks[2].title` with `json_extract` on that same row. Keep the
titles on the owner's screen.

Replay captures cumulative annual ranks. The original #431 evidence for
individual native iPhone plays during travel, overlap and meaningful listening
qualification, and independently verified effect on HomeHub suggestions remains
open.
