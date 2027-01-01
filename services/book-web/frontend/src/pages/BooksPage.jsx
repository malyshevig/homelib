import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { searchBooks, downloadBookUrl, asAuthorList } from "../api.js";

// Поля поиска (логическое И): параметр API → подпись в панели
const FIELDS = [
  ["title", "Название"],
  ["author", "Автор"],
  ["publisher", "Издательство"],
  ["year", "Год"],
  ["isbn", "ISBN"],
  ["filename", "Имя файла"],
  ["description", "Описание"],
];
const EMPTY = Object.fromEntries(FIELDS.map(([k]) => [k, ""]));

// Столбцы таблицы: ключ → заголовок и извлечение значения для сортировки.
// Числовые/датовые значения извлекаются как числа (корректная сортировка).
const COLUMNS = [
  { key: "title", label: "Название", get: (b) => b.title || "" },
  { key: "authors", label: "Авторы", get: (b) => asAuthorList(b.authors).join(", ") },
  { key: "publisher", label: "Издательство", get: (b) => b.publisher || "" },
  { key: "year", label: "Год", get: (b) => Number(b.year) || 0 },
  { key: "isbn", label: "ISBN", get: (b) => b.isbn || "" },
  { key: "filename", label: "Имя файла", get: (b) => b.filename || "" },
  { key: "created_at", label: "Дата получения", get: (b) => (b.created_at ? new Date(b.created_at).getTime() : 0) },
];

// Сравнение двух извлечённых значений: числа — по числовой оси, остальное — строка.
function compareValues(a, b) {
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), "ru");
}

// Таблица книг: поиск по отдельным полям (логическое И), сортировка по столбцам,
// дата получения и скачивание.
export default function BooksPage() {
  const [form, setForm] = useState(EMPTY);
  const [fields, setFields] = useState(EMPTY);
  const [books, setBooks] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [sortKey, setSortKey] = useState(null);
  const [sortDir, setSortDir] = useState("asc");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    searchBooks({ fields })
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
  }, [fields]);

  const submit = (e) => {
    e.preventDefault();
    setFields({ ...form });
  };
  const reset = () => {
    setForm(EMPTY);
    setFields(EMPTY);
  };

  // Клик по заголовку: тот же столбец — сменить порядок, иначе — сортировать по нему.
  const toggleSort = (key) => {
    if (sortKey === key) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
  };

  const sorted = useMemo(() => {
    if (!sortKey) return books;
    const column = COLUMNS.find((c) => c.key === sortKey);
    const dir = sortDir === "asc" ? 1 : -1;
    return [...books].sort((x, y) => dir * compareValues(column.get(x), column.get(y)));
  }, [books, sortKey, sortDir]);

  return (
    <div>
      <h1 className="page-title">Книги</h1>

      <form className="search-panel" onSubmit={submit}>
        {FIELDS.map(([key, label]) => (
          <div className="field" key={key}>
            <label htmlFor={key}>{label}</label>
            <input
              id={key}
              value={form[key]}
              onChange={(e) => setForm({ ...form, [key]: e.target.value })}
            />
          </div>
        ))}
        <div className="search-actions">
          <button type="submit" className="btn btn-primary">Найти</button>
          <button type="button" className="btn" onClick={reset}>Сброс</button>
        </div>
      </form>

      {error && <p className="error">{error}</p>}
      {loading && <p className="muted">Загрузка…</p>}

      {!loading && !error && (
        <>
          <p className="count">Найдено книг: {books.length}</p>
          {books.length === 0 ? (
            <p className="empty">Ничего не найдено.</p>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  {COLUMNS.map((col) => (
                    <th
                      key={col.key}
                      className="sortable"
                      onClick={() => toggleSort(col.key)}
                      title="Сортировать"
                    >
                      {col.label}
                      {sortKey === col.key && (
                        <span className="sort-arrow">{sortDir === "asc" ? " ▲" : " ▼"}</span>
                      )}
                    </th>
                  ))}
                  <th>Действия</th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((book) => (
                  <tr key={book.sha256}>
                    <td>
                      <Link to={`/books/${book.sha256}`}>{book.title || "(без названия)"}</Link>
                    </td>
                    <td>{asAuthorList(book.authors).join(", ") || "—"}</td>
                    <td>{book.publisher || "—"}</td>
                    <td>{book.year || "—"}</td>
                    <td className="mono">{book.isbn || "—"}</td>
                    <td>{book.filename || "—"}</td>
                    <td className="nowrap">
                      {book.created_at
                        ? new Date(book.created_at).toLocaleDateString("ru-RU")
                        : "—"}
                    </td>
                    <td>
                      <a className="btn btn-sm" href={downloadBookUrl(book.sha256)} download>
                        Скачать
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </div>
  );
}