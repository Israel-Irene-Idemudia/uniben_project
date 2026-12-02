// Pure configuration validation; no approved cohort or audio SLA is invented.
export function release2Configuration(env) {
  const need = key => { if (!env[key]) throw new Error(`Missing ${key}`); return env[key]; };
  if (need('LOAD_ACK') !== 'isolated-synthetic-staging') throw new Error('Isolated staging acknowledgement required');
  const base = need('LOAD_BASE_URL').replace(/\/$/, '');
  if (!/^https:\/\/[A-Za-z0-9.-]+(?::[0-9]+)?$/.test(base) || base !== need('LOAD_APPROVED_ORIGIN').replace(/\/$/, '')) throw new Error('Reviewed HTTPS origin required');
  if (/^https:\/\/(?:api\.|www\.)?skholar\.site(?::|$)|^https:\/\/skholar\.onrender\.com(?::|$)/i.test(base)) throw new Error('Known production origin forbidden');
  const vus = Number(need('LOAD_VUS'));
  if (!Number.isSafeInteger(vus) || vus < 1) throw new Error('Approved cohort required');
  const duration = need('LOAD_DURATION'), timeout = need('LOAD_TIMEOUT');
  if (![duration, timeout].every(value => /^[1-9][0-9]*(ms|s|m|h)$/.test(value))) throw new Error('Explicit durations required');
  const pause = Number(need('LOAD_PAUSE_SECONDS')), audioP95 = Number(need('LOAD_AUDIO_P95_MS'));
  if (!Number.isFinite(pause) || pause < 0 || !Number.isFinite(audioP95) || audioP95 <= 0) throw new Error('Explicit pacing and audio SLA required');
  const students = JSON.parse(need('LOAD_R2_STUDENTS_JSON'));
  if (!Array.isArray(students) || students.length < vus || students.some(row => !row || typeof row.token !== 'string' || !row.token || /[\r\n]/.test(row.token) ||
      ['room_id', 'course_id', 'section_id'].some(field => !Number.isSafeInteger(row[field]) || row[field] < 1)) ||
      new Set(students.map(row => row.token)).size !== students.length) throw new Error('Distinct synthetic members and approved content fixtures required');
  const runId = need('LOAD_RUN_ID');
  if (!/^[A-Za-z0-9_-]{1,48}$/.test(runId)) throw new Error('Unique safe run ID required');
  return {base, vus, duration, timeout, pause, audioP95, students, runId};
}
