# AI Power Insurance Claim Automation System

A full-stack web app for filing and processing insurance claims. A policyholder files a claim and uploads evidence; the system reads the documents (OCR), checks the photos with a vision model, scores the claim for fraud, and either approves small clean claims on its own or sends everything else to a human adjuster. It covers five lines of insurance: **two-wheeler, four-wheeler, commercial vehicle, health and home**.

**Live demo:** https://ai-powered-insurance-frontend.onrender.com
(Hosted on Render's free plan. If nobody has used it for a while it goes to sleep, so the first load can take about a minute. Demo data is wiped whenever the server restarts.)

| Role | Email | Password |
|---|---|---|
| Policyholder | demo@insureai.com | Demo@12345 |
| Adjuster | adjuster@insureai.com | Adjuster@123 |
| Senior adjuster | senior@insureai.com | Senior@12345 |

These are throw-away demo accounts. Please don't upload real personal documents to the live site. The AI photo check (Gemini) is switched off on the public demo to protect a free API quota, so claims there use the rule-based fallback. The screenshots below are from a local run with Gemini turned on.

---

## Screenshots

<table>
  <tr>
    <td><img src="https://res.cloudinary.com/uqubvvty/image/upload/v1796968520/Screenshot_2026-12-11_111326_vmjgg6.png" alt="Policyholder dashboard" width="420"><br><sub>Policyholder dashboard</sub></td>
    <td><img src="https://res.cloudinary.com/uqubvvty/image/upload/v1796968699/Screenshot_2026-12-11_111836_rnjctf.png" alt="Filing a claim" width="420"><br><sub>Filing a claim</sub></td>
  </tr>
  <tr>
    <td><img src="https://res.cloudinary.com/uqubvvty/image/upload/v1796968831/Screenshot_2026-12-11_112059_iaqjro.png" alt="Documents with OCR results" width="420"><br><sub>Uploaded documents, with the OCR result next to each one</sub></td>
    <td><img src="https://res.cloudinary.com/uqubvvty/image/upload/v1796968892/Screenshot_2026-12-11_112000_ddtlke.png" alt="Adjuster dashboard and review queue" width="420"><br><sub>Adjuster dashboard and review queue</sub></td>
  </tr>
  <tr>
    <td><img src="[docs/screenshots/ai-analysis.png](https://res.cloudinary.com/uqubvvty/image/upload/v1796968928/Screenshot_2026-12-11_112106_xfubtw.png)" alt="AI analysis with fraud flags" width="420"><br><sub>What the adjuster sees: AI analysis, fraud score and the reasons behind it</sub></td>
    <td><img src="https://res.cloudinary.com/uqubvvty/image/upload/v1796968928/Screenshot_2026-12-11_112106_xfubtw.png" alt="Unrelated photo caught by the vision model" width="420"><br><sub>An unrelated photo caught by the vision check</sub></td>
  </tr>
  <tr>
    <td><img src="https://res.cloudinary.com/uqubvvty/image/upload/v1796968983/Screenshot_2026-12-11_112155_ongtx7.png" alt="Adjuster review form" width="420"><br><sub>Adjuster decision form</sub></td>
    <td><img src="https://res.cloudinary.com/uqubvvty/image/upload/v1796968998/Screenshot_2026-12-11_112257_exvkhv.png" alt="Claim timeline after settlement" width="420"><br><sub>What the claimant sees: timeline, payout and PDF report</sub></td>
  </tr>
</table>

---

## How a claim moves through the system

```mermaid
flowchart LR
    A[Claimant files a claim and uploads evidence] --> B[Upload checks: type, size, real file content]
    B --> C[OCR with Tesseract]
    C --> D[Photo analysis with Gemini vision]
    D --> E[Cost estimate and fraud rules]
    E -->|low risk, minor, under 15,000 rupees| F[Auto-approve]
    E -->|everything else| G[Adjuster queue]
    G --> H[Approve, reject or ask for more info]
    F --> I[Payout]
    H --> I
    I --> J[Settled, with a PDF report]
```

Every status change goes through one function that checks the move is allowed, locks the claim row, and writes an audit entry. A claim can't jump from "draft" to "settled", and two people can't change it at the same moment.

## What it does

**For the claimant**
- Register, log in, and see their policies and claims
- File a claim in three steps: incident details, evidence, review and submit
- Upload photos and documents (JPG, PNG, WEBP or PDF, up to 10 MB each)
- Follow a timeline for every claim, get in-app notifications, add bank details after approval, and download a PDF decision report

**For the adjuster**
- A review queue sorted by SLA deadline and fraud score (48-hour target)
- For each claim: severity, AI estimate, fraud score with the reasons, and which engine produced the analysis
- Approve, reject, or ask the claimant for more information
- Claims with a high fraud score go to the senior adjuster; the rest go to whoever has the fewest open claims

**Behind the scenes**
- **OCR** reads FIRs, hospital bills, discharge summaries, RC copies and repair estimates, and fills in empty claim fields
- **Cross-checks** compare what the OCR read with what the claimant typed (bill total, FIR date, vehicle registration, diagnosis)
- **Vision model** (Gemini) decides whether the photo really shows the claimed damage, and lists what's damaged
- **Duplicate photo detection** catches the same image, or a lightly edited copy, used in another claim
- **Fallback:** if the AI service is slow, busy or down, the claim still goes through on a rule-based analysis, and the adjuster screen says so

## Fraud rules and routing

Each rule adds points. 60 or more is high risk, 28 to 59 is medium, below 28 is low.

| Rule | Points |
|---|---|
| Claimed amount is above the policy cover | 35 |
| Claim filed within 30 days of the policy starting (12 points if within 90 days) | 30 |
| Same or similar photo used in another claim | 30 |
| Three or more other claims in the past year | 25 |
| Bill or repair estimate is more than 10% below the claimed amount | 25 |
| Photos don't show the claimed damage (vision model) | 25 |
| No FIR for theft, burglary or hit-and-run | 22 |
| Description doesn't match the diagnosis on the bill (health) | 20 |
| FIR date doesn't match the incident date | 20 |
| Same-day discharge for a major procedure (health) | 18 |
| Large claim on a property older than 20 years | 15 |
| Claim is over 60% of the insured value | 12 |
| Incident between midnight and 5 AM | 10 |
| RC registration number doesn't match the insured vehicle | 30 |

A claim is auto-approved only if all of these hold: low risk, minor damage, estimate under ₹15,000, model confidence of at least 83%, the photo is relevant, and it isn't theft, fire, burglary, hit-and-run, overturning or a critical illness. Everything else goes to a person. All thresholds can be changed with environment variables.

Some guardrails for adjusters: they can't approve more than the claimant asked for or more than the policy cover, and approving more than 50% above the AI estimate requires a written justification.

## Tech stack

| Layer | What I used |
|---|---|
| Frontend | React 18, Vite, React Router, Axios |
| Backend | Django 5.2, Django REST Framework, SimpleJWT |
| Database | SQLite for local use and the live demo, MySQL in the Docker Compose setup |
| Background work | Celery with Redis (runs inline when `CELERY_EAGER=True`, which is how the live demo runs) |
| OCR | Tesseract with pdf2image and Poppler for PDFs |
| Vision | Google Gemini (OpenAI is also supported); rule-based fallback |
| Files | Local disk by default; S3 and Cloudinary support is written but not tested with real accounts |
| Reports | ReportLab PDFs |
| Hosting | Render (backend in Docker, frontend as a static site) |

## Run it locally

You need **Python 3.12 or newer** and **Node.js 18 or newer**. Open the folder in VS Code and use two terminals.

**Terminal 1: backend**
```bash
cd backend
python -m venv venv                  # Windows: py -m venv venv
venv\Scripts\activate                # Mac/Linux: source venv/bin/activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_demo           # creates the demo users and policies
python manage.py runserver
```

**Terminal 2: frontend**
```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. The local `backend/.env` uses SQLite and runs background tasks inline, so you don't need MySQL or Redis.

`seed_demo` also creates `admin@insureai.com` / `Admin@12345` for the Django admin at http://localhost:8000/admin/. That account is only created locally.

### Optional: real OCR
Install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and, for PDFs, [Poppler](https://github.com/oschwartz10612/poppler-windows), and make sure both are on your PATH. Without them the app still works; documents just aren't read.

### Optional: real photo analysis
Create a free key in [Google AI Studio](https://aistudio.google.com) and add it to `backend/.env`:
```
GEMINI_API_KEY=your-key
GEMINI_MODELS=gemini-3.5-flash-lite,gemini-3.6-flash
VISION_TOTAL_SECONDS=25
```
Model names and free limits change often. Run `python check_gemini.py` from the `backend` folder to see which models answer from your machine. Free-tier data may be used by Google to improve its products, so use sample photos only.

### Settings you can change
| Variable | What it does |
|---|---|
| `GEMINI_API_KEY`, `OPENAI_API_KEY` | Turn on the vision model (Gemini is used first if both are set) |
| `GEMINI_MODELS` | Models to try in order |
| `VISION_TOTAL_SECONDS` | Hard time limit for the whole vision step |
| `AI_AUTO_APPROVE_MAX_AMOUNT`, `AI_AUTO_APPROVE_MIN_CONFIDENCE` | Auto-approval thresholds |
| `REVIEW_SLA_HOURS` | Adjuster deadline, 48 by default |
| `CELERY_EAGER` | Run background tasks inline instead of through Redis |
| `PAYOUT_GATEWAY` | `simulated` (default) or `razorpayx` |

## Tests

```bash
cd backend
python manage.py test tests --settings=config.test_settings
```

41 tests, running on SQLite. They cover the whole claim lifecycle through to payout, the rules about who can see or change what, upload validation, duplicate-photo detection, the OCR extractors and cross-checks, the Gemini calls (against a fake server, including retries and model fallback), query counts on the list endpoints, webhook signatures, and that every Django admin page renders.

## Deployment

The live demo is two Render services:
- **Backend:** a Web Service built from `backend/Dockerfile` (the image includes Tesseract and Poppler). Environment: `DEBUG=False`, `DB_ENGINE=sqlite`, `CELERY_EAGER=True`, `CELERY_BROKER_URL=memory://`, `SEED_DEMO=1`, `SERVE_MEDIA=True`, plus a secret key and `CORS_ORIGINS` set to the frontend address.
- **Frontend:** a Static Site built from `frontend` with `npm install && npm run build`, `VITE_API_URL` pointing at the backend's `/api`, and a rewrite rule from `/*` to `/index.html`.

On a free instance the disk is wiped on restart, so claims and uploads don't survive, and `SEED_DEMO=1` re-creates the demo users and policies each time. The public demo has no Django superuser on purpose. `docker-compose.yml` is also in the repo for running MySQL, Redis and a Celery worker locally; I haven't run that full stack end to end.

## API overview

| Area | Endpoints |
|---|---|
| Auth | `POST /api/auth/register/`, `/login/`, `/logout/`, `/token/refresh/` |
| Policies | `GET /api/policies/`, `/vehicles/`, `/properties/` |
| Claims | `GET/POST /api/claims/`, `PATCH /api/claims/{id}/` |
| Claim actions | `POST /api/claims/{id}/submit/`, `/withdraw/`, `/documents/`, `/bank-details/`, `/review/` (adjusters) |
| Staff | `GET /api/claims/queue/`, `/api/admin/dashboard/` |
| Other | `GET /api/notifications/`, `POST /api/ocr/document/`, `POST /api/payments/webhook/`, `GET /api/health/` |

## Project structure

```
backend/
  apps/
    accounts/       users, vehicles, properties, policies, JWT auth
    claims/         claims, documents, workflow and state machine, upload checks
    ai_engine/      vision analysis, cost estimate, fraud rules, pipeline, photo hashing
    ocr/            Tesseract text extraction and field extractors
    notifications/  in-app and email notifications
    payments/       payout gateways and webhook
    storage/        PDF reports, Cloudinary, document links
  config/           settings, urls, Celery
  tests/
frontend/
  src/pages/        Auth, Dashboard, Claims
docker-compose.yml
```

## What it doesn't do (yet)

I'd rather be upfront about the gaps:
- The AI estimate comes from a price table in the code, not from the image. It's a rough guide for the adjuster, not a repair quote.
- The vision model can say a photo doesn't match the claim, but it can't prove a photo is genuine or detect edited or AI-generated images.
- The OCR extractors look for common labels like "Patient Name" or "Grand Total". Messy scans give partial results.
- The payout gateway is simulated by default. The RazorpayX code is written but I haven't run it against the real service. The same goes for S3 and Cloudinary.
- Bank account numbers are stored unencrypted. That needs fixing before real use.
- When an adjuster asks for more information, the claimant can't yet upload extra documents from the UI, although the API supports it.
- No charts or reporting beyond the adjuster dashboard counts.
- Throughput isn't tuned: tasks run inline on the demo, and the real pipeline needs a Celery worker and Redis.

## Why I built it

*(Write two or three sentences of your own here: what you wanted to learn or practise, which part was hardest, and what you'd change. Interviewers read this section first.)*

## Author

**G B Uday Kiran** · [LinkedIn](https://www.linkedin.com/in/gb-uday-kiran9951) · [GitHub](https://github.com/UDAYKIRANGB) · gb.udaykiran@gmail.com
