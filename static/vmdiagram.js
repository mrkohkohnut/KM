// Overview: the folder's network diagram, drawn by draw.io's viewer (static/vendor). A device opens its VM folder on
// the VMs page when it was linked to one by hand (Link devices), or else when its label names the folder ("Switch"
// for "Switch VM"). Linked devices get a dashed outline. The draw.io pictures stay hidden for editing.
(() => {
  const box = document.querySelector('[data-vmdiagram]'), note = document.querySelector('[data-vmdiagram-note]');
  if (!box) return;
  const wrap = box.parentElement, pictures = document.querySelector('.diagram-pictures');
  const fallback = msg => {  // show the plain pictures instead
    note.textContent = msg;
    pictures.hidden = false;
    wrap.hidden = true;
    pictures.querySelectorAll('.drawio-sheets').forEach(setupSheets);
  };
  document.querySelector('[data-editdiagram]')?.addEventListener('click', () => pictures.querySelector('img[data-drawio]')?.click());
  if (!window.GraphViewer) return fallback('The diagram viewer did not load.');
  const picker = document.querySelector('.linkpick'), modeBtn = document.querySelector('[data-linkmode]');
  let links = JSON.parse(wrap.dataset.links || '{}'), linking = false;
  const norm = s => s.toLowerCase().replace(/\bvms?\b/g, '').replace(/[^a-z0-9]/g, '');
  const folders = JSON.parse(wrap.dataset.vms || '[]').map(name => ({ name, key: norm(name) }));
  const plain = html => new DOMParser().parseFromString(html, 'text/html').body.textContent || '';
  const byName = label => {
    const k = norm(label);
    if (k.length < 2) return null;
    return folders.find(f => f.key === k)
      || folders.find(f => f.key.length > 2 && k.length > 2 && (k.includes(f.key) || f.key.includes(k))) || null;
  };
  const openFolder = f => { location.href = wrap.dataset.vmurl + '#' + encodeURIComponent('vm-' + f.name); };

  // draw.io writes its own icons as paths on its site (img/lib/...): fetch them from there, not from PC1
  mxUrlConverter.prototype.updateBaseUrl = function () {
    this.baseDomain = location.protocol + '//' + location.host;  // "/uploads/..." stays on KM
    this.baseUrl = 'https://app.diagrams.net/';
  };
  // as tall as the window allows next to the VM folders (the toolbar and card heading take the rest)
  // the viewer can hand itself over before its graph exists (it may still be loading fonts or shapes): wait for it
  // tall diagrams get most of the window instead of a fixed 640px box
  const cfg = JSON.parse(box.dataset.mxgraph);
  cfg['max-height'] = Math.max(480, window.innerHeight - 180);
  box.dataset.mxgraph = JSON.stringify(cfg);
  GraphViewer.createViewerForElement(box, viewer => {
    let tries = 0;
    const ready = () => viewer.graph ? setup(viewer)
      : ++tries < 200 ? setTimeout(ready, 50) : fallback('The diagram could not be drawn, so here are the pictures.');
    ready();
  });

  function setup(viewer) {
    const graph = viewer.graph;
    const labelOf = cell => plain(graph.convertValueToString(cell)).trim();
    // a device is known by its sheet and its draw.io id, so renaming its label keeps the link
    const keyOf = cell => `${viewer.diagrams?.[viewer.currentPage]?.getAttribute('id') ?? viewer.currentPage ?? 0}/${cell.id}`;
    const folderOf = cell => {
      if (!cell || !graph.model.isVertex(cell)) return null;
      const key = keyOf(cell);
      if (key in links) return folders.find(f => f.name === links[key]) || null;  // "" (not linked) or a folder
      return byName(labelOf(cell));
    };
    let marks = [];
    const hover = new mxCellHighlight(graph, '#0b7a75', 3);
    function mark() {  // a dashed outline on every device that opens a folder (again after a sheet change or zoom)
      marks.forEach(m => m.destroy());
      marks = [];
      const found = new Set();
      Object.values(graph.model.cells).forEach(cell => {
        const f = folderOf(cell), state = f && graph.view.getState(cell);
        if (!state) return;
        const m = new mxCellHighlight(graph, '#0b7a75', 2, true);
        m.highlight(state);
        marks.push(m);
        found.add(f.name);
      });
      note.textContent = linking ? 'Click a device to choose which VM folder it opens. Click the link button again when finished.'
        : found.size ? 'Click a device to open its VM folder.'
        : 'No device in this sheet opens a VM folder yet.' + (modeBtn ? ' Use the link button to link them.' : '');
    }
    // sheet tabs, the same as the network diagram on the overview
    const tabs = document.querySelector('[data-vmsheets]'), sheets = [...(viewer.diagrams || [])];
    if (tabs && sheets.length > 1) {
      tabs.className = 'sheet-tabs';
      tabs.setAttribute('role', 'tablist');
      const show = i => [...tabs.children].forEach((b, j) => b.setAttribute('aria-selected', String(i === j)));
      sheets.forEach((d, i) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.setAttribute('role', 'tab');
        b.textContent = d.getAttribute('name') || `Page ${i + 1}`;
        b.addEventListener('click', () => { viewer.selectPage(i); show(i); picker && (picker.hidden = true); });
        tabs.append(b);
      });
      show(viewer.currentPage || 0);
      tabs.hidden = false;
    }
    // zoom: − / + around the current view, Fit back to the whole sheet; zoomed in, the diagram scrolls
    const zoom = document.querySelector('[data-vmzoom]');
    if (zoom) {
      const c = graph.container, height = c.offsetHeight;
      c.style.setProperty('overflow', 'auto', 'important');  // the viewer would grow the box with every zoom
      c.style.setProperty('height', height + 'px', 'important');
      c.style.setProperty('max-height', height + 'px', 'important');
      const fit = () => {
        const b = graph.getGraphBounds(), s = graph.view.scale, w = c.clientWidth - 16, h = height - 16;
        const scale = Math.min(1, w / (b.width / s), h / (b.height / s));
        graph.view.scaleAndTranslate(scale, (w / scale - b.width / s) / 2 - (b.x / s - graph.view.translate.x) + 8 / scale,
          (h / scale - b.height / s) / 2 - (b.y / s - graph.view.translate.y) + 8 / scale);
      };
      zoom.addEventListener('click', e => {
        const what = e.target.closest('[data-zoom]')?.dataset.zoom;
        if (what === 'in') graph.zoomIn();
        else if (what === 'out') graph.zoomOut();
        else if (what === 'fit') fit();
        if (picker) picker.hidden = true;
      });
      tabs?.addEventListener('click', () => setTimeout(fit));  // a new sheet starts fitted
      zoom.hidden = false;
    }
    // the viewer keeps draw.io's own mouse handling switched off, so find the device under the pointer directly
    const cellAt = e => {
      const pt = mxUtils.convertPoint(graph.container, e.clientX, e.clientY);
      const cell = graph.getCellAt(pt.x, pt.y);
      // a piece of a linked device (its label, a child shape) opens that device; otherwise keep the shape
      // that was clicked, so a server inside a VLAN or zone box is picked, not the box around it
      let up = linking ? null : cell;  // while linking, exactly the shape clicked
      while (up && !folderOf(up) && graph.model.isVertex(graph.model.getParent(up))) up = graph.model.getParent(up);
      const hit = folderOf(up) ? up : cell;
      return hit && graph.model.isVertex(hit) ? hit : null;
    };
    graph.container.addEventListener('mousemove', e => {
      const cell = cellAt(e), f = folderOf(cell), target = linking ? cell : f && cell;
      hover.highlight(target ? graph.view.getState(target) : null);
      graph.container.style.cursor = target ? 'pointer' : '';
      graph.container.title = linking && cell ? `Link ${labelOf(cell) || 'this device'}` : f ? 'Open ' + f.name : '';
    }, true);
    graph.container.addEventListener('mouseleave', () => hover.highlight(null));
    graph.container.addEventListener('click', e => {
      const cell = cellAt(e);
      if (linking && cell) { e.preventDefault(); return pick(cell, e); }
      const f = folderOf(cell);
      if (f) { e.preventDefault(); openFolder(f); }
    }, true);  // capture: draw.io stops clicks on labels before they reach the container
    graph.model.addListener(mxEvent.CHANGE, () => setTimeout(mark));
    graph.view.addListener(mxEvent.SCALE_AND_TRANSLATE, () => setTimeout(mark));
    mark();

    // ---- Link devices (editors) ----
    if (!modeBtn || !picker) return;
    const select = picker.querySelector('select');
    let current = null;
    modeBtn.addEventListener('click', () => {
      linking = !linking;
      modeBtn.setAttribute('aria-pressed', linking);
      modeBtn.title = linking ? 'Done linking' : 'Link devices to VM folders';
      wrap.classList.toggle('linking', linking);
      if (!linking) picker.hidden = true;
      mark();
    });
    function pick(cell, e) {
      current = keyOf(cell);
      picker.querySelector('[data-device]').textContent = `${labelOf(cell) || 'This device'} opens:`;
      select.value = current in links ? links[current] : '*';
      if (select.value !== (current in links ? links[current] : '*')) select.value = '*';  // a folder since deleted
      const card = wrap.getBoundingClientRect();
      picker.hidden = false;
      picker.style.left = Math.max(8, Math.min(e.clientX - card.left + wrap.offsetLeft, wrap.offsetLeft + wrap.offsetWidth - picker.offsetWidth - 8)) + 'px';
      picker.style.top = (e.clientY - card.top + wrap.offsetTop + 12) + 'px';
      select.focus();
    }
    picker.querySelector('[data-cancel]').addEventListener('click', () => { picker.hidden = true; });
    picker.addEventListener('keydown', e => { if (e.key === 'Escape') picker.hidden = true; });
    picker.addEventListener('submit', async e => {
      e.preventDefault();
      const fd = new FormData();
      fd.append('device', current);
      if (select.value === '*') fd.append('auto', '1'); else fd.append('vm', select.value);
      const r = await fetch(wrap.dataset.linkurl, { method: 'POST', body: fd, headers: { 'X-Requested-With': 'fetch' } });
      if (!r.ok) return alert('Saving the link failed (' + r.status + ').');
      links = (await r.json()).links;
      picker.hidden = true;
      mark();
    });
  }
})();
