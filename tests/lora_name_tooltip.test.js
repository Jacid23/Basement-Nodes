import { beforeEach, expect, it, vi } from 'vitest';
import { loraNameTooltip } from '../web/lora_name_tooltip.js';

beforeEach(() => { document.body.replaceChildren(); });

it('shows the full name and path outside a clipped, scaled rack and keeps it inside the viewport', () => {
  const root = document.createElement('div');
  root.style.cssText = 'overflow:hidden;transform:scale(.3)';
  root.innerHTML = '<div class="basement-lora-card" data-name="Folder/Long model name.safetensors"><img></div>';
  document.body.append(root);
  const controller = loraNameTooltip(root);
  const card = root.firstElementChild;
  card.getBoundingClientRect = () => ({ left: 1000, top: 5, bottom: 45 });
  const tooltip = document.querySelector('[role=tooltip]');
  tooltip.getBoundingClientRect = () => ({ width: 300, height: 80 });
  root.querySelector('img').dispatchEvent(new Event('pointerover', { bubbles: true }));
  expect(tooltip.parentElement).toBe(document.body);
  expect(tooltip.hidden).toBe(false);
  expect(tooltip.querySelector('strong').textContent).toBe('Long model name.safetensors');
  expect(tooltip.querySelector('span').textContent).toBe('Folder');
  expect(Number.parseFloat(tooltip.style.left)).toBeLessThanOrEqual(window.innerWidth - 308);
  expect(tooltip.style.top).toBe('55px');
  expect(card.getAttribute('aria-describedby')).toBe(tooltip.id);
  window.dispatchEvent(new Event('scroll'));
  expect(tooltip.hidden).toBe(true);
  expect(card.hasAttribute('aria-describedby')).toBe(false);
  controller.remove();
});

it('supports keyboard focus, Escape, picker entries, and cleanup', () => {
  const root = document.createElement('div');
  root.innerHTML = '<button data-lora-name="test.safetensors">test</button>';
  document.body.append(root);
  const controller = loraNameTooltip(root);
  const button = root.firstElementChild;
  const tooltip = document.querySelector('[role=tooltip]');
  tooltip.showPopover = vi.fn();
  tooltip.hidePopover = vi.fn();
  button.focus();
  expect(tooltip.hidden).toBe(false);
  expect(tooltip.showPopover).toHaveBeenCalledOnce();
  expect(tooltip.querySelector('span').hidden).toBe(true);
  button.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  expect(tooltip.hidden).toBe(true);
  controller.remove();
  button.dispatchEvent(new Event('pointerover', { bubbles: true }));
  expect(document.querySelector('[role=tooltip]')).toBeNull();
});
