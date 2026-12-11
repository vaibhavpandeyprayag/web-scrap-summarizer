import ipaddress
import os
import socket
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from google import genai
from pydantic import BaseModel

# Load GEMINI_API_KEY (and optional GEMINI_MODEL) from backend/.env
load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Gemini has a large context window, but we cap the text to keep requests fast and cheap.
MAX_TEXT_CHARS = 15000

app = FastAPI(title="AI Web Scraper")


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


def scrape_page(url: str) -> tuple[str, str]:
    """Download the page and return (title, main text)."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; AIWebScraper/1.0)"}
    try:
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
    except requests.RequestException as error:
        raise HTTPException(status_code=502, detail=f"Could not fetch the page: {error}")

    if "html" not in response.headers.get("Content-Type", ""):
        raise HTTPException(status_code=400, detail="That URL does not point to an HTML page.")

    soup = BeautifulSoup(response.text, "html.parser")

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
    """Ask Gemini for a short summary of the scraped text."""
    if not GEMINI_API_KEY:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is missing. Add it to backend/.env.")

    prompt = (
        "Summarize the following webpage.\n"
        "First write a 2-3 sentence overview.\n"
        "Then list 3 to 5 key points, each on its own line starting with '- '.\n"
        "Use plain text only, no markdown headings or bold text.\n\n"
        f"Page title: {title}\n\n"
        f"Page text:\n{text}"
    )

    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        interaction = client.interactions.create(model=GEMINI_MODEL, input=prompt, store=False)
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"AI request failed: {error}")

    if not interaction.output_text:
        raise HTTPException(status_code=502, detail="The AI returned an empty summary.")

    return interaction.output_text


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


@app.post("/api/summarize", response_model=SummarizeResponse)
def summarize(request: SummarizeRequest):
    url = request.url.strip()
    check_url_is_safe(url)

    title, text = scrape_page(url)
    if len(text) < 50:
        raise HTTPException(
            status_code=422,
            detail="Not enough text found on this page. It may need JavaScript to load its content.",
        )

    summary = summarize_text(title, text)
    overview, key_points = split_summary(summary)

    return SummarizeResponse(url=url, title=title or url, overview=overview, key_points=key_points)
