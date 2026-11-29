"""Contract tests for the Google-only /api/chat backend.

Runs against a throwaway SQLite file and a stubbed HTTP seam, so no provider
is ever called and no API key is required.
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

WORKDIR = tempfile.mkdtemp(prefix='hdsfd-ai-chat-')
os.environ['HDSFD_DB_PATH'] = os.path.join(WORKDIR, 'test.db')
os.environ['HDSFD_AI_RATE_LIMIT'] = '20'
# The repo's secrets_config.json must never leak a real key into this suite.
os.environ['HDSFD_AI_IGNORE_FILE_KEYS'] = '1'
for _env_key in ('GEMINI_API_KEY', 'GEMINI_API_KEYS', 'GEMINI_MODEL'):
    os.environ.pop(_env_key, None)

import app as hdsfd  # noqa: E402

client = hdsfd.app.test_client()


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


def gemini_reply(text, model='stub-gemini'):
    return FakeResponse(200, {
        'candidates': [{'content': {'parts': [{'text': text}]}}],
        'modelVersion': model,
    })


def clear_keys():
    for env_key in ('GEMINI_API_KEY', 'GEMINI_API_KEYS', 'GEMINI_MODEL'):
        os.environ.pop(env_key, None)


def use_keys(**keys):
    clear_keys()
    for env_key, value in keys.items():
        os.environ[env_key] = value


def reset_ai_state(pool=None):
    """Clears the shared pool, cooldowns and round-robin cursor."""
    clear_keys()
    hdsfd.GEMINI_KEY_POOL = list(pool or [])
    hdsfd._gemini_key_index = 0
    hdsfd._gemini_cooldowns.clear()


def ask(prompt='hello', headers=None, **extra):
    payload = {'prompt': prompt}
    payload.update(extra)
    return client.post('/api/chat', json=payload, headers=headers or {})


def reset_rate_ledger():
    conn = hdsfd.get_db()
    conn.execute('DELETE FROM ai_rate_events')
    conn.commit()
    conn.close()


def test_not_configured():
    reset_ai_state()
    response = ask('hello')
    assert response.status_code == 200, response.status_code
    assert response.is_json, response.content_type
    assert response.get_json() == {
        'status': 'error',
        'message': 'AI is not configured on the server yet.',
    }, response.get_json()


def test_malformed_and_empty():
    response = client.post('/api/chat', data='{not json', content_type='application/json')
    assert response.status_code == 200, response.status_code
    assert response.is_json, response.content_type
    assert response.get_json()['status'] == 'error', response.get_json()

    reset_ai_state(['key-one'])
    empty = ask('   ')
    assert empty.status_code == 200
    assert empty.get_json() == {'status': 'error', 'message': 'Prompt is required'}


def test_google_keys_failover_with_header_auth():
    reset_ai_state(['key-two', 'key-three'])
    os.environ['GEMINI_API_KEY'] = 'key-one'
    seen = []

    def fake_post(url, headers=None, json_body=None, timeout=None):
        seen.append({'url': url, 'headers': headers or {}, 'body': json_body})
        if (headers or {}).get('x-goog-api-key') == 'key-one':
            return FakeResponse(429, {'error': {'status': 'RESOURCE_EXHAUSTED'}})
        return gemini_reply('From the second key')

    hdsfd._ai_post = fake_post
    body = ask('Explain photosynthesis').get_json()
    assert body['status'] == 'success', body
    assert body['source'] == 'gemini', body
    assert body['text'] == 'From the second key', body
    assert len(seen) == 2, seen
    assert [item['headers'].get('x-goog-api-key') for item in seen] == ['key-one', 'key-two']
    for item in seen:
        assert 'key=' not in item['url'], 'keys must never travel in the URL'
        assert 'x-goog-api-key' in item['headers'], item['headers']
    for secret in ('key-one', 'key-two', 'key-three'):
        assert secret not in json.dumps(body), 'key leaked into the response'


def test_model_fallback_on_404():
    reset_ai_state()
    os.environ['GEMINI_API_KEY'] = 'key-one'
    seen = []

    def fake_post(url, headers=None, json_body=None, timeout=None):
        seen.append(url)
        if 'gemini-flash-lite-latest' in url:
            return FakeResponse(404, {'error': {'status': 'NOT_FOUND'}})
        return gemini_reply('From the full flash model')

    hdsfd._ai_post = fake_post
    body = ask('Explain mitosis').get_json()
    assert body['status'] == 'success', body
    assert body['text'] == 'From the full flash model', body
    assert len(seen) == 2, seen
    assert 'gemini-flash-lite-latest' in seen[0], seen
    assert 'gemini-flash-latest' in seen[1], seen


def test_429_key_is_parked_for_the_next_message():
    reset_ai_state(['key-two'])
    os.environ['GEMINI_API_KEY'] = 'key-one'
    seen = []

    def fake_post(url, headers=None, json_body=None, timeout=None):
        key = (headers or {}).get('x-goog-api-key')
        seen.append(key)
        if key == 'key-one':
            return FakeResponse(429, {'error': {'status': 'RESOURCE_EXHAUSTED'}})
        return gemini_reply('ok')

    hdsfd._ai_post = fake_post
    assert ask('first').get_json()['status'] == 'success'
    assert seen == ['key-one', 'key-two'], seen
    assert hdsfd._ai_key_is_cooling('key-one'), 'the 429 key must be parked'

    seen.clear()
    assert ask('second').get_json()['status'] == 'success'
    assert seen == ['key-two'], 'a cooling key must not be tried again immediately'


def test_all_keys_fail_returns_fallback():
    reset_ai_state(['key-two'])
    os.environ['GEMINI_API_KEY'] = 'key-one'
    hdsfd._ai_post = lambda url, headers=None, json_body=None, timeout=None: FakeResponse(500, {})
    body = ask('Explain mitosis').get_json()
    assert body == {
        'status': 'fallback',
        'use_local_fallback': True,
        'text': '',
        'actions': [],
    }, body


def test_all_keys_cooling_returns_fallback_immediately():
    reset_ai_state(['key-two'])
    os.environ['GEMINI_API_KEY'] = 'key-one'
    hdsfd._ai_cool_key('key-one')
    hdsfd._ai_cool_key('key-two')
    called = []

    def fake_post(url, headers=None, json_body=None, timeout=None):
        called.append(url)
        return gemini_reply('should not be reached')

    hdsfd._ai_post = fake_post
    body = ask('Explain mitosis').get_json()
    assert body == {
        'status': 'fallback',
        'use_local_fallback': True,
        'text': '',
        'actions': [],
    }, body
    assert called == [], 'an exhausted pool must not retry cooling keys'


def test_prompt_is_capped():
    reset_ai_state()
    os.environ['GEMINI_API_KEY'] = 'key-one'
    captured = {}

    def fake_post(url, headers=None, json_body=None, timeout=None):
        captured['body'] = json_body
        return gemini_reply('ok')

    hdsfd._ai_post = fake_post
    body = ask('x' * 4001).get_json()
    assert body['status'] == 'success', body
    assert len(captured['body']['contents'][-1]['parts'][0]['text']) == 4000


def test_system_prompt_uses_gemini_system_instruction():
    reset_ai_state()
    os.environ['GEMINI_API_KEY'] = 'key-one'
    captured = {}

    def fake_post(url, headers=None, json_body=None, timeout=None):
        captured['body'] = json_body
        return gemini_reply('ok')

    hdsfd._ai_post = fake_post
    assert ask('Explain the quadratic formula').get_json()['status'] == 'success'
    system = captured['body']['systemInstruction']['parts'][0]['text']
    assert 'HDSFD' in system
    assert 'json' in system.lower(), 'the action schema must be in the system prompt'


def test_context_is_capped_and_keeps_newest():
    huge = {
        'tasks': [{'title': 'task-%d' % i, 'details': 'x' * 300} for i in range(400)],
        'notes': [{'title': 'note-%d' % i, 'text': 'y' * 300} for i in range(400)],
    }
    trimmed = hdsfd._ai_trim_context(huge)
    assert len(json.dumps(trimmed, ensure_ascii=False)) <= hdsfd.AI_CONTEXT_LIMIT
    assert trimmed['tasks'][-1]['title'] == 'task-399', 'newest task must survive'
    assert trimmed['notes'][-1]['title'] == 'note-399', 'newest note must survive'


def test_privacy_gate():
    reset_ai_state()
    os.environ['GEMINI_API_KEY'] = 'key-one'
    captured = {}

    def fake_post(url, headers=None, json_body=None, timeout=None):
        captured['body'] = json_body
        return gemini_reply(
            'Answer.\n```json\n{"actions": [{"type": "create_note", "text": "x"}]}\n```'
        )

    hdsfd._ai_post = fake_post
    body = ask(
        'Explain the quadratic formula',
        include_context=False,
        allow_actions=False,
        context={'tasks': [{'title': 'Secret Task'}]},
    ).get_json()
    assert body['status'] == 'success', body
    assert body['actions'] == [], body
    assert 'create_note' not in body['text'], body['text']
    assert 'Secret Task' not in json.dumps(captured['body']), 'context leaked while off'


def test_rate_limit_ip():
    reset_ai_state()
    os.environ['GEMINI_API_KEY'] = 'key-one'
    os.environ['HDSFD_AI_RATE_LIMIT'] = '3'
    hdsfd._ai_post = lambda url, headers=None, json_body=None, timeout=None: gemini_reply('ok')
    reset_rate_ledger()

    for _ in range(3):
        assert ask('count me').get_json()['status'] == 'success'
    limited = ask('one more').get_json()
    assert limited == {
        'status': 'fallback',
        'use_local_fallback': True,
        'text': '',
        'actions': [],
    }, limited
    os.environ['HDSFD_AI_RATE_LIMIT'] = '20'


def test_rate_limit_username():
    reset_ai_state()
    os.environ['GEMINI_API_KEY'] = 'key-one'
    os.environ['HDSFD_AI_RATE_LIMIT'] = '2'
    hdsfd._ai_post = lambda url, headers=None, json_body=None, timeout=None: gemini_reply('ok')
    reset_rate_ledger()

    # Other suites stub current_user at import; pin the owner for this test.
    previous_current_user = hdsfd.current_user
    hdsfd.current_user = lambda: 'rate-tester'
    try:
        for _ in range(2):
            assert client.post('/api/chat', json={'prompt': 'hi'}).get_json()['status'] == 'success'

        # A different IP must not reset the signed-in user's quota.
        response = client.post(
            '/api/chat',
            json={'prompt': 'hi'},
            environ_base={'REMOTE_ADDR': '10.9.9.9'},
        )
        assert response.get_json()['status'] == 'fallback', response.get_json()
    finally:
        hdsfd.current_user = previous_current_user
        os.environ['HDSFD_AI_RATE_LIMIT'] = '20'


def main():
    tests = [
        test_not_configured,
        test_malformed_and_empty,
        test_google_keys_failover_with_header_auth,
        test_model_fallback_on_404,
        test_429_key_is_parked_for_the_next_message,
        test_all_keys_fail_returns_fallback,
        test_all_keys_cooling_returns_fallback_immediately,
        test_prompt_is_capped,
        test_system_prompt_uses_gemini_system_instruction,
        test_context_is_capped_and_keeps_newest,
        test_privacy_gate,
        test_rate_limit_ip,
        test_rate_limit_username,
    ]
    for test in tests:
        test()
        print('ok  ' + test.__name__)
    print('AI chat: Google-only chain, header auth, model fallback, cooldowns and privacy hold.')


if __name__ == '__main__':
    try:
        main()
    finally:
        shutil.rmtree(WORKDIR, ignore_errors=True)
