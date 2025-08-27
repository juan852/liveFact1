(function(){
  const $ = sel => document.querySelector(sel)
  const urlI = $('#url')
  const btn = $('#btn')
  const qI = $('#q')
  const iframe = $('#yt')
  const cc = $('#cc')
  const toast = $('#toast')
  const claimsBox = $('#claims')

  let running = false
  let claims = []
  let ws = null

  function toEmbedUrl(u){
    try{
      const url = new URL(u)
      const host = url.hostname
      const NODO = 'https://www.youtube-nocookie.com/embed/'
      if (host.includes('youtube.com') || host.includes('youtu.be')){
        if (host === 'youtu.be'){
          const id = url.pathname.replace('/','')
          if(!id) return null
          return NODO+id
        }
        const v = url.searchParams.get('v')
        if (v) return NODO+v
        const parts = url.pathname.split('/').filter(Boolean)
        const idx = parts.indexOf('live')
        if (idx>=0 && parts[idx+1]) return NODO+parts[idx+1]
        return null
      }
      return u
    }catch(_){ return null }
  }

  function renderClaims(){
    const q = (qI.value||'').toLowerCase()
    const list = claims.filter(c => !q || c.raw.toLowerCase().includes(q) || (c.norm||'').toLowerCase().includes(q))
    claimsBox.innerHTML = ''
    list.forEach(c => {
      const div = document.createElement('div')
      div.className = 'claim'
      div.innerHTML = `
        <div class="meta">${c.t} · ${c.speaker} ${c.topic?`· <span class="muted">${c.topic}</span>`:''}</div>
        <div style="margin-top:2px">${c.raw}</div>
        <div style="margin-top:4px">
          <span class="pill ${c.verdict||'UNVERIFIABLE'}">${c.verdict||'UNVERIFIABLE'}</span>
          ${c.confidence?`<span class="muted" style="margin-left:8px">${c.confidence}</span>`:''}
        </div>
      `
      claimsBox.appendChild(div)
    })
    if (running && list[0]){
      toast.classList.remove('hidden')
      toast.innerHTML = `<span class="pill" style="background:#eee; margin-right:6px">CLAIM</span> <strong>${list[0].raw}</strong>`
    } else {
      toast.classList.add('hidden')
    }
  }

  async function startStop(){
    if (!running){
      const embed = toEmbedUrl(urlI.value)
      if (embed){
        iframe.src = embed + '?autoplay=0&mute=0&playsinline=1'
      } else {
        iframe.removeAttribute('src')
      }
      await fetch('/stream/start', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({url:urlI.value})})
      running = true
      btn.textContent = 'Detener'
      ws = new WebSocket((location.protocol==='https:'?'wss':'ws')+'://'+location.host+'/ws/claims')
      ws.onmessage = ev => {
        try {
          const msg = JSON.parse(ev.data)
          if (msg.type === 'claim'){
            claims = [msg.data, ...claims].slice(0,200)
            renderClaims()
          } else if (msg.type === 'caption'){
            cc.classList.remove('hidden')
            cc.textContent = `[CC] “${msg.data.text}” · ${msg.data.t}`
          }
        } catch {}
      }
      ws.onopen = ()=> ws.send('ping')
    } else {
      await fetch('/stream/stop', {method:'POST'})
      running = false
      btn.textContent = 'Iniciar'
      if (ws){ try{ws.close()}catch{} ws = null }
      cc.classList.add('hidden')
    }
  }

  btn.addEventListener('click', startStop)
  qI.addEventListener('input', renderClaims)
  renderClaims()
})()
