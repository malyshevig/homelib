import { useEffect, useState } from "react";
import { listPublishers } from "../api.js";

// Список издательств с поиском по первым символам названия (префикс-фильтр).
export default function PublishersPage() {
  const [input, setInput] = useState("");
  const [prefix, setPrefix] = useState("");
  const [publishers, setPublishers] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listPublishers(prefix)
      .then((data) => {
        if (!cancelled) setPublishers(data);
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
  }, [prefix]);

  return (
    <div>
      <h1>Издательства</h1>
      <form onSubmit={(e) => { e.preventDefault(); setPrefix(input); }}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Поиск по первым символам названия"
          style={{ width: "60%" }}
        />
        <button type="submit">Найти</button>
      </form>
      {error && <p style={{ color: "red" }}>{error}</p>}
      {loading && <p>Загрузка…</p>}
      <ul>
        {publishers.map((publisher) => (
          <li key={publisher}>{publisher}</li>
        ))}
      </ul>
      {!loading && !error && publishers.length === 0 && <p>Издательства не найдены.</p>}
    </div>
  );
}
