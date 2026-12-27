(() => {
  const root = document.querySelector("article,main,[role=main]") || document.body
  const nodes = [...root.querySelectorAll("h1,h2,p,li")].slice(0,800)
    .filter(p=>p.getClientRects().length && !p.closest("form,nav,footer,aside,[contenteditable]"))
  const lines = nodes.map(p=>p.innerText.trim()).filter(Boolean)
  const paragraphs = nodes.filter(p=>p.localName==="p").map(p=>p.innerText.trim())
    .filter(Boolean).slice(0,10).map(t=>t.slice(0,1700))
  const text = lines.join("\n").slice(0,10000)
  return {text,paragraphs,selected:String(getSelection()).slice(0,1024),revision:performance.timeOrigin,
          url:location.href.split(/[?#]/)[0],title:document.title.slice(0,120)}
})()
