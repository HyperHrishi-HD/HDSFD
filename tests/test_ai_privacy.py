import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# This suite must never reach a real provider: a stubbed transport answers.
os.environ['HDSFD_AI_RATE_LIMIT'] = '5000'
os.environ['HDSFD_AI_IGNORE_FILE_KEYS'] = '1'
for _env_key in ('GROQ_API_KEY', 'GEMINI_API_KEY', 'OPENROUTER_API_KEY'):
    os.environ.pop(_env_key, None)
os.environ['GEMINI_API_KEY'] = 'test-gemini-key'

import app as hdsfd  # noqa: E402


class FakeResponse:
    status_code = 200

    def __init__(self, text):
        self._text = text

    def json(self):
        return {
            'candidates': [{'content': {'parts': [{'text': self._text}]}}],
            'modelVersion': 'stub-gemini',
        }


CALLS = []


def fake_post(url, headers=None, json_body=None, timeout=None):
    CALLS.append({'url': url, 'body': json_body})
    return FakeResponse(
        '✅ **Task Created:** I added it to your workspace.\n\n'
        '```json\n{"actions": [{"type": "create_task", "title": "Review chemistry notes"}]}\n```'
    )


hdsfd.current_user = lambda: None
hdsfd._ai_post = fake_post

client = hdsfd.app.test_client()


def ask(prompt, context_enabled, context=None):
    payload = {
        'prompt': prompt,
        'username': 'Guest',
        'context': context if context is not None else ({'tasks': [{'title': 'Secret Task'}]} if context_enabled else None),
        'include_context': context_enabled,
        'allow_actions': context_enabled,
        'include_notes': context_enabled,
    }
    response = client.post('/api/gemini/generate', json=payload)
    assert response.status_code == 200, response.status_code
    return response.get_json()


# Context off: no actions, no command claims, no provider call at all.
calls_before = len(CALLS)
private = ask('Add task to review chemistry notes', False)
assert private['status'] == 'success', private
assert private['actions'] == [], private
assert 'Task Created' not in private['text'], private['text']
assert 'sticky note' not in private['text'].lower(), private['text']
assert 'Workspace actions are off' in private['text'], private['text']
assert len(CALLS) == calls_before, 'a privacy reply must not spend a provider call'

# Context on: the same command still works exactly as before.
shared = ask('Add task to review chemistry notes', True)
assert shared['status'] == 'success', shared
assert shared['actions'], shared
assert shared['actions'][0]['type'] == 'create_task', shared['actions']
assert shared['source'] == 'gemini', shared

# Turning the switch off must also stop an ordinary workspace question from
# being answered with private data.
private_question = ask('What are my tasks?', False)
assert private_question['actions'] == [], private_question
assert 'Secret Task' not in private_question['text'], private_question['text']

# A context-off academic question still reaches a provider, but the workspace
# snapshot must never travel with it.
calls_before = len(CALLS)
private_answer = ask('Explain the quadratic formula', False, context={'tasks': [{'title': 'Secret Task'}]})
assert private_answer['status'] == 'success', private_answer
assert 'Secret Task' not in json.dumps(CALLS[len(CALLS) - 1]['body']), 'context leaked while off'

# No key material may appear in any response body.
for body in (private, shared, private_question, private_answer):
    assert 'test-gemini-key' not in json.dumps(body), body

print('AI privacy: context-off blocks actions and data, context-on keeps commands working.')
