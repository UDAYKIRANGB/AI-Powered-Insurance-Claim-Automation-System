# AI Power Insurance Claim Automation System

Multi-line insurance claims (2-wheeler, 4-wheeler, commercial, health, home) with OCR, AI damage analysis, fraud scoring,
adjuster review and payouts.

**Stack:** React (Vite) · Django REST Framework · SQLite (local) / MySQL (production) · Celery + Redis (production) · Tesseract OCR · OpenAI Vision (optional)

```
AI-Power-Insurance-Claim-Automation-System/
├── backend/    Django API (port 8000)
├── frontend/   React app  (port 3000)
└── docker-compose.yml   (optional full stack: MySQL + Redis + Celery)
```

## Run it in VS Code (2 terminals)

You need **Python 3.10+** and **Node.js 18+**. Open this folder in VS Code (File → Open Folder), then open two terminals (Terminal → New Terminal).

### Terminal 1: Backend
```bash
cd backend
python -m venv venv                 # Windows: py -m venv venv
venv\Scripts\activate               # Mac/Linux: source venv/bin/activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_demo          # creates demo users + policies
python manage.py runserver
```
Backend: http://localhost:8000 (health check: /api/health/, admin: /admin/).
No MySQL or Redis needed: `backend/.env` already uses SQLite and runs background tasks inline.

### Terminal 2: Frontend
```bash
cd frontend
npm install
npm run dev
```
Open **http://localhost:3000**

## Demo logins (created by `seed_demo`)
| Role | Email | Password |
|---|---|---|
| Policyholder | demo@insureai.com | Demo@12345 |
| Adjuster | adjuster@insureai.com | Adjuster@123 |
| Admin (Django admin) | admin@insureai.com | Admin@12345 |

## Try the full flow
1. Log in as the **policyholder** → *File a claim* → pick a policy → incident details → upload a damage photo (JPG/PNG) → submit.
2. The claim runs through OCR, AI analysis and fraud checks, then lands in the adjuster queue.
3. Sign out, log in as the **adjuster** → open the claim from the queue → *Approve*.
4. Log in as the policyholder again: the claim is **settled**, with timeline, notifications and a PDF report.

## Optional real features
- **Real AI damage analysis:** put `OPENAI_API_KEY=sk-...` in `backend/.env` (otherwise a rule-based fallback is used).
- **Real OCR on documents:** install Tesseract (Windows: https://github.com/UB-Mannheim/tesseract/wiki) and Poppler, then `pip install pytesseract pdf2image`.
- **Photo CDN / S3 / payments:** see `backend/.env.example` (Cloudinary, S3, RazorpayX keys).
- **Production stack:** `cp backend/.env.example backend/.env`, edit it, then `docker compose up --build`.

## Tests
```bash
cd backend
python manage.py test tests --settings=config.test_settings     # 22 tests
```

## Troubleshooting
- *PowerShell blocks `venv\Scripts\activate`*: run `Set-ExecutionPolicy -Scope Process Bypass` first.
- *`python` not found on Windows*: use `py` instead of `python`.
- *Frontend shows network errors*: make sure the backend (port 8000) is running.
- *Port in use*: `python manage.py runserver 8001` and change the proxy port in `frontend/vite.config.js`.

## Known limitations
Real OpenAI Vision, Cloudinary, S3, live RazorpayX and Tesseract on scanned documents are implemented but need your own keys/software to verify.
Bank account numbers are stored unencrypted: add field-level encryption before production use.
