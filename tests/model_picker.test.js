import { beforeEach, describe, expect, it, vi } from 'vitest';
import { extension } from './comfy_app_stub.js';
import { api } from './comfy_api_stub.js';
import '../web/unet_thumbnails_v3.js';

function modelNode() {
  const model = { name: 'diffusion_model_name', value: 'models/first.safetensors', options: { values: ['models/first.safetensors', 'models/second.safetensors'] }, callback: vi.fn() };
  const node = { widgets: [model], setDirtyCanvas: vi.fn(), addDOMWidget: vi.fn((name, type, element, options) => {
    document.body.append(element);
    const widget = { name, type, element, options };
    node.widgets.push(widget);
    return widget;
  }) };
  return { node, model };
}

describe('Basement model picker in both node renderers', () => {
  beforeEach(() => document.body.replaceChildren());
  it('attaches synchronously with supported sizing and no canvas-only restriction', () => {
    const { node } = modelNode();
    extension.current.nodeCreated(node);
    const preview = node.widgets[1];
    expect(preview.name).toBe('unet_thumb');
    expect(preview.options.getMinHeight()).toBe(150);
    expect(preview.options.canvasOnly).toBeUndefined();
    expect(preview.options.serialize).toBe(false);
    expect(preview.options.hideInPanel).toBe(true);
    extension.current.nodeCreated(node);
    expect(node.addDOMWidget).toHaveBeenCalledOnce();
    preview.onRemove();
  });
  it('opens from the keyboard, picks a model, and preserves the loader callback', () => {
    const { node, model } = modelNode();
    const original = model.callback;
    extension.current.nodeCreated(node);
    const preview = node.widgets[1];
    preview.element.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    const choices = document.querySelectorAll('.unetThumb-cell');
    expect(choices).toHaveLength(2);
    choices[1].click();
    expect(model.value).toBe('models/second.safetensors');
    expect(original).toHaveBeenCalledWith(model.value);
    expect(preview.element.querySelector('.cap').textContent).toBe('second');
    expect(document.querySelector('.unetThumb-overlay')).toBeNull();
    preview.onRemove();
    expect(model.callback).toBe(original);
  });
  it('colors preview and picker rings from file metadata independently of the name', async () => {
    const { node, model } = modelNode();
    api.fetchApi.mockImplementation(async url => ({ ok: true, json: async () => ({ quantization: url.includes('second') ? 'FP8' : 'NVFP4' }) }));
    extension.current.nodeCreated(node);
    const preview = node.widgets[1];
    preview.element.querySelector('img').dispatchEvent(new Event('load'));
    await vi.waitFor(() => expect(preview.element.querySelector('.imgwrap').dataset.quantization).toBe('NVFP4'));
    expect(preview.element.querySelector('.imgwrap').style.getPropertyValue('--unet-quant-color')).toBe('#fb923c');
    preview.element.click();
    const choices = document.querySelectorAll('.unetThumb-cell');
    choices[1].querySelector('img').dispatchEvent(new Event('error'));
    await vi.waitFor(() => expect(choices[1].dataset.quantization).toBe('FP8'));
    expect(choices[1].title).toContain('Stored quantization: FP8');
    choices[1].click();
    expect(model.value).toBe('models/second.safetensors');
    preview.element.querySelector('img').dispatchEvent(new Event('load'));
    await vi.waitFor(() => expect(preview.element.querySelector('.imgwrap').dataset.quantization).toBe('FP8'));
    expect(preview.element.querySelector('.imgwrap').style.getPropertyValue('--unet-quant-color')).toBe('#ff5a5f');
    preview.onRemove();
  });
  it('sorts by natural name, folder and actual quantization without changing selection', async () => {
    const { node, model } = modelNode();
    model.options.values = ['z/A10.safetensors', 'a/Zebra.safetensors', 'a/A2.safetensors'];
    model.value = 'z/A10.safetensors';
    api.fetchApi.mockImplementation(async url => ({ ok: true, json: async () => ({ quantization: url.includes('A10') ? 'NVFP4' : url.includes('Zebra') ? 'INT8' : 'BF16' }) }));
    extension.current.nodeCreated(node);
    const preview = node.widgets[1];
    preview.element.click();
    const sort = document.querySelector('select[aria-label="Sort models"]');
    const names = () => [...document.querySelectorAll('.unetThumb-cell .name')].map(element => element.textContent);
    expect(names()).toEqual(['a/A2', 'z/A10', 'a/Zebra']);
    sort.value = 'reverse';
    sort.dispatchEvent(new Event('change'));
    expect(names()).toEqual(['a/Zebra', 'z/A10', 'a/A2']);
    sort.value = 'folder';
    sort.dispatchEvent(new Event('change'));
    expect(names()).toEqual(['a/A2', 'a/Zebra', 'z/A10']);
    sort.value = 'quant';
    sort.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(names()).toEqual(['a/A2', 'a/Zebra', 'z/A10']));
    expect(node.properties.basementModelSort).toBe('quant');
    expect(model.value).toBe('z/A10.safetensors');
    document.querySelector('.unetThumb-head .close').click();
    preview.onRemove();
  });
});

describe('Direct thumbnail selection', () => {
  beforeEach(() => document.body.replaceChildren());
  it('shows aligned H3 dimensions and run time as controls, links and saved values change', () => {
    const { node } = modelNode();
    node.comfyClass = 'BasementH3Loader';
    const ratio = { name: 'aspect_ratio', value: '1:1 (Square)' };
    const mp = { name: 'megapixels', value: 0.4, callback: vi.fn(() => 'updated') };
    const duration = { name: 'duration', value: 5 };
    const original = mp.callback;
    node.widgets.push(ratio, mp, duration);
    extension.current.nodeCreated(node);
    const preview = node.widgets.at(-1);
    const size = preview.element.querySelector('.h3-readout strong');
    const time = preview.element.querySelector('.h3-readout span');
    expect(size.textContent).toBe('640 × 640');
    expect(time.textContent).toBe('124 frames · 5.17 s');
    ratio.value = '16:9 (Widescreen)';
    mp.value = 1;
    expect(mp.callback(1)).toBe('updated');
    expect(original).toHaveBeenCalledWith(1);
    expect(size.textContent).toBe('1376 × 768');
    duration.value = 22.5 / 24;
    duration.callback();
    expect(time.textContent).toBe('22 frames · 0.92 s');
    node.inputs = [{ name: 'megapixels', link: 0 }, { name: 'duration', link: 1 }];
    node.onConnectionsChange();
    expect(size.textContent).toBe('Linked size');
    expect(time.textContent).toBe('Linked duration');
    node.inputs = [];
    duration.value = 15;
    ratio.value = '9:16 (Portrait Widescreen)';
    node.onConfigure({});
    expect(size.textContent).toBe('768 × 1376');
    expect(time.textContent).toBe('362 frames · 15.08 s');
    preview.onRemove();
    expect(mp.callback).toBe(original);
    expect(node.onConnectionsChange).toBeUndefined();
  });
  it.each(['BasementLoader', 'BasementH3Loader'])('opens %s from the image, fallback and keyboard without an extra button', type => {
    const { node, model } = modelNode();
    node.comfyClass = type;
    api.fetchApi.mockResolvedValue({ ok: false });
    extension.current.nodeCreated(node);
    const preview = node.widgets[1];
    const root = preview.element;
    expect(preview.options.serialize).toBe(false);
    expect(root.querySelector('.btn')).toBeNull();
    expect(root.getAttribute('role')).toBe('button');
    expect(root.tabIndex).toBe(0);
    root.querySelector('img').click();
    document.querySelectorAll('.unetThumb-cell')[1].click();
    expect(model.value).toBe('models/second.safetensors');
    root.querySelector('img').dispatchEvent(new Event('error'));
    root.querySelector('.ph').click();
    document.querySelector('.unetThumb-cell').click();
    expect(model.value).toBe('models/first.safetensors');
    for (const key of ['Enter', ' ']) {
      root.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
      expect(document.querySelectorAll('.unetThumb-cell')).toHaveLength(2);
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
      expect(document.querySelector('.unetThumb-overlay')).toBeNull();
    }
    model.value = 'models/second.safetensors';
    node.onConfigure({});
    expect(root.querySelector('.cap').textContent).toBe('second');
    expect(root.querySelector('img').src).toContain('second.safetensors');
    preview.onRemove();
  });
  it('keeps the thumbnail button on other loaders', () => {
    const { node, model } = modelNode();
    node.comfyClass = 'UNETLoader';
    model.name = 'unet_name';
    extension.current.nodeCreated(node);
    const preview = node.widgets[1];
    preview.element.querySelector('.btn').click();
    expect(document.querySelectorAll('.unetThumb-cell')).toHaveLength(2);
    document.querySelector('.unetThumb-head .close').click();
    preview.onRemove();
  });
});

describe('Combined Basement Loader compatibility', () => {
  it('repairs the old empty preview widget and keeps edited presets intact', () => {
    const { node } = modelNode();
    const preset = { name: 'preset', value: 'detail' };
    node.widgets.push(preset);
    node.comfyClass = 'BasementLoader';
    node.computeSize = () => [300, 620];
    node.setSize = vi.fn();
    node.setDirtyCanvas = vi.fn();
    extension.current.nodeCreated(node);
    preset.value = '';
    node.onConfigure({ size: [510, 440], widgets_values: Array(9).fill('') });
    expect(preset.value).toBe('detail');
    preset.value = 'uniform';
    node.onConfigure({ size: [510, 710], widgets_values: Array(14).fill('') });
    expect(preset.value).toBe('uniform');
    node.onRemoved();
    node.widgets.at(-1).onRemove();
  });
});
