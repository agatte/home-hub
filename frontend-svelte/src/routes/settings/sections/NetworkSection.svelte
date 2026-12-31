<script>
  import { onMount } from 'svelte'
  import { Network } from 'lucide-svelte'
  import { apiGet, apiPost, apiDelete } from '$lib/api.js'
  import { dismissRequestToast, requestDetail, requestMessage } from '$lib/requestErrors.js'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import SettingGroup from '$lib/components/settings/SettingGroup.svelte'
  import SettingButton from '$lib/components/settings/SettingButton.svelte'
  import DnsHostRow from '$lib/components/settings/DnsHostRow.svelte'
  import BlocklistRow from '$lib/components/settings/BlocklistRow.svelte'

  const HAGEZI_TIF = {
    url: 'https://raw.githubusercontent.com/hagezi/dns-blocklists/main/domains/tif.txt',
    label: 'Hagezi TIF (opt-in, disabled)',
  }
  const RECOMMENDED_LISTS = [
    { url: 'https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/multi.txt', label: 'Hagezi Multi' },
    { url: 'https://big.oisd.nl/', label: 'OISD Full' },
    { url: 'https://v.firebog.net/hosts/AdguardDNS.txt', label: 'AdGuard DNS' },
    { url: 'https://v.firebog.net/hosts/Easyprivacy.txt', label: 'EasyPrivacy' },
    { url: 'https://v.firebog.net/hosts/Easylist.txt', label: 'EasyList' },
    { url: 'https://phishing.army/download/phishing_army_blocklist.txt', label: 'Phishing Army' },
    { url: 'https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/fake.txt', label: 'Hagezi Fake/Scam' },
    { url: 'https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.winoffice.txt', label: 'Windows Telemetry' },
  ]
  const KNOWN_LISTS = [...RECOMMENDED_LISTS, HAGEZI_TIF]

  // Pi-hole local-DNS records are maintenance-only for clients configured to
  // query Pi-hole directly. Google Wifi's default resolver does not forward
  // the apartment's historical .lan aliases to Pi-hole.

  /** @type {any[] | null} */
  let dnsHosts = null
  /** @type {any[] | null} */
  let blocklists = null
  /** @type {any[] | null} */
  let allowDomains = null
  /** @type {any | null} */
  let guestAccess = null
  let newDnsHostname = ''
  let newDnsIp = ''
  let newBlocklistUrl = ''
  let newAllowDomain = ''
  const sources = {
    guest: { path: '/api/guest/status', label: 'guest access' },
    dns: { path: '/api/pihole/dns', label: 'local DNS' },
    lists: { path: '/api/pihole/lists', label: 'blocklists' },
    allow: { path: '/api/pihole/allow', label: 'the allowlist' },
  }
  /** @typedef {keyof typeof sources} Group */
  /** @typedef {{text: string, warning: boolean}} Notice */
  /** @typedef {(uncertain: boolean) => Notice} Verify */
  /** @type {Partial<Record<Group, Notice>>} */
  let notices = {}
  // A failed read can be repeated. Never retain or repeat the write itself.
  /** @type {Partial<Record<Group, {problem: () => string, verify: Verify}>>} */
  const checks = {}
  let pending = { guest: 'read', dns: 'read', lists: 'read', allow: 'read' }
  let disposed = false

  onMount(() => {
    void read('guest')
    // Keep Pi-hole reads in order. They share a backend login.
    void loadPiHole()
    return () => { disposed = true }
  })

  async function loadPiHole() {
    await read('dns')
    if (!disposed) await read('lists')
    if (!disposed) await read('allow')
  }

  /** @param {any} rows @param {string[]} fields */
  function checkedRows(rows, fields) {
    if (!Array.isArray(rows)) throw new Error('Missing records')
    const keys = new Set()
    for (const row of rows) {
      const values = fields.map(field => row?.[field])
      const key = JSON.stringify(values)
      if (!values.every(value => typeof value === 'string' && value.trim()) || keys.has(key)) {
        throw new Error('Invalid records')
      }
      keys.add(key)
    }
    return rows
  }

  /** @param {any} report */
  function checkedGuest(report) {
    const flags = ['wifi_configured', 'guest_app_ready', 'gateway_configured', 'gateway_reachable', 'public_reachable']
    if (!flags.every(key => typeof report[key] === 'boolean') ||
        report.guest_app_ready !== (report.gateway_reachable && report.public_reachable) ||
        (report.gateway_reachable && !report.gateway_configured) ||
        (report.public_reachable && !report.gateway_reachable) ||
        (report.ssid != null && typeof report.ssid !== 'string') ||
        (report.public_url != null && typeof report.public_url !== 'string') ||
        report.gateway_configured !== !!report.public_url ||
        (report.active_sessions != null && (!Number.isSafeInteger(report.active_sessions) || report.active_sessions < 0))) {
      throw new Error('Incomplete guest status')
    }
    return report
  }

  /** @param {Group} group */
  function checkAgain(group) {
    if (!pending[group] && !disposed) void read(group)
  }

  /** @param {Group} group */
  async function read(group) {
    const { path, label } = sources[group]
    const check = checks[group]
    pending[group] ||= 'read'
    notices[group] = undefined
    try {
      const report = await apiGet(path, { cache: 'no-store' })
      if (disposed) return
      if (report?.status !== 'ok') throw new Error('Missing status')
      if (group === 'guest') guestAccess = checkedGuest(report)
      if (group === 'dns') dnsHosts = checkedRows(report.dns_hosts, ['ip', 'hostname'])
      if (group === 'lists') {
        // Pi-hole can return both types for the same URL. The actions in
        // this section add or remove only block subscriptions.
        if (!Array.isArray(report.lists)) throw new Error('Missing subscriptions')
        const rows = report.lists.filter(/** @param {any} row */ row => row?.type !== 'allow')
        if (rows.some(/** @param {any} row */ row => row?.type != null && row.type !== 'block')) {
          throw new Error('Unrecognized subscription type')
        }
        blocklists = checkedRows(rows, ['address'])
      }
      if (group === 'allow') allowDomains = checkedRows(report.allow, ['domain'])
      if (check) {
        const problem = check.problem()
        const result = check.verify(!!problem)
        notices[group] = problem
          ? { warning: true, text: result.text + ' ' + problem }
          : result
        checks[group] = undefined
      }
    } catch (error) {
      if (disposed) return dismissRequestToast(error)
      // Unknown is neither empty nor editable. Drafts stay intact until a
      // fresh read confirms their exact target.
      if (group === 'guest') guestAccess = null
      if (group === 'dns') dnsHosts = null
      if (group === 'lists') blocklists = null
      if (group === 'allow') allowDomains = null
      const receipt = check ? (check.problem() || 'HomeHub acknowledged the request.') + ' ' : ''
      notices[group] = {
        warning: true,
        text: receipt + 'Could not load ' + label + '. ' +
          requestDetail(error, 'Check again before making changes.'),
      }
    } finally {
      if (!disposed) pending[group] = ''
    }
  }

  /**
   * A successful response is separate from the observed result. Hold the
   * section lock through a single fresh read even if a receipt was lost.
   * @param {Group} group
   * @param {string} action
   * @param {Array<() => Promise<any>>} writes
   * @param {Verify} verify
   */
  async function save(group, action, writes, verify) {
    if (pending[group] || checks[group] || disposed) return
    pending[group] = action
    notices[group] = undefined
    /** @type {unknown} */
    let failure
    let unconfirmed = 0
    // Navigation does not cancel a batch the owner already requested. Finish
    // each distinct write once, then skip the read if this view has closed.
    for (const write of writes) {
      try {
        const result = await write()
        if (result?.status !== 'ok') unconfirmed++
      } catch (error) {
        unconfirmed++
        if (failure) dismissRequestToast(error)
        else failure = error
      }
    }
    if (disposed) return
    // Keep the first write toast until a mounted panel can show the result.
    const prefix = action === 'seed' ? `${unconfirmed} of ${writes.length} list requests went unconfirmed. ` : ''
    function problem() {
      return unconfirmed ? prefix + requestMessage(failure, 'HomeHub did not confirm the request. Check the latest status.') : ''
    }
    checks[group] = { problem, verify }
    await read(group)
  }

  /** @param {string} name @param {boolean} present @param {boolean} adding */
  function listed(name, present, adding) {
    if (present === adding) {
      return { warning: false, text: name + (present ? ' is listed.' : ' is no longer listed.') }
    }
    return {
      warning: true,
      text: name + (present ? ' is still listed.' : ' is missing from the latest list.') + ' Check the entry before trying again.',
    }
  }

  function revokeGuestSessions() {
    return save('guest', 'revoke', [() => apiPost('/api/guest/revoke')], uncertain => {
      if (uncertain) return { warning: true, text: 'Revoking guest sessions and invitations was not confirmed.' }
      if (!guestAccess.gateway_reachable || guestAccess.active_sessions == null) {
        return { warning: true, text: 'HomeHub acknowledged revocation. Refresh to check active sessions.' }
      }
      return guestAccess.active_sessions === 0
        ? { warning: false, text: 'Guest sessions and invitations revoked. No active sessions reported.' }
        : { warning: true, text: 'Guest sessions are still active. Review access before trying again.' }
    })
  }

  function addDnsHost() {
    const hostname = newDnsHostname
    const ip = newDnsIp
    if (!hostname || !ip) return
    return save('dns', 'add', [() => apiPost(sources.dns.path, { ip, hostname })], () => {
      const present = !!dnsHosts?.some(row => row.ip === ip && row.hostname === hostname)
      if (present) {
        newDnsHostname = ''
        newDnsIp = ''
      }
      return listed('DNS record', present, true)
    })
  }

  /** @param {{ip: string, hostname: string}} record */
  function deleteDnsHost({ ip, hostname }) {
    return save('dns', 'remove', [
      () => apiDelete(`${sources.dns.path}/${encodeURIComponent(ip)}/${encodeURIComponent(hostname)}`),
    ], () => listed('DNS record', !!dnsHosts?.some(row => row.ip === ip && row.hostname === hostname), false))
  }

  /** @param {string} url */
  function addBlocklist(url) {
    return save('lists', 'add', [() => apiPost(sources.lists.path, { address: url })], () => {
      const present = !!blocklists?.some(row => row.address === url)
      if (present) newBlocklistUrl = ''
      return listed('Blocklist', present, true)
    })
  }

  /** @param {string} address */
  function deleteBlocklist(address) {
    return save('lists', 'remove', [
      () => apiDelete(`${sources.lists.path}/${encodeURIComponent(address)}`),
    ], () => listed('Blocklist', !!blocklists?.some(row => row.address === address), false))
  }

  function refreshGravity() {
    // The server allows five minutes. List contents cannot confirm a rebuild.
    return save('lists', 'gravity', [
      () => apiPost('/api/pihole/gravity', {}, { timeout: 310000 }),
    ], uncertain => ({
      warning: uncertain,
      text: uncertain ? 'Gravity refresh was not confirmed.' : 'HomeHub reported the gravity refresh complete.',
    }))
  }

  function addAllRecommendedLists() {
    const missing = RECOMMENDED_LISTS.filter(list => !blocklists?.some(row => row.address === list.url))
    if (!missing.length) {
      notices.lists = { warning: false, text: 'All curated lists were already present. No changes requested.' }
      return
    }
    return save('lists', 'seed',
      missing.map(list => () => apiPost(sources.lists.path, { address: list.url })),
      () => {
        const count = RECOMMENDED_LISTS.filter(list => blocklists?.some(row => row.address === list.url)).length
        const partial = count !== RECOMMENDED_LISTS.length
        return {
          warning: partial,
          text: `${count} of ${RECOMMENDED_LISTS.length} curated lists are present.` +
            (partial ? ' Review the list before adding missing entries.' : ''),
        }
      })
  }

  function addAllowDomain() {
    const domain = newAllowDomain.trim().toLowerCase()
    if (!domain) return
    return save('allow', 'add', [
      () => apiPost(sources.allow.path, { domain, comment: 'added from dashboard' }),
    ], () => {
      const present = !!allowDomains?.some(row => row.domain === domain)
      if (present) newAllowDomain = ''
      return listed('Domain', present, true)
    })
  }

  /** @param {string} domain */
  function deleteAllowDomain(domain) {
    return save('allow', 'remove', [
      () => apiDelete(`${sources.allow.path}/${encodeURIComponent(domain)}`),
    ], () => listed('Domain', !!allowDomains?.some(row => row.domain === domain), false))
  }

  /** @param {string} url */
  function getListLabel(url) {
    const rec = KNOWN_LISTS.find(l => l.url === url)
    if (rec) return rec.label
    try {
      const u = new URL(url)
      const parts = u.pathname.split('/')
      return parts[parts.length - 1] || u.hostname
    } catch { return url }
  }
</script>

<SettingsSection
  title="Network & Guest Access"
  description="Apartment DNS, Pi-hole filtering, and the isolated visitor access path."
  icon={Network}
>
  <SettingGroup title="Guest access" hint="Visitors join the isolated Google Guest Network. HomeHub guest controls use a separate HTTPS gateway rather than sharing the Latitude onto the guest LAN.">
    {#if notices.guest}
      <p class="muted" role={notices.guest.warning ? 'alert' : 'status'}>{notices.guest.text}</p>
    {/if}
    {#if guestAccess}
      <div class="guest-status-grid">
        <div><span>Guest network</span><strong>{guestAccess.ssid || 'Not configured'}</strong></div>
        <div><span>Wi-Fi QR</span><strong>{guestAccess.wifi_configured ? 'Ready' : 'Not ready'}</strong></div>
        <div><span>Guest app</span><strong>{guestAccess.guest_app_ready ? 'Ready' : guestAccess.gateway_reachable ? 'Public route offline' : guestAccess.gateway_configured ? 'Gateway offline' : 'Not configured'}</strong></div>
        <div><span>Active sessions</span><strong>{guestAccess.active_sessions ?? 'Unknown'}</strong></div>
      </div>
      {#if guestAccess.public_url}
        <p class="dns-note">Guest app: <code>{guestAccess.public_url}</code>. The guest password is intentionally never shown here.</p>
      {:else}
        <p class="dns-note">The guest app gateway is not configured.</p>
      {/if}
      {#if guestAccess.gateway_reachable}
        <SettingButton variant="ghost" loading={pending.guest === 'revoke'} on:click={revokeGuestSessions}>
          {pending.guest === 'revoke' ? 'Revoking…' : 'Revoke guest sessions'}
        </SettingButton>
      {/if}
    {:else}
      <SettingButton loading={!!pending.guest} on:click={() => checkAgain('guest')}>
        {pending.guest ? 'Checking guest access…' : 'Check guest access again'}
      </SettingButton>
    {/if}
  </SettingGroup>

  <SettingGroup title="Pi-hole local DNS" hint="Advanced: aliases here resolve only for clients using Pi-hole directly. Default Google Wifi clients do not resolve the historical .lan aliases through Pi-hole; HomeHub itself is available via mDNS at homehub-dashboard.local.">
    {#if notices.dns}
      <p class="muted" role={notices.dns.warning ? 'alert' : 'status'}>{notices.dns.text}</p>
    {/if}
    {#if dnsHosts !== null}
      <p class="dns-note">Existing records are shown for maintenance; adding a record here does not make it resolve through Google Wifi's default DNS.</p>

      {#if dnsHosts.length > 0}
        <div class="rows">
          {#each dnsHosts as record (JSON.stringify([record.ip, record.hostname]))}
            <DnsHostRow {record} onDelete={deleteDnsHost} disabled={!!pending.dns} />
          {/each}
        </div>
      {:else}
        <p class="empty">No custom DNS records yet.</p>
      {/if}

      <div class="add-form">
        <label class="form-field">
          <span class="form-label">Hostname</span>
          <input
            type="text"
            class="form-input"
            placeholder="custom-hostname"
            disabled={pending.dns === 'add'}
            bind:value={newDnsHostname}
          />
        </label>
        <label class="form-field form-field-sm">
          <span class="form-label">IP address</span>
          <input
            type="text"
            class="form-input"
            inputmode="decimal"
            placeholder="192.168.86.x"
            disabled={pending.dns === 'add'}
            bind:value={newDnsIp}
          />
        </label>
        <SettingButton
          variant="ghost"
          disabled={!newDnsHostname || !newDnsIp || !!pending.dns}
          loading={pending.dns === 'add'}
          on:click={addDnsHost}
        >Add</SettingButton>
      </div>
    {:else}
      <SettingButton loading={!!pending.dns} on:click={() => checkAgain('dns')}>
        {pending.dns ? 'Checking local DNS…' : 'Check local DNS again'}
      </SettingButton>
    {/if}
  </SettingGroup>

  <SettingGroup title="Blocklists" hint="Ad / tracker / malware DNS filters. Changes take effect after a gravity refresh; Pi-hole also refreshes subscribed lists on its own schedule.">
    {#if notices.lists}
      <p class="muted" role={notices.lists.warning ? 'alert' : 'status'}>{notices.lists.text}</p>
    {/if}
    {#if blocklists !== null}
      {#if blocklists.length > 0}
        <div class="rows">
          {#each blocklists as list (list.address)}
            <BlocklistRow {list} label={getListLabel(list.address)} onDelete={deleteBlocklist} disabled={!!pending.lists} />
          {/each}
        </div>
      {:else}
        <p class="empty">No blocklists configured.</p>
      {/if}

      <div class="add-form">
        <label class="form-field form-field-wide">
          <span class="form-label">Blocklist URL</span>
          <input
            type="url"
            class="form-input"
            placeholder="https://blocklist-url..."
            disabled={pending.lists === 'add'}
            bind:value={newBlocklistUrl}
          />
        </label>
        <SettingButton
          variant="ghost"
          disabled={!newBlocklistUrl || !!pending.lists}
          loading={pending.lists === 'add'}
          on:click={() => addBlocklist(newBlocklistUrl)}
        >Add</SettingButton>
      </div>

      <div class="defaults-row">
        <SettingButton variant="accent" disabled={!!pending.lists} loading={pending.lists === 'seed'} on:click={addAllRecommendedLists}>
          {pending.lists === 'seed' ? 'Adding…' : 'Seed curated lists'}
        </SettingButton>
        <SettingButton variant="ghost" disabled={!!pending.lists} loading={pending.lists === 'gravity'} on:click={refreshGravity}>
          {pending.lists === 'gravity' ? 'Refreshing…' : 'Refresh gravity'}
        </SettingButton>
        <span class="muted-mini">{RECOMMENDED_LISTS.length} lists · ads, malware, tracking, phishing | HaGeZi TIF intentionally excluded</span>
      </div>
    {:else}
      <SettingButton loading={!!pending.lists} on:click={() => checkAgain('lists')}>
        {pending.lists ? 'Checking blocklists…' : 'Check blocklists again'}
      </SettingButton>
    {/if}
  </SettingGroup>

  <SettingGroup title="Allowlist" hint="Domains to never block — your safety net for false positives, like an email “click” link a blocklist caught. A bulk functionality allowlist is also subscribed directly on Pi-hole.">
    {#if notices.allow}
      <p class="muted" role={notices.allow.warning ? 'alert' : 'status'}>{notices.allow.text}</p>
    {/if}
    {#if allowDomains !== null}
      {#if allowDomains.length > 0}
        <div class="rows">
          {#each allowDomains as entry (entry.domain)}
            <div class="allow-row">
              <span class="allow-domain">{entry.domain}</span>
              {#if entry.comment}<span class="allow-comment">{entry.comment}</span>{/if}
              <button
                class="allow-del"
                disabled={!!pending.allow}
                on:click={() => deleteAllowDomain(entry.domain)}
                aria-label={`Remove ${entry.domain} from allowlist`}
              >×</button>
            </div>
          {/each}
        </div>
      {:else}
        <p class="empty">No individually-allowed domains yet.</p>
      {/if}

      <div class="add-form">
        <label class="form-field form-field-wide">
          <span class="form-label">Domain</span>
          <input
            type="text"
            class="form-input"
            placeholder="click.email-example.com"
            disabled={pending.allow === 'add'}
            bind:value={newAllowDomain}
          />
        </label>
        <SettingButton
          variant="ghost"
          disabled={!newAllowDomain || !!pending.allow}
          loading={pending.allow === 'add'}
          on:click={addAllowDomain}
        >Allow</SettingButton>
      </div>
    {:else}
      <SettingButton loading={!!pending.allow} on:click={() => checkAgain('allow')}>
        {pending.allow ? 'Checking allowlist…' : 'Check allowlist again'}
      </SettingButton>
    {/if}
  </SettingGroup>
</SettingsSection>

<style>
  .guest-status-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }

  .guest-status-grid > div {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 9px 11px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: rgba(255, 255, 255, 0.03);
  }

  .guest-status-grid span {
    font-size: 10px;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }

  .guest-status-grid strong {
    font-size: 13px;
    color: var(--text-primary);
  }

  .muted {
    margin: 0;
    font-family: var(--font-body);
    font-size: 13px;
    color: var(--text-muted);
    line-height: 1.6;
  }

  .muted[role] {
    padding: 8px 0;
    overflow-wrap: anywhere;
  }

  .muted[role='alert'] {
    color: var(--text-primary);
  }

  .rows {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .dns-note {
    margin: 0;
    padding: 8px 10px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: rgba(255, 255, 255, 0.03);
    font-family: var(--font-body);
    font-size: 11px;
    line-height: 1.5;
    color: var(--text-muted);
  }

  .empty {
    margin: 0;
    padding: 12px 4px;
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-muted);
  }

  .add-form {
    display: flex;
    align-items: flex-end;
    gap: 8px;
    margin-top: 4px;
  }

  .form-field {
    display: flex;
    flex: 1 1 0;
    flex-direction: column;
    gap: 5px;
    min-width: 0;
  }

  .form-field-sm {
    flex: 0.6 1 0;
  }

  .form-field-wide {
    flex: 2 1 0;
  }

  .form-label {
    font-family: var(--font-body);
    font-size: 11px;
    font-weight: 600;
    color: var(--text-muted);
  }

  .form-input {
    width: 100%;
    min-width: 0;
    padding: 8px 12px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: rgba(255, 255, 255, 0.04);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 13px;
    outline: none;
    transition: border-color 0.18s;
  }

  .form-input:focus {
    border-color: var(--accent);
  }

  .form-input:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }

  .form-input::placeholder {
    color: var(--text-muted);
  }


  .defaults-row {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    margin-top: 6px;
  }

  .allow-row {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 7px 10px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: rgba(255, 255, 255, 0.03);
  }

  .allow-domain {
    flex: 0 1 auto;
    font-family: ui-monospace, Menlo, Consolas, monospace;
    font-size: 12px;
    color: var(--text-primary);
    word-break: break-all;
  }

  .allow-comment {
    flex: 1;
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--text-muted);
  }

  .allow-del {
    flex: 0 0 auto;
    margin-left: auto;
    width: 24px;
    height: 24px;
    display: grid;
    place-items: center;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: transparent;
    color: var(--text-muted);
    font-size: 16px;
    line-height: 1;
    cursor: pointer;
    transition: color 0.18s, border-color 0.18s;
  }

  .allow-del:hover:not(:disabled) {
    color: var(--text-primary);
    border-color: var(--accent);
  }

  .allow-del:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }

  .allow-del:disabled {
    opacity: 0.5;
    cursor: default;
  }

  .muted-mini {
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--text-muted);
    line-height: 1.4;
  }

  @media (max-width: 540px) {
    .add-form {
      flex-wrap: wrap;
    }
    .form-field,
    .form-field-sm,
    .form-field-wide {
      flex: 1 1 100%;
    }
  }
</style>
