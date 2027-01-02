(() => {
  if(globalThis.lunaPage26) return true
  const revision=crypto.randomUUID()
  const visible=e=>e.isConnected && e.getClientRects().length &&
    getComputedStyle(e).visibility==="visible" && !e.closest('[hidden],[aria-hidden=true],[inert]')
  const publicLabel=value=>{
    const s=(value||"").replace(/\s+/gu," ").trim().slice(0,64)
    return /^[\p{L} ()*-]+$/u.test(s) && !/password|код входа|token|key|секрет|парол/iu.test(s)?s:""
  }
  let pending=null
  // Values are never returned to the caller. Links are
  // navigation candidates, never a request for the background script to act.
  const allowedLink=anchor=>{
    if(!visible(anchor) || anchor.closest(
      '[download],[onclick],[ping],[contenteditable],form,[role=button],aside,[data-ad],'+
      '[rel~=sponsored],[aria-label*=advertisement i],[aria-label*=реклама i]')) return false
    const u=new URL(anchor.href)
    if(u.origin!==location.origin || u.username || u.password ||
       u.search || u.hash || u.href===location.href || u.href.length>250) return false
    return /^\/[a-zA-Z0-9_/-]*(?:\.html?)?$/.test(u.pathname) &&
      !/(?:logout|login|sign.?out|disconnect|checkout|payment|subscribe|remove|confirm|delete|send|upload|download|auth|token|secret|account|reset|password|settings|profile|mail|private|admin|[a-z0-9]{24}|[0-9]{5})/i.test(u.pathname)
  }
  const run=async message=>{
    if(location.protocol!=="https:" || location.username || location.password)
      return {state:"unavailable"}
    if([...document.querySelectorAll('input[type=password],input[autocomplete=one-time-code],iframe[src*="captcha"]')].some(visible) ||
       /\/(login|signin|challenge|captcha)(\/|$)/.test(location.pathname))
      return {state:"login"}
    if(message.op==="probeField" || message.op==="fillField") {
      const probe=message.op==="probeField", old=pending
      pending=null
      // An element identity and a document revision, never a selector from
      // the page or coordinates. One probe authorizes at most one attempt.
      const fields=[...document.querySelectorAll('input,textarea')].filter(el=>{
        if(!visible(el) || !["text","textarea"].includes(el.type) || el.disabled || el.readOnly ||
           el.matches(':disabled') || el.closest('[contenteditable],dialog') ||
           !["","off"].includes(el.autocomplete) || el.form?.querySelector('input[type=password]') ||
           /password|email|address|login|user|otp|payment|credit|secret|phone|passcode|card|pin|token|cc-|парол|секрет|почт|код/i.test(
             [el.id,el.name,el.placeholder].join(" "))) return false
        const caption=el.labels?.[0]
        const node=caption && [...caption.childNodes].find(n=>n.nodeType===Node.TEXT_NODE && n.data.trim())
        const label=publicLabel(el.ariaLabel || node?.data)
        return label && label===message.label
      })
      if(fields.length!==1 || fields[0].value!=="") return {state:"unsafeField"}
      const el=fields[0]
      if(probe) {
        pending={el,href:location.href,token:crypto.randomUUID(),time:performance.now()}
        return {state:"emptyField",revision:pending.token,origin:location.origin}
      }
      const value=message.value
      if(!old || el!==old.el || old.href!==location.href || old.token!==message.revision ||
         performance.now()-old.time>120000 || location.origin!==message.origin ||
         typeof value!=="string" || !/^[а-яёa-z0-9 .,!()?\-]{1,160}$/iu.test(value) ||
         (el.maxLength!==-1 && el.maxLength<value.length)) return {state:"changed"}
      // Direct DOM edit, no keyboard dispatch, submit, click or input event.
      el.value=value
      await new Promise(resolve=>setTimeout(resolve,200))
      return {state:el.isConnected && old.href===location.href && el.value===value?"filled":"unverified"}
    }
    if(message.op==="formLabels") {
      const fields=[]
      for(const field of document.querySelectorAll('input,textarea,select')) {
        if(!visible(field) || field.disabled || field.readOnly ||
           !["text","search","textarea","select-one","checkbox","radio"].includes(field.type) ||
           /password|one-time|credit|cc-|user|address|phone|card|pin|token|secret|email|парол/i.test(
             [field.autocomplete,field.name,field.id].join(" "))) continue
        const caption=field.labels?.[0]
        const node=caption && [...caption.childNodes].find(n=>n.nodeType===Node.TEXT_NODE && n.data.trim())
        const label=publicLabel(field.ariaLabel || node?.data)
        if(label) fields.push({label,kind:field.type,required:field.required})
        if(fields.length===15) break
      }
      return {state:"fields",fields}
    }
    if(message.op==="pageLinks") {
      const links=new Set()
      const root=document.querySelector('main,article,[role=main]')||document.body
      for(const anchor of root.querySelectorAll("a[href]")) {
        if(allowedLink(anchor)) links.add(anchor.href)
        if(links.size===10) break
      }
      return {state:"links",links:[...links],revision}
    }
    if(message.op==="pageUp" || message.op==="pageDown") {
      const direction=message.op==="pageUp"?-1:1, before=scrollY, href=location.href
      scrollBy({top:direction*Math.max(1,Math.floor(innerHeight*.8)),behavior:"instant"})
      await new Promise(resolve=>setTimeout(resolve,140))
      if(href!==location.href) return {state:"changed"}
      return {state:(scrollY-before)*direction>0?"scrolled":"stationary"}
    }
    return {state:"unavailable"}
  }
  browser.runtime.onMessage.addListener(m=>m.lunaPage26?run(m):undefined)
  globalThis.lunaPage26=true
  return true
})()
