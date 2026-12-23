import { api } from '../../scripts/api.js';

const kind = node => node.comfyClass || node.constructor?.comfyClass || node.type;
const valid = value => value !== undefined && value !== null && (Array.isArray(value) || !['', 'N/A', 'Not used'].includes(String(value)));
const pathKey = value => String(value).replaceAll('\\', '/').toLowerCase();
const basename = value => pathKey(value).split('/').pop();
const stem = value => basename(value).replace(/\.(safetensors|ckpt|pt|bin|gguf)$/i, '');

export function matchModel(value, options) {
    const exact = options.filter(name => pathKey(name) === pathKey(value));
    if (exact.length === 1) return exact[0];
    const names = options.filter(name => basename(name) === basename(value));
    if (names.length === 1) return names[0];
    const stems = options.filter(name => stem(name) === stem(value));
    return stems.length === 1 ? stems[0] : undefined;
}

export function metadataLoras(value) {
    if (!valid(value)) return null;
    return String(value).split(';').filter(part => part.trim()).map(part => {
        const match = part.trim().match(/^(.+?)\s+x([-+\d.e]+)(?:\s+\(CLIP\s+([-+\d.e]+)\))?$/i);
        if (!match) throw new Error(`Cannot read LoRA: ${part.trim()}`);
        return { name: match[1], strength: Number(match[2]), clipStrength: Number(match[3] ?? match[2]), active: true };
    });
}

const targetTypes = {
    loader: ['BasementLoader'],
    sampler: ['BasementUISamplerControl'],
    loras: ['BasementLoraDealer', 'BasementLoraLoader', 'Lora Loader (LoraManager)'],
};

function targets(node, group) {
    const nodes = (node.graph?._nodes || []).filter(target => targetTypes[group].includes(kind(target)));
    const selected = node.properties?.[`metadata_${group}`] ?? 'auto';
    if (selected === 'none') return [];
    if (selected !== 'auto') return nodes.filter(target => String(target.id) === selected);
    if (nodes.length > 1) throw new Error(`Choose a ${group} target (${nodes.length} found).`);
    return nodes;
}

export async function applyMetadata(node, item, isCurrent = () => true) {
    const fields = { ...item?.fields, ...item?.settings };
    const changes = [], messages = [];
    const groups = Object.fromEntries(Object.keys(targetTypes).map(group => [group, targets(node, group)]));
    const plan = (target, name, raw, file = false) => {
        if (!valid(raw)) return;
        const widget = target.widgets?.find(widget => widget.name === name);
        if (!widget) return;
        if (target.inputs?.some(input => (input.widget?.name || input.name) === name && input.link != null)) {
            messages.push(`${target.title || kind(target)}: ${name} is linked`);
            return;
        }
        const options = typeof widget.options?.values === 'function' ? widget.options.values() : widget.options?.values;
        let value = raw;
        if (Array.isArray(options)) {
            value = file ? matchModel(raw, options) : options.find(option => pathKey(option) === pathKey(raw));
            if (value === undefined) { messages.push(`${name}: unavailable or ambiguous (${raw})`); return; }
        } else if (typeof widget.value === 'number') {
            value = Number(raw);
            if (!Number.isFinite(value) || (['seed', 'steps', 'start_at_step', 'end_at_step'].includes(name) && !Number.isSafeInteger(value))) {
                messages.push(`${name}: cannot represent ${raw} exactly`); return;
            }
        }
        changes.push({ target, widget, value });
    };
    for (const target of groups.loader) {
        plan(target, 'diffusion_model_name', fields.model, true);
        plan(target, 'clip_name', valid(fields.clip) ? fields.clip : fields.txt_encoder, true);
        plan(target, 'clip_type', fields.clip_type ?? (String(fields.base_model).toLowerCase() === 'krea2' ? 'krea2' : undefined));
        plan(target, 'vae_name', fields.vae, true);
    }
    for (const target of groups.sampler) {
        for (const name of ['seed', 'steps', 'cfg', 'scheduler', 'denoise', 'add_noise', 'start_at_step', 'end_at_step', 'return_with_leftover_noise']) {
            plan(target, name, fields[name]);
        }
        plan(target, 'sampler_name', fields.sampler);
        if (changes.some(change => change.target === target && change.widget.name === 'seed')) plan(target, 'control_after_generate', 'fixed');
    }
    const entries = item?.settings?.lora_entries ?? metadataLoras(fields.loras);
    if (groups.loras.length && entries !== null) {
        const response = await api.fetchApi('/basementui/metadata-loras');
        if (!response.ok) throw new Error('Could not read the installed LoRA list.');
        const library = await response.json();
        const resolved = entries.map(entry => {
            const name = matchModel(entry.name, library);
            if (!name) throw new Error(`LoRA unavailable or ambiguous: ${entry.name}. Settings were not applied.`);
            if (!Number.isFinite(entry.strength) || !Number.isFinite(entry.clipStrength)) throw new Error(`Invalid LoRA strength: ${entry.name}`);
            return { ...entry, name };
        });
        for (const target of groups.loras) plan(target, 'loras', resolved);
    }
    if (!isCurrent()) return '';
    node.graph?.beforeChange?.();
    try {
        for (const { target, widget, value } of changes) {
            const oldValue = widget.value;
            widget.value = value;
            widget.callback?.(value);
            target.onWidgetChanged?.(widget.name, value, oldValue, widget);
            target.setDirtyCanvas?.(true, true);
        }
    } finally { node.graph?.afterChange?.(); }
    node.graph?.change?.();
    if (!Object.values(groups).some(group => group.length)) messages.push('No target nodes found in this graph');
    return [`Applied ${changes.length} settings.`, ...messages].join('\n');
}

export function attachViewerImage(node) {
    const image = node.widgets?.find(widget => widget.name === 'image');
    if (!image || image.__metadataReader) return;
    image.__metadataReader = true;
    const callback = image.callback;
    image.callback = async function () {
        callback?.apply(this, arguments);
        const revision = node.__metadataRevision = (node.__metadataRevision || 0) + 1;
        try {
            const response = await api.fetchApi(`/basementui/image-metadata?image=${encodeURIComponent(image.value)}`);
            const data = await response.json();
            if (node.__metadataRevision !== revision) return;
            if (!response.ok) throw new Error(data.error || 'Could not read image.');
            node.onExecuted?.({ basementui_meta: data.items.map(item => JSON.stringify(item)) });
        } catch (error) { if (node.__metadataRevision === revision) node.__metadataStatus && (node.__metadataStatus.textContent = error.message); }
    };
}

export function addMetadataControls(node, item, autoApply = false) {
    node.properties ||= {};
    const root = document.createElement('div');
    root.style.cssText = 'display:flex;flex-direction:column;gap:8px;padding:8px;color:var(--input-text,#ddd);font:12px sans-serif';
    const status = document.createElement('div');
    status.setAttribute('role', 'status');
    status.style.cssText = 'white-space:pre-wrap;overflow:auto;max-height:100px';
    node.__metadataStatus = status;
    const upload = document.createElement('input');
    upload.type = 'file'; upload.accept = 'image/*'; upload.hidden = true;
    let revision = node.__metadataRevision = (node.__metadataRevision || 0) + 1;
    const current = () => node.graph && node.__metadataRevision === revision;
    const readFile = async file => {
        if (!file) return;
        revision = ++node.__metadataRevision;
        status.textContent = 'Reading image…';
        try {
            const body = new FormData(); body.append('image', file); body.append('type', 'input');
            const response = await api.fetchApi('/upload/image', { method: 'POST', body });
            const data = await response.json();
            if (!current()) return;
            if (!response.ok) throw new Error(data.error || 'Image upload failed.');
            const image = node.widgets?.find(widget => widget.name === 'image');
            image.value = `${data.subfolder ? `${data.subfolder}/` : ''}${data.name}`;
            await image.callback?.(image.value);
        } catch (error) { if (current()) status.textContent = error.message; }
    };
    upload.onchange = () => readFile(upload.files[0]);
    const pick = document.createElement('button');
    pick.type = 'button'; pick.textContent = 'Drop image here or choose image…';
    pick.onclick = () => { upload.value = ''; upload.click(); };
    root.ondragover = event => { event.preventDefault(); event.stopPropagation(); };
    root.ondrop = event => { event.preventDefault(); event.stopPropagation(); readFile(event.dataTransfer.files[0]); };
    root.append(pick, upload);
    for (const [group, label] of [['loader', 'Basement Loader'], ['sampler', 'Sampler Control'], ['loras', 'LoRA stack']]) {
        const row = document.createElement('label'); row.textContent = `${label} `;
        const select = document.createElement('select');
        const nodes = (node.graph?._nodes || []).filter(target => targetTypes[group].includes(kind(target)));
        for (const [value, text] of [['auto', 'Auto (single target)'], ['none', 'Leave unchanged'], ...nodes.map(target => [String(target.id), `${target.title || kind(target)} #${target.id}`])]) {
            const option = document.createElement('option'); option.value = value; option.textContent = text; select.append(option);
        }
        select.value = node.properties[`metadata_${group}`] ?? 'auto';
        select.onchange = () => { node.properties[`metadata_${group}`] = select.value; };
        row.append(select); root.append(row);
    }
    const auto = document.createElement('input'); auto.type = 'checkbox'; auto.checked = node.properties.metadata_auto !== false;
    auto.onchange = () => { node.properties.metadata_auto = auto.checked; };
    const label = document.createElement('label'); label.append(auto, ' Apply automatically when an image is read'); root.append(label);
    const apply = document.createElement('button'); apply.type = 'button'; apply.textContent = 'Apply image settings'; apply.disabled = !item;
    const run = async () => {
        revision = ++node.__metadataRevision;
        status.textContent = 'Applying…';
        try { const result = await applyMetadata(node, item, current); if (current()) status.textContent = result; }
        catch (error) { if (current()) status.textContent = error.message; }
    };
    apply.onclick = run; root.append(apply, status);
    for (const event of ['pointerdown', 'keydown']) root.addEventListener(event, event => event.stopPropagation());
    const widget = node.addDOMWidget('metadata_controls', 'metadata_controls', root, { serialize: false, getMinHeight: () => 250 });
    widget.serialize = false;
    if (autoApply && auto.checked && item) run();
}
