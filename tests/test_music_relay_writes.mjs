import assert from 'node:assert/strict';

// YouTube surface used by the worker: the embed page for visitorData, the
// Innertube player response, and the search results page.
const visitorHtml = '<!doctype html><html><script>var ytcfg = {"visitorData":"test-visitor"};</script></html>';
const playerJson = {
  playabilityStatus: { status: 'OK' },
  videoDetails: { title: 'Test Track', author: 'Test Channel', lengthSeconds: '120' },
  streamingData: {
    expiresInSeconds: 3600,
    adaptiveFormats: [{
      mimeType: 'audio/mp4; codecs="mp4a.40.2"',
      url: 'https://rr1.googlevideo.com/videoplayback?expire=1',
      bitrate: 128000,
      contentLength: '1024',
    }],
  },
};
const searchPage = `<!doctype html><html><body><script>
var ytInitialData = {"contents":{"twoColumnSearchResultsRenderer":{"primaryContents":{"sectionListRenderer":{"contents":[
{"itemSectionRenderer":{"contents":[{"videoRenderer":{"videoId":"dQw4w9WgXcQ","title":{"runs":[{"text":"Result"}]},"ownerText":{"runs":[{"text":"Channel"}]},"lengthText":{"simpleText":"3:33"}}}]}}
]}}}}};
</script></body></html>`;

const calls = [];
globalThis.fetch = async (input, init) => {
  const url = String(input);
  calls.push(url);
  if (url.startsWith('https://www.youtube.com/embed/')) {
    return new Response(visitorHtml, { status: 200, headers: { 'Content-Type': 'text/html' } });
  }
  if (url.startsWith('https://www.youtube.com/youtubei/v1/player')) {
    return new Response(JSON.stringify(playerJson), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }
  if (url.startsWith('https://www.youtube.com/results')) {
    return new Response(searchPage, { status: 200, headers: { 'Content-Type': 'text/html' } });
  }
  if (url.startsWith('https://rr1.googlevideo.com/videoplayback')) {
    return new Response('audio-bytes', { status: 206, headers: { 'Content-Type': 'audio/mp4', 'Content-Range': 'bytes 0-10/11' } });
  }
  throw new Error('unexpected fetch: ' + url);
};

const store = new Map();
let gets = 0;
let puts = 0;
let deletes = 0;
const kv = {
  async get(key) { gets += 1; return store.has(key) ? store.get(key) : null; },
  async put(key, value) { puts += 1; store.set(key, value); },
  async delete(key) { deletes += 1; store.delete(key); },
};
const pending = [];
const ctx = { waitUntil(promise) { pending.push(Promise.resolve(promise)); } };

const worker = (await import('../relay/worker.js')).default;
const call = (path, init) => worker.fetch(new Request('https://relay.example' + path, init), { RELAY_CACHE: kv }, ctx);
const ip = value => ({ 'CF-Connecting-IP': value });
const playerBody = videoId => ({
  method: 'POST',
  headers: ip('203.0.113.10'),
  body: JSON.stringify({ videoId }),
});

// 1. A cold resolve returns playable audio and performs no KV operation.
let response = await call('/api/player', playerBody('dQw4w9WgXcQ'));
let body = await response.json();
assert.equal(response.status, 200);
assert.equal(response.headers.get('X-HDSFD-Cache'), 'miss');
assert.equal(body.audio.length, 1);
assert.equal(puts, 0, 'a player resolve must not write KV');
assert.equal(deletes, 0, 'a player resolve must not delete KV');

// 2. The same track again is an isolate hit with still no KV operation.
response = await call('/api/player', playerBody('dQw4w9WgXcQ'));
assert.equal(response.status, 200);
assert.equal(response.headers.get('X-HDSFD-Cache'), 'isolate');
assert.equal(puts, 0);
assert.equal(gets, 0, 'player resolves must not read KV either');

// 3. A range request is proxied and performs no KV operation.
response = await call('/api/stream?url=' + encodeURIComponent('https://rr1.googlevideo.com/videoplayback?expire=1') + '&id=dQw4w9WgXcQ', {
  headers: Object.assign({ Range: 'bytes=0-10' }, ip('203.0.113.10')),
});
assert.equal(response.status, 206);
assert.ok((await response.text()).length > 0);
assert.equal(puts, 0);
assert.equal(deletes, 0);

// 4. A search miss writes one entry; the identical repeat writes nothing.
const beforeSearch = puts;
response = await call('/api/search?q=dedupe%20query', { headers: ip('203.0.113.11') });
assert.equal(response.status, 200);
assert.equal(response.headers.get('X-HDSFD-Cache'), 'write');
assert.equal(puts, beforeSearch + 1);
response = await call('/api/search?q=dedupe%20query', { headers: ip('203.0.113.11') });
assert.equal(response.status, 200);
assert.equal(response.headers.get('X-HDSFD-Cache'), 'isolate');
assert.equal(puts, beforeSearch + 1, 'a repeated query inside the TTL must not write');

// 5. A browser origin outside the app is rejected before any work.
response = await call('/api/player', {
  method: 'POST',
  headers: Object.assign({ Origin: 'https://evil.example' }, ip('203.0.113.12')),
  body: JSON.stringify({ videoId: 'dQw4w9WgXcQ' }),
});
assert.equal(response.status, 403);

// 6. A rapid resolve burst is capped and still writes zero KV entries.
const beforeBurst = puts;
let limited = 0;
for (let index = 0; index < 25; index += 1) {
  const id = 'burst' + String(index).padStart(6, '0');
  response = await call('/api/player', {
    method: 'POST',
    headers: ip('203.0.113.13'),
    body: JSON.stringify({ videoId: id }),
  });
  if (response.status === 429) limited += 1;
}
assert.ok(limited > 0, 'a rapid player burst should hit the limit');
assert.equal(puts, beforeBurst, 'a player burst must not write KV');

// 7. A rapid search burst writes at most one entry per allowed request.
const beforeSearchBurst = puts;
limited = 0;
for (let index = 0; index < 25; index += 1) {
  response = await call('/api/search?q=burst%20' + index, { headers: ip('203.0.113.14') });
  if (response.status === 429) limited += 1;
}
assert.ok(limited > 0, 'a rapid search burst should hit the limit');
assert.ok(puts - beforeSearchBurst <= 10, 'a search burst must be bounded by the burst size');

// 8. Health advertises the deployed write policy version.
response = await call('/api/health');
body = await response.json();
assert.equal(body.status, 'ok');
assert.equal(body.version, '1.1.0');

await Promise.all(pending);
console.log('RELAY_WRITE_TESTS_OK', JSON.stringify({ gets, puts, deletes, limited, fetches: calls.length }));
