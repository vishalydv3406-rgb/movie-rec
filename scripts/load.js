// Run only against a local test stack. The public reads never create accounts.
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend } from 'k6/metrics';

const base = 'http://api:8000/api/v1';
const routes = [
  ['search', '/movies/search?query=star&limit=12'],
  ['filter', '/movies?genre=Drama&min_rating=7&sort=year&limit=20'],
  ['similar', '/recommendations/similar/862?limit=8'],
  ['details', '/movies/862'],
];
const durations = routes.map(([name]) => new Trend(name + '_ms', true));
export const options = {
  vus: 4, duration: '25s',
  summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max'],
  thresholds: {http_req_failed: ['rate==0'],checks: ['rate==1']},
};

export function setup() {
  for (const [, path] of routes) {
    const response = http.get(base + path, {timeout: '60s'});
    if (response.status !== 200) throw new Error('Warm-up failed for ' + path);
  }
}

export default function () {
  const index = (__ITER + __VU) % routes.length;
  const [name, path] = routes[index];
  const response = http.get(base + path, {tags: {name}});
  durations[index].add(response.timings.duration);
  check(response, {'nonempty result': r => r.status === 200 &&
    (name === 'details' ? r.json('tmdb_id') === 862 : r.json('items').length > 0)});
  sleep(0.25);
}
