import { useEffect, useState } from "react";
import { listBooksWithoutMetadata, reprocessBook } from "../api.js";

// Список книг без метаданных: импортированные, но не дошедшие до каталога
// (нет записи в book_metadata). У каждой книги — кнопка повторной обработки,
// публикующая событие в RabbitMQ (сервер выбирает book.converted/book.ingested
// по наличию markdown в S3).
export default function NoMetadataPage() {
  const [books, setBooks] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [busySha, setBusySha] = useState(null); // sha256 книги с идущей публикацией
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
      <h1>Книги без метаданных</h1>
      <p>Импортированные книги, не дошедшие до каталога (нет библиографических данных).</p>
      {error && <p style={{ color: "red" }}>{error}</p>}
      {message && <p style={{ color: "green" }}>{message}</p>}
      {loading && <p>Загрузка…</p>}
      {!loading && !error && books.length === 0 && <p>Книг нет — все обогащены метаданными.</p>}
      {books.length > 0 && (
        <table border="1" cellPadding="6" style={{ borderCollapse: "collapse" }}>
          <thead>
            <tr>
              <th>SHA-256</th>
              <th>MIME</th>
              <th>Размер</th>
              <th>Импорт</th>
              <th>Markdown</th>
              <th>Действие</th>
            </tr>
          </thead>
          <tbody>
            {books.map((book) => (
              <tr key={book.sha256}>
                <td><code>{book.sha256.slice(0, 12)}…</code></td>
                <td>{book.mime_type || "—"}</td>
                <td>{fmtSize(book.size_bytes)}</td>
                <td>{book.created_at ? String(book.created_at).slice(0, 10) : "—"}</td>
                <td>{book.has_markdown ? "есть" : "нет"}</td>
                <td>
                  <button
                    onClick={() => handleReprocess(book.sha256)}
                    disabled={busySha === book.sha256}
                  >
                    {busySha === book.sha256 ? "Запуск…" : "Повторить обработку"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}