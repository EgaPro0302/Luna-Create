(() => {
  if (globalThis.astraMedia) return true
  globalThis.astraMedia = async message => {
    if (!["play","pause"].includes(message.media)) return undefined
    const players = Array.from(document.querySelectorAll("audio,video"))
      .filter(el=>el.getClientRects().length && !el.closest("form,[contenteditable]"))
    if (players.length !== 1) return "unavailable"
    const player = players[0], url = location.href, source = player.currentSrc
    const before = player.currentTime
    if (message.media === "play") {
      await Promise.race([player.play(),new Promise((_,fail)=>setTimeout(fail,1800))])
    } else {
      player.pause()
    }
    await new Promise(done=>setTimeout(done,320))
    if (!player.isConnected || location.href!==url || source!==player.currentSrc ||
        player.ended || player.error) return "changed"
    if (message.media === "pause" && player.paused && Math.abs(player.currentTime-before)<.1) return "paused"
    if (message.media === "play" && !player.paused && player.currentTime>before) return "playing"
    return "unavailable"
  }
  browser.runtime.onMessage.addListener(m=>m.media ? globalThis.astraMedia(m) : undefined)
  return true
})()
