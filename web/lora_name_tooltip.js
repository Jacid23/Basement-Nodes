let nextId = 0;

export function loraNameTooltip(root) {
  const tooltip = document.createElement('div');
  tooltip.className = 'basement-lora-name-tooltip';
  tooltip.id = `basement-lora-name-${++nextId}`;
  tooltip.setAttribute('role', 'tooltip');
  tooltip.setAttribute('popover', 'manual');
  tooltip.hidden = true;
  const name = document.createElement('strong');
  const folder = document.createElement('span');
  tooltip.append(name, folder);
  document.body.append(tooltip);
  let active = null;
  const listeners = new AbortController();
  const options = { signal: listeners.signal };

  function hide() {
    if (active) {
      const ids = (active.getAttribute('aria-describedby') || '').split(' ').filter(id => id && id !== tooltip.id);
      if (ids.length) active.setAttribute('aria-describedby', ids.join(' '));
      else active.removeAttribute('aria-describedby');
    }
    active = null;
    tooltip.hidePopover?.();
    tooltip.hidden = true;
  }

  function show(event) {
    const card = event.target.closest('[data-lora-name], .basement-lora-card');
    if (!card || !root.contains(card) || card === active) return;
    hide();
    active = card;
    const path = (card.dataset.loraName || card.dataset.name).replaceAll('\\', '/');
    const split = path.lastIndexOf('/');
    name.textContent = path.slice(split + 1);
    folder.textContent = split < 0 ? '' : path.slice(0, split);
    folder.hidden = split < 0;
    card.setAttribute('aria-describedby', [card.getAttribute('aria-describedby'), tooltip.id].filter(Boolean).join(' '));
    tooltip.hidden = false;
    tooltip.showPopover?.();
    const anchor = card.getBoundingClientRect();
    const bounds = tooltip.getBoundingClientRect();
    const left = Math.max(8, Math.min(anchor.left, window.innerWidth - bounds.width - 8));
    const above = anchor.top - bounds.height - 10;
    const top = above >= 8 ? above : Math.min(anchor.bottom + 10, window.innerHeight - bounds.height - 8);
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${Math.max(8, top)}px`;
  }

  root.addEventListener('pointerover', show, options);
  root.addEventListener('focusin', show, options);
  for (const type of ['pointerout', 'focusout']) root.addEventListener(type, event => {
    if (active && !active.contains(event.relatedTarget)) hide();
  }, options);
  root.addEventListener('keydown', event => { if (event.key === 'Escape') hide(); }, options);
  root.addEventListener('pointerdown', hide, options);
  window.addEventListener('scroll', hide, { ...options, capture: true });
  window.addEventListener('resize', hide, options);
  window.addEventListener('blur', hide, options);
  return { hide, remove() { hide(); listeners.abort(); tooltip.remove(); } };
}
