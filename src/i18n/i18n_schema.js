/**
 * i18n_schema.js — centralized localization for host shell and reader iframe.
 *
 * Usage
 *   import { t, setLocale, initLocale, registerLocale, subscribe } from './i18n_schema.js';
 *   initLocale();                                   // read persisted prefs (host)
 *   t('intake.drop.title');                         // "Drop audio, video, subtitles, or text"
 *   t('status.analyzing', { done: 4, total: 7 });   // "Analyzing 4/7"
 *   t('recent.count', { count: 3 });                // "3 documents" (plural-aware)
 *
 * Adding a language (no component changes):
 *   registerLocale('zh', { meta: { name: '…', nativeName: '…', short: '…' }, messages: { … } });
 *   The `messages` object mirrors `en` 1:1. Missing keys fall back to English and
 *   are reported by the returned validation report; unknown keys are reported too.
 *
 * Message syntax
 *   - `{name}` interpolation. Values are inserted as plain strings (render as text, not HTML).
 *   - Plurals: an object with Intl.PluralRules categories (`one`, `other`, optionally
 *     `zero`, `two`, `few`, `many`) selected by `params.count`.
 */

export const DEFAULT_LOCALE = 'zh';
/** Shared with theme / font-size / width / motion (see DESIGN_SYSTEM.md §9). */
export const PREFERENCES_STORAGE_KEY = 'app.preferences';
const PLURAL_KEYS = new Set(['zero', 'one', 'two', 'few', 'many', 'other']);

/* ------------------------------------------------------------------------ */
/* English dictionary                                                        */
/* ------------------------------------------------------------------------ */

const en = {
  app: {
    name: 'SoundQuill',
    tagline: 'Listen less. Understand more.',
  },

  common: {
    cancel: 'Cancel',
    close: 'Close',
    save: 'Save',
    saving: 'Saving…',
    saved: 'Saved',
    retry: 'Retry',
    delete: 'Delete',
    rename: 'Rename',
    open: 'Open',
    back: 'Back',
    done: 'Done',
    learnMore: 'Learn more',
    copy: 'Copy',
    copied: 'Copied',
    more: 'More actions',
    loading: 'Loading…',
    on: 'On',
    off: 'Off',
    untitled: 'Untitled',
  },

  sidebar: {
    new: 'New',
    newTooltip: 'Import a file or paste text (Ctrl+N)',
    recent: 'Recent',
    collapse: 'Hide library',
    expand: 'Show library',
    settings: 'Settings',
    settingsTooltip: 'AI provider, reading, and privacy (Ctrl+,)',
    theme: 'Theme',
    language: 'Language',
  },

  recent: {
    empty: 'Documents you open appear here.',
    count: { one: '{count} document', other: '{count} documents' },
    status: {
      ready: 'Ready',
      analyzing: 'Analyzing',
      transcribing: 'Transcribing',
      queued: 'Queued',
      partial: 'Partly analyzed',
      failed: 'Needs attention',
      textOnly: 'Full text only',
    },
    menu: {
      open: 'Open',
      reveal: 'Show in folder',
      rename: 'Rename',
      remove: 'Remove from library',
    },
    confirmRemove: 'Remove “{name}” from the library?',
    confirmRemoveNote: 'Your original file stays where it is.',
    confirmRemoveAction: 'Remove',
  },

  time: {
    justNow: 'Just now',
    minutesAgo: { one: '{count} min ago', other: '{count} min ago' },
    hoursAgo: { one: '{count} hr ago', other: '{count} hr ago' },
    yesterday: 'Yesterday',
    daysAgo: { one: '{count} day ago', other: '{count} days ago' },
  },

  intake: {
    headline: 'What do you want to read?',
    drop: {
      title: 'Drop audio, video, subtitles, or text',
      choose: 'or choose a file',
      formats: 'MP3, WAV, M4A, MP4, MKV, MOV · SRT, VTT · TXT, MD',
      active: 'Release to import',
      unsupported: 'That file type isn’t supported. Try audio, video, SRT, VTT, TXT, or MD.',
      tooLarge: 'This file is larger than the {limit} limit. You can raise it in Settings › Advanced.',
      multiple: 'One file at a time. We picked “{name}”.',
    },
    media: {
      engine: 'Transcription engine',
      engineHint: 'Runs on this computer. Nothing is uploaded.',
      language: 'Spoken language',
      languageAuto: 'Detect automatically',
      subtitlesFound: 'Subtitles found next to this file. Use them instead of transcribing?',
      useSubtitles: 'Use subtitles',
      transcribeAnyway: 'Transcribe anyway',
      cta: 'Transcribe & Read',
      chooseAnother: 'Choose another file',
      meta: '{duration} · {size}',
    },
    paste: {
      toggle: 'Paste text or a transcript',
      titleLabel: 'Title',
      titlePlaceholder: 'Untitled',
      bodyLabel: 'Text',
      bodyPlaceholder: 'Paste an article, notes, or a transcript. Timestamps like [00:12:31] are kept.',
      count: { one: '{count} character', other: '{count} characters' },
      tooShort: 'Add a bit more text to start reading.',
      cta: 'Read',
    },
    capabilities: {
      local: 'Local transcription',
      layered: 'Layered AI reading',
      citations: 'Click-to-verify citations',
    },
  },

  processing: {
    stage: {
      preparing: 'Preparing',
      extracting: 'Extracting audio',
      transcribing: 'Transcribing',
      aligning: 'Aligning timestamps',
      finishing: 'Finishing up',
      done: 'Done',
      failed: 'Stopped',
    },
    stageLine: '{stage} · {percent}%',
    eta: 'About {time} left',
    partialPreview: 'Transcript so far',
    partialEmpty: 'Text will appear here as it’s transcribed.',
    openReader: 'Open in reader',
    cancel: 'Cancel transcription',
    confirmCancel: 'Stop transcribing? What’s done so far is kept.',
    exports: 'Export',
    recovery: {
      resumed: 'Picked up where the last session left off.',
      partialFailure: { one: '{count} part couldn’t be transcribed.', other: '{count} parts couldn’t be transcribed.' },
      retryFailed: 'Retry failed parts',
      engineMissing: 'The selected engine isn’t available. Pick another in the list above.',
    },
  },

  settings: {
    title: 'Settings',
    tabs: { ai: 'AI analysis', reading: 'Reading', storage: 'Storage' },
    ai: {
      heading: 'AI provider',
      description: 'Connect any OpenAI-compatible provider to unlock Concise, Key Points, and Mind Map.',
      baseUrl: 'Base URL',
      baseUrlPlaceholder: 'https://api.example.com/v1',
      model: 'Model',
      modelPlaceholder: 'e.g. gpt-4.1-mini',
      apiKey: 'API key',
      apiKeyPlaceholder: 'Paste your key',
      apiKeyNote: 'Kept in memory for this session only.',
      showKey: 'Show key',
      hideKey: 'Hide key',
      test: 'Test connection',
      testing: 'Testing…',
    },
    status: {
      ready: 'AI ready',
      setup: 'Set up AI',
      checking: 'Checking…',
      invalid: 'Key was rejected. Check it and try again.',
      unreachable: 'Couldn’t reach the provider. Check the Base URL and try again.',
      modelMissing: 'That model isn’t available from this provider.',
    },
    reading: {
      heading: 'Reading',
      autoAnalyze: 'Analyze automatically when text is ready',
      preanalysis: 'Pre-analyze structure',
      preanalysisHint: 'Maps topics before writing layers. Slightly slower, more coherent.',
      adaptive: 'Adaptive section size',
      deepThinking: 'Deep thinking',
      deepThinkingHint: 'Better reasoning on dense material. Uses more tokens.',
      concurrency: 'Parallel requests',
      concurrencyHint: 'Higher is faster but may hit provider rate limits.',
    },
    storage: {
      heading: 'Storage',
      path: 'Library folder',
      change: 'Change…',
      open: 'Open folder',
      engines: 'Transcription engines',
      enginesHint: 'Installed engines run locally on this computer.',
    },
    advanced: {
      summary: 'Advanced limits & privacy',
      limitsHeading: 'Limits',
      maxOutputTokens: 'Max output tokens',
      maxOutputTokensHint: 'Leave empty to use the provider default.',
      maxFileSize: 'Max import size',
      maxTextChars: 'Max text length',
      budgetThreshold: 'Ask before sending more than',
      budgetThresholdHint: 'Characters. Larger documents need your confirmation before analysis.',
      privacyHeading: 'Privacy',
      privacy: [
        'Audio and video never leave this computer. Transcription runs locally.',
        'When AI analysis runs, only the document text is sent to the provider you configured.',
        'Your API key is held in memory and cleared when the app closes. It is never written to disk.',
        'Failed requests are never retried automatically. You decide when to retry.',
        'AI output can be wrong. Every point links back to the source so you can verify it.',
      ],
    },
    validation: {
      required: 'Required',
      url: 'Enter a full URL starting with https://',
    },
    unsavedTitle: 'Discard changes?',
    unsavedBody: 'Your API key and other edits haven’t been saved.',
    discard: 'Discard',
    keepEditing: 'Keep editing',
  },

  reader: {
    back: 'Library',
    backTooltip: 'Back to library',
    layers: {
      concise: { label: 'Concise', tooltip: 'The whole piece, distilled to about a third' },
      full: { label: 'Full', tooltip: 'Complete source text with timestamps' },
      keys: { label: 'Excerpts', tooltip: 'Verbatim sentences worth quoting' },
      points: { label: 'Points', tooltip: 'Claims with explanations and citations' },
      topics: { label: 'Map', tooltip: 'Topics and claims as a visual outline' },
    },
    viewsLabel: 'Reading view',
    overview: 'Topics overview',
    outline: 'Outline',
    searchSource: 'Search source',
    searchPlaceholder: 'Search source…  Ctrl+K',
    searchResults: { one: '{count} match', other: '{count} matches' },
    searchNone: 'No matches',
    ask: 'Ask',
    askTooltip: 'Ask questions and review (Ctrl+J)',
    appearanceTooltip: 'Appearance',
    moreTooltip: 'More',
    sectionIndex: '{index}',
    jumpToSource: 'Jump to source',
    viewInFull: 'View in full text',
    playFrom: 'Play from {time}',
    outlineToggle: 'Toggle outline',
    backToTop: 'Back to top',
    searchClear: 'Clear search',
    searchNext: 'Enter for next',
    sections: { one: '{count} section', other: '{count} sections' },
    readTime: '{minutes} min read',
    progress: '{current} of {total} · {minutes} min left',
    pending: 'Writing…',
    stopped: 'Not analyzed yet',
    points: { showExplanations: 'Show explanations' },
    quoteCopied: 'Quote copied',
    banner: {
      noAi: 'Full text is ready locally. Connect an AI provider to unlock Concise, Key Points, and Mind Map.',
      setup: 'Set up AI',
      dismiss: 'Dismiss',
    },
    empty: {
      concise: {
        title: 'Concise reading',
        body: 'A distilled version of the whole piece, about a third of the length, in continuous prose.',
      },
      keys: {
        title: 'Key excerpts',
        body: 'The sentences most worth quoting, word for word, each linked to its place in the source.',
      },
      points: {
        title: 'Key points',
        body: 'The main claims, each with a short explanation and citations you can click to verify.',
      },
      topics: {
        title: 'Mind map',
        body: 'Topics and claims as a visual outline. Click any node to jump back to the text.',
      },
      generating: 'Writing this layer… {done} of {total} sections ready.',
      queued: 'This layer starts as soon as analysis begins.',
      setup: 'Set up AI',
      start: 'Start analysis',
      viewFull: 'View full text',
    },
    orientation: {
      title: 'At a glance',
      expand: 'Show details',
      collapse: 'Hide details',
      domain: 'Domain',
      question: 'Core question',
      arc: 'Argument arc',
      view: 'Author’s view',
      evidence: 'Key evidence',
    },
    map: {
      design: { a: 'Tree', b: 'Cards' },
      toList: 'View as list',
      expandAll: 'Expand all',
      collapseAll: 'Collapse all',
      location: 'You are here',
      sourceNote: 'Hover a node to preview the source. Click to jump there.',
    },
  },

  status: {
    setup: 'Set up AI',
    setupTooltip: 'Connect an AI provider to analyze this document',
    analyzing: 'Analyzing {done}/{total}',
    queued: 'Queued',
    ready: 'Analysis complete',
    partial: '{failed} of {total} sections failed',
    failed: 'Analysis failed',
    cancelled: 'Analysis stopped',
    popover: {
      title: 'Analysis',
      summary: {
        none: 'Not started · Full text is ready',
        setup: 'Connect an AI provider to start',
        running: 'Writing {done} of {total} sections',
        stopped: '{done} of {total} sections ready',
        done: 'All {total} sections ready',
      },
      setup: 'Set up AI',
      start: 'Start analysis',
      cancel: 'Stop',
      retry: 'Retry failed sections',
      apply: 'Apply to reader',
      section: {
        queued: 'Queued',
        running: 'Writing',
        done: 'Done',
        failed: 'Failed',
        cancelled: 'Stopped',
      },
      noAutoRetry: 'Failed sections are not retried automatically.',
    },
  },

  appearance: {
    title: 'Appearance',
    theme: 'Theme',
    themes: { light: 'Light', dark: 'Dark', system: 'System' },
    fontSize: 'Text size',
    fontSizes: { sm: 'Small', md: 'Medium', lg: 'Large' },
    width: 'Line width',
    widths: { narrow: 'Narrow', standard: 'Standard', wide: 'Wide' },
    language: 'Language',
    motion: 'Motion',
    motions: { full: 'Full', reduced: 'Reduced' },
  },

  overflow: {
    exportTxt: 'Export as TXT',
    exportSrt: 'Export as SRT',
    exportVtt: 'Export as VTT',
    searchSource: 'Search source',
    fileInfo: 'File info',
    reanalyze: 'Analyze again',
    exported: 'Exported to {path}',
    exportFailed: 'Couldn’t export. {reason}',
  },

  fileInfo: {
    title: 'File info',
    name: 'Name',
    path: 'Location',
    duration: 'Duration',
    size: 'Size',
    characters: 'Characters',
    engine: 'Transcribed with',
    model: 'Analyzed with',
    added: 'Added',
  },

  drawer: {
    title: 'Ask',
    close: 'Close panel',
    tabs: { manual: 'Ask', workflow: 'Workflow' },
    composerPlaceholder: 'Ask about this document…',
    composerHint: 'Enter to send · Shift+Enter for a new line',
    send: 'Send',
    stop: 'Stop',
    thinking: 'Thinking…',
    emptyTitle: 'Ask anything about this document',
    emptyBody: 'Answers cite the source so you can check them.',
    suggestions: [
      'What is the main argument?',
      'What evidence supports it?',
      'What are the strongest counterpoints?',
    ],
    summarize: 'Summarize',
    history: 'History',
    historyEmpty: 'Your questions will be saved here.',
    workflow: {
      preanalysis: 'Pre-analysis',
      corrections: 'Corrections',
      correctionsEmpty: 'No corrections yet. Select text in the reader to suggest one.',
    },
    needsAi: 'Set up AI to ask questions.',
  },

  player: {
    title: 'Source',
    close: 'Close player',
    at: 'At {time}',
    unavailable: 'The original media file couldn’t be found. It may have been moved.',
    locate: 'Locate file…',
  },

  dialogs: {
    budget: {
      title: 'Analyze a long document?',
      body: 'This document has {chars} characters, above your {threshold} limit. Analysis will send the full text to {provider} and may take a while.',
      confirm: 'Analyze',
      cancel: 'Not now',
    },
  },

  errors: {
    generic: 'Something went wrong. {reason}',
    readerLoad: 'The reader couldn’t load this document.',
    fileMissing: 'This file is no longer at its original location.',
    offline: 'You appear to be offline. Local reading still works.',
    rateLimited: 'The provider is rate limiting requests. Wait a moment, then retry.',
  },

  a11y: {
    dropzone: 'Import a file. Drop it here or press Enter to choose.',
    statusDot: { ready: 'AI ready', setup: 'AI not set up', busy: 'Working' },
    progress: '{percent} percent complete',
    toggleTheme: 'Switch theme',
    switchLanguage: 'Switch language',
    resizeHandle: 'Resize',
  },
};

/* ------------------------------------------------------------------------ */
/* Locale registry                                                           */
/* ------------------------------------------------------------------------ */

/** @typedef {{ name: string, nativeName: string, short: string, dir?: 'ltr'|'rtl' }} LocaleMeta */
/** @typedef {{ missing: string[], extra: string[], typeMismatch: string[] }} LocaleReport */

const registry = new Map();
registry.set('en', {
  meta: Object.freeze({ name: 'English', nativeName: 'English', short: 'EN', dir: 'ltr' }),
  messages: deepFreeze(en),
});

/** Reference schema: every key path that a locale should provide. */
const EN_KEYS = flattenKeys(en);

/**
 * Register (or replace) a secondary locale. Component code never changes.
 * @param {string} code BCP-47 code, e.g. 'zh' (reserved by dom_contract.md).
 * @param {{ meta: LocaleMeta, messages: object }} def
 * @returns {LocaleReport}
 */
export function registerLocale(code, { meta, messages }) {
  if (!code || typeof code !== 'string') throw new TypeError('registerLocale: code is required');
  if (!meta?.nativeName || !meta?.short) throw new TypeError(`registerLocale(${code}): meta.nativeName and meta.short are required`);
  const report = validateLocale(messages);
  registry.set(code, { meta: Object.freeze({ dir: 'ltr', name: meta.nativeName, ...meta }), messages: deepFreeze(messages) });
  if (report.missing.length || report.extra.length || report.typeMismatch.length) {
    console.warn(`[i18n] ${code}: ${report.missing.length} missing, ${report.extra.length} extra, ${report.typeMismatch.length} mismatched keys`, report);
  }
  emit();
  return report;
}

/** Compare a messages object with the English schema. */
export function validateLocale(messages) {
  const keys = flattenKeys(messages ?? {});
  const missing = [];
  const typeMismatch = [];
  for (const [path, kind] of EN_KEYS) {
    if (!keys.has(path)) missing.push(path);
    else if (keys.get(path) !== kind) typeMismatch.push(path);
  }
  const extra = [...keys.keys()].filter((p) => !EN_KEYS.has(p));
  return { missing, extra, typeMismatch };
}

/**
 * Identity helper for authoring a locale file with editor support:
 *   export default defineLocale({ meta: {...}, messages: {...} });
 */
export const defineLocale = (def) => def;

export function availableLocales() {
  return [...registry].map(([code, { meta }]) => ({ code, ...meta }));
}

/* ------------------------------------------------------------------------ */
/* State, persistence, subscriptions                                         */
/* ------------------------------------------------------------------------ */

let current = DEFAULT_LOCALE;
const listeners = new Set();
const pluralCache = new Map();

export const getLocale = () => current;
export const getLocaleMeta = (code = current) => registry.get(code)?.meta ?? registry.get(DEFAULT_LOCALE).meta;

/**
 * @param {string} code
 * @param {{ persist?: boolean }} [opts] Pass persist:false inside the iframe (host owns storage).
 * @returns {boolean} whether the locale changed
 */
export function setLocale(code, { persist = true } = {}) {
  const next = registry.has(code) ? code : DEFAULT_LOCALE;
  if (persist) writePreference('locale', next);
  if (next === current) return false;
  current = next;
  emit();
  return true;
}

/** Cycle to the next registered locale (sidebar Language toggle). */
export function cycleLocale(opts) {
  const codes = [...registry.keys()];
  return setLocale(codes[(codes.indexOf(current) + 1) % codes.length], opts);
}

/**
 * Host: restore the persisted locale. Unregistered codes fall back to the default,
 * so a stored secondary locale activates once its pack is registered.
 */
export function initLocale({ storage = safeStorage() } = {}) {
  const stored = readPreferences(storage).locale;
  current = registry.has(stored) ? stored : DEFAULT_LOCALE;
  emit();
  return current;
}

/** @param {(locale: string) => void} fn  @returns {() => void} unsubscribe */
export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Set `lang` and `dir` on a document root (host <html> or iframe <html>). */
export function applyLocaleToDocument(doc = globalThis.document) {
  if (!doc?.documentElement) return;
  const { dir } = getLocaleMeta();
  doc.documentElement.lang = current;
  doc.documentElement.dir = dir ?? 'ltr';
}

function emit() {
  for (const fn of listeners) {
    try { fn(current); } catch (err) { console.error('[i18n] listener failed', err); }
  }
}

/* ------------------------------------------------------------------------ */
/* Translation                                                               */
/* ------------------------------------------------------------------------ */

/**
 * Translate a key. Falls back: current locale → English → the key itself.
 * @param {string} key dot path, e.g. 'reader.layers.full.label'
 * @param {Record<string, unknown>} [params] interpolation values; `count` selects plurals
 * @returns {string}
 */
export function t(key, params) {
  return translate(current, key, params);
}

/** Translate a key whose value is a list (e.g. 'settings.advanced.privacy'). */
export function tList(key, params) {
  const value = lookup(current, key) ?? lookup('en', key);
  return Array.isArray(value) ? value.map((s) => interpolate(String(s), params)) : [];
}

/** A translator bound to a fixed locale (tests, previews, export headers). */
export function createTranslator(locale) {
  return (key, params) => translate(locale, key, params);
}

/** Locale-aware formatting helpers. */
export const format = {
  number: (n, opts) => new Intl.NumberFormat(current, opts).format(n),
  date: (d, opts = { dateStyle: 'medium' }) => new Intl.DateTimeFormat(current, opts).format(d),
  /** Seconds → "1:02:03" / "4:05" (timestamps are locale-neutral). */
  duration: (sec) => {
    const s = Math.max(0, Math.floor(sec));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const r = String(s % 60).padStart(2, '0');
    return h ? `${h}:${String(m).padStart(2, '0')}:${r}` : `${m}:${r}`;
  },
  bytes: (b) => {
    const units = ['B', 'KB', 'MB', 'GB'];
    let i = 0;
    let v = b;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return `${new Intl.NumberFormat(current, { maximumFractionDigits: i ? 1 : 0 }).format(v)} ${units[i]}`;
  },
};

function translate(locale, key, params) {
  let value = lookup(locale, key);
  if (value === undefined && locale !== 'en') value = lookup('en', key);
  if (value === undefined) {
    warnOnce(key);
    return key;
  }
  if (isPlural(value)) value = selectPlural(locale, value, params?.count);
  if (typeof value !== 'string') {
    warnOnce(key);
    return key;
  }
  return interpolate(value, params, locale);
}

function lookup(locale, key) {
  let node = registry.get(locale)?.messages;
  for (const part of key.split('.')) {
    if (node == null || typeof node !== 'object') return undefined;
    node = node[part];
  }
  return node;
}

function selectPlural(locale, forms, count) {
  const n = Number(count ?? 0);
  if (n === 0 && forms.zero) return forms.zero;
  let rules = pluralCache.get(locale);
  if (!rules) {
    rules = new Intl.PluralRules(locale);
    pluralCache.set(locale, rules);
  }
  return forms[rules.select(n)] ?? forms.other;
}

function interpolate(str, params, locale = current) {
  if (!params) return str;
  return str.replace(/\{(\w+)\}/g, (match, name) => {
    const v = params[name];
    if (v === undefined || v === null) return match;
    return typeof v === 'number' ? new Intl.NumberFormat(locale).format(v) : String(v);
  });
}

function isPlural(v) {
  return v && typeof v === 'object' && !Array.isArray(v) && 'other' in v && Object.keys(v).every((k) => PLURAL_KEYS.has(k));
}

const warned = new Set();
function warnOnce(key) {
  if (warned.has(key)) return;
  warned.add(key);
  console.warn(`[i18n] missing key: ${key}`);
}

/* ------------------------------------------------------------------------ */
/* Preferences storage (shared object with theme etc.)                       */
/* ------------------------------------------------------------------------ */

function safeStorage() {
  try { return globalThis.localStorage ?? null; } catch { return null; }
}

/** Read the shared preferences object; never throws. */
export function readPreferences(storage = safeStorage()) {
  try {
    const raw = storage?.getItem(PREFERENCES_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

/** Merge one field into the shared preferences object; never throws. */
export function writePreference(field, value, storage = safeStorage()) {
  try {
    storage?.setItem(PREFERENCES_STORAGE_KEY, JSON.stringify({ ...readPreferences(storage), [field]: value }));
  } catch {
    /* storage unavailable (private mode / quota) — keep in-memory state only */
  }
}

/* ------------------------------------------------------------------------ */
/* Utilities                                                                 */
/* ------------------------------------------------------------------------ */

/** Map of dot path → 'string' | 'list' | 'plural' for every leaf. */
function flattenKeys(obj, prefix = '', out = new Map()) {
  for (const [k, v] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${k}` : k;
    if (Array.isArray(v)) out.set(path, 'list');
    else if (isPlural(v)) out.set(path, 'plural');
    else if (v && typeof v === 'object') flattenKeys(v, path, out);
    else out.set(path, 'string');
  }
  return out;
}

function deepFreeze(obj) {
  if (obj && typeof obj === 'object' && !Object.isFrozen(obj)) {
    Object.freeze(obj);
    for (const v of Object.values(obj)) deepFreeze(v);
  }
  return obj;
}

/** Read-only English source of truth, e.g. for tooling that generates a translation template. */
export const messages = registry.get('en').messages;
