import { app } from "../../scripts/app.js";
import { normalizeEntries, mergeEntries, parseLoraText, fetchLibrary, fetchPreview, fetchFolders } from './basement_lora_state.js';
import { preserveNodeSize } from './node_size.js';
import { loraNameTooltip } from './lora_name_tooltip.js';

const NODE = 'BasementLoraLoader';
const GRID_MIN_WIDTH = 420;
const LIST_MIN_WIDTH = GRID_MIN_WIDTH * 2;
const style = document.createElement('link');
style.rel = 'stylesheet';
style.href = new URL('./basement_lora_loader.css', import.meta.url).href;
document.head.append(style);

function button(label, action) {
  const element = document.createElement('button');
  element.type = 'button';
  element.textContent = label;
  element.addEventListener('click', action);
  return element;
}

export function addBasementLoras(node, { onRender, prepareEntries, isDuplicate = (entry, name) => entry.name === name } = {}) {
  preserveNodeSize(node);
  const root = document.createElement('div');
  root.className = 'basement-lora-rack';
  const nameTooltip = loraNameTooltip(root);
  const tools = document.createElement('div');
  tools.className = 'basement-lora-tools';
  const count = document.createElement('span');
  const status = document.createElement('div');
  status.className = 'basement-lora-status';
  status.setAttribute('role', 'status');
  const cards = document.createElement('div');
  cards.className = 'basement-lora-cards';
  const picker = document.createElement('dialog');
  picker.className = 'basement-lora-picker';
  picker.setAttribute('aria-label', 'Find LoRAs');
  root.append(tools, status, cards, picker);
  let entries = [];
  let removed = false;
  let searchTimer;
  let searchGeneration = 0;
  const previews = new Map();
  let draggedName = null;

  const widget = node.addDOMWidget('loras', 'BASEMENT_LORAS', root, {
    getValue: () => entries.map(entry => ({ ...entry })),
    setValue: value => { entries = normalizeEntries(value); if (prepareEntries) entries = prepareEntries(entries); render(); },
    getMinHeight: () => 260,
    hideOnZoom: true,
    hideInPanel: true,
    selectOn: ['click', 'focus'],
  });
  const layoutSize = widget.computeLayoutSize.bind(widget);
  widget.computeLayoutSize = (...args) => ({
    ...layoutSize(...args),
    minWidth: node.properties?.basementLoraList ? LIST_MIN_WIDTH : GRID_MIN_WIDTH,
  });
  const commit = () => {
    widget.callback?.(widget.value);
    node.graph?.change();
    node.setDirtyCanvas?.(true, true);
  };
  const setEntries = value => { widget.value = value; commit(); };
  const toggleAll = button('All off', () => {
    const active = !entries.every(entry => entry.active);
    setEntries(entries.map(entry => ({ ...entry, active })));
  });
  const view = button('Grid', () => {
    node.properties ||= {};
    node.properties.basementLoraList = !node.properties.basementLoraList;
    render();
    commit();
  });
  const activeOnly = button('Hide inactive', () => {
    node.properties ||= {};
    node.properties.basementLoraActiveOnly = !node.properties.basementLoraActiveOnly;
    render();
    commit();
  });
  const pastePanel = document.createElement('div');
  pastePanel.className = 'basement-lora-paste';
  pastePanel.hidden = true;
  const find = button('⌕', () => {
    picker.showModal();
    picker.querySelector('input').focus();
    picker.querySelector('input').dispatchEvent(new Event('input'));
  });
  find.setAttribute('aria-label', 'Find LoRAs');
  find.title = 'Search LoRA library or this stack';
  tools.append(count, find, toggleAll, activeOnly, view, button('Paste stack', () => {
    pastePanel.hidden = !pastePanel.hidden;
  }));
  root.insertBefore(pastePanel, cards);
  for (const type of ['pointerdown', 'keydown']) {
    root.addEventListener(type, event => event.stopPropagation());
  }
  const scrollRack = event => {
    if (!root.contains(event.target) || event.ctrlKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    let scrollable = event.target.closest('.basement-lora-results, textarea, .basement-lora-picker, .basement-lora-cards');
    while (scrollable && scrollable.scrollHeight <= scrollable.clientHeight + 1) {
      scrollable = scrollable.parentElement.closest('.basement-lora-results, .basement-lora-picker, .basement-lora-cards');
    }
    scrollable ||= cards;
    const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? scrollable.clientHeight : 1;
    scrollable.scrollTop += event.deltaY * unit;
    event.preventDefault();
    event.stopImmediatePropagation();
  };
  window.addEventListener('wheel', scrollRack, { capture: true, passive: false });

  function renderPicker() {
    const header = document.createElement('div');
    header.className = 'basement-lora-picker-head';
    const scope = document.createElement('select');
    scope.setAttribute('aria-label', 'Search scope');
    for (const [value, label] of [['library', 'Library'], ['stack', 'This stack']]) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = label;
      scope.append(option);
    }
    const query = document.createElement('input');
    query.type = 'search';
    query.placeholder = 'Search LoRAs…';
    query.setAttribute('aria-label', 'Search LoRAs');
    const folder = document.createElement('select');
    folder.setAttribute('aria-label', 'Library folder');
    const allFolders = document.createElement('option');
    allFolders.value = '';
    allFolders.textContent = 'All folders';
    folder.append(allFolders);
    let foldersLoaded = false;
    header.append(scope, query, folder, button('Close', () => picker.close()));
    const message = document.createElement('div');
    message.className = 'basement-lora-status';
    message.setAttribute('role', 'status');
    const results = document.createElement('div');
    results.className = 'basement-lora-results';
    const more = button('Load more', () => {
      more.disabled = true;
      updateResults(searchGeneration, true);
    });
    more.hidden = true;
    picker.append(header, message, results, more);
    const paste = document.createElement('textarea');
    paste.placeholder = 'Paste <lora:name:strength> entries';
    paste.setAttribute('aria-label', 'Paste LoRA entries');
    pastePanel.append(paste, button('Add pasted LoRAs', () => {
      try {
        setEntries(mergeEntries(entries, parseLoraText(paste.value)));
        paste.value = '';
        status.textContent = '';
      } catch (error) { status.textContent = error.message; }
    }));
    picker.addEventListener('close', () => {
      ++searchGeneration;
      clearTimeout(searchTimer);
    });
    picker.addEventListener('click', event => { if (event.target === picker) picker.close(); });
    const updateResults = async (generation, append = false) => {
      message.textContent = 'Searching…';
      try {
        const matches = scope.value === 'stack'
          ? entries.filter(entry => entry.name.toLowerCase().includes(query.value.toLowerCase())).map(entry => entry.name)
          : await fetchLibrary(query.value.trim(), { offset: append ? results.children.length : 0, folder: folder.value });
        if (removed || !picker.open || generation !== searchGeneration) return;
        const items = matches.map(name => {
          const existing = entries.some(entry => isDuplicate(entry, name));
          const item = button('', () => {
            if (scope.value === 'stack') {
              const entry = entries.find(entry => entry.name === name);
              if (!entry) return;
              node.properties ||= {};
              if (!entry.active) node.properties.basementLoraActiveOnly = false;
              render();
              commit();
              picker.close();
              const card = [...cards.children].find(card => card.dataset.name === name);
              card?.focus();
              card?.scrollIntoView({ block: 'nearest' });
            } else if (!entries.some(entry => isDuplicate(entry, name))) {
              setEntries([...entries, { name, active: true, strength: 1, clipStrength: 1 }]);
              item.disabled = true;
              item.setAttribute('aria-label', `${name} — already in stack`);
              message.textContent = `Added: ${name}`;
            }
          });
          item.dataset.loraName = name;
          item.setAttribute('aria-label', name);
          item.disabled = scope.value === 'library' && existing;
          const image = document.createElement('div');
          image.className = 'basement-lora-result-image';
          image.textContent = 'No preview';
          if (!previews.has(name)) previews.set(name, fetchPreview(name).catch(() => null));
          previews.get(name).then(url => {
            if (!url || removed || !results.contains(item)) return;
            const img = document.createElement('img');
            img.alt = '';
            img.loading = 'lazy';
            img.src = url;
            img.addEventListener('error', () => image.replaceChildren('No preview'), { once: true });
            image.replaceChildren(img);
          });
          const label = document.createElement('span');
          label.textContent = name.split(/[\\/]/).pop().replace(/\.[^.]+$/, '');
          item.append(image, label);
          return item;
        });
        if (append) results.append(...items);
        else results.replaceChildren(...items);
        more.hidden = scope.value !== 'library' || matches.length < 60;
        more.disabled = false;
        message.textContent = results.children.length ? `${results.children.length} shown · ${scope.value === 'stack' ? 'This stack' : folder.value || 'All folders'}${more.hidden ? '' : ' · More results available'}` : 'No matching LoRAs.';
      } catch (error) {
        if (!removed && generation === searchGeneration) { message.textContent = error.message; more.disabled = false; }
      }
    };
    query.addEventListener('input', () => {
      clearTimeout(searchTimer);
      const generation = ++searchGeneration;
      results.replaceChildren();
      more.hidden = true;
      if (!foldersLoaded) {
        foldersLoaded = true;
        fetchFolders().then(folders => {
          if (removed) return;
          for (const path of folders.filter(Boolean)) {
            const option = document.createElement('option');
            option.value = path;
            option.textContent = path;
            folder.append(option);
          }
        }).catch(() => { foldersLoaded = false; });
      }
      searchTimer = setTimeout(() => updateResults(generation), scope.value === 'stack' ? 0 : 200);
    });
    folder.addEventListener('change', () => query.dispatchEvent(new Event('input')));
    scope.addEventListener('change', () => { folder.disabled = scope.value === 'stack'; query.dispatchEvent(new Event('input')); });
    query.addEventListener('keydown', event => {
      if (event.key === 'ArrowDown') { event.preventDefault(); results.querySelector('button:not(:disabled)')?.focus(); }
      if (event.key === 'Enter') { event.preventDefault(); results.querySelector('button:not(:disabled)')?.click(); }
    });
    results.addEventListener('keydown', event => {
      if (!['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) return;
      event.preventDefault();
      const choices = [...results.querySelectorAll('button:not(:disabled)')];
      const direction = ['ArrowDown', 'ArrowRight'].includes(event.key) ? 1 : -1;
      (choices[choices.indexOf(event.target) + direction] || query).focus();
    });
  }

  function strengthInput(entry, key, label) {
    const control = document.createElement('div');
    control.className = 'basement-lora-strength';
    const input = document.createElement('input');
    input.type = 'number';
    input.step = '0.05';
    input.value = entry[key];
    input.setAttribute('aria-label', `${label} strength for ${entry.name}`);
    input.title = label;
    input.addEventListener('change', () => {
      const value = Number(input.value);
      if (!input.value.trim() || !Number.isFinite(value)) { input.value = entry[key]; return; }
      const linked = !entry.expanded && entry.clipStrength === entry.strength;
      entry[key] = value;
      if (key === 'strength' && linked) entry.clipStrength = value;
      commit();
    });
    const arrows = document.createElement('div');
    arrows.className = 'basement-lora-strength-arrows';
    for (const [symbol, direction, action] of [['▲', 1, 'Increase'], ['▼', -1, 'Decrease']]) {
      const arrow = button(symbol, () => {
        input.value = Number((entry[key] + direction * 0.05).toFixed(10));
        input.dispatchEvent(new Event('change'));
      });
      arrow.setAttribute('aria-label', `${action} ${label} strength for ${entry.name}`);
      arrows.append(arrow);
    }
    control.append(input, arrows);
    return control;
  }

  function render() {
    if (removed) return;
    nameTooltip.hide();
    const names = new Set(entries.map(entry => entry.name));
    for (const name of previews.keys()) if (!names.has(name)) previews.delete(name);
    count.textContent = `${entries.filter(entry => entry.active).length} / ${entries.length} on`;
    toggleAll.textContent = entries.every(entry => entry.active) ? 'All off' : 'All on';
    const list = node.properties?.basementLoraList === true;
    if (list && node.size[0] < LIST_MIN_WIDTH) node.setSize([LIST_MIN_WIDTH, node.size[1]]);
    root.classList.toggle('basement-lora-list', list);
    view.textContent = list ? 'Show grid' : 'Show list';
    const onlyActive = node.properties?.basementLoraActiveOnly === true;
    activeOnly.textContent = onlyActive ? 'Show all' : 'Hide inactive';
    activeOnly.setAttribute('aria-pressed', String(onlyActive));
    cards.replaceChildren();
    for (const entry of entries.filter(entry => !onlyActive || entry.active)) {
      const card = document.createElement('div');
      card.className = 'basement-lora-card';
      card.dataset.name = entry.name;
      card.dataset.active = entry.active;
      card.tabIndex = 0;
      card.setAttribute('aria-label', entry.name);
      const caption = document.createElement('span');
      caption.className = 'basement-lora-caption';
      caption.textContent = entry.name;
      const image = document.createElement('div');
      image.className = 'basement-lora-image';
      image.textContent = 'No preview';
      if (!previews.has(entry.name)) previews.set(entry.name, fetchPreview(entry.name).catch(() => null));
      previews.get(entry.name).then(url => {
        if (!url || removed || !cards.contains(card)) return;
        const img = document.createElement('img');
        img.alt = '';
        img.loading = 'lazy';
        img.decoding = 'async';
        img.draggable = false;
        img.addEventListener('error', () => image.replaceChildren('No preview'), { once: true });
        img.src = url;
        image.replaceChildren(img);
      });
      const controls = document.createElement('div');
      controls.className = 'basement-lora-controls';
      const toggle = button(entry.active ? 'On' : 'Off', () => {
        entry.active = !entry.active;
        card.dataset.active = entry.active;
        toggle.textContent = entry.active ? 'On' : 'Off';
        toggle.setAttribute('aria-pressed', String(entry.active));
        count.textContent = `${entries.filter(item => item.active).length} / ${entries.length} on`;
        toggleAll.textContent = entries.every(item => item.active) ? 'All off' : 'All on';
        if (onlyActive || onRender) render();
        commit();
      });
      toggle.setAttribute('aria-label', `Enable ${entry.name}`);
      toggle.setAttribute('aria-pressed', String(entry.active));
      const clip = button('CLIP', () => { entry.expanded = !entry.expanded; render(); commit(); });
      clip.setAttribute('aria-expanded', String(Boolean(entry.expanded)));
      const remove = button('×', () => setEntries(entries.filter(item => item !== entry)));
      remove.setAttribute('aria-label', `Remove ${entry.name}`);
      const handle = button('⠿', () => {});
      handle.title = 'Drag to reorder; Alt + arrow keys to move';
      handle.setAttribute('aria-label', `Reorder ${entry.name}`);
      handle.draggable = true;
      handle.addEventListener('dragstart', event => { draggedName = entry.name; event.dataTransfer.setData('text/plain', entry.name); });
      handle.addEventListener('dragend', () => { draggedName = null; });
      const moveTo = index => {
        const next = entries.filter(item => item !== entry);
        next.splice(index, 0, entry);
        setEntries(next);
      };
      handle.addEventListener('keydown', event => {
        if (!event.altKey || !['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) return;
        event.preventDefault();
        const direction = ['ArrowUp', 'ArrowLeft'].includes(event.key) ? -1 : 1;
        moveTo(Math.max(0, Math.min(entries.length - 1, entries.indexOf(entry) + direction)));
        [...cards.querySelectorAll('.basement-lora-card')].find(item => item.dataset.name === entry.name)?.querySelector('button').focus();
      });
      card.addEventListener('dragover', event => { if (draggedName) event.preventDefault(); });
      card.addEventListener('drop', event => {
        if (!draggedName) return;
        event.preventDefault();
        const moving = entries.find(item => item.name === draggedName);
        if (!moving || moving === entry) return;
        const next = entries.filter(item => item !== moving);
        next.splice(next.indexOf(entry), 0, moving);
        draggedName = null;
        setEntries(next);
      });
      controls.append(handle, toggle, clip, remove);
      const strengths = document.createElement('div');
      strengths.className = 'basement-lora-strengths';
      strengths.append(strengthInput(entry, 'strength', 'Model'));
      if (entry.expanded || entry.clipStrength !== entry.strength) strengths.append(strengthInput(entry, 'clipStrength', 'CLIP'));
      card.append(image, caption, controls, strengths);
      cards.append(card);
    }
    if (!entries.length) cards.textContent = 'Add LoRAs from your library or paste an existing stack.';
    else if (onlyActive && !entries.some(entry => entry.active)) cards.textContent = 'No active LoRAs. Use Show all to enable one.';
    onRender?.({ root, cards, entries, widget, commit, setEntries });
  }
  widget.onRemove = () => {
    removed = true;
    nameTooltip.remove();
    clearTimeout(searchTimer);
    window.removeEventListener('wheel', scrollRack, { capture: true });
    previews.clear();
    if (picker.open) picker.close();
    root.remove();
  };
  renderPicker();
  render();
  return { widget, minWidth: GRID_MIN_WIDTH, minHeight: 260 };
}

app.registerExtension({
  name: 'Basement.LoRALoader',
  getCustomWidgets: () => ({ BASEMENT_LORAS: node => addBasementLoras(node) }),
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name === 'Lora Loader (LoraManager)') {
      const menu = nodeType.prototype.getExtraMenuOptions;
      nodeType.prototype.getExtraMenuOptions = function (_, options) {
        menu?.apply(this, arguments);
        options.push({ content: 'Copy stack to Basement LoRA Loader', callback: () => {
          const source = this.widgets?.find(widget => widget.name === 'loras');
          const copy = globalThis.LiteGraph.createNode(NODE);
          copy.pos = [this.pos[0] + this.size[0] + 40, this.pos[1]];
          this.graph.add(copy);
          copy.widgets.find(widget => widget.name === 'loras').value = normalizeEntries(source?.value);
          for (const input of this.inputs || []) {
            if (input.link == null) continue;
            const link = this.graph.links[input.link];
            const targetSlot = copy.inputs.findIndex(slot => slot.name === input.name);
            if (link && targetSlot >= 0) this.graph.getNodeById(link.origin_id)?.connect(link.origin_slot, copy, targetSlot);
          }
          this.graph.change();
          this.setDirtyCanvas(true, true);
        } });
      };
    }
    if (nodeData.name !== NODE) return;
    const onCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = onCreated?.apply(this, arguments);
      this.serialize_widgets = true;
      this.setSize([Math.max(this.size[0], 480), Math.max(this.size[1], 420)]);
      return result;
    };
  },
});
