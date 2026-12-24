// Offline guide. No part of this page writes to a project or records an approval.
(() => {
  'use strict'
  const get = id => document.getElementById(id)
  const sheet = get('sheet')
  const dispatch = get('dispatch')
  const panel = get('details')
  const close = panel.querySelector('.close')
  const steps = Array.from(get('pages').querySelectorAll('article'))
  const jump = get('jump')
  const narrow = window.matchMedia('(max-width: 1079px)')
  let index = 0

  // Click areas use the same page-space rectangles as the two PDF illustrations.
  const spots = steps.map((page, i) => {
    const label = String(i + 1).padStart(2, '0') + ' · ' + page.querySelector('h2').textContent
    jump.add(new Option(label, page.id))
    const spot = document.createElement('button')
    spot.type = 'button'
    spot.className = 'spot'
    spot.dataset.role = page.dataset.role
    spot.setAttribute('aria-label', label)
    spot.setAttribute('aria-controls', 'details')
    spot.addEventListener('click', () => show(i))
    const row = Math.floor(i / 5)
    const col = row === 1 ? 4 - i % 5 : i % 5
    function setRect(prefix, x, y, w, h, W, H) {
      for (const [name, n] of Object.entries({x: x/W, y: y/H, w: w/W, h: h/H})) {
        spot.style.setProperty('--' + prefix + name, n * 100 + '%')
      }
    }
    setRect('', 89 + col * 350, [233, 645, 1081][row], 306, 340, 1880, 1584)
    setRect('m', 25, 354 + i * 247, 740, 205, 860, 4176)
    get('places').append(spot)
    return spot
  })

  function fromHash() {
    return steps.findIndex(page => '#' + page.id === location.hash)
  }

  function show(i, open = true, remember = true) {
    if (i < 0 || i >= steps.length) return
    index = i
    const page = steps[index]
    steps.forEach((node, j) => {
      node.hidden = j !== i
      if (j === i) spots[j].setAttribute('aria-current', 'step')
      else spots[j].removeAttribute('aria-current')
    })
    jump.value = page.id
    get('tag').textContent = page.id
    get('previous').disabled = i === 0
    get('next').disabled = i === steps.length - 1
    if (remember && location.hash !== '#' + page.id) {
      try { history.replaceState(null, '', '#' + page.id) } catch { /* file previews can restrict history */ }
    }
    if (!open) return
    if (narrow.matches) {
      if (!sheet.open) {
        sheet.append(panel)
        close.hidden = false
        sheet.showModal()
      }
      sheet.scrollTop = 0
    } else {
      spots[index].scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }
  }

  function restorePanel() {
    get('dock').append(panel)
    close.hidden = true
  }
  sheet.addEventListener('close', () => {
    if (sheet.open) return
    restorePanel()
    if (narrow.matches) {
      spots[index].focus({ preventScroll: true })
      spots[index].scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }
  })
  close.addEventListener('click', () => sheet.close())
  dispatch.querySelector('.close').addEventListener('click', () => dispatch.close())
  for (const modal of [sheet, dispatch]) {
    modal.addEventListener('click', e => {
      if (e.target !== modal) return
      const r = modal.getBoundingClientRect()
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) modal.close()
    })
  }
  get('rules').addEventListener('click', () => dispatch.showModal())
  get('pages').addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]')
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey) return
    const target = steps.findIndex(step => '#' + step.id === link.hash)
    if (target < 0) return
    event.preventDefault()
    show(target)
    const focus = sheet.open ? close : spots[target]
    focus.focus({preventScroll: true})
  })
  get('previous').addEventListener('click', () => show(index - 1))
  get('next').addEventListener('click', () => show(index + 1))
  jump.addEventListener('change', () => show(jump.selectedIndex))
  document.addEventListener('keydown', e => {
    if (e.target === jump || dispatch.open || e.altKey || e.metaKey || e.ctrlKey) return
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
    e.preventDefault()
    show(index + (e.key === 'ArrowRight' ? 1 : -1))
    if (!sheet.open) spots[index].focus({ preventScroll: true })
  })
  narrow.addEventListener('change', () => {
    if (!narrow.matches && sheet.open) sheet.close()
  })
  window.addEventListener('hashchange', () => show(fromHash(), true, false))
  window.addEventListener('beforeprint', () => {
    if (sheet.open) {
      sheet.close()
      restorePanel()
    }
  })
  document.querySelector('nav').hidden = false
  document.querySelector('.pager').hidden = false
  document.documentElement.classList.add('ready')
  const first = fromHash()
  show(Math.max(first, 0), first >= 0, false)
})()
