import http from 'k6/http';
import { check } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const PROFILE = __ENV.PROFILE || 'mixed';
const unexpectedErrors = new Rate('unexpected_errors');
const unexpectedResponses = new Counter('unexpected_responses');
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
      gracefulStop: '0s',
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
  const session = response.cookies.egor_davydov_session[0].value;
  const jar = http.cookieJar();
  jar.set(BASE_URL, 'egor_davydov_session', session);
  const open = http.get(`${BASE_URL}/api/tickets?status=in_work&page=1&page_size=100`);
  if (open.status !== 200) throw new Error(`Open ticket lookup failed: ${open.status} ${open.body}`);
  const openTicketIds = open.json('items').map(item => item.id);
  if (openTicketIds.length === 0) throw new Error('The dataset contains no in_work tickets');
  return {session, openTicketIds};
}

function request(data, method, path, expected, body = null, operation = null) {
  const jar = http.cookieJar();
  jar.set(BASE_URL, 'egor_davydov_session', data.session);
  const name = operation || path.split('?')[0];
  const response = http.request(method, `${BASE_URL}${path}`, body, {headers:{'Content-Type':'application/json'}, tags:{operation:name}});
  loadHttpDuration.add(response.timings.duration, {operation:name});
  loadRequests.add(1, {operation:name});
  const passed = check(response, {[`expected ${expected}`]: r => r.status === expected}, {operation:name});
  unexpectedErrors.add(!passed, {operation:name});
  if (!passed) {
    unexpectedResponses.add(1, {operation:name, status:String(response.status)});
    console.error(`egor_davydov unexpected response: operation=${name} status=${response.status} body=${response.body.slice(0, 300)}`);
  }
  return response;
}

function openTicket(data) {
  return data.openTicketIds[Math.floor(Math.random() * data.openTicketIds.length)];
}

export function mixed(data) {
  const choice = Math.random();
  if (choice < 0.30) {
    const page = 1 + Math.floor(Math.random() * 5);
    request(data, 'GET', `/api/tickets?page=${page}&page_size=20`, 200, null, 'ticket_list');
  } else if (choice < 0.48) {
    const maximum = Number(__ENV.MAX_TICKET_ID || 300);
    request(data, 'GET', `/api/tickets/${1 + Math.floor(Math.random() * maximum)}`, 200, null, 'ticket_card');
  } else if (choice < 0.60) {
    const suffix = `${__VU}-${__ITER}-${Date.now()}`;
    request(data, 'POST', `/api/tickets/${openTicket(data)}/comments`, 201, JSON.stringify({body:`egor_davydov комментарий ${suffix}`}), 'comment_create');
  } else if (choice < 0.70) {
    const suffix = `${__VU}-${__ITER}-${Date.now()}`;
    request(data, 'POST', '/api/tickets', 201, JSON.stringify({title:`Нагрузочная заявка ${suffix}`, description:`Проверка записи egor_davydov ${suffix}.`, category_id:1}), 'ticket_create');
  } else if (choice < 0.78) {
    request(data, 'PATCH', `/api/tickets/${openTicket(data)}/status`, 200, JSON.stringify({status:'in_work'}), 'status_update');
  } else if (choice < 0.85) {
    request(data, 'GET', '/api/summary', 200, null, 'category_summary');
  } else if (choice < 0.90) {
    request(data, 'GET', '/api/categories', 200, null, 'categories');
  } else if (choice < 0.95) {
    request(data, 'GET', '/api/auth/me', 200, null, 'auth_me');
  } else {
    request(data, 'GET', '/api/health', 200, null, 'health');
  }
}

export function heavy(data) {
  request(data, 'GET', '/api/summary', 200, null, 'category_summary');
}

export function handleSummary(data) {
  const output = __ENV.K6_SUMMARY || 'evidence/k6-summary.json';
  const names = ['http_reqs','http_req_duration','load_http_duration','load_requests','unexpected_errors','unexpected_responses','dropped_iterations','iterations'];
  const metrics = Object.fromEntries(Object.entries(data.metrics).filter(([name]) => names.includes(name) || names.some(base => name.startsWith(`${base}{`))));
  return {[output]: JSON.stringify(data, null, 2), stdout: `\n=== egor_davydov ${PROFILE} ===\n${JSON.stringify(metrics, null, 2)}\n`};
}
