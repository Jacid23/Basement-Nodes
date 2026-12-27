import { api } from "../../scripts/api.js";

export function normalizeEntries(value) {
  if (typeof value === "string") value = JSON.parse(value || "[]");
  if (!Array.isArray(value)) return [];
  return value.map(entry => ({
    ...entry,
    active: entry.active !== false,
    strength: Number(entry.strength ?? 1),
    clipStrength: Number(entry.clipStrength ?? entry.strength ?? 1),
  }));
}

export function parseLoraText(text) {
  const entries = [];
  for (const match of text.matchAll(/<lora:([^:>]+):([^:>]+)(?::([^>]+))?>/gi)) {
    const strength = Number(match[2]);
    const clipStrength = Number(match[3] ?? match[2]);
    if (!Number.isFinite(strength) || !Number.isFinite(clipStrength)) {
      throw new Error(`Invalid strength for ${match[1]}`);
    }
    entries.push({ name: match[1], strength, clipStrength, active: true });
  }
  if (!entries.length && text.trim()) throw new Error('Paste LoRAs as <lora:name:strength>.');
  return entries;
}

export function mergeEntries(current, incoming) {
  const entries = normalizeEntries(current);
  for (const entry of incoming) {
    const index = entries.findIndex(item => item.name === entry.name);
    if (index < 0) entries.push({ ...entry });
    else entries[index] = { ...entries[index], ...entry };
  }
  return entries;
}

export async function fetchLibrary(search, { offset = 0, folder = '' } = {}) {
  const response = await api.fetchApi(`/lm/loras/relative-paths?search=${encodeURIComponent(search)}&limit=60&offset=${offset}${folder ? `&folder=${encodeURIComponent(folder)}` : ''}`);
  const data = await response.json();
  if (!response.ok || !data.success) throw new Error('LoRA library unavailable. Check LoRA Manager.');
  return data.relative_paths;
}

export async function fetchFolders() {
  const response = await api.fetchApi('/lm/loras/folders');
  if (!response.ok) throw new Error('LoRA folders unavailable.');
  return (await response.json()).folders || [];
}

export async function fetchPreview(name) {
  const encoded = encodeURIComponent(name);
  try {
    const probe = await api.fetchApi('/basement/lora-thumbnail?name=' + encoded);
    if (probe.ok && (await probe.json()).available === true) {
      return api.apiURL('/unet_thumbnails/thumb?kind=loras&size=384&name=' + encoded);
    }
  } catch {
    // The server may still be running an older version of Basement Nodes.
  }
  const response = await api.fetchApi(`/lm/loras/preview-url?name=${encodeURIComponent(name)}`);
  if (!response.ok) return null;
  const data = await response.json();
  if (!data.success || !data.preview_url) return null;
  const url = new URL(data.preview_url, window.location.href);
  return url.origin === window.location.origin ? url.href : null;
}
