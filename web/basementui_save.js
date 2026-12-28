import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { ComfyWidgets } from "../../scripts/widgets.js";
import { fillMetadataInputs } from "./meta_outputs.js";
import { addMetadataControls, attachViewerImage } from './metadata_controls.js';

/*
 * Basement Image Saver + BasementUI Metadata Viewer (front end)
 * - folder fields (BASEMENT_FOLDER) with an inline folder-explorer icon (/basementui/browse)
 * - the category list re-read from save_folder (/basementui/categories)
 * - the viewer's read-only fields, filled when the node runs
 */

const SAVE_NODE = "BasementUISave";
const VIEWER_NODE = "BasementUIMetaViewer";
const FOLDER_TYPE = "BASEMENT_FOLDER";
const FOLDER_ICON = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.93a2 2 0 0 1-1.66-.9l-.82-1.2A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13c0 1.1.9 2 2 2Z"/><circle cx="16" cy="14" r="2.5"/><path d="m18 16 2 2"/></svg>';

// ---------------------------------------------------------------- explorer

async function listFolders(path) {
    const response = await api.fetchApi(`/basementui/browse?path=${encodeURIComponent(path || "")}`, {
        headers: { "X-Basement-Scene": "1" },
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    return data;
}

function joinPath(base, name) {
    if (!base) return name;
    const separator = base.includes("\\") ? "\\" : "/";
    return base.endsWith(separator) ? base + name : base + separator + name;
}

function openFolderExplorer(startPath, onPick) {
    const overlay = document.createElement("div");
    overlay.style.cssText = "position:fixed;inset:0;z-index:10000;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;";
    const panel = document.createElement("div");
    panel.style.cssText = "width:min(560px,92vw);height:min(560px,82vh);display:flex;flex-direction:column;gap:8px;padding:14px;border:1px solid #555;border-radius:10px;background:#1e1e1e;color:#ddd;font:13px sans-serif;box-shadow:0 12px 40px rgba(0,0,0,.6);";
    const title = document.createElement("div");
    title.style.cssText = "font-weight:600;font-size:14px;";
    title.textContent = "Choose a folder";
    const pathRow = document.createElement("div");
    pathRow.style.cssText = "display:flex;gap:6px;";
    const pathInput = document.createElement("input");
    pathInput.setAttribute("aria-label", "Output folder path");
    pathInput.style.cssText = "flex:1;padding:6px 8px;border:1px solid #555;border-radius:6px;background:#111;color:#eee;font-family:monospace;";
    const goButton = button("Go");
    pathRow.append(pathInput, goButton);
    const list = document.createElement("div");
    list.style.cssText = "flex:1;overflow:auto;border:1px solid #444;border-radius:6px;background:#141414;";
    const status = document.createElement("div");
    status.setAttribute("role", "status");
    status.style.cssText = "min-height:16px;color:#e88;font-size:12px;";
    const actions = document.createElement("div");
    actions.style.cssText = "display:flex;gap:8px;justify-content:flex-end;";
    const rootsButton = button("Output folders");
    const upButton = button("Up");
    const newButton = button("New folder here…");
    const cancelButton = button("Cancel");
    const pickButton = button("Use this folder", true);
    actions.append(rootsButton, upButton, newButton, cancelButton, pickButton);
    panel.append(title, pathRow, list, status, actions);
    overlay.append(panel);
    document.body.append(overlay);

    let current = { path: "", parent: null, folders: [] };
    let navigation = 0;
    const close = () => overlay.remove();

    async function show(path, initial = false) {
        const request = ++navigation;
        pickButton.disabled = newButton.disabled = true;
        status.textContent = "";
        try {
            const result = await listFolders(path);
            if (request !== navigation) return;
            current = result;
        } catch (error) {
            if (request !== navigation) return;
            if (initial && path) return show("");
            pathInput.value = current.path;
            status.textContent = String(error.message || error);
            return;
        }
        pathInput.value = current.path;
        upButton.disabled = current.parent === null;
        pickButton.disabled = !current.path;
        newButton.disabled = !current.path;
        list.replaceChildren();
        if (!current.folders.length) {
            const empty = document.createElement("div");
            empty.style.cssText = "padding:10px;color:#888;";
            empty.textContent = "No subfolders.";
            list.append(empty);
        }
        for (const name of current.folders) {
            const row = document.createElement("div");
            row.style.cssText = "padding:6px 10px;cursor:pointer;border-bottom:1px solid #222;";
            row.textContent = `📁 ${name}`;
            row.onmouseenter = () => (row.style.background = "#2a3a4a");
            row.onmouseleave = () => (row.style.background = "");
            row.onclick = () => show(current.path ? joinPath(current.path, name) : name);
            list.append(row);
        }
    }

    goButton.onclick = () => show(pathInput.value.trim());
    pathInput.oninput = () => {
        navigation++;
        pickButton.disabled = newButton.disabled = true;
    };
    pathInput.onkeydown = (event) => { if (event.key === "Enter") show(pathInput.value.trim()); };
    rootsButton.onclick = () => show("");
    upButton.onclick = () => show(current.parent ?? "");
    newButton.onclick = () => {
        const name = prompt("New folder name (created when the node saves):");
        if (name && name.trim()) { onPick(joinPath(current.path, name.trim())); close(); }
    };
    cancelButton.onclick = close;
    pickButton.onclick = () => { if (current.path) { onPick(current.path); close(); } };
    overlay.onclick = (event) => { if (event.target === overlay) close(); };
    show(startPath || "", true);
}

function button(label, primary = false) {
    const element = document.createElement("button");
    element.textContent = label;
    element.style.cssText = `padding:6px 12px;border-radius:6px;border:1px solid ${primary ? "#3a7bd5" : "#555"};background:${primary ? "#2d5fa8" : "#2a2a2a"};color:#eee;cursor:pointer;`;
    return element;
}

// ---------------------------------------------------------------- categories

async function refreshCategories(node) {
    const library = node.widgets?.find((w) => w.name === "save_folder");
    const category = node.widgets?.find((w) => w.name === "category");
    if (!library || !category) return;
    const folder = library.value || "";
    // A saved category may belong to a new folder that has no images yet.
    const update = (items) => {
        const names = new Set(items);
        if (category.value) names.add(category.value);
        names.delete("Uncategorized");
        category.options.values = ["Uncategorized", ...Array.from(names).sort((a, b) => a.localeCompare(b))];
    };
    update([]);
    try {
        const response = await api.fetchApi(`/basementui/categories?root=${encodeURIComponent(folder)}`, {
            headers: { "X-Basement-Scene": "1" },
        });
        if (!response.ok) return;
        const { categories } = await response.json();
        if ((library.value || "") === folder && Array.isArray(categories)) {
            update(categories);
            node.setDirtyCanvas?.(true, true);
        }
    } catch (error) {
        console.warn("[BasementUI] category refresh failed", error);
    }
}

/** A text field with an inline folder icon that opens the explorer (Load Image style). */
function folderWidget(node, inputName, inputData) {
    const options = inputData?.[1] || {};
    const wrap = document.createElement("div");
    wrap.style.cssText = "display:flex;align-items:center;gap:6px;width:100%;height:100%;box-sizing:border-box;padding:0 2px;";
    const label = document.createElement("span");
    label.textContent = inputName.replace(/_/g, " ");
    label.style.cssText = "flex:0 0 auto;color:var(--descrip-text,#999);font:12px sans-serif;";
    const input = document.createElement("input");
    input.type = "text";
    input.value = options.default ?? "";
    input.title = options.tooltip || "";
    input.style.cssText = "flex:1;min-width:0;height:26px;padding:0 8px;border:1px solid var(--border-color,#444);border-radius:6px;background:var(--comfy-input-bg,#222);color:var(--input-text,#ddd);font:12px sans-serif;";
    const button = document.createElement("button");
    button.type = "button";
    button.title = "Choose a folder";
    button.setAttribute("aria-label", `Choose ${inputName.replace(/_/g, " ")}`);
    button.innerHTML = FOLDER_ICON;
    button.style.cssText = "flex:0 0 auto;display:flex;align-items:center;justify-content:center;width:30px;height:26px;border:1px solid var(--border-color,#444);border-radius:6px;background:var(--comfy-input-bg,#222);color:var(--input-text,#ddd);cursor:pointer;";
    wrap.append(label, input, button);

    const widget = node.addDOMWidget(inputName, FOLDER_TYPE, wrap, {
        getValue: () => input.value,
        setValue: (value) => { input.value = value ?? ""; },
        getMinHeight: () => 32,
        getMaxHeight: () => 32,
    });
    const changed = () => { widget.callback?.(input.value); node.setDirtyCanvas?.(true, true); };
    input.addEventListener("change", changed);
    input.addEventListener("keydown", (event) => event.stopPropagation());
    button.addEventListener("click", () => {
        openFolderExplorer(input.value, (picked) => { input.value = picked; changed(); });
    });
    return { widget };
}

function setupSaveNode(node) {
    const library = node.widgets?.find((w) => w.name === "save_folder");
    if (library && !library.__basementui) {
        library.__basementui = true;
        const original = library.callback;
        library.callback = function (value) {
            original?.apply(this, arguments);
            refreshCategories(node);
        };
    }
    refreshCategories(node);
}

// ---------------------------------------------------------------- viewer

const VIEW_FIELDS = [
    ["name", false], ["category", false], ["tags", false], ["prompt", true], ["negative", false],
    ["seed", false], ["steps", false], ["cfg", false], ["sampler", false], ["scheduler", false],
    ["model", false], ["base_model", false], ["loras", true], ["width", false], ["height", false],
    ["vae", false], ["clip", false], ["txt_encoder", false], ["original_size_bytes", false], ["files", true],
];

function showMeta(node, items, autoApply = false) {
    node.properties = node.properties || {};
    node.properties.basementui_meta = items;
    for (const widget of node.widgets || []) if (widget.name !== 'image') widget.onRemove?.();
    node.widgets = (node.widgets || []).filter(widget => widget.name === 'image');
    if (!items || !items.length) { addMetadataControls(node); return; }
    const index = Math.min(Math.max(node.__metaIndex ?? items.length - 1, 0), items.length - 1);
    node.__metaIndex = index;
    const item = items[index];
    addMetadataControls(node, item, autoApply);
    fillMetadataInputs(node, items[items.length - 1]);
    if (items.length > 1) {
        const pager = node.addWidget("button", "image", null, () => {
            node.__metaIndex = (index + 1) % items.length;
            showMeta(node, items);
        });
        pager.label = `Image ${index + 1} of ${items.length} (click for next)`;
        pager.serialize = false;
    }
    const values = { ...(item.fields || {}), name: item.name, category: item.category };
    values.files = item.files ? Object.entries(item.files).map(([kind, path]) => `${kind}: ${path}`).join("\n") : "";
    for (const [key, multiline] of VIEW_FIELDS) {
        const widget = ComfyWidgets.STRING(node, key, ["STRING", { multiline }], app).widget;
        widget.value = values[key] ?? "";
        widget.serialize = false;
        if (widget.inputEl) {
            widget.inputEl.readOnly = true;
            widget.inputEl.style.opacity = 0.75;
        }
    }
    requestAnimationFrame(() => {
        const size = node.computeSize();
        node.setSize([Math.max(size[0], node.size[0], 380), Math.max(size[1], node.size[1])]);
        app.graph.setDirtyCanvas(true, false);
    });
}

app.registerExtension({
    name: "basementui.save",
    getCustomWidgets() {
        return { [FOLDER_TYPE]: (node, inputName, inputData) => folderWidget(node, inputName, inputData) };
    },
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name === SAVE_NODE) {
            const created = nodeType.prototype.onNodeCreated;
            nodeType.prototype.onNodeCreated = function () {
                created?.apply(this, arguments);
                setupSaveNode(this);
            };
            const configured = nodeType.prototype.onConfigure;
            nodeType.prototype.onConfigure = function () {
                configured?.apply(this, arguments);
                setupSaveNode(this);
            };
        }
        if (nodeData.name === VIEWER_NODE) {
            const connected = nodeType.prototype.onConnectionsChange;
            nodeType.prototype.onConnectionsChange = function () {
                const result = connected?.apply(this, arguments);
                const items = this.properties?.basementui_meta;
                if (items?.length) fillMetadataInputs(this, items[items.length - 1]);
                return result;
            };
            const executed = nodeType.prototype.onExecuted;
            nodeType.prototype.onExecuted = function (message) {
                executed?.apply(this, arguments);
                const raw = message?.basementui_meta || [];
                const items = raw.map((text) => { try { return JSON.parse(text); } catch { return null; } }).filter(Boolean);
                this.__metaIndex = items.length - 1;
                showMeta(this, items, items.some(item => item.settings !== undefined));
            };
            const configured = nodeType.prototype.onConfigure;
            nodeType.prototype.onConfigure = function () {
                configured?.apply(this, arguments);
                this.serialize_widgets = true;
                attachViewerImage(this);
                const saved = this.properties?.basementui_meta;
                setTimeout(() => showMeta(this, Array.isArray(saved) ? saved : []), 0);
            };
            const created = nodeType.prototype.onNodeCreated;
            nodeType.prototype.onNodeCreated = function () {
                created?.apply(this, arguments);
                this.serialize_widgets = true;
                attachViewerImage(this);
                showMeta(this, []);
            };
        }
    },
});
