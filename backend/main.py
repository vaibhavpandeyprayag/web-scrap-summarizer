import ipaddress
import os
import socket
import threading
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright
from pydantic import BaseModel

# Load GROQ_API_KEY (and optional GROQ_MODEL) from backend/.env
load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Groq's free tier allows about 8,000 tokens per minute, so we keep the page text short
# (12,000 characters is roughly 3,000 tokens).
MAX_TEXT_CHARS = 12000

# Website(s) allowed to call this API from the browser, separated by commas.
# Locally that's the Vite dev server; on Render set it to your frontend URL.
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
ALLOWED_ORIGINS = [origin.strip().rstrip("/") for origin in FRONTEND_URL.split(",") if origin.strip()]

# Each headless browser uses a lot of memory, so only run one at a time.
# Other requests wait their turn (important on small servers like Render's free tier).
browser_lock = threading.Lock()

app = FastAPI(title="AI Web Scraper")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


class SummarizeRequest(BaseModel):
    url: str


class SummarizeResponse(BaseModel):
    url: str
    title: str
    overview: str
    key_points: list[str]


def check_url_is_safe(url: str) -> None:
    """Only allow public http/https URLs so the server can't be used to reach internal machines."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=400, detail="Please enter a valid http:// or https:// URL.")

    try:
        ip_text = socket.gethostbyname(parsed.hostname)
    except socket.gaierror:
        raise HTTPException(status_code=400, detail="Could not find that website. Check the URL.")

    ip = ipaddress.ip_address(ip_text)
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
        raise HTTPException(status_code=400, detail="Local or private addresses are not allowed.")


def handle_browser_request(route) -> None:
    """Called by Playwright for every request the page makes (scripts, API calls, etc.)."""
    # Images, videos and fonts don't contain text, so skip them to load faster
    if route.request.resource_type in ("image", "media", "font"):
        route.abort()
        return

    # Don't let the page's JavaScript call local or private addresses either
    try:
        check_url_is_safe(route.request.url)
    except HTTPException:
        route.abort()
        return

    route.continue_()


def get_rendered_html(url: str) -> str:
    """Open the page in a headless browser, let its JavaScript and API calls run, and return the final HTML."""
    try:
        with sync_playwright() as playwright:
            # Docker containers have a tiny /dev/shm, which can crash Chromium; this flag avoids it
            browser = playwright.chromium.launch(args=["--disable-dev-shm-usage"])
            try:
                page = browser.new_page(service_workers="block")
                page.route("**/*", handle_browser_request)

                response = page.goto(url, wait_until="domcontentloaded", timeout=30000)
                if response is None or response.status >= 400:
                    status = response.status if response else "no response"
                    raise HTTPException(status_code=502, detail=f"Could not fetch the page (status {status}).")

                if "html" not in response.headers.get("content-type", ""):
                    raise HTTPException(status_code=400, detail="That URL does not point to an HTML page.")

                # Wait until the page stops making network requests (its API calls are done).
                # Some sites never go fully quiet, so after 10 seconds we just use what has loaded.
                try:
                    page.wait_for_load_state("networkidle", timeout=10000)
                except PlaywrightTimeoutError:
                    pass

                return page.content()
            finally:
                browser.close()
    except PlaywrightError as error:
        raise HTTPException(status_code=502, detail=f"Could not load the page: {error.message}")


def scrape_page(url: str) -> tuple[str, str]:
    """Load the page and return (title, main text)."""
    with browser_lock:
        html = get_rendered_html(url)
    soup = BeautifulSoup(html, "html.parser")

    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()

    # Remove parts of the page that are not the main content
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg"]):
        tag.decompose()

    # Prefer <article> or <main> if the page has one, otherwise use the whole body
    main_part = soup.find("article") or soup.find("main") or soup.body or soup
    text = main_part.get_text(separator=" ")

    # Collapse all extra spaces and newlines into single spaces
    clean_text = " ".join(text.split())

    return title, clean_text[:MAX_TEXT_CHARS]


def summarize_text(title: str, text: str) -> str:
    """Ask Groq for a short summary of the scraped text."""
    if not GROQ_API_KEY:
        raise HTTPException(status_code=500, detail="GROQ_API_KEY is missing. Add it to backend/.env.")

    prompt = (
        "Summarize the following webpage.\n"
        "First write a 2-3 sentence overview.\n"
        "Then list 3 to 5 key points, each on its own line starting with '- '.\n"
        "Use plain text only, no markdown headings or bold text.\n\n"
        f"Page title: {title}\n\n"
        f"Page text:\n{text}"
    )

    # Groq uses the same request format as the OpenAI Chat Completions API
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}
    body = {
        "model": GROQ_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.5,
    }
    # gpt-oss models "think" before answering; keep that short and leave it out of the reply
    if GROQ_MODEL.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"
        body["include_reasoning"] = False

    try:
        response = requests.post(GROQ_URL, headers=headers, json=body, timeout=60)
    except requests.RequestException as error:
        raise HTTPException(status_code=502, detail=f"Could not reach Groq: {error}")

    if response.status_code == 429:
        raise HTTPException(
            status_code=429,
            detail="Groq free-tier rate limit reached. Please wait a minute and try again.",
        )

    if response.status_code != 200:
        # Groq returns errors like {"error": {"message": "..."}}
        try:
            message = response.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = response.text
        raise HTTPException(status_code=502, detail=f"AI request failed ({response.status_code}): {message}")

    summary = response.json()["choices"][0]["message"].get("content") or ""
    if not summary.strip():
        raise HTTPException(status_code=502, detail="The AI returned an empty summary.")

    return summary


def split_summary(summary: str) -> tuple[str, list[str]]:
    """Split the AI answer into the overview paragraph and the bullet points."""
    overview_lines = []
    key_points = []
    for line in summary.splitlines():
        line = line.strip()
        if line.startswith(("- ", "* ", "• ")):
            key_points.append(line[2:].strip())
        elif line:
            overview_lines.append(line)
    return " ".join(overview_lines), key_points


@app.get("/api/health")
def health():
    """Used by Render to check that the server is up."""
    return {"status": "ok"}


@app.post("/api/summarize", response_model=SummarizeResponse)
def summarize(request: SummarizeRequest):
    url = request.url.strip()
    check_url_is_safe(url)

    title, text = scrape_page(url)
    if len(text) < 50:
        raise HTTPException(
            status_code=422,
            detail="Not enough text found on this page. It may be blocking bots or require a login.",
        )

    summary = summarize_text(title, text)
    overview, key_points = split_summary(summary)

    return SummarizeResponse(url=url, title=title or url, overview=overview, key_points=key_points)
