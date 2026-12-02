import test from 'node:test';
import assert from 'node:assert/strict';
import { release2Configuration } from './r2-load-config.mjs';
const fixture = () => ({LOAD_ACK: 'isolated-synthetic-staging', LOAD_BASE_URL: 'https://synthetic-staging.example',
  LOAD_APPROVED_ORIGIN: 'https://synthetic-staging.example', LOAD_VUS: '1', LOAD_DURATION: '1m', LOAD_TIMEOUT: '5s',
  LOAD_PAUSE_SECONDS: '1', LOAD_AUDIO_P95_MS: '750', LOAD_RUN_ID: 'synthetic-check',
  LOAD_R2_STUDENTS_JSON: JSON.stringify([{token: 'synthetic-token', room_id: 1, course_id: 2, section_id: 3}])});
test('accepts explicitly authored synthetic journey', () => assert.equal(release2Configuration(fixture()).students[0].course_id, 2));
test('rejects missing acknowledgement and SLA', () => {
  for (const key of ['LOAD_ACK', 'LOAD_AUDIO_P95_MS', 'LOAD_APPROVED_ORIGIN']) {
    const env = fixture(); delete env[key]; assert.throws(() => release2Configuration(env));
  }
});
test('rejects known production and mismatched origins', () => {
  const env = fixture(); env.LOAD_BASE_URL = env.LOAD_APPROVED_ORIGIN = 'https://api.skholar.site';
  assert.throws(() => release2Configuration(env));
  const mismatch = fixture(); mismatch.LOAD_APPROVED_ORIGIN = 'https://other.example';
  assert.throws(() => release2Configuration(mismatch));
});
test('requires distinct enough synthetic members', () => {
  const env = fixture(); env.LOAD_VUS = '2'; assert.throws(() => release2Configuration(env));
  const rows = JSON.parse(env.LOAD_R2_STUDENTS_JSON); rows.push(rows[0]); env.LOAD_R2_STUDENTS_JSON = JSON.stringify(rows);
  assert.throws(() => release2Configuration(env));
});
