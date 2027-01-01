import { useEffect, useState } from "react";
import { listBooksWithoutMetadata, reprocessBook, downloadBookUrl } from "../api.js";

// Список книг без метаданных: импортированные, но не дошедшие до каталога
// (нет записи в book_metadata). Все поля файла + скачивание + повторная
// обработка (публикует событие в RabbitMQ; сервер выбирает book.converted /
// book.ingested по наличию markdown в S3).
export default function NoMetadataPage() {
  const [books, setBooks] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [busySha, setBusySha] = useState(null);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listBooksWithoutMetadata()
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
  }, []);

  const handleReprocess = async (sha256) => {
    setBusySha(sha256);
    setMessage(null);
    try {
      const result = await reprocessBook(sha256);
      setMessage(
        result.has_markdown
          ? "Повторная обработка запущена: обогащение метаданными (book.converted)."
          : "Повторная обработка запущена: конвертация (book.ingested)."
      );
    } catch (e) {
      setMessage(`Ошибка: ${e.message}`);
    } finally {
      setBusySha(null);
    }
  };

  const fmtSize = (bytes) => (bytes ? `${(bytes / 1024 / 1024).toFixed(1)} МБ` : "—");

  return (
    <div>
      <h1 className="page-title">Книги без метаданных</h1>
      <p className="page-sub">Импортированные книги, не дошедшие до каталога (нет библиографических данных).</p>
      {error && <p className="error">{error}</p>}
      {message && <p className="muted">{message}</p>}
      {loading && <p className="muted">Загрузка…</p>}
      {!loading && !error && books.length === 0 && (
        <p className="empty">Книг нет — все обогащены метаданными.</p>
      )}
      {books.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th>SHA-256</th>
              <th>Имя файла</th>
              <th>Описание</th>
              <th>MIME</th>
              <th>Размер</th>
              <th>Импорт</th>
              <th>Markdown</th>
              <th>Действия</th>
            </tr>
          </thead>
          <tbody>
            {books.map((book) => (
              <tr key={book.sha256}>
                <td className="mono">{book.sha256.slice(0, 12)}…</td>
                <td>{book.filename || "—"}</td>
                <td>{book.description || "—"}</td>
                <td>{book.mime_type || "—"}</td>
                <td>{fmtSize(book.size_bytes)}</td>
                <td>{book.created_at ? String(book.created_at).slice(0, 10) : "—"}</td>
                <td>{book.has_markdown ? "есть" : "нет"}</td>
                <td>
                  <div style={{ display: "flex", gap: "6px" }}>
                    <a className="btn btn-sm" href={downloadBookUrl(book.sha256)} download>
                      Скачать
                    </a>
                    <button
                      className="btn btn-sm"
                      onClick={() => handleReprocess(book.sha256)}
                      disabled={busySha === book.sha256}
                    >
                      {busySha === book.sha256 ? "Запуск…" : "Повторить"}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}