import assert from 'node:assert/strict';

const page = `<!doctype html><html><body><script>
var ytInitialData = {"contents":{"twoColumnSearchResultsRenderer":{"primaryContents":{"sectionListRenderer":{"contents":[{"itemSectionRenderer":{"contents":[
{"videoRenderer":{"videoId":"dQw4w9WgXcQ","title":{"runs":[{"text":"Rick Astley - Never Gonna Give You Up"}]},"ownerText":{"runs":[{"text":"Rick Astley"}]},"lengthText":{"simpleText":"3:33"},"viewCountText":{"simpleText":"1.6B views"},"thumbnail":{"thumbnails":[{"url":"https://i.ytimg.com/vi/dQw4w9WgXcQ/hq.jpg"}]}}},
{"videoRenderer":{"videoId":"abcDEF12345","title":{"runs":[{"text":"Live from nowhere"}]},"ownerText":{"runs":[{"text":"Some Channel"}]},"badges":[{"metadataBadgeRenderer":{"label":"LIVE"}}]}},
{"videoRenderer":{"videoId":"dQw4w9WgXcQ","title":{"runs":[{"text":"Duplicate"}]},"ownerText":{"runs":[{"text":"Dup"}]}}}
]}}]}}}}};
</script></body></html>`;

let searchCalls = 0;
globalThis.fetch = async (url) => {
  const target = String(url);
  if (target.startsWith('https://www.youtube.com/results')) {
    searchCalls += 1;
    return new Response(page, { status: 200, headers: { 'Content-Type': 'text/html' } });
  }
  throw new Error('unexpected fetch: ' + target);
};

// A poisoned binding proves the relay never reaches for KV, even if one is
// accidentally left attached to the deployed script.
let kvAccesses = 0;
const env = {
  RELAY_CACHE: {
    async get() { kvAccesses += 1; throw new Error('KV must not be read'); },
    async put() { kvAccesses += 1; throw new Error('KV must not be written'); },
    async delete() { kvAccesses += 1; throw new Error('KV must not be deleted'); },
  },
};

const worker = (await import('../relay/worker.js')).default;
const call = (path, init) => worker.fetch(new Request('https://relay.example' + path, init), env);

// 1. A cold search goes to YouTube and returns the parsed result.
let response = await call('/api/search?q=cached%20query');
let body = await response.json();
assert.equal(response.status, 200);
assert.equal(response.headers.get('X-HDSFD-Cache'), 'miss');
assert.equal(body.status, 'success');
assert.equal(body.results.length, 1);
assert.equal(body.results[0].id, 'dQw4w9WgXcQ');
assert.equal(searchCalls, 1);

// 2. The isolate remembers it; no second YouTube call and no KV.
response = await call('/api/search?q=cached%20query');
body = await response.json();
assert.equal(response.status, 200);
assert.equal(body.cached, 'isolate');
assert.equal(response.headers.get('X-HDSFD-Cache'), 'isolate');
assert.equal(searchCalls, 1);

// 3. A live search parses ytInitialData, drops live entries and duplicates.
response = await call('/api/search?q=never%20gonna');
body = await response.json();
assert.equal(response.status, 200);
assert.equal(body.status, 'success');
assert.equal(body.results.length, 1);
assert.equal(body.results[0].id, 'dQw4w9WgXcQ');
assert.equal(body.results[0].title, 'Rick Astley - Never Gonna Give You Up');
assert.equal(body.results[0].channel, 'Rick Astley');
assert.equal(body.results[0].seconds, 213);
assert.equal(body.results[0].views, '1.6B views');
assert.equal(searchCalls, 2);

// 4. POST body and a lower limit both work.
response = await call('/api/search', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ q: 'another query', limit: 5 }),
});
body = await response.json();
assert.equal(response.status, 200);
assert.equal(body.query, 'another query');
assert.equal(searchCalls, 3);

// 5. Missing query is a 400, not a YouTube call.
response = await call('/api/search');
assert.equal(response.status, 400);
assert.equal(searchCalls, 3);

// 6. Wrong method is a 405.
response = await call('/api/search?q=x', { method: 'PUT' });
assert.equal(response.status, 405);

// 7. A YouTube failure is reported as a JSON 502 with an empty list.
globalThis.fetch = async () => new Response('nope', { status: 503 });
response = await call('/api/search?q=broken');
body = await response.json();
assert.equal(response.status, 502);
assert.equal(body.status, 'error');
assert.deepEqual(body.results, []);

// 8. Health advertises the new route and version.
globalThis.fetch = async () => { throw new Error('health must not fetch'); };
response = await call('/api/health');
body = await response.json();
assert.equal(body.status, 'ok');
assert.equal(body.version, '1.2.0');
assert.ok(body.routes.some(route => route.includes('/api/search')));
assert.equal(kvAccesses, 0, 'the relay must not touch KV');

console.log('MUSIC_RELAY_SEARCH_OK', JSON.stringify({ searchCalls, kvAccesses }));
