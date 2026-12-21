import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs';
const require = createRequire(path.join(process.env.WAYFARO_TEST_BUILD, 'entry.js'));
const { AnalysisController } = require('./features/analysis/controllers/analysisController.js');
const { analysisRepository, csrfCookie, AnalysisRepositoryError } = require('./features/analysis/repositories/analysisRepository.js');
const { inputProblem, matchingEvidence, resultEvidenceMatches, englishText } = require('./features/analysis/utils/analysisText.js');
const { getAnalysisContext, selectAnalysis } = require('./features/analysis/state/analysisState.js');
const React = require('react');
const { renderToStaticMarkup: render } = require('react-dom/server');
const { AnalysisPage } = require('./features/analysis/pages/AnalysisPage.js');
const { AnalysisResults } = require('./features/analysis/components/AnalysisResults.js');
const CV = '🚀 Built Python services for a small team.\r\nCafé reporting project.';
const JD = 'Required: Python services. Preferred: SQL. Work authorization required.';
const aid = '00000000-0000-0000-0000-000000000001';
const tid = '00000000-0000-0000-0000-000000000002';
const token = 'test-csrf-token-for-browser-only';
const policy = { policy_version: 'cv-match-gemini-1', provider: 'Gemini', consent_required: true, retention_hours: 24, session_retention_days: 7,
  notice: 'Your documents are sent to Gemini for comparison.', provider_retention_notice: 'Provider retention is separate.', provider_policy_url: 'https://ai.google.dev/gemini-api/terms', deletion_notice: 'Expired records are periodically removed.', limits: { max_document_characters: 40000, max_request_bytes: 350000, analyses_per_session: 10, global_daily_requests: 200 }, score: null, work_eligibility: 'NOT_ASSESSED' };
const accepted = { analysis_id: aid, task_id: tid, status: 'pending', status_url: `/api/v1/analyses/${aid}`, expires_at: '2030-01-01T00:00:00Z', csrf_token: token };
function span(text, quote) { const index = text.indexOf(quote); const start = Array.from(text.slice(0, index)).length; return { start, end: start + Array.from(quote).length, quote }; }
function result() { return { schema_version: '1', requirements: [
  { id: 'r1', text: 'Python services', importance: 'REQUIRED', jd_evidence: [span(JD, 'Python services')] },
  { id: 'r2', text: 'SQL', importance: 'PREFERRED', jd_evidence: [span(JD, 'SQL')] }], assessments: [
  { requirement_id: 'r1', status: 'MATCHED', rationale: 'Relevant evidence.', cv_evidence: [span(CV, 'Built Python services')] },
  { requirement_id: 'r2', status: 'UNVERIFIED', rationale: 'Not enough evidence.', cv_evidence: [] }],
  excluded_eligibility_evidence: [span(JD, 'Work authorization required.')], cv_suggestions: [
  { requirement_id: 'r2', kind: 'ASK_CONFIRMATION', text: 'Confirm your actual experience first.', question: 'Do you have experience with SQL?', cv_evidence: [] }], matched_count: 1, unverified_count: 1, score: null, work_eligibility: 'NOT_ASSESSED', limitations: ['An omission does not establish a missing skill.'], provider: 'gemini', model: 'mock-model', prompt_version: '1' }; }
function view(status = 'pending', error = null) { return { analysis_id: aid, task_id: tid, status, expires_at: accepted.expires_at, result: status === 'completed' ? result() : null, error }; }
const settle = () => new Promise(resolve => setImmediate(resolve));
function deferred() { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; }
function harness(overrides = {}) {
  const calls = { addAnalysis: [], fetchAnalysis: [], deleteAnalysis: [] }, timers = new Map(); let index = 0;
  const repository = { getPolicy: async () => policy,
    addAnalysis: async (...args) => { calls.addAnalysis.push(args); return accepted; },
    fetchAnalysis: async (...args) => { calls.fetchAnalysis.push(args); return view(); },
    deleteAnalysis: async (...args) => { calls.deleteAnalysis.push(args); }, ...overrides };
  const controller = new AnalysisController({ repository, csrf: () => undefined, schedule: callback => { timers.set(++index, callback); return index; }, cancel: timer => timers.delete(timer) });
  return { controller, calls, timers, async ready() { controller.activate(); await settle(); controller.dispatch({ type: 'UpdateText', field: 'cv', value: CV }); controller.dispatch({ type: 'UpdateText', field: 'jd', value: JD }); controller.dispatch({ type: 'UpdateConsent', value: true }); }, async tick() { const entry = timers.entries().next().value; assert(entry); timers.delete(entry[0]); entry[1](); await settle(); } };
}
function mockFetch(t, handler) {
  const previous = globalThis.fetch, previousDocument = globalThis.document;
  globalThis.document = { cookie: '' };
  globalThis.fetch = async (url, options) => handler(url, options);
  t.after(() => { globalThis.fetch = previous; globalThis.document = previousDocument; });
}
const json = (value, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } });

test('policy and explicit consent are required; duplicate POST is blocked', async () => {
  const pending = deferred(), h = harness({ addAnalysis: async (...args) => { h.calls.addAnalysis.push(args); return pending.promise; } });
  h.controller.activate(); await settle();
  h.controller.dispatch({ type: 'UpdateText', field: 'cv', value: CV }); h.controller.dispatch({ type: 'UpdateText', field: 'jd', value: JD });
  await h.controller.dispatch({ type: 'AddAnalysis' }); assert.equal(h.calls.addAnalysis.length, 0);
  h.controller.dispatch({ type: 'UpdateConsent', value: true }); const request = h.controller.dispatch({ type: 'AddAnalysis' }); await h.controller.dispatch({ type: 'AddAnalysis' });
  assert.equal(h.calls.addAnalysis.length, 1); assert.equal(h.controller.getSnapshot().flow.step, 'submitting');
  pending.resolve(accepted); await request; await settle();
  assert.equal((getAnalysisContext(h.controller.getSnapshot().flow)?.snapshot ?? null).cv, CV); h.controller.pause();
});
test('policy failure prevents submission and reloading clears old consent', async () => {
  const h = harness({ getPolicy: async () => { throw new Error('synthetic failure'); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' });
  assert.equal(h.calls.addAnalysis.length, 0); assert((h.controller.getSnapshot().policy.status === 'failure' && h.controller.getSnapshot().policy.message)); h.controller.pause();
});
test('Unicode characters and submitted snapshot are immutable and offsets are exact', async () => {
  assert(matchingEvidence(CV, span(CV, 'Built Python services')));
  const offset = { ...span(CV, 'Built Python services'), start: CV.indexOf('Built Python services') };
  assert.equal(matchingEvidence(CV, offset), false);
  assert(resultEvidenceMatches({ cv: CV, jd: JD }, result()));
  const h = harness(); await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' });
  h.controller.dispatch({ type: 'UpdateText', field: 'cv', value: 'replacement' });
  assert.equal((getAnalysisContext(h.controller.getSnapshot().flow)?.snapshot ?? null).cv, CV); assert.equal(h.controller.getSnapshot().draft.cv, CV); h.controller.pause();
});
test('validation uses Unicode points, exact text, byte size and no NUL', () => {
  assert.equal(inputProblem('🚀'.repeat(30), JD, policy), null);
  assert(inputProblem('🚀'.repeat(29), JD, policy)); assert(inputProblem(CV + '\0', JD, policy));
  assert(inputProblem(CV, JD, { ...policy, limits: { ...policy.limits, max_request_bytes: 50 } }));
  assert(inputProblem(' '.repeat(31), JD, policy));
});
test('pending, server retry, processing and completion use GET only and stop polling', async () => {
  const states = [view('pending', { code: 'LLM_READ_TIMEOUT' }), view('processing'), view('completed')];
  const h = harness({ fetchAnalysis: async (...args) => { h.calls.fetchAnalysis.push(args); return states.shift(); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  assert.equal((getAnalysisContext(h.controller.getSnapshot().flow)?.lastView ?? null).error.code, 'LLM_READ_TIMEOUT');
  await h.tick(); assert.equal((getAnalysisContext(h.controller.getSnapshot().flow)?.lastView ?? null).status, 'processing');
  await h.tick(); assert.equal((getAnalysisContext(h.controller.getSnapshot().flow)?.lastView ?? null).status, 'completed');
  assert.equal(h.timers.size, 0); assert.equal(h.calls.addAnalysis.length, 1);
  h.controller.pause(); h.controller.activate(); await settle(); assert.equal(h.calls.fetchAnalysis.length, 3); h.controller.pause();
});
test('failed state stops polling without inventing a retryable field', async () => {
  const h = harness({ fetchAnalysis: async () => view('failed', { code: 'LLM_HTTP_ERROR', http_status: '400', stage: 'extraction' }) });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  assert.equal((getAnalysisContext(h.controller.getSnapshot().flow)?.lastView ?? null).status, 'failed'); assert.equal(h.timers.size, 0);
  const markup = render(React.createElement(AnalysisPage, { controller: h.controller }));
  assert(markup.includes('could not be completed')); assert(markup.includes('stage: extraction')); h.controller.pause();
});
test('lost POST response is never resent; new submission needs explicit acknowledgement and consent', async () => {
  const h = harness({ addAnalysis: async (...args) => { h.calls.addAnalysis.push(args); throw new AnalysisRepositoryError(null, 'network'); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await h.controller.dispatch({ type: 'AddAnalysis' }); h.controller.dispatch({ type: 'FetchAnalysis' });
  assert.equal(h.calls.addAnalysis.length, 1); assert.equal(h.controller.getSnapshot().flow.reason, 'submission_unknown');
  h.controller.dispatch({ type: 'AcknowledgeUnknownSubmission' }); await h.controller.dispatch({ type: 'AddAnalysis' }); assert.equal(h.calls.addAnalysis.length, 1);
  assert.equal(h.controller.getSnapshot().draft.consent, false); h.controller.pause();
});
test('status connection failure can retry the existing GET without another POST', async () => {
  let tries = 0; const h = harness({ fetchAnalysis: async (...args) => { h.calls.fetchAnalysis.push(args); if (!tries++) throw new AnalysisRepositoryError(null, 'network'); return view('completed'); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  assert.equal(h.controller.getSnapshot().flow.reason, 'poll'); h.controller.dispatch({ type: 'FetchAnalysis' }); await settle();
  assert.equal(h.calls.fetchAnalysis.length, 2); assert.equal(h.calls.addAnalysis.length, 1); assert.equal((getAnalysisContext(h.controller.getSnapshot().flow)?.lastView ?? null).status, 'completed'); h.controller.pause();
});
test('404 is unavailable, never claimed to be successfully deleted', async () => {
  const h = harness({ fetchAnalysis: async () => { throw new AnalysisRepositoryError(404); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  assert.equal(h.controller.getSnapshot().flow.reason, 'unavailable'); assert((getAnalysisContext(h.controller.getSnapshot().flow)?.accepted ?? null)); h.controller.pause();
});
test('delete stops late polling, clears sensitive state only after confirmed 204', async () => {
  const response = deferred(); const h = harness({ fetchAnalysis: () => response.promise });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await h.controller.dispatch({ type: 'DeleteAnalysis' });
  response.resolve(view('completed')); await settle();
  const state = h.controller.getSnapshot(); assert.equal(state.flow.status, 'initial'); assert.equal(state.flow.notice, 'deleted');
  assert.equal(state.draft.cv, ''); assert.equal(state.draft.jd, ''); assert(!('snapshot' in state.flow)); assert.equal(getAnalysisContext(state.flow), null); assert.equal(selectAnalysis(state).screen.kind, 'form'); assert.equal(h.timers.size, 0);
  assert.equal(h.calls.deleteAnalysis[0][0], aid); assert.equal(h.calls.deleteAnalysis[0][1], token); h.controller.pause();
});
test('failed deletion retains the analysis handle and allows deletion retry', async () => {
  let tries = 0; const h = harness({ deleteAnalysis: async () => { if (!tries++) throw new AnalysisRepositoryError(403); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle(); await h.controller.dispatch({ type: 'DeleteAnalysis' });
  assert.equal(h.controller.getSnapshot().flow.reason, 'delete'); assert((getAnalysisContext(h.controller.getSnapshot().flow)?.accepted ?? null)); assert.equal(h.controller.getSnapshot().draft.cv, CV);
  await h.controller.dispatch({ type: 'DeleteAnalysis' }); assert.equal(h.controller.getSnapshot().flow.notice, 'deleted'); h.controller.pause();
});
test('navigation pause aborts requests and resumes only an existing analysis', async () => {
  const pending = deferred();
  const h = harness({ fetchAnalysis: async (...args) => {
    h.calls.fetchAnalysis.push(args);
    return h.calls.fetchAnalysis.length === 1 ? pending.promise : view();
  } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  h.controller.pause(); assert.equal(h.timers.size, 0); assert(h.calls.fetchAnalysis[0][1].aborted);
  h.controller.activate(); await settle();
  assert.equal(h.calls.fetchAnalysis.length, 2); assert.equal(h.calls.addAnalysis.length, 1);
  pending.resolve(view('completed')); await settle();
  assert.equal(h.controller.getSnapshot().flow.step, 'queued');
  assert.equal(h.timers.size, 1); h.controller.pause();
});
test('mismatched evidence is not displayed as a completed match', async () => {
  const broken = view('completed'); broken.result.assessments[0].cv_evidence[0].start += 1;
  const h = harness({ fetchAnalysis: async () => broken }); await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  assert.equal(h.controller.getSnapshot().flow.reason, 'poll'); assert.equal((getAnalysisContext(h.controller.getSnapshot().flow)?.lastView ?? null), null); h.controller.pause();
});
test('first POST has cookies enabled without CSRF; existing-session POST and DELETE send CSRF; GET does not', async t => {
  const calls = []; mockFetch(t, (url, options) => { calls.push({ url, options }); return url.endsWith('/policy') ? json(policy) : options.method === 'DELETE' ? new Response(null, { status: 204 }) : options.method === 'POST' ? json(accepted, 202) : json(view()); });
  const signal = new AbortController().signal;
  await analysisRepository.getPolicy(signal);
  await analysisRepository.addAnalysis({ cv_text: CV, jd_text: JD, consent: true, policy_version: policy.policy_version }, signal, csrfCookie());
  assert.equal(calls[1].options.headers['X-CSRF-Token'], undefined);
  globalThis.document.cookie = `wayfaro_cv_csrf=${token}`;
  await analysisRepository.addAnalysis({ cv_text: CV, jd_text: JD, consent: true, policy_version: policy.policy_version }, signal, csrfCookie());
  await analysisRepository.fetchAnalysis(aid, signal); await analysisRepository.deleteAnalysis(aid, csrfCookie(), signal);
  assert.equal(calls[2].options.headers['X-CSRF-Token'], token); assert.equal(calls[3].options.headers, undefined); assert.equal(calls[4].options.headers['X-CSRF-Token'], token);
  for (const call of calls) { assert.equal(call.options.credentials, 'include'); assert.equal(call.options.cache, 'no-store'); assert(!call.url.includes(CV)); assert(!call.url.includes(JD)); }
});
test('unsupported CV_GAP, score and incomplete result contracts fail closed', async t => {
  let data = view('completed'); mockFetch(t, () => json(data)); const signal = new AbortController().signal;
  for (const change of [value => { value.result.assessments[0].status = 'CV_GAP'; }, value => { value.result.score = 99; }, value => { value.result.assessments.pop(); }]) {
    data = view('completed'); change(data); await assert.rejects(analysisRepository.fetchAnalysis(aid, signal), error => error.kind === 'invalid');
  }
});
test('result rendering preserves exact quotes, English chrome and UNVERIFIED uncertainty without aggregate score', () => {
  const markup = render(React.createElement(AnalysisResults, { result: result(), snapshot: { cv: CV, jd: JD } }));
  assert(markup.includes('Built Python services')); assert(markup.includes('From your CV')); assert(markup.includes('From the job description'));
  assert(markup.includes('It does not mean you lack the skill')); assert(markup.includes('Work eligibility: not assessed'));
  assert(!/match score|\d+%/i.test(markup)); assert(!markup.includes('Do you have experience with SQL?'));
});
test('untrusted evidence is escaped as text', () => {
  const cv = '<script>alert(1)</script> '.repeat(2); const data = result();
  data.assessments[0].cv_evidence = [span(cv, '<script>alert(1)</script>')];
  const markup = render(React.createElement(AnalysisResults, { result: data, snapshot: { cv, jd: JD } }));
  assert(markup.includes('&lt;script&gt;')); assert(!markup.includes('<script>'));
});
test('analysis source does not use browser storage, console, analytics, or URL state', () => {
  for (const name of [
    'App.js', 'features/analysis/controllers/analysisController.js', 'features/analysis/repositories/analysisRepository.js',
    'features/analysis/pages/AnalysisPage.js', 'features/analysis/state/analysisState.js', 'features/analysis/hooks/useAnalysis.js',
    'features/analysis/components/AnalysisForm.js', 'features/analysis/components/ConsentPanel.js',
    'features/analysis/components/DocumentInput.js', 'features/analysis/components/AnalysisStatus.js',
    'features/analysis/components/AnalysisResults.js', 'features/analysis/components/RequirementCard.js',
    'features/analysis/components/EvidenceList.js', 'features/analysis/components/DeleteAnalysisDialog.js',
  ]) {
    const source = fs.readFileSync(path.join(process.env.WAYFARO_TEST_BUILD, name), 'utf8');
    assert(!/localStorage|sessionStorage|console\.|pushState|replaceState|gtag\(|analytics\./.test(source));
  }
});
test('unknown policy notice is not silently translated into old consent text', async () => {
  const h = harness({ getPolicy: async () => ({ ...policy, notice: '새로운 정책 내용입니다.' }) });
  await h.ready(); assert.equal(h.controller.getSnapshot().policy.status, 'failure'); assert((h.controller.getSnapshot().policy.status === 'failure' && h.controller.getSnapshot().policy.message)); h.controller.pause();
  assert.equal(englishText('CV와 JD 원문이 비교 분석을 위해 Google Gemini API로 전송됩니다. 입력과 결과는 지정된 기간 동안만 임시 보관하며 영구 저장하지 않습니다.').includes('Google Gemini'), true);
});

test('interrupted in-flight POST ignores a late acknowledgement and is not sent again', async () => {
  const late = deferred(); const h = harness({ addAnalysis: async (...args) => { h.calls.addAnalysis.push(args); return late.promise; } });
  await h.ready(); const pending = h.controller.dispatch({ type: 'AddAnalysis' }); h.controller.pause(); h.controller.activate();
  late.resolve(accepted); await pending; await settle();
  assert.equal(h.controller.getSnapshot().flow.reason, 'submission_unknown'); assert.equal((getAnalysisContext(h.controller.getSnapshot().flow)?.accepted ?? null), null);
  assert.equal(h.calls.addAnalysis.length, 1); assert.equal(h.calls.fetchAnalysis.length, 0); h.controller.pause();
});
test('input, consent and loading screen state are reflected in accessible rendered controls', async () => {
  const h = harness(); await h.ready(); h.controller.dispatch({ type: 'UpdateConsent', value: false });
  let markup = render(React.createElement(AnalysisPage, { controller: h.controller }));
  assert(markup.includes('Your CV')); assert(markup.includes('Job description')); assert(markup.includes('Temporary retention: up to 24 hours'));
  assert(markup.includes('I agree to send these documents')); assert(/<button(?=[^>]*type="submit")(?=[^>]* disabled="")[^>]*>/.test(markup));
  h.controller.dispatch({ type: 'UpdateConsent', value: true }); markup = render(React.createElement(AnalysisPage, { controller: h.controller }));
  assert(!/<button(?=[^>]*type="submit")(?=[^>]* disabled="")[^>]*>/.test(markup));
  await h.controller.dispatch({ type: 'AddAnalysis' }); await settle(); markup = render(React.createElement(AnalysisPage, { controller: h.controller }));
  assert(markup.includes('Your analysis is queued')); assert(markup.includes('role="status"')); assert(!markup.includes(aid)); h.controller.pause();
});
test('existing-session POST uses the browser CSRF cookie', async () => {
  const calls = [];
  const controller = new AnalysisController({ repository: { getPolicy: async () => policy, addAnalysis: async (...args) => { calls.push(args); return accepted; }, fetchAnalysis: async () => view('failed'), deleteAnalysis: async () => {} }, csrf: () => token });
  controller.activate(); await settle(); controller.dispatch({ type: 'UpdateText', field: 'cv', value: CV }); controller.dispatch({ type: 'UpdateText', field: 'jd', value: JD }); controller.dispatch({ type: 'UpdateConsent', value: true }); await controller.dispatch({ type: 'AddAnalysis' });
  assert.equal(calls[0][2], token); controller.pause();
});

test('the actual Korean policy contract is displayed as faithful English consent text', async () => {
  const actual = { ...policy,
    notice: 'CV와 JD 원문이 비교 분석을 위해 Google Gemini API로 전송됩니다. 입력과 결과는 지정된 기간 동안만 임시 보관하며 영구 저장하지 않습니다.',
    provider_retention_notice: 'Google Gemini의 데이터 사용·보관은 계정·서비스 이용 조건에 따라 달라집니다. 무보관이나 학습 제외를 보장하지 않습니다. 외부 전송은 삭제 요청으로 취소할 수 없습니다.',
    deletion_notice: '만료 즉시 조회와 새 LLM 호출을 차단합니다. Worker가 실행 중이면 주기적으로 DB에서 삭제하며 백업·외부 제공자 보관은 별도입니다.' };
  const h = harness({ getPolicy: async () => actual }); await h.ready();
  const markup = render(React.createElement(AnalysisPage, { controller: h.controller }));
  assert(markup.includes('sent to Google Gemini')); assert(markup.includes('Zero retention and exclusion from training are not guaranteed'));
  assert(!/[가-힣]/u.test(markup)); h.controller.pause();
});
test('lost or malformed POST acknowledgements and 5xx responses are not automatically retried', async () => {
  for (const failure of [new AnalysisRepositoryError(502), new AnalysisRepositoryError(202, 'invalid')]) {
    const h = harness({ addAnalysis: async (...args) => { h.calls.addAnalysis.push(args); throw failure; } });
    await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); h.controller.activate(); await settle(); await h.controller.dispatch({ type: 'AddAnalysis' });
    assert.equal(h.controller.getSnapshot().flow.reason, 'submission_unknown'); assert.equal(h.calls.addAnalysis.length, 1); h.controller.pause();
  }
});
test('deletion transport failure is not reported as successful deletion by the API adapter', async t => {
  let count = 0; mockFetch(t, () => { if (!count++) return json({}, 404); return new Response(null, { status: 204 }); });
  const signal = new AbortController().signal;
  await assert.rejects(analysisRepository.deleteAnalysis(aid, token, signal), error => error.status === 404);
  await analysisRepository.deleteAnalysis(aid, token, signal);
});
test('status checking may be resumed after a failed deletion without creating a new analysis', async () => {
  const h = harness({ deleteAnalysis: async () => { throw new AnalysisRepositoryError(null, 'network'); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle(); await h.controller.dispatch({ type: 'DeleteAnalysis' });
  const previous = h.calls.fetchAnalysis.length; h.controller.dispatch({ type: 'FetchAnalysis' }); await settle();
  assert.equal(h.calls.fetchAnalysis.length, previous + 1); assert.equal(h.calls.addAnalysis.length, 1); h.controller.pause();
});

test('the application renders private comparison without public job navigation', () => {
  const { App } = require('./App.js');
  const markup = render(React.createElement(App));
  assert(markup.includes('meets the opportunity'));
  assert(!markup.includes('Job discovery'));
  assert(!markup.includes('Add a job manually'));
});

test('shared Button preserves native button types, disabled state and accessible props', () => {
  const { Button } = require('./components/ui/Button.js');
  const markup = render(React.createElement(Button, {
    variant: 'secondary', disabled: true, 'aria-describedby': 'explanation',
  }, 'Retry'));
  assert(markup.includes('type="button"'));
  assert(markup.includes('disabled=""'));
  assert(markup.includes('aria-describedby="explanation"'));
  const submit = render(React.createElement(Button, { type: 'submit', size: 'large' }, 'Compare'));
  assert(submit.includes('type="submit"'));
  assert(!submit.includes('disabled=""'));
});

test('DocumentInput keeps Unicode counts, original text and linked help without truncating inputs', () => {
  const { DocumentInput } = require('./features/analysis/components/DocumentInput.js');
  const value = '🚀 cafe\u0301\r\nPython';
  const markup = render(React.createElement(DocumentInput, {
    name: 'cv', label: 'Your CV', number: '01', help: 'Private text',
    placeholder: 'Paste', value, limit: 40, disabled: false, onChange() {},
  }));
  assert(markup.includes(`>${value}</textarea>`));
  assert(markup.includes(`${Array.from(value).length} characters`));
  assert(markup.includes('limit 40'));
  assert(markup.includes('for="cv-text"'));
  assert(markup.includes('aria-describedby="cv-help cv-count"'));
  assert(!/maxlength/i.test(markup));
});

test('ConsentPanel retains loading and error states and suppresses unsafe provider links', () => {
  const { ConsentPanel } = require('./features/analysis/components/ConsentPanel.js');
  const props = {
    state: { status: 'success', value: policy }, consent: false, disabled: false,
    onConsentChange() {}, onRetry() {},
  };
  let markup = render(React.createElement(ConsentPanel, { ...props, state: { status: 'loading' } }));
  assert(markup.includes('role="status"'));
  assert(!markup.includes('type="checkbox"'));
  markup = render(React.createElement(ConsentPanel, { ...props, state: { status: 'failure', message: 'Policy unavailable' } }));
  assert(markup.includes('role="alert"'));
  assert(markup.includes('Retry policy'));
  for (const url of ['javascript:alert(1)', 'https://user:secret@example.com', 'https://bad.example/unsafe path']) {
    markup = render(React.createElement(ConsentPanel, { ...props, state: { status: 'success', value: { ...policy, provider_policy_url: url } } }));
    assert(!markup.includes('href='));
  }
  markup = render(React.createElement(ConsentPanel, props));
  assert(markup.includes('rel="noopener noreferrer"'));
  assert(!markup.includes('checked=""'));
});

test('EvidenceList rejects mismatched Unicode offsets and never displays an unverified quote', () => {
  const { EvidenceList } = require('./features/analysis/components/EvidenceList.js');
  const markup = render(React.createElement(EvidenceList, {
    title: 'From your CV', source: CV,
    spans: [{ start: 0, end: 6, quote: 'Invented experience' }],
  }));
  assert(markup.includes('could not be verified'));
  assert(!markup.includes('Invented experience'));
});

test('AnalysisStatus displays retry state and only allowlisted diagnostic values', () => {
  const { AnalysisStatus } = require('./features/analysis/components/AnalysisStatus.js');
  const props = { confirmDelete: false, dispatch() {}, onConfirmDelete() {} };
  let markup = render(React.createElement(AnalysisStatus, { ...props, status: { kind: 'retrying' } }));
  assert(markup.includes('Waiting for a server retry.'));
  assert(markup.includes('do not need to submit again'));
  markup = render(React.createElement(AnalysisStatus, { ...props, status: { kind: 'server_error',
    error: { code: 'LLM_HTTP_ERROR', stage: 'comparison', http_status: '503', provider_body: CV, error_type: '<script>private</script>' } } }));
  assert(markup.includes('stage: comparison'));
  assert(markup.includes('http_status: 503'));
  assert(!markup.includes(CV));
  assert(!markup.includes('script'));
});

test('DeleteAnalysisDialog preserves accessible labels and disables both actions while deleting', () => {
  const { DeleteAnalysisDialog } = require('./features/analysis/components/DeleteAnalysisDialog.js');
  const markup = render(React.createElement(DeleteAnalysisDialog, {
    busy: true, error: '', onCancel() {}, onDelete() {},
  }));
  assert(markup.includes('aria-labelledby="delete-title"'));
  assert(markup.includes('aria-describedby="delete-description"'));
  const buttons = markup.match(/<button\b[^>]*>/g);
  assert.equal(buttons.length, 2);
  assert(buttons.every(button => button.includes('disabled=""') && button.includes('type="button"')));
  assert(markup.includes('Deleting…'));
});

test('requirement filters preserve original judgments, counts, evidence and order', () => {
  const { filterRequirements } = require('./features/analysis/components/AnalysisResults.js');
  const data = result();
  data.requirements.reverse();
  const before = JSON.stringify(data);
  function freeze(value) {
    if (value && typeof value === 'object') {
      Object.values(value).forEach(freeze);
      Object.freeze(value);
    }
    return value;
  }
  freeze(data);
  assert.deepEqual(filterRequirements(data, 'all').map(item => item.id), ['r2', 'r1']);
  assert.deepEqual(filterRequirements(data, 'UNVERIFIED').map(item => item.id), ['r2']);
  assert.deepEqual(filterRequirements(data, 'MATCHED').map(item => item.id), ['r1']);
  assert.equal(filterRequirements(data, 'MATCHED')[0], data.requirements[1]);
  render(React.createElement(AnalysisResults, { result: data, snapshot: { cv: CV, jd: JD } }));
  assert.equal(JSON.stringify(data), before);
});

test('results expose native requirement filters, unchanged totals and a live visible count', () => {
  const markup = render(React.createElement(AnalysisResults, { result: result(), snapshot: { cv: CV, jd: JD } }));
  assert(markup.includes('<fieldset'));
  assert(markup.includes('Filter requirements'));
  assert.equal((markup.match(/type="radio"/g) || []).length, 3);
  const radios = markup.match(/<input\b[^>]*type="radio"[^>]*>/g);
  assert.equal(radios.filter(input => input.includes('checked=""')).length, 1);
  assert(radios.find(input => input.includes('value="all"')).includes('checked=""'));
  assert(markup.includes('All (2)'));
  assert(markup.includes('Unverified (1)'));
  assert(markup.includes('Matched (1)'));
  assert(markup.includes('Showing 2 of 2 requirements.'));
  assert(markup.includes('id="requirements-shown" role="status"'));
  assert(markup.includes('original assessment stays unchanged'));
  assert(markup.includes('Exact quotations verify source text, not the interpretation.'));
  assert(!/\d+%|match score/i.test(markup));
});

test('empty analysis and zero-category filters do not imply a missing skill', () => {
  const { filterRequirements } = require('./features/analysis/components/AnalysisResults.js');
  const data = result();
  data.assessments = data.assessments.map(item => ({ ...item, status: 'UNVERIFIED' }));
  data.matched_count = 0;
  data.unverified_count = 2;
  assert.deepEqual(filterRequirements(data, 'MATCHED'), []);
  assert.equal(filterRequirements(data, 'UNVERIFIED').length, 2);
  const empty = { ...data, requirements: [], assessments: [], cv_suggestions: [], matched_count: 0, unverified_count: 0 };
  const markup = render(React.createElement(AnalysisResults, { result: empty, snapshot: { cv: CV, jd: JD } }));
  assert(markup.includes('No career requirements were identified'));
  assert(markup.includes('Showing 0 of 0 requirements.'));
  assert(!markup.includes('type="radio"'));
  assert(markup.includes('It does not mean you lack the skill'));
});

test('requirement cards retain evidence but remove legacy guidance and repetitive rationale', () => {
  const { RequirementCard } = require('./features/analysis/components/RequirementCard.js');
  const data = result();
  for (const index of [0, 1]) {
    const markup = render(React.createElement(RequirementCard, {
      requirement: data.requirements[index], assessment: data.assessments[index], snapshot: { cv: CV, jd: JD },
    }));
    assert(markup.includes(data.assessments[index].status));
    assert(markup.includes('Review supporting evidence'));
    assert(!markup.includes('Make this evidence clearer'));
    assert(!markup.includes('What you can do next'));
    assert(!markup.includes('Clarify your actual experience'));
    assert(!markup.includes('Relevant evidence.'));
    assert(!markup.includes('Characters '));
  }
});

test('long evidence collapses by Unicode code points and keeps the exact original quotation', () => {
  const { EvidenceList } = require('./features/analysis/components/EvidenceList.js');
  for (const count of [280, 281]) {
    const quote = '🚀'.repeat(count);
    const source = `Intro\r\n${quote}\r\nEnd`;
    const evidence = span(source, quote);
    const before = JSON.stringify(evidence);
    const markup = render(React.createElement(EvidenceList, { title: 'From your CV', source, spans: [evidence] }));
    assert.equal(markup.includes('Read full quotation'), count > 280);
    assert(markup.includes(quote));
    assert.equal(JSON.stringify(evidence), before);
    if (count > 280) {
      assert(markup.includes('(281 characters)'));
      assert(!markup.includes('<details open'));
    }
  }
});

test('repeated activation and FetchAnalysis events never duplicate an in-flight poll', async () => {
  const pending = deferred();
  const h = harness({ fetchAnalysis: async (...args) => { h.calls.fetchAnalysis.push(args); return pending.promise; } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' });
  h.controller.activate(); h.controller.activate();
  await h.controller.dispatch({ type: 'FetchAnalysis' });
  assert.equal(h.calls.fetchAnalysis.length, 1);
  assert.equal(selectAnalysis(h.controller.getSnapshot()).canDelete, true);
  pending.resolve(view('processing')); await settle();
  assert.equal(h.controller.getSnapshot().flow.step, 'processing');
  assert.equal(h.timers.size, 1); h.controller.pause();
});

test('delete failure preserves the completed result, submitted snapshot and handle', async () => {
  const completed = view('completed');
  const h = harness({ fetchAnalysis: async () => completed, deleteAnalysis: async () => { throw new AnalysisRepositoryError(503); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  assert.equal(h.controller.getSnapshot().flow.status, 'success');
  const context = getAnalysisContext(h.controller.getSnapshot().flow);
  await h.controller.dispatch({ type: 'DeleteAnalysis' });
  const state = h.controller.getSnapshot();
  assert.equal(state.flow.status, 'failure'); assert.equal(state.flow.reason, 'delete');
  assert.equal(getAnalysisContext(state.flow), context);
  const selected = selectAnalysis(state);
  assert.equal(selected.screen.result.result, completed.result);
  assert.equal(selected.screen.result.snapshot, context.snapshot);
  assert.equal(selected.screen.handle, context.accepted);
  assert.equal(selected.canDelete, true); assert.equal(selected.canRetryPoll, true);
  h.controller.pause();
});

test('finally from an old poll cannot clear the newer request handle', async () => {
  const old = deferred(), current = deferred();
  const h = harness({ fetchAnalysis: async (...args) => {
    h.calls.fetchAnalysis.push(args);
    return h.calls.fetchAnalysis.length === 1 ? old.promise : current.promise;
  } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' });
  h.controller.pause(); h.controller.activate();
  old.reject(new Error('late error')); await settle();
  assert.equal(h.controller.getSnapshot().flow.status, 'loading');
  assert.equal(h.timers.size, 0);
  h.controller.pause();
  assert(h.calls.fetchAnalysis[1][1].aborted);
  current.resolve(view('completed')); await settle();
  assert.notEqual(h.controller.getSnapshot().flow.status, 'success');
});

test('policy refresh resets consent and ignores an older policy response', async () => {
  const old = deferred(), current = deferred(); let count = 0;
  const h = harness({ getPolicy: () => ++count === 1 ? old.promise : current.promise });
  h.controller.activate();
  const refresh = h.controller.dispatch({ type: 'FetchPolicy' });
  assert.equal(h.controller.getSnapshot().draft.consent, false);
  old.resolve({ ...policy, policy_version: 'stale' }); await settle();
  assert.equal(h.controller.getSnapshot().policy.status, 'loading');
  current.resolve(policy); await refresh;
  assert.equal(h.controller.getSnapshot().policy.status, 'success');
  assert.equal(h.controller.getSnapshot().policy.value.policy_version, policy.policy_version);
  h.controller.dispatch({ type: 'UpdateConsent', value: true });
  await h.controller.dispatch({ type: 'FetchPolicy' });
  assert.equal(h.controller.getSnapshot().draft.consent, false); h.controller.pause();
});

test('only allowed events leave submission_unknown; polling cannot trigger another POST', async () => {
  const h = harness({ addAnalysis: async (...args) => { h.calls.addAnalysis.push(args); throw new AnalysisRepositoryError(null, 'network'); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' });
  h.controller.dispatch({ type: 'UpdateText', field: 'cv', value: 'replacement' });
  h.controller.dispatch({ type: 'UpdateConsent', value: true });
  await h.controller.dispatch({ type: 'FetchAnalysis' });
  await h.controller.dispatch({ type: 'AddAnalysis' });
  assert.equal(h.controller.getSnapshot().flow.reason, 'submission_unknown');
  assert.equal(h.controller.getSnapshot().draft.cv, CV);
  assert.equal(h.calls.addAnalysis.length, 1); assert.equal(h.calls.fetchAnalysis.length, 0);
  h.controller.dispatch({ type: 'AcknowledgeUnknownSubmission' });
  assert.equal(h.controller.getSnapshot().draft.consent, false);
  h.controller.pause();
});

test('the actual lifecycle connection clears memory, removes listeners and supports StrictMode reconnect', async () => {
  const { connectAnalysisLifecycle } = require('./features/analysis/hooks/useAnalysis.js');
  const listeners = new Map();
  const target = {
    addEventListener: (type, callback) => listeners.set(type, callback),
    removeEventListener: (type, callback) => { assert.equal(listeners.get(type), callback); listeners.delete(type); },
  };
  const h = harness();
  let cleanup = connectAnalysisLifecycle(h.controller, target);
  await h.ready();
  let prevented = false;
  const event = { preventDefault() { prevented = true; }, returnValue: undefined };
  listeners.get('beforeunload')(event);
  assert(prevented); assert.equal(event.returnValue, '');
  listeners.get('pagehide')();
  assert.equal(h.controller.getSnapshot().draft.cv, '');
  assert.equal(getAnalysisContext(h.controller.getSnapshot().flow), null);
  listeners.get('pageshow')(); await settle();
  cleanup(); assert.equal(listeners.size, 0);
  cleanup = connectAnalysisLifecycle(h.controller, target);
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  listeners.get('pageshow')(); await settle();
  assert.equal(h.calls.addAnalysis.length, 1); assert.equal(h.calls.fetchAnalysis.length, 1);
  cleanup(); assert.equal(h.timers.size, 0); assert.equal(listeners.size, 0);
  assert.equal(selectAnalysis(h.controller.getSnapshot()).hasPrivateData, false);
});

test('LoadingSpinner is decorative and respects reduced motion without inventing progress', () => {
  const { LoadingSpinner } = require('./components/ui/LoadingSpinner.js');
  const markup = render(React.createElement(LoadingSpinner));
  assert(markup.includes('aria-hidden="true"'));
  assert(markup.includes('motion-safe:animate-spin'));
  assert(!markup.includes('progressbar')); assert(!/\d+%/.test(markup));
});

test('pagehide revokes an accepted in-flight analysis from memory without resuming its handle', async () => {
  const { connectAnalysisLifecycle } = require('./features/analysis/hooks/useAnalysis.js');
  const listeners = new Map();
  const target = { addEventListener: (name, fn) => listeners.set(name, fn), removeEventListener: name => listeners.delete(name) };
  const pending = deferred();
  const h = harness({ fetchAnalysis: async (...args) => { h.calls.fetchAnalysis.push(args); return pending.promise; } });
  const cleanup = connectAnalysisLifecycle(h.controller, target);
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' });
  listeners.get('pagehide')();
  assert(h.calls.fetchAnalysis[0][1].aborted);
  assert.equal(selectAnalysis(h.controller.getSnapshot()).hasPrivateData, false);
  listeners.get('pageshow')(); pending.resolve(view('completed')); await settle();
  assert.equal(h.controller.getSnapshot().flow.status, 'initial');
  assert.equal(getAnalysisContext(h.controller.getSnapshot().flow), null);
  assert.equal(h.calls.addAnalysis.length, 1); assert.equal(h.calls.fetchAnalysis.length, 1);
  assert.equal(h.timers.size, 0); cleanup();
});

test('server final failure is a terminal state and cannot be polled or submitted again implicitly', async () => {
  const h = harness({ fetchAnalysis: async (...args) => { h.calls.fetchAnalysis.push(args); return view('failed'); } });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  assert.equal(h.controller.getSnapshot().flow.status, 'failure');
  assert.equal(h.controller.getSnapshot().flow.reason, 'server');
  assert.equal(selectAnalysis(h.controller.getSnapshot()).canRetryPoll, false);
  assert.equal(selectAnalysis(h.controller.getSnapshot()).canDelete, true);
  await h.controller.dispatch({ type: 'FetchAnalysis' });
  await h.controller.dispatch({ type: 'AddAnalysis' });
  h.controller.pause(); h.controller.activate(); await settle();
  assert.equal(h.calls.fetchAnalysis.length, 1); assert.equal(h.calls.addAnalysis.length, 1);
  assert.equal(h.timers.size, 0); h.controller.pause();
});

test('finally from an old AddAnalysis cannot clear the newer submission request', async () => {
  const old = deferred(), current = deferred();
  const h = harness({ addAnalysis: async (...args) => {
    h.calls.addAnalysis.push(args);
    return h.calls.addAnalysis.length === 1 ? old.promise : current.promise;
  } });
  await h.ready();
  const first = h.controller.dispatch({ type: 'AddAnalysis' });
  h.controller.pause(); h.controller.activate();
  h.controller.dispatch({ type: 'AcknowledgeUnknownSubmission' });
  h.controller.dispatch({ type: 'UpdateConsent', value: true });
  const second = h.controller.dispatch({ type: 'AddAnalysis' });
  old.resolve(accepted); await first;
  assert.equal(h.controller.getSnapshot().flow.step, 'submitting');
  assert.equal(h.calls.addAnalysis.length, 2); assert.equal(h.calls.fetchAnalysis.length, 0);
  assert.equal(h.calls.addAnalysis[1][1].aborted, false);
  h.controller.pause(); assert(h.calls.addAnalysis[1][1].aborted);
  current.resolve(accepted); await second;
  assert.equal(h.controller.getSnapshot().flow.reason, 'submission_unknown');
  assert.equal(h.calls.fetchAnalysis.length, 0);
});

test('flow factories preserve input context and the original result without mutation', () => {
  const { analysisFlow } = require('./features/analysis/state/analysisState.js');
  const snapshot = Object.freeze({ cv: CV, jd: JD });
  const completed = view('completed');
  const context = Object.freeze({ accepted, snapshot, lastView: completed });
  const original = JSON.stringify(context);
  for (const [factory, step] of [
    [analysisFlow.queued, 'queued'], [analysisFlow.processing, 'processing'],
    [analysisFlow.retrying, 'retrying'], [analysisFlow.deleting, 'deleting'],
  ]) {
    const flow = factory(context);
    assert.equal(flow.status, 'loading'); assert.equal(flow.step, step);
    assert.equal(flow.analysis, context);
  }
  assert.equal(analysisFlow.submitting(snapshot).snapshot, snapshot);
  assert.equal(analysisFlow.submissionUnknown(snapshot).snapshot, snapshot);
  assert.equal(analysisFlow.submissionUnknown(snapshot, 'Interrupted').message, 'Interrupted');
  const success = analysisFlow.success(context, completed);
  assert.equal(success.status, 'success');
  assert.equal(success.analysis.lastView, completed);
  assert.equal(success.analysis.snapshot, snapshot);
  assert.equal(success.analysis.accepted, accepted);
  for (const factory of [analysisFlow.pollFailed, analysisFlow.unavailable, analysisFlow.serverFailed, analysisFlow.deleteFailed]) {
    const flow = factory(context, 'Safe message');
    assert.equal(flow.status, 'failure'); assert.equal(flow.analysis, context);
  }
  assert.deepEqual(analysisFlow.initial(), { status: 'initial' });
  assert.deepEqual(analysisFlow.initial('Notice'), { status: 'initial', message: 'Notice' });
  assert.equal(analysisFlow.submitRejected('Rejected').message, 'Rejected');
  assert.equal(analysisFlow.deleted().notice, 'deleted');
  assert.equal(JSON.stringify(context), original);
});

test('emitFlow retains draft and policy through submission, polling and failed deletion', async () => {
  const states = [view('processing'), view('pending', { code: 'LLM_READ_TIMEOUT' }), view('completed')];
  const h = harness({
    fetchAnalysis: async () => states.shift(),
    deleteAnalysis: async () => { throw new AnalysisRepositoryError(403); },
  });
  await h.ready();
  const original = h.controller.getSnapshot();
  const flows = [];
  const unsubscribe = h.controller.subscribe(() => {
    const current = h.controller.getSnapshot();
    assert.equal(current.draft, original.draft);
    assert.equal(current.policy, original.policy);
    flows.push(current.flow);
  });
  await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  await h.tick(); await h.tick();
  assert.deepEqual(flows.map(flow => flow.status === 'loading' ? flow.step : flow.status),
    ['submitting', 'queued', 'processing', 'retrying', 'success']);
  const completedContext = getAnalysisContext(h.controller.getSnapshot().flow);
  await h.controller.dispatch({ type: 'DeleteAnalysis' });
  assert.equal(h.controller.getSnapshot().flow.reason, 'delete');
  assert.equal(getAnalysisContext(h.controller.getSnapshot().flow), completedContext);
  assert.equal(selectAnalysis(h.controller.getSnapshot()).screen.result.result, completedContext.lastView.result);
  unsubscribe(); h.controller.pause();
});

// 실제 HTTP 계약과 브라우저의 Window timer 수신자 제약을 함께 검증합니다.
const browserPending = {
  analysis_id: '1e64c364-d3fc-4d7d-b015-034c1cb17929',
  task_id: 'c645d80b-25a3-44dd-b174-23e83ed68f90',
  status: 'pending', expires_at: '2026-11-27T15:50:38.651790Z', result: null, error: null,
};

function browserTimers(t) {
  const originalSet = globalThis.setTimeout, originalClear = globalThis.clearTimeout;
  const timers = new Map(); let sequence = 0;
  globalThis.setTimeout = function (callback) {
    if (this !== undefined && this !== globalThis) throw new TypeError('Illegal invocation');
    timers.set(++sequence, callback);
    return sequence;
  };
  globalThis.clearTimeout = function (timer) {
    if (this !== undefined && this !== globalThis) throw new TypeError('Illegal invocation');
    timers.delete(timer);
  };
  t.after(() => { globalThis.setTimeout = originalSet; globalThis.clearTimeout = originalClear; });
  return timers;
}

async function browserAnalysis(t, responses) {
  const timers = browserTimers(t), calls = [];
  const admission = { ...accepted, ...browserPending,
    status_url: `/api/v1/analyses/${browserPending.analysis_id}` };
  mockFetch(t, (url, options) => {
    calls.push({ url, method: options.method ?? 'GET' });
    if (url.endsWith('/policy')) return json(policy);
    if (options.method === 'POST') return json(admission, 202);
    if (options.method === 'DELETE') return new Response(null, { status: 204 });
    assert(responses.length, 'Unexpected duplicate GET');
    return json(responses.shift());
  });
  const controller = new AnalysisController();
  controller.activate(); await settle();
  controller.dispatch({ type: 'UpdateText', field: 'cv', value: CV });
  controller.dispatch({ type: 'UpdateText', field: 'jd', value: JD });
  controller.dispatch({ type: 'UpdateConsent', value: true });
  await controller.dispatch({ type: 'AddAnalysis' }); await settle();
  return { controller, timers, calls, async tick() {
    assert.equal(timers.size, 1);
    const [key, callback] = timers.entries().next().value;
    timers.delete(key); callback(); await settle();
  } };
}

test('real pending JSON polls through browser timers, processing, retry and completion', async t => {
  const h = await browserAnalysis(t, [browserPending,
    { ...browserPending, status: 'processing' },
    { ...browserPending, error: { code: 'LLM_HTTP_ERROR', http_status: '503', stage: 'comparison' } },
    { ...browserPending, status: 'completed', result: result() }]);
  assert.equal(h.controller.getSnapshot().flow.step, 'queued');
  assert.equal(h.timers.size, 1);
  await h.tick(); assert.equal(h.controller.getSnapshot().flow.step, 'processing');
  await h.tick(); assert.equal(h.controller.getSnapshot().flow.step, 'retrying');
  await h.tick(); assert.equal(h.controller.getSnapshot().flow.status, 'success');
  assert.equal(h.timers.size, 0);
  assert.equal(h.calls.filter(call => call.method === 'POST').length, 1);
  assert.equal(h.calls.filter(call => call.method === 'GET' && !call.url.endsWith('/policy')).length, 4);
});

test('browser timer cancellation preserves deletion and page exit safety', async t => {
  const h = await browserAnalysis(t, [browserPending]);
  assert.equal(h.timers.size, 1);
  await h.controller.dispatch({ type: 'DeleteAnalysis' });
  assert.equal(h.timers.size, 0);
  assert.equal(h.controller.getSnapshot().flow.notice, 'deleted');
  h.controller.pause();
});

test('browser polling stops at server failure and on page exit', async t => {
  const h = await browserAnalysis(t, [browserPending,
    { ...browserPending, status: 'failed', error: { code: 'LLM_HTTP_ERROR' } }]);
  await h.tick();
  assert.equal(h.controller.getSnapshot().flow.reason, 'server');
  assert.equal(h.timers.size, 0);
  h.controller.pause();
});

test('real pending contract accepts nulls but rejects malformed dates, IDs and missing fields', async t => {
  let data = browserPending;
  mockFetch(t, () => json(data));
  const signal = new AbortController().signal;
  assert.deepEqual(await analysisRepository.fetchAnalysis(browserPending.analysis_id, signal), browserPending);
  for (const change of [v => { v.expires_at = 'invalid'; }, v => { v.analysis_id = 'invalid'; },
    v => { v.task_id = 'invalid'; }, v => { delete v.result; }, v => { delete v.error; },
    v => { v.status = 'completed'; }]) {
    data = { ...browserPending }; change(data);
    await assert.rejects(analysisRepository.fetchAnalysis(browserPending.analysis_id, signal), e => e.kind === 'invalid');
  }
});

test('page exit cancels a scheduled browser poll and clears private state', async t => {
  const h = await browserAnalysis(t, [browserPending]);
  assert.equal(h.timers.size, 1);
  h.controller.pause();
  h.controller.dispatch({ type: 'ClearScreen' });
  assert.equal(h.timers.size, 0);
  assert.equal(h.controller.getSnapshot().draft.cv, '');
  assert.equal(getAnalysisContext(h.controller.getSnapshot().flow), null);
});

test('valid UUIDs belonging to a different analysis or task still stop polling', async t => {
  let data = browserPending;
  mockFetch(t, () => json(data));
  for (const field of ['analysis_id', 'task_id']) {
    data = { ...browserPending, [field]: '11111111-1111-1111-1111-111111111111' };
    const h = harness({
      addAnalysis: async () => ({ ...accepted, ...browserPending }),
      fetchAnalysis: analysisRepository.fetchAnalysis,
    });
    await h.ready();
    await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
    assert.equal(h.controller.getSnapshot().flow.reason, 'poll');
    assert.equal(h.timers.size, 0);
  }
});

test('public results accept prompt versions 1, 2 and 3 without changing evidence validation', async t => {
  let data = view('completed');
  mockFetch(t, () => json(data));
  const signal = new AbortController().signal;
  for (const version of ['1', '2', '3']) {
    data = view('completed'); data.result.prompt_version = version;
    const parsed = await analysisRepository.fetchAnalysis(aid, signal);
    assert.equal(parsed.result.prompt_version, version);
    assert(resultEvidenceMatches({ cv: CV, jd: JD }, parsed.result));
  }
  for (const version of ['4', '5', '6', '7', 1, 2, 3, null]) {
    data = view('completed'); data.result.prompt_version = version;
    await assert.rejects(analysisRepository.fetchAnalysis(aid, signal), error => error.kind === 'invalid');
  }
  for (const version of ['1', '2', '3']) {
    data = view('completed'); data.result.prompt_version = version;
    data.result.assessments[0].cv_evidence[0].quote = 'Invented experience';
    const parsed = await analysisRepository.fetchAnalysis(aid, signal);
    assert.equal(resultEvidenceMatches({ cv: CV, jd: JD }, parsed.result), false);
  }
});

function resultV4() {
  const data = result();
  data.schema_version = '2'; data.prompt_version = '4';
  data.responsibilities = [{ id: 'd1', text: 'Support business reporting.', jd_evidence: [span(JD, 'Python services')] }];
  delete data.cv_suggestions;
  for (const item of data.assessments) delete item.rationale;
  return data;
}

test('v4 responses are accepted and responsibilities participate in exact evidence verification', async t => {
  let data = { ...view('completed'), result: resultV4() };
  mockFetch(t, () => json(data));
  const signal = new AbortController().signal;
  const parsed = await analysisRepository.fetchAnalysis(aid, signal);
  assert(resultEvidenceMatches({ cv: CV, jd: JD }, parsed.result));
  data.result.responsibilities[0].jd_evidence[0].quote = 'Invented responsibility';
  const untrusted = await analysisRepository.fetchAnalysis(aid, signal);
  assert.equal(resultEvidenceMatches({ cv: CV, jd: JD }, untrusted.result), false);
});

test('v4 rejects responsibilities matching fields, invalid versions, duplicate IDs and legacy generation fields', async t => {
  let data;
  mockFetch(t, () => json(data));
  const signal = new AbortController().signal;
  for (const change of [
    r => { r.schema_version = '1'; }, r => { r.prompt_version = '3'; },
    r => { r.responsibilities[0].status = 'MATCHED'; },
    r => { r.responsibilities[0].importance = 'REQUIRED'; },
    r => { r.responsibilities[0].cv_evidence = []; },
    r => { r.responsibilities.push(r.responsibilities[0]); },
    r => { r.responsibilities[0].jd_evidence = []; },
    r => { delete r.responsibilities; },
    r => { r.cv_suggestions = []; }, r => { r.assessments[0].rationale = 'Generated claim'; },
    r => { r.question = 'Generated question'; }, r => { r.rationale = 'Generated rationale'; },
  ]) {
    data = { ...view('completed'), result: resultV4() }; change(data.result);
    await assert.rejects(analysisRepository.fetchAnalysis(aid, signal), e => e.kind === 'invalid');
  }
});

test('v4 responsibility evidence mismatch prevents success and further polling', async () => {
  const data = resultV4();
  data.responsibilities[0].jd_evidence[0].start += 1;
  const h = harness({ fetchAnalysis: async () => ({ ...view('completed'), result: data }) });
  await h.ready(); await h.controller.dispatch({ type: 'AddAnalysis' }); await settle();
  assert.equal(h.controller.getSnapshot().flow.reason, 'poll');
  assert.equal(h.timers.size, 0);
});

test('results provide accessible local tabs, one limits notice, no suggestions or offsets', () => {
  const markup = render(React.createElement(AnalysisResults, { result: resultV4(), snapshot: { cv: CV, jd: JD } }));
  assert.equal((markup.match(/role="tab"/g) || []).length, 2);
  assert.equal((markup.match(/role="tabpanel"/g) || []).length, 2);
  assert.equal((markup.match(/aria-selected="true"/g) || []).length, 1);
  assert(markup.includes('Requirements') && markup.includes('Responsibilities'));
  assert(markup.includes('1 responsibility identified.'));
  assert.equal((markup.match(/UNVERIFIED means/g) || []).length, 1);
  assert(!markup.includes('Characters ') && !markup.includes('end exclusive'));
  assert(!markup.includes('What you can do next') && !markup.includes('Make this evidence clearer'));
});

test('responsibility list preserves German source and has no assessment or importance', () => {
  const { ResponsibilityList } = require('./features/analysis/components/AnalysisResults.js');
  const source = 'Sie verwalten Benutzerkonten.\r\n';
  const items = [{ id: 'd1', text: 'Benutzerkonten verwalten', jd_evidence: [span(source, 'Sie verwalten Benutzerkonten.')] }];
  const markup = render(React.createElement(ResponsibilityList, { items, source }));
  assert(markup.includes('Sie verwalten Benutzerkonten.'));
  assert(!/MATCHED|UNVERIFIED|Required|Preferred|Characters/.test(markup));
  const empty = render(React.createElement(ResponsibilityList, { items: [], source }));
  assert(empty.includes('No responsibilities were identified'));
  const legacy = render(React.createElement(ResponsibilityList, { items: [], source, legacy: true }));
  assert(legacy.includes('not extracted in this older analysis'));
});


test('schema 2 preserves v4/v5/v6 reads and accepts v7 with the same strict evidence contract', async t => {
  let data;
  mockFetch(t, () => json(data));
  const signal = new AbortController().signal;
  for (const version of ['4', '5', '6', '7']) {
    data = { ...view('completed'), result: { ...resultV4(), prompt_version: version } };
    const parsed = await analysisRepository.fetchAnalysis(aid, signal);
    assert.equal(parsed.result.prompt_version, version);
    assert(resultEvidenceMatches({ cv: CV, jd: JD }, parsed.result));
    data.result.responsibilities[0].jd_evidence[0].quote = 'Invented duty';
    const invalidEvidence = await analysisRepository.fetchAnalysis(aid, signal);
    assert.equal(resultEvidenceMatches({ cv: CV, jd: JD }, invalidEvidence.result), false);
  }
  for (const version of ['8', 7, null]) {
    data = { ...view('completed'), result: { ...resultV4(), prompt_version: version } };
    await assert.rejects(analysisRepository.fetchAnalysis(aid, signal), e => e.kind === 'invalid');
  }
  data = { ...view('completed'), result: { ...resultV4(), prompt_version: '7' } };
  data.result.assessments[0].rationale = 'Unallowed field';
  await assert.rejects(analysisRepository.fetchAnalysis(aid, signal), e => e.kind === 'invalid');
});

test('Claude policy is shown and its explicit consent version is submitted without Gemini fallback', async t => {
  const claudePolicy = { ...policy, provider: 'Claude', policy_version: 'cv-match-claude-1',
    notice: 'Your CV and job description are sent to the Claude API for comparison.',
    provider_retention_notice: 'Claude API retention depends on account terms.',
    provider_policy_url: 'https://privacy.claude.com/' };
  const h = harness({ getPolicy: async () => claudePolicy });
  await h.ready();
  const markup = render(React.createElement(AnalysisPage, { controller: h.controller }));
  assert(markup.includes('Claude')); assert(markup.includes('https://privacy.claude.com/'));
  h.controller.pause();
  let submitted;
  mockFetch(t, (_url, options) => { submitted = JSON.parse(options.body); return json(accepted, 202); });
  await analysisRepository.addAnalysis({ cv_text: CV, jd_text: JD, consent: true, policy_version: claudePolicy.policy_version }, new AbortController().signal);
  assert.equal(submitted.policy_version, 'cv-match-claude-1'); assert.equal(submitted.consent, true);
});

test('Claude schema v2 keeps exact evidence checks and legacy provider restrictions', async t => {
  let data;
  mockFetch(t, () => json(data));
  const signal = new AbortController().signal;
  for (const version of ['4', '5', '6', '7']) {
    data = { ...view('completed'), result: { ...resultV4(), provider: 'claude', model: 'claude-haiku-5-5', prompt_version: version } };
    const parsed = await analysisRepository.fetchAnalysis(aid, signal);
    assert(resultEvidenceMatches({ cv: CV, jd: JD }, parsed.result));
    data.result.assessments[0].cv_evidence[0].quote = 'Invented experience';
    const invalidEvidence = await analysisRepository.fetchAnalysis(aid, signal);
    assert.equal(resultEvidenceMatches({ cv: CV, jd: JD }, invalidEvidence.result), false);
  }
  for (const version of ['1', '2', '3']) {
    data = { ...view('completed'), result: { ...result(), provider: 'claude', prompt_version: version } };
    await assert.rejects(analysisRepository.fetchAnalysis(aid, signal), e => e.kind === 'invalid');
  }
});
