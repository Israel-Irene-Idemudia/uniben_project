// Pure validation, shared with Node tests. No numeric cohort/duration defaults.
export function configuration(env) {
  const required = key => { if (!env[key]) throw new Error(`Missing ${key}`); return env[key]; };
  if (required('LOAD_ACK') !== 'isolated-synthetic-staging') throw new Error('Staging acknowledgement required');
  const base = required('LOAD_BASE_URL');
  if (!/^https:\/\/[A-Za-z0-9.-]+(?::[0-9]+)?\/?$/.test(base)) throw new Error('Explicit HTTPS origin required');
  const vus = Number(required('LOAD_VUS'));
  if (!Number.isSafeInteger(vus) || vus < 1) throw new Error('Positive approved cohort required');
  const duration = required('LOAD_DURATION'), timeout = required('LOAD_TIMEOUT');
  if (![duration, timeout].every(v => /^[1-9][0-9]*(ms|s|m|h)$/.test(v))) throw new Error('Explicit durations required');
  const pause = Number(required('LOAD_PAUSE_SECONDS'));
  if (!Number.isFinite(pause) || pause < 0) throw new Error('Explicit nonnegative pacing required');
  const tokens = JSON.parse(required('LOAD_TOKENS_JSON'));
  if (!Array.isArray(tokens) || tokens.length < vus || tokens.some(t => typeof t !== 'string' || !t || /[\r\n]/.test(t)) || new Set(tokens).size !== tokens.length) throw new Error('Distinct synthetic account tokens required');
  const reads = JSON.parse(required('LOAD_READ_PATHS_JSON'));
  const allowed = new Set(['/me', '/me/progress', '/feed', '/news', '/past-questions/sessions', '/past-questions/performance', '/leaderboards/department/lifetime']);
  if (!Array.isArray(reads) || !reads.length || reads.some(p => !allowed.has(p))) throw new Error('Approved ordinary read paths required');
  const session = JSON.parse(required('LOAD_SESSION_CONFIG_JSON'));
  if (!session || Array.isArray(session) || !['practice', 'competitive'].includes(session.mode) || session.format !== 'objective' || !Number.isSafeInteger(session.question_count) || session.question_count < 1 || session.question_count > 1000 || (!session.topic && !session.course_id)) throw new Error('Authored objective session configuration required');
  if (session.mode === 'competitive' && (!Number.isSafeInteger(session.time_limit_seconds) || session.time_limit_seconds < 1)) throw new Error('Competitive duration required');
  const runId = required('LOAD_RUN_ID');
  if (!/^[A-Za-z0-9_-]{1,48}$/.test(runId)) throw new Error('Unique safe run ID required');
  return {base: base.replace(/\/$/, ''), vus, duration, timeout, pause, tokens, reads, session, runId};
}
