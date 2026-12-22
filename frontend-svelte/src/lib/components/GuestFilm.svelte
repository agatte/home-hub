<script>
  import { onMount } from 'svelte'
  export let close
  /** @type {HTMLDialogElement} */
  let dialog
  let still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  let missing = false
  onMount(() => {
    if (dialog.showModal) dialog.showModal()
    else dialog.open = true
    const player = dialog
    return () => player.close?.()
  })

  function release(video) {
    return {
      destroy() {
        video.pause()
        video.removeAttribute('src')
        video.load()
      }
    }
  }
</script>

<dialog bind:this={dialog} aria-label="Welcome film" on:close={close}>
  {#if missing}
    <p>Welcome in. Make yourself at home.</p>
  {:else if still}
    <img src="/guest/welcome/poster.jpg" alt="An evening skyline lit up above the square" on:error={() => missing = true} />
  {:else}
    <video use:release src="/guest/welcome/welcome.mp4" muted autoplay playsinline controls
      on:error={() => still = true} on:ended={close}></video>
  {/if}
  <div>
    <button on:click={close}>Close</button>
    <a href="/guest/vibe">Skip to lights &amp; music →</a>
  </div>
</dialog>

<style>
  dialog {width:min(96vw,420px);padding:10px;margin:auto;border:0;border-radius:22px;background:#231521;color:#fff2da}
  dialog::backdrop {background:#150b11da}
  video,img {display:block;width:100%;height:68dvh;object-fit:contain}
  div {display:flex;justify-content:space-between;align-items:center;padding:8px}
  button,a {color:inherit;font:inherit;font-size:14px;background:none;border:0;cursor:pointer;min-height:44px;display:flex;align-items:center}
</style>
