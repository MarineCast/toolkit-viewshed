/* Navigate the checked regional SVG without changing its geometry or weights. */
export class MapView {
  constructor(width, height) {
    this.width = width;
    this.height = height;
    this.reset();
  }
  reset() { this.x = 0; this.y = 0; this.zoom = 1; }
  constrain() {
    this.x = Math.max(this.width * (1 - this.zoom), Math.min(0, this.x));
    this.y = Math.max(this.height * (1 - this.zoom), Math.min(0, this.y));
  }
  move(dx, dy) {
    this.x += dx; this.y += dy;
    this.constrain();
  }
  zoomAt(factor, x = this.width / 2, y = this.height / 2) {
    const next = Math.max(1, Math.min(32, this.zoom * factor));
    const ratio = next / this.zoom;
    this.x = x - (x - this.x) * ratio;
    this.y = y - (y - this.y) * ratio;
    this.zoom = next;
    this.constrain();
  }
}

function mount(root, svg) {
  const canvas = root.querySelector('.regional-map-canvas');
  const layer = svg.querySelector('[data-map-layer]');
  const clip = svg.querySelector('#region-clip rect');
  if (!layer || !clip) throw new Error('Unsupported regional map');
  const view = new MapView(Number(clip.getAttribute('width')), Number(clip.getAttribute('height')));
  const scale = svg.querySelector('[data-map-scale]');
  const zoom = root.querySelector('[data-map-zoom]');
  const selection = root.querySelector('.regional-map-selection');
  const controls = root.querySelector('.regional-map-controls');
  const pointers = new Map();
  const labels = [...svg.querySelectorAll('.place')];
  // A persistent detail panel replaces thousands of native SVG hover tooltips.
  for (const cell of layer.querySelectorAll('[data-target]')) {
    const title = cell.querySelector('title');
    cell.dataset.details = title.textContent.split(';')[1].trim();
    title.remove();
  }
  let gesture = null;
  let moved = false;
  let selected = null;
  let frame = null;
  svg.classList.add('regional-panzoom-svg');
  // The enclosing region owns keyboard interaction; the SVG retains its image description.
  canvas.append(svg);

  function draw() {
    layer.setAttribute('transform', `translate(${view.x} ${view.y}) scale(${view.zoom})`);
    for (const label of labels) {
      label.style.fontSize = `${18 / view.zoom}px`;
      label.style.strokeWidth = `${5 / view.zoom}px`;
      label.style.pointerEvents = 'none';
    }
    scale.textContent = `${Number((100 / view.zoom).toFixed(1))} km`;
    zoom.textContent = `${Number(view.zoom.toFixed(1))}×`;
    controls.querySelector('[data-map-action="in"]').disabled = view.zoom >= 32;
    controls.querySelector('[data-map-action="out"]').disabled = view.zoom <= 1;
  }
  function paint() {
    if (frame !== null) return;
    frame = requestAnimationFrame(() => { frame = null; draw(); });
  }
  function point(event) {
    const p = svg.createSVGPoint();
    p.x = event.clientX; p.y = event.clientY;
    // Parent coordinates include the map's fixed 60-unit title offset.
    return p.matrixTransform(layer.parentNode.getScreenCTM().inverse());
  }
  function snapshot() {
    const values = [...pointers.values()];
    if (!values.length) return null;
    const a = values[0], b = values[1] || a;
    return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2,
      span: values.length > 1 ? Math.hypot(b.x - a.x, b.y - a.y) : 0 };
  }
  function reset() {
    view.reset();
    if (selected) selected.classList.remove('selected-target');
    selected = null;
    selection.textContent = 'Select a water cell to inspect its recorded combined weight.';
    draw();
  }
  controls.addEventListener('click', event => {
    const action = event.target.closest('[data-map-action]')?.dataset.mapAction;
    if (!action) return;
    if (action === 'reset') reset();
    else { view.zoomAt(action === 'in' ? 1.6 : 1 / 1.6); draw(); }
  });
  canvas.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const step = view.width * 0.1;
    switch (event.key) {
      case '+': case '=': view.zoomAt(1.6); break;
      case '-': case '−': view.zoomAt(1 / 1.6); break;
      case 'ArrowLeft': view.move(step, 0); break;
      case 'ArrowRight': view.move(-step, 0); break;
      case 'ArrowUp': view.move(0, step); break;
      case 'ArrowDown': view.move(0, -step); break;
      case 'Home': case '0': reset(); break;
      default: return;
    }
    event.preventDefault(); draw();
  });
  canvas.addEventListener('wheel', event => {
    if (!event.ctrlKey && !event.metaKey) return; // Normal scroll still moves the page.
    event.preventDefault();
    const p = point(event);
    const delta = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 200 : 1);
    view.zoomAt(Math.exp(-Math.max(-200, Math.min(200, delta)) * 0.005), p.x, p.y);
    paint();
  }, { passive: false });
  canvas.addEventListener('pointerdown', event => {
    if (event.button !== 0 && event.pointerType === 'mouse') return;
    const p = point(event);
    if (p.x < 0 || p.y < 0 || p.x > view.width || p.y > view.height) return;
    if (!pointers.size) moved = false;
    pointers.set(event.pointerId, p);
    if (pointers.size > 1) moved = true;
    gesture = snapshot();
    canvas.setPointerCapture(event.pointerId);
    canvas.focus({ preventScroll: true });
    canvas.classList.add('dragging');
  });
  canvas.addEventListener('pointermove', event => {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, point(event));
    const next = snapshot();
    if (Math.hypot(next.x - gesture.x, next.y - gesture.y) > 0.5) moved = true;
    if (gesture.span > 0 && next.span > 0) view.zoomAt(next.span / gesture.span, gesture.x, gesture.y);
    view.move(next.x - gesture.x, next.y - gesture.y);
    gesture = next;
    paint();
  });
  function finish(event) {
    if (!pointers.has(event.pointerId)) return;
    // Capture retargets clicks to the canvas, so hit-test the released pointer explicitly.
    if (event.type === 'pointerup' && pointers.size === 1 && !moved) {
      const cell = document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-target]');
      if (cell && layer.contains(cell)) {
        if (selected) selected.classList.remove('selected-target');
        selected = cell;
        selected.classList.add('selected-target');
        const value = Number(cell.dataset.value);
        const weight = cell.dataset.value === 'None' ? 'unavailable' : value === 0 ? '0 (computed zero)' : value.toPrecision(6);
        selection.textContent = `Water cell ${cell.dataset.target} · maximum combined weight ${weight} · ${cell.dataset.state} candidate coverage. ${cell.dataset.details}.`;
      }
    }
    pointers.delete(event.pointerId);
    gesture = snapshot();
    if (!pointers.size) canvas.classList.remove('dragging');
  }
  canvas.addEventListener('pointerup', finish);
  canvas.addEventListener('pointercancel', finish);
  canvas.addEventListener('lostpointercapture', finish);
  root.querySelector('[data-map-fallback]').hidden = true;
  for (const node of [canvas, controls, selection, root.querySelector('.regional-map-help')]) node.hidden = false;
  draw();
}

async function init() {
  const root = document.querySelector('[data-regional-navigator]');
  if (!root || root.dataset.initialized) return;
  root.dataset.initialized = 'true';
  try {
    const picture = root.querySelector('.figure-light');
    const source = picture.querySelector('source');
    const url = matchMedia(source.media).matches ? source.srcset : picture.querySelector('img').src;
    const response = await fetch(url);
    if (!response.ok) throw new Error('Map unavailable');
    const doc = new DOMParser().parseFromString(await response.text(), 'image/svg+xml');
    if (doc.querySelector('parsererror') || doc.documentElement.localName !== 'svg') throw new Error('Invalid SVG');
    if (root.isConnected) mount(root, document.importNode(doc.documentElement, true));
  } catch {
    // The complete static figure and its download link remain usable after any loading error.
    root.dataset.initialized = 'failed';
  }
}

if (typeof document !== 'undefined') {
  if (typeof document$ !== 'undefined') document$.subscribe(init);
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
}
