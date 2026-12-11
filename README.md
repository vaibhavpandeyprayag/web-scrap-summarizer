# AI Web Summarizer

A small full-stack app: paste a webpage URL, the backend scrapes the page text, and an AI model on Groq (free tier) writes a short summary that is shown in the browser.

- Frontend: React + TypeScript + Vite (`frontend/`)
- Backend: FastAPI + Playwright (headless Chromium) + BeautifulSoup (`backend/`)
- AI: Groq API, free tier (`openai/gpt-oss-20b` by default)

## How it works

1. The user pastes a URL and clicks **Summarize**.
2. The frontend sends `POST /api/summarize` with `{ "url": "..." }`.
3. The backend opens the page in a headless Chromium browser (Playwright). The page's JavaScript runs and its API calls finish (it waits up to 10 seconds for the network to go quiet), so content loaded with `fetch`/XHR is included.
4. From the final HTML it removes scripts, menus, headers and footers, and keeps the main text (`<article>`, `<main>` or `<body>`).
5. The text is sent to Groq, which returns a short overview plus key points.
6. The frontend shows a "Loading..." state while waiting, then displays the summary.

## Project structure

```
.
├── render.yaml            # Render Blueprint (deploys both services)
├── backend/
│   ├── main.py            # FastAPI app: scraping + Groq call
│   ├── requirements.txt
│   ├── Dockerfile         # used for deployment (includes Chromium)
│   └── .env.example       # copy to .env and add your key
└── frontend/
    ├── src/App.tsx        # UI: input, button, loading, result
    ├── src/index.css
    ├── .env.example       # VITE_API_URL, only needed for deployment
    └── vite.config.ts     # proxies /api to the backend in development
```

## Prerequisites

- Python 3.10+
- Node.js 20+ and npm
- A free Groq API key from the [Groq Console](https://console.groq.com/keys) (no credit card needed)

## 1. Set up the API key (.env file)

The `.env` file goes in the **`backend/` folder**, next to `main.py`:

```
backend/.env
```

Copy the example file and paste your key:

```bash
# macOS / Linux
cp backend/.env.example backend/.env

# Windows (PowerShell)
Copy-Item backend\.env.example backend\.env
```

Then edit `backend/.env`:

```
GROQ_API_KEY=your_real_key_here
```

You can also set `GROQ_MODEL` in the same file to use another Groq model (see the [model list](https://console.groq.com/docs/models)). `.env` is listed in `.gitignore`, so your key is not committed.

## 2. Run the backend

```bash
cd backend
python -m venv venv

# Activate the virtual environment
# Windows (PowerShell):
venv\Scripts\Activate.ps1
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt

# One-time download of the headless browser used for scraping (~130 MB)
python -m playwright install chromium

uvicorn main:app --reload --port 8000
```

The API is now running at http://localhost:8000. Interactive docs are at http://localhost:8000/docs.

## 3. Run the frontend

Open a **second terminal**:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 in your browser, paste a URL (for example `https://en.wikipedia.org/wiki/Web_scraping`) and click **Summarize**.

The Vite dev server forwards every `/api` request to `http://localhost:8000`, so the backend must be running on port 8000.

## Deploy to Render

The frontend and backend are deployed as two separate Render services from this one repo. `render.yaml` describes both.

**Environment variables**

| Service | Variable | Value |
|---|---|---|
| Backend | `GROQ_API_KEY` | Your Groq API key |
| Backend | `FRONTEND_URL` | The frontend's Render URL, e.g. `https://ai-summarizer-frontend.onrender.com` (no trailing slash). Only this site may call the API from a browser. |
| Frontend | `VITE_API_URL` | The backend's Render URL, e.g. `https://ai-summarizer-backend.onrender.com` |

**Option A: Blueprint (easiest)**

1. Push this repo to GitHub.
2. In the [Render Dashboard](https://dashboard.render.com) choose **New > Blueprint** and pick the repo.
3. Render shows both services and asks for the three variables above. The service URLs follow the pattern `https://<service-name>.onrender.com`. If a name is already taken, Render adds a suffix, so check the real URLs after the first deploy.
4. If a URL differs from what you entered, fix the variable in the service's **Environment** tab. Changing `VITE_API_URL` needs a new frontend deploy (**Manual Deploy > Deploy latest commit**) because it is built into the JavaScript.

**Option B: Create the services by hand**

Backend: **New > Web Service**, pick the repo, then:
- Language: **Docker**
- Root Directory: `backend`
- Health Check Path: `/api/health`
- Environment: `GROQ_API_KEY`, `FRONTEND_URL`

Frontend: **New > Static Site**, pick the repo, then:
- Root Directory: `frontend`
- Build Command: `npm ci && npm run build`
- Publish Directory: `dist`
- Environment: `VITE_API_URL`

**Notes for the free plan**

- The backend sleeps after 15 minutes without requests. The first summary after that takes about a minute while it wakes up; if it fails, just try again.
- The server has 512 MB of memory, so the backend opens only one browser at a time. Other requests wait their turn.
- The first backend build takes a few minutes because the Playwright image (with Chromium) is large.

To test the Docker image locally:

```bash
cd backend
docker build -t ai-summarizer-backend .
docker run --rm -p 8000:8000 --env-file .env ai-summarizer-backend
```

## API

`GET /api/health` returns `{ "status": "ok" }`.

`POST /api/summarize`

Request:

```json
{ "url": "https://example.com/article" }
```

Response:

```json
{
  "url": "https://example.com/article",
  "title": "Page title",
  "overview": "A 2-3 sentence summary...",
  "key_points": ["First point", "Second point", "Third point"]
}
```

Errors return a normal HTTP error code with a message in `detail`, for example `{ "detail": "Please enter a valid http:// or https:// URL." }`.

## Limitations

- Each request starts a headless browser, so a summary takes a few seconds longer than a plain HTML download (usually 5-15 seconds in total).
- Content that only appears after a click, scroll, or login is not loaded. Sites with strong bot protection (CAPTCHAs, Cloudflare challenges) may still return little or no text.
- Images, videos and fonts are not downloaded, since only text is needed.
- Page text is cut to 12,000 characters (about 3,000 tokens) before it is sent to the AI, to stay under the free tier's tokens-per-minute limit.
- The free Groq tier has rate limits. If you see a "429" error, wait a minute and try again.
- The backend blocks `localhost` and private network addresses (for the page itself and for every request the page's JavaScript makes) so it can't be used to reach internal machines. It has no login: once deployed, anyone who finds the backend URL can use it (and your Groq quota). CORS only stops other websites from calling it in a browser, not direct requests from scripts.
