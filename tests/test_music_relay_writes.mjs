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
assert.equal(kvAccesses, 0, 'a player resolve must not touch KV');

// 2. The same track again is an isolate hit with still no KV operation.
response = await call('/api/player', playerBody('dQw4w9WgXcQ'));
assert.equal(response.status, 200);
assert.equal(response.headers.get('X-HDSFD-Cache'), 'isolate');
assert.equal(kvAccesses, 0, 'a player cache hit must not touch KV');

// 3. A range request is proxied and performs no KV operation.
response = await call('/api/stream?url=' + encodeURIComponent('https://rr1.googlevideo.com/videoplayback?expire=1') + '&id=dQw4w9WgXcQ', {
  headers: Object.assign({ Range: 'bytes=0-10' }, ip('203.0.113.10')),
});
assert.equal(response.status, 206);
assert.ok((await response.text()).length > 0);
assert.equal(kvAccesses, 0, 'a stream must not touch KV');

// 4. A search miss is cached in isolate memory; the identical repeat is free.
response = await call('/api/search?q=dedupe%20query', { headers: ip('203.0.113.11') });
assert.equal(response.status, 200);
assert.equal(response.headers.get('X-HDSFD-Cache'), 'miss');
assert.equal(kvAccesses, 0, 'a search must not touch KV');
response = await call('/api/search?q=dedupe%20query', { headers: ip('203.0.113.11') });
assert.equal(response.status, 200);
assert.equal(response.headers.get('X-HDSFD-Cache'), 'isolate');
assert.equal(kvAccesses, 0, 'a repeated query must not touch KV');

// 5. A browser origin outside the app is rejected before any work.
response = await call('/api/player', {
  method: 'POST',
  headers: Object.assign({ Origin: 'https://evil.example' }, ip('203.0.113.12')),
  body: JSON.stringify({ videoId: 'dQw4w9WgXcQ' }),
});
assert.equal(response.status, 403);

// 6. A rapid resolve burst is capped and touches no KV.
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
assert.equal(kvAccesses, 0, 'a player burst must not touch KV');

// 7. A rapid search burst is capped and touches no KV.
limited = 0;
for (let index = 0; index < 25; index += 1) {
  response = await call('/api/search?q=burst%20' + index, { headers: ip('203.0.113.14') });
  if (response.status === 429) limited += 1;
}
assert.ok(limited > 0, 'a rapid search burst should hit the limit');
assert.equal(kvAccesses, 0, 'a search burst must not touch KV');

// 8. Health advertises the deployed write policy version.
response = await call('/api/health');
body = await response.json();
assert.equal(body.status, 'ok');
assert.equal(body.version, '1.2.0');

console.log('RELAY_WRITE_TESTS_OK', JSON.stringify({ kvAccesses, limited, fetches: calls.length }));
