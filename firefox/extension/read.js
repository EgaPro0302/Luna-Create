(() => {
  const root = document.querySelector("article,main,[role=main]") || document.body
  const lines = [...root.querySelectorAll("h1,h2,p,li")].slice(0,800)
    .filter(p=>p.getClientRects().length && !p.closest("form,nav,footer,aside,[contenteditable]"))
    .map(p=>p.innerText.trim()).filter(Boolean)
  const text = lines.join("\n").slice(0,12000)
  return {text,selected:String(getSelection()).slice(0,1024),revision:performance.timeOrigin,
          url:location.href.split(/[?#]/)[0],title:document.title.slice(0,120)}
})()
