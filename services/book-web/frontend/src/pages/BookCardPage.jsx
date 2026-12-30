import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { getBook, firstPageUrl } from "../api.js";

// Карточка книги: библиография, описание, обложка и первая страница.
// Первая страница грузится из /api/books/{sha256}/first-page: для PDF — реальный
// рендер, для других форматов — заглушка (возвращается API без ошибки).
export default function BookCardPage() {
  const { sha256 } = useParams();
  const [book, setBook] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getBook(sha256)
      .then((data) => {
        if (!cancelled) setBook(data);
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [sha256]);

  if (error) return <p style={{ color: "red" }}>{error}</p>;
  if (!book) return <p>Загрузка…</p>;

  return (
    <div>
      <Link to="/">← К списку книг</Link>
      <h1>{book.title || "(без названия)"}</h1>
      <p><strong>Авторы:</strong> {(book.authors || []).join(", ") || "—"}</p>
      <p><strong>ISBN:</strong> {book.isbn || "—"}</p>
      <p><strong>Издательство:</strong> {book.publisher || "—"}{book.year && ` (${book.year})`}</p>
      {book.description && <p>{book.description}</p>}
      {book.cover_url && (
        <p><img src={book.cover_url} alt="Обложка" style={{ maxWidth: 200 }} /></p>
      )}
      <h2>Первая страница</h2>
      <img
        src={firstPageUrl(sha256)}
        alt="Первая страница"
        style={{ maxWidth: "100%", border: "1px solid #ccc" }}
      />
    </div>
  );
}
