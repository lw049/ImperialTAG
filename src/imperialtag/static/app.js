/* ==========================================================================
   ImperialTAG · frontend application
   Vanilla JavaScript. One IIFE, one state store, render functions per tab.
   ========================================================================== */
(() => {
  'use strict';

  /* ---------------------------------------------------------------------- *
   * Constants
   * ---------------------------------------------------------------------- */
  const SERIES = ['#0000CD', '#C71585', '#7B68EE', '#FF4500', '#008080', '#FF0000', '#006400', '#8B4513', '#000080', '#708090'];
  const ACCESS_RAMP = ['#F5F5F5', '#D8D5F4', '#B3ACEE', '#7B68EE', '#0000CD'];
  const CORRIDOR_LEGEND = [
    { key: 'rail', label: 'Rail', colour: '#0000CD' },
    { key: 'bus', label: 'Bus', colour: '#C71585' },
    { key: 'stopping-bus', label: 'Stopping bus', colour: '#008080' },
    { key: 'cycle', label: 'Cycle', colour: '#15803D' },
  ];
  // Mode-share chart keeps each mode's semantic colour, cycle in the map green.
  const MODE_COLOURS = { rail: '#0000CD', bus: '#C71585', car: '#FF4500', cycle: '#15803D' };
  const SDI_LABELS = {
    '-3': 'Large adverse',
    '-2': 'Moderate adverse',
    '-1': 'Slight adverse',
    '0': 'Neutral',
    '1': 'Slight beneficial',
    '2': 'Moderate beneficial',
    '3': 'Large beneficial',
  };
  const CASE_ORDER = ['strategic', 'economic', 'commercial', 'financial', 'management'];
  const CASE_TITLES = {
    strategic: 'Strategic case',
    economic: 'Economic case',
    commercial: 'Commercial case',
    financial: 'Financial case',
    management: 'Management case',
  };
  const SLIDER_IDS = {
    headway_factor: { input: 'sl-headway', output: 'out-headway', format: (v) => `${fmtNum(v, 2)}×` },
    fare_factor: { input: 'sl-fare', output: 'out-fare', format: (v) => `${fmtNum(v, 2)}×` },
    vot_factor: { input: 'sl-vot', output: 'out-vot', format: (v) => `${fmtNum(v, 2)}×` },
    capex_m: { input: 'sl-capex', output: 'out-capex', format: (v) => `£${fmtNum(v, 0)}m` },
    land_use_growth_pct: { input: 'sl-land', output: 'out-land', format: (v) => `${v > 0 ? '+' : ''}${fmtNum(v, 0)}%` },
    nest_mu: { input: 'sl-mu', output: 'out-mu', format: (v) => fmtNum(v, 2) },
    cycle_speed_kmh: { input: 'sl-cycle-speed', output: 'out-cycle-speed', format: (v) => `${fmtNum(v, 1)} km/h` },
    cycle_ivt_weight: { input: 'sl-cycle-safety', output: 'out-cycle-safety', format: (v) => `${fmtNum(v, 2)}× effort` },
  };

  /* ---------------------------------------------------------------------- *
   * State store
   * ---------------------------------------------------------------------- */
  const state = {
    scenarios: [],
    slug: null,
    scenario: null,
    result: null,
    overrides: {},
    loading: false,
    evaluating: false,
    error: null,
    evalError: null,
    loadSeq: 0,
    evalSeq: 0,
    evalTimer: null,
    evalPending: false,
    tab: 'overview',
    dataStatus: null,
    view: 'appraisal',
    map: {
      x: 0, y: 0, k: 1,
      colourZones: true,
      selected: null,
      basemap: 'osm',
      projection: null,
      layers: { zones: true, corridors: true, stations: true },
      view: null,
      highlight: null,
    },
    derive: { origin: null, destination: null, purpose: 'commute', trace: null, loading: false, error: null },
    research: {},
    researchMeta: null,
    researchMetaLoading: false,
    researchMetaError: null,
    teaching: { catalogue: null, topic: null, level: 'foundation', lesson: null, loading: false, error: null, seq: 0, progress: {} },
    studio: defaultStudio(),
  };

  /* ---------------------------------------------------------------------- *
   * Small utilities
   * ---------------------------------------------------------------------- */
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (character) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    }[character]));
  }

  const escAttr = esc;

  function isNum(value) {
    return typeof value === 'number' && Number.isFinite(value);
  }

  function toNum(value) {
    if (value === null || value === undefined || value === '') return null;
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  const numberFormats = new Map();
  function numberFormat(digits) {
    if (!numberFormats.has(digits)) {
      numberFormats.set(digits, new Intl.NumberFormat('en-GB', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      }));
    }
    return numberFormats.get(digits);
  }

  const moneyFormat = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 1 });

  function fmtNum(value, digits = 1) {
    const number = toNum(value);
    return number === null ? '–' : numberFormat(digits).format(number);
  }

  function fmtPct(value, digits = 1) {
    const number = toNum(value);
    return number === null ? '–' : `${numberFormat(digits).format(number)}%`;
  }

  function fmtSignedPct(value, digits = 1) {
    const number = toNum(value);
    if (number === null) return '–';
    return `${number > 0 ? '+' : ''}${numberFormat(digits).format(number)}%`;
  }

  function fmtMoney(value, digits = 1) {
    const number = toNum(value);
    if (number === null) return '–';
    const formatted = digits === 1 ? moneyFormat.format(Math.abs(number)) : numberFormat(digits).format(Math.abs(number));
    return `${number < 0 ? '-' : ''}£${formatted}m`;
  }

  function fmtGbp(value, digits = 2) {
    const number = toNum(value);
    if (number === null) return '–';
    return `${number < 0 ? '-' : ''}£${numberFormat(digits).format(Math.abs(number))}`;
  }

  function fmtMoneyAuto(value) {
    const number = toNum(value);
    if (number === null) return '–';
    return Math.abs(number) < 0.1 ? fmtGbp(number * 1e6, 0) : fmtMoney(number);
  }

  function fmtPctAuto(value) {
    const number = toNum(value);
    if (number === null) return '–';
    return number !== 0 && Math.abs(number) < 0.01 ? `${number.toExponential(2)}%` : fmtPct(number, 3);
  }

  function fmtNumAuto(value, digits = 3) {
    const number = toNum(value);
    if (number === null) return '–';
    if (number !== 0 && (Math.abs(number) < 1e-3 || Math.abs(number) >= 1e6)) return number.toExponential(2);
    return fmtNum(number, digits);
  }

  function asPercent(value) {
    const number = toNum(value);
    if (number === null) return null;
    return number >= 0 && number <= 1 ? number * 100 : number;
  }

  function humanise(key) {
    const text = String(key ?? '').replace(/_/g, ' ').trim();
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : '';
  }

  function titleCase(value) {
    return String(value ?? '').split(/\s+/).filter(Boolean)
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(' ');
  }

  function truncate(text, max) {
    const value = String(text ?? '');
    return value.length > max ? `${value.slice(0, max - 1)}…` : value;
  }

  function plainText(value) {
    if (value === null || value === undefined) return '';
    if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') return String(value);
    if (Array.isArray(value)) return value.map(plainText).filter(Boolean).join('; ');
    if (typeof value === 'object') {
      return Object.entries(value).map(([key, inner]) => `${humanise(key)}: ${plainText(inner)}`).join(' · ');
    }
    return String(value);
  }

  function cssEscape(value) {
    if (window.CSS && typeof window.CSS.escape === 'function') return window.CSS.escape(String(value));
    return String(value).replace(/["\\]/g, '\\$&');
  }

  function formatDateLong(value) {
    if (!value) return '';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });
  }

  function niceTicks(min, max, count = 5) {
    if (!Number.isFinite(min) || !Number.isFinite(max)) return [];
    if (min === max) return [min];
    const step0 = (max - min) / Math.max(1, count);
    const magnitude = 10 ** Math.floor(Math.log10(step0));
    const normalised = step0 / magnitude;
    const step = (normalised <= 1 ? 1 : normalised <= 2 ? 2 : normalised <= 2.5 ? 2.5 : normalised <= 5 ? 5 : 10) * magnitude;
    const ticks = [];
    for (let value = Math.ceil(min / step) * step; value <= max + 1e-9; value += step) {
      ticks.push(Number(value.toFixed(10)));
    }
    return ticks;
  }

  /* ---------------------------------------------------------------------- *
   * API
   * ---------------------------------------------------------------------- */
  async function getJSON(url, options = {}) {
    const response = await fetch(url, {
      ...options,
      headers: { Accept: 'application/json', ...(options.headers || {}) },
    });
    if (!response.ok) {
      throw new Error(`The server responded with status ${response.status}.`);
    }
    return response.json();
  }

  async function loadDataStatus() {
    try {
      state.dataStatus = await getJSON('/api/data');
    } catch (error) {
      state.dataStatus = { datasets: {}, error: error?.message || 'Could not load the data status.' };
    }
    renderOverview();
  }

  function setLoadingBar(visible) {
    const bar = $('#loading-bar');
    if (!bar) return;
    bar.hidden = !visible;
    bar.setAttribute('aria-hidden', visible ? 'false' : 'true');
  }

  function defaultOverrides(scenario) {
    const appraisal = scenario?.assumptions?.appraisal || {};
    const growth = appraisal.land_use_growth || {};
    const curriculum = scenario?.assumptions?.curriculum || {};
    const values = scenario?.assumptions?.values || {};
    return {
      headway_factor: 1,
      fare_factor: 1,
      vot_factor: 1,
      capex_m: toNum(appraisal.capex_m) ?? 0,
      land_use_growth_pct: toNum(growth.population_pct) ?? 0,
      curriculum: {
        mode_choice: curriculum.mode_choice || 'mnl',
        lutm_enabled: Boolean(curriculum.lutm_enabled),
        lutm_years: toNum(curriculum.lutm_years) ?? 5,
        deterrence: curriculum.deterrence || 'exponential',
        accessibility: curriculum.accessibility || 'log_sum',
        access_threshold_min: toNum(curriculum.access_threshold_min) ?? 30,
        mcda_mode: curriculum.mcda_mode || 'basic',
      },
      nest_mu: toNum(values.nest_mu) ?? 0.5,
      cycle_speed_kmh: toNum(values.cycle_speed_kmh) ?? 15.5,
      cycle_ivt_weight: toNum(values.cycle_ivt_weight) ?? 1.35,
    };
  }

  /* ---------------------------------------------------------------------- *
   * Boot and data flow
   * ---------------------------------------------------------------------- */
  function init() {
    const footerDate = $('#footer-date');
    if (footerDate) footerDate.textContent = new Date().toLocaleDateString('en-GB');
    state.teaching.progress = loadTeachingProgress();
    bindStaticEvents();
    activateTab('overview');
    state.view = location.hash === '#studio' ? 'studio' : 'appraisal';
    state.loading = true;
    renderAll();
    bootstrap();
  }

  async function bootstrap() {
    state.loading = true;
    state.error = null;
    renderAll();
    loadDataStatus();
    try {
      const data = await getJSON('/api/scenarios');
      state.scenarios = Array.isArray(data.scenarios) ? data.scenarios : [];
      if (!state.scenarios.length) {
        state.loading = false;
        state.error = 'No scenarios are available on the server.';
        renderAll();
        return;
      }
      const slug = state.slug && state.scenarios.some((item) => item.slug === state.slug)
        ? state.slug
        : state.scenarios[0].slug;
      await loadScenario(slug);
    } catch (error) {
      state.loading = false;
      state.error = error?.message || 'Could not load the scenario list.';
      renderAll();
    }
  }

  async function loadScenario(slug) {
    if (!slug) return;
    const seq = ++state.loadSeq;
    // Invalidate any in-flight or queued evaluation from the previous scenario.
    state.evalSeq += 1;
    state.evaluating = false;
    state.evalPending = false;
    clearTimeout(state.evalTimer);
    state.evalTimer = null;
    state.slug = slug;
    state.loading = true;
    state.error = null;
    state.evalError = null;
    state.map = { ...state.map, x: 0, y: 0, k: 1, selected: null, highlight: null, view: null };
    state.derive = { origin: null, destination: null, purpose: 'commute', trace: null, loading: false, error: null };
    state.research = {};
    state.teaching = { ...state.teaching, topic: null, lesson: null, loading: false, error: null };
    renderAll();
    try {
      const data = await getJSON(`/api/scenario/${encodeURIComponent(slug)}`);
      if (seq !== state.loadSeq) return;
      state.scenario = data.scenario || null;
      state.result = data.result || null;
      state.overrides = defaultOverrides(state.scenario);
      syncSliders();
    } catch (error) {
      if (seq !== state.loadSeq) return;
      state.scenario = null;
      state.result = null;
      state.error = error?.message || 'Could not load this scenario.';
      syncSliders();
    } finally {
      if (seq === state.loadSeq) {
        state.loading = false;
        renderAll();
      }
    }
  }

  const EVAL_POLL_MS = 400;
  const EVAL_POLL_LIMIT = 600;  // 4 minutes at 400 ms, then give up

  // A stale evaluation is one whose sequence number or scenario changed while
  // it was waiting: a newer evaluate (or loadScenario) took over, so its
  // result, error and loading bar must be ignored.
  function staleEval(seq, slug) {
    return seq !== state.evalSeq || slug !== state.slug;
  }

  async function postEvaluate(slug) {
    const response = await fetch('/api/evaluate', {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify({ scenario: slug, overrides: { ...state.overrides }, async: true }),
    });
    if (!response.ok) {
      throw new Error(`The server responded with status ${response.status}.`);
    }
    return { status: response.status, data: await response.json() };
  }

  // Poll a background job until it finishes; null when a newer evaluation
  // superseded it, so the caller leaves the newer one's state alone.
  async function waitForJob(jobId, seq, slug) {
    for (let attempt = 0; attempt < EVAL_POLL_LIMIT; attempt += 1) {
      if (staleEval(seq, slug)) return null;
      const job = await getJSON(`/api/jobs/${encodeURIComponent(jobId)}`);
      if (staleEval(seq, slug)) return null;
      if (job.status === 'done') return job.result || null;
      if (job.status === 'error') throw new Error(job.error || 'The appraisal job failed.');
      await new Promise((resolve) => setTimeout(resolve, EVAL_POLL_MS));
    }
    throw new Error('The appraisal job did not finish in time.');
  }

  async function evaluate() {
    if (!state.slug || !state.result || state.loading) return;
    // The server runs one appraisal at a time: queue a single re-run instead.
    if (state.evaluating) {
      state.evalPending = true;
      return;
    }
    state.evalPending = false;
    const seq = ++state.evalSeq;
    const slug = state.slug;
    state.evaluating = true;
    state.evalError = null;
    setLoadingBar(true);
    renderEvalStatus();
    try {
      const { status, data } = await postEvaluate(slug);
      // 202 means a background job: poll it while the loading bar stays up.
      // A 200 is the synchronous fallback of an older server, kept as-is.
      let result = data && data.result;
      if (status === 202 && data && data.job) {
        result = await waitForJob(data.job.id, seq, slug);
      }
      // Drop the response if a newer evaluation or another scenario took over.
      if (staleEval(seq, slug)) return;
      if (result) {
        state.result = result;
        state.derive.trace = null;
        renderAll();
      }
    } catch (error) {
      if (staleEval(seq, slug)) return;
      state.evalError = error?.message || 'The appraisal could not be recalculated.';
      renderEvalStatus();
    } finally {
      if (seq === state.evalSeq) {
        state.evaluating = false;
        setLoadingBar(false);
        renderEvalStatus();
        if (state.evalPending) {
          state.evalPending = false;
          evaluate();
        }
      }
    }
  }

  function scheduleEvaluate() {
    if (!state.result) return;
    clearTimeout(state.evalTimer);
    state.evalTimer = setTimeout(() => {
      state.evalTimer = null;
      evaluate();
    }, 180);
  }

  /* ---------------------------------------------------------------------- *
   * Static event wiring
   * ---------------------------------------------------------------------- */
  function bindStaticEvents() {
    const select = $('#scenario-select');
    if (select) {
      select.addEventListener('change', () => loadScenario(select.value));
    }

    const exportButton = $('#export-btn');
    if (exportButton) {
      exportButton.addEventListener('click', (event) => {
        if (!state.slug) event.preventDefault();
      });
    }

    $$('input[type="range"][data-override]').forEach((input) => {
      input.addEventListener('input', () => {
        const key = input.dataset.override;
        state.overrides[key] = Number(input.value);
        updateSliderOutput(key);
        updateSliderFill(input);
        scheduleEvaluate();
      });
    });

    // Method levers: every control rides along as
    // {"curriculum": {...}} inside the evaluate overrides.
    $$('[data-curriculum]').forEach((input) => {
      input.addEventListener(input.type === 'range' ? 'input' : 'change', () => {
        const key = input.dataset.curriculum;
        const value = input.type === 'checkbox' ? input.checked
          : input.type === 'range' ? Number(input.value)
            : input.value;
        state.overrides.curriculum = { ...(state.overrides.curriculum || {}), [key]: value };
        syncCurriculumControls();
        scheduleEvaluate();
      });
    });

    document.addEventListener('change', (event) => {
      const target = event.target instanceof Element
        ? event.target.closest('[data-derive-field]') : null;
      if (!target) return;
      state.derive[target.dataset.deriveField] = target.value;
      loadDerivation();
    });

    // Teaching layer: level and topic switch without recalculating the model.
    document.addEventListener('click', (event) => {
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest('[data-teach-check]')) {
        gradeTeachingCheckpoints();
        return;
      }
      const level = target?.closest('[data-teach-level]');
      if (level) {
        state.teaching.level = level.dataset.teachLevel;
        loadTeachingLesson();
        return;
      }
      const topic = target?.closest('[data-teach-topic]');
      if (topic) {
        state.teaching.topic = topic.dataset.teachTopic;
        loadTeachingLesson();
      }
    });

    const reset = $('#reset-overrides');
    if (reset) {
      reset.addEventListener('click', () => {
        state.overrides = defaultOverrides(state.scenario);
        syncSliders();
        scheduleEvaluate();
      });
    }

    const tabList = $('.tabs');
    if (tabList) {
      tabList.addEventListener('click', (event) => {
        const tab = event.target.closest('.tab');
        if (tab) activateTab(tab.dataset.tab);
      });
      tabList.addEventListener('keydown', (event) => {
        const tabs = $$('.tab');
        const index = tabs.indexOf(document.activeElement);
        if (index < 0) return;
        let next = null;
        if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
        else if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length;
        else if (event.key === 'Home') next = 0;
        else if (event.key === 'End') next = tabs.length - 1;
        if (next !== null) {
          event.preventDefault();
          activateTab(tabs[next].dataset.tab, { focus: true });
        }
      });
    }

    document.addEventListener('click', (event) => {
      const target = event.target instanceof Element ? event.target : null;
      const retry = target?.closest('[data-retry]');
      if (!retry) return;
      if (retry.getAttribute('data-retry') === 'evaluate') evaluate();
      else if (state.scenarios.length) loadScenario(state.slug || state.scenarios[0].slug);
      else bootstrap();
    });

    const newScenario = $('#new-scenario-btn');
    if (newScenario) newScenario.addEventListener('click', () => openStudio('new'));
    const cloneOption = $('#clone-option-btn');
    if (cloneOption) cloneOption.addEventListener('click', () => openStudio('clone'));
    const researchLab = $('#research-lab-btn');
    if (researchLab) researchLab.addEventListener('click', () => {
      activateTab('research');
      renderAll();  // applies the view change when the studio was open
    });

    bindStudioEvents();

    window.addEventListener('popstate', () => {
      state.view = location.hash === '#studio' ? 'studio' : 'appraisal';
      renderAll();
    });

    window.addEventListener('resize', () => {
      positionStationTooltip();
      if (mapInstance) mapInstance.invalidateSize();
    });
  }

  function activateTab(name, options = {}) {
    state.tab = name;
    if (state.view === 'studio') {
      state.view = 'appraisal';
      if (location.hash === '#studio') history.replaceState(null, '', location.pathname + location.search);
    }
    $$('.tab').forEach((tab) => {
      const active = tab.dataset.tab === name;
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
      if (active && options.focus) tab.focus();
    });
    $$('.tab-panel').forEach((panel) => {
      panel.hidden = panel.id !== `panel-${name}`;
    });
    renderTab(name);
    if (name === 'teaching' && !state.teaching.catalogue) loadTeachingCatalogue();
    if (name === 'map') {
      positionStationTooltip();
      setTimeout(() => {
        if (!mapInstance) return;
        mapInstance.invalidateSize();
        if (!state.map.view) {
          // Prefer the scenario's study area when it defines one.
          const bbox = state.scenario?.study_area?.bbox;
          if (Array.isArray(bbox) && bbox.length === 4) {
            mapInstance.fitBounds([[bbox[1], bbox[0]], [bbox[3], bbox[2]]], { maxZoom: 14 });
          } else if (mapLayers?.bounds?.isValid()) {
            mapInstance.fitBounds(mapLayers.bounds.pad(0.08), { maxZoom: 14 });
          }
        }
      }, 0);
    }
  }

  function closeStudio() {
    state.view = 'appraisal';
    if (location.hash === '#studio') history.replaceState(null, '', location.pathname + location.search);
    activateTab(state.tab || 'overview');
    renderAll();
  }

  function applyView() {
    const studioView = state.view === 'studio';
    const shell = $('.app-shell');
    if (shell) shell.classList.toggle('is-studio', studioView);
    const studioPage = $('#panel-studio');
    if (studioPage) studioPage.hidden = !studioView;
    const mapPanel = $('#panel-map');
    if (mapPanel) mapPanel.hidden = studioView ? !state.studio.working : state.tab !== 'map';
  }

  function syncSliders() {
    const ready = Boolean(state.scenario);
    Object.entries(SLIDER_IDS).forEach(([key, config]) => {
      const input = document.getElementById(config.input);
      if (!input) return;
      input.disabled = !ready;
      const value = toNum(state.overrides[key]);
      if (value !== null) input.value = String(value);
      updateSliderFill(input);
      updateSliderOutput(key);
    });
    const reset = $('#reset-overrides');
    if (reset) reset.disabled = !ready;
    syncCurriculumControls();
  }

  function updateSliderFill(input) {
    const min = Number(input.min);
    const max = Number(input.max);
    const value = Number(input.value);
    const percent = max > min ? ((value - min) / (max - min)) * 100 : 0;
    input.style.setProperty('--fill', `${percent}%`);
  }

  function updateSliderOutput(key) {
    const config = SLIDER_IDS[key];
    if (!config) return;
    const input = document.getElementById(config.input);
    const output = document.getElementById(config.output);
    if (!input || !output) return;
    const value = Number(input.value);
    output.textContent = config.format(value);
    input.setAttribute('aria-valuetext', config.format(value));
  }

  const CURRICULUM_FORMAT = {
    lutm_years: (value) => `${fmtNum(value, 0)} yr`,
    access_threshold_min: (value) => `${fmtNum(value, 0)} min`,
  };

  function syncCurriculumControls() {
    const ready = Boolean(state.scenario);
    const curriculum = state.overrides.curriculum || {};
    $$('[data-curriculum]').forEach((input) => {
      const key = input.dataset.curriculum;
      const value = curriculum[key];
      if (input.type === 'checkbox') input.checked = Boolean(value);
      else if (value !== undefined && value !== null && input.value !== String(value)) input.value = String(value);
      let disabled = !ready;
      if (key === 'lutm_years') disabled = disabled || !curriculum.lutm_enabled;
      if (key === 'access_threshold_min') disabled = disabled || curriculum.accessibility !== 'cumulative';
      input.disabled = disabled;
      if (input.type === 'range') {
        updateSliderFill(input);
        const output = document.getElementById(input.dataset.output || '');
        if (output) {
          const format = CURRICULUM_FORMAT[key] || ((v) => fmtNum(v, 2));
          output.textContent = format(Number(input.value));
          input.setAttribute('aria-valuetext', output.textContent);
        }
      }
    });
  }

  /* ---------------------------------------------------------------------- *
   * Shared render helpers
   * ---------------------------------------------------------------------- */
  function stateBlock(kind, title, message, options = {}) {
    const retry = options.retry
      ? `<button type="button" class="btn btn-secondary btn-small" data-retry="${escAttr(options.retry)}">Try again</button>`
      : '';
    return `<div class="panel-state panel-state--${kind}" role="${kind === 'error' ? 'alert' : 'status'}">
      <span class="state-mark" aria-hidden="true">${kind === 'error' ? '!' : kind === 'loading' ? '…' : '–'}</span>
      <p class="state-title">${esc(title)}</p>
      <p class="state-msg">${esc(message)}</p>
      ${retry}
    </div>`;
  }

  function gatePanel(element, label) {
    if (state.result) return false;
    if (state.loading) {
      element.innerHTML = stateBlock('loading', 'Loading appraisal', `Fetching the ${label} data…`);
    } else if (state.error) {
      element.innerHTML = stateBlock('error', 'Could not load appraisal', state.error, { retry: 'scenario' });
    } else {
      element.innerHTML = stateBlock('empty', 'No appraisal yet', 'Choose a scenario to see the appraisal.');
    }
    return true;
  }

  function kpiTile(label, value, unit = '', tone = 'neutral') {
    return `<div class="kpi kpi--${tone}">
      <p class="kpi-label">${esc(label)}</p>
      <p class="kpi-value">${esc(value)}${unit ? `<span class="kpi-unit">${esc(unit)}</span>` : ''}</p>
    </div>`;
  }

  function vfmChip(rating) {
    const text = String(rating ?? 'Not rated');
    const normalised = text.toLowerCase().replace(/[^a-z]/g, '');
    const variant = normalised.includes('veryhigh') ? 'very-high'
      : normalised.includes('high') ? 'high'
        : normalised.includes('medium') ? 'medium'
          : normalised.includes('low') ? 'low'
            : normalised.includes('poor') ? 'poor'
              : 'unknown';
    return `<span class="vfm vfm--${variant}">${esc(text)}</span>`;
  }

  function moneyCell(value) {
    const number = toNum(value);
    if (number === null) {
      const text = value === null || value === undefined || value === '' ? '–' : esc(value);
      return `<td class="num">${text}</td>`;
    }
    return `<td class="num money ${number < 0 ? 'neg' : number > 0 ? 'pos' : ''}">${esc(fmtMoney(number))}</td>`;
  }

  function arrayTable(caption, columns, rows, options = {}) {
    const moneyIndexes = options.moneyIndexes || [];
    const numIndexes = options.numIndexes || [];
    if (!Array.isArray(rows) || !rows.length) {
      return stateBlock('empty', 'No table data', 'The server did not return rows for this table.');
    }
    const cols = Array.isArray(columns) && columns.length
      ? columns
      : ['Impact area', 'Assessment', 'Monetised (GBP m PV)', 'Direction', 'Scale'];
    const head = cols.map((column, index) => {
      const numeric = moneyIndexes.includes(index) || numIndexes.includes(index);
      return `<th scope="col"${numeric ? ' class="num"' : ''}>${esc(column)}</th>`;
    }).join('');
    const body = rows.map((row) => `<tr>${cols.map((_, index) => {
      const value = Array.isArray(row) ? row[index] : row?.[cols[index]];
      if (moneyIndexes.includes(index)) return moneyCell(value);
      if (numIndexes.includes(index)) return `<td class="num">${esc(fmtNum(value, 2))}</td>`;
      return `<td>${esc(value ?? '–')}</td>`;
    }).join('')}</tr>`).join('');
    return `<div class="table-wrap" tabindex="0" role="region" aria-label="${escAttr(caption)}">
      <table class="data-table">
        <caption>${esc(caption)}</caption>
        <thead><tr>${head}</tr></thead>
        <tbody>${body}</tbody>
      </table>
    </div>`;
  }

  function objectTable(options) {
    const { caption, columns, rows, total, moneyKeys = [], numKeys = [] } = options;
    if (!Array.isArray(rows) || !rows.length) {
      return stateBlock('empty', 'No table data', 'The server did not return rows for this table.');
    }
    const cols = columns.map((column) => (typeof column === 'string' ? { key: column, label: humanise(column) } : column));
    const cellFor = (key, value) => {
      if (moneyKeys.includes(key)) return moneyCell(value);
      if (numKeys.includes(key)) return `<td class="num">${esc(fmtNum(value, 2))}</td>`;
      return `<td>${esc(value ?? '–')}</td>`;
    };
    const head = cols.map((column) => {
      const numeric = moneyKeys.includes(column.key) || numKeys.includes(column.key);
      return `<th scope="col"${numeric ? ' class="num"' : ''}>${esc(column.label)}</th>`;
    }).join('');
    const body = rows.map((row) => `<tr>${cols.map((column) => cellFor(column.key, row?.[column.key])).join('')}</tr>`).join('');
    const foot = total && typeof total === 'object'
      ? `<tfoot><tr>${cols.map((column, index) => (index === 0 ? '<th scope="row">Total</th>' : cellFor(column.key, total[column.key]))).join('')}</tr></tfoot>`
      : '';
    return `<div class="table-wrap" tabindex="0" role="region" aria-label="${escAttr(caption)}">
      <table class="data-table">
        <caption>${esc(caption)}</caption>
        <thead><tr>${head}</tr></thead>
        <tbody>${body}</tbody>
        ${foot}
      </table>
    </div>`;
  }

  function metricChip(label, value) {
    return `<span class="metric-chip"><strong>${esc(label)}</strong> ${esc(value)}</span>`;
  }

  /* ---------------------------------------------------------------------- *
   * Header and status
   * ---------------------------------------------------------------------- */
  function renderHeader() {
    const meta = state.result?.meta || {};
    const scenario = state.scenario || {};
    const title = meta.name || scenario.name || 'ImperialTAG';
    const description = meta.description || scenario.description
      || (state.error ? 'The appraisal could not be loaded.' : state.loading ? 'Loading the appraisal workspace…' : 'Transport appraisal for London schemes.');

    const titleElement = $('#scenario-title');
    const descriptionElement = $('#scenario-description');
    const eyebrowElement = $('#scenario-eyebrow');
    if (titleElement) titleElement.textContent = title;
    if (descriptionElement) descriptionElement.textContent = description;
    if (eyebrowElement) eyebrowElement.textContent = state.loading ? 'Loading scenario' : 'Transport appraisal · London';

    const select = $('#scenario-select');
    if (select) {
      if (state.scenarios.length) {
        const signature = state.scenarios.map((item) => `${item.slug}:${item.name}`).join('|');
        if (select.dataset.signature !== signature) {
          select.innerHTML = state.scenarios.map((item) => `<option value="${escAttr(item.slug)}">${esc(item.name)}</option>`).join('');
          select.dataset.signature = signature;
        }
        select.disabled = false;
        if (state.slug) select.value = state.slug;
      } else {
        const signature = `empty:${state.error ? 'error' : 'loading'}`;
        if (select.dataset.signature !== signature) {
          select.innerHTML = `<option>${state.error ? 'Scenarios unavailable' : 'Loading scenarios…'}</option>`;
          select.dataset.signature = signature;
        }
        select.disabled = true;
      }
    }

    const exportButton = $('#export-btn');
    if (exportButton) {
      const ready = Boolean(state.slug);
      exportButton.href = ready ? `/api/export/${encodeURIComponent(state.slug)}` : '#';
      exportButton.setAttribute('aria-disabled', ready ? 'false' : 'true');
    }

    const homeButton = $('#studio-home-btn');
    if (homeButton) homeButton.hidden = state.view !== 'studio';
  }

  function renderEvalStatus() {
    const element = $('#eval-status');
    if (!element) return;
    if (state.evalError) {
      element.className = 'eval-status is-error';
      element.innerHTML = `${esc(state.evalError)} <button type="button" class="link-btn" data-retry="evaluate">Retry</button>`;
    } else if (state.evaluating) {
      element.className = 'eval-status';
      element.textContent = 'Recalculating appraisal…';
    } else if (state.result) {
      element.className = 'eval-status is-ok';
      element.textContent = 'Appraisal up to date.';
    } else {
      element.className = 'eval-status';
      element.textContent = '';
    }
  }

  function renderTab(name) {
    if (name === 'overview') {
      renderOverview();
      renderDemand();
    } else if (name === 'map') {
      renderMapTab();
    } else if (name === 'appraisal') {
      renderAppraisal();
      renderDistribution();
      renderSensitivity();
    } else if (name === 'healthy') {
      renderHealthyStreets();
    } else if (name === 'curriculum') {
      renderCurriculum();
    } else if (name === 'teaching') {
      renderTeaching();
    } else if (name === 'strategy') {
      renderStrategy();
    } else if (name === 'advanced') {
      renderAdvanced();
    } else if (name === 'research') {
      renderResearch();
    } else if (name === 'report') {
      renderReport();
    }
  }

  function renderAll() {
    const focus = captureFocus();
    renderHeader();
    // Only the visible tab renders; activateTab() renders one on switch.
    renderTab(state.tab);
    if (state.view === 'studio' && state.tab !== 'map') renderMapTab();
    renderStudio();
    renderEvalStatus();
    setLoadingBar(state.loading || state.evaluating);
    applyView();
    restoreFocus(focus);
  }

  const FOCUS_ATTRS = ['data-studio-field', 'data-compare-slug', 'data-authoring-mode',
    'data-preset', 'data-zone-field', 'data-link-field', 'data-shock-field', 'data-station-field', 'data-hs-preset', 'data-hs-index'];

  function captureFocus() {
    const active = document.activeElement;
    if (!(active instanceof HTMLElement) || !active.closest('#panel-studio, #panel-map')) return null;
    for (const attr of FOCUS_ATTRS) {
      const value = active.getAttribute(attr);
      if (value !== null) {
        return { attr, value, scope: active.getAttribute('data-zone-id') || active.getAttribute('data-station-id') || active.getAttribute('data-hs-layout') || '' };
      }
    }
    return active.id ? { id: active.id } : null;
  }

  function restoreFocus(token) {
    if (!token) return;
    let target = token.id ? document.getElementById(token.id) : null;
    if (!target && token.attr) {
      const nodes = $$(`[${token.attr}="${cssEscape(token.value)}"]`);
      target = token.scope
        ? nodes.find((node) => (node.getAttribute('data-zone-id') || node.getAttribute('data-station-id') || node.getAttribute('data-hs-layout')) === token.scope)
        : nodes[0];
    }
    if (target && typeof target.focus === 'function') target.focus({ preventScroll: true });
  }

  /* ---------------------------------------------------------------------- *
   * Overview
   * ---------------------------------------------------------------------- */
  function kpiTiles(kpis) {
    const bcr = toNum(kpis?.bcr);
    const npv = toNum(kpis?.npv_m);
    const access = toNum(kpis?.accessibility_change_pct);
    const car = toNum(kpis?.car_vkm_change_daily);
    const cycleShare = toNum(kpis?.cycle_share_scheme);
    const probability = asPercent(kpis?.monte_carlo_p_bcr_gt_1);
    return [
      kpiTile('Benefit–cost ratio', bcr === null ? '–' : fmtNum(bcr, 2), '', bcr !== null && bcr < 1 ? 'adverse' : 'primary'),
      kpiTile('Net present value', fmtMoney(npv), '', npv !== null && npv < 0 ? 'adverse' : 'primary'),
      kpiTile('Benefits', fmtMoney(kpis?.benefits_m), '', 'neutral'),
      kpiTile('Costs', fmtMoney(kpis?.costs_m), '', 'neutral'),
      kpiTile('Daily trips on scheme', fmtNum(kpis?.trips_scheme_daily, 0), 'trips/day', 'primary'),
      kpiTile('Car vehicle-km change', car === null ? '–' : `${car > 0 ? '+' : ''}${fmtNum(car, 0)}`, 'vkm/day', car !== null && car > 0 ? 'adverse' : car !== null && car < 0 ? 'beneficial' : 'neutral'),
      kpiTile('Cycle mode share', cycleShare === null ? '–' : fmtPct(cycleShare * 100), '', 'neutral'),
      kpiTile('Accessibility change', fmtSignedPct(access), '', access !== null && access < 0 ? 'adverse' : access !== null && access > 0 ? 'beneficial' : 'neutral'),
      kpiTile('Probability BCR > 1', probability === null ? '–' : fmtPct(probability, 0), '', 'neutral'),
    ].join('');
  }

  function dataStatusCard() {
    const data = state.dataStatus;
    const head = `<div class="card-head"><div><p class="eyebrow">Evidence base</p>
      <h3 id="data-status-title">Data status</h3>`;
    if (!data) {
      return `<section class="card" aria-labelledby="data-status-title">${head}</div></div>
        <p class="muted">Loading the cached dataset manifest…</p></section>`;
    }
    if (data.error) {
      return `<section class="card" aria-labelledby="data-status-title">${head}</div></div>
        <p class="muted">${esc(data.error)}</p></section>`;
    }
    const entries = Object.values(data.datasets || {});
    const live = entries.filter((entry) => entry.status === 'online').length;
    const fallback = entries.filter((entry) => entry.status === 'fallback').length;
    const rows = entries.map((entry) => [entry.name, entry.status,
      fmtNum(entry.records, 0), entry.source || '']);
    return `<section class="card" aria-labelledby="data-status-title">
      ${head}<p class="card-sub">${live} live · ${fallback} deterministic fallback · manifest ${esc(data.generated || '–')}</p></div></div>
      ${arrayTable('Cached datasets and where they came from. A fallback is always labelled.', ['Dataset', 'Status', 'Records', 'Source'], rows)}
    </section>`;
  }

  function fieldBlock(label, value) {
    if (value === null || value === undefined || value === '' || (Array.isArray(value) && !value.length)) return '';
    if (Array.isArray(value)) {
      return `<div class="case-block"><h4>${esc(label)}</h4><ul>${value.map((item) => `<li>${esc(plainText(item))}</li>`).join('')}</ul></div>`;
    }
    return `<div class="case-block"><h4>${esc(label)}</h4><p>${esc(plainText(value))}</p></div>`;
  }

  function renderCaseCard(key, data) {
    const item = data || {};
    const metrics = [];
    if (key === 'economic') {
      metrics.push(metricChip('BCR', toNum(item.bcr) === null ? '–' : fmtNum(item.bcr, 2)));
      metrics.push(metricChip('NPV', fmtMoney(item.npv_m)));
    }
    if (key === 'financial') {
      metrics.push(metricChip('Capex', fmtMoney(item.capex_m)));
      metrics.push(metricChip('Opex', fmtMoney(item.opex_m)));
      metrics.push(metricChip('Fare revenue', fmtMoney(item.fare_revenue_m)));
    }

    let details = '';
    if (key === 'strategic') {
      details = fieldBlock('Problem', item.problem) + fieldBlock('Objectives', item.objectives) + fieldBlock('Options', item.options);
    } else if (key === 'commercial') {
      details = fieldBlock('Procurement', item.procurement) + fieldBlock('Deliverability', item.deliverability);
    } else if (key === 'management') {
      details = fieldBlock('Governance', item.governance) + fieldBlock('Risks', item.risks);
    }

    const summary = item.summary
      ? `<p class="case-summary">${esc(item.summary)}</p>`
      : '';
    const rating = key === 'economic' && item.vfm_rating ? vfmChip(item.vfm_rating) : '';
    const hasAnything = metrics.length || details || summary || rating;
    return `<article class="card case-card" aria-labelledby="case-${key}-title">
      <p class="eyebrow">Five case model</p>
      <h3 id="case-${key}-title">${esc(CASE_TITLES[key])}</h3>
      ${metrics.length || rating ? `<div class="case-metrics">${metrics.join('')}${rating}</div>` : ''}
      ${details}
      ${summary}
      ${hasAnything ? '' : '<p class="case-summary muted">No detail was returned for this case.</p>'}
    </article>`;
  }

  function renderOverview() {
    const element = $('#overview-main');
    if (!element || gatePanel(element, 'overview')) return;
    const result = state.result;
    const kpis = result.kpis || {};
    const meta = result.meta || {};
    const caseData = result.cases || {};
    const bcr = toNum(kpis.bcr);
    const probability = asPercent(kpis.monte_carlo_p_bcr_gt_1);

    element.innerHTML = `<div class="stack">
      <section class="card card--cream overview-hero" aria-labelledby="overview-title">
        <div class="hero-main">
          <p class="eyebrow">Appraisal summary</p>
          <h2 id="overview-title">${esc(meta.name || 'Scenario appraisal')}</h2>
          <p class="hero-desc">${esc(meta.description || '')}</p>
          <p class="hero-meta">
            <span>Price base ${esc(meta.price_base ?? '–')}</span>
            <span>${esc(meta.horizon_years ?? '–')}-year appraisal</span>
            <span>Generated ${esc(formatDateLong(meta.generated_at) || '–')}</span>
          </p>
        </div>
        <div class="hero-side">
          <p class="hero-label">Value for money</p>
          ${vfmChip(kpis.vfm_rating)}
          <p class="hero-bcr">BCR ${bcr === null ? '–' : fmtNum(bcr, 2)}</p>
          <p class="hero-prob">Probability BCR &gt; 1: ${probability === null ? '–' : fmtPct(probability, 0)}</p>
        </div>
      </section>

      <section aria-labelledby="kpi-title">
        <div class="section-head"><h2 class="section-title" id="kpi-title">Key indicators</h2></div>
        <div class="kpi-grid">${kpiTiles(kpis)}</div>
      </section>

      ${dataStatusCard()}

      <section aria-labelledby="cases-title">
        <div class="section-head"><h2 class="section-title" id="cases-title">The five cases</h2></div>
        <div class="cases-grid">${CASE_ORDER.map((key) => renderCaseCard(key, caseData[key])).join('')}</div>
      </section>
    </div>`;
  }

  /* ---------------------------------------------------------------------- *
   * Map
   * ---------------------------------------------------------------------- */
  function corridorStyle(mode) {
    const value = String(mode ?? '').toLowerCase();
    if (value.includes('stop')) return { key: 'stopping-bus', label: 'Stopping bus', colour: '#008080' };
    if (value.includes('rail') || value.includes('train') || value.includes('tube')) return { key: 'rail', label: 'Rail', colour: '#0000CD' };
    if (value.includes('bus')) return { key: 'bus', label: 'Bus', colour: '#C71585' };
    if (value.includes('cycle') || value.includes('bike')) return { key: 'cycle', label: 'Cycle', colour: '#15803D' };
    if (value.includes('car')) return { key: 'car', label: 'Car', colour: '#FF4500' };
    return { key: value || 'other', label: titleCase(mode || 'Other'), colour: '#708090' };
  }

  function accessClasses(values) {
    const finite = values.filter((value) => isNum(value));
    if (!finite.length) return [];
    const min = Math.min(...finite);
    const max = Math.max(...finite);
    if (min === max) return [{ lo: min, hi: max, colour: ACCESS_RAMP[2], label: fmtSignedPct(min) }];
    const step = (max - min) / ACCESS_RAMP.length;
    return ACCESS_RAMP.map((colour, index) => {
      const lo = min + step * index;
      const hi = index === ACCESS_RAMP.length - 1 ? max : min + step * (index + 1);
      return { lo, hi, colour, label: `${fmtNum(lo, 1)} to ${fmtNum(hi, 1)}%` };
    });
  }

  function classFor(value, classes) {
    const number = toNum(value);
    if (number === null || !classes.length) return null;
    for (let index = classes.length - 1; index >= 0; index -= 1) {
      if (number >= classes[index].lo) return classes[index];
    }
    return classes[0];
  }

  /* ---------------------------------------------------------------------- *
   * Leaflet map over offline XYZ tiles (served by /tiles/{z}/{x}/{y}.png)
   * ---------------------------------------------------------------------- */
  const L = window.L;

  // High-contrast network palette; Imperial blue stays for UI chrome only.
  const MAP_PALETTE = {
    existing: { colour: '#64748B', weight: 2.5, label: 'Baseline service' },
    proposed: { colour: '#D9480F', weight: 5, label: 'Proposed new service' },
    upgraded: { colour: '#0F766E', weight: 4.5, label: 'Upgraded service' },
    bypassed: { colour: '#B91C1C', label: 'Bypassed station' },
  };

  const SERVICE_CLASSES = [
    ['existing', 'Existing'],
    ['proposed', 'Proposed New'],
    ['upgraded', 'Upgraded'],
    ['bypassed', 'Bypassed'],
  ];
  const SERVICE_CLASS_LABELS = Object.fromEntries(SERVICE_CLASSES);

  let mapInstance = null;
  let mapLayers = null;

  function serviceClass(service) {
    if (!service) return 'existing';
    if (service.in_scheme === false) return 'bypassed';
    if (service.in_base === true && service.policy_target === true) return 'upgraded';
    if (service.in_base !== true) return 'proposed';
    return 'existing';
  }

  function osmLayer() {
    return L.tileLayer('/tiles/{z}/{x}/{y}.png', {
      className: 'basemap-layer',
      minZoom: 9,
      maxZoom: 19,
      maxNativeZoom: 14,
    });
  }

  function schematicLayer() {
    const layer = L.gridLayer({ className: 'basemap-layer basemap-layer--schematic', minZoom: 9, maxZoom: 19 });
    layer.createTile = function createTile() {
      const size = this.getTileSize();
      const tile = document.createElement('canvas');
      tile.width = size.x;
      tile.height = size.y;
      const context = tile.getContext('2d');
      context.fillStyle = '#F5F5F5';
      context.fillRect(0, 0, size.x, size.y);
      context.strokeStyle = 'rgba(112, 128, 144, 0.3)';
      context.lineWidth = 1;
      context.strokeRect(0.5, 0.5, size.x - 1, size.y - 1);
      return tile;
    };
    return layer;
  }

  function setBasemap(value) {
    if (!value || state.map.basemap === value) return;
    state.map.basemap = value;
    if (mapInstance && mapLayers) {
      mapInstance.removeLayer(mapLayers.tiles);
      mapLayers.tiles = value === 'schematic' ? schematicLayer() : osmLayer();
      mapLayers.tiles.addTo(mapInstance);
    }
    $$('[data-basemap]').forEach((button) => button.setAttribute('aria-pressed', String(button.getAttribute('data-basemap') === value)));
    const attribution = $('.map-attribution');
    if (attribution) attribution.hidden = value !== 'osm';
  }

  function updateMapZoomLabel() {
    const level = $('#map-zoom-level');
    if (level) level.textContent = mapInstance ? `z${mapInstance.getZoom()}` : '';
  }

  function renderMapTab() {
    const element = $('#panel-map');
    if (!element) return;
    // The Leaflet instance is rebuilt whenever the tab re-renders; the view is kept in state.
    if (mapInstance) {
      mapInstance.remove();
      mapInstance = null;
    }
    mapLayers = null;
    if (gatePanel(element, 'map')) return;
    const authoring = authoringActive();
    const mapData = authoring ? workingMapData() : (state.result.map || {});
    const zones = (Array.isArray(mapData.zones) ? mapData.zones : []).filter((zone) => toNum(zone.lon) !== null && toNum(zone.lat) !== null);
    const stations = (Array.isArray(mapData.stations) ? mapData.stations : []).filter((station) => toNum(station.lon) !== null && toNum(station.lat) !== null);
    const corridors = Array.isArray(mapData.corridors) ? mapData.corridors : [];

    if (!zones.length && !stations.length) {
      element.innerHTML = `<div class="card">${stateBlock('empty', 'No map data', 'This scenario does not include zone or station coordinates.')}</div>`;
      return;
    }

    const maxPopulation = Math.max(1, ...zones.map((zone) => toNum(zone.population) ?? 0));
    const classes = accessClasses(zones.map((zone) => toNum(zone.delta_access_pct)).filter((value) => value !== null));

    const presentKeys = new Set(corridors.map((corridor) => corridorStyle(corridor.mode).key));
    const extraLegend = [];
    corridors.forEach((corridor) => {
      const style = corridorStyle(corridor.mode);
      if (!CORRIDOR_LEGEND.some((entry) => entry.key === style.key) && !extraLegend.some((entry) => entry.key === style.key)) {
        extraLegend.push({ key: style.key, label: style.label, colour: style.colour });
      }
    });
    const modeLegendMarkup = [...CORRIDOR_LEGEND, ...extraLegend].map((entry) => {
      const absent = !presentKeys.has(entry.key);
      return `<li${absent ? ' class="is-absent"' : ''}><span class="legend-swatch" style="background:${entry.colour}"></span>${esc(entry.label)}${absent ? '<span class="sr-only"> (not in this scenario)</span>' : ''}</li>`;
    }).join('');
    const zoneLegendMarkup = classes.map((klass) => `<div class="zone-legend-row"><i style="background:${klass.colour}"></i>${esc(klass.label)}</div>`).join('');
    const classLegendMarkup = SERVICE_CLASSES.map(([key, label]) => {
      if (key === 'bypassed') return `<li><span class="legend-x" aria-hidden="true">×</span>${esc(label)} station</li>`;
      const palette = MAP_PALETTE[key];
      return `<li><span class="legend-line" style="border-top-color:${palette.colour};border-top-width:${palette.weight}px"></span>${esc(label)}</li>`;
    }).join('');

    const description = `Map of ${zones.length} zones, ${stations.length} stations and ${corridors.length} corridors over the local basemap. Baseline services are slate, proposed new services vermilion, upgraded services teal, cycle lanes green, and bypassed stations carry a crimson X. Drag to pan, scroll to zoom, switch the basemap and select a station for details.`;

    const carPct = (value) => {
      const number = toNum(value);
      if (number === null) return '–';
      return fmtPct(number <= 1 ? number * 100 : number, 0);
    };
    const stationRows = stations.map((station) => {
      const modes = Array.isArray(station.modes) ? station.modes : station.modes ? [station.modes] : [];
      return `<tr><td>${esc(station.name || station.id)}</td><td>${esc(modes.join(', ') || '–')}</td><td>${station.base ? 'Yes' : 'No'}</td><td>${station.scheme ? 'Yes' : 'No'}</td></tr>`;
    }).join('');
    const zoneRows = zones.map((zone) => `<tr><td>${esc(zone.name || zone.id)}</td><td class="num">${fmtNum(zone.population, 0)}</td><td class="num">${esc(zone.imd_decile ?? '–')}</td><td class="num">${carPct(zone.car_ownership)}</td><td class="num">${fmtSignedPct(zone.delta_access_pct)}</td><td class="num">${fmtMoney(zone.benefit_m)}</td></tr>`).join('');
    const corridorRows = corridors.map((corridor) => `<tr><td>${esc(corridor.service || corridor.id)}</td><td>${esc(corridorStyle(corridor.mode).label)}</td><td>${esc(SERVICE_CLASS_LABELS[serviceClass(corridor)] || '–')}</td><td>${corridor.in_base ? 'Yes' : 'No'}</td><td>${corridor.in_scheme ? 'Yes' : 'No'}</td></tr>`).join('');
    const networkTables = `<details class="chart-data">
      <summary>Data tables</summary>
      ${stationRows ? `<div class="table-wrap"><table class="data-table"><caption>Stations shown on the map.</caption><thead><tr><th scope="col">Station</th><th scope="col">Modes</th><th scope="col">In base</th><th scope="col">In scheme</th></tr></thead><tbody>${stationRows}</tbody></table></div>` : ''}
      ${zoneRows ? `<div class="table-wrap"><table class="data-table"><caption>Zones by population, deprivation, car ownership, accessibility change and annual benefit (£ million).</caption><thead><tr><th scope="col">Zone</th><th scope="col" class="num">Population</th><th scope="col" class="num">IMD decile</th><th scope="col" class="num">Car ownership</th><th scope="col" class="num">Access change</th><th scope="col" class="num">Benefit</th></tr></thead><tbody>${zoneRows}</tbody></table></div>` : ''}
      ${corridorRows ? `<div class="table-wrap"><table class="data-table"><caption>Corridors shown on the map.</caption><thead><tr><th scope="col">Service</th><th scope="col">Mode</th><th scope="col">Classification</th><th scope="col">In base</th><th scope="col">In scheme</th></tr></thead><tbody>${corridorRows}</tbody></table></div>` : ''}
    </details>`;

    element.innerHTML = `<div class="stack">
      <section class="card" aria-labelledby="map-title">
        <div class="card-head">
          <div>
            <p class="eyebrow">Network</p>
            <h2 id="map-title">Corridor map</h2>
            <p class="card-sub">Zones are sized by population; corridors follow their stop sequences.</p>
          </div>
        </div>
        ${renderAuthoringBar()}
        <div class="map-toolbar">
          <div class="map-actions" role="group" aria-label="Map zoom">
            <button type="button" class="icon-btn" data-map-action="zoom-in" aria-label="Zoom in">+</button>
            <button type="button" class="icon-btn" data-map-action="zoom-out" aria-label="Zoom out">−</button>
            <button type="button" class="icon-btn icon-btn--text" data-map-action="reset">Reset</button>
            <span class="map-zoom" id="map-zoom-level"></span>
          </div>
          <label class="toggle" for="zone-colour-toggle">
            <input type="checkbox" id="zone-colour-toggle"${state.map.colourZones ? ' checked' : ''}>
            Colour zones by accessibility change
          </label>
          <div class="segmented" role="group" aria-label="Basemap">
            <button type="button" class="seg-btn" data-basemap="osm" aria-pressed="${state.map.basemap === 'osm'}">OSM</button>
            <button type="button" class="seg-btn" data-basemap="schematic" aria-pressed="${state.map.basemap === 'schematic'}">Schematic</button>
          </div>
        </div>
        <div class="map-wrap">
          <div id="leaflet-map" class="map-canvas" role="region" aria-label="${escAttr(description)}"></div>
          <div class="map-legend" aria-label="Map legend">
            <h3>Services</h3>
            <ul>${classLegendMarkup}</ul>
            <div class="legend-toggles">
              <h3>Layers</h3>
              <label class="toggle"><input type="checkbox" data-layer-toggle="zones"${state.map.layers.zones !== false ? ' checked' : ''}> Zones</label>
              <label class="toggle"><input type="checkbox" data-layer-toggle="corridors"${state.map.layers.corridors !== false ? ' checked' : ''}> Corridors</label>
              <label class="toggle"><input type="checkbox" data-layer-toggle="stations"${state.map.layers.stations !== false ? ' checked' : ''}> Stations</label>
            </div>
            <div class="legend-toggles">
              <h3>Corridor modes</h3>
              <ul>${modeLegendMarkup}</ul>
            </div>
            <div class="zone-legend" id="zone-legend"${state.map.colourZones ? '' : ' hidden'}>
              <h3>Accessibility change</h3>
              ${zoneLegendMarkup || '<div class="zone-legend-row">No data</div>'}
            </div>
          </div>
          <div class="map-tooltip" id="station-tooltip" role="status" aria-live="polite" hidden></div>
          <div class="map-attribution"${state.map.basemap === 'osm' ? '' : ' hidden'}>© OpenStreetMap contributors</div>
        </div>
        <p class="map-hint">Drag to pan, scroll to zoom. Stations are reachable with Tab and open with Enter or Space.</p>
        ${networkTables}
      </section>
    </div>`;

    mountMap(element, { zones, stations, corridors, classes, maxPopulation }, authoring);
    bindMapControls(element);
    restoreStationTooltip();
  }

  function mountMap(element, data, authoring) {
    const host = $('#leaflet-map', element);
    if (!host || !L) return;
    const map = L.map(host, {
      zoomControl: false,
      attributionControl: false,
      minZoom: 9,
      maxZoom: 19,
    });
    mapInstance = map;

    const points = [...data.zones, ...data.stations]
      .map((point) => (toNum(point.lat) !== null && toNum(point.lon) !== null ? L.latLng(Number(point.lat), Number(point.lon)) : null))
      .filter(Boolean);
    const bounds = points.length ? L.latLngBounds(points) : null;

    const view = state.map.view;
    if (view && isNum(view.lat) && isNum(view.lng)) {
      map.setView(L.latLng(view.lat, view.lng), isNum(view.zoom) ? view.zoom : 13);
    } else if (bounds && bounds.isValid()) {
      map.fitBounds(bounds.pad(0.08), { maxZoom: 14 });
    } else {
      map.setView(L.latLng(51.5072, -0.1276), 11);
    }

    const layers = {
      tiles: state.map.basemap === 'schematic' ? schematicLayer() : osmLayer(),
      groups: { zones: L.layerGroup(), corridors: L.layerGroup(), stations: L.layerGroup() },
      zoneEntries: [],
      corridorLayers: new Map(),
      bounds,
    };
    layers.tiles.addTo(map);
    Object.entries(layers.groups).forEach(([key, group]) => {
      if (state.map.layers[key] !== false) group.addTo(map);
    });
    mapLayers = layers;

    map.on('moveend zoomend', () => {
      if (!host.offsetWidth || !host.offsetHeight) return;
      const centre = map.getCenter();
      state.map.view = { lat: centre.lat, lng: centre.lng, zoom: map.getZoom() };
      updateMapZoomLabel();
    });
    map.on('move zoom', positionStationTooltip);

    // Authoring: a plain map click places a stop (lon first for placeStation).
    map.on('click', (event) => {
      if (!authoringActive() || state.studio.authoring.mode !== 'station') return;
      placeStation(event.latlng.lng, event.latlng.lat);
    });

    const lookups = new Map();
    data.stations.forEach((station) => lookups.set(String(station.id), station));
    data.zones.forEach((zone) => lookups.set(String(zone.id), zone));

    // Zones: population-scaled bubbles, accessibility-change fill.
    const shockMode = authoring && state.studio.authoring.mode === 'shock';
    data.zones.forEach((zone) => {
      const lat = toNum(zone.lat);
      const lon = toNum(zone.lon);
      if (lat === null || lon === null) return;
      const population = toNum(zone.population) ?? 0;
      const radius = 5 + Math.sqrt(population / data.maxPopulation) * 18;
      const klass = classFor(toNum(zone.delta_access_pct), data.classes);
      const accessFill = klass ? klass.colour : '#FFFFFF';
      const marker = L.circleMarker(L.latLng(lat, lon), {
        radius,
        className: `zone-bubble${shockMode ? ' is-authoring' : ''}`,
        color: '#708090',
        weight: 1,
        opacity: 0.55,
        fillColor: state.map.colourZones ? accessFill : '#FFFFFF',
        fillOpacity: 0.85,
        bubblingMouseEvents: false,
      });
      marker.bindTooltip(esc(`${zone.name || zone.id}: population ${fmtNum(population, 0)}, accessibility change ${fmtSignedPct(zone.delta_access_pct)}`), { direction: 'top' });
      marker.addTo(layers.groups.zones);
      if (shockMode) {
        marker.on('click', () => applyShock(zone.id));
        const zoneElement = marker.getElement();
        if (zoneElement) {
          zoneElement.setAttribute('tabindex', '0');
          zoneElement.setAttribute('role', 'button');
          zoneElement.setAttribute('aria-label', `${zone.name || zone.id}: assign zonal shock`);
          zoneElement.addEventListener('keydown', (event) => {
            if (event.key !== 'Enter' && event.key !== ' ') return;
            event.preventDefault();
            applyShock(zone.id);
          });
        }
      }
      layers.zoneEntries.push({ marker, accessFill });
    });

    // Corridors: polylines through their stop sequences, classified by service state.
    data.corridors.forEach((corridor) => {
      const path = (Array.isArray(corridor.path) ? corridor.path : [])
        .map((id) => lookups.get(String(typeof id === 'object' && id ? id.id : id)))
        .filter((point) => point && toNum(point.lat) !== null && toNum(point.lon) !== null)
        .map((point) => L.latLng(Number(point.lat), Number(point.lon)));
      if (path.length < 2) return;
      const klass = serviceClass(corridor);
      const isCycle = String(corridor.mode || '').toLowerCase().includes('cycle');
      const palette = isCycle
        ? { colour: '#15803D', weight: 3.5, label: 'Cycle lane' }
        : MAP_PALETTE[klass === 'bypassed' ? 'existing' : klass] || MAP_PALETTE.existing;
      const entries = [];
      if (klass === 'proposed' || isCycle) {
        const halo = L.polyline(path, { color: '#FFFFFF', weight: isCycle ? 7 : 9, opacity: 0.85, lineCap: 'round', lineJoin: 'round', interactive: false }).addTo(layers.groups.corridors);
        entries.push({ layer: halo, weight: isCycle ? 7 : 9, opacity: 0.85 });
      }
      const line = L.polyline(path, {
        color: palette.colour,
        weight: palette.weight,
        opacity: klass === 'bypassed' ? 0.55 : 0.92,
        dashArray: klass === 'bypassed' ? '7 6' : (isCycle ? '9 4' : null),
        lineCap: 'round',
        lineJoin: 'round',
      }).addTo(layers.groups.corridors);
      line.bindTooltip(esc(`${corridor.service || corridor.id} (${corridorStyle(corridor.mode).label})`), { sticky: true });
      entries.push({ layer: line, weight: palette.weight, opacity: klass === 'bypassed' ? 0.55 : 0.92 });
      layers.corridorLayers.set(String(corridor.id), entries);
    });

    // Stations: keyboard-reachable divIcon markers; bypassed stops carry a crimson X.
    data.stations.forEach((station) => {
      const lat = toNum(station.lat);
      const lon = toNum(station.lon);
      if (lat === null || lon === null) return;
      const modes = Array.isArray(station.modes) ? station.modes : station.modes ? [station.modes] : [];
      const style = modes.length ? corridorStyle(modes[0]) : { colour: '#708090', label: 'Station' };
      const interchange = modes.length > 1 || Boolean(station.interchange);
      const bypassed = Boolean(station.bypassed);
      const selected = String(station.id) === String(state.map.selected);
      const network = station.base && station.scheme
        ? 'Served in base and scheme'
        : station.base ? 'Base network only' : station.scheme ? 'Scheme network only' : 'Not served';
      const label = `${station.name || station.id}, ${modes.length ? modes.join(', ') : 'station'}, ${network}${bypassed ? ', bypassed in the scheme case' : ''}`;
      const dot = bypassed
        ? `<span class="station-dot station-dot--bypassed${selected ? ' is-selected' : ''}"><span class="station-x" aria-hidden="true">×</span></span>`
        : `<span class="station-dot${selected ? ' is-selected' : ''}" style="--station-colour:${interchange ? '#FFFFFF' : style.colour};--station-fill:${interchange ? '#000080' : '#FFFFFF'};--station-width:${interchange ? '2px' : '2.5px'}"></span>`;
      const marker = L.marker(L.latLng(lat, lon), {
        icon: L.divIcon({ className: 'station', html: dot, iconSize: [30, 30], iconAnchor: [15, 15] }),
        keyboard: false,
        bubblingMouseEvents: false,
        title: label,
      });
      marker.addTo(layers.groups.stations);
      const markerElement = marker.getElement();
      if (markerElement) {
        markerElement.setAttribute('data-station-id', station.id);
        markerElement.setAttribute('data-bypassed', String(bypassed));
        markerElement.setAttribute('tabindex', '0');
        markerElement.setAttribute('role', 'button');
        markerElement.setAttribute('aria-label', label);
        markerElement.addEventListener('keydown', (event) => {
          if (event.key !== 'Enter' && event.key !== ' ') return;
          event.preventDefault();
          handleStationActivate(station.id);
        });
      }
      marker.on('click', () => handleStationActivate(station.id));
    });

    applyCorridorHighlight();
    updateMapZoomLabel();
    // applyView() may unhide the panel after this mount, so size-check on the next frame.
    requestAnimationFrame(() => {
      if (mapInstance !== map) return;
      map.invalidateSize();
      if (!state.map.view && bounds && bounds.isValid()) map.fitBounds(bounds.pad(0.08), { maxZoom: 14 });
    });
  }

  function handleStationActivate(stationId) {
    if (authoringActive()) {
      const mode = state.studio.authoring.mode;
      if (mode === 'link') {
        state.map.selected = String(stationId);
        toggleLinkStop(stationId);
        return;
      }
      if (mode === 'bypass') {
        state.map.selected = String(stationId);
        toggleBypass(stationId);
        return;
      }
      if (mode === 'station') {
        state.map.selected = String(stationId);
        state.studio.authoring.selectedStation = stationId;
        renderAll();
        return;
      }
    }
    selectStation(stationId);
  }

  function bindMapControls(element) {
    $$('[data-map-action]', element).forEach((button) => {
      button.addEventListener('click', () => {
        if (!mapInstance) return;
        const action = button.getAttribute('data-map-action');
        if (action === 'zoom-in') mapInstance.zoomIn();
        else if (action === 'zoom-out') mapInstance.zoomOut();
        else {
          state.map.view = null;
          if (mapLayers?.bounds?.isValid()) mapInstance.fitBounds(mapLayers.bounds.pad(0.08), { maxZoom: 14 });
        }
      });
    });

    const toggle = $('#zone-colour-toggle');
    if (toggle) {
      toggle.addEventListener('change', () => {
        state.map.colourZones = toggle.checked;
        if (mapLayers) {
          mapLayers.zoneEntries.forEach(({ marker, accessFill }) => {
            marker.setStyle({ fillColor: toggle.checked ? accessFill : '#FFFFFF' });
          });
        }
        const legend = $('#zone-legend');
        if (legend) legend.hidden = !toggle.checked;
      });
    }

    $$('[data-basemap]', element).forEach((button) => {
      button.addEventListener('click', () => setBasemap(button.getAttribute('data-basemap')));
    });

    $$('[data-layer-toggle]', element).forEach((input) => {
      input.addEventListener('change', () => {
        const key = input.dataset.layerToggle;
        state.map.layers[key] = input.checked;
        if (!mapInstance || !mapLayers) return;
        const group = mapLayers.groups[key];
        if (!group) return;
        if (input.checked) group.addTo(mapInstance);
        else mapInstance.removeLayer(group);
      });
    });

    const wrap = $('.map-wrap', element);
    if (wrap) {
      wrap.addEventListener('click', (event) => {
        if (event.target.closest?.('[data-tooltip-close]')) clearStation();
      });
    }
  }

  function applyCorridorHighlight() {
    if (!mapLayers) return;
    mapLayers.corridorLayers.forEach((entries, id) => {
      const highlighted = state.map.highlight !== null && String(id) === String(state.map.highlight);
      const dimmed = state.map.highlight !== null && !highlighted;
      entries.forEach((entry) => {
        entry.layer.setStyle({
          weight: highlighted ? entry.weight + 3 : entry.weight,
          opacity: dimmed ? 0.25 : entry.opacity,
        });
        if (highlighted) entry.layer.bringToFront();
      });
    });
  }

  function stationById(id) {
    if (authoringActive()) {
      const working = workingMapData().stations;
      const match = working.find((station) => String(station.id) === String(id));
      if (match) return match;
    }
    const stations = state.result?.map?.stations;
    return Array.isArray(stations) ? stations.find((station) => String(station.id) === String(id)) : null;
  }

  function selectStation(id) {
    if (String(state.map.selected) === String(id)) {
      clearStation();
      return;
    }
    state.map.selected = String(id);
    const station = stationById(id);
    if (!station) return;
    updateStationSelection();
    showStationTooltip(station);
    updateServiceStationHighlight();
  }

  function clearStation() {
    state.map.selected = null;
    updateStationSelection();
    updateServiceStationHighlight();
    const tooltip = $('#station-tooltip');
    if (tooltip) {
      tooltip.hidden = true;
      tooltip.innerHTML = '';
    }
  }

  function updateStationSelection() {
    $$('.station').forEach((group) => {
      const dot = group.querySelector('.station-dot');
      if (!dot) return;
      dot.classList.toggle('is-selected', group.getAttribute('data-station-id') === String(state.map.selected));
    });
  }

  function showStationTooltip(station) {
    const tooltip = $('#station-tooltip');
    if (!tooltip) return;
    const modes = Array.isArray(station.modes) ? station.modes : station.modes ? [station.modes] : [];
    const network = station.base && station.scheme
      ? 'Served in base and scheme'
      : station.base ? 'Base network only' : station.scheme ? 'Scheme network only' : 'Not served';
    tooltip.innerHTML = `<div class="tooltip-head">
        <h3>${esc(station.name || station.id)}</h3>
        <button type="button" class="tooltip-close" data-tooltip-close aria-label="Close station details">×</button>
      </div>
      <dl class="tooltip-list">
        <div><dt>Modes</dt><dd>${esc(modes.length ? modes.join(', ') : 'Not specified')}</dd></div>
        <div><dt>Network</dt><dd>${esc(network)}</dd></div>
        <div><dt>Location</dt><dd>${esc(`${fmtNum(station.lat, 4)}, ${fmtNum(station.lon, 4)}`)}</dd></div>
      </dl>`;
    tooltip.hidden = false;
    positionStationTooltip();
  }

  function restoreStationTooltip() {
    if (!state.map.selected) return;
    const station = stationById(state.map.selected);
    if (!station) {
      state.map.selected = null;
      return;
    }
    updateStationSelection();
    showStationTooltip(station);
  }

  function positionStationTooltip() {
    const wrap = $('.map-wrap');
    const tooltip = $('#station-tooltip');
    if (!wrap || !tooltip || tooltip.hidden || !state.map.selected || !mapInstance) return;
    if (!wrap.offsetWidth || !wrap.offsetHeight) return;
    // Cheap lookup: this runs on every map move, so avoid rebuilding the authoring network.
    const source = authoringActive()
      ? (state.studio.working?.stations || [])
      : (Array.isArray(state.result?.map?.stations) ? state.result.map.stations : []);
    const station = source.find((item) => String(item.id) === String(state.map.selected));
    const lat = toNum(station?.lat);
    const lon = toNum(station?.lon);
    if (lat === null || lon === null) return;
    const point = mapInstance.latLngToContainerPoint(L.latLng(lat, lon));
    const tooltipWidth = tooltip.offsetWidth;
    const tooltipHeight = tooltip.offsetHeight;
    let left = point.x + 16;
    let top = point.y - tooltipHeight / 2;
    left = Math.max(8, Math.min(left, wrap.clientWidth - tooltipWidth - 8));
    top = Math.max(8, Math.min(top, wrap.clientHeight - tooltipHeight - 8));
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }
  /* ---------------------------------------------------------------------- *
   * Demand
   * ---------------------------------------------------------------------- */
  function simpleMetricTable(caption, rows, ariaLabel) {
    return `<div class="table-wrap" tabindex="0" role="region" aria-label="${escAttr(ariaLabel || caption)}">
      <table class="data-table">
        <caption>${esc(caption)}</caption>
        <thead><tr><th scope="col">Metric</th><th scope="col" class="num">Value</th></tr></thead>
        <tbody>${rows.map(([label, value]) => `<tr><th scope="row">${esc(label)}</th><td class="num">${esc(value)}</td></tr>`).join('')}</tbody>
      </table>
    </div>`;
  }

  function modeShareChart(data) {
    const base = data?.base || {};
    const scheme = data?.scheme || {};
    const modes = [...new Set([...Object.keys(base), ...Object.keys(scheme)])];
    if (!modes.length) return stateBlock('empty', 'No mode-share data', 'The server did not return mode shares for this scenario.');

    const W = 720;
    const labelW = 92;
    const valueW = 150;
    const padR = 16;
    const padT = 26;
    const rowH = 44;
    const axisH = 34;
    const H = padT + modes.length * rowH + axisH;
    const trackW = W - labelW - valueW - padR;
    const x = (value) => labelW + Math.max(0, Math.min(1, value)) * trackW;
    const axisY = padT + modes.length * rowH + 4;

    const shifts = modes.map((mode) => {
      const b = toNum(base[mode]) ?? 0;
      const s = toNum(scheme[mode]) ?? 0;
      return { mode, base: b, scheme: s, diff: (s - b) * 100 };
    }).sort((a, b) => Math.abs(b.diff) - Math.abs(a.diff));
    const top = shifts[0];
    const summary = top
      ? `Base versus scheme mode share. The largest shift is ${titleCase(top.mode)}, from ${fmtPct(top.base * 100)} to ${fmtPct(top.scheme * 100)} (${top.diff > 0 ? '+' : ''}${fmtNum(top.diff, 1)} percentage points).`
      : 'Base versus scheme mode share.';

    const rows = modes.map((mode, index) => {
      const colour = MODE_COLOURS[mode] || SERIES[index % SERIES.length];
      const y = padT + index * rowH;
      const b = Math.max(0, Math.min(1, toNum(base[mode]) ?? 0));
      const s = Math.max(0, Math.min(1, toNum(scheme[mode]) ?? 0));
      return `<text x="${labelW - 10}" y="${y + 20}" text-anchor="end" class="svg-label">${esc(titleCase(mode))}</text>
        <rect x="${labelW}" y="${y + 5}" width="${trackW}" height="22" fill="#F5F5F5"/>
        <rect x="${labelW}" y="${y + 7}" width="${(b * trackW).toFixed(1)}" height="8" fill="${colour}" opacity="0.35"><title>${esc(`${titleCase(mode)} base share ${fmtPct(b * 100)}`)}</title></rect>
        <rect x="${labelW}" y="${y + 17}" width="${(s * trackW).toFixed(1)}" height="10" fill="${colour}"><title>${esc(`${titleCase(mode)} scheme share ${fmtPct(s * 100)}`)}</title></rect>
        <text x="${labelW + trackW + 10}" y="${y + 21}" class="svg-muted">${fmtPct(b * 100)} → ${fmtPct(s * 100)}</text>`;
    }).join('');

    const ticks = [0, 0.25, 0.5, 0.75, 1].map((tick) => `<line x1="${x(tick)}" x2="${x(tick)}" y1="${axisY}" y2="${axisY + 4}" stroke="#708090" stroke-opacity="0.5"/>
      <text x="${x(tick)}" y="${axisY + 18}" text-anchor="middle" class="svg-muted">${Math.round(tick * 100)}%</text>`).join('');

    const tableRows = shifts.map((row) => `<tr><td>${esc(titleCase(row.mode))}</td><td class="num">${fmtPct(row.base * 100)}</td><td class="num">${fmtPct(row.scheme * 100)}</td><td class="num">${row.diff > 0 ? '+' : ''}${fmtNum(row.diff, 1)} pp</td></tr>`).join('');

    return `<figure class="chart-figure">
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="mode-share-title mode-share-desc">
        <title id="mode-share-title">Mode share, base and scheme</title>
        <desc id="mode-share-desc">${esc(summary)}</desc>
        ${rows}
        <line x1="${labelW}" x2="${labelW + trackW}" y1="${axisY}" y2="${axisY}" stroke="#708090" stroke-opacity="0.4"/>
        ${ticks}
        <text x="${labelW + trackW / 2}" y="${H - 2}" text-anchor="middle" class="svg-axis-title">Share of trips</text>
      </svg>
      <figcaption class="chart-summary">${esc(summary)} Light bars are the base network; solid bars are the scheme.</figcaption>
      <div class="chart-legend"><span><i class="swatch-block" style="background:#0000CD;opacity:.35"></i>Base</span><span><i class="swatch-block" style="background:#0000CD"></i>Scheme</span></div>
      <details class="chart-data">
        <summary>Data table</summary>
        <table class="data-table">
          <caption>Mode share by network (share of trips).</caption>
          <thead><tr><th scope="col">Mode</th><th scope="col" class="num">Base</th><th scope="col" class="num">Scheme</th><th scope="col" class="num">Change</th></tr></thead>
          <tbody>${tableRows}</tbody>
        </table>
      </details>
    </figure>`;
  }

  function renderDemand() {
    const element = $('#panel-demand');
    if (!element || gatePanel(element, 'demand')) return;
    const tables = state.result.tables || {};
    const modeShare = tables.mode_share;
    const demand = tables.demand || {};
    const access = tables.accessibility || {};

    const demandRows = [
      ['Base network', `${fmtNum(demand.trips_base_daily, 0)} trips/day`],
      ['Scheme network', `${fmtNum(demand.trips_scheme_daily, 0)} trips/day`],
      ['Change (scheme − base)', `${(toNum(demand.trips_delta_daily) ?? 0) > 0 ? '+' : ''}${fmtNum(demand.trips_delta_daily, 0)} trips/day`],
    ];
    const accessRows = [
      ['Mean accessibility index, base', fmtNum(access.base_mean, 3)],
      ['Mean accessibility index, scheme', fmtNum(access.scheme_mean, 3)],
      ['Change', fmtSignedPct(access.change_pct)],
    ];

    element.innerHTML = `<div class="stack">
      <section class="card chart-card" aria-labelledby="mode-share-heading">
        <div class="card-head">
          <div>
            <p class="eyebrow">Demand</p>
            <h2 id="mode-share-heading">Mode share</h2>
            <p class="card-sub">How travellers split between modes in the base and scheme networks.</p>
          </div>
        </div>
        ${modeShare ? modeShareChart(modeShare) : stateBlock('empty', 'No mode-share data', 'The server did not return mode shares for this scenario.')}
      </section>
      <div class="grid-2">
        <section class="card" aria-labelledby="demand-table-title">
          <div class="card-head"><div><h2 id="demand-table-title">Daily demand</h2><p class="card-sub">Trips across the study area.</p></div></div>
          ${Object.keys(demand).length ? simpleMetricTable('Daily trips by network.', demandRows, 'Daily demand table') : stateBlock('empty', 'No demand data', 'The server did not return demand figures.')}
        </section>
        <section class="card" aria-labelledby="access-table-title">
          <div class="card-head"><div><h2 id="access-table-title">Accessibility</h2><p class="card-sub">Mean accessibility index across zones.</p></div></div>
          ${Object.keys(access).length ? simpleMetricTable('Mean accessibility index, base and scheme, with the percentage change.', accessRows, 'Accessibility table') : stateBlock('empty', 'No accessibility data', 'The server did not return accessibility figures.')}
        </section>
      </div>
    </div>`;
  }

  /* ---------------------------------------------------------------------- *
   * Appraisal tables
   * ---------------------------------------------------------------------- */
  function renderAppraisal() {
    const element = $('#appraisal-main');
    if (!element || gatePanel(element, 'appraisal')) return;
    const result = state.result;
    const ast = result.ast || {};
    const tee = result.tee || {};
    const accounts = result.public_accounts || {};
    const amcb = result.amcb || {};

    const astColumns = Array.isArray(ast.columns) && ast.columns.length
      ? ast.columns
      : ['Impact area', 'Assessment', 'Monetised (GBP m PV)', 'Direction', 'Scale'];
    const astCaption = ast.caption || 'Appraisal summary table. Monetised values in £ million, present value.';

    const teeColumns = [
      { key: 'line_item', label: 'Line item' },
      { key: 'business', label: 'Business' },
      { key: 'commuter', label: 'Commuter' },
      { key: 'leisure', label: 'Leisure' },
      { key: 'total', label: 'Total' },
    ];
    const teeMoney = ['business', 'commuter', 'leisure', 'total'];

    const accountColumns = [
      { key: 'account', label: 'Account' },
      { key: 'capex', label: 'Capex' },
      { key: 'opex', label: 'Opex' },
      { key: 'fare_revenue', label: 'Fare revenue' },
      { key: 'grant', label: 'Grant' },
      { key: 'total', label: 'Total' },
    ];
    const accountMoney = ['capex', 'opex', 'fare_revenue', 'grant', 'total'];

    const amcbRows = Array.isArray(amcb.rows) ? amcb.rows : [];
    const amcbStrip = `<dl class="stat-strip">
      <div><dt>Benefits</dt><dd>${esc(fmtMoney(amcb.benefits_m))}</dd></div>
      <div><dt>Costs</dt><dd>${esc(fmtMoney(amcb.costs_m))}</dd></div>
      <div><dt>NPV</dt><dd>${esc(fmtMoney(amcb.npv_m))}</dd></div>
      <div><dt>BCR</dt><dd>${esc(toNum(amcb.bcr) === null ? '–' : fmtNum(amcb.bcr, 2))}</dd></div>
    </dl>`;

    element.innerHTML = `<div class="stack">
      <section class="card" aria-labelledby="ast-title">
        <div class="card-head"><div><p class="eyebrow">Appraisal</p><h2 id="ast-title">Appraisal summary table</h2><p class="card-sub">Impacts, monetised values and direction of effect.</p></div></div>
        ${Array.isArray(ast.rows) && ast.rows.length
          ? arrayTable(astCaption, astColumns, ast.rows, { moneyIndexes: [2] })
          : stateBlock('empty', 'No AST data', 'The server did not return an appraisal summary table.')}
      </section>

      <section class="card" aria-labelledby="tee-title">
        <div class="card-head"><div><p class="eyebrow">Appraisal</p><h2 id="tee-title">Transport economic efficiency</h2><p class="card-sub">Benefits by user group and cost category, £ million present value.</p></div></div>
        ${Array.isArray(tee.rows) && tee.rows.length
          ? objectTable({ caption: tee.caption || 'Transport economic efficiency (TEE), £ million present value.', columns: teeColumns, rows: tee.rows, total: tee.total, moneyKeys: teeMoney })
          : stateBlock('empty', 'No TEE data', 'The server did not return TEE figures.')}
      </section>

      <section class="card" aria-labelledby="pa-title">
        <div class="card-head"><div><p class="eyebrow">Appraisal</p><h2 id="pa-title">Public accounts</h2><p class="card-sub">Public-sector flows, £ million present value.</p></div></div>
        ${Array.isArray(accounts.rows) && accounts.rows.length
          ? objectTable({ caption: accounts.caption || 'Public accounts, £ million present value.', columns: accountColumns, rows: accounts.rows, total: accounts.total, moneyKeys: accountMoney })
          : stateBlock('empty', 'No public accounts data', 'The server did not return public account figures.')}
      </section>

      <section class="card" aria-labelledby="amcb-title">
        <div class="card-head"><div><p class="eyebrow">Appraisal</p><h2 id="amcb-title">Analysis of monetised costs and benefits</h2><p class="card-sub">The AMCB reconciles benefits and costs into the headline BCR.</p></div></div>
        ${amcbRows.length
          ? objectTable({
            caption: amcb.caption || 'Analysis of monetised costs and benefits (AMCB), £ million present value.',
            columns: ['category', 'type', 'value_m'],
            rows: amcbRows,
            moneyKeys: ['value_m'],
          })
          : stateBlock('empty', 'No AMCB data', 'The server did not return an AMCB.')}
        ${amcbRows.length ? amcbStrip : ''}
      </section>

      ${vfmCard(result.vfm)}
      ${carbonCard(result.carbon)}
    </div>`;
  }

  function vfmCard(vfm) {
    if (!vfm || typeof vfm !== 'object') return '';
    const presentation = vfm.presentation || {};
    const rows = [
      ['Initial BCR', fmtNum(vfm.initial_bcr, 2)],
      ['Adjusted BCR', fmtNum(vfm.adjusted_bcr, 2)],
      ['Indicative BCR', fmtNum(vfm.indicative_bcr, 2)],
      ['Single monetised BCR', fmtNum(presentation.single_bcr, 2)],
    ];
    return `<section class="card" aria-labelledby="vfm-title">
      <div class="card-head"><div><p class="eyebrow">Appraisal</p><h2 id="vfm-title">Value for money</h2><p class="card-sub">DfT ${esc(vfm.framework || '2024')} framework: three BCR levels and the single monetised presentation.</p></div></div>
      <div class="adv-chips">
        ${vfmChip(vfm.category || 'Not rated')}
        ${metricChip('Level used', titleCase(vfm.level_used || 'initial'))}
      </div>
      ${simpleMetricTable('BCR levels under the VfM framework.', rows, 'Value for money BCR levels')}
      ${presentation.note ? `<p class="adv-note">${esc(presentation.note)}</p>` : ''}
    </section>`;
  }

  function carbonCard(carbon) {
    if (!carbon || !carbon.enabled) return '';
    const pv = carbon.pv_m || {};
    const years = carbon.years || {};
    const periods = Object.entries(carbon.by_period_tonnes || {});
    const periodRows = periods.map(([label, value]) => [label, fmtNum(value, 1)]);
    const notes = Array.isArray(carbon.notes) ? carbon.notes.filter(Boolean) : [];
    return `<section class="card" aria-labelledby="carbon-title">
      <div class="card-head"><div><p class="eyebrow">Appraisal</p><h2 id="carbon-title">Carbon summary table</h2><p class="card-sub">TAG A3 carbon appraisal by carbon-budget period${years.first !== undefined ? `, ${esc(years.first)}–${esc(years.last)}` : ''}.</p></div></div>
      <div class="adv-chips">
        ${metricChip('Net CO2e change', `${fmtNum(carbon.net_tonnes, 1)} t`)}
        ${metricChip('PV central', fmtMoney(pv.central, 2))}
        ${metricChip('PV low / high', `${fmtMoney(pv.low, 2)} / ${fmtMoney(pv.high, 2)}`)}
        ${metricChip('Traded / non-traded', `${fmtNum(carbon.traded_tonnes, 1)} / ${fmtNum(carbon.non_traded_tonnes, 1)} t`)}
        ${metricChip('Weighted carbon cost', `${fmtGbp(carbon.wacc_gbp_per_tonne, 2)}/t`)}
        ${metricChip('Non-carbon NPV', fmtMoney(carbon.non_carbon_npv_m, 2))}
        ${metricChip('Price base', carbon.price_base || '–')}
        ${metricChip('Car emissions', `${fmtNum(carbon.emissions_kg_per_vkm, 3)} kg/vkm`)}
      </div>
      ${periodRows.length ? arrayTable('Emissions change by carbon-budget period, tCO2e (positive = increase).', ['Period', 'CO2e change (t)'], periodRows) : ''}
      ${notes.map((note) => `<p class="adv-note">${esc(note)}</p>`).join('')}
    </section>`;
  }

  /* ---------------------------------------------------------------------- *
   * Healthy Streets junction audit
   * ---------------------------------------------------------------------- */
  // Mirrors the TfL workbook constants in imperialtag/healthy_streets.py: with
  // no build step the Indicator names and maxima have to live here too.
  const HS_INDICATORS = [
    { name: 'Pedestrians from all walks of life', max: 93 },
    { name: 'Easy to cross', max: 27 },
    { name: 'Shade and shelter', max: 6 },
    { name: 'Places to stop and rest', max: 15 },
    { name: 'Not too noisy', max: 15 },
    { name: 'People choose to walk, cycle and use public transport', max: 93 },
    { name: 'People feel safe', max: 57 },
    { name: 'Things to see and do', max: 12 },
    { name: 'People feel relaxed', max: 90 },
    { name: 'Clean air', max: 12 },
  ];
  const HS_STATUS = {
    clear: { label: 'Red flags clear', tone: 'ok' },
    flags: { label: 'Red flags raised', tone: 'bad' },
    incomplete: { label: 'Audit incomplete', tone: 'warn' },
    not_assessed: { label: 'Not assessed', tone: 'neutral' },
  };

  function hsStatusBadge(status) {
    const config = HS_STATUS[status] || { label: humanise(status || 'Not assessed'), tone: 'neutral' };
    return `<span class="hs-badge hs-badge--${config.tone}">${esc(config.label)}</span>`;
  }

  function hsBar(pct, delta) {
    const width = Math.max(0, Math.min(100, toNum(pct) ?? 0));
    const change = toNum(delta);
    const tone = change > 0 ? ' is-up' : change < 0 ? ' is-down' : '';
    return `<div class="hs-bar" aria-hidden="true"><span class="hs-bar-fill${tone}" style="width:${width.toFixed(1)}%"></span></div>`;
  }

  function renderHealthyStreets() {
    const element = $('#panel-healthy');
    if (!element || gatePanel(element, 'Healthy Streets')) return;
    const hs = state.result.healthy_streets;
    if (!hs || typeof hs !== 'object') {
      element.innerHTML = `<div class="stack"><section class="card">
        ${stateBlock('empty', 'No Healthy Streets audit', 'This scenario has no healthy_streets block, so there is no junction audit to show. Add one in the Scenario Studio under “Healthy Streets & junction audit” in Step 3.')}
      </section></div>`;
      return;
    }

    const overall = hs.overall || {};
    const indicators = Array.isArray(hs.indicators) ? hs.indicators : [];
    const metrics = Array.isArray(hs.metrics) ? hs.metrics : [];
    const flags = Array.isArray(hs.red_flags) ? hs.red_flags : [];
    const delta = toNum(overall.delta_pct);
    const upliftClass = delta === null ? '' : delta > 0 ? ' is-beneficial' : delta < 0 ? ' is-adverse' : '';

    const indicatorRows = indicators.map((row) => {
      const rowDelta = toNum(row.delta_pct);
      return `<tr>
        <th scope="row">${esc(row.name || '–')}</th>
        <td class="num">${fmtPct(row.existing_pct)}</td>
        <td class="num">${fmtPct(row.proposed_pct)}</td>
        <td class="num hs-delta${rowDelta > 0 ? ' is-pos' : rowDelta < 0 ? ' is-neg' : ''}">${fmtPp(row.delta_pct)}</td>
        <td class="hs-bar-cell">${hsBar(row.proposed_pct, row.delta_pct)}</td>
      </tr>`;
    }).join('');

    const metricRows = metrics.map((metric) => `<tr${metric.zero_capable ? ' class="is-zero-capable"' : ''}>
      <th scope="row"><span class="hs-metric-n">${esc(metric.metric)}</span> ${esc(metric.name || '–')}</th>
      <td class="num">${fmtNum(metric.existing_score, 0)}</td>
      <td class="num">${fmtNum(metric.proposed_score, 0)}</td>
      <td>${metric.zero_capable ? '<span class="hs-tag hs-tag--zero">Zero-capable</span>' : '–'}</td>
    </tr>`).join('');

    const flagItems = flags.map((flag) => `<li class="hs-flag">
      <p class="hs-flag-head"><strong>${flag.metric !== undefined ? `Metric ${esc(flag.metric)} · ` : ''}${esc(flag.name || 'Red flag')}</strong></p>
      <p class="hs-flag-msg">${esc(flag.message || '')}</p>
      ${Array.isArray(flag.layouts) && flag.layouts.length ? `<p class="hs-flag-layouts">${flag.layouts.map((layout) => `<span class="hs-tag${layout === 'proposed' ? ' hs-tag--proposed' : ''}">${esc(titleCase(layout))}</span>`).join(' ')}</p>` : ''}
    </li>`).join('');

    element.innerHTML = `<div class="stack">
      <section class="card" aria-labelledby="hs-title">
        <div class="card-head">
          <div>
            <p class="eyebrow">TfL Healthy Streets</p>
            <h2 id="hs-title">Junction audit</h2>
            <p class="card-sub">The 10 Healthy Streets Indicators scored for the existing and proposed layouts${hs.source ? ` from ${hs.source === 'metrics' ? 'designer metric scores' : 'Indicator scores'}` : ''}.</p>
          </div>
          ${hsStatusBadge(hs.red_flag_status)}
        </div>
        <p class="hs-overall">
          <span class="hs-score"><span class="hs-score-label">Base</span>${fmtPct(overall.existing_pct)}</span>
          <span class="hs-arrow" aria-hidden="true">→</span>
          <span class="hs-score hs-score--proposed"><span class="hs-score-label">Proposed</span>${fmtPct(overall.proposed_pct)}</span>
          <span class="hs-uplift${upliftClass}">${fmtPp(delta)}</span>
        </p>
        ${statStrip([
          ['Base raw', `${fmtNum(overall.existing_raw, 0)} / ${fmtNum(overall.max, 0)}`],
          ['Proposed raw', `${fmtNum(overall.proposed_raw, 0)} / ${fmtNum(overall.max, 0)}`],
          ['Indicators', fmtNum(indicators.length, 0)],
          ['Metrics', fmtNum(metrics.length, 0)],
        ])}
        ${hs.source_note ? `<p class="hs-source">Source: ${esc(hs.source_note)}</p>` : ''}
        ${hs.red_flag_status === 'incomplete' ? '<p class="hs-source">Some existing metrics are N/A, so the red-flag check is incomplete.</p>' : ''}
        ${hs.red_flag_status === 'not_assessed' ? '<p class="hs-source">Indicator-level submissions do not score individual metrics, so red flags were not assessed.</p>' : ''}
      </section>

      <section class="card" aria-labelledby="hs-indicators-title">
        ${cardHead('Indicators', 'Healthy Streets Indicators', 'hs-indicators-title', 'Base and proposed percentages with the change in percentage points.')}
        ${indicators.length ? `<div class="table-wrap" tabindex="0" role="region" aria-label="Healthy Streets Indicator scores">
          <table class="data-table hs-table">
            <caption>Indicator percentages; the bar shows the proposed score.</caption>
            <thead><tr><th scope="col">Indicator</th><th scope="col" class="num">Base %</th><th scope="col" class="num">Proposed %</th><th scope="col" class="num">Delta pp</th><th scope="col">Proposed score</th></tr></thead>
            <tbody>${indicatorRows}</tbody>
          </table>
        </div>` : stateBlock('empty', 'No Indicator rows', 'The server did not return Indicator scores.')}
      </section>

      ${metrics.length ? `<section class="card" aria-labelledby="hs-metrics-title">
        ${cardHead('Metrics', 'Metric scores', 'hs-metrics-title', 'Designer-check metrics scored 0–3. Zero-capable metrics are highlighted because a zero is a road-danger red flag.')}
        <div class="table-wrap" tabindex="0" role="region" aria-label="Healthy Streets metric scores">
          <table class="data-table hs-table hs-metrics-table">
            <caption>Metric scores for each layout.</caption>
            <thead><tr><th scope="col">Metric</th><th scope="col" class="num">Base</th><th scope="col" class="num">Proposed</th><th scope="col">Zero-capable</th></tr></thead>
            <tbody>${metricRows}</tbody>
          </table>
        </div>
      </section>` : ''}

      ${flags.length ? `<section class="card" aria-labelledby="hs-flags-title">
        ${cardHead('Safety', 'Red flags', 'hs-flags-title', 'A zero on a zero-capable metric marks a known road-danger issue that needs a design response.')}
        <ul class="hs-flag-list">${flagItems}</ul>
      </section>` : ''}
    </div>`;
  }

  /* ---------------------------------------------------------------------- *
   * Methods
   * ---------------------------------------------------------------------- */
  const ACCESS_METHOD_LABELS = { log_sum: 'Log-sum', cumulative: 'Cumulative opportunity', hansen: 'Hansen (headline)' };

  function tagMarkup(text, tone = '') {
    return `<span class="tag${tone ? ` tag--${tone}` : ''}">${esc(text)}</span>`;
  }

  function statStrip(items) {
    const rows = (items || []).filter(([, value]) => value !== null && value !== undefined && value !== '');
    if (!rows.length) return '';
    return `<dl class="stat-strip">${rows.map(([label, value]) => `<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl>`;
  }

  function cardHead(eyebrow, title, id, sub = '') {
    return `<div class="card-head"><div><p class="eyebrow">${esc(eyebrow)}</p><h2 id="${escAttr(id)}">${esc(title)}</h2>${sub ? `<p class="card-sub">${esc(sub)}</p>` : ''}</div></div>`;
  }

  function curriculumAccessibility(curriculum) {
    const access = curriculum.accessibility || {};
    const deterrence = curriculum.deterrence || {};
    const method = curriculum.accessibility_method || 'hansen';
    const settingsRows = [
      ['Gravity deterrence', humanise(deterrence.kind || 'exponential')],
      ['Destination beta', fmtNum(deterrence.beta, 3)],
    ];
    let body;
    if (access.error) {
      body = stateBlock('error', 'Method unavailable', access.error);
    } else if (access.base_mean === undefined) {
      body = `<p class="card-sub">Hansen accessibility is the headline measure. Choose log-sum or cumulative opportunity in the assumptions rail to compare methods.</p>
        ${simpleMetricTable('Accessibility and gravity settings.', settingsRows, 'Accessibility settings')}`;
    } else {
      body = simpleMetricTable('Accessibility under the selected method, with the Hansen headline kept for comparison.', [
        ['Method', ACCESS_METHOD_LABELS[method] || humanise(method)],
        ['Base mean', fmtNum(access.base_mean, 3)],
        ['Scheme mean', fmtNum(access.scheme_mean, 3)],
        ['Change', fmtSignedPct(access.change_pct)],
        ...settingsRows,
      ], 'Accessibility method results');
    }
    return `<section class="card" aria-labelledby="cur-access-title">
      ${cardHead('Methods', 'Accessibility and deterrence', 'cur-access-title', 'Hansen, log-sum and cumulative-opportunity measures side by side with the gravity deterrence function.')}
      ${body}
    </section>`;
  }

  function curriculumLutm(curriculum) {
    const settings = curriculum.settings || {};
    const lutm = curriculum.lutm || {};
    let body;
    if (!settings.lutm_enabled) {
      body = '<p class="card-sub">The LUTM feedback loop is off. Enable “Manheim / LUTM land-use model” in the assumptions rail to run it.</p>';
    } else if (lutm.error) {
      body = stateBlock('error', 'LUTM unavailable', lutm.error);
    } else {
      const summary = lutm.summary || {};
      const sumOrMean = (values, mean = false) => {
        if (!Array.isArray(values)) return toNum(values);
        if (!values.length) return null;
        const total = values.reduce((acc, value) => acc + (toNum(value) ?? 0), 0);
        return mean ? total / values.length : total;
      };
      const rows = (Array.isArray(lutm.years) ? lutm.years : []).map((row) => [
        fmtNum(row.year, 0),
        fmtNum(sumOrMean(row.population), 0),
        fmtNum(sumOrMean(row.employment), 0),
        fmtNum(sumOrMean(row.accessibility, true), 1),
        fmtNum(row.spillovers?.U, 1),
      ]);
      body = `${statStrip([
        ['Years', fmtNum(summary.years, 0)],
        ['Population', fmtNum(summary.population_total, 0)],
        ['Employment', fmtNum(summary.employment_total, 0)],
        ['Mean accessibility', fmtNum(summary.accessibility_mean, 1)],
        ['Converged', summary.converged ? 'Yes' : 'No'],
        ['Last change', fmtNum(summary.last_change, 4)],
      ])}
      ${rows.length ? arrayTable('LUTM feedback by year: zonal control totals, mean accessibility and the aggregate spillover term.', ['Year', 'Population', 'Employment', 'Mean accessibility', 'Spillover U'], rows) : ''}
      <p class="card-sub">Population and employment totals are held fixed; their distribution reacts to accessibility over the simulated years.</p>`;
    }
    return `<section class="card" aria-labelledby="cur-lutm-title">
      ${cardHead('Methods', 'Manheim land-use / transport model', 'cur-lutm-title', 'Multi-year land-use/transport interaction with the Manheim feedback loop.')}
      ${body}
    </section>`;
  }

  function curriculumAssignment(assignment) {
    const title = 'WP1 / WP2 assignment';
    const head = cardHead('Methods', title, 'cur-assignment-title', 'User equilibrium, system optimal and logit stochastic user equilibrium on the commute OD network, with the Price of Anarchy.');
    if (!assignment || !Object.keys(assignment).length) {
      return `<section class="card" aria-labelledby="cur-assignment-title">${head}${stateBlock('empty', 'No assignment results', 'The server did not return an assignment block.')}</section>`;
    }
    if (assignment.error) {
      return `<section class="card" aria-labelledby="cur-assignment-title">${head}${stateBlock('error', 'Assignment unavailable', assignment.error)}</section>`;
    }
    if (assignment.enabled === false) {
      return `<section class="card" aria-labelledby="cur-assignment-title">${head}<p class="card-sub">Assignment is switched off for this run (${esc(assignment.requested || 'off')}).</p></section>`;
    }
    const ue = assignment.ue || {};
    const so = assignment.so || {};
    const sue = assignment.sue || {};
    const poa = assignment.price_of_anarchy || {};
    const rows = [
      ['WP1 · User equilibrium', fmtNum(ue.total_time, 1), fmtNum(ue.gap, 6), fmtNum(ue.iterations, 0), ue.converged ? 'Yes' : 'No'],
      ['WP2 · System optimal', fmtNum(so.total_time, 1), fmtNum(so.gap, 6), fmtNum(so.iterations, 0), so.converged ? 'Yes' : 'No'],
    ];
    if (Object.keys(sue).length) {
      rows.push([`SUE · Logit stochastic (θ ${fmtNum(sue.theta, 2)})`, fmtNum(sue.total_time, 1), fmtNum(sue.gap, 6), fmtNum(sue.iterations, 0), sue.converged ? 'Yes' : 'No']);
    }
    const displaced = assignment.displaced_traffic || {};
    const displacedRows = (displaced.top_links || []).map((row) => [
      row.link, fmtNum(row.base_flow, 1), fmtNum(row.scheme_flow, 1),
      fmtNum(row.displaced_vkm, 1), fmtNum(row.induced_vkm, 1),
    ]);
    return `<section class="card" aria-labelledby="cur-assignment-title">
      ${head}
      ${arrayTable('Assignment totals in vehicle-minutes; the gap is the relative equilibrium gap (SUE: relative fixed-point error).', ['Objective', 'Total time (veh-min)', 'Gap', 'Iterations', 'Converged'], rows)}
      ${statStrip([
        ['Price of Anarchy', fmtNum(poa.poa, 4)],
        ['Efficiency loss', fmtPct(poa.efficiency_loss_pct, 2)],
        ['UE total time', fmtNum(poa.ue_total_time, 0)],
        ['SO total time', fmtNum(poa.so_total_time, 0)],
        ['SUE vs UE', fmtSignedPct(assignment.sue_vs_ue_total_time_pct)],
        ['Displaced car-km', fmtNum(displaced.displaced_vkm, 0)],
        ['Induced car-km', fmtNum(displaced.induced_vkm, 0)],
      ])}
      ${displacedRows.length ? arrayTable('Link-level displaced car traffic (vehicle-km per modelled period).', ['Link', 'Base flow', 'Scheme flow', 'Displaced vkm', 'Induced vkm'], displacedRows) : ''}
      <p class="card-sub">${esc(`${fmtNum(assignment.links, 0)} links, ${fmtNum(assignment.paths, 0)} paths and ${fmtNum(assignment.od_pairs, 0)} OD pairs are assigned.`)}</p>
    </section>`;
  }

  function gapSparkline(rows, options = {}) {
    const gaps = (Array.isArray(rows) ? rows : [])
      .map((row) => toNum(row?.gap))
      .filter((value) => value !== null && Number.isFinite(value) && value >= 0);
    if (gaps.length < 2) return '<span class="muted">No convergence history.</span>';
    const W = 220;
    const H = 44;
    const pad = 4;
    const logScale = gaps.every((value) => value > 0);
    const scaled = gaps.map((value) => (logScale ? Math.log10(Math.max(value, 1e-12)) : value));
    const min = Math.min(...scaled);
    const max = Math.max(...scaled);
    const span = max - min || 1;
    const stepX = (W - 2 * pad) / (gaps.length - 1);
    const points = scaled.map((value, index) =>
      `${(pad + index * stepX).toFixed(1)},${(H - pad - ((value - min) / span) * (H - 2 * pad)).toFixed(1)}`).join(' ');
    const label = `${options.label || 'Convergence'}: gap ${fmtNumAuto(gaps[0])} to ${fmtNumAuto(gaps[gaps.length - 1])} over ${gaps.length} iterations${logScale ? ', log scale' : ''}.`;
    return `<figure class="spark-figure">
      <svg class="spark" viewBox="0 0 ${W} ${H}" role="img" aria-label="${escAttr(label)}">
        <line x1="${pad}" x2="${W - pad}" y1="${H - pad}" y2="${H - pad}" stroke="#708090" stroke-opacity="0.4"/>
        <polyline points="${points}" fill="none" stroke="${options.colour || SERIES[0]}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
      <figcaption>${esc(label)}</figcaption>
    </figure>`;
  }

  function curriculumStochasticAssignment(assignment) {
    if (!assignment || !Object.keys(assignment).length || assignment.error || assignment.enabled === false) return '';
    const head = cardHead('Methods', 'Stochastic assignment', 'cur-stochastic-title', 'Dial, probit and logit SUE soften route choice; the sparkline shows each gap falling over iterations.');
    const methods = [
      { key: 'dial', label: 'Dial', colour: SERIES[0],
        params: (block) => `theta ${fmtNum(block.theta, 2)}` },
      { key: 'probit', label: 'Probit', colour: SERIES[1],
        params: (block) => `sigma ${fmtNum(block.sigma, 2)} · ${fmtNum(block.draws, 0)} draws · seed ${fmtNum(block.seed, 0)}` },
      { key: 'sue', label: 'SUE logit', colour: SERIES[2],
        params: (block) => `theta ${fmtNum(block.theta, 2)}` },
    ];
    const present = methods.filter((method) => assignment[method.key] && Object.keys(assignment[method.key]).length);
    if (!present.length) {
      return `<section class="card" aria-labelledby="cur-stochastic-title">${head}${stateBlock('empty', 'No stochastic assignment', 'This run did not return Dial, probit or SUE results.')}</section>`;
    }
    const rows = present.map((method) => {
      const block = assignment[method.key] || {};
      const summary = block.path_share_summary || {};
      return `<tr>
        <th scope="row">${esc(method.label)}</th>
        <td>${esc(method.params(block))}</td>
        <td class="num">${fmtNum(block.iterations, 0)}</td>
        <td class="num">${fmtNumAuto(block.gap)}</td>
        <td>${block.converged ? 'Yes' : 'No'}</td>
        <td class="num">${summary.max === undefined ? '–' : fmtPct(summary.max * 100, 1)}</td>
        <td>${gapSparkline(block.convergence, { label: `${method.label} gap`, colour: method.colour })}</td>
      </tr>`;
    }).join('');
    const shareRows = present.map((method) => {
      const summary = assignment[method.key]?.path_share_summary || {};
      const top = Array.isArray(summary.top) ? summary.top : [];
      return [method.label, fmtNum(summary.paths, 0), fmtNum(summary.max, 4), fmtNum(summary.mean, 4),
        top.length ? top.map((share) => fmtPct(share * 100, 2)).join(' · ') : '–'];
    });
    const missing = methods.filter((method) => !present.includes(method)).map((method) => method.label);
    return `<section class="card" aria-labelledby="cur-stochastic-title">
      ${head}
      <div class="table-wrap" tabindex="0" role="region" aria-label="Stochastic assignment results">
        <table class="data-table">
          <caption>Method parameters, convergence and the largest path share (share of trips on one path).</caption>
          <thead><tr><th scope="col">Method</th><th scope="col">Parameters</th><th scope="col" class="num">Iterations</th><th scope="col" class="num">Gap</th><th scope="col">Converged</th><th scope="col" class="num">Top path share</th><th scope="col">Gap by iteration</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
      ${missing.length ? `<p class="card-sub">Not in this run: ${esc(missing.join(', '))}.</p>` : ''}
      <details class="chart-data">
        <summary>Path-share detail</summary>
        ${arrayTable('Top five path shares per method (share of trips on one path).', ['Method', 'Paths', 'Max', 'Mean', 'Top five'], shareRows)}
      </details>
    </section>`;
  }

  function curriculumWelfare(cv) {
    const title = 'Welfare: exact log-sum CV vs Rule of a Half';
    const head = cardHead('Methods', title, 'cur-cv-title', 'Log-sum compensating variation against the linear-demand trapezoid.');
    if (!cv || !Object.keys(cv).length) {
      return `<section class="card" aria-labelledby="cur-cv-title">${head}${stateBlock('empty', 'No welfare results', 'The server did not return a CV block.')}</section>`;
    }
    const byPurpose = cv.by_purpose || {};
    const rows = Object.entries(byPurpose).map(([purpose, row]) => [
      titleCase(purpose), fmtNum(row.cv, 0), fmtNum(row.rule_of_half, 0),
      fmtSignedPct(row.divergence_pct), row.flag ? 'Flagged' : 'Within threshold',
    ]);
    const flagged = [...new Set(Object.values(byPurpose).filter((row) => row.flag && row.reason).map((row) => row.reason))];
    const declining = cv.declining_elasticity || {};
    return `<section class="card" aria-labelledby="cur-cv-title">
      ${head}
      ${statStrip([
        ['Exact CV', fmtMoney(cv.cv_m_pv)],
        ['Rule of Half', fmtMoney(cv.rule_of_half_m_pv)],
        ['Divergence', fmtSignedPct(cv.divergence_pct)],
        ['Status', cv.flag ? 'Flagged' : 'Within threshold'],
      ])}
      ${rows.length ? arrayTable('Compensating variation by purpose in daily GBP; divergence beyond the threshold is flagged.', ['Purpose', 'Exact CV', 'Rule of Half', 'Divergence', 'Status'], rows) : ''}
      ${flagged.length ? `<ul class="note-list">${flagged.map((reason) => `<li>${esc(reason)}</li>`).join('')}</ul>` : ''}
      ${declining.enabled ? `<p class="card-sub">Declining elasticity is on: ${esc(declining.note || 'demand response weakens as costs rise')}.</p>` : ''}
    </section>`;
  }

  function curriculumEmdss(emdss) {
    const title = 'EM-DSS decision support';
    const head = cardHead('Methods', title, 'cur-emdss-title', 'CBA, FRA Monte Carlo and MCDA combined: Basic SMARTER with multiplicative AHP, Expert eigenvector AHP.');
    if (!emdss || !Object.keys(emdss).length) {
      return `<section class="card" aria-labelledby="cur-emdss-title">${head}${stateBlock('empty', 'No EM-DSS results', 'The server did not return an EM-DSS block.')}</section>`;
    }
    const cbaBlock = emdss.cba || {};
    const fra = emdss.fra || {};
    const mcdaBlock = emdss.mcda || {};
    const basic = mcdaBlock.basic || {};
    const expert = mcdaBlock.expert || {};
    const pairwise = basic.pairwise_ahp || {};
    const consistency = expert.consistency || {};
    const mode = mcdaBlock.mode || 'basic';
    const criteria = Array.isArray(mcdaBlock.criteria) && mcdaBlock.criteria.length
      ? mcdaBlock.criteria : Object.keys(basic.weights || expert.weights || {});
    const recommendationTone = /proceed/i.test(String(emdss.recommendation || '')) ? 'support' : 'oppose';

    const weightRows = criteria.map((criterion) => [
      criterion,
      fmtNum((basic.weights || {})[criterion], 4),
      fmtNum((pairwise.weights || {})[criterion], 4),
      fmtNum((expert.weights || {})[criterion], 4),
    ]);
    const alternatives = [...new Set([...Object.keys(basic.scores || {}), ...Object.keys(expert.scores || {})])];
    const scoreRows = alternatives.map((alternative) => [
      alternative,
      fmtNum((basic.scores || {})[alternative], 4),
      fmtNum((basic.pairwise_mcda || {}).scores?.[alternative], 4),
      fmtNum((expert.scores || {})[alternative], 4),
    ]);
    const ranking = (mcdaBlock.ranking || []).join(' › ') || '–';
    return `<section class="card" aria-labelledby="cur-emdss-title">
      ${head}
      <p class="emdss-verdict">${tagMarkup(`Selected mode: ${humanise(mode)}`, 'method')} ${tagMarkup(emdss.recommendation || 'No recommendation', recommendationTone)}</p>
      ${statStrip([
        ['BCR', fmtNum(cbaBlock.bcr, 2)],
        ['NPV', fmtMoney(cbaBlock.npv_m)],
        ['P(BCR > 1)', fmtPct(asPercent(fra.prob_bcr_gt_1), 0)],
        ['P(BCR > 2)', fmtPct(asPercent(fra.prob_bcr_gt_2), 0)],
        ['P5 / P50 / P95', `${fmtNum(fra.p5, 2)} / ${fmtNum(fra.p50, 2)} / ${fmtNum(fra.p95, 2)}`],
      ])}
      <p class="card-sub">MCDA ranking: <strong>${esc(ranking)}</strong>${consistency.consistency_ratio !== undefined ? ` · AHP consistency ratio ${fmtNum(consistency.consistency_ratio, 4)} (${consistency.consistent ? 'acceptable' : 'inconsistent'})` : ''}</p>
      ${weightRows.length ? arrayTable('Criteria weights under SMARTER rank-order centroid, multiplicative AHP pairwise and Expert eigenvector AHP.', ['Criterion', 'SMARTER', 'AHP pairwise', 'AHP expert'], weightRows) : ''}
      ${scoreRows.length ? arrayTable('Alternative scores under each aggregation method.', ['Alternative', 'SMARTER', 'Multiplicative AHP', 'Expert AHP'], scoreRows) : ''}
      <details class="chart-data">
        <summary>Mode detail</summary>
        <p class="card-sub">Basic mode: ${esc(basic.weight_method || 'SMARTER (rank-order centroid)')} with pairwise ${esc(pairwise.method || 'geometric')} AHP. Expert mode: ${esc(expert.weight_method || 'AHP eigenvector')}${consistency.lambda_max !== undefined ? `, λmax ${fmtNum(consistency.lambda_max, 4)}` : ''}.</p>
      </details>
    </section>`;
  }

  function curriculumFuture(future) {
    const title = 'Future mobility matrix';
    const head = cardHead('Methods', title, 'cur-future-title', 'Multi-future scenarios under the Predict & Provide perspective.');
    if (!future || !future.matrix) {
      return `<section class="card" aria-labelledby="cur-future-title">${head}${stateBlock('empty', 'No future-mobility matrix', 'The server did not return a futures block.')}</section>`;
    }
    const futures = Array.isArray(future.futures) ? future.futures : Object.keys(future.matrix);
    const dimensions = Array.isArray(future.dimensions) ? future.dimensions : [];
    const matrixRows = futures.map((name) => [name, ...dimensions.map((dimension) => future.matrix[name]?.[dimension] ?? '–')]);
    const factorRows = futures.map((name) => {
      const factor = (future.factors || {})[name] || {};
      return [name, fmtNum(factor.demand_factor, 2), fmtNum(factor.vtts_factor, 2),
        fmtNum(factor.capacity_factor, 2), fmtNum(factor.sprawl_index, 2)];
    });
    return `<section class="card" aria-labelledby="cur-future-title">
      ${head}
      <p class="card-sub">${esc(future.perspective_note || '')}</p>
      ${arrayTable('Mobility futures against their appraisal dimensions.', ['Future', ...dimensions], matrixRows)}
      <p class="card-sub">Selected future for this appraisal: <strong>${esc(future.selected || '–')}</strong>.</p>
      <details class="chart-data">
        <summary>Quantitative factors</summary>
        ${arrayTable('Demand, value-of-time, capacity and sprawl factors by future.', ['Future', 'Demand factor', 'VTTS factor', 'Capacity factor', 'Sprawl index'], factorRows)}
      </details>
    </section>`;
  }

  function curriculumStakeholders(stakeholders) {
    const title = 'Stakeholder alignment and mitigation';
    const head = cardHead('Methods', title, 'cur-stake-title', 'Madrid-Plan-A style alignment matrix mapped into the DfT Five Cases and the AST.');
    const rows = Array.isArray(stakeholders.rows) ? stakeholders.rows : [];
    if (!rows.length) {
      return `<section class="card" aria-labelledby="cur-stake-title">${head}${stateBlock('empty', 'No stakeholder matrix', 'The server did not return stakeholder rows.')}</section>`;
    }
    const summary = stakeholders.summary || {};
    const body = rows.map((row) => {
      const position = toNum(row.position) ?? 0;
      const tone = position > 0 ? 'support' : position < 0 ? 'oppose' : 'neutral';
      const alignment = toNum(row.alignment);
      return `<tr>
        <th scope="row">${esc(row.stakeholder)}</th>
        <td class="num">${esc(row.interest ?? '–')}</td>
        <td class="num">${esc(row.influence ?? '–')}</td>
        <td>${tagMarkup(row.position_label || 'Neutral', tone)}</td>
        <td class="num">${alignment === null ? '–' : `${alignment > 0 ? '+' : ''}${esc(alignment)}`}</td>
        <td>${esc(row.mitigation || '–')}</td>
        <td>${esc(row.five_case || '–')}</td>
        <td>${esc(row.ast_area || '–')}</td>
      </tr>`;
    }).join('');
    return `<section class="card" aria-labelledby="cur-stake-title">
      ${head}
      ${statStrip([
        ['Support', fmtNum(summary.support, 0)],
        ['Neutral', fmtNum(summary.neutral, 0)],
        ['Oppose', fmtNum(summary.oppose, 0)],
        ['Alignment score', summary.alignment_score === undefined ? null : `${summary.alignment_score > 0 ? '+' : ''}${fmtNum(summary.alignment_score, 0)}`],
        ['Priority', (summary.priority || []).join(', ') || 'None'],
      ])}
      <div class="table-wrap" tabindex="0" role="region" aria-label="Stakeholder alignment matrix">
        <table class="data-table">
          <caption>Stakeholders by interest, influence, position, weighted alignment, mitigation and reporting route.</caption>
          <thead><tr><th scope="col">Stakeholder</th><th scope="col" class="num">Interest</th><th scope="col" class="num">Influence</th><th scope="col">Position</th><th scope="col" class="num">Alignment</th><th scope="col">Mitigation</th><th scope="col">Five case</th><th scope="col">AST area</th></tr></thead>
          <tbody>${body}</tbody>
        </table>
      </div>
    </section>`;
  }

  function curriculumFiveCases(fiveCases, cases) {
    let entries = fiveCases && Object.keys(fiveCases).length ? fiveCases : null;
    if (!entries) {
      entries = {};
      CASE_ORDER.forEach((key) => {
        const items = cases?.[key]?.curriculum;
        if (Array.isArray(items) && items.length) entries[key] = items;
      });
    }
    const rows = Object.entries(entries).flatMap(([caseName, items]) => (Array.isArray(items) ? items : []).map((item) => [
      CASE_TITLES[caseName] || titleCase(caseName), item.assessment || '', item.evidence || '',
    ]));
    const head = cardHead('Methods', 'DfT Five Cases mapping', 'cur-cases-title', 'Where the curriculum assessments land in the Five Case Model.');
    return `<section class="card" aria-labelledby="cur-cases-title">
      ${head}
      ${rows.length ? arrayTable('Curriculum assessments by Five Case.', ['Case', 'Assessment', 'Evidence'], rows) : stateBlock('empty', 'No Five Cases mapping', 'The appraisal did not return a curriculum mapping.')}
    </section>`;
  }

  function curriculumJunction(junction) {
    const head = cardHead('Methods', 'Signalised junction', 'cur-junction-title', 'Webster timing, queues, buses, pedestrian crossings and conflict exposure from the scenario junction block.');
    if (!junction) {
      return `<section class="card" aria-labelledby="cur-junction-title">${head}<p class="card-sub">No junction block in this scenario. Add one under <code>junction</code> in the scenario JSON to analyse a signal plan.</p></section>`;
    }
    if (junction.error) {
      return `<section class="card" aria-labelledby="cur-junction-title">${head}${stateBlock('error', 'Junction unavailable', junction.error)}</section>`;
    }
    const timing = junction.timing || {};
    const sim = junction.simulation || {};
    const bus = junction.bus || {};
    const crossing = junction.crossing || {};
    const conflicts = junction.conflicts || {};
    const rows = Object.entries(sim.approaches || {}).map(([id, row]) => [
      id, fmtNum(row.flow_vph, 0), fmtNum(row.capacity_vph, 0),
      fmtNum(row.degree_of_saturation, 2), fmtNum(row.delay_s, 1),
      fmtNum(row.queue_avg_veh, 1), row.los,
    ]);
    const crossingRows = (crossing.crossings || []).map((row) => [
      row.approach, fmtNum(row.width_m, 1), fmtNum(row.walk_s, 1),
      fmtNum(row.average_wait_s, 1), fmtNum(row.max_total_s, 1),
    ]);
    const conflictNote = `${(conflicts.ranked || []).length} conflicting movement pairs ranked; `
      + `${(conflicts.loading_conflicts || []).length} loading conflict(s) inside stages.`;
    const exportLinks = state.slug
      ? `<div class="chip-row">
          <a class="btn btn-secondary btn-small" data-junction-export="sumo" href="/api/junction/export?scenario=${encodeURIComponent(state.slug)}&format=sumo" download>Export SUMO</a>
          <a class="btn btn-secondary btn-small" data-junction-export="vissim" href="/api/junction/export?scenario=${encodeURIComponent(state.slug)}&format=vissim" download>Export VISSIM / Viswalk</a>
        </div>`
      : '';
    return `<section class="card" aria-labelledby="cur-junction-title">
      ${head}
      ${statStrip([
        ['Cycle', `${fmtNum(timing.cycle_s, 0)} s`],
        ['Y', fmtNum(timing.y_total, 2)],
        ['Junction LOS', sim.junction_los],
        ['Average delay', `${fmtNum(sim.average_delay_s, 1)} s/veh`],
        ['Bus delay', `${fmtNum(bus.average_bus_delay_s, 1)} s`],
        ['Pedestrian wait', `${fmtNum(crossing.max_average_wait_s, 1)} s`],
      ])}
      ${rows.length ? arrayTable('Approach performance: demand, capacity, degree of saturation, Webster delay, average queue and HCM level of service.', ['Approach', 'Flow', 'Capacity', 'v/c', 'Delay s', 'Queue', 'LOS'], rows) : ''}
      ${crossingRows.length ? arrayTable('Pedestrian crossings: red wait against walk and clearance time.', ['Approach', 'Width m', 'Walk s', 'Average wait s', 'Max total s'], crossingRows) : ''}
      <p class="card-sub">${esc(conflictNote)}</p>
      ${exportLinks}
    </section>`;
  }

  function curriculumValidation(validation) {
    const head = cardHead('Methods', 'Model validation', 'cur-validation-title', 'GEH count comparison, TfL bus-delay benchmark and a capacity screen.');
    if (!validation) {
      return `<section class="card" aria-labelledby="cur-validation-title">${head}<p class="card-sub">No validation block in this scenario. Add one under <code>validation</code> to compare counts and bus delays.</p></section>`;
    }
    if (validation.error) {
      return `<section class="card" aria-labelledby="cur-validation-title">${head}${stateBlock('error', 'Validation unavailable', validation.error)}</section>`;
    }
    const counts = validation.counts || {};
    const bus = validation.bus_delay || {};
    const caps = validation.capacities || {};
    const countRows = (counts.rows || []).map((row) => [
      row.label, fmtNum(row.modelled, 1), fmtNum(row.observed, 1),
      fmtNum(row.geh, 2), row.passed ? 'Pass' : 'Fail',
    ]);
    const busRows = Object.entries(bus.periods || {}).map(([period, row]) => [
      period, fmtNum(row.modelled, 2), fmtNum(row.forecast, 2),
      `${row.difference > 0 ? '+' : ''}${fmtNum(row.difference, 2)}`,
      row.passed ? 'Pass' : 'Fail',
    ]);
    return `<section class="card" aria-labelledby="cur-validation-title">
      ${head}
      ${statStrip([
        ['GEH pass', `${fmtNum(counts.count_passing, 0)}/${fmtNum(counts.count, 0)}`],
        ['%RMSE', fmtNum(counts.pct_rmse, 1)],
        ['R²', fmtNum(counts.r2, 2)],
        ['Bus benchmark', bus.passed ? 'Pass' : 'Fail'],
        ['Overloaded links', fmtNum((caps.overloaded || []).length, 0)],
      ])}
      ${countRows.length ? arrayTable('Modelled against observed counts; GEH below 5 is a good match.', ['Label', 'Modelled', 'Observed', 'GEH', 'Result'], countRows) : ''}
      ${busRows.length ? arrayTable('Bus delay against the TfL forecast (minutes).', ['Period', 'Modelled', 'Forecast', 'Difference', 'Result'], busRows) : ''}
    </section>`;
  }

  function curriculumSafety(safety) {
    const head = cardHead('Methods', 'Safety and casualty risk', 'cur-safety-title', 'Empirical Bayes before-after, near misses and casualty risk by road-user group.');
    if (!safety) {
      return `<section class="card" aria-labelledby="cur-safety-title">${head}<p class="card-sub">No safety block in this scenario. Add one under <code>safety</code> to run the EB and casualty analyses.</p></section>`;
    }
    if (safety.error) {
      return `<section class="card" aria-labelledby="cur-safety-title">${head}${stateBlock('error', 'Safety unavailable', safety.error)}</section>`;
    }
    const eb = safety.before_after || {};
    const risk = safety.casualty_risk || {};
    const riskRows = Object.entries(risk.groups || {}).map(([group, row]) => [
      group, fmtNum(row.casualties, 0), fmtNum(row.ksi, 0),
      fmtNum(row.casualty_rate, 4), fmtNum(row.risk_ratio, 2),
      fmtNum(row.ksi_share, 3),
    ]);
    return `<section class="card" aria-labelledby="cur-safety-title">
      ${head}
      ${Object.keys(eb).length ? statStrip([
        ['EB weight', fmtNum(eb.eb_weight, 3)],
        ['Expected before', fmtNum(eb.expected_before, 2)],
        ['Expected after', fmtNum(eb.expected_after, 2)],
        ['Reduction', fmtPct(eb.reduction_pct, 1)],
        ['95% CI', `${fmtNum(eb.ci95_low, 2)}–${fmtNum(eb.ci95_high, 2)}`],
        ['p-value', fmtNum(eb.p_value, 4)],
      ]) : ''}
      ${riskRows.length ? arrayTable('Casualty and KSI rates by road-user group, with risk ratios against the pooled rate.', ['Group', 'Casualties', 'KSI', 'Casualty rate', 'Risk ratio', 'KSI share'], riskRows) : ''}
    </section>`;
  }

  function renderCurriculum() {
    const element = $('#panel-curriculum');
    if (!element || gatePanel(element, 'curriculum')) return;
    const result = state.result;
    const curriculum = result.curriculum || {};
    const settings = curriculum.settings || {};
    const emdss = result.emdss || {};
    const assignment = result.assignment || {};
    const chips = [
      ['Deterrence', humanise(settings.deterrence || 'exponential')],
      ['Mode choice', humanise(settings.mode_choice || 'mnl')],
      ['Accessibility', ACCESS_METHOD_LABELS[curriculum.accessibility_method] || humanise(curriculum.accessibility_method || 'hansen')],
      ['LUTM', settings.lutm_enabled ? `On · ${fmtNum(settings.lutm_years, 0)} years` : 'Off'],
      ['Assignment', humanise(String(assignment.requested || settings.assignment || 'both'))],
      ['MCDA', humanise((emdss.mcda || {}).mode || settings.mcda_mode || 'basic')],
      ['Future', (result.future_mobility || {}).selected || '–'],
    ];
    element.innerHTML = `<div class="stack">
      <section class="card" aria-labelledby="curriculum-title">
        ${cardHead('Methods', 'Methods overview', 'curriculum-title', 'The levers in the assumptions rail configure these methods; the values below come from the current appraisal run.')}
        <div class="chip-row">${chips.map(([label, value]) => `<span class="metric-chip"><strong>${esc(label)}</strong> ${esc(value)}</span>`).join('')}</div>
      </section>
      ${curriculumAccessibility(curriculum)}
      ${curriculumLutm(curriculum)}
      ${curriculumAssignment(assignment)}
      ${curriculumStochasticAssignment(assignment)}
      ${curriculumJunction(result.junction)}
      ${curriculumValidation(result.validation)}
      ${curriculumSafety(result.safety)}
      ${curriculumWelfare(result.cv)}
      ${curriculumEmdss(emdss)}
      ${curriculumFuture(result.future_mobility)}
      ${curriculumStakeholders(result.stakeholders || {})}
      ${curriculumFiveCases(result.five_cases, result.cases)}
    </div>`;
  }

  /* ---------------------------------------------------------------------- *
   * Teaching layer: progressive lessons over the appraisal contracts
   * ---------------------------------------------------------------------- */
  async function loadTeachingCatalogue() {
    if (!state.slug) return;
    try {
      const data = await getJSON('/api/teaching');
      state.teaching.catalogue = data;
      if (!state.teaching.topic) state.teaching.topic = data.topics?.[0]?.id || null;
      renderTeaching();
      await loadTeachingLesson();
    } catch (error) {
      state.teaching.error = error?.message || 'Could not load the teaching catalogue.';
      renderTeaching();
    }
  }

  async function loadTeachingLesson() {
    if (!state.slug || !state.teaching.topic) return;
    const seq = ++state.teaching.seq;
    state.teaching.loading = true;
    state.teaching.error = null;
    renderTeaching();
    try {
      const query = new URLSearchParams({ scenario: state.slug, level: state.teaching.level });
      const data = await getJSON(`/api/teaching/${encodeURIComponent(state.teaching.topic)}?${query.toString()}`);
      if (seq !== state.teaching.seq) return;
      state.teaching.lesson = data;
    } catch (error) {
      if (seq !== state.teaching.seq) return;
      state.teaching.lesson = null;
      state.teaching.error = error?.message || 'Could not load this lesson.';
    } finally {
      if (seq === state.teaching.seq) {
        state.teaching.loading = false;
        renderTeaching();
      }
    }
  }

  const TEACH_PROGRESS_KEY = 'imperialtag.teaching.progress.v1';

  function loadTeachingProgress() {
    try {
      const raw = window.localStorage.getItem(TEACH_PROGRESS_KEY);
      const parsed = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
    } catch {
      return {};
    }
  }

  function saveTeachingProgress(progress) {
    try {
      window.localStorage.setItem(TEACH_PROGRESS_KEY, JSON.stringify(progress));
    } catch {
      // Private mode or a full quota: the in-memory progress still works this session.
    }
  }

  function teachEntry(topicId, levelId) {
    return state.teaching.progress[`${topicId}:${levelId}`] || null;
  }

  function teachLevelDone(topicId, levelId) {
    const entry = teachEntry(topicId, levelId);
    return Boolean(entry && entry.total > 0 && entry.correct === entry.total);
  }

  function teachLevelsDone(topicId, levels) {
    return levels.filter((level) => teachLevelDone(topicId, level.id)).length;
  }

  function gradeTeachingCheckpoints() {
    const lesson = state.teaching.lesson;
    if (!lesson) return;
    const checkpoints = lesson.checkpoints || [];
    const key = `${lesson.topic?.id}:${lesson.level?.id}`;
    const answers = checkpoints.map((_, index) => {
      const input = $(`input[name="teach-check-${index}"]:checked`);
      return input ? Number(input.value) : null;
    });
    const correct = checkpoints.reduce((total, checkpoint, index) =>
      total + (answers[index] === checkpoint.answer ? 1 : 0), 0);
    state.teaching.progress = { ...state.teaching.progress, [key]: { answers, correct, total: checkpoints.length } };
    saveTeachingProgress(state.teaching.progress);
    renderTeaching();
  }

  function teachValue(value) {
    if (value === null || value === undefined) return '<span class="muted">Not in this run</span>';
    if (typeof value === 'number') return esc(fmtNumAuto(value));
    if (typeof value === 'boolean') return value ? 'Yes' : 'No';
    if (typeof value === 'string') return esc(value);
    const json = JSON.stringify(value, null, 2);
    const label = Array.isArray(value) ? `${value.length} items` : `${Object.keys(value).length} fields`;
    return `<details class="teach-value"><summary>${esc(label)}</summary><pre>${esc(json)}</pre></details>`;
  }

  function teachMathsValue(value, format) {
    if (value === null || value === undefined) return '<span class="muted">Not in this run</span>';
    if (typeof value === 'boolean' || format === 'bool') return esc(value ? 'Yes' : 'No');
    const items = Array.isArray(value) ? value : [value];
    if (format === 'list' || format === 'share_list') {
      if (!items.length) return '<span class="muted">No entries</span>';
      return esc(items.map((item) => {
        if (item !== null && typeof item === 'object') return JSON.stringify(item);
        return format === 'share_list' ? fmtPct(asPercent(item), 2) : fmtNumAuto(item);
      }).join(' · '));
    }
    if (typeof value === 'object') return teachValue(value);
    const number = toNum(value);
    if (number === null) return teachValue(value);
    const precision = /^num(\d)$/.exec(String(format || ''));
    if (precision) return esc(fmtNumAuto(number, Number(precision[1])));
    switch (format) {
      case 'pct': return esc(fmtPct(number, 2));
      case 'share': return esc(fmtPct(asPercent(number), 2));
      case 'signed_pct': return esc(fmtSignedPct(number, 2));
      case 'gbp': return esc(fmtGbp(number, 2));
      case 'gbp_m': return esc(fmtMoney(number, 2));
      case 'seconds': return esc(`${fmtNum(number, 1)} s`);
      case 'minutes': return esc(`${fmtNum(number, 1)} min`);
      default: return esc(fmtNumAuto(number));
    }
  }

  function teachMathsBlocks(lesson) {
    const blocks = Array.isArray(lesson.maths_blocks) ? lesson.maths_blocks : [];
    if (!blocks.length) return '';
    return blocks.map((block) => {
      const rows = (block.rows || []).map((row) => `<tr>
        <th scope="row">${esc(row.label)}</th>
        <td><code>${esc(row.path)}</code></td>
        <td class="num">${teachMathsValue(row.value, row.format)}</td>
      </tr>`).join('');
      return `<section class="teach-maths-block" aria-label="${escAttr(block.title)}">
        <h3 class="section-title">${esc(block.title)}</h3>
        <code class="trace-formula">${esc(block.formula)}</code>
        <div class="table-wrap" tabindex="0" role="region" aria-label="${escAttr(`${block.title} live values`)}">
          <table class="data-table teach-maths-table">
            <caption>Live values for ${esc(block.title)}, read from the current result by dotted path.</caption>
            <thead><tr><th scope="col">Quantity</th><th scope="col">Path</th><th scope="col" class="num">Value</th></tr></thead>
            <tbody>${rows || '<tr><td colspan="3" class="muted">No quantities registered.</td></tr>'}</tbody>
          </table>
        </div>
      </section>`;
    }).join('');
  }

  function teachCheckpoints(lesson) {
    const checkpoints = Array.isArray(lesson.checkpoints) ? lesson.checkpoints : [];
    if (!checkpoints.length) return '';
    const entry = teachEntry(lesson.topic?.id, lesson.level?.id) || {};
    const answers = Array.isArray(entry.answers) ? entry.answers : [];
    const attempted = answers.some((answer) => answer !== null && answer !== undefined);
    const score = checkpoints.reduce((total, checkpoint, index) =>
      total + (answers[index] === checkpoint.answer ? 1 : 0), 0);
    const items = checkpoints.map((checkpoint, index) => {
      const chosen = answers[index];
      const options = (checkpoint.options || []).map((option, optionIndex) => {
        const id = `teach-cp-${index}-${optionIndex}`;
        return `<label class="teach-option" for="${id}">
          <input type="radio" id="${id}" name="teach-check-${index}" value="${optionIndex}"${chosen === optionIndex ? ' checked' : ''}>
          <span>${esc(option)}</span>
        </label>`;
      }).join('');
      let feedback = '';
      if (attempted && chosen !== null && chosen !== undefined) {
        const correct = chosen === checkpoint.answer;
        const right = checkpoint.options?.[checkpoint.answer] ?? '';
        feedback = `<p class="teach-feedback ${correct ? 'is-correct' : 'is-wrong'}">${correct
          ? 'Correct.'
          : `Not quite - the answer is “${esc(right)}”.`} ${esc(checkpoint.explanation || '')}</p>`;
      }
      return `<li class="teach-checkpoint">
        <fieldset>
          <legend>${index + 1}. ${esc(checkpoint.prompt)}</legend>
          <div class="teach-options">${options}</div>
          ${feedback}
        </fieldset>
      </li>`;
    }).join('');
    return `<section class="teach-checkpoints" aria-labelledby="teach-checkpoints-title">
      <h3 class="section-title" id="teach-checkpoints-title">Checkpoints</h3>
      <p class="card-sub">Three questions on this topic. Answers are graded in your browser and saved per topic and level.</p>
      <ol class="teach-checkpoint-list">${items}</ol>
      <div class="teach-checkpoint-actions">
        <button type="button" class="btn btn-secondary btn-small" data-teach-check>Check answers</button>
        ${attempted ? `<span class="teach-score" role="status">${score} of ${checkpoints.length} correct</span>` : ''}
      </div>
    </section>`;
  }

  function teachBuckets(buckets, topics) {
    if (!Array.isArray(buckets) || !buckets.length) return '';
    const topicTitle = (id) => (topics.find((topic) => topic.id === id) || {}).title || id;
    const rows = buckets.map((bucket) => `<tr>
      <th scope="row">${esc(bucket.title)}<br><span class="muted">${esc(bucket.question)}</span></th>
      <td>${esc((bucket.levers || []).join(' · '))}</td>
      <td>${esc(bucket.appraisal)}</td>
      <td>${esc(bucket.trap)}</td>
      <td>${(bucket.topics || []).map((id) => esc(topicTitle(id))).join(', ')}${(bucket.examples || []).length ? `<br>${bucket.examples.map((slug) => `<code>${esc(slug)}</code>`).join(' ')}` : ''}</td>
    </tr>`).join('');
    return `<section class="card" aria-labelledby="teach-buckets-title">
      ${cardHead('Teaching', 'Scheme buckets', 'teach-buckets-title', 'Every project is a bundle of levers, and each kind of bundle has its own appraisal method.')}
      <details class="teach-glossary">
        <summary>Show the ${buckets.length} buckets</summary>
        <div class="table-wrap" tabindex="0" role="region" aria-label="Scheme buckets">
          <table class="data-table">
            <caption>Project archetypes mapped to the levers they change, how they are appraised and what to watch out for.</caption>
            <thead><tr><th scope="col">Bucket</th><th scope="col">Levers</th><th scope="col">Appraisal</th><th scope="col">Watch out</th><th scope="col">Lesson · examples</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      </details>
    </section>`;
  }

  function teachGlossary(glossary) {
    if (!Array.isArray(glossary) || !glossary.length) return '';
    const rows = glossary.map((item) => `<tr><th scope="row">${esc(item.term)}</th><td>${esc(item.definition)}</td></tr>`).join('');
    return `<section class="card" aria-labelledby="teach-glossary-title">
      ${cardHead('Teaching', 'WebTAG glossary', 'teach-glossary-title', 'Terms used across the appraisal, the Methods tab and these lessons.')}
      <details class="teach-glossary">
        <summary>Show the ${glossary.length} terms</summary>
        <div class="table-wrap" tabindex="0" role="region" aria-label="WebTAG glossary">
          <table class="data-table">
            <caption>Short definitions of the appraisal vocabulary.</caption>
            <thead><tr><th scope="col">Term</th><th scope="col">Definition</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      </details>
    </section>`;
  }

  function teachNavigation(lesson, topics) {
    const byId = Object.fromEntries((topics || []).map((topic) => [topic.id, topic]));
    const previous = byId[lesson.previous_topic];
    const next = byId[lesson.next_topic];
    if (!previous && !next) return '';
    const button = (topic, direction) => topic ? `<button type="button" class="teach-nav-btn" data-teach-topic="${escAttr(topic.id)}">
      <span class="teach-nav-dir">${direction === 'previous' ? '← Previous' : 'Next →'}</span>
      <span class="teach-nav-title">${esc(topic.title)}</span>
    </button>` : '<span></span>';
    return `<nav class="teach-nav" aria-label="Lesson navigation">${button(previous, 'previous')}${button(next, 'next')}</nav>`;
  }

  function teachLessonMarkup(lesson, topics) {
    const evidenceRows = (lesson.evidence || []).map((row) => `<tr>
      <th scope="row">${esc(row.label)}</th>
      <td><code>${esc(row.path)}</code></td>
      <td>${teachValue(row.value)}</td>
    </tr>`).join('');
    const formulas = (lesson.formulas || []).map((formula) => `<li><code>${esc(formula)}</code></li>`).join('');
    const steps = (lesson.maths || []).map((step) => {
      const inputs = step.inputs && Object.keys(step.inputs).length
        ? `<details class="trace-inputs"><summary>Live inputs</summary><pre>${esc(JSON.stringify(step.inputs, null, 2))}</pre></details>`
        : '';
      return `<li class="trace-step">
        <div class="trace-head"><span class="trace-n">${esc(step.n)}</span><h3>${esc(step.title)}</h3><span class="trace-unit">${esc(step.units || '')}</span></div>
        <code class="trace-formula">${esc(step.formula)}</code>
        <p class="trace-result">${esc(step.result)}</p>
        ${inputs}
      </li>`;
    }).join('');
    const trace = lesson.trace || {};
    const summary = trace.summary || {};
    const od = trace.available
      ? `O-D ${trace.origin?.name || trace.origin?.id || '?'} to ${trace.destination?.name || trace.destination?.id || '?'} (${trace.purpose || 'commute'})${summary.pv_m !== undefined ? ` · PV ${fmtMoney(summary.pv_m)}` : ''}`
      : '';
    return `<section class="card teach-lesson" aria-labelledby="teach-lesson-title">
      <div class="card-head"><div>
        <p class="eyebrow">${esc(lesson.topic?.gap || '')} · ${esc(lesson.level?.label || '')}</p>
        <h2 id="teach-lesson-title">${esc(lesson.topic?.title || '')}</h2>
        <p class="card-sub">${esc(lesson.topic?.question || '')}</p>
      </div></div>
      <p class="teach-narrative">${esc(lesson.narrative || '')}</p>
      <div class="table-wrap" tabindex="0" role="region" aria-label="Live evidence from the appraisal result">
        <table class="data-table teach-evidence">
          <caption>Live evidence read from the current result by dotted path; no number is recomputed.</caption>
          <thead><tr><th scope="col">Evidence</th><th scope="col">Path</th><th scope="col">Value</th></tr></thead>
          <tbody>${evidenceRows || '<tr><td colspan="3" class="muted">No evidence paths registered.</td></tr>'}</tbody>
        </table>
      </div>
      <details class="teach-maths">
        <summary>Show the Maths</summary>
        ${formulas ? `<div class="section-head"><h3 class="section-title">Formulas</h3></div><ul class="teach-formulas">${formulas}</ul>` : ''}
        ${od ? `<p class="card-sub">${esc(od)}</p>` : ''}
        ${steps ? `<ol class="trace-list">${steps}</ol>` : '<p class="muted">No live trace step is registered for this topic in the current run.</p>'}
        ${teachMathsBlocks(lesson)}
      </details>
      ${teachCheckpoints(lesson)}
      ${teachNavigation(lesson, topics)}
    </section>`;
  }

  function renderTeaching() {
    const element = $('#panel-teaching');
    if (!element || gatePanel(element, 'teaching')) return;
    const teaching = state.teaching;
    const levels = teaching.catalogue?.levels || [];
    const topics = teaching.catalogue?.topics || [];
    const levelButtons = levels.map((level) => {
      const done = teaching.topic && teachLevelDone(teaching.topic, level.id);
      return `<button type="button" class="teach-level${level.id === teaching.level ? ' is-active' : ''}" data-teach-level="${escAttr(level.id)}" aria-pressed="${level.id === teaching.level}">${esc(level.label)}${done ? '<span class="teach-done" aria-label="completed">✓</span>' : ''}</button>`;
    }).join('');
    const topicButtons = topics.map((topic) => {
      const done = teachLevelsDone(topic.id, levels);
      return `<button type="button" class="teach-topic${topic.id === teaching.topic ? ' is-active' : ''}" data-teach-topic="${escAttr(topic.id)}" aria-pressed="${topic.id === teaching.topic}"><span class="teach-gap">${esc(topic.gap)}</span>${esc(topic.title)}${done ? `<span class="teach-progress">${done}/${levels.length}</span>` : ''}</button>`;
    }).join('');
    let body;
    if (teaching.error) body = stateBlock('error', 'Teaching layer unavailable', teaching.error);
    else if (!teaching.lesson) body = `<section class="card">${stateBlock(teaching.loading ? 'loading' : 'empty', teaching.loading ? 'Loading lesson' : 'Pick a topic', teaching.loading ? 'Fetching the lesson from the local server…' : 'Choose one of the eight topics above to start.')}</section>`;
    else body = teachLessonMarkup(teaching.lesson, topics);
    element.innerHTML = `<div class="stack">
      <section class="card">
        ${cardHead('Teaching', 'WebTAG for Dummies', 'teaching-title', 'Three levels of depth over the same appraisal numbers. Switching level or topic never recalculates the model.')}
        <div class="teach-levels" role="group" aria-label="Teaching level">${levelButtons || '<span class="muted">Loading levels…</span>'}</div>
        <div class="teach-topics" role="group" aria-label="Teaching topics">${topicButtons || '<span class="muted">Loading topics…</span>'}</div>
      </section>
      ${body}
      ${teachBuckets(teaching.catalogue?.buckets || [], topics)}
      ${teachGlossary(teaching.catalogue?.glossary || [])}
    </div>`;
  }

  /* ---------------------------------------------------------------------- *
   * Distribution (SDI)
   * ---------------------------------------------------------------------- */
  function sdiCellClass(score) {
    if (!isNum(score)) return '';
    if (score <= -3) return 'sdi-n3';
    if (score === -2) return 'sdi-n2';
    if (score === -1) return 'sdi-n1';
    if (score === 0) return 'sdi-0';
    if (score === 1) return 'sdi-p1';
    if (score === 2) return 'sdi-p2';
    return 'sdi-p3';
  }

  function renderDistribution() {
    const element = $('#panel-distribution');
    if (!element || gatePanel(element, 'distribution')) return;
    const sdi = state.result.sdi || {};
    const groups = Array.isArray(sdi.groups) ? sdi.groups : [];
    const impacts = Array.isArray(sdi.impacts) ? sdi.impacts : [];
    const matrix = Array.isArray(sdi.matrix) ? sdi.matrix : [];
    if (!groups.length || !impacts.length || !matrix.length) {
      element.innerHTML = `<div class="card">${stateBlock('empty', 'No distributional data', 'The server did not return an SDI matrix for this scenario.')}</div>`;
      return;
    }
    const scale = sdi.scale && Object.keys(sdi.scale).length ? sdi.scale : SDI_LABELS;
    // The server emits matrix[group][impact] (see reporting.build_sdi).
    const body = groups.map((group, groupIndex) => `<tr>
      <th scope="row">${esc(group)}</th>
      ${impacts.map((impact, impactIndex) => {
        const raw = matrix[groupIndex]?.[impactIndex];
        const score = toNum(raw);
        if (score === null) return '<td class="sdi-cell">–</td>';
        const rounded = Math.max(-3, Math.min(3, Math.round(score)));
        const label = scale[String(rounded)] || SDI_LABELS[String(rounded)] || (rounded > 0 ? 'Beneficial' : rounded < 0 ? 'Adverse' : 'Neutral');
        return `<td class="sdi-cell ${sdiCellClass(rounded)}" title="${escAttr(`${group} - ${impact}: ${rounded}, ${label}`)}">
          <span aria-hidden="true">${rounded > 0 ? '+' : ''}${rounded}</span>
          <span class="sr-only">${esc(`${group} - ${impact}: ${rounded}, ${label}`)}</span>
        </td>`;
      }).join('')}
    </tr>`).join('');
    const legend = [-3, -2, -1, 0, 1, 2, 3].map((score) => `<span><i class="${sdiCellClass(score)}"></i>${score > 0 ? '+' : ''}${score} · ${esc(scale[String(score)] || SDI_LABELS[String(score)])}</span>`).join('');

    const a42 = sdi.a42 || {};
    const a42Summary = a42.summary || {};
    const screening = a42.screening || {};
    const distributional = a42.distributional || {};
    const mitigation = Array.isArray(a42.mitigation) ? a42.mitigation : [];
    const flaggedImpacts = Array.isArray(distributional.impacts_with_disproportionate_effect)
      ? distributional.impacts_with_disproportionate_effect : [];
    const a42Card = a42.unit ? `<section class="card" aria-labelledby="sdi-a42-title">
      <div class="card-head"><div><p class="eyebrow">TAG A4.2</p><h2 id="sdi-a42-title">Distributional workflow</h2><p class="card-sub">${esc(screening.note || 'Screening, scoping, significance and mitigation.')}</p></div></div>
      ${statStrip([
        ['Proportionality', titleCase(screening.proportionality || '–')],
        ['Triggers', fmtNum((screening.triggers || []).length, 0)],
        ['Overall rating', titleCase(a42Summary.overall_rating || '–')],
        ['Significant adverse cells', fmtNum(a42Summary.significant_adverse_cells, 0)],
        ['Mitigation actions', fmtNum(a42Summary.mitigation_actions, 0)],
      ])}
      ${flaggedImpacts.length ? arrayTable('Impacts with a disproportionate adverse effect.', ['Impact', 'Groups affected'],
        flaggedImpacts.map((impact) => [impact, ((distributional.by_impact || {})[impact]?.disproportionate_groups || []).join(', ')])) : ''}
      ${mitigation.length ? arrayTable('Mitigation for the adverse distributional effects.', ['Impact', 'Groups', 'Action'],
        mitigation.map((row) => [row.impact, (row.groups || []).join(', '), row.action])) : ''}
    </section>` : '';

    element.innerHTML = `<div class="stack">
      <section class="card" aria-labelledby="sdi-title">
        <div class="card-head"><div><p class="eyebrow">Distribution</p><h2 id="sdi-title">Social distributional impact</h2><p class="card-sub">Population groups by impact. Scores run from −3 (large adverse) to +3 (large beneficial).</p></div></div>
        <div class="table-wrap" tabindex="0" role="region" aria-label="Social distributional impact matrix">
          <table class="data-table sdi-table">
            <caption>SDI matrix: rows are population groups, columns are impacts. Each cell shows a score and its meaning is available to assistive technology.</caption>
            <thead><tr><th scope="col">Group</th>${impacts.map((impact) => `<th scope="col">${esc(impact)}</th>`).join('')}</tr></thead>
            <tbody>${body}</tbody>
          </table>
        </div>
        <div class="sdi-legend" role="group" aria-label="SDI score legend">${legend}</div>
      </section>
      ${a42Card}
    </div>`;
  }

  /* ---------------------------------------------------------------------- *
   * Strategy & Data
   * ---------------------------------------------------------------------- */
  function lensCard(title, subtitle, rows) {
    return `<article class="card" aria-label="${escAttr(title)}">
      <p class="eyebrow">Ethical lens</p>
      <h3>${esc(title)}</h3>
      <p class="card-sub">${esc(subtitle)}</p>
      ${rows.length ? simpleMetricTable(`${title} metrics.`, rows, `${title} table`) : stateBlock('empty', 'No lens data', 'The server did not return this lens.')}
    </article>`;
  }

  function renderStrategy() {
    const element = $('#panel-strategy');
    if (!element || gatePanel(element, 'strategy')) return;
    const strategy = state.result.strategy || {};
    const methodology = strategy.methodology || {};
    const scores = methodology.scores || {};
    const plan = strategy.data_collection_plan || {};
    const lenses = strategy.ethical_lenses || {};
    const log = strategy.uncertainty_log || {};
    const extensions = strategy.econometric_extensions || {};

    const paradigm = methodology.paradigm || '–';
    const pros = Array.isArray(methodology.pros) ? methodology.pros : [];
    const cons = Array.isArray(methodology.cons) ? methodology.cons : [];
    const scoreRows = Object.values(scores).map((dim) => [
      dim.label, fmtNum(dim.score, 2), fmtNum(dim.weight, 2), dim.rationale || '–',
    ]);

    const methods = Array.isArray(plan.methods) ? plan.methods : [];
    const methodRows = methods.map((m) => [m.method, m.tag_section, m.purpose, m.sample, m.status]);
    const synthetic = plan.synthetic_data || {};

    const ut = lenses.utilitarian || {};
    const eg = lenses.egalitarian || {};
    const suf = lenses.sufficientarian || {};
    const utilitarianRows = [
      ['Net surplus', fmtMoney(ut.net_surplus_m)],
      ['Total zone benefit', fmtMoney(ut.total_benefit_m)],
      ['Mean benefit per capita', ut.mean_benefit_per_capita_gbp === undefined ? '–' : `£${fmtNum(ut.mean_benefit_per_capita_gbp, 0)}`],
      ['Zones in benefit / deficit', `${fmtNum(ut.zones_in_benefit, 0)} / ${fmtNum(ut.zones_in_deficit, 0)}`],
    ];
    const egalitarianRows = [
      ['Gini of per-capita benefit', fmtNum(eg.gini_per_capita_benefit, 3)],
      ['Bottom-quintile benefit share', eg.bottom_quintile_benefit_share === null || eg.bottom_quintile_benefit_share === undefined ? '–' : fmtPct(eg.bottom_quintile_benefit_share * 100)],
      ['Bottom-quintile population share', fmtPct((eg.bottom_quintile_population_share || 0) * 100)],
      ['Bottom-quintile benefit per capita', eg.bottom_quintile_mean_benefit_per_capita_gbp === undefined ? '–' : `£${fmtNum(eg.bottom_quintile_mean_benefit_per_capita_gbp, 0)}`],
      ['Bottom-quintile mean IMD decile', fmtNum(eg.bottom_quintile_mean_imd_decile, 1)],
    ];
    const sufficientarianRows = [
      [`Zones meeting ${fmtNum(suf.threshold_min, 0)}-min access`, fmtPct((suf.pct_zones_meeting_15min || 0) * 100)],
      [`Population meeting ${fmtNum(suf.threshold_min, 0)}-min access`, fmtPct((suf.pct_population_meeting_15min || 0) * 100)],
      ['Median access time', suf.median_access_min === null || suf.median_access_min === undefined ? '–' : `${fmtNum(suf.median_access_min, 1)} min`],
      ['Zones meeting log-sum threshold', fmtPct((suf.pct_zones_meeting_logsum || 0) * 100)],
      ['Motility score', fmtNum(suf.motility_score, 3)],
      ['Bottom-quintile motility', fmtNum(suf.bottom_quintile_motility, 3)],
    ];

    const entries = Array.isArray(log.entries) ? log.entries : [];
    const categories = ['Model Parameter Error', 'National Demand Growth', 'Local Dependent-Development Risk'];
    const logBlocks = categories.map((category, index) => {
      const rows = entries.filter((entry) => entry.category === category)
        .map((entry) => [entry.id, entry.risk, entry.distribution, entry.range, entry.status]);
      return `<section class="card" aria-labelledby="unc-heading-${index}">
        <div class="card-head"><div><p class="eyebrow">TAG Unit M4</p><h3 id="unc-heading-${index}">${esc(category)}</h3><p class="card-sub">${fmtNum(rows.length, 0)} entr${rows.length === 1 ? 'y' : 'ies'} classified in this group.</p></div></div>
        ${rows.length ? arrayTable(`${category} entries in the uncertainty log.`, ['ID', 'Risk', 'Distribution', 'Range', 'Status'], rows) : stateBlock('empty', 'No entries', 'No uncertainty entries were classified in this group.')}
      </section>`;
    }).join('');

    const departure = extensions.departure_time || {};
    const shares = departure.shares || {};
    const ict = extensions.ict || {};
    const ps = extensions.path_size || {};
    const psMeans = ps.mean_ps_by_mode || {};
    const extensionRows = [
      ['Peak / shoulder / off-peak share', `${fmtPct((shares.peak || 0) * 100)} / ${fmtPct((shares.shoulder || 0) * 100)} / ${fmtPct((shares['off-peak'] || 0) * 100)}`],
      ['Peak-spreading relief', fmtSignedPct(departure.peak_spreading_relief_pct)],
      ['Peak-share information elasticity', fmtNum(departure.info_elasticity_peak_share, 3)],
      ['ICT in-vehicle time discount', `${fmtNum((ict.ivt_discount ?? 1) * 100, 0)}%`],
      ['Real-time wait discount', `${fmtNum((ict.wait_reliability_discount ?? 1) * 100, 0)}%`],
      ['ICT-equipped / real-time services', `${fmtNum(ict.ict_equipped_services, 0)} / ${fmtNum(ict.real_time_info_services, 0)}`],
      ['Path Size beta', fmtNum(ps.beta, 2)],
      ['Mean Path Size by mode', Object.entries(psMeans).map(([mode, value]) => `${titleCase(mode)} ${fmtNum(value, 3)}`).join(' · ') || '–'],
    ];

    element.innerHTML = `<div class="stack">
      <section class="card card--cream overview-hero" aria-labelledby="strategy-hero-title">
        <div class="hero-main">
          <p class="eyebrow">Methodology &amp; data strategy</p>
          <h2 id="strategy-hero-title">Recommended paradigm: ${esc(paradigm)}</h2>
          <p class="hero-desc">Weighted need score ${fmtNum(methodology.weighted_score, 3)} · ${esc(methodology.decision_rule || 'no decision rule fired')}</p>
        </div>
        <div class="hero-side">
          <p class="hero-label">Paradigm</p>
          <p class="hero-bcr">${esc(paradigm)}</p>
        </div>
      </section>

      <section class="card" aria-labelledby="strategy-score-title">
        <div class="card-head"><div><p class="eyebrow">Diagnosis</p><h2 id="strategy-score-title">Five-dimension methodology score</h2><p class="card-sub">Scores run 0 to 1. Weights: spatial 15%, tours 25%, intra-household 20%, time of day 20%, price and income 20%.</p></div></div>
        ${scoreRows.length ? arrayTable('Methodology need scores by dimension, with the driver of each score.', ['Dimension', 'Score', 'Weight', 'Why'], scoreRows) : stateBlock('empty', 'No methodology scores', 'The server did not return a methodology diagnosis.')}
        <div class="grid-2" style="margin-top:24px">
          <div class="case-block"><h4>Strengths of ${esc(paradigm)}</h4><ul>${pros.map((item) => `<li>${esc(item)}</li>`).join('') || '<li>–</li>'}</ul></div>
          <div class="case-block"><h4>Limitations of ${esc(paradigm)}</h4><ul>${cons.map((item) => `<li>${esc(item)}</li>`).join('') || '<li>–</li>'}</ul></div>
        </div>
      </section>

      <section class="card" aria-labelledby="data-plan-title">
        <div class="card-head"><div><p class="eyebrow">${esc(plan.unit || 'TAG Unit M1.2')}</p><h2 id="data-plan-title">Data collection matrix</h2><p class="card-sub">Evidence required to build and validate the ${esc(paradigm)} model.</p></div></div>
        ${methodRows.length ? arrayTable('Data collection methods, samples and the model components they feed.', ['Method', 'TAG section', 'Purpose', 'Sample', 'Status'], methodRows) : stateBlock('empty', 'No data plan', 'The server did not return a TAG M1.2 data plan.')}
      </section>

      <section class="card card--cream" aria-labelledby="synthetic-title">
        <p class="eyebrow">Data ethics</p>
        <h2 id="synthetic-title">${esc(synthetic.policy || 'Synthetic data policy')}</h2>
        <p>${esc(synthetic.statement || '')}</p>
        <p class="muted">${esc(synthetic.permitted_use || '')}</p>
        <p class="muted">${esc(synthetic.validation_gate || '')}</p>
      </section>

      <div class="section-head"><h2 class="section-title">Ethical appraisal lenses</h2></div>
      <div class="grid-3">
        ${lensCard('Utilitarian', 'Aggregate welfare: net surplus and who receives the benefits.', utilitarianRows)}
        ${lensCard('Egalitarian', 'How evenly benefits are distributed, and what reaches the most deprived quintile.', egalitarianRows)}
        ${lensCard('Sufficientarian', 'Whether zones clear a minimum access floor, plus a motility capability score.', sufficientarianRows)}
      </div>

      <div class="section-head"><h2 class="section-title">${esc(log.unit || 'TAG Unit M4 uncertainty log')}</h2><p class="muted">${fmtNum(log.summary?.total, 0)} entries · ${fmtNum(log.summary?.open, 0)} open</p></div>
      ${logBlocks}

      <section class="card" aria-labelledby="extensions-title">
        <div class="card-head"><div><p class="eyebrow">Econometric extensions</p><h2 id="extensions-title">Departure time, ICT and Path Size</h2><p class="card-sub">Time-of-day peak spreading, productive travel time and overlap-corrected mode choice.</p></div></div>
        ${simpleMetricTable('Econometric extension summary.', extensionRows, 'Econometric extensions table')}
      </section>
    </div>`;
  }

  /* ---------------------------------------------------------------------- *
   * Sensitivity
   * ---------------------------------------------------------------------- */
  function tornadoChart(rows, baseBcr) {
    const params = (Array.isArray(rows) ? rows : []).filter((row) => row && (toNum(row.low_bcr) !== null || toNum(row.high_bcr) !== null));
    if (!params.length) return stateBlock('empty', 'No sensitivity results', 'No parameter sensitivity data was returned for this scenario.');
    const swingOf = (row) => {
      const swing = toNum(row.swing);
      if (swing !== null) return Math.abs(swing);
      const low = toNum(row.low_bcr);
      const high = toNum(row.high_bcr);
      return low !== null && high !== null ? Math.abs(high - low) : 0;
    };
    const sorted = params.slice().sort((a, b) => swingOf(b) - swingOf(a));
    const base = toNum(baseBcr) ?? 1;
    const values = [base];
    sorted.forEach((row) => {
      [row.low_bcr, row.high_bcr].forEach((value) => {
        const number = toNum(value);
        if (number !== null) values.push(number);
      });
    });
    let min = Math.min(...values);
    let max = Math.max(...values);
    if (min === max) { min -= 0.1; max += 0.1; }
    const padding = (max - min) * 0.08;
    min -= padding;
    max += padding;

    const W = 780;
    const labelW = 210;
    const padR = 112;
    const padT = 38;
    const rowH = 34;
    const axisH = 44;
    const H = padT + sorted.length * rowH + axisH;
    const plotW = W - labelW - padR;
    const x = (value) => labelW + ((value - min) / (max - min)) * plotW;
    const baseX = x(base);
    const ticks = niceTicks(min, max, 5);
    const tickMarkup = ticks.map((tick) => `<line x1="${x(tick).toFixed(1)}" x2="${x(tick).toFixed(1)}" y1="${padT - 8}" y2="${H - axisH + 4}" stroke="#708090" stroke-opacity="0.18"/>
      <text x="${x(tick).toFixed(1)}" y="${H - axisH + 22}" text-anchor="middle" class="svg-muted">${fmtNum(tick, 2)}</text>`).join('');

    const rowMarkup = sorted.map((row, index) => {
      const y = padT + index * rowH;
      const low = toNum(row.low_bcr);
      const high = toNum(row.high_bcr);
      const parameter = String(row.parameter ?? 'Parameter');
      const lowSetting = toNum(row.low);
      const highSetting = toNum(row.high);
      const segments = [];
      if (low !== null) {
        const colour = low < base ? '#FF4500' : '#0000CD';
        segments.push(`<rect x="${Math.min(baseX, x(low)).toFixed(1)}" y="${y + 7}" width="${Math.max(1.5, Math.abs(x(low) - baseX)).toFixed(1)}" height="16" rx="2" fill="${colour}"><title>${esc(`${parameter}: BCR ${fmtNum(low, 2)} at the low setting${lowSetting !== null ? ` (${fmtNum(lowSetting, 2)})` : ''}`)}</title></rect>`);
      }
      if (high !== null) {
        const colour = high < base ? '#FF4500' : '#0000CD';
        segments.push(`<rect x="${Math.min(baseX, x(high)).toFixed(1)}" y="${y + 7}" width="${Math.max(1.5, Math.abs(x(high) - baseX)).toFixed(1)}" height="16" rx="2" fill="${colour}"><title>${esc(`${parameter}: BCR ${fmtNum(high, 2)} at the high setting${highSetting !== null ? ` (${fmtNum(highSetting, 2)})` : ''}`)}</title></rect>`);
      }
      const rangeLabel = `${low === null ? '–' : fmtNum(low, 2)}–${high === null ? '–' : fmtNum(high, 2)}`;
      return `<g>
        <text x="${labelW - 12}" y="${y + 19}" text-anchor="end" class="svg-label">${esc(truncate(parameter, 28))}</text>
        ${segments.join('')}
        <text x="${W - 8}" y="${y + 19}" text-anchor="end" class="svg-muted">${rangeLabel}</text>
      </g>`;
    }).join('');

    const baseLabelX = Math.max(labelW + 4, Math.min(W - padR - 4, baseX));
    const baseAnchor = baseX > W - padR - 70 ? 'end' : baseX < labelW + 70 ? 'start' : 'middle';
    const tableRows = sorted.map((row) => `<tr>
      <td>${esc(row.parameter ?? 'Parameter')}</td>
      <td class="num">${fmtNum(row.low, 2)}</td>
      <td class="num">${fmtNum(row.high, 2)}</td>
      <td class="num">${fmtNum(row.low_bcr, 2)}</td>
      <td class="num">${fmtNum(row.high_bcr, 2)}</td>
      <td class="num">${fmtNum(row.swing, 2)}</td>
    </tr>`).join('');

    return `<figure class="chart-figure">
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="tornado-title tornado-desc">
        <title id="tornado-title">Tornado diagram of BCR sensitivity</title>
        <desc id="tornado-desc">Parameters ranked by swing around a base benefit–cost ratio of ${fmtNum(base, 2)}. Bars to the left of the base are adverse, bars to the right are beneficial.</desc>
        ${tickMarkup}
        <line x1="${baseX.toFixed(1)}" x2="${baseX.toFixed(1)}" y1="${padT - 10}" y2="${H - axisH + 4}" stroke="#708090" stroke-width="1" stroke-dasharray="3 4"/>
        <text x="${baseLabelX.toFixed(1)}" y="${padT - 18}" text-anchor="${baseAnchor}" class="svg-muted">Base BCR ${fmtNum(base, 2)}</text>
        ${rowMarkup}
        <line x1="${labelW}" x2="${labelW + plotW}" y1="${H - axisH + 4}" y2="${H - axisH + 4}" stroke="#708090" stroke-opacity="0.4"/>
        <text x="${labelW + plotW / 2}" y="${H - 2}" text-anchor="middle" class="svg-axis-title">Benefit–cost ratio</text>
      </svg>
      <figcaption class="chart-summary">Each parameter is varied between its low and high settings. The bars show the resulting BCR; orange bars fall below the base case, blue bars rise above it.</figcaption>
      <div class="chart-legend"><span><i style="background:#FF4500"></i>Below base BCR</span><span><i style="background:#0000CD"></i>Above base BCR</span><span><i style="background:#708090"></i>Base case</span></div>
      <details class="chart-data">
        <summary>Data table</summary>
        <table class="data-table">
          <caption>Tornado inputs and outputs, sorted by BCR swing.</caption>
          <thead><tr><th scope="col">Parameter</th><th scope="col" class="num">Low</th><th scope="col" class="num">High</th><th scope="col" class="num">BCR low</th><th scope="col" class="num">BCR high</th><th scope="col" class="num">Swing</th></tr></thead>
          <tbody>${tableRows}</tbody>
        </table>
      </details>
    </figure>`;
  }

  function monteCarloChart(mc) {
    const bins = Array.isArray(mc?.histogram?.bins) ? mc.histogram.bins : [];
    const counts = Array.isArray(mc?.histogram?.counts) ? mc.histogram.counts : [];
    if (!bins.length || !counts.length) {
      return stateBlock('empty', 'No Monte Carlo distribution', 'The server did not return a histogram for this scenario.');
    }
    const W = 780;
    const H = 360;
    const ml = 56;
    const mr = 20;
    const mt = 32;
    const mb = 52;
    const minBin = Math.min(...bins);
    const maxBin = Math.max(...bins);
    const x = (value) => ml + ((value - minBin) / ((maxBin - minBin) || 1)) * (W - ml - mr);
    const yMax = Math.max(...counts, 1);
    const y = (count) => H - mb - (count / yMax) * (H - mt - mb);
    const isEdges = bins.length === counts.length + 1;
    const spacing = bins.length > 1 ? (maxBin - minBin) / (bins.length - 1) : 1;
    const bars = counts.map((count, index) => {
      const left = isEdges ? x(bins[index]) : x(bins[index] - spacing / 2);
      const right = isEdges ? x(bins[index + 1]) : x(bins[index] + spacing / 2);
      const width = Math.max(1, right - left - 1.5);
      return `<rect x="${left.toFixed(1)}" y="${y(count).toFixed(1)}" width="${width.toFixed(1)}" height="${(H - mb - y(count)).toFixed(1)}" fill="#0000CD" opacity="0.6"><title>${esc(`BCR ${fmtNum(bins[index], 2)} to ${fmtNum(isEdges ? bins[index + 1] : bins[index] + spacing, 2)}: ${fmtNum(count, 0)} draws`)}</title></rect>`;
    }).join('');

    const marks = [
      { value: toNum(mc.p5), label: 'P5', colour: '#000080' },
      { value: toNum(mc.p50), label: 'P50', colour: '#000080' },
      { value: toNum(mc.p95), label: 'P95', colour: '#000080' },
      { value: toNum(mc.mean_bcr), label: 'Mean', colour: '#C71585' },
    ].filter((mark) => mark.value !== null && mark.value >= minBin - 1e-9 && mark.value <= maxBin + 1e-9);

    let lastLabelX = -Infinity;
    let lane = 0;
    const markMarkup = marks.map((mark) => {
      const px = x(mark.value);
      lane = px - lastLabelX < 54 ? (lane + 1) % 2 : 0;
      lastLabelX = px;
      const labelY = mt - 10 - lane * 13;
      return `<line x1="${px.toFixed(1)}" x2="${px.toFixed(1)}" y1="${mt}" y2="${H - mb}" stroke="${mark.colour}" stroke-width="1.5"${mark.label === 'Mean' ? ' stroke-dasharray="5 4"' : ''}/>
        <text x="${px.toFixed(1)}" y="${labelY}" text-anchor="middle" font-size="10" fill="${mark.colour}" font-weight="600">${mark.label}</text>`;
    }).join('');

    const ticks = niceTicks(minBin, maxBin, 6).map((tick) => `<line x1="${x(tick).toFixed(1)}" x2="${x(tick).toFixed(1)}" y1="${H - mb}" y2="${H - mb + 4}" stroke="#708090" stroke-opacity="0.5"/>
      <text x="${x(tick).toFixed(1)}" y="${H - mb + 18}" text-anchor="middle" class="svg-muted">${fmtNum(tick, 2)}</text>`).join('');
    const yTicks = [0, 0.25, 0.5, 0.75, 1].map((fraction) => {
      const value = Math.round(yMax * fraction);
      return `<line x1="${ml - 4}" x2="${ml}" y1="${y(value).toFixed(1)}" y2="${y(value).toFixed(1)}" stroke="#708090" stroke-opacity="0.5"/>
        <text x="${ml - 8}" y="${(y(value) + 3).toFixed(1)}" text-anchor="end" class="svg-muted">${fmtNum(value, 0)}</text>`;
    }).join('');

    return `<figure class="chart-figure">
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="mc-title mc-desc">
        <title id="mc-title">Monte Carlo distribution of the benefit–cost ratio</title>
        <desc id="mc-desc">Histogram of ${fmtNum(mc.draws, 0)} draws with a mean BCR of ${fmtNum(mc.mean_bcr, 2)}. The 5th percentile is ${fmtNum(mc.p5, 2)}, the median ${fmtNum(mc.p50, 2)} and the 95th percentile ${fmtNum(mc.p95, 2)}. The probability that BCR exceeds one is ${fmtPct(asPercent(mc.prob_bcr_gt_1), 0)}.</desc>
        ${bars}
        <line x1="${ml}" x2="${W - mr}" y1="${H - mb}" y2="${H - mb}" stroke="#708090" stroke-opacity="0.4"/>
        ${ticks}
        ${yTicks}
        ${markMarkup}
        <text x="${(ml + W - mr) / 2}" y="${H - 4}" text-anchor="middle" class="svg-axis-title">Benefit–cost ratio</text>
        <text x="14" y="${(mt + H - mb) / 2}" text-anchor="middle" transform="rotate(-90 14 ${(mt + H - mb) / 2})" class="svg-axis-title">Draws</text>
      </svg>
      <figcaption class="chart-summary">Distribution of BCR across ${fmtNum(mc.draws, 0)} Monte Carlo draws. Navy lines mark the 5th, 50th and 95th percentiles; the magenta dashed line is the mean.</figcaption>
      <div class="chart-legend"><span><i class="swatch-block" style="background:#0000CD;opacity:.6"></i>Draws</span><span><i style="background:#000080"></i>P5 / P50 / P95</span><span><i style="background:#C71585"></i>Mean</span></div>
    </figure>`;
  }

  function renderSensitivity() {
    const element = $('#panel-sensitivity');
    if (!element || gatePanel(element, 'sensitivity')) return;
    const result = state.result;
    const tornadoRows = Array.isArray(result.tornado) ? result.tornado : [];
    const mc = result.monte_carlo || null;
    const baseBcr = result.kpis?.bcr;

    const probability = asPercent(mc?.prob_bcr_gt_1);
    const summaryRows = mc ? [
      ['Draws', fmtNum(mc.draws, 0)],
      ['Mean BCR', fmtNum(mc.mean_bcr, 2)],
      ['5th percentile', fmtNum(mc.p5, 2)],
      ['Median (P50)', fmtNum(mc.p50, 2)],
      ['95th percentile', fmtNum(mc.p95, 2)],
      ['Probability BCR > 1', probability === null ? '–' : fmtPct(probability, 0)],
    ] : [];

    element.innerHTML = `<div class="stack">
      <section class="card chart-card" aria-labelledby="tornado-heading">
        <div class="card-head">
          <div>
            <p class="eyebrow">Sensitivity</p>
            <h2 id="tornado-heading">Tornado diagram</h2>
            <p class="card-sub">Parameters ranked by their swing in BCR around the base case.</p>
          </div>
        </div>
        ${tornadoRows.length ? tornadoChart(tornadoRows, baseBcr) : stateBlock('empty', 'No tornado data', 'The server did not return parameter sensitivity results.')}
      </section>

      <section class="card chart-card" aria-labelledby="mc-heading">
        <div class="card-head">
          <div>
            <p class="eyebrow">Sensitivity</p>
            <h2 id="mc-heading">Monte Carlo</h2>
            <p class="card-sub">Distribution of the benefit–cost ratio across probabilistic draws.</p>
          </div>
        </div>
        ${mc ? `${monteCarloChart(mc)}
          <div class="section-head" style="margin-top:24px"><h3 class="section-title">Summary statistics</h3></div>
          ${simpleMetricTable('Monte Carlo summary statistics for the benefit–cost ratio.', summaryRows, 'Monte Carlo summary table')}`
          : stateBlock('empty', 'No Monte Carlo results', 'The server did not return a Monte Carlo distribution.')}
      </section>
    </div>`;
  }

  /* ---------------------------------------------------------------------- *
   * Advanced appraisal & audit (USL modules)
   * ---------------------------------------------------------------------- */
  const CRITERION_SHORT = {
    'Value for money (BCR)': 'BCR',
    'Distributional equity': 'Equity',
    'Accessibility & ridership': 'Access',
    'Deliverability & cost': 'Delivery',
    'Carbon & environment': 'Carbon',
    'Growth & wider impacts': 'Growth',
  };

  function advCard(title, sub, body, eyebrow = 'USL / TAG A2.1') {
    return `<section class="card adv-card">
      <div class="card-head"><div>
        <p class="eyebrow">${esc(eyebrow)}</p>
        <h2>${esc(title)}</h2>
        ${sub ? `<p class="card-sub">${esc(sub)}</p>` : ''}
      </div></div>
      ${body}
    </section>`;
  }

  function kGauge(value, threshold = 5) {
    const k = toNum(value) ?? 0;
    const target = Math.max(toNum(threshold) ?? 5, 1);
    const percent = Math.max(2, Math.min(100, (k / target) * 100));
    const tone = k >= target ? 'is-ok' : k >= Math.ceil(target / 2) ? 'is-warn' : 'is-bad';
    return `<span class="k-gauge ${tone}" role="img" aria-label="k-anonymity ${k} against a threshold of ${target}">
      <span style="width:${percent}%"></span><b>k=${k}</b></span>`;
  }

  function placeBasedCard(block) {
    const places = Array.isArray(block?.places) ? block.places : [];
    if (!places.length) return '';
    const summary = block.summary || {};
    const rows = places.map((place) => [
      place.name || '–',
      fmtNum(place.population, 0),
      fmtMoney(place.benefit_m, 2),
      fmtGbp(place.benefit_per_capita_gbp, 0),
      fmtPct(place.accessibility_delta, 2),
      fmtNum(place.regeneration_score, 1),
    ]);
    return advCard('Place-based analysis', `Benefits concentrated by ${titleCase(block.grouping || 'place')} (TAG A4.3).`, `
      <div class="adv-chips">
        ${metricChip('Places', fmtNum(summary.n_places ?? places.length, 0))}
        ${metricChip('Total benefit', fmtMoney(summary.total_benefit_m, 2))}
        ${metricChip('Gini per-capita benefit', fmtNum(summary.gini_per_capita_benefit, 3))}
        ${metricChip('Pop-weighted mean £/capita', fmtGbp(summary.population_weighted_mean_benefit_per_capita_gbp, 0))}
        ${metricChip('Most benefiting', summary.most_benefiting_place || '–')}
        ${metricChip('Least benefiting', summary.least_benefiting_place || '–')}
      </div>
      ${arrayTable('Place-based benefits, GBP m PV and per-capita terms.', ['Place', 'Population', 'Benefit £m', '£ per capita', 'Accessibility Δ%', 'Regeneration score'], rows)}`, 'USL / TAG A4.3');
  }

  function evaluationCard(plan) {
    if (!plan || typeof plan !== 'object') return '';
    const design = plan.design || {};
    const indicators = Array.isArray(plan.indicators) ? plan.indicators : [];
    const milestones = Array.isArray(plan.milestones) ? plan.milestones : [];
    const indicatorRows = indicators.map((row) => [
      row.id, row.indicator, row.unit, row.baseline, row.target, row.frequency,
    ]);
    const milestoneRows = milestones.map((row) => [row.milestone, row.focus, row.reporting]);
    const paragraph = design.rationale || (design.recommended ? titleCase(String(design.recommended).replace(/_/g, ' ')) : '');
    return advCard('Monitoring & evaluation (E1)', 'TAG E1 evaluation plan: recommended design, monitoring indicators and milestones.', `
      ${paragraph ? `<p class="adv-note">${esc(paragraph)}</p>` : ''}
      ${indicatorRows.length ? arrayTable('Monitoring indicators with baselines and targets.', ['ID', 'Indicator', 'Unit', 'Baseline', 'Target', 'Frequency'], indicatorRows) : ''}
      ${milestoneRows.length ? arrayTable('Evaluation milestones and reporting.', ['Milestone', 'Focus', 'Reporting'], milestoneRows) : ''}`, 'USL / TAG E1');
  }

  function renderAdvanced() {
    const element = $('#panel-advanced');
    if (!element || gatePanel(element, 'advanced')) return;
    const advanced = state.result?.advanced || {};
    const evaluation = evaluationCard(state.result?.evaluation);
    if (!Object.keys(advanced).length && !evaluation) {
      element.innerHTML = `<div class="card">${stateBlock('empty', 'No advanced appraisal', 'The server did not return the USL advanced appraisal block.')}</div>`;
      return;
    }
    element.innerHTML = `<div class="stack">
      <div class="adv-heading">
        <p class="eyebrow">Urban Systems Lab · DfT TAG Unit A2.1</p>
        <h2>Advanced Appraisal &amp; Audit</h2>
        <p class="muted">Nested logit, wider economic impacts, thick+thin data fusion, multi-stakeholder consensus and a glass-box derivation viewer.</p>
      </div>
      ${nestedLogitCard(advanced.nested_logit || {})}
      ${latentCyclingCard(advanced.latent_cycling || {})}
      ${weiCard(advanced.wei || {})}
      ${fusionCard(advanced.fusion || {})}
      ${consensusCard(advanced.consensus || {})}
      ${placeBasedCard(advanced.place_based)}
      ${evaluation}
      ${inspectorCard(advanced.inspector || {})}
    </div>`;
  }

  function nestedLogitCard(nl) {
    const mnl = nl.mnl || {};
    const nested = nl.nested || {};
    const modes = Object.keys(mnl.shares_scheme || nested.shares_scheme || {});
    const rows = [
      ['MNL (μ = 1)', ...modes.map((mode) => fmtPct((mnl.shares_scheme?.[mode] || 0) * 100, 1))],
      [`Nested logit (μ = ${fmtNum(nl.mu, 2)})`, ...modes.map((mode) => fmtPct((nested.shares_scheme?.[mode] || 0) * 100, 1))],
      ['Difference (NL − MNL)', ...modes.map((mode) => `${fmtNum((nl.share_difference_scheme?.[mode] || 0) * 100, 2)} pp`)],
    ];
    const red = nl.red_bus_blue_bus || {};
    const redRows = [
      ['MNL car share', fmtPct((red.mnl?.base?.car || 0) * 100, 1), fmtPct((red.mnl?.scheme?.car || 0) * 100, 1)],
      ['Nested car share', fmtPct((red.nested?.base?.car || 0) * 100, 1), fmtPct((red.nested?.scheme?.car || 0) * 100, 1)],
      ['MNL bus share', fmtPct(((red.mnl?.base?.red_bus || 0) + (red.mnl?.base?.blue_bus || 0)) * 100, 1), fmtPct(((red.mnl?.scheme?.red_bus || 0) + (red.mnl?.scheme?.blue_bus || 0)) * 100, 1)],
      ['Nested bus share', fmtPct(((red.nested?.base?.red_bus || 0) + (red.nested?.base?.blue_bus || 0)) * 100, 1), fmtPct(((red.nested?.scheme?.red_bus || 0) + (red.nested?.scheme?.blue_bus || 0)) * 100, 1)],
    ];
    const chips = `<div class="adv-chips">
      ${metricChip('Nests', Object.entries(nl.nests || {}).map(([nest, modesInNest]) => `${nest}: ${modesInNest.join('/')}`).join(' · '))}
      ${metricChip('MNL CV', fmtGbp(mnl.cv_gbp_weighted, 4))}
      ${metricChip('NL CV', fmtGbp(nested.cv_gbp_weighted, 4))}
      ${metricChip('CV difference', fmtSignedPct(nl.cv_difference_pct))}
    </div>`;
    return advCard('2-Level nested logit', 'IIA is relaxed within nests; μ = 1 reproduces MNL exactly.', `${chips}
      ${arrayTable('Scheme mode shares, MNL against nested logit.', ['Model', ...modes.map(titleCase)], rows)}
      <div class="section-head"><h3 class="section-title">Red-bus / blue-bus IIA bias</h3></div>
      ${arrayTable('Classic bus-correlation example.', ['Model', 'Before', 'After'], redRows)}
      <p class="adv-note">The nested model diverts ${fmtNum(red.iia_bias_pct, 1)}% more demand from the red bus than MNL, which treats every bus line as independent.</p>`);
  }

  function latentCyclingCard(data) {
    const base = data.base || {};
    const scheme = data.scheme || {};
    const bands = scheme.by_distance_band || {};
    const rows = Object.entries(bands).map(([band, row]) => [
      band, fmtNum(row.trips, 0), fmtNum(row.latent, 1),
      fmtPct((row.latent_share || 0) * 100, 2),
    ]);
    const delta = Number(data.delta_latent_trips) || 0;
    const chips = `<div class="adv-chips">
      ${metricChip('Base latent trips', fmtNum(base.latent_trips, 1))}
      ${metricChip('Scheme latent trips', fmtNum(scheme.latent_trips, 1))}
      ${metricChip('Change', `${delta >= 0 ? '+' : ''}${fmtNum(delta, 1)}`)}
      ${metricChip('Scheme share', fmtPct((scheme.share_of_trips || 0) * 100, 2))}
      ${metricChip('Cycle quality', fmtNum(scheme.quality, 2))}
    </div>`;
    return advCard('Latent cycling demand', 'Suppressed cycle trips the choice set cannot represent: a binary logit against the best motorised alternative, tapered by distance propensity.', `${chips}
      ${rows.length ? arrayTable('Scheme latent demand by distance band.', ['Distance band', 'Trips', 'Latent', 'Share'], rows) : ''}
      <p class="adv-note">Health potential ${fmtNum(scheme.met_minutes, 0)} MET-minutes per modelled day; mean latent trip ${fmtNum(scheme.mean_distance_km, 2)} km.</p>`);
  }

  function weiCard(wei) {
    const agg = wei.agglomeration || {};
    const levels = wei.levels || {};
    const chips = `<div class="adv-chips">
      ${metricChip('Core BCR', fmtNum(wei.core_bcr, 2))}
      ${metricChip('WEI-adjusted BCR', fmtNum(wei.adjusted_bcr, 2))}
      ${metricChip('WEI uplift', fmtMoneyAuto(wei.wei_uplift_m))}
      ${metricChip('Mean density change', fmtPctAuto(agg.mean_change_pct))}
    </div>`;
    const rows = [
      ['Agglomeration', fmtMoneyAuto(agg.pv_m), fmtMoneyAuto(agg.delta_gva_m_per_year)],
      ['Imperfect competition', fmtMoneyAuto(wei.imperfect_competition?.pv_m), fmtPct((wei.imperfect_competition?.uplift_rate || 0) * 100, 0)],
      ['Labour supply (tax wedge)', fmtMoneyAuto(wei.labour_supply?.pv_m), fmtMoneyAuto(wei.labour_supply?.annual_tax_m)],
      ['Total WEIs', fmtMoneyAuto(levels.level_3_wei?.total_m), ''],
    ];
    return advCard('Wider Economic Impacts', 'DfT TAG Unit A2.1 Level-3 uplifts reported alongside the Level-1 core appraisal.', `${chips}
      ${arrayTable('WEI monetisation, GBP m PV (annual where noted).', ['Channel', 'Present value', 'Annual'], rows)}
      <p class="adv-note">Effective employment density ${fmtNumAuto(agg.ed_base_mean)} → ${fmtNumAuto(agg.ed_scheme_mean)} with ε<sub>agg</sub> = ${fmtNum(agg.elasticity, 2)} and γ = ${fmtNum(agg.gamma, 2)}. Adjusted NPV ${fmtMoneyAuto(wei.adjusted_npv_m)} against core NPV ${fmtMoneyAuto(wei.core_npv_m)}.</p>`);
  }

  function fusionCard(fusion) {
    const chips = `<div class="adv-chips">
      ${metricChip('Thin total', fmtNum(fusion.thin_total, 0))}
      ${metricChip('Fused total', fmtNum(fusion.fused_total, 0))}
      ${metricChip('Totals preserved', fusion.totals_preserved ? 'yes' : 'no')}
      ${metricChip('IPF error', fmtNum(fusion.max_error, 10))}
    </div>`;
    const attributeRows = Object.entries(fusion.attribute_means || {})
      .map(([attribute, value]) => [humanise(attribute), fmtNum(value, 4)]);
    const privacy = Array.isArray(fusion.privacy) ? fusion.privacy : [];
    const gauges = privacy.map((row) => `<div class="k-row">
      <span>${esc(row.spatial)} · ${esc(row.temporal)}</span>${kGauge(row.min_k, row.threshold)}
    </div>`).join('');
    const privacyRows = privacy.map((row) => [
      `${row.spatial} · ${row.temporal}`, String(row.cells), `k=${row.min_k}`,
      fmtPct((row.share_cells_below || 0) * 100, 0), fmtNum(row.reid_risk_max, 2),
      fmtPct((row.utility_retained || 0) * 100, 0),
    ]);
    return advCard('Thick + thin fusion & privacy', 'Small-but-thick survey semantics balanced to the large-but-thin OD margins, with a k-anonymity trade-off simulator.', `${chips}
      <div class="adv-split">
        <div>
          <div class="section-head"><h3 class="section-title">Enriched attribute means</h3></div>
          ${arrayTable('Posterior attribute means across the fused matrix.', ['Attribute', 'Mean'], attributeRows)}
        </div>
        <div>
          <div class="section-head"><h3 class="section-title">k-anonymity gauge (threshold 5)</h3></div>
          <div class="k-gauges">${gauges || '<p class="muted">No privacy levels returned.</p>'}</div>
        </div>
      </div>
      ${privacyRows.length ? arrayTable('Disclosure control across spatial and temporal aggregation levels.', ['Spatial · temporal', 'Cells', 'Min k', 'Cells below', 'Max re-id risk', 'Utility retained'], privacyRows) : ''}`);
  }

  function consensusCard(consensus) {
    const stakeholders = Array.isArray(consensus.stakeholders) ? consensus.stakeholders : [];
    const criteria = Array.isArray(consensus.criteria) ? consensus.criteria : [];
    if (!stakeholders.length) {
      return advCard('Multi-stakeholder ROD consensus', 'Rank-order centroid weights by persona.', stateBlock('empty', 'No consensus data', 'The server did not return a stakeholder matrix.'));
    }
    const head = `<tr><th scope="col">Stakeholder</th>${criteria.map((criterion) => `<th scope="col" title="${escAttr(criterion)}">${esc(CRITERION_SHORT[criterion] || truncate(criterion, 10))}</th>`).join('')}</tr>`;
    const body = stakeholders.map((stakeholder) => `<tr>
      <th scope="row"><span class="consensus-name">${esc(stakeholder.initials)}</span>${esc(stakeholder.name)}</th>
      ${criteria.map((criterion) => {
        const rank = stakeholder.ranks?.[criterion];
        const weight = stakeholder.weights?.[criterion];
        const tone = rank === 1 ? 'is-top' : rank === criteria.length ? 'is-low' : '';
        return `<td class="consensus-cell ${tone}"><b>#${rank ?? '–'}</b><span>${weight === undefined ? '–' : weight.toFixed(3)}</span></td>`;
      }).join('')}
    </tr>`).join('');
    const compromise = (consensus.compromise_ranking || []).map((criterion, index) => `<li>
      <span class="compromise-rank">${index + 1}</span>
      <span>${esc(criterion)}</span>
      <b>${fmtNum((consensus.group_weights || {})[criterion], 3)}</b>
    </li>`).join('');
    const divergence = (consensus.divergence || []).filter((item) => item.contested).slice(0, 4)
      .map((item) => `<li><strong>${esc(item.criterion)}</strong> spans ranks ${item.min_rank}–${item.max_rank}:
        ${Object.entries(item.ranks || {}).map(([name, rank]) => `${esc(name.split(' ')[0])} #${rank}`).join(' · ')}</li>`).join('');
    return advCard('Multi-stakeholder ROD consensus', 'Rank-order centroid weights across four appraisal personas and the group compromise.', `
      <div class="table-wrap" tabindex="0" role="region" aria-label="Stakeholder criteria ranks and ROD weights">
        <table class="data-table consensus-table"><caption>Cell shows the stakeholder rank (#) and the ROD weight.</caption>
          <thead>${head}</thead><tbody>${body}</tbody>
        </table>
      </div>
      <div class="adv-split">
        <div>
          <div class="section-head"><h3 class="section-title">Group compromise ranking</h3></div>
          <ol class="compromise-list">${compromise}</ol>
        </div>
        <div>
          <div class="section-head"><h3 class="section-title">Where rankings diverge</h3></div>
          <ul class="divergence-list">${divergence || '<li class="muted">No contested criterion.</li>'}</ul>
        </div>
      </div>
      <p class="adv-note">ROD weights sum to ${fmtNum(consensus.weights_sum, 6)}; ${(consensus.pairwise_kendall || []).length} pairwise Kendall-τ comparisons recorded.</p>`);
  }

  function inspectorCard(data) {
    const zones = Array.isArray(state.result?.map?.zones) ? state.result.map.zones : [];
    const pair = data.default_pair || {};
    const origin = state.derive.origin || pair.origin || zones[0]?.id || '';
    const destination = state.derive.destination || pair.destination || zones[1]?.id || '';
    const purpose = state.derive.purpose || 'commute';
    const trace = state.derive.trace || data.trace;
    const reconciliation = data.reconciliation || {};
    const zoneOption = (zone, selected) => `<option value="${escAttr(zone.id)}"${zone.id === selected ? ' selected' : ''}>${esc(zone.name)} (${esc(zone.id)})</option>`;
    const originSelect = `<label class="derive-field"><span>Origin</span><select data-derive-field="origin">${zones.map((zone) => zoneOption(zone, origin)).join('')}</select></label>`;
    const destinationSelect = `<label class="derive-field"><span>Destination</span><select data-derive-field="destination">${zones.map((zone) => zoneOption(zone, destination)).join('')}</select></label>`;
    const purposeSelect = `<label class="derive-field"><span>Purpose</span><select data-derive-field="purpose">
      ${['commute', 'business', 'leisure'].map((item) => `<option value="${item}"${item === purpose ? ' selected' : ''}>${titleCase(item)}</option>`).join('')}
    </select></label>`;
    const badge = reconciliation.reconciles
      ? `<span class="audit-badge is-ok">Trace reconciles · ${fmtMoney(reconciliation.trace_total_m, 3)} vs CBA ${fmtMoney(reconciliation.cba_user_benefits_m, 3)}</span>`
      : `<span class="audit-badge is-bad">Trace mismatch · ${fmtMoney(reconciliation.difference_m, 3)}</span>`;
    const steps = (trace?.steps || []).map((step) => `<li class="trace-step">
      <div class="trace-head"><span class="trace-n">${step.n}</span><h3>${esc(step.title)}</h3><span class="trace-unit">${esc(step.units || '')}</span></div>
      <code class="trace-formula">${esc(step.formula)}</code>
      <p class="trace-result">${esc(step.result)}</p>
      ${step.inputs && Object.keys(step.inputs).length ? `<details class="trace-inputs"><summary>Inputs</summary><pre>${esc(JSON.stringify(step.inputs, null, 2))}</pre></details>` : ''}
    </li>`).join('');
    const summary = trace?.summary || {};
    return advCard('Glass-box O-D derivation', 'Every algebraic step for one origin-destination pair, reconciled against the CBA.', `
      <div class="derive-controls">${originSelect}${destinationSelect}${purposeSelect}
        ${state.derive.loading ? '<span class="derive-status">Calculating…</span>' : ''}
        ${state.derive.error ? `<span class="derive-status is-error">${esc(state.derive.error)}</span>` : ''}
      </div>
      <div class="adv-chips">
        ${metricChip('RoH', fmtGbp(summary.roh_gbp_per_day, 2))}
        ${metricChip('MNL CV / trip', fmtGbp(summary.mnl_cv_gbp_per_trip, 4))}
        ${metricChip('NL CV / trip', fmtGbp(summary.nested_cv_gbp_per_trip, 4))}
        ${metricChip('O-D PV', fmtMoney(summary.pv_m, 4))}
        ${badge}
      </div>
      <ol class="trace-list">${steps || '<li class="muted">No trace steps returned.</li>'}</ol>`);
  }

  let deriveSeq = 0;
  async function loadDerivation() {
    if (!state.slug || !state.result) return;
    const seq = ++deriveSeq;
    const origin = state.derive.origin;
    const destination = state.derive.destination;
    if (!origin || !destination || origin === destination) {
      state.derive.error = 'Choose two different zones.';
      renderAdvanced();
      return;
    }
    state.derive.loading = true;
    state.derive.error = null;
    renderAdvanced();
    try {
      const data = await getJSON(`/api/derive?scenario=${encodeURIComponent(state.slug)}&origin=${encodeURIComponent(origin)}&destination=${encodeURIComponent(destination)}&purpose=${encodeURIComponent(state.derive.purpose || 'commute')}`);
      if (seq !== deriveSeq) return;  // a newer derivation took over
      state.derive.trace = data;
    } catch (error) {
      if (seq !== deriveSeq) return;
      state.derive.error = error?.message || 'Could not load the derivation.';
    } finally {
      if (seq === deriveSeq) {
        state.derive.loading = false;
        renderAdvanced();
      }
    }
  }

  /* ---------------------------------------------------------------------- *
   * Research tab: module catalogue + per-scenario research tools
   * ---------------------------------------------------------------------- */
  const RESEARCH_TOOLS = [
    ['sifting', 'EAST sift'],
    ['switching', 'Switching values'],
    ['abm', 'Tour ABM'],
    ['bid-rent', 'Bid-rent market'],
    ['flyvbjerg', 'Flyvbjerg audit'],
  ];

  function renderResearch() {
    const element = $('#research-main');
    if (!element || gatePanel(element, 'research')) return;
    if (!state.researchMeta && !state.researchMetaLoading && !state.researchMetaError) loadResearchMeta();
    element.innerHTML = `<div class="stack">
      <div class="adv-heading">
        <p class="eyebrow">CIVE70120 · Research lab</p>
        <h2>Research lab</h2>
        <p class="muted">Standalone research modules computed against the selected scenario: EAST sifting, TAG A2.2 switching values, tour ABM, a bid-rent land market and the Flyvbjerg governance audit.</p>
      </div>
      ${researchMetaCard()}
      ${researchToolsCard()}
    </div>`;
  }

  function researchMetaCard() {
    const meta = state.researchMeta;
    const head = `<div class="card-head"><div><p class="eyebrow">Module catalogue</p><h2>Research API metadata</h2></div></div>`;
    if (state.researchMetaError) {
      return `<section class="card">${head}<p class="form-error">${esc(state.researchMetaError)}</p></section>`;
    }
    if (!meta) {
      return `<section class="card">${head}<p class="muted">Loading the research module catalogue…</p></section>`;
    }
    const dimensions = Array.isArray(meta.dimensions) ? meta.dimensions : [];
    const rows = dimensions.map((dimension) => [
      titleCase(dimension.key),
      fmtNum(dimension.four_stage_baseline, 1),
      (dimension.indicators || []).length,
      (dimension.indicators || []).map((indicator) => indicator.label).join(', '),
    ]);
    const failureModes = Object.values(meta.failure_modes || {})
      .reduce((total, modes) => total + (Array.isArray(modes) ? modes.length : 0), 0);
    return `<section class="card">${head}
      <div class="adv-chips">
        ${metricChip('Pollutants', (meta.pollutants || []).join(' · ') || '–')}
        ${metricChip('Five cases', (meta.five_cases || []).map(titleCase).join(' · ') || '–')}
        ${metricChip('Stages', (meta.stages || []).map(titleCase).join(' · ') || '–')}
        ${metricChip('Governance items', fmtNum((meta.governance_items || []).length, 0))}
        ${metricChip('Forecast failure modes', fmtNum(failureModes, 0))}
      </div>
      ${arrayTable('Six-dimensional ABM capability model with its four-stage baseline.', ['Dimension', 'Four-stage baseline', 'Indicators', 'Indicator keys'], rows)}
    </section>`;
  }

  function researchToolsCard() {
    const outputs = state.research || {};
    const ready = Boolean(state.slug && state.result);
    const buttons = RESEARCH_TOOLS.map(([tool, label]) => `<button class="btn btn-secondary btn-small" type="button" data-research="${tool}"${!ready || outputs[tool]?.loading ? ' disabled' : ''}>${esc(label)}</button>`).join('');
    const panels = RESEARCH_TOOLS.map(([tool, label]) => {
      const entry = outputs[tool];
      if (!entry) return '';
      const body = entry.loading
        ? '<p class="muted">Running…</p>'
        : entry.error ? `<p class="form-error">${esc(entry.error)}</p>`
          : `<pre class="studio-json research-json" tabindex="0">${esc(JSON.stringify(entry.data, null, 2))}</pre>`;
      return `<details class="research-panel"${entry.loading || entry.error ? ' open' : ''}><summary>${esc(label)}</summary>${body}</details>`;
    }).join('');
    return `<section class="card">
      <div class="card-head"><div><p class="eyebrow">Per-scenario modules</p><h2>Run a module</h2></div></div>
      <div class="research-actions">${buttons}</div>
      <div class="research-output" aria-live="polite">${panels || '<p class="muted">Pick a module to run it against this scenario.</p>'}</div>
    </section>`;
  }

  async function loadResearchMeta() {
    state.researchMetaLoading = true;
    try {
      state.researchMeta = await getJSON('/api/research/meta');
      state.researchMetaError = null;
    } catch (error) {
      state.researchMetaError = error?.message || 'Could not load the research module catalogue.';
    } finally {
      state.researchMetaLoading = false;
      if (state.tab === 'research') renderResearch();
    }
  }

  async function runResearch(tool) {
    if (!state.slug) return;
    const slug = state.slug;
    state.research = state.research || {};
    state.research[tool] = { loading: true, error: null, data: null };
    renderResearch();
    try {
      const data = await getJSON(`/api/research/${tool}?scenario=${encodeURIComponent(slug)}`);
      if (slug !== state.slug) return;  // the scenario changed while it ran
      state.research[tool] = { loading: false, error: null, data };
    } catch (error) {
      if (slug !== state.slug) return;
      state.research[tool] = { loading: false, error: error?.message || 'Could not run the module.', data: null };
    }
    renderResearch();
  }

  /* ---------------------------------------------------------------------- *
   * Report
   * ---------------------------------------------------------------------- */
  function inlineMarkdown(text) {
    let value = esc(text);
    value = value.replace(/`([^`]+)`/g, '<code>$1</code>');
    value = value.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    value = value.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
    value = value.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (match, label, url) => {
      const safe = /^(https?:|mailto:|#|\/|\.\/)/i.test(url) ? url : '#';
      return `<a href="${safe}" rel="noopener noreferrer">${label}</a>`;
    });
    return value;
  }

  function renderMarkdown(markdown) {
    const lines = String(markdown ?? '').replace(/\r\n/g, '\n').split('\n');
    const out = [];
    let paragraph = [];
    let index = 0;
    const flushParagraph = () => {
      if (paragraph.length) {
        out.push(`<p>${inlineMarkdown(paragraph.join(' '))}</p>`);
        paragraph = [];
      }
    };

    while (index < lines.length) {
      const line = lines[index];
      if (!line.trim()) {
        flushParagraph();
        index += 1;
        continue;
      }

      if (/^```/.test(line)) {
        flushParagraph();
        const code = [];
        index += 1;
        while (index < lines.length && !/^```/.test(lines[index])) {
          code.push(lines[index]);
          index += 1;
        }
        index += 1;
        out.push(`<pre><code>${esc(code.join('\n'))}</code></pre>`);
        continue;
      }

      const heading = line.match(/^(#{1,6})\s+(.*)$/);
      if (heading) {
        flushParagraph();
        const level = heading[1].length;
        out.push(`<h${level}>${inlineMarkdown(heading[2])}</h${level}>`);
        index += 1;
        continue;
      }

      if (/^\s*\|/.test(line) && index + 1 < lines.length && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[index + 1])) {
        flushParagraph();
        const splitRow = (row) => row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((cell) => cell.trim());
        const headerCells = splitRow(line);
        const aligns = splitRow(lines[index + 1]).map((cell) => {
          if (/^:-+:$/.test(cell)) return 'center';
          if (/^-+:$/.test(cell)) return 'right';
          return 'left';
        });
        index += 2;
        const bodyRows = [];
        while (index < lines.length && /^\s*\|/.test(lines[index])) {
          bodyRows.push(splitRow(lines[index]));
          index += 1;
        }
        const headMarkup = headerCells.map((cell, cellIndex) => `<th scope="col"${aligns[cellIndex] && aligns[cellIndex] !== 'left' ? ` style="text-align:${aligns[cellIndex]}"` : ''}>${inlineMarkdown(cell)}</th>`).join('');
        const bodyMarkup = bodyRows.map((row) => `<tr>${headerCells.map((_, cellIndex) => `<td${aligns[cellIndex] && aligns[cellIndex] !== 'left' ? ` style="text-align:${aligns[cellIndex]}"` : ''}>${inlineMarkdown(row[cellIndex] ?? '')}</td>`).join('')}</tr>`).join('');
        out.push(`<table><thead><tr>${headMarkup}</tr></thead><tbody>${bodyMarkup}</tbody></table>`);
        continue;
      }

      if (/^\s*(?:[-*+]|\d+\.)\s+/.test(line)) {
        flushParagraph();
        const ordered = /^\s*\d+\./.test(line);
        const items = [];
        while (index < lines.length) {
          const match = lines[index].match(/^\s*(?:[-*+]|\d+\.)\s+(.*)$/);
          if (!match) break;
          items.push(match[1]);
          index += 1;
        }
        out.push(`<${ordered ? 'ol' : 'ul'}>${items.map((item) => `<li>${inlineMarkdown(item)}</li>`).join('')}</${ordered ? 'ol' : 'ul'}>`);
        continue;
      }

      if (/^>\s?/.test(line)) {
        flushParagraph();
        const quote = [];
        while (index < lines.length && /^>\s?/.test(lines[index])) {
          quote.push(lines[index].replace(/^>\s?/, ''));
          index += 1;
        }
        out.push(`<blockquote>${quote.map((item) => `<p>${inlineMarkdown(item)}</p>`).join('')}</blockquote>`);
        continue;
      }

      if (/^(?:---|\*\*\*|___)\s*$/.test(line)) {
        flushParagraph();
        out.push('<hr>');
        index += 1;
        continue;
      }

      paragraph.push(line.trim());
      index += 1;
    }
    flushParagraph();
    return out.join('\n');
  }

  function renderReport() {
    const element = $('#panel-report');
    if (!element || gatePanel(element, 'report')) return;
    const markdown = state.result.report_markdown;
    const exportHref = state.slug ? `/api/export/${encodeURIComponent(state.slug)}` : '#';
    element.innerHTML = `<section class="card" aria-labelledby="report-title">
      <div class="card-head">
        <div>
          <p class="eyebrow">Documentation</p>
          <h2 id="report-title">Appraisal report</h2>
          <p class="card-sub">Generated from the current scenario and assumptions.</p>
        </div>
        <a class="btn btn-primary" href="${exportHref}" download>Export appraisal pack</a>
      </div>
      ${markdown && String(markdown).trim()
        ? `<div class="report">${renderMarkdown(markdown)}</div>`
        : stateBlock('empty', 'No report yet', 'The server did not return report text for this scenario.')}
    </section>`;
  }

  /* ---------------------------------------------------------------------- *
   * Scenario Studio and authoring
   * ---------------------------------------------------------------------- */
  const PRESETS = [
    { key: 'blank', label: 'Blank', hint: 'Minimal two-zone scaffold' },
    { key: 'rail', label: 'New rail / Overground corridor', hint: 'Adds a rail service across the current stops' },
    { key: 'express', label: 'Express bus / stop-skip', hint: 'Adds a limited-stop bus service' },
    { key: 'congestion', label: 'Road user / congestion charge', hint: 'Applies a car surcharge to every zone' },
    { key: 'fare', label: 'Fare reform', hint: 'Cuts scheme fares and the fare cap' },
    { key: 'growth', label: 'Opportunity Area growth', hint: 'Raises land-use growth assumptions' },
  ];

  function defaultStudio() {
    return {
      open: false,
      mode: 'new',
      baseSlug: null,
      working: null,
      preset: null,
      busy: false,
      message: null,
      error: null,
      rawOpen: false,
      jsonTimer: null,
      jsonStatus: null,
      compare: [],
      portfolio: null,
      portfolioBusy: false,
      portfolioError: null,
      budget: 500,
      runs: [],
      runsBusy: false,
      runsStatus: null,
      place: { query: '', results: [], selectedIndex: null, busy: false, error: null },
      authoring: {
        mode: 'pan',
        selectedStation: null,
        suggestion: null,
        link: { mode: 'rail', speed_kmh: 45, headway_min: 10, fare: 2.8, interchange_penalty_min: 8, stops: [] },
        shock: { kind: 'car_surcharge_gbp', value: 5 },
      },
    };
  }

  function deepCopy(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function ensurePath(object, path) {
    let node = object;
    path.split('.').forEach((part) => {
      if (!node[part] || typeof node[part] !== 'object') node[part] = {};
      node = node[part];
    });
    return node;
  }

  function slugify(value) {
    return String(value || '').toLowerCase().trim()
      .replace(/['’]/g, '')
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 64) || 'scenario';
  }

  function uniqueSlug(base) {
    const taken = new Set(state.scenarios.map((item) => item.slug));
    const slug = slugify(base);
    if (!taken.has(slug)) return slug;
    let index = 2;
    while (taken.has(`${slug}-${index}`)) index += 1;
    return `${slug}-${index}`;
  }

  function uniqueId(prefix, existing) {
    const taken = new Set(existing);
    let index = 1;
    while (taken.has(`${prefix}-${index}`)) index += 1;
    return `${prefix}-${index}`;
  }

  function kmBetween(lonA, latA, lonB, latB) {
    const dLat = (latA - latB) * 111.32;
    const dLon = (lonA - lonB) * 111.32 * Math.cos((((latA + latB) / 2) * Math.PI) / 180);
    return Math.hypot(dLat, dLon);
  }

  function nearestZone(zones, lon, lat) {
    let best = null;
    (zones || []).forEach((zone) => {
      const distance = kmBetween(lon, lat, toNum(zone.lon) ?? 0, toNum(zone.lat) ?? 0);
      if (!best || distance < best.distance_km) best = { ...zone, distance_km: distance };
    });
    return best;
  }

  function blankScenario() {
    const stamp = Date.now().toString(36);
    return {
      schema: 'imperialtag.scenario/1',
      name: 'Blank scenario',
      slug: `blank-${stamp}`,
      description: 'A minimal ImperialTAG scenario. Add stations, corridors and zonal shocks in the Studio.',
      study_area: { centre: [-0.1276, 51.5072], bbox: [-0.55, 51.28, 0.25, 51.72] },
      zones: [
        { id: 'z1', name: 'Origin', lon: -0.18, lat: 51.50, population: 60000, employment: 25000, car_ownership: 0.4, imd_decile: 4, borough: 'Camden' },
        { id: 'z2', name: 'Destination', lon: -0.10, lat: 51.52, population: 50000, employment: 60000, car_ownership: 0.3, imd_decile: 5, borough: 'Islington' },
      ],
      stations: [
        { id: 'stop-1', name: 'Origin stop', lon: -0.18, lat: 51.50, zone: 'z1' },
        { id: 'stop-2', name: 'Destination stop', lon: -0.10, lat: 51.52, zone: 'z2' },
      ],
      services: [
        { id: 'existing-bus', name: 'Existing bus', mode: 'bus', stops: ['stop-1', 'stop-2'], headway_min: 10, speed_kmh: 18, fare: 1.75, capacity: 90, in_base: true, in_scheme: true },
        { id: 'new-express', name: 'New express', mode: 'bus', stops: ['stop-1', 'stop-2'], headway_min: 12, speed_kmh: 30, fare: 1.75, capacity: 90, in_base: false, in_scheme: true, policy_target: true },
      ],
      assumptions: {
        appraisal: { capex_m: 50, opex_m_per_year: 2, construction_years: 2, optimism_bias_pct: 30 },
      },
    };
  }

  function authoringActive() {
    return Boolean(state.view === 'studio' && state.studio.open && state.studio.working);
  }

  function workingMapData() {
    const working = state.studio.working || {};
    const zones = Array.isArray(working.zones) ? working.zones : [];
    const stations = Array.isArray(working.stations) ? working.stations : [];
    const services = Array.isArray(working.services) ? working.services : [];
    const modes = new Map();
    services.forEach((service) => {
      (service.stops || []).forEach((id) => {
        if (!modes.has(id)) modes.set(id, new Set());
        modes.get(id).add(service.mode);
      });
    });
    return {
      zones: zones.map((zone) => ({ ...zone, delta_access_pct: 0, benefit_m: 0 })),
      stations: stations.map((station) => ({
        ...station,
        modes: Array.from(modes.get(station.id) || []),
        base: true,
        scheme: true,
        bypassed: Boolean(station.bypassed),
      })),
      corridors: services.map((service) => ({
        id: service.id, service: service.name, mode: service.mode, path: service.stops || [],
        in_base: service.in_base !== false, in_scheme: service.in_scheme !== false,
        policy_target: Boolean(service.policy_target),
      })),
    };
  }

  function openStudio(kind) {
    const studio = state.studio;
    const base = state.scenario ? deepCopy(state.scenario) : blankScenario();
    if (kind === 'clone' && state.slug) {
      base.name = `${base.name} (option 2)`;
      base.slug = uniqueSlug(`${state.slug}-option-2`);
    } else {
      base.name = 'New scenario';
      base.slug = uniqueSlug('new-scenario');
    }
    studio.open = true;
    studio.mode = kind === 'clone' ? 'clone' : 'new';
    studio.baseSlug = kind === 'clone' ? state.slug : null;
    studio.working = base;
    studio.preset = null;
    studio.message = null;
    studio.error = null;
    studio.busy = false;
    studio.authoring = defaultStudio().authoring;
    studio.place = defaultStudio().place;
    studio.jsonStatus = null;
    state.map.view = null;
    state.map.highlight = null;
    state.view = 'studio';
    if (location.hash !== '#studio') history.pushState(null, '', '#studio');
    renderAll();
    loadRuns();
  }

  function applyPreset(key) {
    const studio = state.studio;
    if (!studio.working) return;
    let working = studio.working;
    const assumptions = working.assumptions || (working.assumptions = {});
    if (key === 'blank') {
      working = blankScenario();
    } else if (key === 'rail' || key === 'express') {
      const stopIds = (working.stations || []).map((station) => station.id);
      let chosen = key === 'express'
        ? stopIds.filter((_, index) => index % 2 === 0 || index === stopIds.length - 1)
        : stopIds;
      chosen = [...new Set(chosen)];
      if (chosen.length >= 2) {
        working.services = working.services || [];
        working.services.push({
          id: uniqueId(`${key}-corridor`, working.services.map((service) => service.id)),
          name: key === 'rail' ? 'New rail corridor' : 'Express bus (limited stop)',
          mode: key === 'rail' ? 'rail' : 'bus',
          stops: chosen,
          headway_min: key === 'rail' ? 10 : 8,
          speed_kmh: key === 'rail' ? 45 : 28,
          fare: key === 'rail' ? 2.8 : 1.75,
          capacity: key === 'rail' ? 900 : 90,
          in_base: false, in_scheme: true, policy_target: true,
        });
      } else {
        studio.error = 'Add at least two stops before applying a corridor preset.';
      }
    } else if (key === 'congestion') {
      (working.zones || []).forEach((zone) => { zone.car_surcharge_gbp = 5; });
    } else if (key === 'fare') {
      (working.services || []).filter((service) => service.policy_target).forEach((service) => {
        service.fare = Math.round((toNum(service.fare) ?? 1.75) * 0.8 * 100) / 100;
      });
    } else if (key === 'growth') {
      ensurePath(working, 'assumptions.appraisal').land_use_growth = { population_pct: 12, employment_pct: 15 };
    }
    studio.working = working;
    studio.preset = key;
    if (!studio.error) {
      studio.message = `Preset applied: ${PRESETS.find((preset) => preset.key === key)?.label || key}.`;
    }
    renderAll();
  }

  function fieldRow(label, field, value, options = {}) {
    const id = `studio-${field.replace(/[^a-z0-9]/gi, '-')}`;
    const type = options.type || 'text';
    const step = options.step ? ` step="${options.step}"` : '';
    const min = options.min !== undefined ? ` min="${options.min}"` : '';
    const placeholder = options.placeholder ? ` placeholder="${escAttr(options.placeholder)}"` : '';
    return `<label class="field" for="${id}">
      <span class="field-label">${esc(label)}</span>
      <input id="${id}" type="${type}" value="${escAttr(value ?? '')}" data-studio-field="${escAttr(field)}"${step}${min}${placeholder}>
    </label>`;
  }

  /* UK place search jump (calls /api/suggest?q=…; shape-tolerant of the response). */
  function normalisePlaceResults(data) {
    const raw = Array.isArray(data) ? data
      : Array.isArray(data?.results) ? data.results
        : Array.isArray(data?.places) ? data.places
          : Array.isArray(data?.items) ? data.items
            : Array.isArray(data?.suggestions) ? data.suggestions
              : Array.isArray(data?.matches) ? data.matches
                : data && typeof data === 'object' && toNum(data.lon ?? data.lng) !== null ? [data] : [];
    const fallbackLad = typeof data?.lad === 'object' ? data.lad?.name : data?.lad;
    return raw.map((item) => {
      if (!item || typeof item !== 'object') return null;
      const centre = Array.isArray(item.centre) ? item.centre
        : Array.isArray(item.coordinates) ? item.coordinates : null;
      const lon = toNum(item.lon ?? item.lng ?? item.longitude ?? centre?.[0] ?? item.centre?.lon);
      const lat = toNum(item.lat ?? item.latitude ?? centre?.[1] ?? item.centre?.lat);
      if (lon === null || lat === null) return null;
      return {
        name: String(item.name || item.label || item.title || 'Unnamed place'),
        lad: String(item.lad?.name || item.local_authority || item.local_authority_district || item.borough || item.district || fallbackLad || ''),
        lon,
        lat,
      };
    }).filter(Boolean);
  }

  let placeSeq = 0;
  async function searchPlaces() {
    const input = $('#studio-place-q');
    const place = state.studio.place;
    const query = String(input ? input.value : place.query || '').trim();
    place.query = query;
    if (!query) {
      place.results = [];
      place.error = null;
      renderStudio();
      return;
    }
    const seq = ++placeSeq;
    place.busy = true;
    place.error = null;
    place.selectedIndex = null;
    renderStudio();
    try {
      const data = await getJSON(`/api/suggest?q=${encodeURIComponent(query)}`);
      if (seq !== placeSeq) return;  // a newer search took over
      place.results = normalisePlaceResults(data);
      if (!place.results.length) place.error = 'No matching UK places were returned.';
    } catch (error) {
      if (seq !== placeSeq) return;
      place.results = [];
      place.error = error?.message || 'The place search failed.';
    } finally {
      if (seq === placeSeq) {
        place.busy = false;
        renderStudio();
      }
    }
  }

  function centreMapOn(lat, lon, zoom = 15) {
    if (mapInstance && L) {
      mapInstance.setView(L.latLng(lat, lon), Math.max(mapInstance.getZoom(), zoom));
    }
    state.map.view = { lat, lng: lon, zoom };
  }

  function selectPlace(index) {
    const place = state.studio.place.results[index];
    if (!place) return;
    state.studio.place.selectedIndex = index;
    centreMapOn(place.lat, place.lon, 15);
    renderStudio();
  }

  function addPlaceStop(index) {
    const place = state.studio.place.results[index];
    if (!place) return;
    centreMapOn(place.lat, place.lon, 16);
    placeStation(place.lon, place.lat);
  }

  function placeSearchMarkup() {
    const place = state.studio.place;
    const results = Array.isArray(place.results) ? place.results : [];
    const list = results.length
      ? `<ul class="place-results" aria-label="UK place search results">${results.map((item, index) => `<li class="place-result${place.selectedIndex === index ? ' is-selected' : ''}">
          <button type="button" class="place-result-main" data-studio-action="select-place" data-place-index="${index}">
            <strong>${esc(item.name)}</strong>
            <span>${esc(item.lad || 'Local authority unknown')}</span>
          </button>
          <button type="button" class="btn btn-secondary btn-small" data-studio-action="add-place-stop" data-place-index="${index}">Add stop here</button>
        </li>`).join('')}</ul>`
      : place.query && !place.busy
        ? `<p class="studio-note">${esc(place.error || 'Search for a UK place to jump the map there.')}</p>`
        : '';
    return `<div class="place-search">
      <label class="field" for="studio-place-q">
        <span class="field-label">UK place search</span>
        <span class="place-search-row">
          <input id="studio-place-q" type="search" value="${escAttr(place.query || '')}" placeholder="e.g. Camden, Salford, Bristol" data-place-search autocomplete="off">
          <button type="button" class="btn btn-secondary btn-small" data-studio-action="place-search"${place.busy ? ' disabled' : ''}>${place.busy ? 'Searching…' : 'Search'}</button>
        </span>
      </label>
      ${list}
    </div>`;
  }

  function serviceRow(service, working, scope) {
    const klass = serviceClass(service);
    const stops = (service.stops || []).map((id) => working.stations?.find((station) => String(station.id) === String(id))?.name || id);
    const servesSelected = state.map.selected !== null && (service.stops || []).some((id) => String(id) === String(state.map.selected));
    const highlighted = state.map.highlight !== null && String(state.map.highlight) === String(service.id);
    return `<tr class="service-row${highlighted ? ' is-highlight' : ''}${servesSelected ? ' is-station-highlight' : ''}" data-service-row="${escAttr(service.id)}" data-service-stops="${escAttr((service.stops || []).join(' '))}" tabindex="0">
      <th scope="row">${esc(service.name || service.id)}</th>
      <td>${esc(titleCase(service.mode || '–'))}</td>
      <td class="service-stops">${esc(stops.join(' → ') || '–')}</td>
      <td><select id="service-class-${escAttr(scope)}-${escAttr(service.id)}" class="cell-select service-class" data-service-id="${escAttr(service.id)}" data-service-class aria-label="${escAttr(`${service.name || service.id}: network classification`)}">
        ${SERVICE_CLASSES.map(([key, label]) => `<option value="${key}"${klass === key ? ' selected' : ''}>${label}</option>`).join('')}
      </select></td>
    </tr>`;
  }

  function networkTableMarkup(id, title, note, services, working, scope) {
    return `<div class="network-table">
      <h4 class="studio-subtitle" id="${id}">${esc(title)}</h4>
      <p class="studio-note">${esc(note)}</p>
      ${services.length ? `<div class="table-wrap" tabindex="0" role="region" aria-label="${escAttr(title)}">
        <table class="data-table service-table">
          <caption>${esc(title)}. Click a row to highlight its corridor on the map.</caption>
          <thead><tr><th scope="col">Service</th><th scope="col">Mode</th><th scope="col">Stops</th><th scope="col">Classification</th></tr></thead>
          <tbody>${services.map((service) => serviceRow(service, working, scope)).join('')}</tbody>
        </table>
      </div>` : stateBlock('empty', `No ${title.toLowerCase()}`, 'Use a preset, the map authoring tools or the JSON drawer to add services.')}
    </div>`;
  }

  function classifyService(serviceId, value) {
    const working = state.studio.working;
    const service = (working?.services || []).find((item) => String(item.id) === String(serviceId));
    if (!service) return;
    if (value === 'existing') {
      service.in_base = true;
      service.in_scheme = true;
      service.policy_target = false;
    } else if (value === 'proposed') {
      service.in_base = false;
      service.in_scheme = true;
      service.policy_target = false;
    } else if (value === 'upgraded') {
      service.in_base = true;
      service.in_scheme = true;
      service.policy_target = true;
    } else if (value === 'bypassed') {
      service.in_scheme = false;
    }
    syncBypassedFlags();
    state.studio.message = `${service.name || service.id}: ${SERVICE_CLASS_LABELS[value] || value}.`;
    renderAll();
  }

  // A stop is bypassed when some service calls there but none runs it in the scheme.
  function syncBypassedFlags() {
    const working = state.studio.working;
    if (!working) return;
    const services = Array.isArray(working.services) ? working.services : [];
    const stations = Array.isArray(working.stations) ? working.stations : [];
    const served = new Set();
    const calledAt = new Set();
    services.forEach((service) => {
      (service.stops || []).forEach((id) => {
        calledAt.add(String(id));
        if (service.in_scheme !== false) served.add(String(id));
      });
    });
    stations.forEach((station) => {
      if (!calledAt.has(String(station.id))) return;
      station.bypassed = !served.has(String(station.id));
    });
  }

  function toggleServiceHighlight(serviceId) {
    state.map.highlight = state.map.highlight !== null && String(state.map.highlight) === String(serviceId) ? null : serviceId;
    $$('[data-service-row]').forEach((row) => {
      row.classList.toggle('is-highlight', row.getAttribute('data-service-row') === String(state.map.highlight));
    });
    applyCorridorHighlight();
  }

  function updateServiceStationHighlight() {
    $$('[data-service-row]').forEach((row) => {
      const stops = (row.getAttribute('data-service-stops') || '').split(' ');
      const serves = state.map.selected !== null && stops.includes(String(state.map.selected));
      row.classList.toggle('is-station-highlight', serves);
    });
  }

  function healthyStreetsFormMarkup(working) {
    const hs = working.healthy_streets || {};
    const indicators = hs.indicators || {};
    const existing = Array.isArray(indicators.existing) ? indicators.existing : [];
    const proposed = Array.isArray(indicators.proposed) ? indicators.proposed : [];
    const metricMode = Boolean(hs.metrics);
    const rows = HS_INDICATORS.map((indicator, index) => `<tr>
      <th scope="row">${esc(indicator.name)}</th>
      <td class="num">${fmtNum(indicator.max, 0)}</td>
      <td class="num"><input class="cell-input" type="number" min="0" max="${indicator.max}" step="any" value="${escAttr(existing[index] ?? 0)}" data-hs-index="${index}" data-hs-layout="existing" aria-label="${escAttr(`${indicator.name}: existing raw score, 0 to ${indicator.max}`)}"></td>
      <td class="num"><input class="cell-input" type="number" min="0" max="${indicator.max}" step="any" value="${escAttr(proposed[index] ?? 0)}" data-hs-index="${index}" data-hs-layout="proposed" aria-label="${escAttr(`${indicator.name}: proposed raw score, 0 to ${indicator.max}`)}"></td>
    </tr>`).join('');
    return `<fieldset class="hs-fieldset">
      <legend class="studio-subtitle">Healthy Streets &amp; junction audit</legend>
      <p class="studio-note">Optional. Raw Indicator scores feed the walk/interchange coupling and the SDI. All-zero scores still count as a 0% audit - delete the block in the raw JSON drawer to remove it.</p>
      ${metricMode ? '<p class="studio-note">This scenario is scored at metric level; edit its metrics in the raw JSON drawer. Indicator edits here are ignored while a metrics block is present.</p>' : ''}
      <div class="hs-preset-row">
        <label class="field" for="studio-hs-preset"><span class="field-label">Junction preset</span>
          <select id="studio-hs-preset" data-hs-preset${metricMode ? ' disabled' : ''}>
            <option value="none">No preset</option>
            <option value="do-nothing">Do nothing (proposed = existing)</option>
            <option value="junction-upgrade">Junction upgrade (existing + 1)</option>
            <option value="exemplar">Exemplar (proposed = maximum)</option>
          </select>
        </label>
      </div>
      <div class="table-wrap" tabindex="0" role="region" aria-label="Healthy Streets Indicator inputs">
        <table class="data-table studio-zones hs-table">
          <caption>Raw Indicator scores for the existing and proposed layouts, each between 0 and its maximum.</caption>
          <thead><tr><th scope="col">Indicator</th><th scope="col" class="num">Max</th><th scope="col" class="num">Existing</th><th scope="col" class="num">Proposed</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </fieldset>`;
  }

  function studioFormMarkup(working) {
    const appraisal = ensurePath(working, 'assumptions.appraisal');
    const discount = ensurePath(working, 'assumptions.discount');
    const growth = ensurePath(appraisal, 'land_use_growth');
    const policy = (working.services || []).filter((service) => service.policy_target);
    const headway = policy.length ? policy[0].headway_min : '';
    const fare = policy.length ? policy[0].fare : '';
    const services = Array.isArray(working.services) ? working.services : [];
    const existingServices = services.filter((service) => service.in_base === true);
    const proposedServices = services.filter((service) => service.in_base !== true || service.policy_target === true);
    const zoneRows = (working.zones || []).map((zone) => `<tr>
      <th scope="row">${esc(zone.name || zone.id)}</th>
      <td class="num">${esc(zone.borough || '–')}</td>
      ${['o_growth_pct', 'd_growth_pct', 'car_surcharge_gbp'].map((field) => `<td class="num"><input class="cell-input" type="number" step="1" value="${escAttr(zone[field] ?? 0)}" data-zone-id="${escAttr(zone.id)}" data-zone-field="${field}" aria-label="${escAttr(`${zone.name || zone.id}: ${field}`)}"></td>`).join('')}
    </tr>`).join('');
    return `<div class="stack">
      <section class="card" aria-labelledby="studio-context-title">
        <div class="card-head"><div><p class="eyebrow">Step 1</p><h3 id="studio-context-title">Strategic context</h3><p class="card-sub">Name the scheme, locate it in the UK and choose a policy archetype.</p></div></div>
        <div class="studio-grid">
          ${fieldRow('Scheme name', 'name', working.name)}
          ${fieldRow('Slug', 'slug', working.slug, { placeholder: 'lowercase-hyphenated' })}
          <div class="field field--wide">
            <label class="field" for="studio-description"><span class="field-label">Description</span>
              <textarea id="studio-description" rows="3" data-studio-field="description">${esc(working.description || '')}</textarea>
            </label>
          </div>
        </div>
        ${placeSearchMarkup()}
        <div class="studio-subhead"><h4 class="studio-subtitle">Policy archetypes</h4><p class="studio-note">Apply a starting pattern; everything stays editable below.</p></div>
        <div class="preset-grid" role="group" aria-label="Archetype presets">
          ${PRESETS.map((preset) => `<button type="button" class="preset-btn${state.studio.preset === preset.key ? ' is-active' : ''}" data-preset="${preset.key}" title="${escAttr(preset.hint)}">${esc(preset.label)}</button>`).join('')}
        </div>
      </section>

      <section class="card" aria-labelledby="studio-network-title">
        <div class="card-head"><div><p class="eyebrow">Step 2</p><h3 id="studio-network-title">Network</h3><p class="card-sub">Classify each service as existing, proposed, upgraded or bypassed.</p></div></div>
        ${networkTableMarkup('studio-existing-services', 'Existing baseline services', 'Services that run in the base network.', existingServices, working, 'existing')}
        ${networkTableMarkup('studio-proposed-services', 'Proposed services', 'New services and policy-target upgrades.', proposedServices, working, 'proposed')}
        <p class="studio-note">Click a row to highlight its corridor on the map; click a station on the map to highlight the services that call there.</p>
      </section>

      <section class="card" aria-labelledby="studio-inputs-title">
        <div class="card-head"><div><p class="eyebrow">Step 3</p><h3 id="studio-inputs-title">Appraisal inputs</h3><p class="card-sub">Costs, growth assumptions, zonal shocks and the raw document.</p></div></div>
        <h4 class="studio-subtitle">Costs and appraisal settings</h4>
        <div class="studio-grid">
          ${fieldRow('Capex (£m)', 'capex_m', appraisal.capex_m, { type: 'number', step: '1', min: 0 })}
          ${fieldRow('Opex (£m/yr)', 'opex_m_per_year', appraisal.opex_m_per_year, { type: 'number', step: '0.5', min: 0 })}
          ${fieldRow('Optimism bias (%)', 'optimism_bias_pct', appraisal.optimism_bias_pct, { type: 'number', step: '1', min: 0 })}
          ${fieldRow('Construction years', 'construction_years', appraisal.construction_years, { type: 'number', step: '1', min: 1 })}
          ${fieldRow('Appraisal horizon (years)', 'horizon_years', discount.horizon_years ?? 60, { type: 'number', step: '1', min: 1 })}
          ${fieldRow('Policy-target headway (min)', 'policy_headway', headway, { type: 'number', step: '0.5', min: 1 })}
          ${fieldRow('Policy-target fare (£)', 'policy_fare', fare, { type: 'number', step: '0.1', min: 0 })}
        </div>
        <p class="studio-note">Headway and fare apply to every service flagged as a policy target.</p>
        <h4 class="studio-subtitle">Land-use growth</h4>
        <div class="studio-grid">
          ${fieldRow('Population growth (%)', 'population_growth_pct', growth.population_pct ?? 0, { type: 'number', step: '1' })}
          ${fieldRow('Employment growth (%)', 'employment_growth_pct', growth.employment_pct ?? 0, { type: 'number', step: '1' })}
        </div>
        <h4 class="studio-subtitle">Zonal O<sub>i</sub>/D<sub>j</sub> growth and car surcharges</h4>
        <p class="studio-note">Two-way with the map: click a zone in Zonal shock mode to write the same values.</p>
        ${zoneRows ? `<div class="table-wrap" tabindex="0" role="region" aria-label="Zonal shock table">
          <table class="data-table studio-zones">
            <caption>Origin growth (%), destination growth (%) and car cost surcharge (£) by zone.</caption>
            <thead><tr><th scope="col">Zone</th><th scope="col" class="num">Borough</th><th scope="col" class="num">O<sub>i</sub> growth %</th><th scope="col" class="num">D<sub>j</sub> growth %</th><th scope="col" class="num">Car surcharge £</th></tr></thead>
            <tbody>${zoneRows}</tbody>
          </table>
        </div>` : stateBlock('empty', 'No zones', 'This scenario has no zones yet; place a stop on the map to create one.')}
        ${healthyStreetsFormMarkup(working)}
        <h4 class="studio-subtitle">Document sync</h4>
        ${rawDrawerMarkup(working)}
        <div class="studio-actions studio-actions--primary">
          <button class="btn btn-primary" type="button" data-studio-action="save-run"${state.studio.busy ? ' disabled' : ''}>${state.studio.busy ? 'Running appraisal…' : 'Save & Run Appraisal'}</button>
          ${state.studio.mode === 'clone' ? '<button class="btn btn-secondary" type="button" data-studio-action="clone-save">Clone Option</button>' : ''}
          <span class="studio-note">Runs the full model, 1,000 Monte Carlo draws and writes 20 export files to outputs/${esc(working.slug || 'slug')}/.</span>
        </div>
        <div class="studio-compare">${comparisonMarkup()}</div>
      </section>
    </div>`;
  }

  function rawDrawerMarkup(working) {
    return `<details class="studio-json"${state.studio.rawOpen ? ' open' : ''}>
      <summary>Raw JSON drawer</summary>
      <textarea id="studio-json" class="studio-json-text" spellcheck="false" aria-label="Scenario JSON">${esc(JSON.stringify(working, null, 2))}</textarea>
      <div class="studio-actions">
        <button class="btn btn-secondary btn-small" type="button" data-studio-action="apply-json">Apply JSON</button>
        <button class="btn btn-secondary btn-small" type="button" data-studio-action="import-json">Import JSON</button>
        <button class="btn btn-secondary btn-small" type="button" data-studio-action="download-json">Download JSON</button>
        <input type="file" id="studio-import" accept=".json,application/json" hidden>
      </div>
      <p class="studio-json-status${state.studio.jsonStatus?.ok ? ' is-ok' : state.studio.jsonStatus ? ' is-error' : ''}" id="studio-json-status" role="status">${esc(state.studio.jsonStatus?.text || '')}</p>
    </details>`;
  }

  function fmtPp(value) {
    const number = toNum(value);
    return number === null ? '–' : `${number > 0 ? '+' : ''}${fmtNum(number, 2)} pp`;
  }

  function comparisonMarkup() {
    const options = state.scenarios.filter((item) => item.kpis);
    const selected = state.studio.compare.filter((slug) => options.some((item) => item.slug === slug));
    const chosen = selected.map((slug) => options.find((item) => item.slug === slug));
    const rows = [
      ['BCR', (k) => (toNum(k.bcr) === null ? '–' : fmtNum(k.bcr, 2))],
      ['NPV', (k) => fmtMoney(k.npv_m)],
      ['Monte Carlo P5', (k) => fmtNum(k.p5, 2)],
      ['Monte Carlo P50', (k) => fmtNum(k.p50, 2)],
      ['Monte Carlo P95', (k) => fmtNum(k.p95, 2)],
      ['Probability BCR > 1', (k) => (toNum(k.prob_bcr_gt_1) === null ? '–' : fmtPct(asPercent(k.prob_bcr_gt_1), 0))],
      ['VfM rating', (k) => k.vfm_rating || '–'],
      ['Mode shift: car', (k) => fmtPp(k.mode_shift_pp?.car)],
      ['Mode shift: bus', (k) => fmtPp(k.mode_shift_pp?.bus)],
      ['Mode shift: rail', (k) => fmtPp(k.mode_shift_pp?.rail)],
      ['SDI severance flags', (k) => `${fmtNum(k.severance_flags ?? 0, 0)} zones${k.severance_major ? ` · ${fmtNum(k.severance_major, 0)} major` : ''}`],
      ['HS overall (base)', (k) => fmtPct(k.healthy_streets?.existing_pct)],
      ['HS overall (proposed)', (k) => fmtPct(k.healthy_streets?.proposed_pct)],
      ['HS uplift', (k) => fmtPp(k.healthy_streets?.delta_pct)],
      ['HS red flags', (k) => (k.healthy_streets?.red_flag_status ? (HS_STATUS[k.healthy_streets.red_flag_status]?.label || humanise(k.healthy_streets.red_flag_status)) : '–')],
    ];
    return `<section class="card" aria-labelledby="compare-title">
      <div class="card-head"><div><p class="eyebrow">Sifting</p><h2 id="compare-title">Option comparison</h2><p class="card-sub">Select two or three scenarios to compare their appraisal outcomes side by side.</p></div></div>
      <div class="compare-picker" role="group" aria-label="Scenarios to compare">
        ${options.length ? options.map((item) => `<label class="compare-option"><input type="checkbox" data-compare-slug="${escAttr(item.slug)}"${selected.includes(item.slug) ? ' checked' : ''}> <span>${esc(item.name)}</span></label>`).join('') : '<p class="studio-note">Run an appraisal to populate the comparison.</p>'}
      </div>
      ${chosen.length >= 2 ? `<div class="table-wrap" tabindex="0" role="region" aria-label="Option comparison table">
        <table class="data-table compare-table">
          <caption>Option sifting comparison across ${chosen.length} scenarios.</caption>
          <thead><tr><th scope="col">Metric</th>${chosen.map((item) => `<th scope="col" class="num">${esc(item.name)}</th>`).join('')}</tr></thead>
          <tbody>${rows.map(([label, value]) => `<tr><th scope="row">${esc(label)}</th>${chosen.map((item) => `<td class="num">${esc(value(item.kpis || {}))}</td>`).join('')}</tr>`).join('')}</tbody>
        </table>
      </div>` : `<p class="studio-note">${chosen.length === 1 ? 'Select one more scenario to compare.' : 'No options selected yet.'}</p>`}
      <div class="studio-actions">
        <label class="studio-note" for="portfolio-budget">Capital budget (£m)</label>
        <input id="portfolio-budget" class="cell-input" type="number" min="0" step="10" value="${escAttr(state.studio.budget ?? 500)}">
        <button class="btn btn-secondary btn-small" type="button" data-studio-action="portfolio-analyse"${chosen.length < 2 || state.studio.portfolioBusy ? ' disabled' : ''}>${state.studio.portfolioBusy ? 'Analysing…' : 'Analyse as portfolio'}</button>
        <button class="btn btn-secondary btn-small" type="button" data-studio-action="run-save"${state.slug && !state.studio.runsBusy ? '' : ' disabled'}>${state.studio.runsBusy ? 'Saving run…' : 'Save current run'}</button>
      </div>
      ${portfolioMarkup()}
      ${runsMarkup()}
    </section>`;
  }

  function portfolioMarkup() {
    if (state.studio.portfolioError) {
      return `<p class="studio-status is-error" role="alert">${esc(state.studio.portfolioError)}</p>`;
    }
    const data = state.studio.portfolio;
    if (!data) return '';
    const comparison = data.comparison || {};
    const summary = data.summary || {};
    const staged = data.staged || {};
    const byId = Object.fromEntries((data.options || []).map((option) => [option.id, option]));
    const ranking = comparison.ranking || [];
    const totals = summary.totals || {};
    const pkg = summary.package;
    return `<div class="table-wrap" tabindex="0" role="region" aria-label="Portfolio comparison">
        <table class="data-table compare-table">
          <caption>MCDA ranking across ${ranking.length} options.</caption>
          <thead><tr><th scope="col">Rank</th><th scope="col">Option</th><th scope="col" class="num">BCR</th><th scope="col" class="num">NPV</th><th scope="col" class="num">Capex</th></tr></thead>
          <tbody>${ranking.map((id, index) => `<tr><td>${index + 1}</td><th scope="row">${esc(id)}</th><td class="num">${esc(fmtNum(byId[id]?.bcr, 2))}</td><td class="num">${esc(fmtMoney(byId[id]?.npv_m))}</td><td class="num">${esc(fmtMoney(byId[id]?.capex_m))}</td></tr>`).join('')}</tbody>
        </table>
      </div>
      <p class="studio-note">Portfolio: ${fmtMoney(totals.capex_m)} capex, ${fmtMoney(totals.npv_m)} NPV${pkg ? `; budget package of ${pkg.options.length} option(s) within ${fmtMoney(pkg.budget_m)}` : ''}. Staged decision: commit ${staged.summary?.commit ?? 0}, wait ${staged.summary?.wait ?? 0} (recommended: ${esc(staged.recommended || '–')}).</p>`;
  }

  function runsMarkup() {
    const runs = state.studio.runs || [];
    const status = state.studio.runsStatus
      ? `<p class="studio-status" role="status">${esc(state.studio.runsStatus)}</p>` : '';
    return `${status}
      <h3 class="rail-subtitle">Saved runs</h3>
      ${runs.length ? `<ul class="run-list">${runs.map((run) => `<li>
        <span>${esc(run.name)} · ${esc(String(run.saved_at || '').slice(0, 16).replace('T', ' '))} · BCR ${esc(fmtNum(run.kpis?.bcr, 2))}</span>
        <button class="btn btn-secondary btn-small" type="button" data-studio-action="run-delete" data-run-id="${escAttr(run.id)}">Delete</button>
      </li>`).join('')}</ul>` : '<p class="studio-note">No saved runs for this scenario yet.</p>'}`;
  }

  function renderStudio() {
    const element = $('#panel-studio');
    if (!element) return;
    const studio = state.studio;
    if (!studio.working) {
      const notice = studio.message
        ? `<p class="studio-status is-ok" role="status">${esc(studio.message)}</p>`
        : '';
      element.innerHTML = `<div class="stack">
        <section class="card studio-intro" aria-labelledby="studio-intro-title">
          <p class="eyebrow">Author</p>
          <h2 id="studio-intro-title">Scenario Studio</h2>
          <p class="card-sub">Create a hypothetical scheme, edit its network on the map, run the full appraisal and compare options side by side.</p>
          ${notice}
          <div class="studio-actions">
            <button class="btn btn-primary" type="button" data-studio-action="new">+ New Scenario</button>
            <button class="btn btn-secondary" type="button" data-studio-action="clone">Clone current option</button>
            <button class="btn btn-secondary" type="button" data-studio-action="close">Back to appraisal</button>
          </div>
        </section>
        ${comparisonMarkup()}
      </div>`;
      return;
    }
    const working = studio.working;
    const status = studio.error
      ? `<p class="studio-status is-error" role="alert">${esc(studio.error)}</p>`
      : studio.message
        ? `<p class="studio-status is-ok" role="status">${esc(studio.message)}</p>`
        : '';
    element.innerHTML = `<div class="stack">
      <section class="card" aria-labelledby="studio-title">
        <div class="card-head">
          <div>
            <p class="eyebrow">Author · ${esc(studio.mode === 'clone' ? 'option variant' : studio.mode === 'edit' ? 'editing saved scenario' : 'new scenario')}</p>
            <h2 id="studio-title">Scenario Studio</h2>
            <p class="card-sub">Work through strategic context, the network and appraisal inputs; the map beside the form stays in two-way sync.</p>
          </div>
          <div class="studio-head-actions">
            <button class="btn btn-secondary btn-small" type="button" data-studio-action="close">Back to appraisal</button>
            <button class="btn btn-secondary btn-small" type="button" data-studio-action="discard">Discard</button>
          </div>
        </div>
        ${status}
      </section>
      <div id="studio-form">${studioFormMarkup(working)}</div>
    </div>`;
  }

  function refreshStudioForm() {
    const host = $('#studio-form');
    if (host && state.studio.working) host.innerHTML = studioFormMarkup(state.studio.working);
  }

  function syncRawDrawer() {
    const textarea = $('#studio-json');
    if (textarea && document.activeElement !== textarea) {
      textarea.value = JSON.stringify(state.studio.working, null, 2);
    }
  }

  function renderAuthoringBar() {
    if (!authoringActive()) {
      return `<div class="authoring-bar authoring-bar--idle">
        <p class="authoring-title">Authoring mode</p>
        <p class="studio-note">Open the Scenario Studio to place stops, connect corridors, bypass stops and assign zonal shocks on this map.</p>
        <button class="btn btn-secondary btn-small" type="button" data-studio-action="new">+ New Scenario</button>
      </div>`;
    }
    const authoring = state.studio.authoring;
    const modes = [['pan', 'Pan'], ['station', 'Add station'], ['link', 'Connect corridor'], ['bypass', 'Toggle bypass'], ['shock', 'Zonal shock']];
    return `<div class="authoring-bar">
      <div class="authoring-head">
        <p class="authoring-title">Authoring mode</p>
        <div class="segmented" role="group" aria-label="Authoring tools">
          ${modes.map(([key, label]) => `<button type="button" class="seg-btn" data-authoring-mode="${key}" aria-pressed="${authoring.mode === key}">${esc(label)}</button>`).join('')}
        </div>
      </div>
      ${authoringContext()}
    </div>`;
  }

  function authoringContext() {
    const authoring = state.studio.authoring;
    if (authoring.mode === 'station') {
      const selected = authoring.selectedStation
        ? (state.studio.working.stations || []).find((station) => String(station.id) === String(authoring.selectedStation))
        : null;
      const suggestion = authoring.suggestion
        ? `<p class="authoring-hint">Suggested: <strong>${esc(authoring.suggestion.naptan?.name || 'no NaPTAN stop')}</strong> · ${esc(authoring.suggestion.msoa?.name || 'no MSOA')} · ${esc(authoring.suggestion.lsoa?.name || 'no LSOA')}</p>`
        : '';
      return `<div class="authoring-context">
        <p class="authoring-hint">Click the map to place a stop. Click an existing stop to edit its name and interchange status.</p>
        ${suggestion}
        <div class="studio-actions">
          <button class="btn btn-secondary btn-small" type="button" data-studio-action="add-centre-stop">Add stop at map centre</button>
        </div>
        ${selected ? `<div class="authoring-station-edit">
          <label class="field"><span class="field-label">Stop name</span><input type="text" value="${escAttr(selected.name)}" data-station-id="${escAttr(selected.id)}" data-station-field="name"></label>
          <label class="toggle"><input type="checkbox" data-station-id="${escAttr(selected.id)}" data-station-field="interchange"${selected.interchange ? ' checked' : ''}> Interchange</label>
        </div>` : ''}
      </div>`;
    }
    if (authoring.mode === 'link') {
      const stops = authoring.link.stops.map((id) => state.studio.working.stations.find((station) => station.id === id)?.name || id);
      return `<div class="authoring-context">
        <p class="authoring-hint">Click stops in order to build the route. Pending: ${stops.length ? stops.map((name) => `<span class="authoring-chip">${esc(name)}</span>`).join(' ') : '<em>none</em>'}</p>
        <div class="authoring-fields">
          <label class="field"><span class="field-label">Mode</span><select data-link-field="mode">${['rail', 'bus', 'car', 'cycle'].map((mode) => `<option value="${mode}"${authoring.link.mode === mode ? ' selected' : ''}>${titleCase(mode)}</option>`).join('')}</select></label>
          <label class="field"><span class="field-label">Speed (km/h)</span><input type="number" min="1" step="1" value="${escAttr(authoring.link.speed_kmh)}" data-link-field="speed_kmh"></label>
          <label class="field"><span class="field-label">Headway (min)</span><input type="number" min="1" step="0.5" value="${escAttr(authoring.link.headway_min)}" data-link-field="headway_min"></label>
          <label class="field"><span class="field-label">Fare (£)</span><input type="number" min="0" step="0.1" value="${escAttr(authoring.link.fare)}" data-link-field="fare"></label>
          <label class="field"><span class="field-label">Interchange penalty (min)</span><input type="number" min="0" step="0.5" value="${escAttr(authoring.link.interchange_penalty_min)}" data-link-field="interchange_penalty_min"></label>
        </div>
        <div class="studio-actions">
          <button class="btn btn-primary btn-small" type="button" data-studio-action="create-link"${authoring.link.stops.length < 2 ? ' disabled' : ''}>Create link</button>
          <button class="btn btn-secondary btn-small" type="button" data-studio-action="clear-link">Clear stops</button>
        </div>
      </div>`;
    }
    if (authoring.mode === 'bypass') {
      return '<div class="authoring-context"><p class="authoring-hint">Click a corridor stop to mark it skipped in the scheme case. Bypassed stops feed the severance and equity audit.</p></div>';
    }
    if (authoring.mode === 'shock') {
      return `<div class="authoring-context">
        <p class="authoring-hint">Click a zone bubble to assign the shock. The Studio table updates with the same value.</p>
        <div class="authoring-fields">
          <label class="field"><span class="field-label">Shock type</span><select data-shock-field="kind">
            <option value="car_surcharge_gbp"${authoring.shock.kind === 'car_surcharge_gbp' ? ' selected' : ''}>Car cost surcharge (£)</option>
            <option value="o_growth_pct"${authoring.shock.kind === 'o_growth_pct' ? ' selected' : ''}>O<sub>i</sub> land-use growth (%)</option>
            <option value="d_growth_pct"${authoring.shock.kind === 'd_growth_pct' ? ' selected' : ''}>D<sub>j</sub> land-use growth (%)</option>
          </select></label>
          <label class="field"><span class="field-label">Value</span><input type="number" step="1" value="${escAttr(authoring.shock.value)}" data-shock-field="value"></label>
        </div>
      </div>`;
    }
    return '<div class="authoring-context"><p class="authoring-hint">Pan and zoom as usual. Pick a tool above to author the working scenario.</p></div>';
  }

  function toggleLinkStop(stationId) {
    const stops = state.studio.authoring.link.stops;
    const index = stops.indexOf(stationId);
    if (index >= 0) stops.splice(index, 1);
    else stops.push(stationId);
    renderAll();
  }

  function toggleBypass(stationId) {
    const station = (state.studio.working?.stations || []).find((item) => String(item.id) === String(stationId));
    if (!station) return;
    station.bypassed = !station.bypassed;
    state.studio.message = `${station.name || station.id} is ${station.bypassed ? 'bypassed' : 'served'} in the scheme case.`;
    renderAll();
  }

  function applyShock(zoneId) {
    const authoring = state.studio.authoring;
    const zone = (state.studio.working?.zones || []).find((item) => String(item.id) === String(zoneId));
    if (!zone) return;
    const value = toNum(authoring.shock.value) ?? 0;
    zone[authoring.shock.kind] = value;
    state.studio.message = `${humanise(authoring.shock.kind)} = ${value} applied to ${zone.name || zone.id}.`;
    renderAll();
  }

  function createLinkFromDraft() {
    const studio = state.studio;
    const working = studio.working;
    const link = studio.authoring.link;
    if (!working || link.stops.length < 2) return;
    working.services = working.services || [];
    const id = uniqueId(`${link.mode}-link`, working.services.map((service) => service.id));
    working.services.push({
      id, name: `${titleCase(link.mode)} link ${working.services.length + 1}`, mode: link.mode,
      stops: [...link.stops], headway_min: toNum(link.headway_min) ?? 10,
      speed_kmh: toNum(link.speed_kmh) ?? 30, fare: toNum(link.fare) ?? 2.8,
      capacity: link.mode === 'rail' ? 900 : 90, in_base: false, in_scheme: true,
      policy_target: true, interchange_penalty_min: toNum(link.interchange_penalty_min) ?? 8,
    });
    link.stops = [];
    studio.message = `Added service ${id}.`;
    renderAll();
  }

  async function placeStation(lon, lat) {
    const studio = state.studio;
    const working = studio.working;
    if (!working) return;
    working.zones = working.zones || [];
    working.stations = working.stations || [];
    let zone = nearestZone(working.zones, lon, lat);
    if (!zone || zone.distance_km > 3) {
      zone = {
        id: uniqueId('zone', working.zones.map((item) => item.id)),
        name: `Zone ${working.zones.length + 1}`, lon: Number(lon.toFixed(6)), lat: Number(lat.toFixed(6)),
        population: 40000, employment: 15000, car_ownership: 0.35, imd_decile: 5, borough: '',
      };
      working.zones.push(zone);
    }
    const station = {
      id: uniqueId('stop', working.stations.map((item) => item.id)),
      name: 'New stop', lon: Number(lon.toFixed(6)), lat: Number(lat.toFixed(6)), zone: zone.id,
    };
    working.stations.push(station);
    studio.authoring.selectedStation = station.id;
    studio.authoring.suggestion = null;
    studio.message = 'Stop placed. Looking up the nearest cached stop name and zone…';
    renderAll();
    try {
      const data = await getJSON(`/api/suggest?lon=${encodeURIComponent(lon)}&lat=${encodeURIComponent(lat)}`);
      if (station.name === 'New stop' && data.naptan?.name) station.name = data.naptan.name;
      const zoneRecord = working.zones.find((item) => item.id === zone.id);
      if (zoneRecord && data.msoa && /^Zone \d+$/.test(zoneRecord.name)) {
        zoneRecord.name = data.msoa.name;
        zoneRecord.borough = data.msoa.name;
      }
      studio.authoring.suggestion = { naptan: data.naptan, msoa: data.msoa, lsoa: data.lsoa };
      studio.message = `Placed ${station.name} in ${zoneRecord?.name || zone.id}.`;
    } catch (error) {
      studio.message = `Stop placed. Suggestion unavailable: ${error.message}`;
    }
    const editing = document.activeElement instanceof HTMLElement
      && document.activeElement.closest('.authoring-station-edit');
    if (!editing) renderAll();
  }

  function handleStudioField(target) {
    const working = state.studio.working;
    if (!working) return;
    const field = target.dataset.studioField;
    const numeric = (value) => {
      const number = Number(value);
      return Number.isFinite(number) ? number : 0;
    };
    const appraisal = ensurePath(working, 'assumptions.appraisal');
    const discount = ensurePath(working, 'assumptions.discount');
    const growth = ensurePath(appraisal, 'land_use_growth');
    if (field === 'name') working.name = target.value;
    else if (field === 'slug') working.slug = slugify(target.value);
    else if (field === 'description') working.description = target.value;
    else if (field === 'population_growth_pct') growth.population_pct = numeric(target.value);
    else if (field === 'employment_growth_pct') growth.employment_pct = numeric(target.value);
    else if (field === 'capex_m') appraisal.capex_m = Math.max(0, numeric(target.value));
    else if (field === 'opex_m_per_year') appraisal.opex_m_per_year = Math.max(0, numeric(target.value));
    else if (field === 'optimism_bias_pct') appraisal.optimism_bias_pct = Math.max(0, numeric(target.value));
    else if (field === 'construction_years') appraisal.construction_years = Math.max(1, Math.round(numeric(target.value)));
    else if (field === 'horizon_years') discount.horizon_years = Math.max(1, Math.round(numeric(target.value)));
    else if (field === 'policy_headway') {
      (working.services || []).filter((service) => service.policy_target)
        .forEach((service) => { service.headway_min = Math.max(1, numeric(target.value)); });
    } else if (field === 'policy_fare') {
      (working.services || []).filter((service) => service.policy_target)
        .forEach((service) => { service.fare = Math.max(0, numeric(target.value)); });
    }
    syncRawDrawer();
  }

  function handleZoneField(target) {
    const zone = (state.studio.working?.zones || []).find((item) => String(item.id) === target.dataset.zoneId);
    if (!zone) return;
    const value = Number(target.value);
    if (!Number.isFinite(value)) return;
    zone[target.dataset.zoneField] = value;
    syncRawDrawer();
  }

  function hsInputValues() {
    const existing = HS_INDICATORS.map(() => 0);
    const proposed = HS_INDICATORS.map(() => 0);
    $$('[data-hs-layout][data-hs-index]').forEach((input) => {
      const index = Number(input.dataset.hsIndex);
      const indicator = HS_INDICATORS[index];
      if (!indicator) return;
      const entered = toNum(input.value) ?? 0;
      const value = Math.min(indicator.max, Math.max(0, entered));
      if (value !== entered) input.value = String(value);
      if (input.dataset.hsLayout === 'proposed') proposed[index] = value;
      else existing[index] = value;
    });
    return { existing, proposed };
  }

  function ensureHsIndicators(working) {
    const hs = working.healthy_streets || (working.healthy_streets = {});
    const indicators = hs.indicators || (hs.indicators = {});
    // The form always edits raw scores, even if the block arrived in percent.
    indicators.units = 'raw';
    if (!Array.isArray(indicators.existing)) indicators.existing = HS_INDICATORS.map(() => 0);
    if (!Array.isArray(indicators.proposed)) indicators.proposed = HS_INDICATORS.map(() => 0);
    return indicators;
  }

  function handleHsField() {
    const working = state.studio.working;
    if (!working) return;
    const indicators = ensureHsIndicators(working);
    const values = hsInputValues();
    indicators.existing = values.existing;
    indicators.proposed = values.proposed;
    syncRawDrawer();
  }

  function applyHsPreset(value) {
    const working = state.studio.working;
    if (!working || value === 'none') return;
    const indicators = ensureHsIndicators(working);
    const existing = indicators.existing.map((item) => toNum(item) ?? 0);
    indicators.existing = existing;
    indicators.proposed = HS_INDICATORS.map((indicator, index) => {
      const base = Math.min(indicator.max, Math.max(0, existing[index] ?? 0));
      if (value === 'do-nothing') return base;
      if (value === 'junction-upgrade') return Math.min(indicator.max, base + 1);
      if (value === 'exemplar') return indicator.max;
      return base;
    });
    // Update the inputs in place so the preset select keeps its selection.
    $$('[data-hs-layout][data-hs-index]').forEach((input) => {
      const index = Number(input.dataset.hsIndex);
      const source = input.dataset.hsLayout === 'proposed'
        ? indicators.proposed : indicators.existing;
      if (source[index] !== undefined) input.value = String(source[index]);
    });
    syncRawDrawer();
  }

  function handleStationField(target) {
    const station = (state.studio.working?.stations || []).find((item) => String(item.id) === target.dataset.stationId);
    if (!station) return;
    if (target.dataset.stationField === 'interchange') station.interchange = target.checked;
    else station.name = target.value;
    syncRawDrawer();
  }

  function handleLinkField(target) {
    const key = target.dataset.linkField;
    const link = state.studio.authoring.link;
    link[key] = key === 'mode' ? target.value : Number(target.value);
    if (key === 'mode') renderAll();
  }

  function handleShockField(target) {
    const key = target.dataset.shockField;
    const shock = state.studio.authoring.shock;
    shock[key] = key === 'kind' ? target.value : Number(target.value);
  }

  function setJsonStatus(text, ok) {
    state.studio.jsonStatus = text ? { text, ok } : null;
    const status = $('#studio-json-status');
    if (!status) return;
    status.textContent = text;
    status.className = `studio-json-status${ok ? ' is-ok' : ''}`;
  }

  function handleRawInput(text) {
    try {
      const parsed = JSON.parse(text);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('JSON must be an object');
      ['zones', 'stations', 'services'].forEach((key) => {
        if (key in parsed && !Array.isArray(parsed[key])) throw new Error(`${key} must be an array`);
        if (key in parsed && !parsed[key].every((item) => item && typeof item === 'object' && !Array.isArray(item))) {
          throw new Error(`${key} entries must be objects`);
        }
      });
      if ('assumptions' in parsed && (parsed.assumptions === null || typeof parsed.assumptions !== 'object' || Array.isArray(parsed.assumptions))) {
        throw new Error('assumptions must be an object');
      }
      state.studio.working = parsed;
      setJsonStatus('Applied to the form.', true);
      clearTimeout(state.studio.jsonTimer);
      state.studio.jsonTimer = setTimeout(() => {
        // Never replace the textarea the user is typing in.
        if (document.activeElement?.id !== 'studio-json') refreshStudioForm();
      }, 450);
    } catch (error) {
      setJsonStatus(`Not applied: ${error.message}`, false);
    }
  }

  function applyRawJson() {
    const textarea = $('#studio-json');
    if (textarea) handleRawInput(textarea.value);
  }

  function downloadJson() {
    const working = state.studio.working;
    if (!working) return;
    const blob = new Blob([JSON.stringify(working, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${working.slug || 'scenario'}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  async function importJsonFile(file) {
    if (!file) return;
    try {
      const text = await file.text();
      const textarea = $('#studio-json');
      if (textarea) textarea.value = text;
      handleRawInput(text);
    } catch (error) {
      state.studio.error = `Import failed: ${error.message}`;
      renderAll();
    }
  }

  function toggleCompare(target) {
    const slug = target.dataset.compareSlug;
    let selected = state.studio.compare.filter((item) => item !== slug);
    if (target.checked) {
      if (selected.length >= 3) {
        target.checked = false;
        state.studio.message = 'Compare at most three options at a time.';
      } else {
        selected.push(slug);
      }
    }
    state.studio.compare = selected;
    renderAll();
  }

  async function refreshScenarios() {
    try {
      const data = await getJSON('/api/scenarios');
      state.scenarios = Array.isArray(data.scenarios) ? data.scenarios : [];
      renderHeader();
    } catch {
      /* keep the previous list when refresh fails */
    }
  }

  async function saveAndRun() {
    const studio = state.studio;
    const working = studio.working;
    if (!working || studio.busy) return;
    studio.busy = true;
    studio.error = null;
    studio.message = 'Running the model, 1,000-draw Monte Carlo and 20 report exports…';
    renderStudio();
    const payload = deepCopy(working);
    if (studio.mode === 'edit' && studio.baseSlug === working.slug) payload.overwrite = true;
    try {
      const response = await fetch('/api/scenarios', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok) {
        studio.error = Array.isArray(data.errors) && data.errors.length
          ? `Could not save: ${data.errors.join('; ')}`
          : (data.error || `The server responded with status ${response.status}.`);
        return;
      }
      studio.mode = 'edit';
      studio.baseSlug = working.slug;
      studio.message = `Saved and appraised ${working.slug}. Exports are in outputs/${working.slug}/.`;
      await refreshScenarios();
      activateTab('overview');
      await loadScenario(working.slug);
    } catch (error) {
      studio.error = error?.message || 'The appraisal could not be saved.';
    } finally {
      studio.busy = false;
      renderAll();
    }
  }

  async function analysePortfolio() {
    const studio = state.studio;
    if (studio.compare.length < 2 || studio.portfolioBusy) return;
    studio.budget = toNum($('#portfolio-budget')?.value);
    studio.portfolioBusy = true;
    studio.portfolioError = null;
    renderStudio();
    try {
      const query = new URLSearchParams({ scenarios: studio.compare.join(',') });
      if (studio.budget !== null) query.set('budget', String(studio.budget));
      studio.portfolio = await getJSON(`/api/portfolio?${query.toString()}`);
    } catch (error) {
      studio.portfolioError = error?.message || 'The portfolio comparison failed.';
    } finally {
      studio.portfolioBusy = false;
      renderStudio();
    }
  }

  async function loadRuns() {
    if (!state.slug) {
      state.studio.runs = [];
      return;
    }
    try {
      const data = await getJSON(`/api/runs?scenario=${encodeURIComponent(state.slug)}`);
      state.studio.runs = Array.isArray(data.runs) ? data.runs : [];
    } catch {
      state.studio.runs = [];
    }
    renderStudio();
  }

  async function saveRunSnapshot() {
    const studio = state.studio;
    if (!state.slug || studio.runsBusy) return;
    studio.runsBusy = true;
    studio.runsStatus = 'Saving run snapshot…';
    renderStudio();
    try {
      const response = await fetch('/api/runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({
          scenario: state.slug,
          overrides: { ...state.overrides },
          name: `${state.scenario?.name || state.slug} · ${new Date().toLocaleString('en-GB')}`,
        }),
      });
      const data = await response.json();
      studio.runsStatus = response.ok
        ? `Saved run snapshot “${data.name}”.`
        : (data.error || `The server responded with status ${response.status}.`);
    } catch (error) {
      studio.runsStatus = error?.message || 'The run could not be saved.';
    } finally {
      studio.runsBusy = false;
      await loadRuns();
    }
  }

  async function deleteRunSnapshot(runId) {
    if (!state.slug || !runId) return;
    try {
      const response = await fetch(
        `/api/runs/${encodeURIComponent(state.slug)}/${encodeURIComponent(runId)}`,
        { method: 'DELETE', headers: { Accept: 'application/json' } });
      state.studio.runsStatus = response.ok
        ? 'Run snapshot deleted.'
        : `The server responded with status ${response.status}.`;
    } catch (error) {
      state.studio.runsStatus = error?.message || 'The run could not be deleted.';
    }
    await loadRuns();
  }

  async function cloneOption() {
    const studio = state.studio;
    const working = studio.working;
    const source = studio.baseSlug || state.slug;
    if (!working || !source || studio.busy) return;
    studio.busy = true;
    studio.error = null;
    studio.message = `Cloning ${source}…`;
    renderStudio();
    try {
      const response = await fetch(`/api/scenarios/${encodeURIComponent(source)}/clone`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ slug: working.slug, name: working.name }),
      });
      const data = await response.json();
      if (!response.ok) {
        studio.error = Array.isArray(data.errors) && data.errors.length
          ? data.errors.join('; ')
          : (data.error || `The server responded with status ${response.status}.`);
        return;
      }
      studio.working = data.scenario;
      studio.baseSlug = data.slug;
      studio.mode = 'edit';
      studio.message = `Cloned ${source} as ${data.slug}. Edit it and run the appraisal when ready.`;
      await refreshScenarios();
      await loadScenario(data.slug);
    } catch (error) {
      studio.error = error?.message || 'The option could not be cloned.';
    } finally {
      studio.busy = false;
      renderAll();
    }
  }

  function handleStudioAction(action, element) {
    if (action === 'new') openStudio('new');
    else if (action === 'clone') openStudio('clone');
    else if (action === 'close') closeStudio();
    else if (action === 'discard') {
      state.studio = defaultStudio();
      renderAll();
    } else if (action === 'save-run') saveAndRun();
    else if (action === 'portfolio-analyse') analysePortfolio();
    else if (action === 'run-save') saveRunSnapshot();
    else if (action === 'run-delete') deleteRunSnapshot(element?.dataset.runId);
    else if (action === 'clone-save') cloneOption();
    else if (action === 'apply-json') applyRawJson();
    else if (action === 'import-json') $('#studio-import')?.click();
    else if (action === 'download-json') downloadJson();
    else if (action === 'create-link') createLinkFromDraft();
    else if (action === 'add-centre-stop') {
      if (mapInstance) {
        const centre = mapInstance.getCenter();
        placeStation(centre.lng, centre.lat);
      }
    }
    else if (action === 'clear-link') {
      state.studio.authoring.link.stops = [];
      renderAll();
    }
    else if (action === 'place-search') searchPlaces();
    else if (action === 'select-place') selectPlace(Number(element?.dataset.placeIndex));
    else if (action === 'add-place-stop') addPlaceStop(Number(element?.dataset.placeIndex));
  }

  function bindStudioEvents() {
    document.addEventListener('keydown', (event) => {
      const target = event.target;
      if (event.key === 'Enter' && target instanceof HTMLElement) {
        if (target.matches('[data-place-search]')) {
          event.preventDefault();
          searchPlaces();
          return;
        }
        const row = target.closest('[data-service-row]');
        if (row && !target.closest('select, input, button, textarea, a')) {
          event.preventDefault();
          toggleServiceHighlight(row.getAttribute('data-service-row'));
          return;
        }
      }
      if (event.key !== 'Escape' || state.view !== 'studio') return;
      if (target instanceof HTMLElement && target.closest('input, textarea, select')) return;
      closeStudio();
    });
    document.addEventListener('toggle', (event) => {
      const details = event.target;
      if (details instanceof HTMLElement && details.matches('.studio-json')) {
        state.studio.rawOpen = details.open;
      }
    }, true);
    document.addEventListener('input', (event) => {
      const target = event.target;
      if (!(target instanceof HTMLElement)) return;
      if (target.matches('[data-studio-field]')) handleStudioField(target);
      else if (target.matches('[data-zone-field]')) handleZoneField(target);
      else if (target.matches('[data-hs-index]')) handleHsField();
      else if (target.matches('[data-link-field]')) handleLinkField(target);
      else if (target.matches('[data-shock-field]')) handleShockField(target);
      else if (target.id === 'studio-json') handleRawInput(target.value);
      else if (target.matches('[data-station-field]') && target.dataset.stationField !== 'interchange') handleStationField(target);
    });
    document.addEventListener('focusout', (event) => {
      const target = event.target;
      if (target instanceof HTMLElement && target.id === 'studio-json') {
        // The deferred refresh was skipped while typing; do it once on leaving.
        clearTimeout(state.studio.jsonTimer);
        refreshStudioForm();
      }
    });
    document.addEventListener('change', (event) => {
      const target = event.target;
      if (!(target instanceof HTMLElement)) return;
      if (target.matches('[data-compare-slug]')) toggleCompare(target);
      else if (target.matches('[data-hs-preset]')) applyHsPreset(target.value);
      else if (target.matches('[data-service-class]')) classifyService(target.dataset.serviceId, target.value);
      else if (target.matches('[data-station-field]')) handleStationField(target);
      else if (target.matches('[data-link-field]')) handleLinkField(target);
      else if (target.matches('[data-shock-field]')) handleShockField(target);
      else if (target.id === 'studio-import') importJsonFile(target.files?.[0]);
    });
    document.addEventListener('click', (event) => {
      const target = event.target instanceof Element ? event.target : null;
      if (!target) return;
      const action = target.closest('[data-studio-action]');
      if (action) {
        event.preventDefault();
        handleStudioAction(action.dataset.studioAction, action);
        return;
      }
      const preset = target.closest('[data-preset]');
      if (preset) {
        applyPreset(preset.dataset.preset);
        return;
      }
      const mode = target.closest('[data-authoring-mode]');
      if (mode) {
        state.studio.authoring.mode = mode.dataset.authoringMode;
        renderAll();
        return;
      }
      const serviceRowElement = target.closest('[data-service-row]');
      if (serviceRowElement && !target.closest('select, input, button, a, textarea')) {
        toggleServiceHighlight(serviceRowElement.getAttribute('data-service-row'));
        return;
      }
      const research = target.closest('[data-research]');
      if (research) {
        runResearch(research.dataset.research);
      }
    });
  }


  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
