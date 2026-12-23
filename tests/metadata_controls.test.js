import { beforeEach, expect, it, vi } from 'vitest';
import { api } from './comfy_api_stub.js';
import { applyMetadata, matchModel, metadataLoras, addMetadataControls, attachViewerImage } from '../web/metadata_controls.js';

const widget = (name, value, values) => ({ name, value, options: { values }, callback: vi.fn() });
let viewer, loader, sampler, loras;
beforeEach(() => {
    loader = { type: 'BasementLoader', id: 1, widgets: [widget('diffusion_model_name', 'old', ['folder/model.safetensors']), widget('clip_name', 'old', ['qwen.safetensors']), widget('clip_type', 'flux', ['flux', 'krea2']), widget('vae_name', 'old', ['vae.safetensors'])] };
    sampler = { type: 'BasementUISamplerControl', id: 2, widgets: [widget('seed', 42), widget('cfg', 1), widget('steps', 6), widget('sampler_name', 'euler', ['euler', 'er_sde']), widget('scheduler', 'normal', ['normal', 'simple']), widget('control_after_generate', 'randomize', ['fixed', 'randomize'])] };
    loras = { type: 'BasementLoraLoader', id: 3, widgets: [widget('loras', [{ name: 'old' }])] };
    viewer = { properties: {}, graph: { _nodes: [loader, sampler, loras], beforeChange: vi.fn(), afterChange: vi.fn(), change: vi.fn() } };
    api.fetchApi.mockReset();
    api.fetchApi.mockResolvedValue({ ok: true, json: async () => ['styles/art.safetensors'] });
});
const item = { fields: { model: 'model.safetensors', txt_encoder: 'qwen.safetensors', clip: 'Not used', vae: 'vae.safetensors', seed: '0', cfg: '0', steps: '12', sampler: 'ER_SDE', scheduler: 'Simple', loras: 'art x0.7 (CLIP 0.2)' }, settings: { clip_type: 'krea2' } };

it('updates unlinked loader, sampler and LoRA widgets with callbacks and separate strengths', async () => {
    expect(await applyMetadata(viewer, item)).toContain('Applied 11 settings.');
    expect(loader.widgets.map(w => w.value)).toEqual(['folder/model.safetensors', 'qwen.safetensors', 'krea2', 'vae.safetensors']);
    expect(sampler.widgets.map(w => w.value)).toEqual([0, 0, 12, 'er_sde', 'simple', 'fixed']);
    expect(loras.widgets[0].value).toEqual([{ name: 'styles/art.safetensors', strength: 0.7, clipStrength: 0.2, active: true }]);
    expect(loras.widgets[0].callback).toHaveBeenCalled();
});

it('passes old values and widget objects to ComfyUI widget-change hooks', async () => {
    const seed = sampler.widgets.find(widget => widget.name === 'seed');
    sampler.onWidgetChanged = vi.fn((name, value, oldValue, changedWidget) => {
        expect(changedWidget.options).toBeDefined();
        expect(changedWidget.name).toBe(name);
        expect(changedWidget.value).toBe(value);
    });
    await applyMetadata(viewer, item);
    expect(sampler.onWidgetChanged).toHaveBeenCalledWith('seed', 0, 42, seed);
});

it('prefers exact paths and refuses ambiguous filenames and stems', () => {
    expect(matchModel('b/art.safetensors', ['a/art.safetensors', 'b/art.safetensors'])).toBe('b/art.safetensors');
    expect(matchModel('art', ['a/art.safetensors', 'b/art.safetensors'])).toBeUndefined();
    expect(matchModel('art', ['styles/art.safetensors'])).toBe('styles/art.safetensors');
});

it('does not partially apply when a requested LoRA is missing', async () => {
    api.fetchApi.mockResolvedValue({ ok: true, json: async () => [] });
    await expect(applyMetadata(viewer, item)).rejects.toThrow('LoRA unavailable');
    expect(loader.widgets[0].value).toBe('old');
});

it('keeps missing metadata and linked widgets unchanged and reports unsafe seeds', async () => {
    sampler.inputs = [{ name: 'steps', link: 2 }];
    const status = await applyMetadata(viewer, { fields: { seed: '18446744073709551615', steps: '12', cfg: 'N/A' } });
    expect(status).toContain('cannot represent'); expect(status).toContain('steps is linked');
    expect(sampler.widgets.map(w => w.value)).toEqual([42, 1, 6, 'euler', 'normal', 'randomize']);
    expect(loras.widgets[0].value).toEqual([{ name: 'old' }]);
});

it('requires an explicit target with multiple loaders', async () => {
    viewer.graph._nodes.push({ ...loader, id: 4 });
    await expect(applyMetadata(viewer, item)).rejects.toThrow('Choose a loader target');
    viewer.properties.metadata_loader = '1';
    await applyMetadata(viewer, item);
    expect(loader.widgets[0].value).toBe('folder/model.safetensors');
});

it('clears an explicitly empty structured stack and does not apply stale results', async () => {
    await applyMetadata(viewer, { settings: { lora_entries: [] } }, () => false);
    expect(loras.widgets[0].value).toEqual([{ name: 'old' }]);
    await applyMetadata(viewer, { settings: { lora_entries: [] } });
    expect(loras.widgets[0].value).toEqual([]);
});

it('requires a target when both a dealer and another LoRA loader exist', async () => {
    const dealer = { type: 'BasementLoraDealer', id: 5, widgets: [widget('loras', [])] };
    viewer.graph._nodes.push(dealer);
    await expect(applyMetadata(viewer, item)).rejects.toThrow('Choose a loras target');
    viewer.properties.metadata_loras = '5';
    await applyMetadata(viewer, item);
    expect(dealer.widgets[0].value[0].name).toBe('styles/art.safetensors');
    expect(loras.widgets[0].value).toEqual([{ name: 'old' }]);
});

it('supports direct viewer upload and ignores an older image read', async () => {
    viewer.widgets = [widget('image', '')]; viewer.onExecuted = vi.fn();
    const roots = [];
    viewer.addDOMWidget = (name, type, root) => { roots.push(root); return {}; };
    attachViewerImage(viewer); addMetadataControls(viewer);
    api.fetchApi.mockResolvedValueOnce({ ok: true, json: async () => ({ name: 'new.png', subfolder: 'uploads' }) });
    api.fetchApi.mockResolvedValueOnce({ ok: true, json: async () => ({ items: [item] }) });
    const input = roots[0].querySelector('input[type=file]');
    Object.defineProperty(input, 'files', { value: [new File(['data'], 'new.png', { type: 'image/png' })] });
    await input.onchange();
    // onchange is intentionally fire-and-forget; drain upload and read promises.
    await vi.waitFor(() => expect(viewer.onExecuted).toHaveBeenCalled());
    expect(viewer.widgets[0].value).toBe('uploads/new.png');
    let finish;
    api.fetchApi.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    const pending = viewer.widgets[0].callback();
    viewer.__metadataRevision++;
    finish({ ok: true, json: async () => ({ items: [{ name: 'stale' }] }) });
    await pending;
    expect(viewer.onExecuted).toHaveBeenCalledTimes(1);
});

it('rejects malformed LoRA metadata', () => {
    expect(() => metadataLoras('unknown stack')).toThrow('Cannot read LoRA');
});
