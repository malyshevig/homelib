import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { searchBooks } from "../api.js";

// Список книг с поиском по всем полям (название, автор, ISBN, издательство, год).
export default function BooksPage() {
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [books, setBooks] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    searchBooks({ q: query })
      .then((data) => {
        if (!cancelled) setBooks(data);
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
  }, [query]);

  return (
    <div>
      <h1>Книги</h1>
      <form onSubmit={(e) => { e.preventDefault(); setQuery(input); }}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Поиск: название, автор, ISBN, издательство, год"
          style={{ width: "60%" }}
        />
        <button type="submit">Найти</button>
      </form>
      {error && <p style={{ color: "red" }}>{error}</p>}
      {loading && <p>Загрузка…</p>}
      <ul>
        {books.map((book) => (
          <li key={book.sha256}>
            <Link to={`/books/${book.sha256}`}>{book.title || "(без названия)"}</Link>
            {" — "}
            {(book.authors || []).join(", ")}
            {book.publisher && ` · ${book.publisher}`}
            {book.year && ` (${book.year})`}
          </li>
        ))}
      </ul>
      {!loading && !error && books.length === 0 && <p>Ничего не найдено.</p>}
    </div>
  );
}
