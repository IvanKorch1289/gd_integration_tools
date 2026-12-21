// Нагрузочный профиль: один GET-маршрут по кругу.
//
// Запуск:
//   k6 run -e AUTH_TOKEN=<api-key> tests/perf/k6_action_routes.js
//   k6 run -e VUS=2 -e DURATION=30s -e TARGET_PATH=/health/live -e RPS_FLOOR=20 \
//     tests/perf/k6_action_routes.js
//
// TARGET_PATH и RPS_FLOOR задают целевой маршрут и порог RPS. Без учётных
// данных доступен публичный маршрут (CI: /health/live); профиль
// /api/v1/admin/routes требует API-ключ через AUTH_TOKEN.
//
// VUS и DURATION вместе задают плоский профиль вместо stages — smoke на
// shared-раннере. Пороги одинаковы в обоих режимах:
//   * http_req_duration p(95) < 200ms
//   * http_req_failed < 1%
//   * iteration RPS > RPS_FLOOR

import http from 'k6/http';
import { check } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const TARGET_PATH = __ENV.TARGET_PATH || '/api/v1/admin/routes';
const RPS_FLOOR = Number(__ENV.RPS_FLOOR || 1000);
const HEADERS = __ENV.AUTH_TOKEN ? { Authorization: `Bearer ${__ENV.AUTH_TOKEN}` } : {};
const VUS = Number(__ENV.VUS || 0);
const DURATION = __ENV.DURATION || '';

export const options = {
  ...(VUS > 0 && DURATION
    ? { vus: VUS, duration: DURATION }
    : {
        stages: [
          { duration: '20s', target: 50 },
          { duration: '60s', target: 100 },
          { duration: '20s', target: 0 },
        ],
      }),
  thresholds: {
    http_req_duration: ['p(95)<200'],
    http_req_failed: ['rate<0.01'],
    iterations: [`rate>${RPS_FLOOR}`],
  },
};

export default function () {
  const r = http.get(`${BASE_URL}${TARGET_PATH}`, { headers: HEADERS });
  check(r, { 'status 2xx/4xx': (resp) => resp.status >= 200 && resp.status < 500 });
}
