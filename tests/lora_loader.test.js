import { beforeEach, describe, expect, it, vi } from 'vitest';
import { extension } from './comfy_app_stub.js';
import { api } from './comfy_api_stub.js';

const fetchApi = api.fetchApi;

import { addBasementLoras } from '../web/basement_lora_loader.js';
import { fetchPreview, normalizeEntries, mergeEntries, parseLoraText } from '../web/basement_lora_state.js';

function createRack() {
  const node = {
    properties: {}, size: [480, 420], setSize: vi.fn(size => { node.size = size; }), graph: { change: vi.fn() }, setDirtyCanvas: vi.fn(),
    addDOMWidget(name, type, element, options) {
      document.body.append(element);
      return Object.defineProperty({ element, callback: vi.fn(), computeLayoutSize: () => ({ minWidth: 0, minHeight: options.getMinHeight() }) }, 'value', { get: options.getValue, set: options.setValue });
    },
  };
  const { widget } = addBasementLoras(node);
  widget.value = Array.from({ length: 30 }, (_, index) => ({ name: `folder/LoRA ${index}.safetensors`, active: index === 0, strength: 0.7, clipStrength: 0 }));
  return { node, widget, root: widget.element };
}

describe('Basement LoRA Loader', () => {
  beforeEach(() => {
    document.body.replaceChildren();
    HTMLDialogElement.prototype.showModal = function () { this.open = true; };
    HTMLDialogElement.prototype.close = function () { this.open = false; this.dispatchEvent(new Event('close')); };
    HTMLElement.prototype.scrollIntoView = vi.fn();
    fetchApi.mockReset();
    fetchApi.mockResolvedValue({ ok: true, json: async () => ({ success: true, preview_url: '/api/lm/previews?path=test.png', relative_paths: ['new.safetensors'] }) });
  });
  it('loads matching library art through the Comfy API without querying LoRA Manager', async () => {
    fetchApi.mockResolvedValueOnce({ ok: true, json: async () => ({ available: true }) });
    const name = 'Library\\drawing & ink.safetensors';
    const encoded = encodeURIComponent(name);
    expect(await fetchPreview(name)).toBe('/unet_thumbnails/thumb?kind=loras&size=384&name=' + encoded);
    expect(fetchApi).toHaveBeenCalledTimes(1);
    expect(fetchApi).toHaveBeenCalledWith('/basement/lora-thumbnail?name=' + encoded);
  });
  it('falls back to local LoRA Manager on a miss or unavailable thumbnail route', async () => {
    for (const probe of [{ ok: true, json: async () => ({ available: false }) }, { ok: false }]) {
      fetchApi.mockResolvedValueOnce(probe);
      expect(await fetchPreview('ink.pt')).toBe(window.location.origin + '/api/lm/previews?path=test.png');
      expect(fetchApi).toHaveBeenLastCalledWith('/lm/loras/preview-url?name=ink.pt');
    }
    fetchApi.mockRejectedValueOnce(new Error('offline'));
    fetchApi.mockResolvedValueOnce({ ok: true, json: async () => ({ success: true, preview_url: 'https://example.org/x.png' }) });
    expect(await fetchPreview('ink.pt')).toBeNull();
  });
  it('preserves disabled entries, zero CLIP strength, and independent serialization', () => {
    const { widget, root } = createRack();
    expect(root.querySelectorAll('.basement-lora-card')).toHaveLength(30);
    root.querySelectorAll('.basement-lora-card button[aria-pressed]')[1].click();
    expect(widget.value[1]).toMatchObject({ active: true, strength: 0.7, clipStrength: 0 });
    const saved = widget.value;
    saved[1].strength = 9;
    expect(widget.value[1].strength).toBe(0.7);
    widget.onRemove();
  });
  it('edits strengths without rebuilding the card and without clamping values', () => {
    const { widget, root } = createRack();
    const input = root.querySelector('input[type=number]');
    input.value = '-12.5';
    input.dispatchEvent(new Event('change'));
    expect(widget.value[0].strength).toBe(-12.5);
    expect(widget.value[0].clipStrength).toBe(0);
    expect(root.querySelector('input[type=number]')).toBe(input);
    widget.onRemove();
  });
  it('shows only active LoRAs without changing the stack and restores every card', () => {
    const { widget, root, node } = createRack();
    const saved = widget.value;
    const filter = [...root.querySelectorAll('button')].find(button => button.textContent === 'Hide inactive');
    filter.click();
    expect(node.properties.basementLoraActiveOnly).toBe(true);
    expect(filter.getAttribute('aria-pressed')).toBe('true');
    expect(root.querySelectorAll('.basement-lora-card')).toHaveLength(1);
    expect(widget.value).toEqual(saved);
    root.querySelector('.basement-lora-card button[aria-pressed]').click();
    expect(root.querySelectorAll('.basement-lora-card')).toHaveLength(0);
    expect(root.querySelector('.basement-lora-cards').textContent).toContain('No active LoRAs');
    expect(widget.value[0]).toMatchObject({ active: false, strength: 0.7, clipStrength: 0 });
    filter.click();
    expect(node.properties.basementLoraActiveOnly).toBe(false);
    expect(root.querySelectorAll('.basement-lora-card')).toHaveLength(30);
    widget.onRemove();
  });
  it('adjusts model and CLIP strengths with visible arrow controls in both views', () => {
    const { widget, root } = createRack();
    const clickArrow = label => root.querySelector(`button[aria-label="${label} strength for folder/LoRA 0.safetensors"]`).click();
    clickArrow('Increase Model');
    expect(widget.value[0]).toMatchObject({ strength: 0.75, clipStrength: 0 });
    clickArrow('Decrease CLIP');
    expect(widget.value[0].clipStrength).toBe(-0.05);
    [...root.querySelectorAll('button')].find(button => button.textContent === 'Show list').click();
    clickArrow('Decrease Model');
    expect(widget.value[0].strength).toBe(0.7);
    clickArrow('Increase CLIP');
    expect(widget.value[0].clipStrength).toBe(0);
    widget.value = [{ name: 'linked', active: true, strength: 1, clipStrength: 1 }];
    root.querySelector('button[aria-label="Increase Model strength for linked"]').click();
    expect(widget.value[0]).toMatchObject({ strength: 1.05, clipStrength: 1.05 });
    widget.onRemove();
  });
  it('searches this stack in the popup without filtering or changing its entries', async () => {
    const { widget, root } = createRack();
    const saved = widget.value;
    const dialog = root.querySelector('dialog');
    expect(dialog.open).toBe(false);
    expect(root.querySelector(':scope > input')).toBeNull();
    [...root.querySelectorAll('button')].find(button => button.textContent === 'Hide inactive').click();
    root.querySelector('button[aria-label="Find LoRAs"]').click();
    expect(dialog.open).toBe(true);
    const scope = dialog.querySelector('select');
    scope.value = 'stack';
    scope.dispatchEvent(new Event('change'));
    const query = dialog.querySelector('input');
    query.value = 'LoRA 29';
    query.dispatchEvent(new Event('input'));
    await vi.waitFor(() => expect(dialog.querySelectorAll('.basement-lora-results button')).toHaveLength(1));
    await vi.waitFor(() => expect(dialog.querySelector('.basement-lora-result-image img')).not.toBeNull());
    expect(root.querySelectorAll('.basement-lora-card')).toHaveLength(1);
    dialog.querySelector('.basement-lora-results button').click();
    expect(dialog.open).toBe(false);
    expect(root.querySelectorAll('.basement-lora-card')).toHaveLength(30);
    expect(document.activeElement.dataset.name).toBe('folder/LoRA 29.safetensors');
    expect(widget.value).toEqual(saved);
    widget.onRemove();
  });
  it('doubles the resize minimum in list view and expands a narrow node', () => {
    const { widget, root, node } = createRack();
    expect(widget.computeLayoutSize()).toMatchObject({ minWidth: 420, minHeight: 260 });
    const view = [...root.querySelectorAll('button')].find(button => button.textContent === 'Show list');
    view.click();
    expect(widget.computeLayoutSize()).toMatchObject({ minWidth: 840, minHeight: 260 });
    expect(node.size).toEqual([840, 420]);
    node.size = [1000, 500];
    widget.value = widget.value;
    expect(node.size).toEqual([1000, 500]);
    view.click();
    expect(widget.computeLayoutSize().minWidth).toBe(420);
    expect(node.size).toEqual([1000, 500]);
    widget.onRemove();
  });
  it('imports the whole stack including disabled entries and keeps zero values', () => {
    expect(normalizeEntries(JSON.stringify([{ name: 'off', active: false, strength: 0, clipStrength: 0 }]))[0]).toMatchObject({ active: false, strength: 0, clipStrength: 0 });
    expect(mergeEntries([{ name: 'keep', active: false }], parseLoraText('<lora:new:-2:0>'))).toHaveLength(2);
    expect(parseLoraText('<lora:new:-2:0>')[0].clipStrength).toBe(0);
    expect(() => parseLoraText('<lora:new:bad>')).toThrow('Invalid strength');
  });
  it('queries the full library with the typed term and adds results beyond the default first page', async () => {
    const { widget, root } = createRack();
    root.querySelector('button[aria-label="Find LoRAs"]').click();
    const query = root.querySelector('input[aria-label="Search LoRAs"]');
    fetchApi.mockImplementation(async url => ({ ok: true, json: async () => url.includes('relative-paths')
      ? { success: true, relative_paths: ['far-away/custom.safetensors'] }
      : { success: false } }));
    query.value = 'far-away custom';
    query.dispatchEvent(new Event('input'));
    await vi.waitFor(() => expect(fetchApi).toHaveBeenCalledWith('/lm/loras/relative-paths?search=far-away%20custom&limit=60&offset=0'));
    await vi.waitFor(() => expect(root.querySelector('.basement-lora-results button')).not.toBeNull());
    query.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
    expect(widget.value).toHaveLength(31);
    expect(widget.value[30].name).toBe('far-away/custom.safetensors');
    widget.onRemove();
  });
  it('browses all folders past the first page and supports an explicit folder choice', async () => {
    const { widget, root } = createRack();
    fetchApi.mockImplementation(async url => ({ ok: true, json: async () => {
      if (url.endsWith('/folders')) return { folders: ['', 'AnimalKrea', 'Krea2'] };
      if (url.includes('/relative-paths')) return { success: true, relative_paths: url.includes('offset=60')
        ? ['Krea2/next.safetensors', 'Krea2/last.safetensors']
        : Array.from({ length: 60 }, (_, index) => `AnimalKrea/test${index}.safetensors`) };
      return { success: false };
    } }));
    root.querySelector('button[aria-label="Find LoRAs"]').click();
    const folder = root.querySelector('select[aria-label="Library folder"]');
    expect(folder.value).toBe('');
    await vi.waitFor(() => expect(root.querySelectorAll('.basement-lora-results button')).toHaveLength(60));
    const more = [...root.querySelectorAll('button')].find(button => button.textContent === 'Load more');
    expect(more.hidden).toBe(false);
    more.click();
    await vi.waitFor(() => expect(root.querySelectorAll('.basement-lora-results button')).toHaveLength(62));
    expect(fetchApi).toHaveBeenCalledWith('/lm/loras/relative-paths?search=&limit=60&offset=60');
    expect(more.hidden).toBe(true);
    folder.value = 'Krea2';
    folder.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(fetchApi).toHaveBeenCalledWith('/lm/loras/relative-paths?search=&limit=60&offset=0&folder=Krea2'));
    expect(widget.value).toHaveLength(30);
    widget.onRemove();
  });
  it('scrolls the rack before document canvas handlers can consume the wheel', () => {
    const { widget, root } = createRack();
    const cards = root.querySelector('.basement-lora-cards');
    Object.defineProperties(cards, { scrollHeight: { value: 1500 }, clientHeight: { value: 200 } });
    const canvasZoom = vi.fn();
    document.addEventListener('wheel', canvasZoom, { capture: true });
    const wheel = new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 120 });
    cards.firstElementChild.dispatchEvent(wheel);
    expect(cards.scrollTop).toBe(120);
    expect(wheel.defaultPrevented).toBe(true);
    expect(canvasZoom).not.toHaveBeenCalled();
    const pinch = new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 120, ctrlKey: true });
    cards.firstElementChild.dispatchEvent(pinch);
    expect(cards.scrollTop).toBe(120);
    expect(canvasZoom).toHaveBeenCalledTimes(1);
    document.removeEventListener('wheel', canvasZoom, { capture: true });
    widget.onRemove();
  });
  it('registers a distinct widget and provides a non-destructive copy action', () => {
    expect(Object.keys(extension.current.getCustomWidgets())).toEqual(['BASEMENT_LORAS']);
    const type = function () {};
    extension.current.beforeRegisterNodeDef(type, { name: 'Lora Loader (LoraManager)' });
    const options = [];
    type.prototype.getExtraMenuOptions.call({}, null, options);
    expect(options[0].content).toBe('Copy stack to Basement LoRA Loader');
  });

  it('copies inactive entries and incoming links without replacing the original node', () => {
    const type = function () {};
    extension.current.beforeRegisterNodeDef(type, { name: 'Lora Loader (LoraManager)' });
    const entries = [{ name: 'off', active: false, strength: 0.7, clipStrength: 0 }];
    const copy = { inputs: [{ name: 'model' }], widgets: [{ name: 'loras' }] };
    const connect = vi.fn();
    const source = {
      pos: [10, 20], size: [400, 500], widgets: [{ name: 'loras', value: entries }],
      inputs: [{ name: 'model', link: 9 }], setDirtyCanvas: vi.fn(),
      graph: { add: vi.fn(), change: vi.fn(), links: { 9: { origin_id: 1, origin_slot: 0 } }, getNodeById: () => ({ connect }) },
    };
    vi.stubGlobal('LiteGraph', { createNode: vi.fn(() => copy) });
    const options = [];
    type.prototype.getExtraMenuOptions.call(source, null, options);
    options[0].callback();
    expect(copy.widgets[0].value).toEqual(entries);
    expect(copy.widgets[0].value[0]).not.toBe(entries[0]);
    expect(source.widgets[0].value).toBe(entries);
    expect(connect).toHaveBeenCalledWith(0, copy, 0);
    expect(source.graph.add).toHaveBeenCalledWith(copy);
    vi.unstubAllGlobals();
  });
});
