# Nativity.ai

AI dubbing for Indian languages. Upload a video; Gemini transcribes it and transcreates the speech
(adapting idioms rather than translating word for word), edge-tts voices each line, and FFmpeg fits
every line into the speaker's original timing over the ducked original audio.

Outputs: a dubbed video, a WhatsApp-sized copy, a dub-only audio track (for YouTube's multi-language
audio), subtitles, cultural notes, YouTube metadata, and Shorts cut from the video.

## Layout

```
backend/                FastAPI API (deployed on Render from the root Dockerfile)
  main.py               app, CORS, health
  routes/video.py       upload URL, start jobs, job status, history, delete
  routes/shorts.py      generate / list / delete Shorts
  tasks.py              the pipelines (run in-process, one at a time)
  services/
    gemini_service.py   analysis + transcreation, metadata, Shorts suggestions
    tts_service.py      edge-tts voices
    ffmpeg_service.py   timing plan, dub track, stitching, cutting
    s3_service.py       Cloudflare R2 storage
    db_service.py       Postgres (Supabase)
    job_service.py      job lifecycle, heartbeat, stale-job detection
  config.py             settings + the supported languages (one place)
  scripts/schema.sql    database schema (apply with scripts/setup_postgres.py)
  tests/                pytest suite
frontend/               Next.js 16 + Clerk (deployed on Vercel)
  src/app/page.tsx      landing page (public)
  src/app/(app)/        signed-in app: /new, /projects, /projects/[id], /shorts
  src/components/       UI kit, app shell, project page parts
  src/lib/api.ts        every API call
DESIGN.md               design tokens and component rules
```

## Run locally

Backend (needs Python 3.11+ and FFmpeg on PATH):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
copy ..\.env.example .env      # then fill in the keys
.venv\Scripts\python -m uvicorn main:app --reload --port 8000
```

Frontend:

```powershell
cd frontend
npm ci
# frontend/.env.local: NEXT_PUBLIC_API_URL, NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY, CLERK_SECRET_KEY
npm run dev
```

## Tests

```powershell
.\run-tests.ps1           # quick: backend logic + API, frontend tests, typecheck, lint
.\run-tests.ps1 -Media    # plus FFmpeg/pipeline tests on generated media
.\run-tests.ps1 -Full     # everything, including slow tests and a production build
```

Backend tests fake Gemini, edge-tts, R2 and Postgres, but run real FFmpeg on media they generate,
so dub timing, stitching and cutting are tested for real. Run a single file with
`backend\.venv\Scripts\python -m pytest tests\test_api.py`.

## Configuration

See `.env.example`. Required on Render: `GOOGLE_API_KEY`, `R2_*` (the bucket needs a public URL),
`DATABASE_URL`, `CLERK_ISSUER_URL`, `CORS_ORIGINS`. Optional: `GEMINI_MODEL` (default `gemini-2.5-flash`).
