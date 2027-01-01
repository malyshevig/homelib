import { useEffect, useMemo, useState } from "react";
import { listPublishers } from "../api.js";

// Список издательств с клиентской фильтрацией: весь список загружается один
// раз, фильтрация идёт на клиенте по мере ввода, без запросов к серверу.
export default function PublishersPage() {
  const [query, setQuery] = useState("");
  const [publishers, setPublishers] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listPublishers()
      .then((data) => {
        // Пустые записи (книги без издательства) в список не выводим
        if (!cancelled) setPublishers(data.filter((p) => p && p.trim()));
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
    if (!q) return publishers;
    return publishers.filter((publisher) => publisher.toLowerCase().includes(q));
  }, [publishers, query]);

  return (
    <div>
      <h1>Издательства</h1>
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Фильтр по названию"
        style={{ width: "60%" }}
      />
      {error && <p style={{ color: "red" }}>{error}</p>}
      {loading && <p>Загрузка…</p>}
      <ul>
        {filtered.map((publisher) => (
          <li key={publisher}>{publisher}</li>
        ))}
      </ul>
      {!loading && !error && filtered.length === 0 && <p>Издательства не найдены.</p>}
    </div>
  );
}
