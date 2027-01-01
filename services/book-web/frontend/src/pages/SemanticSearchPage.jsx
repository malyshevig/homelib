import { useState } from "react";
import { semanticSearch } from "../api.js";

// Семантический поиск по смыслу: запрос на естественном языке, результаты —
// найденные фрагменты Markdown со ссылкой на книгу (book-search + Qdrant).
export default function SemanticSearchPage() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);

  async function onSubmit(e) {
    e.preventDefault();
    const q = query.trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    setSearched(true);
    try {
      setResults(await semanticSearch(q));
    } catch (err) {
      setError(err.message);
      setResults([]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <h1>Семантический поиск</h1>
      <p>Поиск по смыслу: опишите, что ищете, на естественном языке.</p>
      <form onSubmit={onSubmit}>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Например: книги по машинному обучению"
          style={{ width: "60%" }}
        />
        <button type="submit" disabled={loading}>
          Найти
        </button>
      </form>
      {error && <p style={{ color: "red" }}>{error}</p>}
      {loading && <p>Идёт поиск…</p>}
      {!loading && searched && !error && results.length === 0 && (
        <p>Ничего не найдено.</p>
      )}
      <ul>
        {results.map((item, idx) => (
          <li key={idx}>
            <a href={`/books/${item.sha256}`}>{item.text}</a>
          </li>
        ))}
      </ul>
    </div>
  );
}
