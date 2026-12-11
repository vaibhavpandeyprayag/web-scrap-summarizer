import { useState, type FormEvent } from 'react'

// Backend address. Empty locally (Vite's dev proxy forwards /api to localhost:8000).
// On Render, set VITE_API_URL to the backend URL, e.g. https://my-backend.onrender.com
const API_URL = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

type Summary = {
  url: string
  title: string
  overview: string
  key_points: string[]
}

function App() {
  const [url, setUrl] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [summary, setSummary] = useState<Summary | null>(null)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!url.trim()) {
      setError('Please paste a URL first.')
      return
    }

    setLoading(true)
    setError('')
    setSummary(null)

    try {
      const response = await fetch(`${API_URL}/api/summarize`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: url.trim() }),
      })
      const data = await response.json()

      if (!response.ok) {
        // FastAPI sends error messages in the "detail" field
        setError(typeof data.detail === 'string' ? data.detail : 'Something went wrong.')
      } else {
        setSummary(data)
      }
    } catch {
      setError('Could not reach the backend. It may be starting up, so try again in a minute.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="container">
      <h1>AI Web Summarizer</h1>
      <p className="subtitle">Paste a link and get a short AI summary of the page.</p>

      {/* Only shown on the deployed site (where VITE_API_URL is set), not in local development */}
      {API_URL && (
        <aside className="notice" aria-label="Hosting notice">
          <strong>Note:</strong> The backend runs on Render's free plan. It goes to sleep after 15 minutes
          without requests, so the first summary after that can take about a minute while it wakes up. If
          that first request fails, please try again.
        </aside>
      )}

      <form className="search" onSubmit={handleSubmit}>
        <label htmlFor="url-input" className="visually-hidden">
          Webpage URL
        </label>
        <input
          id="url-input"
          type="url"
          placeholder="https://example.com/article"
          value={url}
          onChange={(event) => setUrl(event.target.value)}
          disabled={loading}
          required
        />
        <button type="submit" disabled={loading}>
          {loading ? 'Summarizing...' : 'Summarize'}
        </button>
      </form>

      {loading && (
        <div className="loading" role="status">
          <span className="spinner" aria-hidden="true"></span>
          Loading... reading the page and asking the AI.
        </div>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {summary && (
        <section className="card" aria-live="polite">
          <h2>{summary.title}</h2>
          <a href={summary.url} target="_blank" rel="noopener noreferrer" className="source">
            {summary.url}
          </a>

          <p className="overview">{summary.overview}</p>

          {summary.key_points.length > 0 && (
            <>
              <h3>Key points</h3>
              <ul>
                {summary.key_points.map((point, index) => (
                  <li key={index}>{point}</li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}
    </main>
  )
}

export default App
