/* PageGlyph workbench: no framework, no external network requests. */
const $ = (id) => document.getElementById(id);
let currentImage = null;

for (const tab of document.querySelectorAll('[role="tab"]')) {
  tab.addEventListener('click', () => {
    for (const other of document.querySelectorAll('[role="tab"]')) {
      other.setAttribute('aria-selected', String(other === tab));
    }
    for (const panel of document.querySelectorAll('.panel')) {
      panel.classList.toggle('active', panel.id === `panel-${tab.dataset.tab}`);
    }
  });
}

function setStatus(id, text, kind = '') {
  const el = $(id);
  el.textContent = text;
  el.className = `status ${kind}`;
}

function setBusy(button, busy, label) {
  button.disabled = busy;
  if (busy) {
    button.dataset.label = button.textContent;
    button.innerHTML = `<span class="spinner"></span> ${label || 'Working…'}`;
  } else if (button.dataset.label) {
    button.textContent = button.dataset.label;
  }
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      message = body.error?.message || body.detail || message;
    } catch { /* not JSON */ }
    throw new Error(message);
  }
  return response;
}

async function loadStatus() {
  try {
    const response = await api('/api/v1/health');
    const health = await response.json();
    $('server-badge').textContent = `${health.translation} · ${health.ocr} · v${health.version}`;
  } catch {
    $('server-badge').textContent = 'server unavailable';
  }
  try {
    const response = await api('/api/v1/config');
    const config = await response.json();
    $('settings-config').textContent = JSON.stringify(config, null, 2);
    const base = `${location.protocol}//${location.host}`;
    $('server-url').textContent = base;
  } catch (error) {
    $('settings-config').textContent = String(error);
  }
  refreshCache();
}

async function refreshCache() {
  try {
    const response = await api('/api/v1/cache/stats');
    const stats = await response.json();
    const el = $('settings-config');
    el.dataset.cache = JSON.stringify(stats);
  } catch { /* ignore */ }
}

$('cache-refresh').addEventListener('click', async () => {
  setStatus('pdf-status', '');
  await refreshCache();
  await loadStatus();
});
$('cache-clear').addEventListener('click', async () => {
  if (!confirm('Clear the local OCR and translation cache?')) return;
  await api('/api/v1/cache/clear', { method: 'POST' });
  await loadStatus();
});

// -- image ---------------------------------------------------------------
$('drop').addEventListener('click', () => $('image-file').click());
$('image-file').addEventListener('change', () => {
  const file = $('image-file').files[0];
  if (file) loadImage(file);
});
for (const event of ['dragover', 'dragenter']) {
  $('drop').addEventListener(event, (e) => { e.preventDefault(); $('drop').classList.add('over'); });
}
for (const event of ['dragleave', 'drop']) {
  $('drop').addEventListener(event, (e) => { e.preventDefault(); $('drop').classList.remove('over'); });
}
$('drop').addEventListener('drop', (e) => {
  const file = e.dataTransfer.files[0];
  if (file) loadImage(file);
});

function loadImage(file) {
  if (!file.type.startsWith('image/')) return;
  currentImage = file;
  const url = URL.createObjectURL(file);
  $('image-original').src = url;
  $('image-compare').hidden = false;
  $('image-result').removeAttribute('src');
  $('image-go').disabled = false;
  $('image-boxes-card').hidden = true;
  $('image-download').hidden = true;
  setStatus('image-status', `${file.name} · ${(file.size / 1024).toFixed(0)} KB`);
}

$('image-go').addEventListener('click', async () => {
  if (!currentImage) return;
  const button = $('image-go');
  setBusy(button, true, 'Translating…');
  setStatus('image-status', 'Running OCR, translation and typesetting locally…');
  const body = new FormData();
  body.append('image', currentImage);
  body.append('sourceLang', $('image-source').value);
  body.append('targetLang', $('image-target').value);
  try {
    const started = performance.now();
    const response = await api('/api/v1/translate/image', { method: 'POST', body });
    const result = await response.json();
    const elapsed = result.elapsedMs || (performance.now() - started);
    const src = `data:${result.mediaType || 'image/jpeg'};base64,${result.image}`;
    $('image-result').src = src;
    $('image-download').hidden = false;
    $('image-download').onclick = () => {
      const link = document.createElement('a');
      link.href = src;
      link.download = `pageglyph-${currentImage.name.replace(/\.[^.]+$/, '')}.jpg`;
      link.click();
    };
    const boxes = result.imgMap?.boxes || [];
    const tbody = $('image-boxes');
    tbody.innerHTML = '';
    for (const box of boxes) {
      const tr = document.createElement('tr');
      const geometry = box.geometry || {};
      tr.innerHTML = `<td></td><td></td><td>${geometry.X ?? ''},${geometry.Y ?? ''} ${geometry.width ?? ''}×${geometry.height ?? ''}</td>`;
      tr.children[0].textContent = box.text;
      tr.children[1].textContent = box.target;
      tbody.appendChild(tr);
    }
    $('image-boxes-card').hidden = boxes.length === 0;
    setStatus('image-status', `Done in ${Math.round(elapsed)} ms · ${boxes.length} text regions · ${result.engine}`, 'ok');
  } catch (error) {
    setStatus('image-status', String(error.message || error), 'error');
  } finally {
    setBusy(button, false);
  }
});

// -- text ----------------------------------------------------------------
$('text-go').addEventListener('click', async () => {
  const value = $('text-input').value.trim();
  if (!value) return;
  const button = $('text-go');
  setBusy(button, true, 'Translating…');
  setStatus('text-status', '');
  const texts = value.split(/\n{2,}/).map((s) => s.trim()).filter(Boolean);
  try {
    const response = await api('/api/v1/translate/text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        texts,
        sourceLang: $('text-source').value,
        targetLang: $('text-target').value,
      }),
    });
    const result = await response.json();
    $('text-output').value = result.translations.join('\n\n');
    setStatus('text-status', `${result.engine} · ${result.model}${result.cached ? ' · cache' : ''}`, 'ok');
  } catch (error) {
    setStatus('text-status', String(error.message || error), 'error');
  } finally {
    setBusy(button, false);
  }
});

// -- PDF -----------------------------------------------------------------
$('pdf-go').addEventListener('click', async () => {
  const file = $('pdf-file').files[0];
  if (!file) { setStatus('pdf-status', 'Choose a PDF first', 'error'); return; }
  const button = $('pdf-go');
  setBusy(button, true, 'Translating pages…');
  setStatus('pdf-status', 'This can take a while for scanned documents.');
  const body = new FormData();
  body.append('file', file);
  body.append('sourceLang', $('pdf-source').value);
  body.append('targetLang', $('pdf-target').value);
  try {
    const response = await api('/api/v1/translate/pdf', { method: 'POST', body });
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'pageglyph-translated.pdf';
    link.textContent = 'Download translated PDF';
    link.className = 'primary';
    const holder = $('pdf-status');
    holder.replaceChildren(link);
    const pages = response.headers.get('X-PageGlyph-Pages') || '?';
    const extra = document.createTextNode(` ${pages} pages translated. `);
    holder.prepend(extra);
  } catch (error) {
    setStatus('pdf-status', String(error.message || error), 'error');
  } finally {
    setBusy(button, false);
  }
});

loadStatus();

// -- diagnostics ----------------------------------------------------------
$('diag-go').addEventListener('click', async () => {
  const file = $('diag-file').files[0];
  if (!file) { setStatus('diag-status', 'Choose an image first', 'error'); return; }
  const button = $('diag-go');
  setBusy(button, true, 'Inspecting…');
  setStatus('diag-status', 'Running OCR and translation…');
  const body = new FormData();
  body.append('image', file);
  body.append('sourceLang', $('diag-source').value);
  body.append('targetLang', $('diag-target').value);
  body.append('translate', $('diag-translate').checked ? 'true' : 'false');
  body.append('annotate', $('diag-annotate').checked ? 'true' : 'false');
  try {
    const response = await api('/api/v1/diagnostics/image', { method: 'POST', body });
    const result = await response.json();
    setStatus(
      'diag-status',
      `${result.engine || 'OCR-only'} · ${result.model || ''} · ${result.cached ? 'cache' : 'fresh'} · ${Math.round(result.timings?.ocr_ms || 0)} ms OCR · ${Math.round(result.timings?.translate_ms || 0)} ms MT · ${Math.round(result.timings?.render_ms || 0)} ms render`,
      'ok'
    );
    $('diag-timings').hidden = false;
    $('diag-timings').textContent = JSON.stringify(result.timings || {}, null, 2);
    if (result.annotated) {
      $('diag-image').src = `data:${result.annotatedMediaType || 'image/jpeg'};base64,${result.annotated}`;
      $('diag-image-wrap').hidden = false;
    } else {
      $('diag-image-wrap').hidden = true;
    }
    const ocrBody = $('diag-ocr');
    ocrBody.innerHTML = '';
    for (const line of result.ocr || []) {
      const tr = document.createElement('tr');
      const values = [line.text, String(line.confidence), line.direction, `${line.geometry?.X ?? ''},${line.geometry?.Y ?? ''} ${line.geometry?.width ?? ''}×${line.geometry?.height ?? ''}`];
      for (const value of values) {
        const td = document.createElement('td');
        td.textContent = value;
        tr.appendChild(td);
      }
      ocrBody.appendChild(tr);
    }
    $('diag-ocr-card').hidden = !(result.ocr || []).length;
    const groupBody = $('diag-groups');
    groupBody.innerHTML = '';
    for (const group of result.groups || []) {
      const tr = document.createElement('tr');
      const geometry = group.geometry || {};
      const values = [group.text, group.target || '', `${geometry.X ?? ''},${geometry.Y ?? ''} ${geometry.width ?? ''}×${geometry.height ?? ''}`];
      for (const value of values) {
        const td = document.createElement('td');
        td.textContent = value;
        tr.appendChild(td);
      }
      groupBody.appendChild(tr);
    }
    $('diag-group-card').hidden = !(result.groups || []).length;
  } catch (error) {
    setStatus('diag-status', String(error.message || error), 'error');
  } finally {
    setBusy(button, false);
  }
});
