"use strict"
// A reference never survives an extension reload or grants access to page data.
const bridgeSession = crypto.randomUUID()
const collections = new Map()
const ref = t => ({tab:t.id,window:t.windowId,session:bridgeSession})
function matches(t,r) {
  return r && !t.incognito && r.session===bridgeSession &&
         r.tab===t.id && t.windowId===r.window
}
function checkedAddress(text) {
  const u = new URL(text)
  if (u.protocol!=="https:" || u.username || u.password || u.port ||
      !/^([a-z0-9-]+\.)+[a-z]{2,24}$/.test(u.hostname)) throw Error()
  return u
}
async function control(m,tab) {
  const changed = {state:"changed"}
  const stillHere = async () => matches(await active(),m.ref)
  if(m.op==="tabList") {
    const rows=await browser.tabs.query({windowId:tab.windowId})
    if(!matches(await active(),ref(tab))) return changed
    return {state:"tabs",tabs:rows.filter(t=>!t.incognito).map(t=>({
      active:t.id===tab.id,title:t.id===grant && t.id===tab.id ? (t.title||"").slice(0,100) : ""
    }))}
  }
  if(["youtubePlayer","youtubeTab","closeYoutube"].includes(m.op)) {
    if(grant!==tab.id) return {state:"permission",ref:ref(tab)}
    if(tab.status!=="complete") return {state:"loading",ref:ref(tab)}
    const version=epoch, here=ref(tab)
    const unchanged=async()=>matches(await active(),here) && grant===tab.id && epoch===version
    const close=m.op==="closeYoutube"
    if(close && (!matches(tab,m.ref) || m.epoch!==version)) return changed
    await browser.tabs.executeScript(tab.id,{file:"collection.js"})
    if(!(await unchanged())) return changed
    const result=await browser.tabs.sendMessage(tab.id,{luna26:true,op:m.op})
    if(!(await unchanged())) return changed
    if(!close || result.state!=="closable") return {...result,ref:here,epoch:version}
    const ids=async()=> (await browser.tabs.query({windowId:here.window})).map(t=>t.id)
    const before=await ids()
    if(tab.pinned || before.length<2) return {state:"protected"}
    if(!(await unchanged())) return changed
    await browser.tabs.remove(tab.id)
    const after=await ids()
    return {state:!after.includes(tab.id) && before.every(id=>id===tab.id || after.includes(id)) ?
      "closed":"unverified"}
  }
  if(m.op==="observe") {
    const saved=collections.get(m.collection)
    if(saved) {
      try {
        const old=await browser.tabs.get(saved.tab)
        if(matches(old,saved)) return {state:"known",ref:saved,active:matches(tab,saved)}
      } catch {}
      collections.delete(m.collection)
    }
    return {state:grant===tab.id?"ready":"permission",ref:ref(tab)}
  }
  if(m.op==="focus") {
    const dest=await browser.tabs.get(m.ref.tab)
    if(!matches(dest,m.ref) || dest.windowId!==tab.windowId) return changed
    if(dest.id!==tab.id) {
      if((await active()).id!==tab.id) return changed
      previous=tab.id
      await browser.tabs.update(dest.id,{active:true})
    }
    return {state:await stillHere()?"switched":"changed",ref:m.ref}
  }
  if(["probeField","fillField","pageLinks","followLink","formLabels","pageUp","pageDown"].includes(m.op)) {
    if(grant!==tab.id) return {state:"permission"}
    if(tab.status!=="complete") return {state:"loading"}
    const version=epoch, here=ref(tab)
    const unchanged=async()=>matches(await active(),here) && grant===tab.id && epoch===version
    const follow=m.op==="followLink"
    if((follow || m.op==="fillField") && (!matches(tab,m.ref) || m.epoch!==version)) return changed
    await browser.tabs.executeScript(tab.id,{file:"page.js"})
    if(!(await unchanged())) return changed
    const result=await browser.tabs.sendMessage(tab.id,{lunaPage26:true,op:follow?"pageLinks":m.op,
      label:m.label,revision:m.revision,origin:m.origin,value:m.value})
    if(!(await unchanged())) return changed
    if(!follow) return {...result,ref:here,epoch:version}
    if(result.state!=="links" || m.revision!==result.revision || !result.links.includes(m.url)) return changed
    const u=checkedAddress(m.url)
    const next=await browser.tabs.create({url:u.href,windowId:tab.windowId})
    return {state:"created",ref:ref(next),before:here}
  }
  if(!matches(tab,m.ref)) return changed
  if(m.op==="visit") {
    const u=checkedAddress(m.url)
    if(!(await stillHere())) return changed
    if(m.reuse) {
      if(grant!==tab.id || tab.status!=="complete" || tab.pinned ||
         u.origin!=="https://www.youtube.com" || u.pathname!=="/results" ||
         !u.searchParams.get("search_query")) return changed
      const version=epoch
      await browser.tabs.executeScript(tab.id,{file:"collection.js"})
      if(!(await stillHere()) || version!==epoch) return changed
      const r=await browser.tabs.sendMessage(tab.id,{luna26:true,op:"canSearch",url:m.reuse})
      if(!(await stillHere()) || version!==epoch || r.state!=="ready") return changed
      const next=await browser.tabs.update(tab.id,{url:u.href})
      return {state:"navigated",ref:ref(next)}
    }
    previous=tab.id
    const next=await browser.tabs.create({url:u.href,windowId:tab.windowId})
    if(m.collection) collections.set(m.collection,ref(next))
    return {state:"created",ref:ref(next),before:ref(tab)}
  }
  if(grant!==tab.id) return {state:"permission"}
  if(tab.status!=="complete") return {state:"loading"}
  const version=epoch
  await browser.tabs.executeScript(tab.id,{file:"collection.js"})
  if(!(await stillHere()) || version!==epoch) return changed
  const result=await browser.tabs.sendMessage(tab.id,{luna26:true,op:m.op,url:m.url,level:m.level})
  if(!(await stillHere()) || version!==epoch) return changed
  if(m.collection && result.state==="playing") collections.set(m.collection,m.ref)
  return result
}
