import React, {useEffect, useLayoutEffect, useRef, useState} from 'react';
import AnalysisContent from './AnalysisContent.js';
import Icon from './Icon.js';
import {bindAnalysisConsent} from './analysis-consent.js';
import {acceptEvent, readEvents, readGeneration} from './analysis-stream.js';
import {bilingual as b, format, t, tList} from './i18n/index.js';

const active = state => ['queued', 'running', 'cancelling'].includes(state);
const terminal = state => ['completed', 'failed', 'cancelled', 'interrupted'].includes(state);
const json = body => ({method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});

function savedAnswer(turn) {
 if (turn.error_code === 'credential_reflection') return null;
 const reports = turn.partial_result?.verified_reports;
 const result = turn.result ?? turn.local_revalidation?.result ?? turn.local_partial_revalidation?.result
  ?? (reports?.length ? {points:reports.flatMap(report => report.points ?? [])} : null);
 if (!result) return null;
 if (result.schema === 'qa-v1') return result;
 const points = result.points ?? [];
 const overview = points[result.overview?.point_index];
 const ordered = overview ? [overview, ...points.filter(point => point !== overview)] : points;
 const claims = [...new Set(ordered.map(point => point.claim).filter(Boolean))];
 return {
  answer: result.answer || claims.join('\n\n'),
  uncertainty: result.uncertainty,
  citations: ordered.flatMap(point => point.citations ?? []),
  partial: !turn.result,
 };
}

function Citations({values, textSource, onLocate}) {
 const [expanded, setExpanded] = useState(false);
 const seen = new Set();
 const unique = values.filter(cite => {
  if (!cite?.segment_id || !cite.quote || seen.has(cite.segment_id)) return false;
  seen.add(cite.segment_id);
  return true;
 });
 if (!unique.length) return null;
 return <div className="qa-citations" aria-label={b('原文依据','Source citations')}>
  {unique.slice(0, expanded ? undefined : 3).map((cite, index) => {
   const start = !textSource && Number.isFinite(cite.start) ? format.duration(cite.start) : '';
   const end = start && Number.isFinite(cite.end) ? format.duration(cite.end) : '';
   const label = start ? (end && end !== start ? `${start}–${end}` : start) : b(`原文 ${index + 1}`,`Original ${index + 1}`);
   return <button key={cite.segment_id} type="button" className="citation" title={cite.quote}
    onClick={() => onLocate(cite)}>{label}</button>;
  })}
  {unique.length > 3 && <button className="citation" type="button" aria-expanded={expanded}
   aria-label={expanded ? b('收起引用','Collapse citations') : b(`还有 ${unique.length - 3} 条引用`,`${unique.length - 3} more citations`)}
   onClick={() => setExpanded(!expanded)}>{expanded ? b('收起','Less') : `+${unique.length - 3}`}</button>}
 </div>;
}

export default function AnalysisPanel({projectId, request, authorizedFetch, onLocate, onOpenSettings,
 destination, textSource, shown, open}) {
 const [session, setSession] = useState(null);
 const [turns, setTurns] = useState([]);
 const [current, setCurrent] = useState(null);
 const [question, setQuestion] = useState('');
 const [sending, setSending] = useState(false);
 const [error, setError] = useState('');
 const log = useRef(null);
 const input = useRef(null);
 const connection = useRef(null);
 const mounted = useRef(false);
 const owner = useRef(null);
 const submitting = useRef(false);
 const pendingRequest = useRef(null);
 const configured = destination?.configured === true;
 const ready = configured && destination.text_upload_approved === true;
 const busy = sending || active(current?.state);
 const canSend = ready && !!session && !busy;
 const base = `/api/jobs/${projectId}/chat`;

 function updateTurn(turn) {
  owner.current = turn;
  setCurrent(turn);
  setTurns(previous => {
   const index = previous.findIndex(item => item.generation_id === turn.generation_id);
   if (index < 0) return [...previous, turn];
   const next = previous.slice();
   next[index] = turn;
   return next;
  });
 }

 async function follow(turn) {
  connection.current?.abort();
  const controller = new AbortController();
  connection.current = controller;
  const {signal} = controller;
  const generation = `${base}/generations/${turn.generation_id}`;
  let after = 0;
  let failures = 0;
  let finalEvent;
  while (!signal.aborted) {
   try {
    if (!finalEvent) {
     const response = await authorizedFetch(`${generation}/events?after_seq=${after}`, {signal});
     if (!response.ok) throw Error('event stream');
     await readEvents(response, event => {
      if (signal.aborted || !acceptEvent(turn, event, after)) return;
      if (event.seq !== after + 1) throw Error('event sequence');
      after = event.seq;
      if (terminal(event.type)) finalEvent = event;
     }, signal);
    }
    if (signal.aborted) return;
    if (finalEvent && !finalEvent.document_ref) {
     updateTurn({...turn, state:finalEvent.document_state || finalEvent.type, result:finalEvent.result,
      error:finalEvent.error, error_code:finalEvent.error_code, partial_result:finalEvent.partial_result});
     return;
    }
   } catch {
    if (signal.aborted) return;
   }
   try {
    const response = await authorizedFetch(generation, {signal});
    const saved = await readGeneration(response, turn, signal);
    if (signal.aborted) return;
    if (terminal(saved.state)) {
     updateTurn(saved);
     return;
    }
    failures = 0;
   } catch {
    if (signal.aborted) return;
    if (++failures >= 3) {
     setError(b('连接中断，请重新打开资料读取本轮。','Connection lost. Reopen the document to read this turn.'));
     return;
    }
   }
   await new Promise(resolve => setTimeout(resolve, 300));
  }
 }

 useEffect(() => {
  mounted.current = true;
  let alive = true;
  (async () => {
   try {
    const sessions = await request(`${base}/sessions`);
    if (!alive) return;
    const selected = sessions.at(-1) || await request(`${base}/sessions`, {method:'POST'});
    if (!alive) return;
    const history = await request(`${base}/sessions/${selected.id}/turns`);
    if (!alive) return;
    setTurns(history);
    setSession(selected);
    const running = history.find(turn => active(turn.state));
    if (running) {
     owner.current = running;
     setCurrent(running);
     follow(running);
    }
   } catch (failure) {
    if (alive) setError(failure.message);
   }
  })();
  return () => { alive = false; mounted.current = false; connection.current?.abort(); };
 }, [projectId]);

 useLayoutEffect(() => {
  if (shown && open && log.current) log.current.scrollTop = log.current.scrollHeight;
 }, [shown, open, turns]);
 useLayoutEffect(() => {
  const field = input.current;
  if (!field || !shown || !open) return;
  field.style.height = '';
  if (question) field.style.height = `${Math.min(160, field.scrollHeight)}px`;
 }, [question, shown, open]);

 async function send(value) {
  const text = value.trim();
  if (!ready || !session || !text || submitting.current || active(owner.current?.state)) return;
  submitting.current = true;
  setSending(true);
  setError('');
  try {
   const path = `${base}/sessions/${session.id}`;
   const payload = {question:text, template_id:'qa', consent_mode:'configured'};
   const preview = await request(`${path}/preview`, json(payload));
   if (!mounted.current) return;
   if (!preview.destination?.configured || !preview.destination.text_upload_approved) {
    throw Error(b('请在设置中同意向当前 AI 服务发送文字。','Allow the current AI service to receive text in Settings.'));
   }
   if (preview.budget?.confirmationRequired) {
    if (!window.confirm(b(`正文 ${preview.budget.characters} 个非空白字符，超过十万字。价格未知，是否继续？`,
     `The document has ${preview.budget.characters} non-whitespace characters, above 100,000. Charges are unknown. Continue?`))) return;
    payload.budget_approved = true;
   }
   const approved = bindAnalysisConsent(payload, preview);
   const fingerprint = JSON.stringify(approved);
   if (pendingRequest.current?.fingerprint !== fingerprint) {
    pendingRequest.current = {fingerprint, id:crypto.randomUUID()};
   }
   const turn = await request(`${path}/turns`, json({...approved, request_id:pendingRequest.current.id}), false);
   if (!mounted.current) return;
   pendingRequest.current = null;
   setQuestion('');
   updateTurn(turn);
   if (active(turn.state)) follow(turn);
  } catch (failure) {
   if (mounted.current) setError(failure.message);
  } finally {
   submitting.current = false;
   if (mounted.current) setSending(false);
  }
 }

 async function stop(turn) {
  updateTurn({...turn, state:'cancelling'});
  const stillStopping = () => mounted.current && owner.current?.generation_id === turn.generation_id
   && owner.current.state === 'cancelling';
  try {
   const value = await request(`${base}/generations/${turn.generation_id}/cancel`, {method:'POST'});
   if (stillStopping()) updateTurn(value);
  } catch (failure) {
   if (stillStopping()) {
    updateTurn(turn);
    setError(failure.message);
   }
  }
 }

 return <>
  <div id="qa-panel" className="drawer-body chat-history" role="tabpanel" aria-labelledby="qa-tab" ref={log} hidden={!shown}>
   {destination && !ready && <div className="notice qa-notice" data-tone="info">
    <span>{configured ? b('在设置中开启文字发送后即可提问。','Allow text sending in Settings to start asking questions.') : t('drawer.needsAi')}</span>
    <div className="actions"><button className="primary" type="button" onClick={onOpenSettings}>{t('reader.banner.setup')}</button></div>
   </div>}
   {error && <p className="qa-message" role="alert">{error}</p>}
   {turns.length === 0 ? <div className="drawer-empty">
    <strong>{t('drawer.emptyTitle')}</strong><span>{t('drawer.emptyBody')}</span>
    <div className="drawer-suggestions">{tList('drawer.suggestions').map(suggestion =>
     <button key={suggestion} type="button" disabled={!canSend} onClick={() => send(suggestion)}>{suggestion}</button>)}</div>
   </div> : turns.map(turn => {
    const result = savedAnswer(turn);
    return <article key={turn.generation_id} className="qa-item" data-state={turn.state}>
     <div className="qa-question">{turn.question}</div>
     <div className="qa-answer">
      {active(turn.state) ? <div className="qa-thinking" role="status">
       <span className="status-dot" data-state="busy" aria-hidden="true"/>
       <span>{turn.state === 'cancelling' ? b('正在停止…','Stopping…') : t('drawer.thinking')}</span>
       <button className="text-action" type="button" disabled={turn.state === 'cancelling'} onClick={() => stop(turn)}>{t('drawer.stop')}</button>
      </div> : <>
       {result?.partial && <p className="qa-message">{b('已保存的部分回答','Saved partial answer')}</p>}
       {result?.answer && <AnalysisContent text={result.answer}/>}
       {result?.uncertainty && <p className="qa-message">{result.uncertainty}</p>}
       {result?.citations?.length > 0 && <Citations values={result.citations} textSource={textSource} onLocate={onLocate}/>}
       {turn.state !== 'completed' && <p className="qa-message" role="status">{
        turn.state === 'cancelled' ? b('已停止','Stopped') : turn.error || b('本轮未完成。','This turn did not finish.')}</p>}
      </>}
     </div>
    </article>;
   })}
  </div>
  <div className="composer" hidden={!shown}>
   <form className="composer-box" onSubmit={event => { event.preventDefault(); if (canSend) send(question); }}>
    <textarea ref={input} rows={1} maxLength={4000} value={question} disabled={!ready || sending}
     aria-label={t('drawer.composerPlaceholder')} placeholder={t('drawer.composerPlaceholder')}
     onChange={event => setQuestion(event.target.value)} onKeyDown={event => {
      if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
       event.preventDefault();
       if (canSend) event.currentTarget.form.requestSubmit();
      }
     }}/>
    <button className="primary" type="submit" disabled={!canSend || !question.trim()}>{t('drawer.send')}<Icon name="send"/></button>
   </form>
   <span className="hint">{t('drawer.composerHint')}</span>
  </div>
 </>;
}
