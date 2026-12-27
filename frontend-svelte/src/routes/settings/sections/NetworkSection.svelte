<script>
  import { onMount } from 'svelte'
  import { Network } from 'lucide-svelte'
  import { apiGet, apiPost, apiDelete } from '$lib/api.js'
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
  let pending = { guest: '', dns: '', lists: '', allow: '' }

  onMount(async () => {
    try { guestAccess = await apiGet('/api/guest/status') } catch { guestAccess = null }
    try {
      const resp = /** @type {any} */ (await apiGet('/api/pihole/dns'))
      dnsHosts = resp.dns_hosts || []
    } catch { dnsHosts = null }
    try {
      const resp = /** @type {any} */ (await apiGet('/api/pihole/lists'))
      blocklists = resp.lists || []
    } catch { blocklists = null }
    try {
      const resp = /** @type {any} */ (await apiGet('/api/pihole/allow'))
      allowDomains = resp.allow || []
    } catch { allowDomains = null }
  })

  /**
   * Keep conflicting edits locked through the readback that replaces the list.
   * @param {keyof typeof pending} group
   * @param {string} action
   * @param {() => Promise<void>} update
   */
  async function save(group, action, update) {
    if (pending[group]) return
    pending[group] = action
    try {
      await update()
    } catch {
      // The API reports request failures in the dashboard error store.
    } finally {
      pending[group] = ''
    }
  }

  function revokeGuestSessions() {
    return save('guest', 'revoke', async () => {
      await apiPost('/api/guest/revoke')
      guestAccess = await apiGet('/api/guest/status')
    })
  }

  function addDnsHost() {
    if (!newDnsHostname || !newDnsIp) return
    return save('dns', 'add', async () => {
      await apiPost('/api/pihole/dns', { ip: newDnsIp, hostname: newDnsHostname })
      newDnsHostname = ''
      newDnsIp = ''
      const resp = /** @type {any} */ (await apiGet('/api/pihole/dns'))
      dnsHosts = resp.dns_hosts || []
    })
  }

  /** @param {{ip: string, hostname: string}} record */
  function deleteDnsHost(record) {
    return save('dns', 'remove', async () => {
      await apiDelete(`/api/pihole/dns/${record.ip}/${record.hostname}`)
      dnsHosts = (dnsHosts || []).filter(
        (/** @type {any} */ r) => !(r.ip === record.ip && r.hostname === record.hostname)
      )
    })
  }

  /** @param {string} url */
  function addBlocklist(url) {
    return save('lists', 'add', async () => {
      await apiPost('/api/pihole/lists', { address: url })
      const resp = /** @type {any} */ (await apiGet('/api/pihole/lists'))
      blocklists = resp.lists || []
      newBlocklistUrl = ''
    })
  }

  /** @param {string} address */
  function deleteBlocklist(address) {
    return save('lists', 'remove', async () => {
      await apiDelete(`/api/pihole/lists/${encodeURIComponent(address)}`)
      blocklists = (blocklists || []).filter((/** @type {any} */ l) => l.address !== address)
    })
  }

  function refreshGravity() {
    return save('lists', 'gravity', async () => {
      // The server allows five minutes for the refresh.
      await apiPost('/api/pihole/gravity', {}, { timeout: 310000 })
      const resp = /** @type {any} */ (await apiGet('/api/pihole/lists'))
      blocklists = resp.lists || []
    })
  }

  function addAllRecommendedLists() {
    return save('lists', 'seed', async () => {
      const existing = new Set((blocklists || []).map((/** @type {any} */ l) => l.address))
      for (const list of RECOMMENDED_LISTS) {
        if (!existing.has(list.url)) {
          try { await apiPost('/api/pihole/lists', { address: list.url }) } catch {}
        }
      }
      const resp = /** @type {any} */ (await apiGet('/api/pihole/lists'))
      blocklists = resp.lists || []
    })
  }

  function addAllowDomain() {
    const domain = newAllowDomain.trim().toLowerCase()
    if (!domain) return
    return save('allow', 'add', async () => {
      await apiPost('/api/pihole/allow', { domain, comment: 'added from dashboard' })
      newAllowDomain = ''
      const resp = /** @type {any} */ (await apiGet('/api/pihole/allow'))
      allowDomains = resp.allow || []
    })
  }

  /** @param {string} domain */
  function deleteAllowDomain(domain) {
    return save('allow', 'remove', async () => {
      await apiDelete(`/api/pihole/allow/${encodeURIComponent(domain)}`)
      allowDomains = (allowDomains || []).filter((/** @type {any} */ d) => d.domain !== domain)
    })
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
    {#if guestAccess}
      <div class="guest-status-grid">
        <div><span>Guest network</span><strong>{guestAccess.ssid || 'Not configured'}</strong></div>
        <div><span>Wi-Fi QR</span><strong>{guestAccess.wifi_configured ? 'Ready' : 'Not ready'}</strong></div>
        <div><span>Guest app</span><strong>{guestAccess.guest_app_ready ? 'Ready' : guestAccess.gateway_reachable ? 'Public route offline' : guestAccess.gateway_configured ? 'Gateway offline' : 'Not configured'}</strong></div>
        <div><span>Active sessions</span><strong>{guestAccess.active_sessions ?? '?'}</strong></div>
      </div>
      {#if guestAccess.public_url}
        <p class="dns-note">Guest app: <code>{guestAccess.public_url}</code>. The guest password is intentionally never shown here.</p>
      {:else}
        <p class="dns-note">Guest Wi-Fi can be shared by QR, but the guest app gateway is not configured yet.</p>
      {/if}
      {#if guestAccess.gateway_reachable}
        <SettingButton variant="ghost" loading={pending.guest === 'revoke'} on:click={revokeGuestSessions}>
          {pending.guest === 'revoke' ? 'Revoking…' : 'Revoke guest sessions'}
        </SettingButton>
      {/if}
    {:else}
      <p class="muted">Guest access status unavailable.</p>
    {/if}
  </SettingGroup>

  {#if dnsHosts === null && blocklists === null && allowDomains === null}
    <p class="muted">Pi-hole not detected. Set <code>PIHOLE_API_URL</code> + <code>PIHOLE_API_KEY</code> in <code>.env</code> to enable.</p>
  {/if}

  {#if dnsHosts !== null}
    <SettingGroup title="Pi-hole local DNS" hint="Advanced: aliases here resolve only for clients using Pi-hole directly. Default Google Wifi clients do not resolve the historical .lan aliases through Pi-hole; HomeHub itself is available via mDNS at homehub-dashboard.local.">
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
    </SettingGroup>
  {/if}

  {#if blocklists !== null}
    <SettingGroup title="Blocklists" hint="Ad / tracker / malware DNS filters. Changes take effect after a gravity refresh; Pi-hole also refreshes subscribed lists on its own schedule.">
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
    </SettingGroup>
  {/if}

  {#if allowDomains !== null}
    <SettingGroup title="Allowlist" hint="Domains to never block — your safety net for false positives, like an email “click” link a blocklist caught. A bulk functionality allowlist is also subscribed directly on Pi-hole.">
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
    </SettingGroup>
  {/if}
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

  .muted code {
    background: rgba(255, 255, 255, 0.06);
    padding: 1px 6px;
    border-radius: 4px;
    font-family: ui-monospace, Menlo, Consolas, monospace;
    font-size: 11px;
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
