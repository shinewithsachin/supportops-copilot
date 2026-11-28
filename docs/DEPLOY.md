# Deploying SupportOps Copilot (free tiers)

Target setup, all on free plans:

| Piece | Service | Notes |
|---|---|---|
| Database | **Neon** (Postgres + pgvector) | Free plan: 1 GB storage per project, scales to zero when idle |
| API | **Render** web service, deployed from the GHCR image | Free instances sleep when idle; the first request after that takes about a minute |
| Dashboard + widget | **Vercel** (Hobby) | Static Vite build |
| Traces and evals | **LangSmith** (Developer) | 5,000 traces a month; stops at the limit if no card is added |
| LLM | **Gemini API** free tier, **Groq** as fallback | No card needed |

The pipeline: CI passes on `main`, then `deploy.yml` builds the API image, pushes it to GHCR, tells Render to deploy that exact image, waits for `/health`, and deploys the dashboard to Vercel.

## 1. Database: Neon

1. Create a project in a region close to your users (Singapore for India).
2. In the SQL editor, run `CREATE EXTENSION IF NOT EXISTS vector;`.
3. Copy the **direct** connection string (not the `-pooler` one; asyncpg's prepared statements don't work through a transaction pooler) and turn it into:
   `postgresql+asyncpg://USER:PASSWORD@HOST/DBNAME?ssl=require`
   Use `ssl=require` rather than `sslmode=require`. The app converts it for the checkpointer driver automatically.

## 2. API: Render

1. Push to `main` once so `deploy.yml` publishes `ghcr.io/<you>/supportops-copilot-api:latest`. On GitHub, open the package (Profile > Packages), then Package settings, and change visibility to **Public**. Alternatively, add a GHCR registry credential in Render.
2. In Render, choose New > Web Service > **Existing image** > `ghcr.io/<you>/supportops-copilot-api:latest`, instance type **Free**.
3. Environment variables:

   | Key | Value |
   |---|---|
   | `ENVIRONMENT` | `production` |
   | `DATABASE_URL` | the Neon URL from step 1 |
   | `JWT_SECRET` | a long random string |
   | `CORS_ORIGINS` | `["https://<your-app>.vercel.app"]` |
   | `LLM_PROVIDER` / `LLM_MODEL` / `GOOGLE_API_KEY` | e.g. `google_genai` / a current Flash model / your key |
   | `EMBEDDINGS_PROVIDER` | `google_genai` |
   | `LLM_FALLBACK_PROVIDER` / `LLM_FALLBACK_MODEL` / `GROQ_API_KEY` | optional |
   | `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` | `true` / your key / `supportops-copilot` |

   Render sets `PORT`; the image reads it.
4. Health check path: `/health`.
5. Settings > **Deploy Hook**: copy the URL.

Migrations run automatically when the container starts. To create your first account, use **Create an account** on the dashboard. Don't run `app.seed` in production: it creates demo logins.

## 3. Dashboard: Vercel

1. Import the GitHub repo and set **Root Directory** to `frontend` (framework: Vite).
2. Environment variable: `VITE_API_URL=https://<your-api>.onrender.com`.
3. Install the Vercel CLI locally once (`npm i -g vercel`), run `vercel link` inside `frontend/`, and read `orgId` and `projectId` from `frontend/.vercel/project.json`.
4. Create a token at vercel.com/account/tokens.

## 4. GitHub: secrets and variables

Repo > Settings > Environments > create **production** (optionally add yourself as a required reviewer so every production deploy waits for a click).

**Secrets** (Settings > Secrets and variables > Actions):

| Secret | Used by |
|---|---|
| `RENDER_DEPLOY_HOOK_URL` | deploy.yml |
| `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | deploy.yml |
| `GOOGLE_API_KEY` | evals.yml (real-model eval gate) |
| `GROQ_API_KEY` | evals.yml (optional fallback) |
| `LANGSMITH_API_KEY` | evals.yml (experiments) |

**Variables:**

| Variable | Example |
|---|---|
| `BACKEND_URL` | `https://<your-api>.onrender.com` (smoke test) |
| `LLM_MODEL` | current Gemini Flash model id |
| `EVAL_MIN_TOOL`, `EVAL_MIN_CONTENT` | `0.9`, `0.8` |

Until a secret is set, its step is skipped, so the pipeline stays green while you set things up.

## 5. Verify

- `https://<your-api>.onrender.com/health` returns `"status":"ok"` and `"vector_backend":"pgvector"`.
- Sign up on the Vercel URL, add documents in **Knowledge base**, and chat in **Playground**.
- LangSmith > project `supportops-copilot` shows a trace per message, and thumbs up/down appear as `user_score` feedback.
- Paste the widget snippet from **Settings** into any HTML page to test the embed.

## Cost guardrails

- LangSmith: keep the Developer plan without a card, so it can never bill you.
- Evals run only on PRs that change agent code. Each run uses about 40 traces and about 40 LLM calls.
- Gemini/Groq free tiers return HTTP 429 when limits are hit. The fallback model and the agent's error message cover this.
