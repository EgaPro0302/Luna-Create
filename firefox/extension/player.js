(() => {
  const lists = document.querySelectorAll('select[aria-label="Playlist"],select[aria-label="Плейлист"]')
  if(lists.length!==1) return false
  const list=lists[0], option=list.options[0]
  if(!option || list.disabled || list.multiple || list.form || option.disabled ||
      !list.getClientRects().length || !option.text.trim()) return false
  const before=location.href
  list.selectedIndex=0
  list.dispatchEvent(new Event('input',{bubbles:true}))
  list.dispatchEvent(new Event('change',{bubbles:true}))
  return list.isConnected && location.href===before && list.selectedIndex===0 && option===list.options[0]
})()
