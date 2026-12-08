(() => {
  const MODELS_STORAGE_KEY = 'valvecheck_models_v1';
  const KEYS_SESSION_KEY = 'valvecheck_session_keys_v1';
  const KEY_ENC_SECRET_SESSION_KEY = 'valvecheck_session_kek_v1';
  const COLOR_SCHEME_KEY = 'color-scheme';
  const GUIDE_SEEN_KEY = 'valvecheck_guide_seen_v1';

  const PROVIDER_META = {
    gemini: {
      name: 'Gemini',
      placeholder: 'e.g. gemini-2.5-flash',
      defaultBaseUrl: '',
      needsBaseUrl: false,
      needsKey: true,
    },
    openrouter: {
      name: 'OpenRouter',
      placeholder: 'e.g. nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free',
      defaultBaseUrl: 'https://openrouter.ai/api/v1',
      needsBaseUrl: true,
      needsKey: true,
    },
    openai: {
      name: 'OpenAI',
      placeholder: 'e.g. gpt-4o',
      defaultBaseUrl: 'https://api.openai.com/v1',
      needsBaseUrl: true,
      needsKey: true,
    },
    openai_compatible: {
      name: 'OpenAI-Compat',
      placeholder: 'e.g. deepseek-vl2 or qwen2.5-vl-72b',
      defaultBaseUrl: '',
      needsBaseUrl: true,
      needsKey: true,
    },
    local: {
      name: 'Local',
      placeholder: 'e.g. qwen3.5_2b_q8_0',
      defaultBaseUrl: 'http://localhost:8080/v1',
      needsBaseUrl: true,
      needsKey: false,
    },
  };

  const TASK_TIPS = {
    FLOW_REACHABILITY: 'Can fluid travel along directed solid pipes from source to sink while respecting closed valves?',
    ISOLATION_VALVE_ID: 'Which currently open manual valves would completely disconnect flow if closed individually?',
    VALVE_FAULT_IMPACT: 'If a specific valve is stuck closed, which downstream equipment units remain reachable?',
    SIGNAL_VS_FLUID_DISCRIMINATION: 'Distinguishes direct solid process-pipe neighbors from dashed instrumentation signal lines.',
    DIRECTED_PATH_AUDIT: 'Verifies whether a given ordered tag sequence is a valid, unblocked directed pipe path.',
  };

  const ERROR_TIPS = {
    JSON_PARSE_ERROR: 'Model output was not valid JSON or missed the required answer key.',
    VISUAL_BLINDNESS_VALVE: 'Model gave the exact same answer on both base and valve-flipped diagrams.',
    VISUAL_BLINDNESS_DIRECTION: 'Model misread directed pipe arrows or path validity.',
    SIGNAL_FLUID_CONFUSION: 'Model confused dashed instrument signal lines with fluid-carrying process pipes.',
    MULTI_HOP_REASONING_ERROR: 'Model mis-traced a multi-step pipe topology or valve cut-set.',
  };

  const state = {
    view: 'generate',
    subtab: 'overview',
    runs: [],
    activeRunName: null,
    runData: null,
    selectedOverviewModel: null,
    models: [],
    sessionKeys: {},
    streams: { run: null, eval: null },
    activeEvalJobId: null,
    runStatusBusy: false,
    evalRunning: false,
    guideSlide: 0,
    allowReload: false,
  };

  const $ = (id) => document.getElementById(id);

  function esc(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function pct(val) {
    return val === null || val === undefined ? 'N/A' : `${(val * 100).toFixed(1)}%`;
  }

  function tipHtml(text) {
    if (!text) return '';
    return `<span class="info-tip" tabindex="0" data-tip="${esc(text)}">i</span>`;
  }

  // --- Lightweight Per-Session API Key Encryption (Web Crypto AES-GCM 128-bit) ---
  const _enc = new TextEncoder();
  const _dec = new TextDecoder();
  let _cachedCryptoKey = null;

  function _bytesToB64(bytes) {
    let bin = '';
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin);
  }

  function _b64ToBytes(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  function _getSessionKeyBytes() {
    try {
      const existing = sessionStorage.getItem(KEY_ENC_SECRET_SESSION_KEY);
      if (existing) {
        const bytes = _b64ToBytes(existing);
        if (bytes.length === 16) return bytes;
      }
    } catch {
      // Ignore storage errors
    }
    const raw = new Uint8Array(16);
    if (window.crypto?.getRandomValues) {
      window.crypto.getRandomValues(raw);
    } else {
      for (let i = 0; i < raw.length; i++) raw[i] = Math.floor(Math.random() * 256);
    }
    try {
      sessionStorage.setItem(KEY_ENC_SECRET_SESSION_KEY, _bytesToB64(raw));
    } catch {
      // Ignore storage errors
    }
    return raw;
  }

  async function _getAesKey() {
    if (_cachedCryptoKey) return _cachedCryptoKey;
    const raw = _getSessionKeyBytes();
    _cachedCryptoKey = await window.crypto.subtle.importKey('raw', raw, { name: 'AES-GCM' }, false, ['encrypt', 'decrypt']);
    return _cachedCryptoKey;
  }

  function _xorWithMask(data, keyBytes, ivBytes) {
    const out = new Uint8Array(data.length);
    for (let i = 0; i < data.length; i++) {
      out[i] = data[i] ^ keyBytes[i % keyBytes.length] ^ ivBytes[i % ivBytes.length];
    }
    return out;
  }

  async function encryptApiKey(plaintext) {
    const clean = (plaintext || '').trim();
    if (!clean) return null;
    const iv = new Uint8Array(12);
    if (window.crypto?.getRandomValues) {
      window.crypto.getRandomValues(iv);
    } else {
      for (let i = 0; i < iv.length; i++) iv[i] = Math.floor(Math.random() * 256);
    }
    const data = _enc.encode(clean);
    if (window.crypto?.subtle) {
      const key = await _getAesKey();
      const ctBuf = await window.crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, data);
      return { v: 1, alg: 'AES-GCM', iv: _bytesToB64(iv), ct: _bytesToB64(new Uint8Array(ctBuf)) };
    }
    const masked = _xorWithMask(data, _getSessionKeyBytes(), iv);
    return { v: 1, alg: 'XOR-B64', iv: _bytesToB64(iv), ct: _bytesToB64(masked) };
  }

  async function decryptApiKey(entry) {
    if (!entry) return '';
    if (typeof entry === 'string') return entry.trim();
    if (typeof entry !== 'object' || !entry.ct || !entry.iv) return '';
    try {
      const iv = _b64ToBytes(entry.iv);
      const ct = _b64ToBytes(entry.ct);
      if (entry.alg === 'AES-GCM' && window.crypto?.subtle) {
        const key = await _getAesKey();
        const ptBuf = await window.crypto.subtle.decrypt({ name: 'AES-GCM', iv }, key, ct);
        return _dec.decode(ptBuf).trim();
      }
      if (entry.alg === 'XOR-B64') {
        const pt = _xorWithMask(ct, _getSessionKeyBytes(), iv);
        return _dec.decode(pt).trim();
      }
    } catch {
      return '';
    }
    return '';
  }

  function hasStoredApiKey(entry) {
    if (!entry) return false;
    if (typeof entry === 'string') return Boolean(entry.trim());
    return Boolean(typeof entry === 'object' && entry.ct && entry.iv);
  }

  function loadSavedModels() {
    try {
      const raw = localStorage.getItem(MODELS_STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      state.models = Array.isArray(parsed) ? parsed : [];
    } catch {
      state.models = [];
    }
    try {
      const rawKeys = sessionStorage.getItem(KEYS_SESSION_KEY);
      const parsedKeys = rawKeys ? JSON.parse(rawKeys) : {};
      state.sessionKeys = parsedKeys && typeof parsedKeys === 'object' ? parsedKeys : {};
    } catch {
      state.sessionKeys = {};
    }
    // Transparently upgrade any legacy plaintext keys in sessionStorage to encrypted envelopes
    const legacyIds = Object.keys(state.sessionKeys).filter((k) => typeof state.sessionKeys[k] === 'string');
    if (legacyIds.length) {
      Promise.all(
        legacyIds.map(async (k) => {
          const enc = await encryptApiKey(state.sessionKeys[k]);
          if (enc) state.sessionKeys[k] = enc;
          else delete state.sessionKeys[k];
        })
      ).then(() => persistModels());
    }
  }

  function persistModels() {
    localStorage.setItem(MODELS_STORAGE_KEY, JSON.stringify(state.models));
    sessionStorage.setItem(KEYS_SESSION_KEY, JSON.stringify(state.sessionKeys));
  }

  function modelKeyStatus(m) {
    const hasSession = hasStoredApiKey(state.sessionKeys[m.id]);
    if (m.provider === 'local') {
      return { ok: true, label: 'Local', cls: 'bg-slate-100 text-slate-600' };
    }
    if (hasSession) {
      return { ok: true, label: 'Key set', cls: 'bg-emerald-100 text-emerald-800' };
    }
    return { ok: false, label: 'Key required', cls: 'bg-amber-100 text-amber-800' };
  }

  function showRunStatus(msg, badge, pctWidth, busy = true) {
    state.runStatusBusy = busy;
    $('gen-status').classList.remove('hidden');
    if (msg !== null && msg !== undefined) $('gen-status-msg').textContent = msg;
    if (badge !== null && badge !== undefined) $('gen-status-badge').textContent = badge;
    if (pctWidth !== null && pctWidth !== undefined) $('gen-progress-bar').style.width = `${pctWidth}%`;
  }

  function setView(viewName) {
    state.view = viewName;
    for (const v of ['generate', 'evaluate', 'viewer']) {
      $(`view-${v}`).classList.toggle('hidden', v !== viewName);
    }
    document.querySelectorAll('.nav-tab').forEach((btn) => {
      const active = btn.dataset.view === viewName;
      btn.classList.toggle('bg-white', active);
      btn.classList.toggle('text-pipe', active);
      btn.classList.toggle('shadow-sm', active);
      btn.classList.toggle('text-slate-600', !active);
    });
  }

  function setSubtab(tab) {
    state.subtab = tab;
    for (const t of ['overview', 'pairs', 'tasks']) {
      $(`subtab-${t}`).classList.toggle('hidden', t !== tab);
    }
    document.querySelectorAll('.sub-tab').forEach((btn) => {
      const active = btn.dataset.subtab === tab;
      btn.classList.toggle('bg-pipe', active);
      btn.classList.toggle('text-white', active);
      btn.classList.toggle('text-slate-600', !active);
    });
  }

  function openZoom(url, title) {
    if (!url) return;
    $('zoom-img').src = url;
    $('zoom-title').textContent = title || 'Preview';
    $('zoom-dialog').showModal();
  }

  // --- Color Scheme (Dark Mode) Toggle ---
  function getColorSchemeMeta() {
    return document.querySelector('meta[name="color-scheme"]');
  }

  function getSystemScheme() {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  function getStoredScheme() {
    try {
      const val = localStorage.getItem(COLOR_SCHEME_KEY);
      return val === 'light' || val === 'dark' ? val : null;
    } catch {
      return null;
    }
  }

  function applyColorScheme(stored) {
    const meta = getColorSchemeMeta();
    if (!meta) return;
    meta.content = stored === 'light' || stored === 'dark' ? stored : 'light dark';
  }

  function toggleColorScheme() {
    const stored = getStoredScheme();
    const system = getSystemScheme();
    const rendered = stored || system;
    const target = rendered === 'dark' ? 'light' : 'dark';
    const nextStored = target === system ? null : target;
    try {
      if (nextStored) localStorage.setItem(COLOR_SCHEME_KEY, nextStored);
      else localStorage.removeItem(COLOR_SCHEME_KEY);
    } catch {
      // Apply in-memory even if storage is blocked
    }
    applyColorScheme(nextStored);
  }

  // --- 3-Slide Quick Start Guide ---
  const GUIDE_SLIDE_COUNT = 3;

  function markGuideSeen() {
    try {
      localStorage.setItem(GUIDE_SEEN_KEY, '1');
    } catch {
      // Ignore storage errors
    }
  }

  function hasSeenGuide() {
    try {
      return localStorage.getItem(GUIDE_SEEN_KEY) === '1';
    } catch {
      return false;
    }
  }

  function renderGuideSlide(index) {
    const clamped = Math.max(0, Math.min(GUIDE_SLIDE_COUNT - 1, index));
    state.guideSlide = clamped;
    document.querySelectorAll('[data-guide-slide]').forEach((el) => {
      const inactive = Number(el.dataset.guideSlide) !== clamped;
      el.classList.toggle('guide-slide-inactive', inactive);
      el.toggleAttribute('inert', inactive);
      el.setAttribute('aria-hidden', inactive ? 'true' : 'false');
    });
    document.querySelectorAll('[data-guide-dot]').forEach((dot) => {
      const active = Number(dot.dataset.guideDot) === clamped;
      dot.classList.toggle('bg-pipe', active);
      dot.classList.toggle('bg-slate-300', !active);
      dot.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    $('guide-step-badge').textContent = `${clamped + 1} / ${GUIDE_SLIDE_COUNT}`;
    $('guide-prev').disabled = clamped === 0;
    $('guide-next').textContent = clamped === GUIDE_SLIDE_COUNT - 1 ? 'Get Started' : 'Next';
  }

  function openGuide(slide = 0) {
    renderGuideSlide(slide);
    const dlg = $('guide-dialog');
    if (!dlg.open) dlg.showModal();
  }

  // --- Custom Reload Warning Dialog (only shown while a job is running) ---
  function isProcessOngoing() {
    return Boolean(state.evalRunning || state.runStatusBusy || state.streams.run || state.streams.eval);
  }

  function openReloadWarning() {
    const dlg = $('reload-warning-dialog');
    const stayBtn = $('reload-stay-btn');
    if (!dlg.open) dlg.showModal();
    stayBtn.focus();
  }

  // --- Model Manager Modal & List ---
  function updateModelDialogFields(preserveBaseUrl = false) {
    const prov = $('model-provider').value;
    const meta = PROVIDER_META[prov] || PROVIDER_META.openai_compatible;
    $('model-id-input').placeholder = meta.placeholder;
    $('model-baseurl-wrap').classList.toggle('hidden', !meta.needsBaseUrl);
    $('model-base-url').required = prov === 'openai_compatible';
    if (!preserveBaseUrl) {
      $('model-base-url').value = meta.defaultBaseUrl;
    }
    const badge = $('model-env-badge');
    $('model-api-key').required = meta.needsKey;
    if (!meta.needsKey) {
      badge.textContent = 'Optional for local';
      badge.className = 'text-[11px] font-medium text-slate-500';
      $('model-api-key').placeholder = 'Optional for local server';
    } else {
      badge.textContent = 'Required';
      badge.className = 'text-[11px] font-medium text-signal';
      $('model-api-key').placeholder = 'Enter your API key (session only)';
    }
  }

  async function openModelDialog(editId = null) {
    const form = $('model-form');
    form.reset();
    $('model-api-key').classList.add('secret-mask');
    if (editId) {
      const m = state.models.find((x) => x.id === editId);
      if (!m) return;
      $('model-dialog-title').textContent = 'Edit Model';
      $('model-edit-id').value = m.id;
      $('model-provider').value = m.provider;
      $('model-id-input').value = m.model_id;
      $('model-base-url').value = m.base_url || '';
      $('model-label-input').value = m.label && m.label !== m.model_id ? m.label : '';
      $('model-api-key').value = await decryptApiKey(state.sessionKeys[m.id]);
      updateModelDialogFields(true);
    } else {
      $('model-dialog-title').textContent = 'Add Model';
      $('model-edit-id').value = '';
      $('model-provider').value = 'gemini';
      updateModelDialogFields(false);
    }
    $('model-dialog').showModal();
  }

  async function handleSaveModel(e) {
    e.preventDefault();
    const editId = $('model-edit-id').value.trim();
    const provider = $('model-provider').value;
    const model_id = $('model-id-input').value.trim();
    if (!model_id) return;
    const meta = PROVIDER_META[provider] || PROVIDER_META.openai_compatible;
    const base_url = meta.needsBaseUrl ? $('model-base-url').value.trim() || meta.defaultBaseUrl : '';
    const label = $('model-label-input').value.trim() || model_id;
    const apiKey = $('model-api-key').value.trim();
    const encryptedKey = apiKey ? await encryptApiKey(apiKey) : null;

    if (editId) {
      const idx = state.models.findIndex((m) => m.id === editId);
      if (idx !== -1) {
        state.models[idx] = { ...state.models[idx], provider, model_id, base_url, label };
        if (encryptedKey) state.sessionKeys[editId] = encryptedKey;
        else delete state.sessionKeys[editId];
      }
    } else {
      const id = `m_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
      state.models.push({ id, provider, model_id, base_url, label, selected: true });
      if (encryptedKey) state.sessionKeys[id] = encryptedKey;
    }

    persistModels();
    $('model-dialog').close();
    renderModelsList();
    if ($('eval-plan-dialog').open) renderEvalPlanModal();
  }

  function renderModelsList() {
    const host = $('models-list');
    const selectedCount = state.models.filter((m) => m.selected).length;
    $('models-selected-count').textContent = `${selectedCount} of ${state.models.length} model${state.models.length === 1 ? '' : 's'} selected`;
    $('open-eval-plan-btn').disabled = state.evalRunning || !state.activeRunName || state.models.length === 0;

    if (!state.models.length) {
      host.innerHTML = `
        <div class="rounded-lg border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">
          No models configured yet. Click <strong>+ Add Model</strong> to configure Gemini, OpenRouter, OpenAI, or local models.
        </div>`;
      return;
    }

    host.innerHTML = state.models
      .map((m) => {
        const meta = PROVIDER_META[m.provider] || { name: m.provider };
        const ks = modelKeyStatus(m);
        return `
          <div class="flex flex-wrap items-center justify-between gap-3 rounded-lg border ${m.selected ? 'border-signal/40 bg-sky-50/30' : 'border-slate-200 bg-white'} px-3.5 py-2.5">
            <label class="flex items-center gap-3 cursor-pointer min-w-0 flex-1">
              <input type="checkbox" data-toggle-model="${esc(m.id)}" ${m.selected ? 'checked' : ''}
                class="rounded border-slate-300 text-signal focus:ring-signal" />
              <div class="min-w-0">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="text-sm font-medium text-slate-900 truncate">${esc(m.label || m.model_id)}</span>
                  <span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[11px] font-medium">${esc(meta.name)}</span>
                  <span class="px-1.5 py-0.5 rounded text-[11px] font-medium ${ks.cls}">${ks.label}</span>
                </div>
                <div class="text-xs font-mono text-slate-500 truncate">
                  ${esc(m.model_id)}${m.base_url ? ` · ${esc(m.base_url)}` : ''}
                </div>
              </div>
            </label>
            <div class="flex items-center gap-1">
              <button type="button" data-edit-model="${esc(m.id)}" title="Edit model" aria-label="Edit model"
                class="p-1.5 rounded-md text-slate-400 hover:bg-slate-100 hover:text-pipe transition-colors">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24" aria-hidden="true">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M16.862 4.487l1.687-1.688a1.875 1.875 0 112.652 2.652L6.832 19.82a4.5 4.5 0 01-1.897 1.13l-2.685.8.8-2.685a4.5 4.5 0 011.13-1.897L16.863 4.487z" />
                </svg>
              </button>
              <button type="button" data-del-model="${esc(m.id)}" title="Remove model" aria-label="Remove model"
                class="p-1.5 rounded-md text-slate-400 hover:bg-rose-50 hover:text-rose-600 transition-colors">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24" aria-hidden="true">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 01-2.244 2.077H8.084a2.25 2.25 0 01-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 00-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 013.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 00-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 00-7.5 0" />
                </svg>
              </button>
            </div>
          </div>`;
      })
      .join('');
  }

  // --- Pre-Run Evaluation Plan Modal ---
  function renderEvalPlanModal() {
    const d = state.runData;
    if (!d) return;
    const tiers = [...new Set((d.diagrams || []).map((x) => x.tier))];
    $('plan-dataset-subtitle').textContent = `${d.run_name} · ${tiers.join(', ')} · ${d.total_diagrams} diagrams · ${d.total_tasks} tasks`;

    const listEl = $('plan-models-list');
    let order = 0;
    listEl.innerHTML = state.models
      .map((m) => {
        const meta = PROVIDER_META[m.provider] || { name: m.provider };
        const ks = modelKeyStatus(m);
        if (m.selected) order += 1;
        return `
          <label class="flex items-center justify-between gap-2 rounded-lg border ${m.selected ? 'border-signal/40 bg-sky-50/40' : 'border-slate-200 bg-white'} px-3 py-2 cursor-pointer text-xs">
            <div class="flex items-center gap-2.5 min-w-0">
              <input type="checkbox" data-plan-toggle="${esc(m.id)}" ${m.selected ? 'checked' : ''}
                class="rounded border-slate-300 text-signal focus:ring-signal" />
              <span class="font-mono text-slate-400 w-4">${m.selected ? `${order}.` : '–'}</span>
              <span class="font-medium text-slate-800 truncate">${esc(m.label || m.model_id)}</span>
              <span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[11px]">${esc(meta.name)}</span>
            </div>
            <span class="px-1.5 py-0.5 rounded text-[11px] font-medium ${ks.cls}">${ks.label}</span>
          </label>`;
      })
      .join('');

    updatePlanSummary();
  }

  function updatePlanSummary() {
    const d = state.runData;
    const selected = state.models.filter((m) => m.selected);
    const blind = $('plan-blind').checked;
    const maxCallsRaw = $('plan-max-calls').value.trim();
    const modes = blind ? 2 : 1;
    const perModel = (d?.total_tasks || 0) * modes;
    const totalEvals = selected.length * perModel;
    const missingKeys = selected.filter((m) => !modelKeyStatus(m).ok);

    $('plan-start-btn').disabled = selected.length === 0 || !d || missingKeys.length > 0;

    const seq = selected.length
      ? selected.map((m) => esc(m.label || m.model_id)).join(' → ') + ' → Report & Charts'
      : 'Select at least one model above.';

    $('plan-summary-box').innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-2 font-medium text-slate-800">
        <span>Execution Plan</span>
        <span class="font-mono text-pipe">${selected.length} model${selected.length === 1 ? '' : 's'} × ${d?.total_tasks || 0} tasks × ${modes} mode${modes > 1 ? 's' : ''} = ${totalEvals} evals</span>
      </div>
      <div class="text-slate-600"><strong>Order:</strong> ${seq}</div>
      <div class="text-slate-500">
        Modes: <strong>${blind ? 'Multimodal + Text-Only Blind' : 'Multimodal only'}</strong>
        ${maxCallsRaw !== '' ? ` · Live cap: <strong>${esc(maxCallsRaw)}</strong>` : ''}
      </div>
      <div class="text-slate-500">Cached task responses in <code class="font-mono">database.sqlite</code> are reused automatically.</div>
      ${
        missingKeys.length
          ? `<div class="text-rose-700 font-medium pt-1">Missing API key for: ${missingKeys.map((m) => esc(m.label || m.model_id)).join(', ')}. Edit the model to enter your key before running.</div>`
          : ''
      }`;
  }

  // --- Dataset Loading ---
  async function loadRuns(preferRun = null) {
    let data;
    try {
      const res = await fetch('/api/runs', { cache: 'no-store' });
      if (!res.ok) return;
      data = await res.json();
    } catch {
      return;
    }
    state.runs = data.runs || [];

    const sel = $('run-select');
    if (!state.runs.length) {
      sel.innerHTML = '<option value="">No runs yet</option>';
      state.activeRunName = null;
      state.runData = null;
      renderAll();
      return;
    }

    sel.innerHTML = state.runs
      .map((r) => {
        const tag = r.has_eval ? ` · ${r.models.length} model${r.models.length === 1 ? '' : 's'}` : '';
        return `<option value="${esc(r.run_name)}">${esc(r.run_name)} (${r.total_tasks} tasks${tag})</option>`;
      })
      .join('');

    const target =
      (preferRun && state.runs.some((r) => r.run_name === preferRun) && preferRun) ||
      (state.activeRunName && state.runs.some((r) => r.run_name === state.activeRunName) && state.activeRunName) ||
      state.runs[0].run_name;

    sel.value = target;
    await loadRunData(target);
  }

  async function loadRunData(runName) {
    if (!runName) return;
    state.activeRunName = runName;
    try {
      const res = await fetch(`/api/run/${encodeURIComponent(runName)}`, { cache: 'no-store' });
      if (!res.ok) return;
      state.runData = await res.json();
    } catch {
      return;
    }
    state.selectedOverviewModel = null;
    renderAll();
  }

  function renderAll() {
    renderModelsList();
    renderGeneratePreview();
    renderOverview();
    renderPairs();
    renderTasks();
    const meta = $('viewer-run-meta');
    if (state.runData) {
      meta.textContent = `${state.runData.run_name} · ${state.runData.total_diagrams} diagrams · ${state.runData.total_tasks} tasks`;
    } else {
      meta.textContent = '';
    }
  }

  function renderGeneratePreview() {
    const host = $('gen-preview');
    const d = state.runData;
    if (!d) {
      host.innerHTML = `
        <div class="bg-white rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">
          Click <strong>+ Generate</strong> in the header to create a synthetic P&amp;ID dataset.
        </div>`;
      return;
    }

    const baseDiagrams = d.diagrams.filter((x) => x.role === 'base');
    host.innerHTML = baseDiagrams
      .map((b) => {
        const edit = d.diagrams.find((x) => x.role === 'edit' && x.counterfactual?.base_diagram_id === b.diagram_id);
        const eq = b.achieved_knobs?.equipment_count ?? '-';
        const cr = b.achieved_knobs?.crossing_count ?? '-';
        return `
          <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div class="flex items-center gap-2">
                <span class="px-2 py-0.5 rounded bg-pipe text-white font-semibold">${esc(b.tier)}</span>
                <span class="font-mono font-medium text-slate-800">${esc(b.diagram_id)}</span>
                <span class="text-slate-500">${esc(b.family)}</span>
              </div>
              <span class="text-slate-500">${eq} equipment · ${cr} crossings</span>
            </div>
            <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div class="border border-slate-200 rounded-lg p-2 bg-slate-50">
                <div class="text-[11px] font-medium text-slate-500 mb-1.5">Base Diagram</div>
                <img src="${esc(b.png_url)}" alt="${esc(b.diagram_id)}"
                  class="diagram-thumb w-full rounded bg-white border border-slate-100"
                  data-zoom-url="${esc(b.png_url)}" data-zoom-title="${esc(b.diagram_id)} (Base)" />
              </div>
              ${
                edit
                  ? `<div class="border border-slate-200 rounded-lg p-2 bg-slate-50">
                      <div class="text-[11px] font-medium text-slate-500 mb-1.5">Counterfactual Edit · ${esc(edit.counterfactual?.description || '')}</div>
                      <img src="${esc(edit.png_url)}" alt="${esc(edit.diagram_id)}"
                        class="diagram-thumb w-full rounded bg-white border border-slate-100"
                        data-zoom-url="${esc(edit.png_url)}" data-zoom-title="${esc(edit.diagram_id)} (Edit)" />
                    </div>`
                  : ''
              }
            </div>
          </div>`;
      })
      .join('');
  }

  function renderOverview() {
    const host = $('subtab-overview');
    const d = state.runData;
    if (!d) {
      host.innerHTML = `<div class="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">Select or generate a dataset run first.</div>`;
      return;
    }

    const ev = d.eval || {};
    const models = ev.summary?.models || [];
    if (!ev.has_results || !models.length) {
      host.innerHTML = `
        <div class="bg-white rounded-xl border border-slate-200 p-8 text-center space-y-3">
          <p class="text-sm text-slate-600">No evaluation results yet for <span class="font-mono font-medium">${esc(d.run_name)}</span>.</p>
          <button id="empty-go-eval" type="button" class="px-4 py-2 rounded-lg bg-pipe text-white text-sm font-medium hover:bg-signal">
            Configure &amp; Evaluate Models →
          </button>
        </div>`;
      $('empty-go-eval')?.addEventListener('click', () => setView('evaluate'));
      return;
    }

    const perModel = ev.summary.per_model;
    const sortedModels = [...models].sort((a, b) => (perModel[b]?.overall_acc ?? -1) - (perModel[a]?.overall_acc ?? -1));
    if (!state.selectedOverviewModel || !perModel[state.selectedOverviewModel]) {
      state.selectedOverviewModel = sortedModels[0];
    }

    const activeModel = state.selectedOverviewModel;
    const primary = perModel[activeModel];
    const vg = primary.visual_gain;
    const vgStr = vg === null || vg === undefined ? 'N/A' : `${vg >= 0 ? '+' : ''}${(vg * 100).toFixed(1)}%`;

    const modelPills = sortedModels.length > 1
      ? `<div class="flex flex-wrap items-center gap-1.5 text-xs">
          <span class="text-slate-500 mr-1">KPI Focus:</span>
          ${sortedModels
            .map(
              (m) => `<button type="button" data-kpi-model="${esc(m)}"
                class="px-2.5 py-1 rounded-full font-mono transition-colors ${m === activeModel ? 'bg-pipe text-white' : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-100'}">${esc(m)}</button>`
            )
            .join('')}
        </div>`
      : '';

    const kpis = [
      { label: 'Overall Acc', value: pct(primary.overall_acc), tone: 'text-pipe', tip: 'Mean primary score across all multimodal tasks.' },
      { label: 'CFS', value: pct(primary.cfs), tone: (primary.cfs ?? 0) >= 0.5 ? 'text-emerald-700' : 'text-pipe', tip: 'Counterfactual Flip Sensitivity: % of paired diagrams where both base and edited states are answered correctly.' },
      { label: 'Stubbornness', value: pct(primary.stubbornness_rate), tone: (primary.stubbornness_rate ?? 0) > 0.5 ? 'text-rose-700' : 'text-pipe', tip: '% of counterfactual pairs where the model gives the exact same answer despite the valve flipping.' },
      { label: 'Visual Gain', value: vgStr, tone: vg !== null && vg !== undefined ? (vg > 0 ? 'text-emerald-700' : vg < 0 ? 'text-rose-700' : 'text-pipe') : 'text-pipe', tip: 'Multimodal accuracy minus Text-Only Blind accuracy. Positive means the model uses the image.' },
      { label: 'JSON Compliance', value: pct(primary.json_compliance), tone: 'text-pipe', tip: '% of responses returning valid JSON matching the requested schema.' },
    ]
      .map(
        (k) => `
        <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <div class="flex items-center gap-1.5 text-xs text-slate-500">
            <span>${k.label}</span>
            ${tipHtml(k.tip)}
          </div>
          <div class="text-2xl font-semibold ${k.tone} mt-1">${k.value}</div>
        </div>`
      )
      .join('');

    const rows = sortedModels
      .map((m, idx) => {
        const s = perModel[m];
        const bt = s.by_tier || {};
        const gain = s.visual_gain === null || s.visual_gain === undefined
          ? 'N/A'
          : `${s.visual_gain >= 0 ? '+' : ''}${(s.visual_gain * 100).toFixed(1)}%`;
        const isSelected = m === activeModel;
        return `
          <tr data-kpi-model="${esc(m)}" class="border-t border-slate-100 cursor-pointer transition-colors ${isSelected ? 'bg-sky-50/50' : 'hover:bg-slate-50'}">
            <td class="py-2.5 pr-3 font-mono text-xs text-slate-800 whitespace-nowrap">
              ${idx === 0 && sortedModels.length > 1 ? '<span class="inline-block w-1.5 h-1.5 rounded-full bg-emerald-500 mr-1.5 align-middle"></span>' : ''}${esc(m)}
            </td>
            <td class="py-2.5 px-2 font-semibold text-pipe">${pct(s.overall_acc)}</td>
            <td class="py-2.5 px-2 text-slate-700">${pct(bt.EASY)}</td>
            <td class="py-2.5 px-2 text-slate-700">${pct(bt.MEDIUM)}</td>
            <td class="py-2.5 px-2 text-slate-700">${pct(bt.HARD)}</td>
            <td class="py-2.5 px-2">${pct(s.cfs)}</td>
            <td class="py-2.5 px-2">${pct(s.stubbornness_rate)}</td>
            <td class="py-2.5 px-2">${pct(s.blind_acc)}</td>
            <td class="py-2.5 px-2">${gain}</td>
            <td class="py-2.5 pl-2">${pct(s.json_compliance)}</td>
          </tr>`;
      })
      .join('');

    const chartsHtml = (ev.charts || [])
      .map(
        (c) => `
        <div class="bg-white rounded-xl border border-slate-200 p-3 shadow-sm">
          <img src="${esc(c.url)}" alt="${esc(c.name)}"
            class="diagram-thumb w-full rounded"
            data-zoom-url="${esc(c.url)}" data-zoom-title="${esc(c.name)}" />
        </div>`
      )
      .join('');

    host.innerHTML = `
      ${modelPills}
      <div class="grid grid-cols-2 sm:grid-cols-5 gap-3">${kpis}</div>
      <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm overflow-x-auto">
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-semibold uppercase tracking-wider text-slate-500">Model &amp; Tier Comparison Leaderboard</span>
          <span class="text-[11px] text-slate-400">${sortedModels.length} model${sortedModels.length === 1 ? '' : 's'}</span>
        </div>
        <table class="w-full text-left text-sm">
          <thead class="text-xs text-slate-500">
            <tr>
              <th class="pb-2 pr-3">Model</th>
              <th class="pb-2 px-2">Overall</th>
              <th class="pb-2 px-2">Easy</th>
              <th class="pb-2 px-2">Medium</th>
              <th class="pb-2 px-2">Hard</th>
              <th class="pb-2 px-2">CFS</th>
              <th class="pb-2 px-2">Stubborn</th>
              <th class="pb-2 px-2">Blind</th>
              <th class="pb-2 px-2">Gain</th>
              <th class="pb-2 pl-2">JSON</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
      ${chartsHtml ? `<div class="grid grid-cols-1 md:grid-cols-2 gap-4">${chartsHtml}</div>` : ''}`;
  }

  function bboxStyle(pair) {
    const vb = pair.viewBox;
    const box = pair.edit_bbox_viewbox;
    if (!vb || vb.length < 4 || !box || box.length < 4) return '';
    const [vx, vy, vw, vh] = vb;
    const [bx, by, bw, bh] = box;
    const pad = 10;
    const left = (((bx - pad) - vx) / vw) * 100;
    const top = (((by - pad) - vy) / vh) * 100;
    const width = ((bw + pad * 2) / vw) * 100;
    const height = ((bh + pad * 2) / vh) * 100;
    return `<div class="cf-highlight-box" style="left:${left.toFixed(2)}%;top:${top.toFixed(2)}%;width:${width.toFixed(2)}%;height:${height.toFixed(2)}%"></div>`;
  }

  function renderPairs() {
    const host = $('subtab-pairs');
    const pairs = state.runData?.pairs || [];
    if (!pairs.length) {
      host.innerHTML = `<div class="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">No counterfactual pairs in this run.</div>`;
      return;
    }

    host.innerHTML = pairs
      .map((p) => {
        const hl = bboxStyle(p);
        const modelRows = (p.models || [])
          .map((m) => {
            const badge = m.cfs_pass
              ? '<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-100 text-emerald-800">CFS PASS</span>'
              : m.stubborn
                ? '<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-rose-100 text-rose-800">STUBBORN</span>'
                : '<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-800">FAIL</span>';
            return `
              <div class="flex flex-wrap items-center justify-between gap-2 text-xs bg-slate-50 rounded-lg px-3 py-2 border border-slate-200">
                <span class="font-mono font-medium text-slate-800">${esc(m.model_id)}</span>
                <div class="flex items-center gap-3">
                  <span>Base: <code class="font-mono">${esc(JSON.stringify(m.base?.parsed_json ?? null))}</code></span>
                  <span>Edit: <code class="font-mono">${esc(JSON.stringify(m.edit?.parsed_json ?? null))}</code></span>
                  ${badge}
                </div>
              </div>`;
          })
          .join('');

        return `
          <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2 text-xs">
                <span class="px-2 py-0.5 rounded bg-pipe text-white font-semibold">${esc(p.tier)}</span>
                <span class="font-medium text-slate-800">${esc(p.description || p.edit_type)}</span>
              </div>
              <span class="font-mono text-xs text-slate-500">${esc(p.pair_id)}</span>
            </div>
            <p class="text-xs text-slate-600">${esc(p.question)}</p>
            <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div class="space-y-1.5">
                <div class="flex items-center justify-between text-xs">
                  <span class="font-medium text-slate-700">Base</span>
                  <span class="font-mono text-slate-500">Expected: ${esc(JSON.stringify(p.base.ground_truth))}</span>
                </div>
                <div class="relative border border-slate-200 rounded-lg overflow-hidden bg-white">
                  <img src="${esc(p.base.image_url)}" alt="Base diagram" class="diagram-thumb w-full block"
                    data-zoom-url="${esc(p.base.image_url)}" data-zoom-title="${esc(p.base.diagram_id)} (Base)" />
                  ${hl}
                </div>
              </div>
              <div class="space-y-1.5">
                <div class="flex items-center justify-between text-xs">
                  <span class="font-medium text-slate-700">Edit</span>
                  <span class="font-mono text-slate-500">Expected: ${esc(JSON.stringify(p.edit.ground_truth))}</span>
                </div>
                <div class="relative border border-slate-200 rounded-lg overflow-hidden bg-white">
                  <img src="${esc(p.edit.image_url)}" alt="Edit diagram" class="diagram-thumb w-full block"
                    data-zoom-url="${esc(p.edit.image_url)}" data-zoom-title="${esc(p.edit.diagram_id)} (Edit)" />
                  ${hl}
                </div>
              </div>
            </div>
            ${modelRows ? `<div class="space-y-1.5 pt-1">${modelRows}</div>` : ''}
          </div>`;
      })
      .join('');
  }

  function renderTasks() {
    const list = $('tasks-list');
    const summaryEl = $('tasks-summary-card');
    const modelSel = $('filter-model');
    const d = state.runData;
    if (!d) {
      list.innerHTML = '';
      summaryEl.classList.add('hidden');
      modelSel.classList.add('hidden');
      $('tasks-count-label').textContent = '';
      return;
    }

    const mmResults = (d.eval?.results || []).filter((r) => r.prompt_mode === 'multimodal');
    const evalModels = [...new Set(mmResults.map((r) => r.model_id))].sort();
    const prevModelVal = modelSel.value;
    if (evalModels.length > 1) {
      modelSel.classList.remove('hidden');
      modelSel.innerHTML =
        '<option value="">All Models (Compare)</option>' +
        evalModels.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join('');
      if (evalModels.includes(prevModelVal)) modelSel.value = prevModelVal;
    } else {
      modelSel.classList.add('hidden');
      modelSel.value = '';
    }

    const modelF = evalModels.length === 1 ? evalModels[0] : modelSel.value;
    const tierF = $('filter-tier').value;
    const typeF = $('filter-type').value;
    const statusF = $('filter-status').value;

    // Group multimodal eval results by task_id -> array of results
    const evalsByTask = new Map();
    for (const r of mmResults) {
      if (modelF && r.model_id !== modelF) continue;
      if (!evalsByTask.has(r.task_id)) evalsByTask.set(r.task_id, []);
      evalsByTask.get(r.task_id).push(r);
    }

    const allTasks = d.tasks || [];
    const totalTasks = allTasks.length;
    let passedCount = 0;
    let failedCount = 0;
    if (modelF || evalModels.length <= 1) {
      for (const t of allTasks) {
        const ev = (evalsByTask.get(t.task_id) || [])[0];
        if (ev) {
          if (ev.primary_score >= 1.0) passedCount += 1;
          else failedCount += 1;
        }
      }
      summaryEl.classList.remove('hidden');
      if (passedCount + failedCount > 0) {
        summaryEl.innerHTML = `
          ${modelF ? `<span class="font-mono text-slate-500">${esc(modelF)}</span><span class="text-slate-300">|</span>` : ''}
          <span class="font-medium text-emerald-700">${passedCount} passed</span>
          <span class="text-slate-300">·</span>
          <span class="font-medium text-rose-700">${failedCount} failed</span>
          <span class="text-slate-300">·</span>
          <span class="text-slate-600">${totalTasks} total tasks</span>`;
      } else {
        summaryEl.innerHTML = `<span class="text-slate-500">0 evaluated · ${totalTasks} total tasks</span>`;
      }
    } else {
      // Multi-model summary line
      const perModelSummary = evalModels
        .map((m) => {
          const rows = mmResults.filter((r) => r.model_id === m);
          const p = rows.filter((r) => r.primary_score >= 1.0).length;
          const f = rows.length - p;
          return `<span class="inline-flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded px-2 py-0.5">
            <span class="font-mono text-slate-700">${esc(m)}</span>
            <span class="text-emerald-700 font-medium">${p} pass</span>
            <span class="text-rose-700 font-medium">${f} fail</span>
          </span>`;
        })
        .join('');
      summaryEl.classList.remove('hidden');
      summaryEl.innerHTML = `${perModelSummary}<span class="text-slate-500 ml-auto">${totalTasks} total tasks</span>`;
    }

    const filtered = allTasks.filter((t) => {
      if (tierF && t.difficulty_tier !== tierF) return false;
      if (typeF && t.task_type !== typeF) return false;
      const evs = evalsByTask.get(t.task_id) || [];
      if (statusF === 'pass' && !evs.some((r) => r.primary_score >= 1.0)) return false;
      if (statusF === 'fail' && !evs.some((r) => r.primary_score < 1.0)) return false;
      return true;
    });

    $('tasks-count-label').textContent = `${filtered.length} / ${totalTasks} shown`;

    if (!filtered.length) {
      list.innerHTML = `<div class="bg-white rounded-xl border border-slate-200 p-6 text-center text-sm text-slate-500">No matching tasks.</div>`;
      return;
    }

    const compareMulti = !modelF && evalModels.length > 1;
    list.innerHTML = filtered
      .map((t) => {
        const evs = evalsByTask.get(t.task_id) || [];
        let cardTone = 'bg-white border-slate-200';
        let statusTag = '';
        let answersHtml = '';

        if (!compareMulti) {
          const ev = evs[0];
          if (ev) {
            if (ev.primary_score >= 1.0) {
              cardTone = 'bg-emerald-100/75 border-emerald-300';
            } else {
              cardTone = 'bg-rose-100/75 border-rose-300';
              if (ev.error_category) {
                statusTag = `<span class="inline-flex items-center gap-1 text-[11px] font-medium text-rose-800"><span>${esc(ev.error_category)}</span>${tipHtml(ERROR_TIPS[ev.error_category])}</span>`;
              }
            }
          }
          answersHtml = `
            <div class="flex flex-wrap items-center gap-4 text-xs text-slate-700">
              <span>Expected Answer: <code class="font-mono font-semibold text-slate-900 bg-white/90 border border-slate-200 px-1.5 py-0.5 rounded">${esc(JSON.stringify(t.ground_truth))}</code></span>
              ${ev ? `<span>Model Answer: <code class="font-mono font-semibold text-slate-900 bg-white/90 border border-slate-200 px-1.5 py-0.5 rounded">${esc(JSON.stringify(ev.parsed_json))}</code> <span class="text-slate-500">(${(ev.latency_ms / 1000).toFixed(2)}s)</span></span>` : ''}
            </div>`;
        } else {
          const allPass = evs.length > 0 && evs.every((r) => r.primary_score >= 1.0);
          const allFail = evs.length > 0 && evs.every((r) => r.primary_score < 1.0);
          if (allPass) cardTone = 'bg-emerald-100/55 border-emerald-300';
          else if (allFail) cardTone = 'bg-rose-100/55 border-rose-300';

          const modelRows = evs
            .map((ev) => {
              const rowCls = ev.primary_score >= 1.0
                ? 'bg-emerald-100/85 border-emerald-300'
                : 'bg-rose-100/85 border-rose-300';
              const errTag = ev.primary_score < 1.0 && ev.error_category
                ? `<span class="inline-flex items-center gap-1 text-[11px] font-medium text-rose-800"><span>${esc(ev.error_category)}</span>${tipHtml(ERROR_TIPS[ev.error_category])}</span>`
                : '';
              return `
                <div class="flex flex-wrap items-center justify-between gap-2 rounded-lg border ${rowCls} px-2.5 py-1.5 text-xs">
                  <span class="font-mono font-medium text-slate-900">${esc(ev.model_id)}</span>
                  <div class="flex flex-wrap items-center gap-2">
                    <span class="text-slate-800">Model Answer: <code class="font-mono font-semibold text-slate-900 bg-white/90 px-1.5 py-0.5 rounded">${esc(JSON.stringify(ev.parsed_json))}</code></span>
                    <span class="text-slate-500">${(ev.latency_ms / 1000).toFixed(2)}s</span>
                    ${errTag}
                  </div>
                </div>`;
            })
            .join('');

          answersHtml = `
            <div class="text-xs text-slate-600">
              Expected Answer: <code class="font-mono font-semibold text-slate-900 bg-white/80 border border-slate-200/70 px-1.5 py-0.5 rounded">${esc(JSON.stringify(t.ground_truth))}</code>
            </div>
            ${modelRows ? `<div class="space-y-1.5 pt-0.5">${modelRows}</div>` : ''}`;
        }

        return `
          <div class="${cardTone} rounded-xl border p-3.5 shadow-sm flex flex-col gap-2">
            <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div class="flex items-center gap-2">
                <span class="px-1.5 py-0.5 rounded bg-white/80 border border-slate-200/70 text-slate-700 font-semibold">${esc(t.difficulty_tier)}</span>
                <span class="inline-flex items-center gap-1 font-medium text-signal">
                  <span>${esc(t.task_type)}</span>
                  ${tipHtml(TASK_TIPS[t.task_type])}
                </span>
                <span class="font-mono text-slate-400">${esc(t.task_id)}</span>
              </div>
              <div class="flex items-center gap-2">
                ${statusTag}
                ${
                  t.image_url
                    ? `<button type="button" title="Inspect diagram" aria-label="Inspect diagram"
                        class="p-1 rounded-md text-slate-400 hover:bg-white hover:text-signal transition-colors"
                        data-zoom-url="${esc(t.image_url)}" data-zoom-title="${esc(t.diagram_id)}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24" aria-hidden="true">
                          <path stroke-linecap="round" stroke-linejoin="round" d="M21 21l-5.197-5.197m0 0A7.5 7.5 0 105.196 5.196a7.5 7.5 0 0010.607 10.607zM10.5 7.5v6m3-3h-6" />
                        </svg>
                      </button>`
                    : ''
                }
              </div>
            </div>
            <p class="text-xs text-slate-700">${esc(t.question)}</p>
            ${answersHtml}
          </div>`;
      })
      .join('');
  }

  function makeJobNotFoundError(jobId, initialJob = null, notFoundPayload = null) {
    const startBoot = initialJob?.server_boot_id || null;
    const startMachine = initialJob?.fly_machine_id || null;
    const nowBoot = notFoundPayload?.server_boot_id || null;
    const nowMachine = notFoundPayload?.fly_machine_id || null;
    const uptimeS = notFoundPayload?.uptime_s;

    let message =
      'The server no longer has this running job in memory (the container may have restarted or routed to another instance).';
    let userAction =
      'Already-completed tasks are cached in database.sqlite — click Review & Restart Evaluation to resume.';
    const diagParts = [`GET /api/jobs/${jobId} returned 404`];

    if (startMachine && nowMachine && startMachine !== nowMachine) {
      message = `Request was routed to a different Fly machine (${nowMachine} instead of ${startMachine}).`;
      userAction = 'Scale to 1 machine ("fly scale count 1 -a valvecheck") and restart the evaluation.';
    } else if (startBoot && nowBoot && startBoot !== nowBoot) {
      message = `The ValveCheck server process restarted mid-run (boot ${startBoot} → ${nowBoot}, current uptime ${uptimeS ?? '?'}s).`;
      userAction =
        'Check "fly logs -a valvecheck" for OOM/SIGTERM details. Already-completed tasks are cached — restart the evaluation to continue.';
    }
    if (startBoot || nowBoot || startMachine || nowMachine) {
      diagParts.push(
        `start=(boot:${startBoot || '-'}, machine:${startMachine || '-'})`,
        `now=(boot:${nowBoot || '-'}, machine:${nowMachine || '-'}, uptime:${uptimeS ?? '-'}s)`
      );
    }

    return {
      status: 'failed',
      error: message,
      error_info: {
        code: 'JOB_NOT_FOUND',
        http_status: 404,
        title: startBoot && nowBoot && startBoot !== nowBoot ? 'Server Restarted Mid-Run' : 'Job Session Not Found',
        message,
        user_action: userAction,
        raw_error: diagParts.join(' | '),
      },
    };
  }

  // --- Proxy-Proof Job Watcher (short-lived HTTP polling with Fly machine pinning) ---
  function watchJob(jobOrId, onUpdate, onDone, slot = 'run') {
    const initialJob = jobOrId && typeof jobOrId === 'object' ? jobOrId : null;
    const jobId = initialJob ? initialJob.job_id : String(jobOrId);
    const flyMachineId = initialJob?.fly_machine_id || null;

    if (state.streams[slot]) {
      state.streams[slot].close();
      state.streams[slot] = null;
    }

    let closed = false;
    let pollTimer = null;

    const handle = {
      close() {
        closed = true;
        if (pollTimer) {
          clearTimeout(pollTimer);
          pollTimer = null;
        }
      },
    };
    state.streams[slot] = handle;

    const finish = (job) => {
      if (closed) return;
      handle.close();
      if (state.streams[slot] === handle) state.streams[slot] = null;
      onDone(job);
    };

    const headers = flyMachineId ? { 'fly-force-instance-id': flyMachineId } : {};
    let failures = 0;

    const pollOnce = async () => {
      if (closed) return;
      try {
        const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`, {
          cache: 'no-store',
          headers,
        });
        if (res.ok) {
          failures = 0;
          const job = await res.json();
          if (closed) return;
          onUpdate(job);
          if (job.status !== 'running') {
            finish(job);
            return;
          }
        } else if (res.status === 404) {
          let payload = null;
          try {
            payload = await res.json();
          } catch {
            payload = null;
          }
          finish(makeJobNotFoundError(jobId, initialJob, payload));
          return;
        } else {
          failures += 1;
        }
      } catch {
        failures += 1;
      }

      if (failures >= 10) {
        finish({
          status: 'failed',
          error: 'Lost connection to the ValveCheck server while tracking job progress.',
          error_info: {
            code: 'STREAM_DISCONNECTED',
            title: 'Connection Interrupted',
            message: 'Lost connection to the ValveCheck server while tracking progress.',
            user_action: 'Make sure the ValveCheck server is running, then restart the operation.',
            raw_error: 'Job status polling failed 10 consecutive times.',
          },
        });
        return;
      }
      pollTimer = setTimeout(pollOnce, 750);
    };

    pollTimer = setTimeout(pollOnce, 150);
  }

  // --- Handlers ---
  async function handleGenerate(e) {
    e.preventDefault();
    const seed = parseInt($('gen-seed').value, 10);
    const tier = $('gen-tier').value;
    $('generate-dialog').close();
    $('gen-submit-btn').disabled = true;
    $('open-generate-btn').disabled = true;
    showRunStatus('Starting generation...', 'Running', 10, true);

    let res;
    let job;
    try {
      res = await fetch('/api/jobs/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ seed, tier }),
      });
      job = await res.json();
    } catch (err) {
      showRunStatus(err?.message || 'Could not reach ValveCheck server', 'Error', 0, false);
      $('gen-submit-btn').disabled = false;
      $('open-generate-btn').disabled = false;
      return;
    }
    if (!res.ok) {
      showRunStatus(job.error || 'Failed to start generation', 'Error', 0, false);
      $('gen-submit-btn').disabled = false;
      $('open-generate-btn').disabled = false;
      return;
    }

    watchJob(
      job,
      (j) => {
        const cur = j.progress?.current || 0;
        const tot = j.progress?.total || 1;
        showRunStatus(j.progress?.message || 'Generating...', 'Running', Math.max(10, Math.round((cur / tot) * 100)), true);
      },
      async (j) => {
        $('gen-submit-btn').disabled = false;
        $('open-generate-btn').disabled = false;
        if (j.status === 'completed') {
          const r = j.result;
          showRunStatus(
            `Generated ${r.run_name}: ${r.total_diagrams} diagrams, ${r.total_tasks} tasks (${r.elapsed_s}s)`,
            'Ready',
            100,
            false
          );
          await loadRuns(r.run_name);
          setView('generate');
        } else {
          showRunStatus(j.error || 'Generation failed', 'Failed', 100, false);
        }
      },
      'run'
    );
  }

  async function handleValidate() {
    if (!state.activeRunName) return;
    $('validate-btn').disabled = true;
    showRunStatus(`Validating ${state.activeRunName}...`, 'Auditing', 20, true);

    let res;
    let job;
    try {
      res = await fetch('/api/jobs/validate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ run_name: state.activeRunName }),
      });
      job = await res.json();
    } catch (err) {
      showRunStatus(err?.message || 'Could not reach ValveCheck server', 'Error', 0, false);
      $('validate-btn').disabled = false;
      return;
    }
    if (!res.ok) {
      showRunStatus(job.error || 'Validation failed', 'Error', 0, false);
      $('validate-btn').disabled = false;
      return;
    }

    watchJob(
      job,
      (j) => {
        const cur = j.progress?.current || 0;
        const tot = j.progress?.total || 1;
        showRunStatus(j.progress?.message || 'Validating...', 'Auditing', Math.max(15, Math.round((cur / tot) * 100)), true);
      },
      (j) => {
        $('validate-btn').disabled = false;
        if (j.status === 'completed') {
          const r = j.result;
          const ok = r.failed === 0;
          showRunStatus(
            ok
              ? `Audit passed: ${r.passed}/${r.total_checked} bundles verified (${r.elapsed_s}s)`
              : `Audit failed: ${r.failed}/${r.total_checked} bundles had issues`,
            ok ? 'PASS' : 'FAIL',
            100,
            false
          );
        } else {
          showRunStatus(j.error || 'Validation error', 'Failed', 100, false);
        }
      },
      'run'
    );
  }

  let lastFailedModelId = null;

  function showEvalError(errorInfo, fallbackError) {
    const box = $('eval-error-box');
    const info = errorInfo && typeof errorInfo === 'object' ? errorInfo : {};
    const title = info.title || 'Evaluation Stopped';
    const codeParts = [];
    if (info.code) codeParts.push(info.code);
    if (info.http_status) codeParts.push(`HTTP ${info.http_status}`);
    const badgeText = codeParts.join(' · ') || 'ERROR';
    const message = info.message || fallbackError || 'The evaluation could not be completed.';
    const action = info.user_action || 'Verify your credentials, Base URL, and Model ID, then restart the evaluation.';
    const raw = info.raw_error || fallbackError || message;

    $('eval-error-title').textContent = title;
    $('eval-error-code').textContent = badgeText;
    $('eval-error-message').textContent = message;
    $('eval-error-action').textContent = action;
    $('eval-error-raw').textContent = raw;

    const matchedModel = info.model_id
      ? state.models.find((m) => m.model_id === info.model_id && (!info.provider || m.provider === info.provider)) ||
        state.models.find((m) => m.model_id === info.model_id)
      : state.models.find((m) => m.selected);
    lastFailedModelId = matchedModel ? matchedModel.id : null;
    $('eval-fix-model-btn').classList.toggle('hidden', !lastFailedModelId);

    $('eval-progress-bar').classList.remove('bg-signal', 'bg-emerald-600');
    $('eval-progress-bar').classList.add('bg-rose-500');
    $('eval-done-cta').classList.add('hidden');
    box.classList.remove('hidden');
  }

  function clearEvalError() {
    $('eval-error-box').classList.add('hidden');
    $('eval-progress-bar').classList.remove('bg-rose-500', 'bg-emerald-600');
    $('eval-progress-bar').classList.add('bg-signal');
    lastFailedModelId = null;
  }

  async function handleStartEvaluation(e) {
    e.preventDefault();
    if (!state.activeRunName) return;
    const selectedModels = state.models.filter((m) => m.selected);
    if (!selectedModels.length) return;

    const payloadModels = await Promise.all(
      selectedModels.map(async (m) => ({
        provider: m.provider,
        model_id: m.model_id,
        base_url: m.base_url || null,
        api_key: (await decryptApiKey(state.sessionKeys[m.id])) || null,
      }))
    );

    const maxRaw = $('plan-max-calls').value.trim();
    const body = {
      run_name: state.activeRunName,
      models: payloadModels,
      include_blind_baseline: $('plan-blind').checked,
      retry: $('plan-retry').checked,
      rpm: parseInt($('plan-rpm').value || '14', 10),
      temperature: parseFloat($('plan-temp').value || '0'),
      max_output_tokens: parseInt($('plan-max-tokens').value || '32768', 10),
      max_calls: maxRaw === '' ? null : parseInt(maxRaw, 10),
    };

    $('eval-plan-dialog').close();
    state.evalRunning = true;
    state.activeEvalJobId = null;
    renderModelsList();
    clearEvalError();
    $('eval-status').classList.remove('hidden');
    $('eval-done-cta').classList.add('hidden');
    $('stop-eval-btn').classList.add('hidden');
    $('stop-eval-btn').disabled = false;
    $('stop-eval-btn').querySelector('span').textContent = 'Stop Evaluation';
    $('eval-log').innerHTML = '';
    $('eval-status-msg').textContent = `Starting evaluation across ${selectedModels.length} model(s) on ${state.activeRunName}...`;
    $('eval-thinking-badge').textContent = '';
    $('eval-progress-bar').style.width = '5%';

    let res;
    let job;
    try {
      res = await fetch('/api/jobs/evaluate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      job = await res.json();
    } catch (err) {
      const msg = err?.message || 'Could not reach the ValveCheck server.';
      $('eval-status-msg').textContent = 'Evaluation stopped: server unreachable';
      showEvalError(
        {
          code: 'SERVER_UNREACHABLE',
          title: 'Could Not Reach ValveCheck Server',
          message: msg,
          user_action: 'Check that the ValveCheck server is running and restart the evaluation.',
          raw_error: String(err),
        },
        msg
      );
      state.evalRunning = false;
      renderModelsList();
      return;
    }
    if (!res.ok) {
      const errMsg = job.error || 'Invalid evaluation configuration';
      $('eval-status-msg').textContent = `Evaluation stopped: ${errMsg}`;
      showEvalError(
        {
          code: 'INVALID_CONFIG',
          http_status: res.status,
          title: 'Invalid Model or Credentials Configuration',
          message: errMsg,
          user_action: 'Edit the model configuration (API key, Base URL, or Model ID) and restart the evaluation.',
          raw_error: errMsg,
        },
        errMsg
      );
      state.evalRunning = false;
      renderModelsList();
      return;
    }

    state.activeEvalJobId = job.job_id;
    state.activeEvalFlyMachineId = job.fly_machine_id || null;
    $('stop-eval-btn').classList.remove('hidden');

    watchJob(
      job,
      (j) => {
        const cur = j.progress?.current || 0;
        const tot = j.progress?.total || 1;
        const think = j.progress?.thinking_chars || 0;
        $('eval-status-msg').textContent = j.progress?.message || 'Evaluating...';
        $('eval-thinking-badge').textContent = think > 0 ? `thinking: ${think} chars` : '';
        $('eval-progress-bar').style.width = `${Math.max(5, Math.round((cur / tot) * 100))}%`;
        const logEl = $('eval-log');
        logEl.innerHTML = (j.events || [])
          .slice(-20)
          .map((ev) => {
            const cls =
              ev.type === 'error'
                ? 'text-rose-400'
                : ev.type === 'warn'
                  ? 'text-amber-300'
                  : ev.type === 'success'
                    ? 'text-emerald-400'
                    : 'text-slate-300';
            return `<div class="${cls}">${esc(ev.message)}</div>`;
          })
          .join('');
        logEl.scrollTop = logEl.scrollHeight;
      },
      async (j) => {
        state.evalRunning = false;
        state.activeEvalJobId = null;
        state.activeEvalFlyMachineId = null;
        $('stop-eval-btn').classList.add('hidden');
        $('eval-thinking-badge').textContent = '';
        if (j.status === 'completed') {
          const r = j.result;
          clearEvalError();
          $('eval-status-msg').textContent = `Completed ${r.completed}/${r.total_planned} across ${(r.models || []).length} model(s) in ${r.elapsed_s}s`;
          $('eval-progress-bar').style.width = '100%';
          $('eval-progress-bar').classList.remove('bg-signal');
          $('eval-progress-bar').classList.add('bg-emerald-600');
          $('eval-done-cta').classList.remove('hidden');
          await loadRuns(r.run_name);
        } else {
          const title = j.error_info?.title || 'Evaluation stopped';
          $('eval-status-msg').textContent = `Stopped: ${title}`;
          showEvalError(j.error_info, j.error);
          renderModelsList();
        }
      },
      'eval'
    );
  }

  // --- Event Wiring ---
  document.querySelectorAll('.nav-tab').forEach((btn) =>
    btn.addEventListener('click', () => setView(btn.dataset.view))
  );
  document.querySelectorAll('.sub-tab').forEach((btn) =>
    btn.addEventListener('click', () => setSubtab(btn.dataset.subtab))
  );
  $('run-select').addEventListener('change', (e) => loadRunData(e.target.value));
  $('refresh-btn').addEventListener('click', () => loadRuns(state.activeRunName));
  $('random-seed-btn').addEventListener('click', () => {
    $('gen-seed').value = Math.floor(Math.random() * 900) + 10;
  });
  $('generate-form').addEventListener('submit', handleGenerate);
  $('validate-btn').addEventListener('click', handleValidate);

  // Model manager events
  $('open-add-model-btn').addEventListener('click', () => openModelDialog(null));
  $('plan-add-model-btn').addEventListener('click', () => openModelDialog(null));
  $('model-provider').addEventListener('change', () => updateModelDialogFields(false));
  $('toggle-key-btn').addEventListener('click', () => {
    $('model-api-key').classList.toggle('secret-mask');
  });
  $('model-form').addEventListener('submit', handleSaveModel);

  $('models-list').addEventListener('change', (e) => {
    const chk = e.target.closest('[data-toggle-model]');
    if (!chk) return;
    const m = state.models.find((x) => x.id === chk.dataset.toggleModel);
    if (m) {
      m.selected = chk.checked;
      persistModels();
      renderModelsList();
    }
  });
  $('models-list').addEventListener('click', (e) => {
    const editBtn = e.target.closest('[data-edit-model]');
    if (editBtn) {
      openModelDialog(editBtn.dataset.editModel);
      return;
    }
    const delBtn = e.target.closest('[data-del-model]');
    if (delBtn) {
      const id = delBtn.dataset.delModel;
      state.models = state.models.filter((x) => x.id !== id);
      delete state.sessionKeys[id];
      persistModels();
      renderModelsList();
    }
  });

  // Pre-run plan modal events
  $('open-eval-plan-btn').addEventListener('click', () => {
    if (!state.activeRunName) return;
    renderEvalPlanModal();
    $('eval-plan-dialog').showModal();
  });
  $('plan-models-list').addEventListener('change', (e) => {
    const chk = e.target.closest('[data-plan-toggle]');
    if (!chk) return;
    const m = state.models.find((x) => x.id === chk.dataset.planToggle);
    if (m) {
      m.selected = chk.checked;
      persistModels();
      renderModelsList();
      renderEvalPlanModal();
    }
  });
  for (const pid of ['plan-blind', 'plan-retry', 'plan-max-calls', 'plan-rpm', 'plan-temp', 'plan-max-tokens']) {
    $(pid).addEventListener('input', updatePlanSummary);
    $(pid).addEventListener('change', updatePlanSummary);
  }
  $('eval-plan-form').addEventListener('submit', handleStartEvaluation);

  $('go-viewer-btn').addEventListener('click', () => {
    setView('viewer');
    setSubtab('overview');
  });
  $('eval-fix-model-btn').addEventListener('click', () => {
    if (lastFailedModelId) openModelDialog(lastFailedModelId);
  });
  $('eval-restart-btn').addEventListener('click', () => {
    if (!state.activeRunName) return;
    renderEvalPlanModal();
    $('eval-plan-dialog').showModal();
  });
  $('stop-eval-btn').addEventListener('click', async () => {
    const jobId = state.activeEvalJobId;
    if (!jobId) return;
    const btn = $('stop-eval-btn');
    btn.disabled = true;
    btn.querySelector('span').textContent = 'Stopping...';
    try {
      const headers = state.activeEvalFlyMachineId
        ? { 'fly-force-instance-id': state.activeEvalFlyMachineId }
        : {};
      await fetch(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST', headers });
    } catch {
      btn.disabled = false;
      btn.querySelector('span').textContent = 'Stop Evaluation';
    }
  });
  for (const fid of ['filter-model', 'filter-tier', 'filter-type', 'filter-status']) {
    $(fid).addEventListener('change', renderTasks);
  }

  // Modal close + feature-detected light-dismiss fallback (when `closedby` is unsupported)
  for (const [dlgId, closeIds] of [
    ['generate-dialog', ['generate-close', 'generate-cancel']],
    ['model-dialog', ['model-close', 'model-cancel']],
    ['eval-plan-dialog', ['plan-close', 'plan-cancel']],
    ['zoom-dialog', ['zoom-close']],
    ['guide-dialog', ['guide-close']],
  ]) {
    const dlg = $(dlgId);
    for (const cid of closeIds) {
      $(cid).addEventListener('click', () => dlg.close());
    }
  }
  if (!('closedBy' in HTMLDialogElement.prototype)) {
    const isOutside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dlg of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dlg.addEventListener('pointerdown', (e) => {
        pressedOutside = isOutside(e, dlg);
      });
      dlg.addEventListener('pointerup', (e) => {
        if (pressedOutside && isOutside(e, dlg)) dlg.close();
      });
    }
  }

  $('open-generate-btn').addEventListener('click', () => $('generate-dialog').showModal());
  $('theme-toggle-btn').addEventListener('click', toggleColorScheme);
  window.addEventListener('storage', (e) => {
    if (e.key === COLOR_SCHEME_KEY) applyColorScheme(e.newValue);
  });

  // Guide modal events
  $('open-guide-btn').addEventListener('click', () => openGuide(0));
  $('guide-prev').addEventListener('click', () => renderGuideSlide(state.guideSlide - 1));
  $('guide-next').addEventListener('click', () => {
    if (state.guideSlide >= GUIDE_SLIDE_COUNT - 1) {
      $('guide-dialog').close();
    } else {
      renderGuideSlide(state.guideSlide + 1);
    }
  });
  document.querySelectorAll('[data-guide-dot]').forEach((dot) => {
    dot.addEventListener('click', () => renderGuideSlide(Number(dot.dataset.guideDot)));
  });
  $('guide-dialog').addEventListener('close', markGuideSeen);
  $('guide-dialog').addEventListener('keydown', (e) => {
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      if (state.guideSlide < GUIDE_SLIDE_COUNT - 1) renderGuideSlide(state.guideSlide + 1);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      if (state.guideSlide > 0) renderGuideSlide(state.guideSlide - 1);
    }
  });

  // Custom reload warning dialog & unload protection (only when a process is ongoing)
  $('reload-stay-btn').addEventListener('click', () => $('reload-warning-dialog').close());
  $('reload-confirm-btn').addEventListener('click', () => {
    state.allowReload = true;
    $('reload-warning-dialog').close();
    window.location.reload();
  });
  window.addEventListener('keydown', (e) => {
    if (!isProcessOngoing()) return;
    const isReloadKey = e.key === 'F5' || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'r');
    if (!isReloadKey) return;
    e.preventDefault();
    openReloadWarning();
  });
  window.addEventListener('beforeunload', (e) => {
    if (state.allowReload || !isProcessOngoing()) return;
    e.preventDefault();
    e.returnValue = '';
  });

  // Global delegation: zoom, KPI model focus, outside-click dismiss of run status
  document.addEventListener('click', (e) => {
    const statusEl = $('gen-status');
    const runCard = $('dataset-run-card');
    if (
      statusEl &&
      !statusEl.classList.contains('hidden') &&
      !state.runStatusBusy &&
      runCard &&
      !runCard.contains(e.target)
    ) {
      statusEl.classList.add('hidden');
    }
    const kpiTrigger = e.target.closest('[data-kpi-model]');
    if (kpiTrigger) {
      state.selectedOverviewModel = kpiTrigger.dataset.kpiModel;
      renderOverview();
      return;
    }
    const trigger = e.target.closest('[data-zoom-url]');
    if (trigger) {
      openZoom(trigger.dataset.zoomUrl, trigger.dataset.zoomTitle);
    }
  });

  // Boot
  applyColorScheme(getStoredScheme());
  loadSavedModels();
  setView('generate');
  setSubtab('overview');
  loadRuns();

  if (!hasSeenGuide()) {
    openGuide(0);
  }
})();
