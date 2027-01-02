"use strict"
let grant = null, previous = null, epoch = 0
function revoke() {
  grant=null
  epoch++
  browser.browserAction.setBadgeText({text:""})
}
browser.browserAction.onClicked.addListener(tab=>{
  const same=grant===tab.id
  revoke()
  if(!same && !tab.incognito) {
    grant=tab.id
    browser.browserAction.setBadgeText({text:"ON",tabId:tab.id})
  }
})
browser.tabs.onUpdated.addListener((id,change)=>{
  if(id===grant && (change.status==="loading" || change.url)) revoke()
})
browser.tabs.onRemoved.addListener(id=>{ if(id===grant) revoke() })
browser.tabs.onActivated.addListener(info=>{ if(info.tabId!==grant) revoke() })
async function active() {
  const [tab]=await browser.tabs.query({active:true,lastFocusedWindow:true})
  if(!tab || tab.incognito) throw Error("tab")
  return tab
}
async function request(m) {
  const tab=await active()
  if(["probeField","fillField","pageLinks","followLink","formLabels","pageUp","pageDown","observe","focus","visit","verify","firstVideo","stream","lower","raise","mediaPause","mediaPlay","setVolume","nextTrack","youtubePlayer","youtubeTab","closeYoutube","tabList"].includes(m.op)) return control(m,tab)
  if(m.op==="status") return {state:grant===tab.id?"ready":"permission"}
  if(m.op==="open" && /^https:\/\/[a-z0-9.-]+\//.test(m.url)) {
    previous=tab.id
    const next=await browser.tabs.create({url:m.url,windowId:tab.windowId})
    return {state:"created",tab:next.id}
  }
  if(m.op==="switch" || m.op==="previous") {
    const tabs=await browser.tabs.query({windowId:tab.windowId})
    const dest=tabs.find(t=>m.op==="previous"?t.id===previous:t.index===m.index)
    if(!dest) return {state:"missing"}
    previous=tab.id
    await browser.tabs.update(dest.id,{active:true})
    return {state:(await active()).id===dest.id?"switched":"changed"}
  }
  if(grant!==tab.id) return {state:"permission"}
  if(tab.status!=="complete") return {state:"loading"}
  const version=epoch
  if(["back","forward","reload"].includes(m.op)) {
    const action={back:browser.tabs.goBack,forward:browser.tabs.goForward,reload:browser.tabs.reload}[m.op]
    await action(tab.id)
    return {state:"requested"}
  }
  const read=async()=> (await browser.tabs.executeScript(tab.id,{file:"read.js"}))[0]
  if(["play","pause"].includes(m.op)){
    await browser.tabs.executeScript(tab.id,{file:"media.js"})
    if(epoch!==version || (await active()).id!==tab.id) return {state:"changed"}
    const state=await browser.tabs.sendMessage(tab.id,{media:m.op})
    return {state:version===epoch && (await active()).id===tab.id ? state : "changed"}
  }
  if(m.op==="select"){
    if(epoch!==version || (await active()).id!==tab.id) return {state:"changed"}
    const [ok]=await browser.tabs.executeScript(tab.id,{file:"player.js"})
    return {state:ok && version===epoch && (await active()).id===tab.id?"selected":"unavailable"}
  }
  const a=await read()
  if(m.op==="scroll" || m.op==="find") {
    await browser.tabs.executeScript(tab.id,{file:"find.js"})
    const found=await browser.tabs.sendMessage(tab.id,{text:m.text})
    if(!found) return {state:"missing"}
  }
  const b=await read()
  if(epoch!==version || (await active()).id!==tab.id || JSON.stringify(a)!==JSON.stringify(b))
    return {state:"changed"}
  return {state:"read",tab:tab.id,window:tab.windowId,...b}
}
const port=browser.runtime.connectNative("luna.astra")
port.onMessage.addListener(async m=>{
  let result
  try { result=await request(m) } catch { result={state:"unavailable"} }
  port.postMessage({nonce:m.nonce,...result})
})
port.onDisconnect.addListener(()=>{ revoke(); browser.browserAction.setBadgeText({text:"!"}) })
