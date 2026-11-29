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
let endpoint, session, socket, requestId = 0, serverReady = false, launchError;

const server = spawn(python, ['-B', 'tests/reader_app_server.py', path.join(work, 'server'),
  port, path.resolve(dist), '--reader-134'], {windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
  env: {...process.env, PYTHONUTF8: '1'}});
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

async function until(name, probe) {
  const deadline = Date.now() + 25000;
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

async function press(selector, key = 'Enter', index = 0) {
  await dom((d, selector, index) => d.querySelectorAll(selector)[index].focus(), [selector, index]);
  const windowsVirtualKeyCode = key === 'Escape' ? 27 : 13;
  await send('Input.dispatchKeyEvent', {type:'keyDown', key, code:key, windowsVirtualKeyCode,
    ...(key === 'Enter' ? {text:'\r', unmodifiedText:'\r'} : {})});
  await send('Input.dispatchKeyEvent', {type:'keyUp', key, code:key, windowsVirtualKeyCode});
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
    && d.querySelectorAll('.recent-file-main').length === 5, [], 'document'));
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
  await click('.settings-modal > header button', 'document');
  checks.push('1180×790 Chinese light and dark home, actual settings, visible inline SVG icons');

  await openProject('河岸花园的四季观察.wav');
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
