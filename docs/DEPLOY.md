# Deploying SupportOps Copilot (free tiers)

Target setup, all on free plans:

| Piece | Service | Notes |
|---|---|---|
| Database | **Neon** (Postgres + pgvector) | Free plan: 1 GB storage per project, scales to zero when idle |
| API | **Render** web service, deployed from the GHCR image | Free instances sleep after 15 minutes idle; the first request after that takes about a minute |
| Dashboard + widget | **Vercel** (Hobby) | Static Vite build |
| Traces and evals | **LangSmith** (Developer) | 5,000 traces a month; stops at the limit if no card is added |
| LLM | **Groq** (`openai/gpt-oss-120b`) first, **Gemini** Flash as fallback | No card needed. Groq free: 1,000 requests/day, 8,000 tokens/minute. Gemini Flash free: 20 requests/day, 5/minute, too small to be primary |
| Embeddings | **Gemini** (`gemini-embedding-001`, 768 dims) | Separate quota from Gemini chat |

The pipeline: CI passes on `main`, then `deploy.yml` builds the API image, pushes it to GHCR, tells Render to deploy that exact image, waits for `/health`, and deploys the dashboard to Vercel.

## 1. Database: Neon

1. Create a project in a region close to your users (AWS Singapore for India). Neon names the default branch `production`.
2. Optional: the first migration runs `CREATE EXTENSION IF NOT EXISTS vector` itself when the extension is available, which it is on Neon.
3. Click **Connect**, turn **Connection pooling off** (asyncpg's prepared statements don't work through a transaction pooler; the host must not contain `-pooler`), copy the string and turn it into:
   `postgresql+asyncpg://USER:PASSWORD@HOST/DBNAME?ssl=require`
   Use `ssl=require` and drop `sslmode` and `channel_binding`. The app converts it for the checkpointer driver automatically.

If Neon's SQL Editor or Tables page says "Failed to fetch", or a local script reports that the host name can't be found, your network's DNS is refusing `*.neon.tech` endpoint lookups (some home routers and ISPs do). Render is not affected. Locally, switch DNS to 1.1.1.1 / 8.8.8.8 (or Chrome > Settings > Security > Use secure DNS > Cloudflare).

## 2. API: Render

1. Push to `main` once so `deploy.yml` publishes `ghcr.io/<you>/supportops-copilot-api:latest`. If Render can't pull it, open the package on GitHub (Profile > Packages > Package settings) and set visibility to **Public**, or add a GHCR registry credential in Render.
2. In Render, choose New > Web Service > **Existing image** > `ghcr.io/<you>/supportops-copilot-api:latest`, region **Singapore**, instance type **Free**.
3. Environment variables:

   | Key | Value |
   |---|---|
   | `ENVIRONMENT` | `production` |
   | `DATABASE_URL` | the Neon URL from step 1 |
   | `JWT_SECRET` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
   | `CORS_ORIGINS` | `["https://<your-app>.vercel.app"]` (JSON list, with the quotes) |
   | `LLM_PROVIDER` / `LLM_MODEL` / `GROQ_API_KEY` | `groq` / `openai/gpt-oss-120b` / your key |
   | `LLM_FALLBACK_PROVIDER` / `LLM_FALLBACK_MODEL` / `GOOGLE_API_KEY` | `google_genai` / `gemini-2.5-flash` / your key |
   | `EMBEDDINGS_PROVIDER` | `google_genai` |
   | `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` | `true` / your key / `supportops-copilot-prod` |

   Render sets `PORT`; the image reads it.
4. Health check path: `/health`.
5. Settings > **Deploy Hook**: copy the URL (treat it like a password).

Migrations run automatically when the container starts. To create your first account, use **Create an account** on the dashboard, then set the WhatsApp number in **Settings** and upload documents in **Knowledge base**. Don't run `app.seed` in production: it creates demo logins with a public password.

## 3. Dashboard: Vercel

1. Import the GitHub repo and set **Root Directory** to `frontend` (framework: Vite).
2. Environment variable: `VITE_API_URL=https://<your-api>.onrender.com` (no trailing slash). Vercel uses it for preview builds. Production builds in `deploy.yml` take the URL from the `BACKEND_URL` repo variable instead, because Vercel marks new variables as sensitive and `vercel pull` returns sensitive values empty. An empty value makes the dashboard call its own domain (sign-in fails with HTTP 405), so the workflow refuses to deploy a build that doesn't contain the API URL.
3. [`frontend/vercel.json`](../frontend/vercel.json) switches off Vercel's own Git deploys for `main`, so production deploys come only from `deploy.yml`, after CI passes and the new API is healthy. Pull requests still get preview URLs. **Add the three Vercel secrets below before merging that file**, or `main` stops deploying the dashboard.
4. IDs for the secrets:
   - `VERCEL_PROJECT_ID`: Project > Settings > General > **Project ID**
   - `VERCEL_ORG_ID`: Team (workspace) > Settings > General > **Team ID**
   - `VERCEL_TOKEN`: Account Settings > **Tokens** > Create, scoped to that team
5. `deploy.yml` runs the Vercel CLI from the repo root because the project's Root Directory is `frontend`; running it inside `frontend/` would make the CLI look for `frontend/frontend`.

## 4. GitHub: secrets and variables

The deploy jobs use the **production** environment (GitHub creates it on the first run). Optionally add yourself as a required reviewer under Settings > Environments > production, so every production deploy waits for a click.

**Secrets** (Settings > Secrets and variables > Actions):

| Secret | Used by |
|---|---|
| `RENDER_DEPLOY_HOOK_URL` | deploy.yml |
| `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | deploy.yml |
| `GROQ_API_KEY` | evals.yml (primary model; without it the gate uses the scripted model) |
| `GOOGLE_API_KEY` | evals.yml (fallback model and embeddings) |
| `LANGSMITH_API_KEY` | evals.yml (experiments in project `supportops-copilot-ci`) |

**Variables:**

| Variable | Example |
|---|---|
| `BACKEND_URL` | `https://<your-api>.onrender.com` (smoke test, and the API URL baked into the production dashboard) |
| `EVAL_MIN_TOOL`, `EVAL_MIN_CONTENT` | `0.9`, `0.8` (defaults if unset) |
| `EVAL_PAUSE` | `30` seconds between eval cases (default), for Groq's 8,000 tokens/minute |
| `LLM_MODEL`, `LLM_FALLBACK_MODEL` | override the eval models if needed |

Until a secret is set, its step is skipped, so the pipeline stays green while you set things up.

## 5. Verify

- `https://<your-api>.onrender.com/health` returns `"status":"ok"`, `"database":"ok"` and `"vector_backend":"pgvector"`.
- Sign up on the Vercel URL, add documents in **Knowledge base**, and chat in **Playground**.
- LangSmith > project `supportops-copilot-prod` shows a trace per message (Threads groups them per conversation), and thumbs up/down appear as `user_score` feedback.
- Customer view: `https://<your-app>.vercel.app/demo-store.html?key=<widget key from Settings>`, or paste the widget snippet from **Settings** into any HTML page.

## Cost guardrails

- LangSmith: keep the Developer plan without a card, so it can never bill you.
- Evals run only on PRs that change agent code. A full run is 32 cases, about 60 LLM calls and under 20 minutes with the default pause, well inside Groq's daily limit of 1,000 requests.
- Free tiers return HTTP 429 when limits are hit. The fallback model and the agent's error message cover this.
