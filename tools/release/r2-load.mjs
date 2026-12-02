// Prepared only. Never run against production/shared databases.
import http from 'k6/http';
import { check, fail, sleep } from 'k6';
import { Counter, Trend } from 'k6/metrics';
import { release2Configuration } from './r2-load-config.mjs';

const config = release2Configuration(__ENV);
const errors = new Counter('unexpected_responses');
const reads = new Trend('ordinary_read_ms', true);
const audio = new Trend('audio_range_ms', true);
export const options = {vus: config.vus, duration: config.duration,
  thresholds: {ordinary_read_ms: ['p(95)<500'], audio_range_ms: [`p(95)<${config.audioP95}`], unexpected_responses: ['count==0']},
  systemTags: ['status', 'method', 'name', 'scenario']};

export default function () {
  const student = config.students[__VU-1];
  const headers = {'Authorization': `Bearer ${student.token}`, 'Content-Type': 'application/json'};
  const send = (method, path, name, expected, body=null, extra={}) => {
    const response = http.request(method, `${config.base}/api/v1${path}`, body === null ? null : JSON.stringify(body),
      {headers: {...headers, ...extra, 'Idempotency-Key': `${config.runId}-${__VU}-${__ITER}-${name}`}, timeout: config.timeout, tags: {name}});
    const ok = check(response, {[name]: row => row.status === expected});
    errors.add(ok ? 0 : 1);
    if (!ok) fail(`Unexpected response for ${name}`); // Never log body/token/student IDs.
    return response;
  };
  for (const [path, name] of [[`/classrooms/${student.room_id}`, 'room'], [`/classrooms/${student.room_id}/assignments`, 'assignments'],
      [`/classrooms/${student.room_id}/courses`, 'room-courses'], [`/learning/courses/${student.course_id}`, 'course']]) {
    reads.add(send('GET', path, name, 200).timings.duration);
  }
  audio.add(send('GET', `/learning/sections/${student.section_id}/audio/original`, 'audio-range', 206, null, {'Range': 'bytes=0-4095'}).timings.duration);
  send('PATCH', `/learning/sections/${student.section_id}/progress`, 'position', 200, {position_seconds: 1});
  sleep(config.pause);
}
