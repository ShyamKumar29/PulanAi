# PulanAI (புலன்) — demo slice

TN Police Hackathon 2026, PS2: Agentic AI for Cybercrime Investigation.

PulanAI is an offline co-worker for cybercrime investigating officers. It reads the call detail records (CDRs) and bank
statements in a case folder, answers questions in Tamil, English or Tanglish, and shows the source row behind every
figure. It also drafts the notice to the bank and an analysis note for the case diary. Everything runs on one
computer: the web server listens on 127.0.0.1 only and the database is a local PostgreSQL.

All data in `demo-data` is synthetic. The people, phone numbers, accounts, banks and telecom operators are invented.

## Run it (Windows)

You need Python 3.12 and [uv](https://docs.astral.sh/uv/). Node.js is only needed to rebuild the interface; the built
copy is in `frontend/dist`.

```powershell
cd backend
uv venv --python 3.12
uv pip install -r pyproject.toml --extra dev
.venv\Scripts\python -m pulanai
```

The browser opens at http://127.0.0.1:8412. The first start creates the database in `backend\.data`, adds three demo
accounts, and imports a second case (Cr. No. 388/2026, SI R. Karthik, Tiruppur) so that the cross-case check has
something to find.

| Option | What it does |
| --- | --- |
| `--reset` | Wipes the local database and the drafts in the demo folders' `PulanAI_Outputs`, then starts the demo again. |
| `--no-browser` | Does not open a browser window. |

| Environment variable | What it does |
| --- | --- |
| `PULANAI_DEMO=0` | Hides the demo account list on the sign-in screen and lets a case use any folder on the computer. While it is not `0`, cases can only use the folders inside `demo-data`, because anyone who can open the demo can sign in with the listed accounts. Use `0` for anything other than a demo. |
| `PULANAI_DATA` | Folder for the database. Default: `backend\.data`. |
| `PULANAI_LLM_URL` | Optional local language model, as an OpenAI-compatible base URL, for example `http://127.0.0.1:11434/v1` for Ollama. Only 127.0.0.1, localhost and ::1 are accepted; any other address is ignored. |
| `PULANAI_LLM_MODEL` | Model name for that server. Default: `qwen2.5:7b-instruct`. |

Without `PULANAI_LLM_URL`, the built-in rule planner answers every question. The status bar shows which planner is in
use.

To rebuild the interface after changing `frontend/src`:

```powershell
cd frontend
npm install
npm run build
```

### Demo accounts

While `PULANAI_DEMO` is not `0`, the sign-in screen lists the demo accounts with a **Use** button that fills in the
username and password. The passwords are in `backend/pulanai/seed.py`.

| Account | Role |
| --- | --- |
| Insp. K. Meena | Investigating officer, Coimbatore City Cyber Crime PS |
| SI R. Karthik | Investigating officer, Tiruppur City Cyber Crime PS (owns Cr. No. 388/2026) |
| System Administrator | Accounts and the audit log only; no access to case evidence |

## Five-minute walkthrough

1. Sign in as **Insp. K. Meena**.
2. Click **Create the demo case**. The form is filled in for Cr. No. 412/2026. Click **Create case**.
3. Under **Demo data folder**, pick `CR-412-2026-part-time-job-scam` and click **Link this folder**.
4. **Scan folder**. Each file gets a SHA-256 fingerprint and a suggested type with the reason. The photo ZIP and the
   passbook scan are listed but not read (there is no OCR in this demo). Click **Confirm 6 file types**.
5. **Import 4 file(s)**. The 1,00,000-row CDR imports with 3 rows set aside, each with its reason. The Kaveri Bank
   statement shows a break in the running balance at row 33.
6. **Ask**. Tap *Where did the money go?*, then *Top contacts of 9361847205*. Now type the Tamil follow-up
   *இரவு நேரத்தில்?* ("at night?"): the answer keeps the number from the previous question. Try *Is ARUN M guilty?*
   (refused) and *What is the weather today?* (outside the case). Tap any row tag to open the original line of the file; the drawer re-hashes the file and compares it with
   the first-read fingerprint.
7. **Money trail** draws each call, payment, credit and onward transfer. Every box opens its source row.
8. **Documents**: draft the bank notice and the analysis note. Both are saved, with a version number, in the case
   folder's `PulanAI_Outputs` subfolder.
9. **Lock** (top right) and unlock. Sign out, sign in as **System Administrator**, open **Audit log** and click
   **Verify the chain**. Under **Security checks**, run the tamper test and try to open case evidence as the admin
   (the server answers HTTP 403).

## What it does

- **Intake.** One folder per case, read-only. Files are fingerprinted (SHA-256) at first read; a later scan that
  finds a different value marks the file as changed and logs it. The parser finds the header row under the operator's
  or bank's metadata lines, maps column names, validates every row and keeps its source row number. Bad rows are set
  aside with a reason in English and Tamil.
- **Questions.** The planner turns a question into one of these analyses: money trail, calls just before payments,
  fast in-and-out money, round amounts, call forwarding, night calls, one handset with several SIMs, unusual days,
  first and last contact, top contacts, the profile of a number or account, links to other cases, and suggested next
  steps. Legal questions get an advisory answer, questions of guilt are refused, and questions outside the case are
  declined. Follow-up questions use the case memory.
- **Verification.** A separate verifier recomputes every figure in an answer from the database with its own queries
  before the answer is shown. One mismatch withholds the answer.
- **Documents.** A notice to the receiving bank (plain text, citing Sections 94 and 106 of the BNSS, 2023) and an
  analysis note (Word, A4). Both are drafts filled only from imported records; a new version never overwrites an old
  one.
- **Accounts and audit.** Passwords are stored as bcrypt hashes. Five wrong passwords lock an account for five minutes,
  and the screen locks after 30 minutes without use. Every sign-in, scan, import, question, record view and document
  is written to an audit log in which each entry carries the SHA-256 of the one before it. PostgreSQL triggers
  refuse UPDATE, DELETE and TRUNCATE on that table. Administrators manage accounts and read the log, but the server refuses
  them case evidence on every request.
- **Language model, if used.** The model only picks the analysis and the numbers to use. Its plan is checked against
  the list of analyses, and a plan that names a number not in the question is rejected. The figures always come from
  the analysis code and the verifier, never from the model.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pytest -q
```

The tests start their own database in a temporary folder and work on a copy of the demo case folder, so they do not
touch the demo database or write into `demo-data`. They cover sign-in, scan, import, answers, the verifier, the
documents and the audit chain.

## If the app was not shut down cleanly

If the app is killed (for example, the window is closed or the computer loses power), the next start finds that the
database was not shut down cleanly. It then finishes PostgreSQL's crash recovery before starting, which can take up to
a minute. Stop the app with Ctrl+C in its window to avoid this.

## Folder layout

| Path | Contents |
| --- | --- |
| `backend/pulanai/app.py` | Web API and the built interface |
| `backend/pulanai/db.py` | Embedded PostgreSQL 16 and the schema |
| `backend/pulanai/intake.py`, `parsers.py` | Case folders, scanning, file types, CDR and statement parsing |
| `backend/pulanai/planner.py` | Question to plan: Tamil / English / Tanglish rules, optional local model |
| `backend/pulanai/analysis.py` | The analyses and their bilingual answers |
| `backend/pulanai/verifier.py` | Recomputes every figure before an answer is shown |
| `backend/pulanai/docs.py`, `templates/` | Bank notice and analysis note |
| `backend/pulanai/auth.py`, `audit.py` | Accounts, sessions, screen lock, hash-chained audit log |
| `backend/tests/` | End-to-end tests |
| `frontend/src/` | React interface (English and Tamil, night and day colours) |
| `demo-data/` | Two synthetic case folders |

## Limits of this demo

- The parsers know the column names used by the demo files. A new operator's or bank's layout needs its column names
  added to `parsers.py`.
- Pictures, PDFs and ZIP files are listed but not read.
- No language model is bundled. The rule planner covers the questions listed above; other wording may not be
  understood, and the answer then says so.
- The demo runs on one computer for one station. Sharing cases between stations is not part of this slice.
- The web server refuses connections from other computers, so the demo cannot be opened at a public web address as
  it stands. Hosting it for judges needs a separate hosted mode, which this build does not have.
- The screens are laid out for a laptop or desktop. A phone or tablet shows the same layout zoomed out (pinch to
  zoom) rather than a mobile layout.
