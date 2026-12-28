import { afterEach, expect, it, vi } from 'vitest';
import { extension } from './comfy_app_stub.js';
import { api } from './comfy_api_stub.js';
import '../web/basementui_save.js';

const response = data => ({ ok: !data.error, json: async () => data });
const button = label => [...document.querySelectorAll('button')].find(el => el.textContent === label);
const local = { headers: { 'X-Basement-Scene': '1' } };

async function mountSaver() {
  class Saver {
    widgets = [];
    setDirtyCanvas = vi.fn();
    addDOMWidget(name, type, element, options) {
      document.body.append(element);
      const widget = { name, type, element, callback: vi.fn() };
      Object.defineProperty(widget, 'value', { get: options.getValue, set: options.setValue });
      this.widgets.push(widget);
      return widget;
    }
  }
  await extension.current.beforeRegisterNodeDef(Saver, { name: 'BasementUISave' });
  const node = new Saver();
  const factory = extension.current.getCustomWidgets().BASEMENT_FOLDER;
  const { widget: folder } = factory(node, 'save_folder', ['BASEMENT_FOLDER', { default: 'BasementUI' }]);
  const original = folder.callback;
  const category = { name: 'category', value: 'Uncategorized', options: { values: ['Uncategorized'] } };
  node.widgets.push(category);
  node.onNodeCreated();
  return { node, folder, category, original };
}

afterEach(() => {
  document.body.replaceChildren();
  api.fetchApi.mockReset();
});

it('falls back to approved output roots, then picks a subfolder through the save widget', async () => {
  const root = 'D:\\Render outputs';
  const child = root + '\\Art & design';
  api.fetchApi
    .mockResolvedValueOnce(response({ categories: [] }))
    .mockResolvedValueOnce(response({ error: 'Folder unavailable' }))
    .mockResolvedValueOnce(response({ path: '', parent: null, folders: [root] }))
    .mockResolvedValueOnce(response({ path: root, parent: '', folders: ['Art & design'] }))
    .mockResolvedValueOnce(response({ path: child, parent: root, folders: [] }))
    .mockResolvedValueOnce(response({ categories: ['Portraits'] }));
  const { folder, category, original } = await mountSaver();
  folder.element.querySelector('button[aria-label="Choose save folder"]').click();
  const row = name => [...document.querySelectorAll('div')].find(el => el.textContent === '📁 ' + name && el.onclick);
  await vi.waitFor(() => expect(row(root)).toBeDefined());
  expect(button('Up').disabled).toBe(true);
  expect(button('Use this folder').disabled).toBe(true);
  expect(button('New folder here…').disabled).toBe(true);
  row(root).click();
  await vi.waitFor(() => expect(row('Art & design')).toBeDefined());
  row('Art & design').click();
  await vi.waitFor(() => expect(document.body.textContent).toContain('No subfolders.'));
  expect(folder.value).toBe('BasementUI');
  button('Use this folder').click();
  expect(folder.value).toBe(child);
  expect(original).toHaveBeenCalledOnce();
  expect(original).toHaveBeenCalledWith(child);
  await vi.waitFor(() => expect(category.options.values).toEqual(['Uncategorized', 'Portraits']));
  expect(api.fetchApi.mock.calls).toEqual([
    ['/basementui/categories?root=BasementUI', local],
    ['/basementui/browse?path=BasementUI', local],
    ['/basementui/browse?path=', local],
    ['/basementui/browse?path=' + encodeURIComponent(root), local],
    ['/basementui/browse?path=' + encodeURIComponent(child), local],
    ['/basementui/categories?root=' + encodeURIComponent(child), local],
  ]);
});

it('cannot commit the previous folder while a typed destination is pending or refused', async () => {
  const current = '/output/BasementUI';
  api.fetchApi
    .mockResolvedValueOnce(response({ categories: [] }))
    .mockResolvedValueOnce(response({ path: current, parent: '/output', folders: [] }))
    .mockResolvedValueOnce(response({ error: 'Choose an approved folder.' }));
  const { folder, original } = await mountSaver();
  folder.element.querySelector('button').click();
  const path = [...document.querySelectorAll('input')].find(input => !folder.element.contains(input));
  await vi.waitFor(() => expect(path.value).toBe(current));
  expect(button('Use this folder').disabled).toBe(false);
  path.value = '/unavailable';
  path.dispatchEvent(new Event('input'));
  expect(button('Use this folder').disabled).toBe(true);
  button('Go').click();
  expect(button('New folder here…').disabled).toBe(true);
  await vi.waitFor(() => expect(document.body.textContent).toContain('Choose an approved folder.'));
  expect(path.value).toBe(current);
  expect(button('Use this folder').disabled).toBe(true);
  expect(button('New folder here…').disabled).toBe(true);
  button('Cancel').click();
  expect(folder.value).toBe('BasementUI');
  expect(original).not.toHaveBeenCalled();
});

it('retains an unlisted saved category during refresh and ignores a late reply for the previous folder', async () => {
  let resolveOld;
  const old = new Promise(resolve => { resolveOld = resolve; });
  api.fetchApi.mockReturnValueOnce(old).mockResolvedValueOnce(response({ categories: ['Print', 'Uncategorized', 'Art'] }));
  const { node, folder, category } = await mountSaver();
  folder.value = '/output/approved';
  category.value = 'Art/Portraits';
  node.onConfigure();
  expect(category.options.values).toEqual(['Uncategorized', 'Art/Portraits']);
  const choices = ['Uncategorized', 'Art', 'Art/Portraits', 'Print'];
  await vi.waitFor(() => expect(category.options.values).toEqual(choices));
  resolveOld(response({ categories: ['Old folder'] }));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(category.options.values).toEqual(choices);
  expect(category.value).toBe('Art/Portraits');
});
