/** Validate the existing Sonos status response without inventing a track or playback state. */
export function musicPlaybackReport(value) {
  if (!value || !['PLAYING','PAUSED_PLAYBACK','STOPPED','TRANSITIONING','NO_MEDIA_PRESENT'].includes(value.state) ||
      !Number.isFinite(value.volume) || value.volume < 0 || value.volume > 100 ||
      typeof value.track !== 'string' || typeof value.artist !== 'string' || typeof value.album !== 'string') return null
  const rawArt = typeof value.art_url === 'string' ? value.art_url : ''
  const art = rawArt.startsWith('https://') || rawArt.startsWith('http://') ||
    (rawArt.startsWith('/') && !rawArt.startsWith('//') && !rawArt.includes(String.fromCharCode(92))) ? rawArt : ''
  const position = seconds(value.position)
  const duration = seconds(value.duration)
  const timing = position !== null && duration && position <= duration ? {position,duration} : {}
  return {...timing,state:value.state,track:value.track,artist:value.artist,album:value.album,art_url:art,volume:value.volume}
}

/** Receipt age, not a guarantee of physical playback. */
export function recentPlaybackReport(report, receivedAt, now, available) {
  return available && report && receivedAt !== null && now >= receivedAt && now - receivedAt <= 30000 ? report : null
}

export const queueUnconfirmed = 'The addition was not confirmed. Check the Sonos queue before trying again.'

/** @param {{status?:unknown, reason?:unknown} | null | undefined} receipt */
export function verifiedPlay(receipt, confirmation = 'Playback verified.') {
  if (receipt?.status !== 'started') return ''
  if (receipt.reason === 'manual_queue_reused') return 'Sonos is playing the queued copy.'
  return receipt.reason === 'advancing_playback_verified' ? confirmation : ''
}

// The same player serves Listening and Household. A hold happens before
// playback. An uncertain reply can follow an actual queue or volume change.
const held = new Map(Object.entries({
  owner_required: 'Unlock owner controls under More, then return to Music.',
  catalog_unavailable: 'Apple Music didn’t return a usable catalog response. Try again later or browse Sonos playlists.',
  catalog_speaker_unverified: 'Apple Music playback hasn’t been verified for this Sonos system. You can still browse Sonos playlists.',
  catalog_changed: 'Apple’s current listing no longer matches this selection. Search again before playing.',
  favorite_changed: 'That Sonos favorite was removed, renamed or could not be verified. Refresh the list in Sonos.',
  selection_expired: 'These results expired. Search again for fresh choices.',
  selection_used: 'That selection was already submitted. Check Sonos before searching again.',
  choice_not_visible: 'This selection is no longer available. Search again.',
  sonos_list_empty: 'HomeHub couldn’t verify any usable playlists or favorites. Check the room and saved items in Sonos, or search for a song.',
  dnd_active: 'Do Not Disturb is on.',
  sleeping_active: 'HomeHub is in Sleep.',
  authority_unavailable: 'HomeHub couldn’t confirm permission to start music.',
  manual_append_unverified: 'HomeHub couldn’t verify the selection and the current queue. Nothing was added.',
  room_unavailable: 'The room is unavailable for playback. Check HomeHub status.',
  changed: 'The room or another audio action changed before playback.',
  sonos_busy: 'Sonos already has an active or retained source. HomeHub did not replace it.',
  sonos_queue_changed: 'The Sonos queue changed. HomeHub left it untouched.',
  sonos_queue_owned: 'The existing Sonos queue belongs to another session.',
  sonos_muted: 'Sonos is muted. HomeHub left mute unchanged.',
  manual_source_unavailable: 'HomeHub couldn’t verify a supported speaker source. Check the active room and source in Sonos.',
  manual_selection_unavailable: 'This music selection could not be verified.',
  manual_queue_changed: 'The queue or source changed before playback.',
  manual_queue_capacity: 'This selection exceeds HomeHub’s manual queue limit of 2,048 tracks. Nothing was added.',
  manual_playlist_unverified: 'HomeHub couldn’t verify the playlist contents or fit them in the queue. Try a shorter playlist.',
  manual_volume_unavailable: 'HomeHub couldn’t verify a safe starting volume. Check Sonos.',
  volume_source_changed: 'The speaker changed before volume could be adjusted.',
  volume_evidence_unavailable: 'The speaker state could not be verified for volume adjustment.',
  travel_mode_active: 'HomeHub is in travel mode.',
  returning_home_active: 'HomeHub is still returning home.',
  apartment_away: 'HomeHub is in Away.',
  house_authority_unavailable: 'The current occupancy state could not be verified.',
  tts_active: 'A spoken announcement is using Sonos.',
  ambient_playback_owned: 'An ambient audio operation is using Sonos.',
  sonos_volume_zero: 'Sonos volume is zero. HomeHub left it unchanged.',
  sonos_volume_above_policy: 'The permitted start volume changed before playback.',
  volume_cap_source_changed: 'The speaker or queue changed before volume could be adjusted.',
  volume_cap_evidence_changed: 'The speaker changed before volume could be adjusted.',
  volume_cap_evidence_unavailable: 'The speaker state could not be verified for volume adjustment.',
  volume_cap_authority_changed: 'Another audio action took priority before volume could be adjusted.',
  volume_cap_selection_changed: 'The music selection changed before volume could be adjusted.',
  volume_cap_unavailable: 'Automatic start-volume adjustment is unavailable.',
  volume_or_authority_unavailable: 'The allowed start volume or playback authority could not be verified.',
  audio_ownership_busy: 'Another audio operation owns Sonos right now.',
  authority_changed: 'Another audio action or house-state change took priority.',
  runtime_policy_refused: 'The current house or audio policy does not allow music to start.',
  sonos_unavailable: 'Sonos is not available right now.',
  queue_context_unavailable: 'The Sonos queue could not be verified.',
  sonos_play_mode_owned: 'Turn off shuffle and repeat in Sonos to play these songs in order.',
}))
// These checks follow a reported add and run before the Play command.
const added = new Map(Object.entries({
  song_queue_rows: 'HomeHub couldn’t verify that the previous entries were still in order.',
  song_queue_final_rows: 'The final queue check couldn’t verify the order of the tracks.',
  container_queue_size: 'The queue length didn’t match the reported track count.',
  container_queue_position: 'HomeHub couldn’t verify a unique starting position for the new tracks.',
  container_queue_identity: 'HomeHub couldn’t verify every track in the selection.',
}))
const uncertain = new Map(Object.entries({
  manual_volume_unavailable: 'HomeHub couldn’t confirm a safe starting volume. The queue may have changed.',
  volume_source_changed: 'The speaker source changed during the volume check. The queue may have changed.',
  volume_evidence_unavailable: 'Sonos didn’t report the volume. The queue may have changed.',
  volume_cap_unverified: 'The volume adjustment could not be confirmed. HomeHub did not proceed to playback.',
  volume_cap_outcome_unknown: 'The volume adjustment could not be confirmed. HomeHub did not proceed to playback.',
  volume_unverified: 'The volume adjustment could not be confirmed. HomeHub did not proceed to playback.',
  manual_queue_error_800: 'Sonos returned error 800 while adding music. Check the queue before retrying.',
  manual_append_unverified: 'Sonos couldn’t confirm the addition. Check the queue before retrying.',
  manual_stop_unverified: 'The previous source could not be stopped safely.',
  manual_play_mode_unverified: 'The new playback order could not be verified.',
  manual_queue_changed_before_play: 'HomeHub couldn’t verify the queue and playback source.',
  container_queue_receipt: 'Sonos didn’t confirm how many tracks it added and where they start.',
  song_queue_receipt: 'HomeHub couldn’t confirm the song’s queue position.',
  song_queue_snapshot: 'HomeHub couldn’t read the first queue entry after the request.',
  song_queue_size: 'The queue length didn’t match the expected one-song addition.',
  song_queue_revision: 'Sonos didn’t confirm a new queue version after the request.',
  song_queue_first: 'The first queue entry didn’t match the expected entry.',
  song_queue_pages: 'HomeHub couldn’t read the full queue at one consistent version.',
  song_queue_identity: 'The reported position didn’t confirm the selected Apple Music song.',
  song_queue_prior: 'HomeHub couldn’t match the previously loaded track to its queue entry.',
  song_queue_cursor: 'The speaker’s current track number didn’t match its expected position.',
  song_queue_mode: 'The shuffle or repeat setting didn’t match the original setting.',
  song_queue_metadata: 'The loaded track details didn’t match the earlier reading.',
  song_queue_source: 'The loaded audio source or track didn’t match the earlier reading.',
  song_queue_state: 'The speaker’s playback state, volume or mute setting didn’t match.',
  song_queue_ownership: 'HomeHub couldn’t confirm the same speaker and queue state.',
  song_queue_readback: 'HomeHub couldn’t verify the speaker’s state after the request.',
  song_queue_authority: 'HomeHub could no longer confirm permission to start playback.',
  song_queue_target: 'The final check couldn’t verify the selected track at its queue position.',
  song_queue_version: 'HomeHub couldn’t confirm the final queue size and version.',
  song_queue_final_source: 'The final speaker check couldn’t confirm the same playback source and settings.',
  manual_play_unverified: 'Sonos did not confirm the new playback command.',
  playback_start_unverified: 'Sonos did not confirm advancing playback.',
}))

/** @param {{status?:unknown, reason?:unknown} | null | undefined} receipt */
export function playbackProblem(receipt, queueOnly = false) {
  const reason = typeof receipt?.reason === 'string' ? receipt.reason : ''
  if (receipt?.status === 'suppressed') return held.get(reason) ?? ''
  if (receipt?.status === 'indeterminate' && reason === 'container_queue_over_capacity') {
    return 'Sonos reported adding music beyond HomeHub’s manual queue limit of 2,048 tracks. Check the Sonos queue and do not retry.'
  }
  const issue = added.get(reason)
  if (receipt?.status === 'indeterminate' && issue) return 'Sonos reported adding music. ' + issue + ' HomeHub didn’t start playback. Check the Sonos queue before retrying.'
  if (queueOnly && (receipt?.status !== 'indeterminate' || !uncertain.has(reason))) return queueUnconfirmed
  const message = uncertain.get(reason) || 'Playback was not confirmed.'
  if (reason === 'manual_queue_error_800' || reason === 'manual_append_unverified') return message
  return message + ' Check Sonos before retrying.'
}

/** @param {{status?:string, reason?:string}} result */
export function checkSavedLink(result) {
  return result?.status === 'indeterminate' && result.reason === 'manual_queue_error_800'
}

/** @param {string | undefined} other */
export function savedLinkHelp(other) {
  if (other === 'playlist' || other === 'favorite') {
    return 'Another saved Sonos ' + other + ' has the same name. Compare it before playing. Its contents may differ.'
  }
  return 'No clear alternative in this list. Search for the title in the Sonos app, outside Favorites. If it plays, save the new result and browse again in a few minutes.'
}

/** @param {{hint_seconds?:number}[]} rows */
export function hintLifetime(rows) {
  return rows.reduce((seconds, row) => Math.min(seconds, row.hint_seconds ?? 120), 120) * 1000
}

/** @template {object} T
 * @param {T[]} rows */
export function clearHints(rows) {
  return rows.map(row => Object.assign({}, row, { needs_check:false, possible_match:false, alternative:undefined }))
}


/** @param {unknown} value */
function seconds(value) {
  if (typeof value !== 'string' || !/^\d{1,3}:[0-5]\d:[0-5]\d$/.test(value)) return null
  const [hours, minutes, secs] = value.split(':').map(Number)
  return hours * 3600 + minutes * 60 + secs
}
