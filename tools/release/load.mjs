// Prepared k6 journey. Never run against production/shared databases.
import http from 'k6/http';
import { check, fail, sleep } from 'k6';
import { Counter, Trend } from 'k6/metrics';
import { configuration } from './load-config.mjs';

const config = configuration(__ENV);
const failures = new Counter('unexpected_responses');
const reads = new Trend('ordinary_read_ms', true);
export const options = {
  vus: config.vus, duration: config.duration,
  thresholds: {ordinary_read_ms: ['p(95)<500'], unexpected_responses: ['count==0']},
  // Keep dynamic UUIDs and tokens out of exported metrics.
  systemTags: ['status', 'method', 'name', 'scenario'],
};

export default function () {
  const prefix = `${config.runId}-${__VU}-${__ITER}`;
  const headers = {'Authorization': `Bearer ${config.tokens[__VU-1]}`, 'Content-Type': 'application/json'};
  const request = (method, path, body, name, suffix, expected) => {
    const response = http.request(method, `${config.base}/api/v1${path}`, body === null ? null : JSON.stringify(body), {
      headers: {...headers, 'Idempotency-Key': `${prefix}-${suffix}`}, timeout: config.timeout, tags: {name},
    });
    const ok = check(response, {[name]: r => r.status === expected});
    failures.add(ok ? 0 : 1);
    if (!ok) fail(`Unexpected response for ${name}`); // Never log body, URL or token.
    return response;
  };
  for (const path of config.reads) {
    const response = request('GET', path, null, `read ${path}`, 'read', 200);
    reads.add(response.timings.duration);
  }
  const started = request('POST', '/past-questions/sessions', config.session, 'session start', 'start', 201).json();
  if (!started.id || !Array.isArray(started.questions) || !started.questions.length) fail('Invalid issued session');
  for (const question of started.questions) {
    if (!Array.isArray(question.options) || !question.options.length) fail('Missing issued options');
    request('PUT', `/past-questions/sessions/${started.id}/answers/${question.id}`, {selected_option_ids: [question.options[0].id]}, 'session answer', `answer-${question.id}`, 200);
  }
  request('POST', `/past-questions/sessions/${started.id}/submit`, {}, 'session submit', 'submit', 200);
  sleep(config.pause);
}
