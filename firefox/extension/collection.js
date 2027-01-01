(() => {
  if(globalThis.luna26) return true
  const visible = e => e && e.isConnected && e.getClientRects().length &&
    getComputedStyle(e).visibility==="visible" && !e.closest('[hidden],[aria-hidden=true]')
  const shown = (selector,root=document) => Array.from(root.querySelectorAll(selector)).filter(visible)
  const wait = ms => new Promise(resolve=>setTimeout(resolve,ms))
  const state = state => ({state})
  const protectedPage = () => shown('input[type=password],input[autocomplete=one-time-code],iframe[src*="captcha"]').length ||
    /\/(login|signin|challenge|captcha)(\/|$)/.test(location.pathname)
  const same = u => u.origin===location.origin && u.pathname===location.pathname &&
    u.search===location.search && u.hash===location.hash
  const keyOf = a => a && new URL(a.href).pathname
  const safe = e => e && !e.disabled && !e.closest("form,[contenteditable],[download]") &&
    (!e.closest("a") || new URL(e.closest("a").href).origin===location.origin)
  const media = () => Array.from(document.querySelectorAll('audio,video')).filter(e=>e.currentSrc && !e.error)
  async function run(m) {
    const u=new URL(m.url)
    if(protectedPage()) return state("login")
    if(!same(u) || location.protocol!=="https:") return state("mismatch")
    if(m.op==="verify") return state("verified")
    if(m.op==="firstVideo") {
      if(location.hostname!=="www.youtube.com" || location.pathname!=="/") return state("mismatch")
      for(const a of shown('a[href^="/watch?"]')) {
        const url=new URL(a.href), id=url.searchParams.get("v")
        if(url.origin===location.origin && safe(a) && /^[a-zA-Z0-9_-]{11}$/.test(id) &&
           !a.closest('ytd-ad-slot-renderer,ytd-promoted-video-renderer,[is-ad],[ad-slot-renderer]'))
          return {state:"video",id}
      }
      return state("missing")
    }
    if(m.op==="stream") {
      const sc=location.hostname==="soundcloud.com" && location.pathname==="/you/likes"
      const vk=location.hostname==="vk.com" && location.pathname==="/audio"
      if(!sc && !vk) return state("mismatch")
      if(shown('.header__login,[data-testid="login-button"],.VkIdForm').length) return state("login")
      const list=shown(sc?'.collectionLike,.collectionLikes,.collectionSection__tracks':'.audio_page__audio_rows')
      if(list.length!==1) return state("unavailable")
      const root=list[0]
      if(shown('.emptyState,.audio_page__empty',root).length) return state("empty")
      const rows=shown(sc?'.soundList__item,.soundBadgeList__item':'.audio_row',root)
      const id=row => sc?keyOf(row.querySelector('a.soundTitle__title,a.soundBadge__title')):row.dataset.fullId
      const playing=() => sc?keyOf(document.querySelector('a.playbackSoundBadge__title')):
        document.querySelector('.audio_row_current')?.dataset.fullId
      const row=rows.find(r=>id(r) && id(r)===playing()) || rows[0]
      if(!row || !id(row)) return state("unavailable")
      const selected=id(row)
      const buttons=shown(sc?'.sc-button-play':'.audio_row__play_btn',row)
      if(!media().some(p=>!p.paused && playing()===selected)) {
        const play=buttons[0]
        if(buttons.length!==1 || !safe(play) || !/^(?:play|слушать|воспроизвести)(?:\s|$)/i.test(play.title||play.ariaLabel||""))
          return state("unavailable")
        play.click()
        await wait(1400)
      }
      const active=media().filter(p=>!p.paused && !p.ended)
      if(active.length!==1 || playing()!==selected) return state("unverified")
      const p=active[0], t=p.currentTime, src=p.currentSrc
      await wait(500)
      return state(same(u) && row.isConnected && id(row)===selected && playing()===selected &&
        p.isConnected && p.currentSrc===src && !p.paused && !p.ended && !p.error &&
        p.currentTime>t ? "playing":"unverified")
    }
    const players=media()
    if(players.length!==1 || !safe(players[0]) || shown('.ad-showing').length) return state("unavailable")
    const p=players[0], t=p.currentTime, src=p.currentSrc
    let expected
    if(m.op==="mediaPause") p.pause()
    else if(m.op==="mediaPlay") await Promise.race([p.play(),wait(1500)])
    else if(["lower","raise"].includes(m.op)) {
      expected=Math.min(1,Math.max(0,p.volume+(m.op==="lower"?-.1:.1)))
      p.volume=expected
    } else return state("unavailable")
    await wait(450)
    if(!p.isConnected || p.currentSrc!==src || !same(u) || p.error || p.ended) return state("changed")
    if(m.op==="mediaPause" && p.paused) return state("paused")
    if(m.op==="mediaPlay" && !p.paused && p.currentTime>t) return state("playing")
    return state(expected!==undefined && p.volume===expected ? "volume":"unverified")
  }
  browser.runtime.onMessage.addListener(m=>m.luna26?run(m):undefined)
  globalThis.luna26=true
  return true
})()
