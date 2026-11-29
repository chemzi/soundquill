import {applyLocaleToDocument, readPreferences, PREFERENCES_STORAGE_KEY, setLocale, t} from './i18n/index.js';

const options = {
  theme: ['light', 'dark', 'system'],
  locale: ['zh', 'en'],
  fontSize: ['sm', 'md', 'lg'],
  width: ['narrow', 'standard', 'wide'],
  motion: ['full', 'reduced'],
};

export const defaultPreferences = Object.freeze({
  theme: 'light', locale: 'zh', fontSize: 'md', width: 'standard', motion: 'full',
});

function validPatch(value) {
  return Object.fromEntries(Object.entries(options)
    .filter(([key, values]) => values.includes(value?.[key]))
    .map(([key]) => [key, value[key]]));
}

export function createPreferences({storage, scheme, doc} = {}) {
  let saved = {...defaultPreferences, ...validPatch(readPreferences(storage))};
  let snapshot;
  const listeners = new Set();
  function publish() {
    const theme = saved.theme === 'system' ? (scheme?.matches ? 'dark' : 'light') : saved.theme;
    const next = {...saved, themePreference: saved.theme, theme};
    if (snapshot && Object.keys(next).every(key => next[key] === snapshot[key])) return;
    snapshot = Object.freeze(next);
    if (doc?.documentElement) {
      setLocale(next.locale, {persist: false});
      applyLocaleToDocument(doc);
      doc.documentElement.lang = next.locale === 'zh' ? 'zh-CN' : 'en';
      Object.assign(doc.documentElement.dataset, {theme, motion: next.motion});
      doc.title = t('app.name');
    }
    for (const listener of listeners) listener();
  }
  publish();
  scheme?.addEventListener('change', publish);
  return {
    getSnapshot: () => snapshot,
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    update(patch) {
      const next = validPatch(patch);
      if (!Object.keys(next).some(key => next[key] !== saved[key])) return;
      saved = {...saved, ...next};
      try { storage?.setItem(PREFERENCES_STORAGE_KEY, JSON.stringify(saved)); } catch { /* Use session preferences. */ }
      publish();
    },
  };
}

function localPreferencesStorage() {
  try { return globalThis.localStorage; } catch { return null; }
}

export const preferences = createPreferences({
  storage: localPreferencesStorage(),
  scheme: globalThis.matchMedia?.('(prefers-color-scheme: dark)'),
  doc: globalThis.document,
});
