import { useEffect, useState } from "react";
import { listAuthors } from "../api.js";

// Список авторов с поиском по первым символам имени (префикс-фильтр).
export default function AuthorsPage() {
  const [input, setInput] = useState("");
  const [prefix, setPrefix] = useState("");
  const [authors, setAuthors] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listAuthors(prefix)
      .then((data) => {
        if (!cancelled) setAuthors(data);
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
      <h1>Авторы</h1>
      <form onSubmit={(e) => { e.preventDefault(); setPrefix(input); }}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Поиск по первым символам имени"
          style={{ width: "60%" }}
        />
        <button type="submit">Найти</button>
      </form>
      {error && <p style={{ color: "red" }}>{error}</p>}
      {loading && <p>Загрузка…</p>}
      <ul>
        {authors.map((author) => (
          <li key={author}>{author}</li>
        ))}
      </ul>
      {!loading && !error && authors.length === 0 && <p>Авторы не найдены.</p>}
    </div>
  );
}
