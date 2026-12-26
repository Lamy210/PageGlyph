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
{
  const fileInput = $('pdf-file');
  const goBtn = $('pdf-go');
  const cancelBtn = $('pdf-cancel');
  const resumeBtn = $('pdf-resume');
  const downloadBtn = $('pdf-download');
  const statusEl = $('pdf-status');
  const progressWrap = $('pdf-progress');
  const progressBar = $('pdf-progress-bar');
  const progressText = $('pdf-progress-text');
  const jobsBody = $('pdf-jobs');

  let currentJobId = null;
  let pollTimer = null;

  fileInput.addEventListener('change', () => {
    goBtn.disabled = !fileInput.files.length;
  });

  goBtn.addEventListener('click', async () => {
    const file = fileInput.files[0];
    if (!file) return;
    goBtn.disabled = true;
    downloadBtn.hidden = true;
    resumeBtn.hidden = true;
    cancelBtn.hidden = false;
    progressWrap.hidden = false;
    progressBar.value = 0;
    progressText.textContent = 'Uploading…';
    setStatus(statusEl, '');

    const form = new FormData();
    form.append('file', file);
    form.append('sourceLang', $('pdf-source').value);
    form.append('targetLang', $('pdf-target').value);

    try {
      const res = await api('/api/v1/translate/pdf/jobs', { method: 'POST', body: form });
      const job = await res.json();
      currentJobId = job.id;
      progressText.textContent = 'Queued…';
      startPolling();
      refreshJobs();
    } catch (err) {
      setStatus(statusEl, 'Upload failed: ' + err.message, 'error');
      goBtn.disabled = false;
      cancelBtn.hidden = true;
      progressWrap.hidden = true;
    }
  });

  cancelBtn.addEventListener('click', async () => {
    if (!currentJobId) return;
    cancelBtn.disabled = true;
    try {
      await api('/api/v1/translate/pdf/jobs/' + currentJobId, { method: 'DELETE' });
    } catch (err) {
      setStatus(statusEl, 'Cancel failed: ' + err.message, 'error');
    }
    cancelBtn.disabled = false;
  });

  resumeBtn.addEventListener('click', async () => {
    if (!currentJobId) return;
    resumeBtn.disabled = true;
    cancelBtn.hidden = false;
    downloadBtn.hidden = true;
    progressWrap.hidden = false;
    progressBar.value = 0;
    progressText.textContent = 'Resuming…';
    setStatus(statusEl, '');
    try {
      await api('/api/v1/translate/pdf/jobs/' + currentJobId + '/resume', { method: 'POST' });
      startPolling();
      refreshJobs();
    } catch (err) {
      setStatus(statusEl, 'Resume failed: ' + err.message, 'error');
      resumeBtn.disabled = false;
    }
  });

  function startPolling() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(pollJob, 1500);
  }

  async function pollJob() {
    if (!currentJobId) return;
    try {
      const res = await api('/api/v1/translate/pdf/jobs/' + currentJobId);
      const job = await res.json();
      const done = job.progress?.done || 0;
      const total = job.progress?.total || 0;
      progressBar.max = total || 100;
      progressBar.value = done;
      progressText.textContent = done + ' / ' + total;

      if (job.status === 'completed') {
        stopPolling();
        setStatus(statusEl, 'Completed', 'ok');
        cancelBtn.hidden = true;
        resumeBtn.hidden = true;
        if (job.resultUrl) {
          downloadBtn.hidden = false;
          downloadBtn.onclick = () => window.open(job.resultUrl, '_blank');
        }
        goBtn.disabled = false;
      } else if (job.status === 'failed') {
        stopPolling();
        setStatus(statusEl, job.error || 'Failed', 'error');
        cancelBtn.hidden = true;
        resumeBtn.hidden = false;
        resumeBtn.disabled = false;
        goBtn.disabled = false;
      } else if (job.status === 'cancelled') {
        stopPolling();
        setStatus(statusEl, 'Cancelled', 'error');
        cancelBtn.hidden = true;
        resumeBtn.hidden = false;
        resumeBtn.disabled = false;
        goBtn.disabled = false;
      }
      refreshJobs();
    } catch (err) {
      setStatus(statusEl, 'Poll error: ' + err.message, 'error');
    }
  }

  function stopPolling() {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  }

  async function refreshJobs() {
    try {
      const res = await api('/api/v1/translate/pdf/jobs');
      const data = await res.json();
      const jobs = data.jobs || [];
      jobsBody.replaceChildren();
      for (const job of jobs) {
        const tr = document.createElement('tr');
        const status = document.createElement('td');
        status.textContent = job.status;
        if (job.status === 'completed') status.style.color = 'green';
        else if (job.status === 'failed' || job.status === 'cancelled') status.style.color = 'red';
        tr.appendChild(status);

        const name = document.createElement('td');
        name.textContent = job.sourceName || job.id.slice(0, 8);
        tr.appendChild(name);

        const prog = document.createElement('td');
        const done = job.progress?.done || 0;
        const total = job.progress?.total || 0;
        prog.textContent = total ? `${done}/${total}` : '—';
        tr.appendChild(prog);

        const created = document.createElement('td');
        created.textContent = new Date(job.created * 1000).toLocaleString();
        tr.appendChild(created);

        const actions = document.createElement('td');
        if (job.status === 'completed' && job.resultUrl) {
          const dl = document.createElement('a');
          dl.href = job.resultUrl;
          dl.textContent = 'Download';
          dl.className = 'ghost';
          dl.style.textDecoration = 'none';
          actions.appendChild(dl);
        } else if (job.status === 'failed' || job.status === 'cancelled') {
          const rb = document.createElement('button');
          rb.className = 'ghost';
          rb.textContent = 'Resume';
          rb.onclick = () => {
            currentJobId = job.id;
            resumeBtn.hidden = false;
            resumeBtn.click();
          };
          actions.appendChild(rb);
        }
        tr.appendChild(actions);
        jobsBody.appendChild(tr);
      }
    } catch { /* ignore list errors during polling */ }
  }

  // Load recent jobs on tab activation
  for (const tab of document.querySelectorAll('[role="tab"]')) {
    if (tab.dataset.tab === 'pdf') {
      tab.addEventListener('click', refreshJobs);
    }
  }
  refreshJobs();
}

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

// -- archive panel ---------------------------------------------------------

{
  const fileInput = $('archive-file');
  const goBtn = $('archive-go');
  const downloadBtn = $('archive-download');
  const statusEl = $('archive-status');
  const progressWrap = $('archive-progress');
  const progressBar = $('archive-progress-bar');
  const progressText = $('archive-progress-text');
  const compareWrap = $('archive-compare');
  const origImg = $('archive-original');
  const transImg = $('archive-translated');
  const pageLabel = $('archive-page-label');
  const prevBtn = $('archive-prev');
  const nextBtn = $('archive-next');

  let currentJobId = null;
  let pollTimer = null;
  let pages = [];
  let currentPage = 0;

  fileInput.addEventListener('change', () => {
    goBtn.disabled = !fileInput.files.length;
  });

  goBtn.addEventListener('click', async () => {
    const file = fileInput.files[0];
    if (!file) return;
    goBtn.disabled = true;
    downloadBtn.hidden = true;
    compareWrap.hidden = true;
    progressWrap.hidden = false;
    progressBar.value = 0;
    progressText.textContent = 'Uploading…';
    setStatus(statusEl, '');

    const form = new FormData();
    form.append('file', file);
    form.append('sourceLang', $('archive-source').value);
    form.append('targetLang', $('archive-target').value);

    try {
      const res = await api('/api/v1/translate/archive/jobs', { method: 'POST', body: form });
      if (!res.ok) throw new Error(await res.text());
      const job = await res.json();
      currentJobId = job.id;
      progressText.textContent = 'Queued…';
      startPolling();
    } catch (err) {
      setStatus(statusEl, 'Upload failed: ' + err.message, true);
      goBtn.disabled = false;
      progressWrap.hidden = true;
    }
  });

  function startPolling() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(pollJob, 1500);
  }

  async function pollJob() {
    if (!currentJobId) return;
    try {
      const jobRes = await api('/api/v1/translate/archive/jobs/' + currentJobId);
      const job = await jobRes.json();
      const done = job.progress?.done || 0;
      const total = job.progress?.total || 0;
      progressBar.max = total || 100;
      progressBar.value = done;
      progressText.textContent = done + ' / ' + total;

      if (job.status === 'completed' || job.status === 'partial') {
        clearInterval(pollTimer);
        pollTimer = null;
        setStatus(statusEl, job.status === 'partial' ? 'Completed with errors' : 'Completed');
        if (job.resultUrl) {
          downloadBtn.hidden = false;
          downloadBtn.onclick = () => window.open(job.resultUrl, '_blank');
        }
        if (job.pagesUrl) {
          await loadPages(job.pagesUrl);
        }
        goBtn.disabled = false;
      } else if (job.status === 'failed' || job.status === 'cancelled') {
        clearInterval(pollTimer);
        pollTimer = null;
        setStatus(statusEl, job.error || job.status, true);
        goBtn.disabled = false;
      }
    } catch (err) {
      setStatus(statusEl, 'Poll error: ' + err.message, true);
    }
  }

  async function loadPages(pagesUrl) {
    try {
      const pagesRes = await api(pagesUrl);
      const data = await pagesRes.json();
      pages = data.pages || [];
      if (pages.length > 0) {
        currentPage = 0;
        compareWrap.hidden = false;
        showPage(0);
      }
    } catch (err) {
      setStatus(statusEl, 'Could not load pages: ' + err.message, true);
    }
  }

  function showPage(idx) {
    if (idx < 0 || idx >= pages.length) return;
    currentPage = idx;
    const page = pages[idx];
    origImg.src = page.originalUrl;
    transImg.src = page.translatedUrl;
    pageLabel.textContent = 'Page ' + (idx + 1) + ' / ' + pages.length;
    prevBtn.disabled = idx === 0;
    nextBtn.disabled = idx === pages.length - 1;
  }

  prevBtn.addEventListener('click', () => showPage(currentPage - 1));
  nextBtn.addEventListener('click', () => showPage(currentPage + 1));
}
