const EMPTY = new Set(["", "N/A", "Not used"]);

export function fillMetadataInputs(node, item) {
    const values = { ...(item?.fields || {}), name: item?.name, category: item?.category };
    values.files = Object.entries(item?.files || {}).map(([kind, path]) => `${kind}: ${path}`).join("\n");
    for (const output of node.outputs || []) {
        const raw = values[output.name];
        if (raw === undefined || raw === null) continue;
        let value = raw;
        if (output.type === "INT" || output.type === "FLOAT") {
            if (EMPTY.has(String(raw))) continue;
            value = Number(raw);
            if (!Number.isFinite(value) || (output.type === "INT" && !Number.isSafeInteger(value))) continue;
        } else if (EMPTY.has(String(raw))) value = "";
        for (const id of output.links || []) {
            const link = node.graph?.links?.[id];
            const target = link && node.graph.getNodeById(link.target_id);
            const input = target?.inputs?.[link.target_slot];
            const widget = target?.widgets?.find(widget => widget.name === (input?.widget?.name || input?.name));
            if (!widget) continue;
            const options = typeof widget.options?.values === "function" ? widget.options.values() : widget.options?.values;
            if (Array.isArray(options) && !options.includes(value)) continue;
            if (widget.value === value) continue;
            const oldValue = widget.value;
            widget.value = value;
            widget.callback?.(value);
            target.onWidgetChanged?.(widget.name, value, oldValue, widget);
            target.setDirtyCanvas?.(true, true);
        }
    }
}
