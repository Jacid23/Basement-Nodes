// Python's round() breaks ties toward the even integer.
function nearestEvenTie(value) {
    const lower = Math.floor(value);
    return value === lower + 0.5 && lower % 2 === 0 ? lower : Math.round(value);
}

function dimensions(ratio, megapixels) {
    const [w, h] = ratio.split(' ')[0].split(':').map(Number);
    const scale = Math.sqrt(megapixels * 1024 * 1024 / (w * h));
    return [w, h].map(side => nearestEvenTie(side * scale / 32) * 32);
}

function timing(duration) {
    const requested = Math.max(5, nearestEvenTie(duration * 24));
    const frames = 5 + 17 * Math.ceil((requested - 5) / 17);
    return `${frames} frames · ${(frames / 24).toFixed(2)} s`;
}

export function attachH3Preview(node, root) {
    const names = ['aspect_ratio', 'megapixels', 'duration'];
    const controls = names.map(name => node.widgets.find(widget => widget.name === name));
    if (controls.some(widget => !widget)) return;

    const row = document.createElement('div');
    row.className = 'h3-readout';
    row.title = 'Dimensions rounded to 32 px · 24 fps · Duration aligned to H3 frame counts';
    row.setAttribute('aria-live', 'polite');
    const size = document.createElement('strong');
    const time = document.createElement('span');
    row.append(size, time);
    root.prepend(row);

    function update() {
        const [ratio, mp, duration] = controls.map(widget =>
            node.inputs?.some(input => input.name === widget.name && input.link != null)
                ? null : widget.value);
        const resolution = ratio && mp > 0 ? dimensions(ratio, mp) : null;
        size.textContent = resolution?.every(Number.isFinite) ? resolution.join(' × ') : 'Linked size';
        time.textContent = duration > 0 ? timing(duration) : 'Linked duration';
        root.setAttribute('aria-description', `${size.textContent}, ${time.textContent} at 24 fps`);
    }

    // Linking an input bypasses the widget callback.
    const handlers = [...controls.map(widget => [widget, 'callback']),
        [node, 'onConnectionsChange'], [node, 'onWidgetChanged']];
    const restore = handlers.map(([target, key]) => {
        const original = target[key];
        const wrapped = function (...args) {
            const result = original?.apply(this, args);
            update();
            return result;
        };
        target[key] = wrapped;
        return () => { if (target[key] === wrapped) target[key] = original; };
    });
    update();
    return { update, detach: () => restore.forEach(reset => reset()) };
}
