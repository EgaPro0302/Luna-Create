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
  const youtube=()=>location.origin==="https://www.youtube.com"
  function ordinaryVideo() {
    // Limit result selection to the normal result stream. Sidebar links,
    // autoplay previews and paid placements are not search results.
    const search=location.pathname==="/results"
    const root=search?document.querySelector("ytd-search,main,[role=main]"):document
    if(!root) return
    const query=(new URL(location.href)).searchParams.get("search_query") || ""
    const words=query.toLowerCase().split(/\s+/).filter(w=>w.length>=3).map(w=>w.slice(0,5))
    for(const a of shown('a[href^="/watch?"]',root)) {
      const url=new URL(a.href), id=url.searchParams.get("v")
      if(url.origin!==location.origin || !safe(a) || !/^[a-zA-Z0-9_-]{11}$/.test(id) ||
         a.closest('ytd-ad-slot-renderer,ytd-promoted-video-renderer,ytd-display-ad-renderer,'+
           'ytd-promoted-sparkles-web-renderer,[is-ad],[ad-slot-renderer],[data-ad],'+
           '[rel~=sponsored],[aria-label*=advertisement i],[aria-label*=реклама i],aside')) continue
      if(search) {
        const card=a.closest("ytd-video-renderer,yt-lockup-view-model,article")
        if(!card) continue
        const title=(card.querySelector("#video-title")?.textContent || a.title || a.ariaLabel || a.textContent || "").toLowerCase()
        if(!title.trim() || words.length && words.filter(w=>title.includes(w)).length<Math.min(2,words.length)) continue
      }
      return id
    }
  }
  const dirty=()=>[...document.querySelectorAll('input,textarea,[contenteditable=true]')].some(el=>
    el.isContentEditable ? el.textContent.trim() :
      !["hidden","button","submit","search"].includes(el.type) && el.value!==el.defaultValue)
  async function run(m) {
    if(protectedPage()) return state("login")
    if(["youtubePlayer","youtubeTab","closeYoutube"].includes(m.op)) {
      if(!youtube()) return state("mismatch")
      if(m.op!=="youtubePlayer") return state(dirty()?"protected":"closable")
      const id=new URL(location.href).searchParams.get("v")
      if(location.pathname!=="/watch" || !/^[a-zA-Z0-9_-]{11}$/.test(id)) return state("idle")
      const videos=media().filter(p=>p.tagName==="VIDEO" && visible(p) && !p.paused && !p.ended)
      if(!videos.length) return state("idle")
      return videos.length===1 && !shown('.ad-showing').length ? {state:"video",id} : state("unavailable")
    }
    const u=new URL(m.url)
    const watch=youtube() && u.origin===location.origin && u.pathname==="/watch" &&
      location.pathname==="/watch" && u.searchParams.get("v")===new URL(location.href).searchParams.get("v")
    if((!same(u) && !watch) || location.protocol!=="https:") return state("mismatch")
    const actual=new URL(location.href)
    if(m.op==="canSearch") {
      return state(youtube() && ["/","/results"].includes(location.pathname) && !dirty()?"ready":"changed")
    }
    if(m.op==="verify") {
      if(youtube() && location.pathname==="/results") {
        for(let i=0;i<8;i++) {
          if(!same(actual)) return state("changed")
          if(ordinaryVideo()) return {state:"verified",results:true}
          await wait(200)
        }
        return state("noresults")
      }
      return state("verified")
    }
    if(m.op==="firstVideo") {
      if(!youtube() || !["/","/results"].includes(location.pathname)) return state("mismatch")
      const id=ordinaryVideo()
      return id?{state:"video",id}:state("missing")
    }
    if(m.op==="stream" || m.op==="nextTrack") {
      const sc=location.hostname==="soundcloud.com" && location.pathname==="/you/likes"
      const vk=["https://vk.ru","https://vk.com"].includes(location.origin) && location.pathname==="/audio"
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
      const index=rows.findIndex(r=>id(r) && id(r)===playing())
      const next=m.op==="nextTrack"
      if(next && (index<0 || !rows[index+1] || !id(rows[index+1]) || id(rows[index+1])===playing()))
        return state("noqueue")
      const row=rows[next?index+1:Math.max(index,0)]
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
        p.currentTime>t ? (next?"advanced":"playing"):"unverified")
    }
    const players=media().filter(p=>!watch || p.tagName==="VIDEO" && visible(p))
    if(players.length!==1 || !safe(players[0]) || shown('.ad-showing').length) return state("unavailable")
    const p=players[0], t=p.currentTime, src=p.currentSrc
    let expected
    if(m.op==="mediaPause") {
      if(watch && (p.paused || p.ended)) return state("idle")
      p.pause()
    }
    else if(m.op==="setVolume" && Number.isInteger(m.level) && m.level>=0 && m.level<=100) {
      expected=m.level/100
      p.volume=expected
    }
    else if(m.op==="mediaPlay") await Promise.race([p.play(),wait(1500)])
    else if(["lower","raise"].includes(m.op)) {
      expected=Math.min(1,Math.max(0,p.volume+(m.op==="lower"?-.1:.1)))
      p.volume=expected
    } else return state("unavailable")
    await wait(450)
    if(!p.isConnected || p.currentSrc!==src || !same(actual) || p.error || p.ended) return state("changed")
    if(m.op==="mediaPause" && p.paused && Math.abs(p.currentTime-t)<.1) return state("paused")
    if(m.op==="mediaPlay" && !p.paused && p.currentTime>t) return state("playing")
    return state(expected!==undefined && p.volume===expected ? "volume":"unverified")
  }
  browser.runtime.onMessage.addListener(m=>m.luna26?run(m):undefined)
  globalThis.luna26=true
  return true
})()
