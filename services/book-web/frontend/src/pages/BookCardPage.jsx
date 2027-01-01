import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { getBook, firstPageUrl, downloadBookUrl, asAuthorList } from "../api.js";

// Карточка книги: библиография, данные исходного файла (имя/размер/MIME из
// book-cards), описание, первая страница и скачивание оригинала.
const fmtSize = (bytes) => (bytes ? `${(bytes / 1024 / 1024).toFixed(1)} МБ` : "—");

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

  if (error) return <p className="error">{error}</p>;
  if (!book) return <p className="muted">Загрузка…</p>;

  return (
    <div>
      <p>
        <Link to="/">← К списку книг</Link>
      </p>
      <div className="book-view">
        <div className="cover">
          <img src={firstPageUrl(sha256)} alt="Первая страница" />
        </div>
        <div>
          <h1>{book.title || "(без названия)"}</h1>
          {asAuthorList(book.authors).length > 0 && (
            <p className="authors">{asAuthorList(book.authors).join(", ")}</p>
          )}
          <p>
            <a className="btn btn-primary" href={downloadBookUrl(sha256)} download>
              Скачать
            </a>
          </p>
          <dl className="specs">
            <dt>ISBN</dt>
            <dd>{book.isbn || "—"}</dd>
            <dt>Издательство</dt>
            <dd>{book.publisher || "—"}{book.year && ` (${book.year})`}</dd>
            <dt>Имя файла</dt>
            <dd>{book.filename || "—"}</dd>
            <dt>Размер</dt>
            <dd>{fmtSize(book.size_bytes)}</dd>
            <dt>MIME</dt>
            <dd>{book.mime_type || "—"}</dd>
          </dl>
          {book.description && <p>{book.description}</p>}
        </div>
      </div>
    </div>
  );
}