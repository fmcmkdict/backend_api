# FMC ENTERPRISE API BACKEND

Backend REST API for Alis, built with **FastAPI** and an async **SQLAlchemy** + **PostgreSQL** (asyncpg) stack. Database migrations are managed with **Alembic**.

## Features

- **Authentication** – user registration and login with JWT access/refresh tokens
- **Profile** – current-user endpoint (`/profile/me`)
- **Access control** – roles, permissions, and role–permission assignments
- **Organization** – departments and units

## Getting started

1. Create and activate a virtual environment, then install dependencies:

   ```bash
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   pip install -r requirements.txt
   ```

2. Create a `.env` file in the project root:

3. Apply migrations:

   ```bash
   alembic upgrade head
   ```

4. Run the server:

   ```bash
   uvicorn src.main:app --reload
   ```

The API is served at `http://localhost:8000/api/v1`, with interactive docs at `http://localhost:8000/docs`.

## Onboarding email

Onboarding activation emails use the official Mailtrap Python SDK. Create an
API token in Mailtrap and set it as `MAILTRAP_API_KEY`. Set
`MAILTRAP_USE_SANDBOX=true` and `MAILTRAP_SANDBOX_ID` to capture mail in a
sandbox inbox. Set `MAILTRAP_USE_SANDBOX=false` for production sending; the
sender address must then belong to a domain verified in Mailtrap.

```env
MAILTRAP_API_KEY=your-mailtrap-api-token
MAILTRAP_USE_SANDBOX=true
MAILTRAP_SANDBOX_ID=123456
MAILTRAP_SENDER_EMAIL=no-reply@alis.gov.ng
MAILTRAP_SENDER_NAME=ALIS Portal
```

In development, activation emails are logged as mock sends when
`MAILTRAP_API_TOKEN` is unset. Outside development, the token is required.
The existing Postmark client and `POSTMARK_*` settings remain available for a
future switch back.

## Example endpoints

## Payslips

Payroll PDFs are split in the background. Staff only see a payslip after the batch is approved and published, and only their own row. Downloads go through the API; Cloudinary files are authenticated raw assets, not public links.

Apply the migration, which also seeds the permissions below and grants `payslip:manage` to the `system_admin` role when that role already exists:

```bash
alembic upgrade head
```

Assign the other permissions to your payroll roles from the existing role API. `payslip:manage` includes every payslip action. Staff do not need a permission for `/payslips/me`; the API uses the logged-in user.

| Permission                           | Use                                                                    |
| ------------------------------------ | ---------------------------------------------------------------------- |
| `payslip:upload`                     | Upload a consolidated PDF                                              |
| `payslip:process`                    | Queue or retry splitting                                               |
| `payslip:review`                     | Fix unidentified pages and submit                                      |
| `payslip:approve` / `payslip:reject` | Decide a batch. The uploader cannot approve or publish their own batch |
| `payslip:approve_own`                | Explicit override of that separation                                   |
| `payslip:publish`                    | Make stored payslips visible to staff                                  |
| `payslip:view_all`                   | Admin batch and payslip lists                                          |
| `payslip:download`                   | Admin download                                                         |
| `payslip:email`                      | Resend a payslip email                                                 |
| `payslip:replace`                    | Upload a corrected payslip for one staff member                        |
| `payslip:archive`                    | Archive a published month and queue file deletion                      |
| `payslip:delete`                     | Delete a cancelled, rejected, or failed batch                          |
| `payslip:manage`                     | All of the above                                                       |

```env
PAYSLIP_MAX_UPLOAD_BYTES=52428800
PAYSLIP_MAX_PAGES=2000
PAYSLIP_IPPIS_PATTERN="IPPIS(?:\s*(?:NO\.?|NUMBER|#)?)?\s*[:\-]?\s*([0-9][0-9\s]{3,20})"
PAYSLIP_EMAIL_ATTACH_PDF=false
PAYSLIP_SIGNED_URL_SECONDS=60
PAYSLIP_RETENTION_DAYS=730
PAYSLIP_DOWNLOAD_RATE_LIMIT=30
PAYSLIP_RESEND_RATE_LIMIT=5
```

The web process only enqueues work. Run workers as separate processes (or separate Railway services) with the same image, the same Redis URL, and a different `TASKIQ_QUEUE_NAME`. The variable name is exact: anything else (`TASK_QUEUE_NAME`) is ignored, the worker falls back to the value in `.env`, and jobs for the queue nobody listens to sit in Redis forever. Each worker logs `Consuming Redis queues: ...` on startup — check that line first when a job never runs.

A worker takes one queue or a comma separated list, so a single worker can cover everything locally:

```bash
# Every queue in one worker (development)
TASKIQ_QUEUE_NAME=onboarding,emails,scheduled,payslips,payslip_uploads \
  python -m taskiq worker src.core.taskiq:broker src.tasks --workers 2
```

One worker per queue, as in production (bash / Git Bash):

```bash
# API
uvicorn src.main:app --reload

# PDF splitting
TASKIQ_QUEUE_NAME=payslips python -m taskiq worker src.core.taskiq:broker src.tasks --workers 2

# Cloudinary uploads
TASKIQ_QUEUE_NAME=payslip_uploads python -m taskiq worker src.core.taskiq:broker src.tasks --workers 2

# Mail, including activation links and payslip notices
TASKIQ_QUEUE_NAME=emails python -m taskiq worker src.core.taskiq:broker src.tasks --workers 2

# Retries, orphan cleanup, and retention
TASKIQ_QUEUE_NAME=scheduled python -m taskiq worker src.core.taskiq:broker src.tasks --workers 1
python -m taskiq scheduler src.core.taskiq:scheduler src.tasks
```

On Windows PowerShell set the variable first, in each terminal: `$env:TASKIQ_QUEUE_NAME = "emails"`. In cmd.exe: `set TASKIQ_QUEUE_NAME=emails`. The `VAR=value command` prefix only works in bash. Missing payslips are compared with active users who already have an IPPIS number. A batch cannot be submitted or published while unmatched numbers, duplicate numbers, or unassigned pages are still open.
