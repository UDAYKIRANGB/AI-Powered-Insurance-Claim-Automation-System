"""Checks which Gemini models answer an IMAGE request from your machine (the same kind of call the app makes).

Run from the backend folder with the venv active:   python check_gemini.py
Prints model name, result and seconds. It never prints your key. Delete this file when you are done.
"""
import base64
import io
import os
import time

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

import requests  # noqa: E402
from django.conf import settings  # noqa: E402
from PIL import Image  # noqa: E402

from apps.ai_engine.services import gemini_models  # noqa: E402

if not settings.GEMINI_API_KEY:
    raise SystemExit('GEMINI_API_KEY is not set in backend/.env')

buffer = io.BytesIO()
Image.new('RGB', (64, 64), (200, 30, 30)).save(buffer, 'PNG')
png = base64.b64encode(buffer.getvalue()).decode()
body = {'contents': [{'parts': [{'text': 'What is the main colour of this image? Answer with one word.'},
                                {'inline_data': {'mime_type': 'image/png', 'data': png}}]}]}

models = list(dict.fromkeys(gemini_models() + ['gemini-3.8-flash', 'gemini-3.6-flash', 'gemini-3.5-flash', 'gemini-3.5-flash-lite', 'gemini-3.1-flash-lite']))
working = []
for model in models:
    start = time.time()
    try:
        r = requests.post(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                          headers={'x-goog-api-key': settings.GEMINI_API_KEY}, json=body, timeout=20)
        note = ''
        if r.status_code == 200:
            working.append(model)
            note = r.json()['candidates'][0]['content']['parts'][0].get('text', '').strip()[:30]
        print(f'{model:28} {r.status_code}  {time.time() - start:4.1f}s  {note}')
    except requests.RequestException as exc:
        print(f'{model:28} {type(exc).__name__}  {time.time() - start:4.1f}s')

print()
print('200 = answers image requests. 503 / ReadTimeout = overloaded right now. 404 = not available to your account. 400 / 403 = key problem.')
if working:
    print('Put this in backend/.env, then restart the backend:')
    print('GEMINI_MODELS=' + ','.join(working))
else:
    print('No model answered. Google is overloaded for you right now: try again later. The app keeps working on its fallback.')
