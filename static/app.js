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
function uploadFiles(card, url, files, into) {
  // One request per file: each file is saved as soon as it arrives, PC1 never has to hold the whole batch at once,
  // and one failed file doesn't lose the others.
  const total = files.reduce((n, f) => n + f.size, 0), gb = n => (n / 1024 ** 3).toFixed(n < 1024 ** 3 ? 2 : 1);
  const bar = document.createElement('div');
  bar.className = 'uploading';
  bar.innerHTML = '<span class="uploading-text"></span><progress max="100" value="0"></progress>';
  card.append(bar);
  card.classList.add('busy');
  const text = bar.querySelector('span'), progress = bar.querySelector('progress');
  const leave = e => e.preventDefault();
  window.addEventListener('beforeunload', leave);  // closing the tab would stop the upload
  const failed = [];
  let done = 0, i = 0, denied = false;
  const show = (loaded, what) => {
    const pct = Math.round(100 * (done + loaded) / (total || 1));
    progress.value = pct;
    const of = files.length > 1 ? `file ${i + 1} of ${files.length}, ` : '';
    text.textContent = `${what} ${of}` + (total > 50 * 1024 ** 2 ? `${gb(done + loaded)} of ${gb(total)} GB (${pct}%)` : `${pct}%`);
  };
  const next = () => {
    if (i === files.length) {
      window.removeEventListener('beforeunload', leave);
      if (denied) alert('You don\'t have edit rights for this folder.');
      else if (failed.length) alert('Not uploaded: ' + failed.join(', '));
      return location.reload();
    }
    const f = files[i], xhr = new XMLHttpRequest();
    // the folder it came from (a dropped or picked folder keeps its structure): dir is its whole path, vm its top folder
    const dir = into ?? (f.relDir ?? (f.webkitRelativePath || '').split('/').slice(0, -1).join('/'));
    const vm = into ?? dir.split('/')[0];
    // the file itself is the request body (no form around it): PC1 saves it as it reads it, without an extra copy
    const query = new URLSearchParams({ name: f.name, ...(vm ? { vm, dir } : {}) });
    xhr.upload.onprogress = e => show(e.loaded, 'Uploading');
    xhr.upload.onload = () => { show(f.size, 'Saving on PC1:'); text.textContent = `Saving ${f.name} on PC1` + (files.length > 1 ? ` (file ${i + 1} of ${files.length})` : ''); };
    xhr.onloadend = () => {
      if (xhr.status === 403) denied = true;
      if (xhr.status !== 200) failed.push(f.name + ' (' + (xhr.status || 'connection lost') + ')');
      done += f.size; i++;
      next();
    };
    xhr.open('POST', url + (url.includes('?') ? '&' : '?') + query);
    xhr.setRequestHeader('X-Requested-With', 'fetch');
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.send(f);
  };
  next();
}
// A dropped folder arrives as one unreadable entry: read the files inside it (and its subfolders) instead.
async function droppedFiles(dt) {
  const entries = [...dt.items].map(it => it.webkitGetAsEntry && it.webkitGetAsEntry()).filter(Boolean);
  if (!entries.length) return [...dt.files];
  const out = [];
  const walk = async entry => {
    if (entry.isFile) {
      const f = await new Promise((ok, no) => entry.file(ok, no));
      const parts = entry.fullPath.split('/');  // "/switch/switch.ovf": in the folder switch
      f.relDir = parts.slice(1, -1).join('/');
      return out.push(f);
    }
    const reader = entry.createReader();
    for (let batch; (batch = await new Promise((ok, no) => reader.readEntries(ok, no))).length;)
      for (const e of batch) await walk(e);
  };
  for (const e of entries) await walk(e);
  return out;
}
document.querySelectorAll('.upload-form input[type=file]').forEach(input => input.addEventListener('change', () => {
  const card = input.closest('[data-upload]');
  if (!input.files.length) return;
  card ? uploadFiles(card, card.dataset.upload, [...input.files], input.form.dataset.vm) : input.form.submit();
}));
// VMs: files in the list can be dragged onto a folder (or out of one, onto the list), and files from the PC
// dropped onto a folder are uploaded into it.
const MOVE = 'text/x-km-move';
let moving = [];  // the rows being dragged
// Selecting several files: tick their boxes, or Ctrl-click (one more) / Shift-click (a range) on the rows.
const vmRows = [...document.querySelectorAll('.vmfile[data-move]')];
const selected = () => vmRows.filter(r => r.querySelector('.pick').checked);
let lastPicked = null;
function showSelection() {
  const bar = document.querySelector('.selbar'), n = selected().length;
  vmRows.forEach(r => r.classList.toggle('selected', r.querySelector('.pick').checked));
  if (!bar) return;
  bar.hidden = !n;
  bar.closest('.docs').classList.toggle('picking', n > 0);
  bar.querySelector('[data-selcount]').textContent = n + (n === 1 ? ' file' : ' files') + ' selected';
}
function pick(row, range) {
  if (range && lastPicked) {
    const [a, b] = [vmRows.indexOf(lastPicked), vmRows.indexOf(row)].sort((x, y) => x - y);
    vmRows.slice(a, b + 1).forEach(r => { r.querySelector('.pick').checked = true; });
  } else row.querySelector('.pick').checked = !row.querySelector('.pick').checked;
  lastPicked = row;
  showSelection();
}
vmRows.forEach(row => {
  row.querySelector('.pick').addEventListener('click', e => {
    e.target.checked = !e.target.checked;  // pick() toggles it back, and handles Shift
    pick(row, e.shiftKey);
  });
  row.addEventListener('click', e => {
    if (e.target.closest('.pick, form')) return;
    if (e.ctrlKey || e.metaKey || e.shiftKey || selected().length && !e.target.closest('.iconbtn')) {
      e.preventDefault();  // with files selected, clicking a row selects it instead of downloading it
      pick(row, e.shiftKey);
    }
  });
  row.addEventListener('dragstart', e => {
    moving = row.querySelector('.pick').checked ? selected() : [row];
    e.dataTransfer.setData(MOVE, JSON.stringify(moving.map(r => r.dataset.move)));
    e.dataTransfer.effectAllowed = 'move';
    moving.forEach(r => r.classList.add('moving'));
  });
  row.addEventListener('dragend', () => { moving.forEach(r => r.classList.remove('moving')); moving = []; });
});
async function moveTo(urls, vm) {
  for (const url of urls) {
    const fd = new FormData();
    fd.append('vm', vm);
    const r = await fetch(url, { method: 'POST', body: fd, headers: { 'X-Requested-With': 'fetch' } });
    if (!r.ok) { alert((await r.json().catch(() => ({}))).error || 'Moving failed (' + r.status + ').'); break; }
  }
  location.reload();
}
document.querySelectorAll('.selbar').forEach(bar => {
  bar.querySelector('[data-clearsel]').onclick = () => { vmRows.forEach(r => { r.querySelector('.pick').checked = false; }); showSelection(); };
  bar.querySelector('[data-moveto]').onchange = e => {
    if (e.target.value) moveTo(selected().map(r => r.dataset.move), e.target.value === '/' ? '' : e.target.value);
  };
  bar.querySelector('[data-delsel]').onclick = async () => {
    const rows = selected();
    if (!confirm(`Delete ${rows.length} file${rows.length === 1 ? '' : 's'}? They are deleted from PC1 too.`)) return;
    for (const r of rows) await fetch(r.querySelector('form[data-confirm]').action, { method: 'POST' });
    location.reload();
  };
});
document.querySelectorAll('.vmfolder[data-vm]').forEach(folder => {
  let opener;
  folder.addEventListener('dragover', e => {
    const types = e.dataTransfer.types;
    if (!types.includes('Files') && !types.includes(MOVE)) return;
    if (moving.length && moving.every(r => folder.contains(r))) return;  // already in this folder
    e.preventDefault();
    e.stopPropagation();
    e.dataTransfer.dropEffect = types.includes(MOVE) ? 'move' : 'copy';
    folder.classList.add('dropping');
    folder.closest('.docs').classList.remove('dragging');
    opener ??= setTimeout(() => { folder.open = true; }, 600);  // hovering opens it, like Explorer
  });
  folder.addEventListener('dragleave', e => {
    if (folder.contains(e.relatedTarget)) return;
    folder.classList.remove('dropping');
    clearTimeout(opener); opener = null;
  });
  folder.addEventListener('drop', async e => {
    e.preventDefault();
    e.stopPropagation();
    folder.classList.remove('dropping');
    clearTimeout(opener); opener = null;
    const card = folder.closest('[data-upload]');
    if (e.dataTransfer.types.includes(MOVE)) return moveTo(JSON.parse(e.dataTransfer.getData(MOVE)), folder.dataset.vm);
    const files = await droppedFiles(e.dataTransfer);
    if (files.length) uploadFiles(card, card.dataset.upload, files, folder.dataset.vm);
  });
});
// Clicking a VM folder's icon picks its device type (Cisco symbol); clicking a folder's icon picks its icon
document.querySelectorAll('.typebtn').forEach(btn => btn.addEventListener('click', e => {
  e.preventDefault();  // don't open or close the folder
  e.stopPropagation();
  const typepop = document.querySelector(btn.dataset.pop || '.typepop');
  const was = !typepop.hidden && typepop.action.endsWith(btn.dataset.typeurl);
  typepop.hidden = was;
  if (was) return;
  typepop.action = btn.dataset.typeurl;
  typepop.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.value === btn.dataset.type));
  const r = btn.getBoundingClientRect(), host = typepop.offsetParent.getBoundingClientRect();
  typepop.style.left = (r.left - host.left) + 'px';
  typepop.style.top = (r.bottom - host.top + 6) + 'px';
}));
const pops = [...document.querySelectorAll('.typepop')];
document.addEventListener('click', e => pops.forEach(p => { if (!p.contains(e.target)) p.hidden = true; }));
document.addEventListener('keydown', e => { if (e.key === 'Escape') pops.forEach(p => { p.hidden = true; }); });

// Overview: a picture pasted anywhere on the page (outside a text box) becomes the folder's cover
const coverForm = document.querySelector('.cover-tools .upload-form');
if (coverForm) document.addEventListener('paste', async e => {
  const el = document.activeElement;
  if (el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName))) return;
  // a copied picture comes as a file item (Chrome, Edge and Firefox put it in items, not always in files)
  const pic = [...(e.clipboardData?.items || [])].find(i => i.kind === 'file' && /^image\/(png|jpe?g|gif|webp)$/.test(i.type))?.getAsFile();
  if (!pic) {
    if ([...(e.clipboardData?.types || [])].some(t => t === 'Files' || t === 'text/html'))
      alert('There is no picture on the clipboard to use as the cover. Right-click the picture and choose Copy image (not Copy image address), or take a screenshot with Win+Shift+S, then press Ctrl+V here.');
    return;
  }
  e.preventDefault();
  document.querySelector('.cover').classList.add('busy');
  const fd = new FormData();
  fd.append('file', pic, 'pasted.' + (pic.type.split('/')[1] || 'png').replace('jpeg', 'jpg'));
  const r = await fetch(coverForm.action, { method: 'POST', body: fd });
  if (!r.ok) return alert('Saving the cover failed (' + r.status + ').');
  location.reload();
});
// VMs on a wide screen: one folder open at a time, its files beside the list instead of below it
const vmlist = document.querySelector('.vmlist'), wide = matchMedia('(min-width: 1280px)');
if (vmlist) {
  const folders = [...vmlist.querySelectorAll(':scope > .vmfolder')];
  const fit = () => {  // the list is at least as tall as the open folder beside it
    const open = vmlist.classList.contains('split') && folders.find(f => f.open);
    vmlist.style.minHeight = open ? open.querySelector('.vmbody').offsetHeight + 'px' : '';
  };
  const layout = () => {
    vmlist.classList.toggle('split', wide.matches && folders.length > 0);
    if (!wide.matches) return fit();
    const keep = folders.find(f => '#' + f.id === decodeURIComponent(location.hash)) || folders.find(f => f.open) || folders[0];
    folders.forEach(f => { f.open = f === keep; });
    fit();
  };
  folders.forEach(f => f.addEventListener('toggle', () => {
    if (wide.matches && f.open) folders.forEach(o => { if (o !== f) o.open = false; });
    fit();
  }));
  new ResizeObserver(fit).observe(vmlist);
  folders.forEach(f => new ResizeObserver(fit).observe(f.querySelector('.vmbody')));
  wide.addEventListener('change', layout);
  layout();
}
// VM folders: edit panel (rename, description, logins), and logins that can be shown and copied.
document.querySelectorAll('[data-editvm]').forEach(btn => btn.addEventListener('click', e => {
  e.preventDefault();  // a button in a <summary> would also open and close the folder
  const folder = btn.closest('.vmfolder'), form = folder.querySelector('.vmedit');
  folder.open = true;
  form.hidden = !form.hidden;
  if (!form.hidden) form.querySelector('input').focus();
  form.querySelector('[data-cancel]').onclick = () => { form.hidden = true; form.reset(); };
  form.querySelector('[data-addlogin]').onclick = add => {
    const row = add.target.closest('fieldset').querySelector('.loginrow:last-of-type'), copy = row.cloneNode(true);
    copy.querySelectorAll('input').forEach(i => { i.value = ''; });
    row.after(copy);
    copy.querySelector('input').focus();
  };
}));
document.querySelectorAll('[data-reveal]').forEach(btn => btn.addEventListener('click', () => {
  const code = btn.closest('.login').querySelector('.secret'), shown = btn.classList.toggle('on');
  code.textContent = shown ? code.dataset.secret : '•'.repeat(8);
  btn.title = btn.ariaLabel = shown ? 'Hide password' : 'Show password';
}));
document.querySelectorAll('[data-copy]').forEach(btn => btn.addEventListener('click', () => {
  // navigator.clipboard needs https; KM runs on plain http over the LAN, so copy through a selected text box
  const box = document.createElement('textarea');
  box.value = btn.dataset.copy;
  box.style.position = 'fixed'; box.style.opacity = '0';
  document.body.append(box);
  box.select();
  document.execCommand('copy');
  box.remove();
  const title = btn.title;
  btn.title = 'Copied';
  btn.classList.add('copied');
  setTimeout(() => { btn.title = title; btn.classList.remove('copied'); }, 1200);
}));
document.querySelectorAll('[data-newvm]').forEach(btn => btn.addEventListener('click', () => {
  const form = btn.closest('.docs').querySelector('.newvm');
  form.hidden = false;
  form.querySelector('input').focus();
  form.querySelector('[data-cancel]').onclick = () => { form.hidden = true; form.reset(); };
  form.onkeydown = e => { if (e.key === 'Escape') { form.hidden = true; form.reset(); } };
}));
document.querySelectorAll('.docs[data-upload], #resources[data-upload]').forEach(card => {
  card.addEventListener('dragover', e => {
    if (e.dataTransfer.types.includes(MOVE)) {  // out of a folder, onto the list itself
      if (!moving.some(r => r.closest('.vmfolder'))) return;
      e.preventDefault();
      return card.classList.add('dragging');
    }
    if (!e.dataTransfer.types.includes('Files')) return;
    e.preventDefault();
    card.classList.add('dragging');
  });
  card.addEventListener('dragleave', e => { if (!card.contains(e.relatedTarget)) card.classList.remove('dragging'); });
  card.addEventListener('drop', async e => {
    if (e.dataTransfer?.types.includes(MOVE)) {
      e.preventDefault();
      card.classList.remove('dragging');
      return moveTo(JSON.parse(e.dataTransfer.getData(MOVE)), '');
    }
    if (!e.dataTransfer?.files.length) return;
    e.preventDefault();
    card.classList.remove('dragging');
    const files = await droppedFiles(e.dataTransfer);
    if (files.length) uploadFiles(card, card.dataset.upload, files);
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

// A link to a VM folder (#vm-Name, e.g. from the left-hand tree) opens it.
{
  const target = location.hash ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null;
  if (target?.matches('details')) { target.open = true; target.scrollIntoView({ block: 'start' }); }
}
