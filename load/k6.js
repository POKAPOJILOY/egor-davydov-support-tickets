import http from 'k6/http';
import { check } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const PROFILE = __ENV.PROFILE || 'mixed';
const unexpectedErrors = new Rate('unexpected_errors');
const loadHttpDuration = new Trend('load_http_duration', true);
const loadRequests = new Counter('load_requests');

export const options = {
  scenarios: {
    load: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.RATE || 1),
      timeUnit: '1s',
      duration: __ENV.DURATION || '30s',
      preAllocatedVUs: Number(__ENV.PREALLOCATED_VUS || 30),
      maxVUs: Number(__ENV.MAX_VUS || 300),
      exec: PROFILE === 'heavy' ? 'heavy' : 'mixed',
    },
  },
  thresholds: {
    load_http_duration: ['p(95)<500'],
    unexpected_errors: ['rate<0.01'],
  },
};

export function setup() {
  const response = http.post(`${BASE_URL}/api/auth/login`, JSON.stringify({username:'demo', password:'demo12345'}), {headers:{'Content-Type':'application/json'}});
  if (response.status !== 200) throw new Error(`Login failed: ${response.status} ${response.body}`);
  return {session: response.cookies.egor_davydov_session[0].value};
}

function request(data, method, path, expected, body = null) {
  const jar = http.cookieJar();
  jar.set(BASE_URL, 'egor_davydov_session', data.session);
  const response = http.request(method, `${BASE_URL}${path}`, body, {headers:{'Content-Type':'application/json'}, tags:{operation:path.split('?')[0]}});
  loadHttpDuration.add(response.timings.duration);
  loadRequests.add(1);
  const passed = check(response, {[`expected ${expected}`]: r => r.status === expected});
  unexpectedErrors.add(!passed);
  return response;
}

export function mixed(data) {
  const choice = Math.random();
  if (choice < 0.50) {
    const page = 1 + Math.floor(Math.random() * 5);
    request(data, 'GET', `/api/tickets?page=${page}&page_size=20`, 200);
  } else if (choice < 0.70) {
    const maximum = Number(__ENV.MAX_TICKET_ID || 300);
    request(data, 'GET', `/api/tickets/${1 + Math.floor(Math.random() * maximum)}`, 200);
  } else if (choice < 0.90) {
    request(data, 'GET', '/api/summary', 200);
  } else {
    const suffix = `${__VU}-${__ITER}-${Date.now()}`;
    request(data, 'POST', '/api/tickets', 201, JSON.stringify({title:`Нагрузочная заявка ${suffix}`, description:`Проверка записи в рамках смешанного профиля egor_davydov ${suffix}.`, category_id:1}));
  }
}

export function heavy(data) {
  request(data, 'GET', '/api/summary', 200);
}

export function handleSummary(data) {
  const output = __ENV.K6_SUMMARY || 'evidence/k6-summary.json';
  const metrics = Object.fromEntries(Object.entries(data.metrics).filter(([name]) => ['http_reqs','http_req_duration','load_http_duration','load_requests','unexpected_errors','dropped_iterations','iterations'].includes(name)));
  return {[output]: JSON.stringify(data, null, 2), stdout: `\n=== egor_davydov ${PROFILE} ===\n${JSON.stringify(metrics, null, 2)}\n`};
}
