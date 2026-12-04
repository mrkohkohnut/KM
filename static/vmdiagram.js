// VMs page: the folder's network diagram, drawn by draw.io's viewer (static/vendor). A shape whose label names a VM
// folder ("Switch VM", "switch", "pfSense") is outlined, and clicking it opens that folder below.
(() => {
  const box = document.querySelector('[data-vmdiagram]'), note = document.querySelector('[data-vmdiagram-note]');
  if (!box) return;
  if (!window.GraphViewer) { note.textContent = 'The diagram viewer did not load.'; return; }
  const norm = s => s.toLowerCase().replace(/\bvms?\b/g, '').replace(/[^a-z0-9]/g, '');
  const folders = [...document.querySelectorAll('.vmfolder')].map(el => ({ el, name: el.id.slice(3), key: norm(el.id.slice(3)) }));
  const plain = html => new DOMParser().parseFromString(html, 'text/html').body.textContent || '';
  const match = label => {
    const k = norm(label);
    if (k.length < 2) return null;
    return folders.find(f => f.key === k)
      || folders.find(f => f.key.length > 2 && k.length > 2 && (k.includes(f.key) || f.key.includes(k))) || null;
  };
  function openFolder(f) {
    f.el.open = true;
    f.el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    f.el.classList.remove('flash'); void f.el.offsetWidth; f.el.classList.add('flash');
    history.replaceState(null, '', '#' + encodeURIComponent(f.el.id));
  }
  GraphViewer.createViewerForElement(box, viewer => {
    const graph = viewer.graph;
    const folderOf = cell => cell && graph.model.isVertex(cell) ? match(plain(graph.convertValueToString(cell))) : null;
    let marks = [];
    const hover = new mxCellHighlight(graph, '#0b7a75', 3);
    function mark() {  // a dashed outline on every shape that opens a folder (again after a sheet change)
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
      const missing = folders.filter(f => !found.has(f.name)).map(f => f.name);
      note.textContent = found.size ? 'Click an outlined device to open its VM folder.' : 'No device in this sheet is named like a VM folder.';
      if (missing.length) note.textContent += ` Not in the diagram: ${missing.join(', ')}. Name a device like its folder to link it.`;
    }
    // the viewer keeps draw.io's own mouse handling switched off, so find the shape under the pointer directly
    const cellAt = e => {
      const pt = mxUtils.convertPoint(graph.container, e.clientX, e.clientY);
      let cell = graph.getCellAt(pt.x, pt.y);
      while (cell && !folderOf(cell) && graph.model.getParent(cell) && graph.model.isVertex(graph.model.getParent(cell))) cell = graph.model.getParent(cell);
      return cell;
    };
    graph.container.addEventListener('mousemove', e => {
      const cell = cellAt(e), f = folderOf(cell);
      hover.highlight(f ? graph.view.getState(cell) : null);
      graph.container.style.cursor = f ? 'pointer' : '';
      graph.container.title = f ? 'Open ' + f.name : '';
    }, true);
    graph.container.addEventListener('mouseleave', () => hover.highlight(null));
    graph.container.addEventListener('click', e => {
      const f = folderOf(cellAt(e));
      if (f) { e.preventDefault(); openFolder(f); }
    }, true);  // capture: draw.io stops clicks on labels before they reach the container
    graph.model.addListener(mxEvent.CHANGE, () => setTimeout(mark));
    graph.view.addListener(mxEvent.SCALE_AND_TRANSLATE, () => setTimeout(mark));
    mark();
  });
})();
