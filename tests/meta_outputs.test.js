import { expect, it, vi } from 'vitest';
import { fillMetadataInputs } from '../web/meta_outputs.js';

function setup(name, type, value = 'old', options) {
    const widget = { name: 'value', value, options, callback: vi.fn() };
    const target = { inputs: [{ name: 'value', widget: { name: 'value' } }], widgets: [widget], onWidgetChanged: vi.fn() };
    const node = { outputs: [{ name, type, links: [1] }], graph: { links: { 1: { target_id: 2, target_slot: 0 } }, getNodeById: () => target } };
    return { node, widget, target };
}

it('fills a connected prompt widget immediately and notifies its owner', () => {
    const { node, widget, target } = setup('prompt', 'STRING');
    fillMetadataInputs(node, { fields: { prompt: 'a cat' } });
    expect(widget.value).toBe('a cat');
    expect(widget.callback).toHaveBeenCalledWith('a cat');
    expect(target.onWidgetChanged).toHaveBeenCalledWith('value', 'a cat', 'old', widget);
});

it('supplies the widget to ComfyUI error tracking during workflow connection restoration', () => {
    const { node, widget, target } = setup('seed', 'INT', 123, { min: 0, max: 1000 });
    target.onWidgetChanged = vi.fn((name, value, oldValue, changedWidget) => {
        const limits = { min: changedWidget.options.min, max: changedWidget.options.max };
        expect(limits).toEqual({ min: 0, max: 1000 });
        expect(changedWidget.value).toBe(value);
        expect(oldValue).toBe(123);
    });
    expect(() => fillMetadataInputs(node, { fields: { seed: '42' } })).not.toThrow();
    expect(target.onWidgetChanged).toHaveBeenCalledWith('value', 42, 123, widget);
});

it('converts numeric strings and preserves zero', () => {
    const { node, widget } = setup('seed', 'INT');
    fillMetadataInputs(node, { fields: { seed: '0' } });
    expect(widget.value).toBe(0);
});

it('does not invent missing numbers or round large seeds in browser widgets', () => {
    const { node, widget } = setup('seed', 'INT', 123);
    for (const seed of ['N/A', '', 'Infinity', '1.5', '18446744073709551615']) fillMetadataInputs(node, { fields: { seed } });
    expect(widget.value).toBe(123);
    expect(widget.callback).not.toHaveBeenCalled();
});

it('keeps unsupported combo values out of the connected widget', () => {
    const { node, widget } = setup('sampler', 'STRING', 'euler', { values: ['euler', 'heun'] });
    fillMetadataInputs(node, { fields: { sampler: 'missing_sampler' } });
    expect(widget.value).toBe('euler');
    fillMetadataInputs(node, { fields: { sampler: 'heun' } });
    expect(widget.value).toBe('heun');
});

it('uses empty text for an unused negative prompt and avoids duplicate callbacks', () => {
    const { node, widget } = setup('negative', 'STRING');
    fillMetadataInputs(node, { fields: { negative: 'Not used' } });
    fillMetadataInputs(node, { fields: { negative: 'Not used' } });
    expect(widget.value).toBe('');
    expect(widget.callback).toHaveBeenCalledTimes(1);
});
