<script>
  import { onMount } from 'svelte'
  import { ArrowLeft, ArrowUpRight } from 'lucide-svelte'

  const packageUrl = '/api/owner/apartment-walkthrough'
  let available = false
  let viewing = false
  let loading = false
  let dialog
  let launchButton

  onMount(() => {
    const controller = new AbortController()
    fetch(packageUrl, {
      method: 'HEAD', mode: 'same-origin', cache: 'no-store', signal: controller.signal
    }).then(response => {
      available = response.status === 204
    }).catch(() => { /* Home still works while the preview is unavailable. */ })
    return () => controller.abort()
  })

  function open() {
    dialog.showModal()
    loading = true
    viewing = true
  }

  function close() {
    viewing = false
    launchButton?.focus()
  }
</script>

{#if available}
  <button class="launch" type="button" aria-haspopup="dialog" bind:this={launchButton} on:click={open}>
    Explore apartment <ArrowUpRight size={16} aria-hidden="true" />
  </button>

  <dialog bind:this={dialog} aria-labelledby="walkthrough-title" on:close={close}>
    <header>
      <button class="return" type="button" on:click={() => dialog.close()}>
        <ArrowLeft size={18} aria-hidden="true" /> Back to Home
      </button>
      <div>
        <h2 id="walkthrough-title">Apartment walkthrough</h2>
        <p>Preview · offline model</p>
      </div>
    </header>

    {#if viewing}
      <div class="viewer">
        {#if loading}<p class="loading" role="status">Loading apartment…</p>{/if}
        <iframe
          title="Interactive apartment walkthrough"
          src={packageUrl}
          sandbox="allow-scripts"
          referrerpolicy="no-referrer"
          loading="lazy"
          on:load={() => { loading = false }}
        ></iframe>
      </div>
    {/if}
  </dialog>
{/if}

<style>
  button {
    min-height: 44px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    border: 1px solid var(--line, #53645b);
    border-radius: 100px;
    padding: 8px 14px;
    background: var(--stage, #1c2522);
    color: var(--ink, #f1eee7);
    font: inherit;
    font-size: 14px;
    font-weight: 650;
    cursor: pointer;
  }

  button:hover { border-color: var(--gold, #e4c99e); }
  button:focus-visible { outline: 2px solid var(--gold, #e4c99e); outline-offset: 3px; }
  .launch { white-space: nowrap; }

  dialog {
    box-sizing: border-box;
    width: min(1360px, calc(100% - 36px));
    height: min(900px, calc(100dvh - 36px));
    max-width: none;
    max-height: none;
    inset: 0;
    margin: auto;
    padding: 0;
    overflow: hidden;
    border: 1px solid #52645a;
    border-radius: 20px;
    background: #111815;
    color: #f1eee7;
  }

  dialog[open] {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
  }

  dialog::backdrop { background: rgb(6 12 9 / 83%); }

  header {
    display: flex;
    align-items: center;
    gap: 16px;
    border-bottom: 1px solid #38463e;
    padding: 10px 16px;
    background: #1a241f;
  }

  h2, p { margin: 0; }
  h2 { font-size: 16px; font-weight: 650; line-height: 1.25; }
  header p { margin-top: 2px; color: #bdcbbf; font-size: 12px; }
  .return { flex: 0 0 auto; }
  .viewer { position: relative; min-width: 0; }
  .loading { position: absolute; top: 16px; left: 16px; color: #d7e2d9; }
  iframe { position: relative; display: block; width: 100%; height: 100%; border: 0; }

  @media (max-width: 700px) {
    dialog {
      width: 100%;
      height: 100%;
      height: 100dvh;
      margin: 0;
      border: 0;
      border-radius: 0;
      padding-bottom: env(safe-area-inset-bottom);
    }

    header {
      gap: 10px;
      padding: calc(7px + env(safe-area-inset-top)) max(10px, env(safe-area-inset-right))
        7px max(10px, env(safe-area-inset-left));
    }

    h2 { font-size: 14px; }
    .return { padding-inline: 10px; }
  }
</style>
