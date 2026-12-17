<<<<<<< HEAD
# LeadFlow AI

A Flask CRM for enquiries, leads, Groq-assisted prioritization, follow-ups, approved Gmail replies, reporting, and external webhooks.

## Start locally

1. Use Python 3.10 or newer. Create a virtual environment and install `requirements.txt`.
2. Copy `.env.example` to `.env`. Set a strong `SECRET_KEY`, private `ADMIN_PASSWORD`, and `GROQ_API_KEY`. The app loads `.env` automatically.
3. To run quickly, set `DATABASE_URL=sqlite:///instance/leadflowai.db` (the default). The database and initial admin are created on first start.
4. Run `python app.py`; visit `http://127.0.0.1:5000`. Sign in with `ADMIN_EMAIL` and `ADMIN_PASSWORD` from `.env`.

## MySQL

Import `database.sql`, then set `DATABASE_URL=mysql` and the `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, and `MYSQL_DATABASE` values. The app creates its initial admin if `users` is empty. SQL values are parameterized.

## Groq AI

Set `GROQ_API_KEY` and optionally `GROQ_MODEL`. The server calls Groq's OpenAI-compatible chat completions endpoint, requests JSON, validates required fields and priority, and stores results. No key is sent to the browser. Enquiries are retained if AI is unavailable; retry from Leads.

## Gmail

Enable the Gmail API in Google Cloud and create OAuth credentials for a desktop application. Save the client JSON at `GOOGLE_CLIENT_SECRETS`. The first approved send opens Google's consent flow and writes a token to `GOOGLE_TOKEN_FILE`. Keep both files private. Drafts are previewed first and require an explicit signed-in approval to send.

## External webhooks

Set a high-entropy `WEBHOOK_SECRET`. Inbound endpoints require `X-Webhook-Secret`:

- `POST /api/webhooks/n8n/lead-updated` — `{ "lead_id": 12, "status": "Contacted", "priority": "Hot" }`
- `POST /api/webhooks/n8n/followup-completed` — `{ "followup_id": 4 }`
- `POST /api/webhooks/n8n/email-status` — `{ "email_id": 9, "status": "Delivered" }`

Set `OUTGOING_WEBHOOK_URL` to forward lead events. LeadFlow sends `{event,data}` and `X-LeadFlow-Signature` with the configured shared secret. No workflow builder or n8n workflow is included.

## Functionality

- Responsive dashboard and Chart.js reports use database values.
- `/enquiry` validates and stores a public enquiry and lead, attempts AI analysis, and dispatches an optional outgoing event.
- Lead create/read/update/delete, search, filtering, sorting, pagination: `/api/leads`.
- Follow-up create/list/status APIs: `/api/followups`; duplicate upcoming lead/date pairs are rejected.
- AI analysis: `POST /api/leads/<id>/analyze`; email preview: `POST /api/emails/preview`; explicit send: `POST /api/emails/<id>/send`.
- Management APIs require an authenticated admin session. Public enquiry intake is unauthenticated by design.

## Production

Set `SESSION_COOKIE_SECURE=true` behind HTTPS, use a unique strong secret, protect OAuth credentials and token files, use a production WSGI server, backups, monitoring, TLS to MySQL, rate limiting, and a retention policy before internet exposure. No demo data is inserted; dashboard metrics come from the active database.
=======
# LeadFlowAI
AI-powered lead management and sales automation platform that helps businesses capture, organize, track, and manage potential customers. It uses AI to analyze leads, predict conversion possibilities, prioritize high-potential prospects, and improve sales follow-ups through intelligent insights and automation.
>>>>>>> 340f0c71d7c28c23607961ea0205c0dd0dfa6d1a
