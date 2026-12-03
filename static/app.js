// Forms with data-confirm ask before submitting (inline handlers are blocked by the CSP).
document.addEventListener('submit', e => {
  const msg = e.target.dataset.confirm;
  if (msg && !confirm(msg)) e.preventDefault();
});

// "On this page": list the page's headings in the right column.
const toc = document.getElementById('toc');
if (toc) {
  const heads = document.querySelectorAll('.content h1:not(.pagetitle), .content h2, .content h3');
  heads.forEach((h, i) => {
    h.id ||= 'section-' + (i + 1);
    const a = document.createElement('a');
    a.href = '#' + h.id; a.textContent = h.textContent; a.className = 'lvl-' + h.tagName[1];
    toc.append(a);
  });
  document.getElementById('toc-box').hidden = heads.length < 2;
}

// AAR form: "Add another point" copies the last point with empty boxes.
document.getElementById('add-point')?.addEventListener('click', () => {
  const list = document.getElementById('points');
  const copy = list.lastElementChild.cloneNode(true);
  copy.querySelectorAll('textarea').forEach(t => { t.value = ''; });
  copy.querySelector('.n').textContent = list.children.length + 1;
  list.append(copy);
  copy.querySelector('textarea').focus();
});

// draw.io diagrams with several sheets: show one sheet at a time with a tab for each.
function setupSheets(box) {
  const sheets = [...box.querySelectorAll(':scope > figure')];
  if (sheets.length < 2 || box.querySelector('.sheet-tabs')) return;
  const tabs = document.createElement('div');
  tabs.className = 'sheet-tabs';
  tabs.setAttribute('role', 'tablist');
  const select = i => sheets.forEach((s, j) => {
    s.hidden = i !== j;
    tabs.children[j].setAttribute('aria-selected', String(i === j));
  });
  sheets.forEach((s, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('role', 'tab');
    b.textContent = s.dataset.sheet || `Page ${i + 1}`;
    b.addEventListener('click', () => select(i));
    tabs.append(b);
  });
  box.prepend(tabs);
  select(0);
}
document.querySelectorAll('.drawio-sheets').forEach(setupSheets);

// Documentation and Slides: picking files uploads them straight away; files can also be dropped on the card.
// Uploads (file picker or drop) go up with a progress bar: VM images can be many GB.
function upload(card, url, files) {
  const fd = new FormData();
  files.forEach(f => fd.append('file', f, f.name));
  const total = files.reduce((n, f) => n + f.size, 0), gb = n => (n / 1024 ** 3).toFixed(n < 1024 ** 3 ? 2 : 1);
  const bar = document.createElement('div');
  bar.className = 'uploading';
  bar.innerHTML = '<span class="uploading-text"></span><progress max="100" value="0"></progress>';
  card.append(bar);
  card.classList.add('busy');
  const text = bar.querySelector('span'), progress = bar.querySelector('progress');
  const leave = e => e.preventDefault();
  window.addEventListener('beforeunload', leave);  // closing the tab would stop the upload
  const xhr = new XMLHttpRequest();
  xhr.upload.onprogress = e => {
    const pct = Math.round(100 * e.loaded / (e.total || total));
    progress.value = pct;
    text.textContent = total > 50 * 1024 ** 2 ? `Uploading ${gb(e.loaded)} of ${gb(e.total || total)} GB (${pct}%)` : `Uploading (${pct}%)`;
  };
  xhr.upload.onload = () => { text.textContent = 'Saving on PC1'; };
  xhr.onloadend = () => {
    window.removeEventListener('beforeunload', leave);
    if (xhr.status !== 200) alert(xhr.status === 403 ? 'You don\'t have edit rights for this folder.' : 'Uploading failed (' + (xhr.status || 'connection lost') + ').');
    location.reload();
  };
  xhr.open('POST', url);
  xhr.setRequestHeader('X-Requested-With', 'fetch');
  xhr.send(fd);
}
document.querySelectorAll('.upload-form input[type=file]').forEach(input => input.addEventListener('change', () => {
  const card = input.closest('[data-upload]');
  if (!input.files.length) return;
  card ? upload(card, card.dataset.upload, [...input.files]) : input.form.submit();
}));
document.querySelectorAll('.docs[data-upload], #resources[data-upload]').forEach(card => {
  card.addEventListener('dragover', e => {
    if (!e.dataTransfer.types.includes('Files')) return;
    e.preventDefault();
    card.classList.add('dragging');
  });
  card.addEventListener('dragleave', e => { if (!card.contains(e.relatedTarget)) card.classList.remove('dragging'); });
  card.addEventListener('drop', e => {
    const files = [...(e.dataTransfer?.files || [])];
    if (!files.length) return;
    e.preventDefault();
    card.classList.remove('dragging');
    upload(card, card.dataset.upload, files);
  });
});

// Explorer: remember which folders and groups this browser opened (the current folder always starts open).
const TREE_KEY = 'km-explorer-open';
let treeOpen = {};
try { treeOpen = JSON.parse(localStorage.getItem(TREE_KEY)) || {}; } catch {}
document.querySelectorAll('.explorer details[data-key]').forEach(d => {
  if (!d.open && treeOpen[d.dataset.key]) d.open = true;  // what the page opens itself stays open
  d.addEventListener('toggle', () => {
    treeOpen[d.dataset.key] = d.open;
    try { localStorage.setItem(TREE_KEY, JSON.stringify(treeOpen)); } catch {}
  });
});

// Narrow screens: the menu button slides the sidebar in; clicking outside closes it.
const navToggle = document.querySelector('.navtoggle');
const setNav = open => { document.body.classList.toggle('nav-open', open); navToggle?.setAttribute('aria-expanded', String(open)); };
navToggle?.addEventListener('click', () => setNav(!document.body.classList.contains('nav-open')));
document.addEventListener('click', e => {
  if (document.body.classList.contains('nav-open') && !e.target.closest('#sidebar, .navtoggle')) setNav(false);
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') setNav(false); });

// Admin: show the usernames a group form will create (same rules as the server: group-name, letters and digits).
document.querySelectorAll('form[data-usernames]').forEach(form => {
  const out = form.querySelector('.preview'), hint = out.textContent;
  const update = () => {
    const group = form.elements.batch.value.toLowerCase().replace(/[^a-z0-9-]/g, '').replace(/^-+|-+$/g, '');
    const names = form.elements.names.value.split(/[,\n]/).map(n => n.toLowerCase().replace(/[^a-z0-9]/g, '')).filter(Boolean);
    out.textContent = group && names.length ? 'Creates ' + names.map(n => `${group}-${n}`).join(', ') : hint;
  };
  form.addEventListener('input', update);
});
