// Build Vite with VITE_SOUNDQUILL_DEV_PORT matching the dedicated QA port.
// Usage: node tests/ui-134-browser.mjs <visual-check folder> <production dist> [9905]
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const [folder, dist, port = '9905'] = process.argv.slice(2);
assert.ok(folder && dist, 'Pass the visual-check folder and the isolated Vite production dist.');
const output = path.resolve(folder);
const work = await mkdtemp(path.join(tmpdir(), 'soundquill-ui-134-'));
await mkdir(output, {recursive: true});
const python = process.env.SOUNDQUILL_TEST_PYTHON ?? 'python';
const sensevoiceAudio = process.env.SOUNDQUILL_QA_SENSEVOICE_AUDIO;
assert.equal(Boolean(sensevoiceAudio), Boolean(process.env.SOUNDQUILL_QA_SENSEVOICE_CONFIG),
  'Supply both the synthetic 80-second WAV and the isolated runtime configuration for real SenseVoice QA.');
const chrome = process.env.SOUNDQUILL_QA_CHROME ?? path.join(process.env.LOCALAPPDATA,
  'ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-win64/chrome-headless-shell.exe');
const base = 'http://127.0.0.1:' + port;
const hostFrame = '.reader-app iframe';
const frame = 'document.querySelector(".reader-app iframe")?.contentDocument';
const claims = '#units [data-representation="points"] article.claim';
const topic = '.tree-branches > .branch > button.node.topic';
const leaves = 'ul.leaves > .leaf > button.node.claim';
const unusedMarkup = '.map-sub,.map-claims,.map-claim,.claim-node,.map-source,.unit-actions,#reader-source-note';

const checks = [];
const errors = [];
const values = {};
const mediaResponses = new Map();
const logs = {server: '', browser: ''};
const waiting = new Map();
let endpoint, session, socket, requestId = 0, serverReady = false, launchError, confirmation;

const server = spawn(python, ['-B', 'tests/reader_app_server.py', path.join(work, 'server'),
  port, path.resolve(dist), '--reader-134', '--unconfigured'], {windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
  env: {...process.env, PYTHONUTF8: '1', SOUNDQUILL_ASR_IDLE_TIMEOUT_S: '2'}});
const browser = spawn(chrome, ['--headless', '--disable-gpu', '--remote-debugging-port=0',
  '--user-data-dir=' + path.join(work, 'profile'), '--disable-background-networking',
  '--disable-component-update', '--no-first-run', '--disable-extensions',
  '--host-resolver-rules=MAP * 127.0.0.1, EXCLUDE localhost', 'about:blank'],
{windowsHide: true, stdio: ['ignore', 'ignore', 'pipe']});
for (const [name, process] of Object.entries({server, browser})) {
  process.on('error', error => { launchError = error; });
  process.stderr.on('data', chunk => { logs[name] += chunk; });
}
server.stdout.on('data', chunk => { serverReady ||= String(chunk).includes('Owned application QA server'); });
browser.stderr.on('data', () => {
  endpoint ??= logs.browser.match(/DevTools listening on (ws:\/\/[^\s]+)/)?.[1];
});

async function until(name, probe, milliseconds = 25000) {
  const deadline = Date.now() + milliseconds;
  while (Date.now() < deadline) {
    if (launchError) throw launchError;
    const result = await probe();
    if (result) return result;
    await delay(70);
  }
  throw Error('Timed out: ' + name);
}

function send(method, params = {}, target = session) {
  return new Promise((resolve, reject) => {
    const id = ++requestId;
    const timeout = setTimeout(() => {
      waiting.delete(id);
      reject(Error('DevTools timed out: ' + method));
    }, 15000);
    waiting.set(id, {resolve, reject, timeout});
    socket.send(JSON.stringify({id, method, params, ...(target ? {sessionId: target} : {})}));
  });
}

async function evaluate(expression) {
  const value = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
  if (value.exceptionDetails) throw Error(value.exceptionDetails.exception?.description ?? value.exceptionDetails.text);
  return value.result.value;
}

function dom(fn, args = [], doc = frame) {
  return evaluate(`(${fn})(${doc}, ...${JSON.stringify(args)})`);
}

function shown(selector, doc = frame) {
  return dom((d, selector) => Boolean(d?.querySelector(selector)?.checkVisibility({visibilityProperty:true})), [selector], doc);
}

function count(selector, doc = frame) {
  return dom((d, selector) => d?.querySelectorAll(selector).length ?? 0, [selector], doc);
}

function pointerPoint(selector, doc = frame, index = 0) {
  return dom((d, selector, index) => {
    const element = d.querySelectorAll(selector)[index];
    if (!element?.checkVisibility({visibilityProperty:true})) throw Error('Hidden button: ' + selector);
    element.scrollIntoView({block:'nearest', inline:'nearest', behavior:'instant'});
    const r = element.getBoundingClientRect();
    const f = d.defaultView.frameElement?.getBoundingClientRect();
    return {x:(f?.left ?? 0) + r.left + r.width / 2, y:(f?.top ?? 0) + r.top + r.height / 2};
  }, [selector, index], doc);
}

async function activatePointer(point) {
  await send('Input.dispatchMouseEvent', {type:'mousePressed', button:'left', clickCount:1, ...point});
  await send('Input.dispatchMouseEvent', {type:'mouseReleased', button:'left', clickCount:1, ...point});
}

async function click(selector, doc = frame, index = 0) {
  const point = await pointerPoint(selector, doc, index);
  await send('Input.dispatchMouseEvent', {type:'mouseMoved', ...point});
  await activatePointer(point);
}

async function press(selector, key = 'Enter', index = 0, doc = frame) {
  await dom((d, selector, index) => d.querySelectorAll(selector)[index].focus(), [selector, index], doc);
  const windowsVirtualKeyCode = key === 'Escape' ? 27 : 13;
  await send('Input.dispatchKeyEvent', {type:'keyDown', key, code:key, windowsVirtualKeyCode,
    ...(key === 'Enter' ? {text:'\r', unmodifiedText:'\r'} : {})});
  await send('Input.dispatchKeyEvent', {type:'keyUp', key, code:key, windowsVirtualKeyCode});
}

async function typeInto(selector, text) {
  await dom((d, selector) => {
    const field = d.querySelector(selector);
    field.focus(); field.select();
  }, [selector], 'document');
  await send('Input.insertText', {text});
}

const drawer = '.question-drawer';
const askBody = `${drawer} #qa-panel`;
const firstAnswer = `${askBody} .qa-item[data-state="completed"] .qa-answer`;
const settingsDialog = 'dialog.settings-modal[open]';
const settingsClose = `${settingsDialog} > header button`;
const setup = `${askBody} .qa-notice button`;
const suggestion = `${askBody} .drawer-suggestions button`;
const textarea = `${drawer} .composer textarea`;

async function openAsk(ready = true) {
  await click('#host-questions');
  await until('visible Ask drawer', () => shown(`${drawer}[data-open="true"]`, 'document'));
  await until('Ask panel visible', () => shown(askBody, 'document'));
  if (ready) await until('ready composer', () => shown(`${textarea}:enabled`, 'document'));
}

async function saveAskSettings() {
  await click('.settings-modal button[form=analysis-settings-form]', 'document');
  await until('local settings save complete', () => dom(d => d.querySelector('#analysis-settings-form').getAttribute('aria-busy') === 'false'
    && d.querySelector('#s-key')?.value === '', [], 'document'));
  await click(settingsClose, 'document');
}

async function cleanAsk() {
  const old = '.role-section,.role-selector,.summary-length-control,input[type=range],.analysis-more,.knowledge-pane,.understanding-view,.source-details,.answer > small';
  assert.equal(await count(`${drawer} :is(${old})`, 'document'), 0);
  assert.ok(await dom((d, selector) => {
    const panel = d.querySelector(selector);
    return panel.scrollWidth <= panel.clientWidth;
  }, [askBody], 'document'));
  await noOverflow();
}

async function savedQA(projectName) {
  return evaluate(`(async () => {
    const bootstrap = await fetch('/api/session',{method:'POST',headers:{'X-SoundQuill-Bootstrap':'1'}});
    const {capability} = await bootstrap.json();
    async function get(route) {
      const response = await fetch(route,{headers:{'X-SoundQuill-Session':capability}});
      if (!response.ok) throw Error('Local QA readback failed: ' + response.status);
      return response.json();
    }
    const project = (await get('/api/jobs')).find(job=>job.name===${JSON.stringify(projectName)});
    const base = '/api/jobs/'+project.id+'/chat/sessions';
    const sessions = await get(base);
    return get(base+'/'+sessions.at(-1).id+'/turns');
  })()`);
}

async function screenshot(name) {
  await evaluate(`Promise.all([document.fonts.ready, ${frame}?.fonts.ready])
    .then(() => new Promise(resolve => requestAnimationFrame(() => resolve(true))))`);
  const {data} = await send('Page.captureScreenshot', {format:'png'});
  const png = Buffer.from(data, 'base64');
  assert.equal(png.readUInt32BE(16), 1180);
  assert.equal(png.readUInt32BE(20), 790);
  await writeFile(path.join(name === 'failure' ? work : output, name + '.png'), png);
}

async function checkModelPanel(title, width) {
  const selector = `${settingsDialog} .model-setup`;
  await until('visible speech-model setup', () => dom((d, selector, title) => {
    const panel = d.querySelector(selector);
    return panel?.querySelector('summary')?.textContent === title && panel.querySelectorAll('section').length === 2;
  }, [selector, title], 'document'));
  if (sensevoiceAudio) return;
  const consent = `${selector} section:first-of-type input[type=checkbox]`;
  const download = `${selector} section:first-of-type button.select`;
  assert.ok(await shown(consent, 'document'));
  assert.ok(await shown(`${download}:disabled`, 'document'));
  await click(consent, 'document');
  assert.ok(await shown(`${download}:enabled`, 'document'));
  await click(consent, 'document');
  assert.ok(await shown(`${download}:disabled`, 'document'));
  for (const w of [1180, width]) {
    await send('Emulation.setDeviceMetricsOverride', {width:w, height:790, deviceScaleFactor:1, mobile:false});
    for (const metric of await dom((d, selector) => [selector, `${selector} .details-body`, 'dialog.settings-modal'].map(s => {
      const el = d.querySelector(s);
      return [s, el.scrollWidth, el.clientWidth];
    }), [selector], 'document')) assert.equal(metric[1], metric[2], metric[0]);
    await noOverflow();
  }
  await send('Emulation.setDeviceMetricsOverride', {width:1180, height:790, deviceScaleFactor:1, mobile:false});
  await dom((d, s) => d.querySelector(s).scrollIntoView({block:'start'}), [selector], 'document');
}

async function noOverflow(tree = false) {
  const edges = {host:await dom((d) => ({
    client:d.documentElement.clientWidth, scroll:d.documentElement.scrollWidth,
  }), [], 'document')};
  if (await shown(hostFrame, 'document')) {
    edges.reader = await dom((d) => ({client:d.documentElement.clientWidth, scroll:d.documentElement.scrollWidth}));
  }
  if (tree) {
    edges.tree = await dom((d) => {
      const scroller = d.querySelector('#map-tree');
      return {client:scroller.clientWidth, scroll:scroller.scrollWidth};
    });
  }
  for (const [name, {client, scroll}] of Object.entries(edges)) {
    assert.ok(client > 0 && scroll <= client, `${name} horizontal overflow: ${scroll}/${client}`);
  }
  return edges;
}

async function openProject(name) {
  if (await shown(hostFrame, 'document') && !await shown('.library-sidebar', 'document')) await click('#host-files');
  const file = '.recent-file-main[title=' + JSON.stringify(name) + ']';
  await until('fixture in local library: ' + name, () => shown(file, 'document'));
  await click(file, 'document');
  await until('reader mounted: ' + name, () => dom((d, name) =>
    d?.querySelector('#doc-title')?.textContent.includes(name), [name]));
}

async function openMap() {
  await click('#level-topics');
  await until('visible map and settled transition', () => dom(d => d?.querySelector('#map-toolbar')?.checkVisibility()
    && d.body.dataset.topicMotion !== 'running'));
}

const library = '.library-sidebar';
const collapseLibrary = '.library-sidebar .brand button';
const revealLibrary = '.sidebar-reveal';

async function setLibraryShortcut() {
  const slash = {key:'\\', code:'Backslash', windowsVirtualKeyCode:220, modifiers:2};
  await send('Input.dispatchKeyEvent', {type:'keyDown', ...slash});
  await send('Input.dispatchKeyEvent', {type:'keyUp', ...slash});
}

async function checkCollapsedWorkspace(selectors, heading) {
  assert.equal(await shown(library, 'document'), false);
  assert.equal(await dom(d => d.querySelector('.workspace-main').clientWidth, [], 'document'), 1180);
  for (const selector of [...selectors, revealLibrary]) {
    assert.ok(await shown(selector, 'document'), selector);
  }
  const unobstructed = await dom((d, reveal, heading) => {
    const a = d.querySelector(reveal).getBoundingClientRect();
    const b = d.querySelector(heading).getBoundingClientRect();
    return a.width > 0 && a.left >= 0 && a.top >= 0 && (a.right <= b.left || a.bottom <= b.top);
  }, [revealLibrary, heading], 'document');
  assert.ok(unobstructed, 'The library button must not cover the heading');
}

function focused(selector, doc = 'document') {
  return dom((d, selector) => Boolean(d?.activeElement?.matches(selector)), [selector], doc);
}

try {
  await until('Chrome and the owned fixture server', () => {
    if (server.exitCode !== null || browser.exitCode !== null) {
      throw Error('A QA process exited during startup. ' + logs.server);
    }
    return endpoint && serverReady;
  });
  const audioProject = await readFile(path.join(work, 'server/project-id.txt'), 'utf8');
  socket = new WebSocket(endpoint);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  socket.onmessage = event => {
    const value = JSON.parse(event.data);
    const {id, method, params} = value;
    if (id) {
      const pending = waiting.get(id);
      if (!pending) return;
      waiting.delete(id);
      clearTimeout(pending.timeout);
      if (value.error) pending.reject(Error(JSON.stringify(value.error)));
      else pending.resolve(value.result);
    } else if (method === 'Runtime.exceptionThrown') {
      errors.push(params.exceptionDetails.exception?.description ?? params.exceptionDetails.text);
    } else if (method === 'Runtime.consoleAPICalled' && params.type === 'error') {
      errors.push(params.args.map(arg => arg.value ?? arg.description).join(' '));
    } else if (method === 'Log.entryAdded' && params.entry.level === 'error') {
      errors.push(params.entry.text);
    } else if (method === 'Page.javascriptDialogOpening') {
      confirmation = params;
    } else if (method === 'Network.responseReceived' && params.type === 'Media') {
      const url = new URL(params.response.url);
      if (url.origin === base) mediaResponses.set(url.pathname, params.response.status);
    }
  };
  const {targetId} = await send('Target.createTarget', {url:'about:blank'}, null);
  session = (await send('Target.attachToTarget', {targetId, flatten:true}, null)).sessionId;
  for (const domain of ['Page', 'Runtime', 'Log', 'Network']) await send(domain + '.enable');
  await send('Emulation.setDeviceMetricsOverride', {width:1180, height:790, deviceScaleFactor:1, mobile:false});
  await send('Page.navigate', {url:base});
  await until('light Chinese home and local library', () => dom(d => d.documentElement?.dataset.theme === 'light'
    && d.documentElement.lang === 'zh-CN' && d.querySelector('.intake-stage .drop')?.checkVisibility()
    && d.querySelectorAll('.recent-file-main').length === 7, [], 'document'));
  const theme = '.sidebar-footer .icon-btn:not(.lang-toggle)';
  assert.ok(await shown(`${theme} svg.i`, 'document'));
  assert.ok(await shown('.settings-trigger svg.i', 'document'));
  assert.ok(await dom((d, theme) => [theme, '.settings-trigger', '.library-sidebar .new'].every(selector => {
    const use = d.querySelector(selector + ' svg.i use');
    return use?.getAttribute('href')?.startsWith('#i-') && d.querySelector(use.getAttribute('href'))?.localName === 'symbol';
  }), [theme], 'document'));
  assert.equal(await count('dialog[open],.import-kind,.app-toolbar', 'document'), 0);
  await noOverflow();
  await screenshot('01-home-light');
  await click(collapseLibrary, 'document');
  await until('home library collapsed', async () => !await shown(library, 'document'));
  await checkCollapsedWorkspace(['.intake-stage .drop'], '.intake-stage h1');
  assert.ok(await focused(revealLibrary));
  await screenshot('07-home-sidebar-collapsed');
  await click(revealLibrary, 'document');
  await until('home library restored', () => shown(library, 'document'));
  assert.ok(await focused(collapseLibrary));
  await setLibraryShortcut();
  await until('home shortcut collapsed and focused', () => focused(revealLibrary));
  await setLibraryShortcut();
  await until('home shortcut expanded and focused', () => focused(collapseLibrary));
  await click(theme, 'document');
  await until('dark home', () => evaluate('document.documentElement.dataset.theme === "dark"'));
  await dom(d => {
    const drop = d.querySelector('.intake-stage .drop');
    d.defaultView.getComputedStyle(drop).backgroundColor;
    return Promise.allSettled(drop.getAnimations().map(item => item.finished));
  }, [], 'document');
  await noOverflow();
  await screenshot('02-home-dark');
  await click(theme, 'document');
  await until('light home restored', () => evaluate('document.documentElement.dataset.theme === "light"'));
  await click('.settings-trigger', 'document');
  await until('actual settings dialog', () => shown('dialog.settings-modal[open]', 'document'));
  await dom(d => Promise.allSettled(d.querySelector('dialog.settings-modal').getAnimations().map(item => item.finished)), [], 'document');
  assert.ok(await shown('.settings-modal header svg.i', 'document'));
  assert.ok(await shown('.settings-modal input[type=password]', 'document'));
  await checkModelPanel('语音模型', 780);
  if (!sensevoiceAudio) await screenshot('08-settings-models-light');
  await click('.settings-modal > header button', 'document');
  assert.equal((await fetch(`${base}/api/models`)).status,401);
  checks.push('Local session gates model routes, Chinese consent gates the download button, zero model-panel overflow at 780px and 1180px');
  checks.push('1180×790 Chinese light and dark home, actual settings, visible inline SVG icons');

  if (sensevoiceAudio) {
    const input = '.intake-stage input[type=file]';
    const {root} = await send('DOM.getDocument');
    const {nodeId} = await send('DOM.querySelector', {nodeId:root.nodeId, selector:input});
    await send('DOM.setFileInputFiles', {nodeId, files:[path.resolve(sensevoiceAudio)]});
    const option = '.media-options option[value=sensevoice]';
    await until('SenseVoice intake option', async () => await count(option, 'document'));
    assert.equal(await dom((d, s) => d.querySelector(s).textContent, [option], 'document'), '极速转写与字幕 · SenseVoice（默认）');
    await dom(d => {
      const select = d.querySelector('.media-options select');
      select.value = 'sensevoice';
      select.dispatchEvent(new Event('change', {bubbles:true}));
    }, [], 'document');
    await until('isolated CUDA runtime is ready', () => shown('.intake-actions .primary:enabled', 'document'));
    await click('.intake-actions .primary', 'document');
    await until('processing document visible', () => shown('.processing-document', 'document'));
    await until('SenseVoice automatically opens a visible full source', () => shown('[data-representation=full] [data-play-sentence]'), 90000);
    for (const layer of ['concise','full','keys','points','topics']) assert.ok(await shown('#level-' + layer));
    await screenshot('sensevoice-reader');
    const capsule = '[data-representation=full] [data-play-sentence]';
    await click(capsule);
    await until('SenseVoice source sentence seeks and plays the 80-second media', () => dom(d => {
      const player = d.querySelector('.evidence-player video');
      return player?.duration === 80 && !player.paused && player.currentTime > 0;
    }, [], 'document'));
    await click('.evidence-player header button', 'document');
    await openAsk(false);
    await until('Ask is accessible without connecting to an AI service', () => shown(setup, 'document'));
    await click(`${drawer} > header button`, 'document');
    await click('#host-files');
    await until('SenseVoice file details available', () => shown('.file-details > summary', 'document'));
    await click('.file-details > summary', 'document');
    await click('.exports details > summary', 'document');
    const downloads = path.join(output, 'sensevoice-exports');
    await mkdir(downloads, {recursive:true});
    await send('Browser.setDownloadBehavior', {behavior:'allow', downloadPath:downloads}, null);
    const stem = path.parse(sensevoiceAudio).name;
    for (const ext of ['txt','srt','vtt','json']) {
      const selector = ext === 'json' ? '.exports details > button:first-of-type' :
        `.exports > button:nth-of-type(${['txt','srt','vtt'].indexOf(ext) + 1})`;
      const name = stem + (['srt','vtt'].includes(ext) ? '-按句字幕' : '') + '.' + ext;
      await until('enabled ' + ext + ' export', () => shown(selector + ':enabled', 'document'));
      await click(selector, 'document');
      const content = await until('download ' + name, () => readFile(path.join(downloads, name), 'utf8').catch(error => {
        if (error.code !== 'ENOENT') throw error;
        return false;
      }));
      if (ext === 'vtt') assert.match(content, /^WEBVTT\b/);
      if (ext === 'srt') assert.match(content, /00:00:\d\d,\d{3} --> /);
      if (ext === 'json') {
        const transcript = JSON.parse(content);
        assert.equal(transcript.engine.provider, 'sensevoice');
        assert.equal(transcript.timestamp_source, 'sensevoice-local-ctc-forced-alignment');
        assert.equal(transcript.duration, 80);
        assert.ok(transcript.segments.length && transcript.words.length);
        values.sensevoice = {serverData:path.join(work, 'server/data'), downloads, duration:transcript.duration,
          segments:transcript.segments.length, words:transcript.words.length, engine:transcript.engine};
      }
    }
    checks.push('Real SenseVoice CUDA upload, automatic full Reader, sentence playback, local Ask, and four Chromium downloads');
    await send('Page.navigate', {url:base});
  }

  const longJobStart = performance.now();
  await openProject('long-public-fixture.mp4');
  await until('long historical job displays full source', () => dom(d => {
    const source = d?.querySelector('[data-representation=full]');
    return source?.checkVisibility() && source.innerText.includes('The synthetic observer');
  }));
  await openAsk(false);
  await until('long historical job opens Ask without a paid service', () => shown(setup, 'document'));
  await click(`${drawer} > header button`, 'document');
  values.longHistory = {openAndAskMs:Math.round(performance.now() - longJobStart)};
  assert.equal(await count('.workspace-main > .alert', 'document'), 0);
  checks.push('Legacy 4.4-hour history opens visible full source and Ask through compact status reads');

  await openProject('河岸花园的四季观察.wav');
  await click('#host-files');
  await until('reading drawer opened and focused', () => focused(collapseLibrary));
  assert.ok(await shown(hostFrame, 'document'));
  await setLibraryShortcut();
  await until('reader files button refocused', () => focused('#host-files', frame));
  assert.equal(await shown(library, 'document'), false);
  await setLibraryShortcut();
  await until('shortcut inside the reader opened the library', () => focused(collapseLibrary));
  await click(collapseLibrary, 'document');
  await until('close button restored reading focus', () => focused('#host-files', frame));
  checks.push('Collapsed home is 1180px wide with visible drop and reopen controls, and library buttons plus Ctrl+Backslash keep focus in home and reader');
  await openAsk(false);
  await until('unconfigured Ask notice with settings action', () => shown(setup, 'document'));
  assert.equal(await count(`${suggestion}:disabled`, 'document'), 3);
  assert.ok(await shown(`${textarea}:disabled`, 'document'));
  await click(setup, 'document');
  await until('Ask opens real AI settings', () => shown(settingsDialog, 'document'));
  await until('settings editable', () => shown('#s-key:required', 'document'));
  await typeInto('#s-url', 'https://fixture.invalid/v1');
  await typeInto('#s-model', 'synthetic-local');
  await typeInto('#s-key', 'synthetic-test-only');
  await click('input[name=allow_text_upload]', 'document');
  await saveAskSettings();
  await until('configured but sending disabled', () => dom((d, selector) => d.querySelector(selector)?.textContent.includes('开启文字发送'), [`${askBody} .qa-notice`], 'document'));
  assert.equal(await count(`${suggestion}:disabled`, 'document'), 3);
  await click(setup, 'document');
  await until('existing in-memory key and unchecked consent', () => shown('#s-key:not([required])', 'document'));
  assert.equal(await dom(d => d.querySelector('input[name=allow_text_upload]').checked, [], 'document'), false);
  await click('input[name=allow_text_upload]', 'document');
  await saveAskSettings();
  await until('approved Ask suggestions', () => shown(`${suggestion}:enabled`, 'document'));
  await click(`${drawer} > header button`, 'document');
  checks.push('Ask opens actual settings from both unavailable states and enables suggestions after text consent');
  await until('valid analysis completed', () => dom(d => d?.querySelector('#open-analysis')?.dataset.state === 'done'));
  await click('#level-points');
  await until('points shown after the reading transition', () => dom((d, selector) =>
    d.body.dataset.motion !== 'running' && d.querySelector(selector)?.checkVisibility({visibilityProperty:true}),
  [`${claims}:first-child`]));
  assert.equal(await count(claims), 9);
  assert.ok(await shown('#host-files svg.i'));
  assert.equal(await count(unusedMarkup), 0);
  const firstPoint = claims + ':first-child';
  const capsules = firstPoint + ' button.citation';
  const disclosure = firstPoint + ' .citation-more > summary';
  await dom(d => d.defaultView.scrollTo({top:0, behavior:'instant'}));
  assert.ok(await dom((d, selector) => {
    const text = d.querySelector(selector).getBoundingClientRect();
    return text.width > 200 && text.top >= d.querySelector('header.bar').getBoundingClientRect().bottom - 1
      && text.bottom <= d.defaultView.innerHeight;
  }, [firstPoint + ' .point-body']), 'The first point uses the reading column and is fully visible');
  const labels = () => dom((d, selector) => [...d.querySelectorAll(selector)]
    .filter(el => el.getClientRects().length && el.checkVisibility() && !el.closest('details:not([open])'))
    .map(el => el.textContent.trim()), [capsules]);
  const defaultLabels = await labels();
  assert.equal(defaultLabels.length, 2);
  assert.match(defaultLabels[0], /(?:^|:)12\s*[–—-]\s*(?:\d{1,2}:)?34$/);
  assert.match(defaultLabels[1], /(?:^|:)56\s*[–—-]\s*(?:\d{1,2}:)?59$/);
  assert.equal(await dom((d, selector) => d.querySelector(selector).textContent.trim(), [disclosure]), '+1');
  assert.equal(await count(firstPoint + ' .citation-origin'), 1);
  await noOverflow();
  await screenshot('03-reader-points');
  await press(disclosure);
  await until('keyboard exposes third time range', async () => (await labels()).length === 3);
  assert.deepEqual((await labels()).slice(0, 2), defaultLabels);
  await press(disclosure);
  await until('additional citations collapsed', async () => (await labels()).length === 2);

  await evaluate(`(() => {
    window.qaPlayback = [];
    for (const type of ['loadedmetadata','seeked','playing']) document.addEventListener(type, e => {
      if (e.target.matches('.evidence-player video')) window.qaPlayback.push([type,e.target.currentTime]);
    }, true);
  })()`);
  await click(capsules, frame, 0);
  await until('owned media loaded, seeked to 12 seconds, and playing', () => evaluate(`(() => {
    const player = document.querySelector('.evidence-player video');
    return player?.readyState >= 2 && !player.paused && !player.seeking && player.currentTime >= 12.12
      && window.qaPlayback.some(([event,time]) => event === 'seeked' && Math.abs(time - 12) < .25);
  })()`));
  values.playback = await evaluate(`(() => {
    const player = document.querySelector('.evidence-player video');
    const url = new URL(player.currentSrc);
    const range = document.querySelector('.evidence-player time');
    return {duration:player.duration,currentTime:player.currentTime,mediaOrigin:url.origin,
      mediaPath:url.pathname,events:window.qaPlayback,
      endpoint:range.title,label:range.innerText};
  })()`);
  assert.equal(values.playback.duration, 900);
  assert.equal(values.playback.mediaOrigin, base);
  assert.equal(values.playback.mediaPath, `/api/jobs/${audioProject}/media`);
  assert.ok(values.playback.events.some(([event,time]) => event === 'playing' && time >= 12 && time < 12.5));
  assert.match(values.playback.endpoint, /12\.0\s*[–—-]\s*34\.0/);
  assert.match(values.playback.label, /(?:^|:)12\s*[–—-]\s*(?:\d{1,2}:)?34$/);
  await click('.evidence-player header button', 'document');
  await until('player closes and source capsule regains focus', () => dom((d, selector) =>
    d?.activeElement === d?.querySelector(selector), [capsules]));
  await click(firstPoint + ' .citation-origin');
  await until('text jump highlights the first timed source sentence', () => dom(d =>
    [...d.querySelectorAll('mark')].some(el => el.checkVisibility() && el.textContent.includes('记录水位变化时'))));
  checks.push('Nine points, grouped timestamps, keyboard +1, verified media metadata, endpoint, auto seek/start, and original-text highlight');

  await click('#level-keys');
  await until('the visible key excerpt has a citation', () => shown('.key-excerpt .citation'));
  assert.ok(await dom(d => [...d.querySelectorAll('.key-excerpt')].every(el => el.querySelectorAll('.citation').length === 1)));
  await click('#open-more');
  await click('#open-quotes');
  await until('the quote drawer has a visible sourced quote', () => shown('#drawer .evidence-quote .citation'));
  assert.ok(await dom(d => [...d.querySelectorAll('#drawer .evidence-quote')]
    .every(el => el.querySelector('blockquote') && el.querySelectorAll('.citation').length === 1)));
  await click('#close-drawer');
  checks.push('Key excerpts and the quote drawer use the same single citation capsule per source excerpt');

  await openMap();
  await click('#map-design-a');
  await until('tree nodes visible', () => shown(leaves));
  assert.equal(await count('.tree-root .node.root'), 1);
  assert.equal(await count(topic), 1);
  assert.equal(await count(leaves), 9);
  assert.equal(await count(unusedMarkup), 0);
  values.treeWidths = await noOverflow(true);
  values.treeGeometry = await dom((d, topic, leaves) => {
    const scroller = d.querySelector('#map-tree');
    const clip = scroller.getBoundingClientRect();
    const w = d.defaultView;
    const rect = el => {
      const r = el.getBoundingClientRect();
      return {left:r.left, right:r.right, top:r.top, bottom:r.bottom,
        visible:el.checkVisibility({visibilityProperty:true}) && r.width > 0 && r.height > 0
          && r.left >= clip.left && r.right <= clip.right && r.top >= clip.top && r.bottom <= clip.bottom
          && r.right <= w.innerWidth && r.bottom <= w.innerHeight};
    };
    const root = d.querySelector('.tree-root .node.root');
    const branch = d.querySelector(topic);
    const row = d.querySelector('ul.leaves > .leaf');
    return {root:rect(root), topic:rect(branch), leaves:[...d.querySelectorAll(leaves)].map(rect),
      rootFill:w.getComputedStyle(root).backgroundColor, stripe:w.getComputedStyle(branch,'::before').width,
      tick:w.getComputedStyle(row,'::before').borderTopWidth, stem:w.getComputedStyle(row,'::after').borderLeftWidth};
  }, [topic, leaves]);
  const geometry = values.treeGeometry;
  assert.ok([geometry.root, geometry.topic, ...geometry.leaves].every(rect => rect.visible),
    'Every tree node is inside the visible, unclipped scroller at 1180×790');
  assert.ok(geometry.root.right < geometry.topic.left && geometry.topic.right < geometry.leaves[0].left);
  assert.ok(geometry.leaves.every((rect, i) => i === 0 || rect.top >= geometry.leaves[i - 1].bottom));
  assert.equal(geometry.stripe, '3px');
  assert.equal(geometry.tick, '1px');
  assert.equal(geometry.stem, '1px');
  assert.match(geometry.rootFill, /^rgb\((?:[0-6]?\d), (?:[0-6]?\d), (?:[0-6]?\d)\)$/);
  await press(topic);
  await until('topic collapses by keyboard', async () => !await shown(leaves));
  await click(topic);
  await until('topic expands by pointer', () => shown(leaves));
  await dom((d, selector) => d.querySelector(selector).focus(), [leaves]);
  await until('leaf displays source and timestamp on focus', () => dom(d => {
    const note = d?.querySelector('#map-source-note');
    return note?.checkVisibility() && note.querySelector('q')?.textContent.includes('记录水位变化时')
      && /(?:^|:)12/.test(note.querySelector('.ts')?.textContent);
  }));
  await dom((d, selector) => d.querySelector(selector).blur(), [leaves]);
  await until('preview hides when focus leaves', async () => !await shown('#map-source-note'));
  const leaf = await dom((d, selector) => {
    const button = d.querySelectorAll(selector)[3];
    return {id:button.id, title:button.querySelector('.label')?.textContent ?? button.textContent.trim(),
      scrollTop:d.querySelector('#map-tree').scrollTop};
  }, [leaves]);
  const beforeHover = await pointerPoint(leaves, frame, 3);
  await send('Input.dispatchMouseEvent', {type:'mouseMoved', ...beforeHover});
  await until('pointer previews the same leaf it entered', () => dom((d, title) =>
    d.querySelector('#map-source-note')?.checkVisibility({visibilityProperty:true})
      && d.querySelector('#map-source-note q').textContent.includes(title), [leaf.title]));
  const afterHover = await pointerPoint(leaves, frame, 3);
  assert.ok(Math.abs(beforeHover.y - afterHover.y) < 2 && Math.abs(beforeHover.x - afterHover.x) < 2,
    'Opening the source preview keeps the hovered button under the pointer');
  await screenshot('04-reader-map-tree');
  await activatePointer(beforeHover);
  await until('selected map leaf jumps to its visible point', () => dom((d, selector, title) => {
    const el = d.querySelector(selector + '.selected');
    const rect = el?.getBoundingClientRect();
    return Boolean(el?.checkVisibility({visibilityProperty:true}) && el.textContent.includes(title)
      && rect.top < d.defaultView.innerHeight && rect.bottom > 0 && d.body.dataset.topicMotion !== 'running');
  }, [claims, leaf.title]));
  await click('#back');
  await until('map return restores leaf focus', () => dom((d, id) =>
    d.body.dataset.view === 'map' && d.activeElement.id === id && d.body.dataset.topicMotion !== 'running', [leaf.id]));
  assert.ok(Math.abs(await dom(d => d.querySelector('#map-tree').scrollTop) - leaf.scrollTop) <= 2);
  checks.push('Horizontal tree geometry, zero horizontal overflow, keyboard collapse, focused source preview, visible point and focus-restoring return');

  await openProject('花园观察记录合集.txt');
  await until('multi-topic analysis completed', () => dom(d => d?.querySelector('#open-analysis')?.dataset.state === 'done'));
  await openMap();
  await click('#map-design-b');
  const cards = '.map-cards > .map-card';
  await until('multiple rendered deck cards', () => dom((d, selector) =>
    [...d.querySelectorAll(selector)].filter(el => el.checkVisibility()).length >= 2, [cards]));
  values.cardGeometry = await dom((d, selector) => {
    return [...d.querySelectorAll(selector)].filter(el => el.checkVisibility()).map(el => {
      const {left, top} = el.getBoundingClientRect();
      return {left, top};
    });
  }, [cards]);
  assert.ok(values.cardGeometry[0].left < values.cardGeometry[1].left);
  assert.ok(Math.abs(values.cardGeometry[0].top - values.cardGeometry[1].top) < 2, 'Cards are in one row');
  await noOverflow(true);
  const cardButton = cards + ':nth-child(2) button.node.claim';
  const cardTopicId = await dom((d, selector) =>
    d.querySelector(selector).closest('[data-map-topic]').dataset.mapTopic, [cardButton]);
  await click(cardButton, frame, 0);
  await until('card can jump to a visible point', () => shown(claims + '.selected'));
  const selected = claims + '.selected';
  assert.equal(await count(selected + ' .citation'), 1);
  assert.equal(await dom((d, selector) => d.querySelector(selector).textContent.trim(),
    [selected + ' .citation']), '原文');
  await click('#back');
  await until('second card is current on return', () => dom((d, id) =>
    d.querySelector('.map-card.is-current')?.dataset.mapTopic === id && d.body.dataset.topicMotion !== 'running', [cardTopicId]));
  await click('#map-design-a');
  const currentTopic = topic + '[aria-current="true"]';
  await until('second topic is current in the tree', () => shown(currentTopic + '[aria-expanded="true"]'));
  await press(currentTopic);
  await until('current second topic collapses', () => shown(currentTopic + '[aria-expanded="false"]'));
  await click('#map-design-b');
  await until('collapsed second topic is retained in card layout', () => dom((d, id) =>
    d.querySelector('.map-card.is-current')?.dataset.mapTopic === id, [cardTopicId]));
  await click('#map-design-a');
  await until('tree restores the same collapsed second topic', () => dom((d, selector, id) =>
    d.querySelector(selector + '[aria-expanded="false"]')?.closest('[data-map-topic]').dataset.mapTopic === id,
  [currentTopic, cardTopicId]));
  checks.push('Multi-topic card columns, click-to-point, collapsed topic preserved across layouts, and one original-text capsule for untimed material');

  await openProject('损坏音轨的字幕核对.wav');
  await until('timed subtitle analysis completed', () => dom(d => d?.querySelector('#open-analysis')?.dataset.state === 'done'));
  await click('#level-points');
  const playBroken = firstPoint + ' button.citation[data-play-sentence]';
  await until('timed active capsule for the existing WAV file', () => shown(playBroken));
  const timedLabel = await dom((d, selector) => d.querySelector(selector).textContent.trim(), [playBroken]);
  assert.equal(timedLabel, '0:12–0:34');
  await dom(d => {
    d.defaultView.qaDecodeFailures = [];
    d.addEventListener('error', event => {
      const player = event.target;
      if (!player.matches?.('.evidence-player video') || !player.error) return;
      const media = new URL(player.currentSrc || player.src);
      d.defaultView.qaDecodeFailures.push({code:player.error.code, path:media.pathname, origin:media.origin});
    }, true);
  }, [], 'document');
  const brokenSourceVisible = () => dom(d => d.body.dataset.level === 'full'
    && d.activeElement.matches('mark.source-selection')
    && d.activeElement.textContent.includes('这条合成字幕可单独核对内容'));
  await click(playBroken);
  await until('unplayable media opens and focuses the matching subtitle source', brokenSourceVisible);
  assert.ok(!await shown('.evidence-player', 'document'));
  const [failure] = await evaluate('window.qaDecodeFailures');
  assert.ok(failure && [3, 4].includes(failure.code), 'Chromium rejected the synthetic WAV');
  assert.equal(failure.origin, base);
  assert.match(failure.path, /^\/api\/jobs\/[a-f0-9]{32}\/media$/);
  assert.notEqual(failure.path, values.playback.mediaPath);
  assert.ok([200, 206].includes(mediaResponses.get(failure.path)), 'The local media endpoint served the file');

  await click('#level-points');
  const locator = firstPoint + ' button.citation[data-locate-sentence]';
  await until('capsule changes to a direct source locator', () => shown(locator));
  assert.equal(await count(playBroken), 0);
  assert.equal(await dom((d, selector) => d.querySelector(selector).textContent.trim(), [locator]), timedLabel);
  await click(locator);
  await until('retained timed label directly locates and focuses the original', brokenSourceVisible);
  assert.equal(await evaluate('window.qaDecodeFailures.length'), 1);
  assert.ok(!await shown('.evidence-player', 'document'));
  values.unplayableMedia = {...failure, httpStatus:mediaResponses.get(failure.path), timedLabel};
  checks.push('A served but undecodable WAV falls back to its highlighted subtitle, and its timed capsule subsequently locates source directly');

  for (const [name, reason] of [
    ['服务失败验收.txt', /HTTP 503/],
    ['篇幅失败验收.txt', /90(?:\.0+)?%[^。]*85%/],
  ]) {
    await openProject(name);
    await until('analysis ends with a specific failure: ' + name, () =>
      dom(d => d?.querySelector('#open-analysis')?.dataset.state === 'failed'));
    await press('#open-analysis');
    await until('keyboard opens the actual failure panel', () => shown('#analysis-panel'));
    const failureText = await dom(d => d.querySelector('#analysis-list').innerText);
    assert.match(failureText, reason);
    assert.doesNotMatch(failureText, /fixture-private-provider-body|fixture\.invalid|synthetic-test-only/);
    values[name] = failureText;
    await press('#open-analysis', 'Escape');
    await until('keyboard closes failure panel', async () => !await shown('#analysis-panel'));
  }
  checks.push('Final visible HTTP 503 and 90% vs. 85% reasons are accessible by keyboard and omit provider internals');

  await openProject('河岸花园的四季观察.wav');
  await openAsk();
  await until('ready empty Ask', () => shown(`${suggestion}:enabled`, 'document'));
  await cleanAsk();
  assert.equal(await dom((d, selector) => getComputedStyle(d.querySelector(`${selector} .drawer-empty`)).justifyItems, [askBody], 'document'), 'center');
  assert.ok(await shown(`${drawer} > header button svg.i`, 'document'));
  assert.ok(await shown(`${drawer} .composer button svg.i`, 'document'));
  await screenshot('05-qa-drawer-empty');
  await click(suggestion, 'document');
  await until('grounded Ask submitted from suggestion', () => shown(firstAnswer, 'document'));
  await cleanAsk();
  const view = await dom((d, selector) => ({text:d.querySelector(selector).textContent,
    citations:[...d.querySelectorAll(`${selector} .qa-citations button`)].map(button=>[button.textContent,button.title])}), [firstAnswer], 'document');
  assert.match(view.text, /河岸观察要用一致的方法记录/);
  assert.deepEqual(view.citations.map(item => item[0]), ['0:12–0:14','0:14–0:16','0:31–0:34','+1']);
  assert.match(view.citations[0][1], /记录水位变化/);
  const [persisted] = await savedQA('河岸花园的四季观察.wav');
  assert.equal(persisted.template_snapshot.id, 'qa');
  assert.equal(persisted.result.schema, 'qa-v1');
  assert.equal(persisted.result.citations[0].segment_id, 'seg000001');
  assert.equal(persisted.qa_diagnostics.dropped_citations, 1);
  await screenshot('06-qa-drawer-chat');
  await click(`${firstAnswer} .qa-citations button[aria-expanded=false]`, 'document');
  assert.equal(await count(`${firstAnswer} .qa-citations button[title]`, 'document'), 4);
  await click(`${firstAnswer} .qa-citations button[aria-expanded=true]`, 'document');
  await click(`${firstAnswer} .qa-citations button[title]`, 'document');
  await until('Ask highlights source and plays WAV', async () =>
    await dom(d => d.querySelector('mark.source-selection')?.textContent.includes('记录水位变化')) &&
    await dom(d => {const video=d.querySelector('.evidence-player video');return video && !video.paused && video.currentTime >= 12 && video.currentTime < 14;}, [], 'document'));
  await click('.evidence-player header button', 'document');
  assert.ok(await shown('mark.source-selection'));
  values.qaTimedCitations = view.citations;

  await openProject('前奏访谈验收.mp4');
  await openAsk();
  await until('video suggestion enabled', () => shown(`${suggestion}:enabled`, 'document'));
  await click(suggestion, 'document');
  await until('video Ask saved answer', () => shown(`${firstAnswer} .qa-citations button[title]`, 'document'));
  const [videoTurn] = await savedQA('前奏访谈验收.mp4');
  assert.equal(videoTurn.result.citations[0].segment_id, 'seg000002');
  assert.equal(videoTurn.result.citations[0].start, 4);
  assert.equal(await dom((d, selector) => d.querySelector(`${selector} button[title]`).title, [firstAnswer], 'document'), '就只是在前奏里有提');
  await click(`${firstAnswer} .qa-citations button[title]`, 'document');
  await until('Ask highlights the second source sentence and plays MP4 at segment start', async () =>
    await dom(d => d.querySelector('mark.source-selection')?.textContent.trim() === '就只是在前奏里有提。') &&
    await dom(d => {const video=d.querySelector('.evidence-player video');return video && !video.paused && video.videoWidth > 0 && video.currentTime >= 4 && video.currentTime < 6;}, [], 'document'));
  await click('.evidence-player header button', 'document');
  assert.ok(await shown('mark.source-selection'));

  await openProject('损坏音轨的字幕核对.wav');
  await openAsk();
  await until('broken media suggestion enabled', () => shown(`${suggestion}:enabled`, 'document'));
  await click(suggestion, 'document');
  await until('QA citation for missing playback decode', () => shown(`${firstAnswer} .qa-citations button[title]`, 'document'));
  await click(`${firstAnswer} .qa-citations button[title]`, 'document');
  await until('QA failed audio decode retains source focus', async () =>
    await dom(d => d.querySelector('mark.source-selection')?.textContent.includes('这条合成字幕可单独核对内容')) &&
    await shown('.evidence-player [role=status]', 'document'));
  await click('.evidence-player header button', 'document');
  assert.ok(await shown('mark.source-selection'));

  await openProject('花园观察记录合集.txt');
  await openAsk();
  await until('older SQLite answer displayed concisely', () => dom((d, selector) => d.querySelector(selector)?.textContent.includes('历史观察认为'), [firstAnswer], 'document'));
  await cleanAsk();
  await click(`${firstAnswer} .qa-citations button[title]`, 'document');
  await until('plain source highlighted', () => shown('mark.source-selection'));
  assert.equal(await count('.evidence-player', 'document'), 0);
  checks.push('Ask suggestions, cleaned old history, one-click citations, folded evidence, WAV/MP4 playback and verified quote selection');

  await openAsk();
  await click(`${drawer} #workflow-tab`, 'document');
  assert.ok(await shown(`${drawer} #workflow-panel`, 'document'));
  assert.equal(await shown(`${drawer} .composer`, 'document'), false);
  await click(`${drawer} #qa-tab`, 'document');
  await cleanAsk();
  const readField = () => dom((d, selector) => {
    const field=d.querySelector(selector);
    return {height:field.getBoundingClientRect().height, value:field.value};
  }, [textarea], 'document');
  const emptyHeight = (await readField()).height;
  await typeInto(textarea, '等待停止');
  await send('Input.dispatchKeyEvent', {type:'keyDown', key:'Enter', code:'Enter', windowsVirtualKeyCode:13, modifiers:8, text:'\r', unmodifiedText:'\r'});
  await send('Input.dispatchKeyEvent', {type:'keyUp', key:'Enter', code:'Enter', windowsVirtualKeyCode:13, modifiers:8});
  await send('Input.insertText', {text:'第二行'});
  const multiline = await readField();
  assert.match(multiline.value, /\n第二行$/);
  assert.ok(multiline.height > emptyHeight);
  await dom((d, selector) => d.querySelector(selector).dispatchEvent(new KeyboardEvent('keydown', {key:'Enter',isComposing:true,bubbles:true})), [textarea], 'document');
  assert.equal(await count(`${askBody} .qa-item`, 'document'), 1);
  await press(textarea, 'Enter', 0, 'document');
  await until('generation starts with only one stop control', () => shown(`${askBody} .qa-thinking button`, 'document'));
  assert.deepEqual(await readField(), {height:emptyHeight, value:''});
  await click(`${askBody} .qa-thinking button`, 'document');
  await until('stopped turn displayed', () => shown(`${askBody} .qa-item[data-state=cancelled]`, 'document'));
  assert.equal((await savedQA('花园观察记录合集.txt')).at(-1).state, 'cancelled');
  checks.push('QA textarea grows, Shift+Enter inserts a line, composing Enter does not submit, Enter resets and stopped turn persists');

  await send('Page.navigate', {url:base});
  await until('home drop zone restored', () => shown('.intake-stage .drop', 'document'));
  await dom(d => {
    const drop = d.querySelector('.intake-stage .drop');
    const transfer = new DataTransfer();
    transfer.items.add(new File(['RIFF\0\0\0\0WAVE test audio'], 'browser-fallback.wav'));
    drop.dispatchEvent(new DragEvent('drop', {bubbles:true, cancelable:true, dataTransfer:transfer}));
  }, [], 'document');
  await until('HTML5 drop selected a browser File', () => dom(d =>
    d.querySelector('.file-chip .file-name')?.textContent === 'browser-fallback.wav', [], 'document'));
  checks.push('Browser HTML5 drop still selects a local File without a desktop bridge');

  const recovery = await evaluate(`(async () => {
    const bootstrap = await fetch('/api/session',{method:'POST',headers:{'X-SoundQuill-Bootstrap':'1'}});
    const {capability} = await bootstrap.json();
    const response = await fetch('/api/qa/asr-recovery',{method:'POST',headers:{'X-SoundQuill-Session':capability}});
    if (!response.ok) throw Error('ASR recovery fixture failed: ' + response.status);
    return response.json();
  })()`);
  await send('Page.navigate', {url:base});
  const recoveryFile = '.recent-file-main[title=' + JSON.stringify(recovery.name) + ']';
  await until('failed transcription in local library', () => shown(recoveryFile, 'document'));
  await click(recoveryFile, 'document');
  const unlock = '.asr-recovery-actions button:nth-child(2)';
  await until('explicit unlock action is visible', () => shown(unlock, 'document'));
  assert.equal(await dom((d, button) => d.querySelector(button).textContent.trim(), [unlock], 'document'), '确认已停止并解除锁定');
  for (const accept of [false, true]) {
    confirmation = null;
    const pointer = await pointerPoint(unlock, 'document');
    const clicked = activatePointer(pointer);
    await until('real browser confirmation', () => confirmation);
    await send('Page.handleJavaScriptDialog', {accept});
    await clicked;
    assert.equal(confirmation.type, 'confirm');
    assert.match(confirmation.message, /确认旧转写进程已停止并解除安全锁.*检查点会保留/);
    if (!accept) assert.ok(await shown(unlock, 'document'));
  }
  await until('clear endpoint returned and refreshed resume actions', () => dom(d =>
    d.querySelector('.asr-recovery [role=status]')?.textContent.includes('安全锁已按你的确认解除')
    && [...d.querySelectorAll('.processing-document .notice button:enabled')].some(button => button.textContent.includes('复用音轨重新识别')), [], 'document'));
  assert.equal(await count(unlock, 'document'), 0);
  await noOverflow();
  await click(`.recent-file-row:has(${recoveryFile}) .recent-file-more`, 'document');
  const remove = '.file-context-menu [role=menuitem]:nth-last-child(2)';
  await until('file menu has its final dimensions after the source check', () => shown('.file-context-menu .file-menu-note', 'document'));
  await until('remove entry is enabled', () => shown(`${remove}:enabled`, 'document'));
  assert.match(await dom((d, button) => d.querySelector(button).textContent, [remove], 'document'), /从列表移除/);
  await click(remove, 'document');
  await until('remove confirmation is visible', () => shown('.file-action-confirm .danger', 'document'));
  await click('.file-action-confirm .danger', 'document');
  await until('record removed by the actual DELETE endpoint', async () => !await shown(recoveryFile, 'document'));
  checks.push('Explicit ASR unlock confirmation preserves the failure, refreshes the saved-audio action and permits removal through the library');

  const processing = await evaluate(`(async () => {
    const bootstrap = await fetch('/api/session',{method:'POST',headers:{'X-SoundQuill-Bootstrap':'1'}});
    const {capability} = await bootstrap.json();
    const response = await fetch('/api/qa/processing',{method:'POST',headers:{'X-SoundQuill-Session':capability}});
    if (!response.ok) throw Error('Processing fixture failed: ' + response.status);
    return response.json();
  })()`);
  await send('Page.navigate', {url:base});
  const processingFile = '.recent-file-main[title=' + JSON.stringify(processing.name) + ']';
  await until('processing fixture in local library', () => shown(processingFile, 'document'));
  await click(processingFile, 'document');
  const processingHeading = '.processing-document .task-heading h1';
  const processingProgress = '.processing-document .stage-progress';
  await until('real API supplied the current model-loading stage', () => dom((d, selector) =>
    d.querySelector(selector)?.textContent.includes('正在加载本地模型到显卡'), [processingProgress], 'document'));
  await click(collapseLibrary, 'document');
  await until('processing library collapsed', async () => !await shown(library, 'document'));
  await checkCollapsedWorkspace([processingHeading, processingProgress], processingHeading);
  assert.equal(await dom((d, selector) => d.querySelector(selector).textContent, [processingHeading], 'document'), processing.name);
  assert.ok(await focused(revealLibrary));
  await click(revealLibrary, 'document');
  await until('processing library restored and focused', () => focused(collapseLibrary));
  await setLibraryShortcut();
  await until('processing shortcut collapsed and focused', () => focused(revealLibrary));
  await checkCollapsedWorkspace([processingHeading, processingProgress], processingHeading);
  await setLibraryShortcut();
  await until('processing shortcut expanded and focused', () => focused(collapseLibrary));
  checks.push('Collapsed processing is 1180px wide with title, current model-loading progress and clickable reopen control, including Ctrl+Backslash focus restoration');

  await send('Page.navigate', {url:base});
  await until('home preferences visible', () => shown(theme, 'document'));
  await click(theme, 'document');
  await click('.sidebar-footer .lang-toggle', 'document');
  await until('dark English shell', () => evaluate('document.documentElement.dataset.theme === "dark" && document.documentElement.lang === "en"'));
  await click('.settings-trigger', 'document');
  await checkModelPanel('Speech models', 780);
  if (!sensevoiceAudio) await screenshot('09-settings-models-dark');
  await click(settingsClose, 'document');
  checks.push('Dark English speech-model settings render without horizontal overflow');
  await openProject('花园观察记录合集.txt');
  await send('Emulation.setDeviceMetricsOverride', {width:900, height:690, deviceScaleFactor:1, mobile:false});
  await openAsk();
  await cleanAsk();
  assert.equal(await dom(d=>d.querySelector('#qa-tab').textContent, [], 'document'), 'Ask');
  assert.equal(await dom(d=>d.querySelector('#workflow-tab').textContent, [], 'document'), 'Workflow');
  assert.ok(await shown(`${firstAnswer} button[title]`, 'document'));
  checks.push('Dark English Ask at 900×690, working tabs, confirmed decode fallback and no layout overflow');
  assert.deepEqual(errors, []);
  checks.push('Zero browser console errors and uncaught page exceptions');
} catch (error) {
  if (session) await screenshot('failure').catch(() => {});
  throw error;
} finally {
  await writeFile(path.join(output, 'results.json'), JSON.stringify({checks, errors, values}, null, 2) + '\n');
  await writeFile(path.join(output, 'server.log'), logs.server);
  if (socket?.readyState === WebSocket.OPEN) socket.close();
  browser.kill();
  server.kill();
}
console.log(JSON.stringify({checks, errors}, null, 2));
