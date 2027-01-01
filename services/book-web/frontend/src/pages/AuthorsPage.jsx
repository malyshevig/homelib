import { useEffect, useMemo, useState } from "react";
import { listAuthors } from "../api.js";

// Список авторов с клиентской фильтрацией: весь список загружается один раз,
// фильтрация идёт на клиенте по мере ввода, без запросов к серверу.
export default function AuthorsPage() {
  const [query, setQuery] = useState("");
  const [authors, setAuthors] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listAuthors()
      .then((data) => {
        // Пустые записи (книги без автора) в список не выводим
        if (!cancelled) setAuthors(data.filter((a) => a && a.trim()));
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return authors;
    return authors.filter((author) => author.toLowerCase().includes(q));
  }, [authors, query]);

  return (
    <div>
      <h1>Авторы</h1>
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Фильтр по имени"
        style={{ width: "60%" }}
      />
      {error && <p style={{ color: "red" }}>{error}</p>}
      {loading && <p>Загрузка…</p>}
      <ul>
        {filtered.map((author) => (
          <li key={author}>{author}</li>
        ))}
      </ul>
      {!loading && !error && filtered.length === 0 && <p>Авторы не найдены.</p>}
    </div>
  );
}
