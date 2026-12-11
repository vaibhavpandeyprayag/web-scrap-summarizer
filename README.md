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
├── backend/
│   ├── main.py            # FastAPI app: scraping + Groq call
│   ├── requirements.txt
│   └── .env.example       # copy to .env and add your key
└── frontend/
    ├── src/App.tsx        # UI: input, button, loading, result
    ├── src/index.css
    └── vite.config.ts     # proxies /api to the backend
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

## API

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
- The backend blocks `localhost` and private network addresses (for the page itself and for every request the page's JavaScript makes) so it can't be used to reach internal machines. It has no login, so it is meant for local use only.
