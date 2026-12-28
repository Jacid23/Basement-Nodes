import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { preserveNodeSize } from './node_size.js';
import { attachH3Preview } from './h3_preview.js';

/*
 * UNET Thumbnails
 * ---------------
 * Adds a "pick a model from thumbnails" grid to any node that has a `unet_name`
 * widget (UNETLoaderMultiGPU, UNETLoader, UnetLoaderGGUF, Unet Loader
 * (LoraManager), ...). It only sets the widget value, so the loader keeps its
 * own `device` widget for GPU control.
 *
 * Thumbnails come from this pack's own route (downscaled + disk-cached):
 *   /unet_thumbnails/thumb?name=<model>&size=256
 */

// "unet_name" covers third-party loaders (ComfyUI-MultiGPU, core UNETLoader,
// UnetLoaderGGUF, LoraManager's Unet Loader, ...) that still use the legacy
// name. "diffusion_model_name" is this pack's own nodes.
const TARGET_WIDGETS = ["unet_name", "diffusion_model_name"];
const GRID_SIZE = 256; // px, longest side, for grid cells
const PREVIEW_SIZE = 384; // px, for the on-node preview
const QUANT_COLORS = { BF16: '#b794f6', FP16: '#3975ff', FP32: '#e2e8f0', FP64: '#e2e8f0',
    FP8: '#ff5a5f', INT8: '#4ade80', NVFP4: '#fb923c', NF4: '#f472b6', INT4: '#facc15' };
const quantRequests = new Map();

function modelQuantization(name) {
    if (!quantRequests.has(name)) {
        const request = api.fetchApi(`/unet_thumbnails/quant?name=${encodeURIComponent(name)}`)
            .then(response => response.ok ? response.json() : { quantization: 'Unknown' })
            .then(result => result.quantization || 'Unknown')
            .catch(() => 'Unknown');
        quantRequests.set(name, request);
    }
    return quantRequests.get(name);
}

// One random token per page load. Appended to every thumbnail URL so a
// fresh app start always requests URLs no cache layer has ever seen --
// Chromium's in-memory per-session image cache can keep reusing an old
// bitmap for an unchanged URL for the rest of the session even with
// Cache-Control: no-cache (that header only governs disk-cache
// revalidation, not same-session memory reuse). A changing URL sidesteps
// that entirely: there's nothing to have cached yet.
const SESSION_BOOT = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

function thumbURL(name, size) {
    return api.apiURL(
        `/unet_thumbnails/thumb?name=${encodeURIComponent(name)}&size=${size || GRID_SIZE}&_b=${SESSION_BOOT}`
    );
}

function baseName(p) {
    return String(p).split(/[\\/]/).pop().replace(/\.[^.]+$/, "");
}
function folderOf(p) {
    const parts = String(p).split(/[\\/]/);
    return parts.length > 1 ? parts.slice(0, -1).join("/") : "";
}

let _stylesInjected = false;
function ensureStyles() {
    if (_stylesInjected) return;
    _stylesInjected = true;
    const css = `
    .unetThumb-preview { display:flex; flex-direction:column; align-items:stretch; gap:4px;
        box-sizing:border-box; width:100%; height:100%; min-height:150px;
        contain:layout size; padding:2px; cursor:pointer; }
    .unetThumb-preview .imgwrap { position:relative; width:100%; flex:1 1 auto; min-height:0;
        border-radius:6px; overflow:hidden; background:#111; border:3px solid var(--unet-quant-color,#808895); }
    .unetThumb-preview .imgwrap img, .unetThumb-preview .imgwrap .ph { position:absolute; inset:0;
        width:100%; height:100%; object-fit:contain !important; }
    .unetThumb-preview .ph { display:flex; align-items:center; justify-content:center; color:#888;
        font-size:11px; background:#1c1c1c; }
    .unetThumb-preview .cap { font-size:10px; color:#bbb; text-align:center; white-space:nowrap;
        overflow:hidden; text-overflow:ellipsis; }
    .unetThumb-preview .btn { font-size:10px; color:#ddd; text-align:center; background:#2a2a2a;
        border:1px solid #555; border-radius:5px; padding:2px 4px; }
    .unetThumb-preview:hover .btn { background:#3a3a3a; }
    .unetThumb-preview.direct-pick:hover .imgwrap { box-shadow:0 0 0 2px #ffffff59; }
    .unetThumb-preview .h3-readout { display:flex; align-items:center; justify-content:space-between;
        flex-wrap:wrap; gap:2px 8px; padding:5px 8px; border-radius:5px;
        background:#15242b; color:#d2e0e7; font:500 11px/1.3 system-ui,sans-serif;
        font-variant-numeric:tabular-nums; }
    .unetThumb-preview .h3-readout strong { font-size:12px; color:#92e5dc; }
    .unetThumb-preview:focus-visible { outline:2px solid #6aa9ff; outline-offset:2px; }

    .unetThumb-overlay { position:fixed; inset:0; z-index:10000; background:rgba(0,0,0,0.72);
        display:flex; align-items:center; justify-content:center; }
    .unetThumb-modal { width:96vw; height:auto; max-height:92vh; background:#1e1e1e;
        border:1px solid #555; border-radius:10px; display:flex; flex-direction:column;
        box-shadow:0 12px 40px rgba(0,0,0,0.6); overflow:hidden; }
    .unetThumb-head { display:flex; gap:8px; align-items:center; padding:10px 12px;
        border-bottom:1px solid #444; }
    .unetThumb-head .title { font-weight:600; color:#eee; font-size:13px; white-space:nowrap; }
    .unetThumb-head input { flex:1 1 auto; min-width:0; background:#111; color:#eee; border:1px solid #555;
        border-radius:6px; padding:6px 10px; font-size:13px; }
    .unetThumb-head .close { cursor:pointer; color:#ccc; border:1px solid #555; border-radius:6px;
        padding:6px 12px; background:#2a2a2a; font-size:13px; }
    .unetThumb-head .close:hover { background:#3a3a3a; }
    .unetThumb-head select { background:#292929; color:#eee; border:1px solid #555; border-radius:6px; padding:6px; }
    .unetThumb-legend { display:flex; flex-wrap:wrap; gap:6px 14px; padding:8px 12px; color:#ddd; font-size:11px; }
    .unetThumb-legend span { border-left:3px solid; padding-left:5px; }
    .unetThumb-grid { flex:1 1 auto; overflow:auto; padding:12px;
        display:grid; grid-template-columns:repeat(auto-fill,150px); grid-auto-rows:184px; gap:12px;
        justify-content:center; align-content:start; }
    .unetThumb-cell { border:3px solid var(--unet-quant-color,#808895); border-radius:8px; overflow:hidden; cursor:pointer;
        background:#161616; display:flex; flex-direction:column; }
    .unetThumb-cell:hover { box-shadow:0 0 0 2px #ffffff59; }
    .unetThumb-cell.sel { box-shadow:0 0 0 2px #fff; }
    .unetThumb-cell .imgwrap { position:relative; width:100%; height:150px; flex:0 0 auto; background:#0d0d0d; }
    .unetThumb-cell .imgwrap img, .unetThumb-cell .imgwrap .ph { position:absolute; inset:0;
        width:100%; height:100%; object-fit:contain !important; display:block; }
    .unetThumb-cell .imgwrap .ph { display:flex; align-items:center; justify-content:center;
        color:#777; font-size:11px; }
    .unetThumb-cell .name { font-size:11px; color:#e6e6e6; padding:6px; line-height:1.25;
        word-break:break-word; }
    .unetThumb-cell .folder { color:#8ab4ff; font-size:10px; }
    .unetThumb-empty { color:#999; padding:24px; text-align:center; grid-column:1/-1; }
    `;
    const el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
}

function makeThumb(name, size) {
    const wrap = document.createElement("div");
    wrap.className = "imgwrap";
    const img = document.createElement("img");
    img.loading = "lazy";
    img.decoding = "async";
    img.src = thumbURL(name, size);
    const colorRing = () => {
        modelQuantization(name).then(label => {
            const target = wrap.closest('.unetThumb-cell') || wrap;
            target.style.setProperty('--unet-quant-color', QUANT_COLORS[label] || (label.includes(' / ') ? '#c084fc' : '#808895'));
            target.title = `${name}\nStored quantization: ${label}`;
            target.dataset.quantization = label;
        });
    };
    img.addEventListener('load', colorRing, { once: true });
    img.onerror = () => {
        colorRing();
        const ph = document.createElement("div");
        ph.className = "ph";
        ph.textContent = "no preview";
        img.replaceWith(ph);
    };
    wrap.appendChild(img);
    return wrap;
}

function openBrowser(node, widget) {
    ensureStyles();
    const values = (widget.options && widget.options.values) || [];

    const overlay = document.createElement("div");
    overlay.className = "unetThumb-overlay";
    const modal = document.createElement("div");
    modal.className = "unetThumb-modal";
    overlay.appendChild(modal);

    const head = document.createElement("div");
    head.className = "unetThumb-head";
    const title = document.createElement("span");
    title.className = "title";
    title.textContent = "Pick UNET model";
    const search = document.createElement("input");
    search.placeholder = "Filter models…";
    search.setAttribute('aria-label', 'Filter models');
    const sort = document.createElement('select');
    sort.setAttribute('aria-label', 'Sort models');
    for (const [value, label] of [['name', 'Name A–Z'], ['reverse', 'Name Z–A'], ['folder', 'Folder'], ['quant', 'Quantization']]) {
        const option = document.createElement('option');
        option.value = value;
        option.textContent = label;
        sort.append(option);
    }
    sort.value = node.properties?.basementModelSort || 'name';
    const close = document.createElement("span");
    close.className = "close";
    close.textContent = "Close";
    head.append(title, search, sort, close);
    modal.appendChild(head);
    const legend = document.createElement('div');
    legend.className = 'unetThumb-legend';
    for (const [label, color] of Object.entries({ ...QUANT_COLORS, Mixed: '#c084fc', Unknown: '#808895' })) {
        if (label === 'FP64') continue;
        const item = document.createElement('span');
        item.textContent = label;
        item.style.borderColor = color;
        legend.append(item);
    }
    modal.append(legend);

    const grid = document.createElement("div");
    grid.className = "unetThumb-grid";
    modal.appendChild(grid);

    let renderGeneration = 0;
    const destroy = () => {
        ++renderGeneration;
        document.removeEventListener("keydown", onKey);
        overlay.remove();
    };
    const onKey = (e) => {
        if (e.key === "Escape") destroy();
    };
    document.addEventListener("keydown", onKey);
    close.onclick = destroy;
    overlay.addEventListener("mousedown", (e) => {
        if (e.target === overlay) destroy();
    });

    const pick = (val) => {
        widget.value = val;
        try {
            widget.callback && widget.callback(val);
        } catch (e) {}
        node.setDirtyCanvas(true, true);
        destroy();
    };

    const render = async (filter) => {
        const generation = ++renderGeneration;
        grid.textContent = "";
        const f = (filter || "").toLowerCase().trim();
        const shown = values.filter((v) => !f || String(v).toLowerCase().includes(f));
        const compare = (a, b) => String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: 'base' });
        const mode = sort.value;
        const labels = new Map();
        if (mode === 'quant') {
            grid.textContent = 'Reading model quantization…';
            let index = 0;
            await Promise.all(Array.from({ length: Math.min(4, shown.length) }, async () => {
                while (index < shown.length && generation === renderGeneration) {
                    const name = shown[index++];
                    const label = await modelQuantization(name);
                    labels.set(name, label === 'Unknown' ? '\uffff' : label);
                }
            }));
            if (generation !== renderGeneration || !overlay.isConnected) return;
            grid.textContent = '';
        }
        shown.sort((a, b) => {
            if (mode === 'quant') return compare(labels.get(a), labels.get(b)) || compare(baseName(a), baseName(b));
            if (mode === 'folder') return compare(folderOf(a), folderOf(b)) || compare(baseName(a), baseName(b));
            return (mode === 'reverse' ? -1 : 1) * (compare(baseName(a), baseName(b)) || compare(a, b));
        });
        if (!shown.length) {
            const e = document.createElement("div");
            e.className = "unetThumb-empty";
            e.textContent = "No models match.";
            grid.appendChild(e);
            return;
        }
        for (const val of shown) {
            const cell = document.createElement("div");
            cell.className = "unetThumb-cell" + (val === widget.value ? " sel" : "");
            cell.appendChild(makeThumb(val, GRID_SIZE));
            const name = document.createElement("div");
            name.className = "name";
            const fold = folderOf(val);
            if (fold) {
                const fe = document.createElement("div");
                fe.className = "folder";
                fe.textContent = fold + "/";
                name.appendChild(fe);
            }
            name.appendChild(document.createTextNode(baseName(val)));
            cell.append(name);
            cell.onclick = () => pick(val);
            grid.appendChild(cell);
        }
    };

    search.oninput = () => render(search.value);
    sort.onchange = () => {
        node.properties ||= {};
        node.properties.basementModelSort = sort.value;
        node.graph?.change();
        render(search.value);
    };
    document.body.appendChild(overlay);
    render("");
    setTimeout(() => search.focus(), 30);
}

function configureCombinedLoader(node) {
    const preset = node.widgets.find(widget => widget.name === 'preset');
    if (!preset) return;
    const initial = preset.value;
    const configure = node.onConfigure;
    node.onConfigure = function (info) {
        // Old graphs serialized an empty thumbnail in the new preset's position.
        const legacy = Array.isArray(info.widgets_values) && info.widgets_values.length <= 9;
        if (legacy && !preset.value) preset.value = initial;
        if (legacy && info.size) {
            const height = Math.max(info.size[1], this.computeSize()[1]);
            info = { ...info, size: [info.size[0], height] };
        }
        return configure.call(this, info);
    };
}

export function attachPicker(node, widget) {
    preserveNodeSize(node);
    const type = node.comfyClass || node.constructor?.comfyClass || node.type;
    if (type === 'BasementLoader') configureCombinedLoader(node);
    ensureStyles();

    const root = document.createElement("div");
    root.className = "unetThumb-preview";
    root.title = "Click to pick a UNET model from thumbnails";
    root.tabIndex = 0;
    root.setAttribute('role', 'button');
    root.setAttribute('aria-label', 'Pick diffusion model from thumbnails');

    let displayedModel = widget.value;
    let imgSlot = makeThumb(displayedModel, PREVIEW_SIZE);
    const cap = document.createElement("div");
    cap.className = "cap";
    root.append(imgSlot, cap);
    if (type === 'BasementLoader' || type === 'BasementH3Loader') {
        root.classList.add('direct-pick');
    } else {
        const btn = document.createElement("div");
        btn.className = "btn";
        btn.textContent = "🖼 Pick from thumbnails";
        root.append(btn);
    }

    const refresh = () => {
        if (displayedModel === widget.value) return;
        displayedModel = widget.value;
        const fresh = makeThumb(widget.value, PREVIEW_SIZE);
        imgSlot.replaceWith(fresh);
        imgSlot = fresh;
        cap.textContent = widget.value ? baseName(widget.value) : "(none)";
    };

    root.onclick = () => openBrowser(node, widget);
    root.addEventListener('keydown', event => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        event.stopPropagation();
        openBrowser(node, widget);
    });
    root.addEventListener('pointerdown', event => event.stopPropagation());

    const h3 = type === 'BasementH3Loader';
    const readout = h3 ? attachH3Preview(node, root) : null;
    const preview = node.addDOMWidget("unet_thumb", "div", root, {
        serialize: false,
        hideInPanel: true,
        getMinHeight: () => h3 ? 180 : 150,
    });

    const origCb = widget.callback;
    const configure = node.onConfigure;
    // Comfy restores saved widget values without calling their callbacks.
    function configurePreview(...args) {
        const result = configure.apply(this, args);
        refresh();
        readout?.update();
        return result;
    }
    if (h3 || type === 'BasementLoader') node.onConfigure = configurePreview;
    widget.callback = function (...args) {
        const r = origCb ? origCb.apply(this, args) : undefined;
        refresh();
        return r;
    };
    preview.onRemove = () => {
        readout?.detach();
        if (node.onConfigure === configurePreview) node.onConfigure = configure;
        widget.callback = origCb;
        root.remove();
    };

    cap.textContent = widget.value ? baseName(widget.value) : "(none)";
}

app.registerExtension({
    name: "UnetThumbnails",
    nodeCreated(node) {
        if (node.__unetThumbAttached) return;
        const w = node.widgets?.find((w) => TARGET_WIDGETS.includes(w.name));
        if (!w) return;
        attachPicker(node, w);
        node.__unetThumbAttached = true;
    },
});
