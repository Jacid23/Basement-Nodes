import { app } from '../../scripts/app.js';
import { api } from '../../scripts/api.js';

const fields = ['kind', 'preset_name', 'description', 'lora_name', 'strength_model', 'strength_clip', 'thumbnail'];
const widget = (node, name) => node.widgets?.find(item => item.name === name);
const values = node => Object.fromEntries(fields.map(name => [name, widget(node, name)?.value]));

function source(node, name, visited = new Set()) {
  const slot = node.inputs?.findIndex(input => input.name === name) ?? -1;
  if (slot < 0 || node.inputs[slot].link == null) return null;
  const upstream = node.getInputNode(slot);
  if (!upstream) return null;
  if (visited.has(upstream)) throw new Error('Live preview: circular connection.');
  visited.add(upstream);
  if (upstream.type === 'Reroute' || upstream.comfyClass === 'Reroute') {
    return source(upstream, upstream.inputs?.[0]?.name, visited);
  }
  return upstream;
}

function textValue(node, name) {
  const upstream = source(node, name);
  if (upstream) {
    if (upstream.type !== 'PrimitiveNode' && upstream.comfyClass !== 'PrimitiveNode') {
      throw new Error(`Live preview cannot evaluate ${upstream.title || upstream.type}. Use a direct text field or Primitive value.`);
    }
    const input = upstream.widgets?.[0];
    return input?.inputEl?.value ?? input?.value ?? '';
  }
  const input = widget(node, name);
  return input?.inputEl?.value ?? input?.value ?? '';
}

export function sceneSnapshot(node) {
  const data = Object.fromEntries(['pairing', 'output_mode', 'index', 'prepend', 'middle', 'postpend'].map(name => [name, textValue(node, name)]));
  for (const name of ['shot', 'location', 'character_a', 'character_b', 'lighting']) {
    const preset = source(node, name);
    if (preset && preset.comfyClass !== 'BasementScenePreset' && preset.type !== 'BasementScenePreset') {
      throw new Error(`Live preview expects a Scene Preset at ${name}.`);
    }
    data[name] = preset ? { ...values(preset), description: textValue(preset, 'description') } : null;
  }
  for (const name of ['actions_a', 'actions_b']) {
    const batcher = source(node, name);
    if (batcher && batcher.comfyClass !== 'BasementActionBatcher' && batcher.type !== 'BasementActionBatcher') {
      throw new Error(`Live preview expects an Action Batcher at ${name}.`);
    }
    data[name] = batcher ? { actions: textValue(batcher, 'actions'), separator: textValue(batcher, 'separator') } : null;
  }
  return data;
}

export function livePreview(node, preview, status) {
  let signature;
  let controller;
  let disposed = false;
  const update = async () => {
    let data;
    try { data = sceneSnapshot(node); }
    catch (error) {
      controller?.abort();
      signature = undefined;
      preview.value = '';
      status.textContent = error.message;
      return;
    }
    const next = JSON.stringify(data);
    if (next === signature || disposed) return;
    signature = next;
    controller?.abort();
    controller = new AbortController();
    status.textContent = 'Updating preview…';
    try {
      const result = await request('/basement/scene-preview', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: next, signal: controller.signal,
      });
      if (disposed || next !== signature) return;
      preview.value = result.prompts.map((text, i) => `${i + 1}. ${text}`).join('\n\n');
      const count = result.count;
      status.textContent = data.output_mode === 'cycle one per queued run'
        ? `Live · prompt ${Number(data.index) % count + 1} of ${count}`
        : `Live · ${count} ${count === 1 ? 'prompt' : 'prompts'}`;
    } catch (error) {
      if (disposed || next !== signature || error.name === 'AbortError') return;
      preview.value = '';
      status.textContent = error.message;
    }
  };
  // Read current widget values, including in-progress multiline typing, without
  // replacing global graph callbacks or queuing any workflow execution.
  const timer = setInterval(update, 200);
  update();
  return { update, dispose() { disposed = true; clearInterval(timer); controller?.abort(); } };
}

export function thumbnailUrl(path) {
  if (!path) return '';
  const parts = path.replaceAll('\\', '/').split('/');
  const filename = parts.pop();
  return api.apiURL(`/view?${new URLSearchParams({ filename, subfolder: parts.join('/'), type: 'input' })}`);
}

function element(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text) el.textContent = text;
  return el;
}

function button(label, action) {
  const el = element('button', '', label);
  el.type = 'button';
  el.addEventListener('click', action);
  return el;
}

async function request(path, options) {
  const response = await api.fetchApi(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}

export function applyPreset(node, data) {
  for (const name of fields) {
    const target = widget(node, name);
    if (target && data[name] !== undefined) target.value = data[name];
  }
  node.sceneRefresh?.();
  app.graph?.setDirtyCanvas(true, true);
}

function picker(node, report) {
  const dialog = element('dialog', 'basement-scene-dialog');
  const header = element('header');
  const title = element('h2', '', 'Scene library');
  const close = button('Close', () => dialog.close());
  header.append(title, close);
  const search = element('input');
  search.type = 'search';
  search.placeholder = 'Search names and descriptions';
  search.setAttribute('aria-label', 'Search scene presets');
  const tabs = element('div', 'scene-tabs');
  const grid = element('div', 'scene-grid');
  const status = element('p', 'scene-status', 'Loading presets…');
  status.setAttribute('role', 'status');
  let kind = widget(node, 'kind').value;
  let library = [];
  const render = () => {
    grid.replaceChildren();
    for (const tab of tabs.children) tab.setAttribute('aria-pressed', String(tab.dataset.kind === kind));
    const query = search.value.trim().toLowerCase();
    const found = library.filter(item => item.kind === kind && `${item.preset_name} ${item.description}`.toLowerCase().includes(query));
    status.textContent = found.length ? `${found.length} presets · select a card to use it` : 'No presets here yet. Configure this node, upload a thumbnail, then Save preset.';
    for (const item of found) {
      const card = button('', () => { applyPreset(node, item); dialog.close(); });
      card.className = 'scene-card';
      const art = element('div', 'scene-card-art');
      if (item.thumbnail) {
        const img = element('img');
        img.src = thumbnailUrl(item.thumbnail);
        img.alt = '';
        img.loading = 'lazy';
        img.addEventListener('error', () => { art.textContent = item.kind.toUpperCase(); }, { once: true });
        art.append(img);
      } else art.textContent = item.kind.toUpperCase();
      card.append(art, element('strong', '', item.preset_name), element('span', '', item.lora_name === 'None' ? 'Text only' : `LoRA · ${item.strength_model}`));
      card.title = `${item.description}\n${item.lora_name}`;
      grid.append(card);
    }
  };
  for (const type of ['character', 'location', 'shot', 'lighting']) {
    const label = type === 'shot' ? 'Camera shots' : type === 'lighting' ? 'Lighting' : `${type[0].toUpperCase()}${type.slice(1)}s`;
    const tab = button(label, () => { kind = type; render(); });
    tab.dataset.kind = type;
    tabs.append(tab);
  }
  search.addEventListener('input', render);
  dialog.append(header, tabs, search, status, grid);
  document.body.append(dialog);
  dialog.addEventListener('close', () => { dialog.remove(); node.sceneLibrary = null; }, { once: true });
  node.sceneLibrary = dialog;
  dialog.showModal();
  request('/basement/scene-presets', { cache: 'no-store' }).then(data => { library = data; render(); }).catch(error => { status.textContent = error.message; report(error.message); });
}

function presetControls(node) {
  const root = element('div', 'basement-scene-controls');
  const art = element('div', 'scene-selected-art');
  const title = element('strong');
  const status = element('span', 'scene-status');
  status.setAttribute('role', 'status');
  const controls = element('div', 'scene-buttons');
  const report = message => { status.textContent = message; };
  const upload = element('input');
  upload.type = 'file';
  upload.accept = 'image/png,image/jpeg,image/webp';
  upload.hidden = true;
  upload.addEventListener('change', async () => {
    const file = upload.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append('image', file);
    form.append('type', 'input');
    form.append('subfolder', 'basement-scenes');
    try {
      const result = await request('/upload/image', { method: 'POST', body: form });
      widget(node, 'thumbnail').value = [result.subfolder, result.name].filter(Boolean).join('/');
      node.sceneRefresh();
      report('Thumbnail set. Save preset to keep it in the library.');
    } catch (error) { report(error.message); }
    upload.value = '';
  });
  controls.append(button('Choose preset', () => picker(node, report)), button('Upload thumbnail', () => upload.click()),
    button('Save preset', async () => {
      const data = values(node);
      try {
        const library = await request('/basement/scene-presets', { cache: 'no-store' });
        const existing = library.some(item => item.kind === data.kind && item.preset_name.toLowerCase() === String(data.preset_name).trim().toLowerCase());
        if (existing && !window.confirm(`Replace saved ${data.kind} “${data.preset_name}”?`)) return;
        const saved = await request('/basement/scene-presets', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Basement-Scene': '1' }, body: JSON.stringify(data) });
        applyPreset(node, saved);
        report('Saved to scene library.');
      } catch (error) { report(error.message); }
    }));
  root.append(art, title, controls, status, upload);
  node.sceneRefresh = () => {
    const data = values(node);
    title.textContent = data.preset_name || 'Untitled preset';
    art.replaceChildren();
    if (data.thumbnail) {
      const img = element('img');
      img.alt = data.preset_name || 'Selected preset';
      img.src = thumbnailUrl(data.thumbnail);
      img.addEventListener('error', () => { art.textContent = 'Thumbnail unavailable — upload a replacement'; }, { once: true });
      art.append(img);
    } else art.textContent = `${data.kind || 'character'} · no thumbnail`;
  };
  for (const name of fields) {
    const target = widget(node, name);
    if (!target) continue;
    const previous = target.callback;
    target.callback = function (...args) { previous?.apply(this, args); node.sceneRefresh(); };
  }
  node.addDOMWidget('scene_library', 'div', root, { serialize: false, getMinHeight: () => 235, getMaxHeight: () => 235 });
  node.sceneRefresh();
}

app.registerExtension({
  name: 'Basement.ScenePrompts',
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (!['BasementScenePreset', 'BasementActionBatcher', 'BasementSceneComposer'].includes(nodeData.name)) return;
    if (!document.querySelector('link[data-basement-scenes]')) {
      const link = element('link');
      link.dataset.basementScenes = '';
      link.rel = 'stylesheet';
      link.href = new URL('./scene_prompts.css', import.meta.url).href;
      document.head.append(link);
    }
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function (...args) {
      const result = created?.apply(this, args);
      if (nodeData.name === 'BasementScenePreset') presetControls(this);
      if (nodeData.name === 'BasementSceneComposer') {
        const root = element('div', 'basement-scene-live');
        const status = element('span', 'scene-status');
        status.setAttribute('role', 'status');
        const preview = element('textarea', 'basement-scene-preview');
        preview.readOnly = true;
        preview.placeholder = 'Connect presets and action batchers. The prompt updates as you edit.';
        preview.setAttribute('aria-label', 'Composed scene prompts');
        this.scenePreview = preview;
        root.append(status, preview);
        this.addDOMWidget('scene_preview', 'div', root, { serialize: false, getMinHeight: () => 185, getMaxHeight: () => 285 });
        this.sceneLivePreview = livePreview(this, preview, status);
      }
      this.setSize([Math.max(this.size[0], 390), Math.max(this.size[1], this.computeSize()[1])]);
      return result;
    };
    const configured = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function (...args) {
      const result = configured?.apply(this, args);
      this.sceneRefresh?.();
      this.sceneLivePreview?.update();
      return result;
    };
    const executed = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      executed?.apply(this, arguments);
      if (this.scenePreview && !this.sceneLivePreview && message.scene_preview) {
        this.scenePreview.value = message.scene_preview.map((text, i) => `${i + 1}. ${text}`).join('\n\n');
      }
    };
    const removed = nodeType.prototype.onRemoved;
    nodeType.prototype.onRemoved = function (...args) {
      this.sceneLibrary?.close();
      this.sceneLivePreview?.dispose();
      return removed?.apply(this, args);
    };
  },
});
