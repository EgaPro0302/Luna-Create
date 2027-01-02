if (!globalThis.astraFind) {
  globalThis.astraFind = m => {
    if (m.media || m.luna26 || m.lunaPage26) return undefined
    if(typeof m.text!=="string" || !m.text || m.text.length>120) return Promise.resolve(false)
    const el = [...document.querySelectorAll("p,h1,h2,li")].find(p=>p.innerText.includes(m.text))
    if(el) el.scrollIntoView({block:"center",behavior:"instant"})
    return Promise.resolve(Boolean(el && el.getBoundingClientRect().bottom>0 && el.getBoundingClientRect().top<innerHeight))
  }
  browser.runtime.onMessage.addListener(globalThis.astraFind)
}
true
