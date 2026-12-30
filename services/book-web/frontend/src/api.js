// Клиент JSON API book-web. Все функции возвращают распарсенный JSON
// или бросают Error при неуспешном ответе.

const JSON_HEADERS = { "Content-Type": "application/json" };

async function _getJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Ошибка ${response.status}: ${url}`);
  }
  return response.json();
}

// Поиск/список книг: q — строка поиска (по всем полям), limit/offset — пагинация.
export function searchBooks({ q = "", limit = 20, offset = 0 } = {}) {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (q) params.set("q", q);
  return _getJson(`/api/books?${params.toString()}`);
}

// Список авторов с префикс-фильтром по первым символам имени.
export function listAuthors(prefix = "") {
  const params = new URLSearchParams();
  if (prefix) params.set("q", prefix);
  const query = params.toString();
  return _getJson(`/api/authors${query ? `?${query}` : ""}`);
}

// Список издательств с префикс-фильтром по первым символам названия.
export function listPublishers(prefix = "") {
  const params = new URLSearchParams();
  if (prefix) params.set("q", prefix);
  const query = params.toString();
  return _getJson(`/api/publishers${query ? `?${query}` : ""}`);
}

// Карточка книги по SHA-256.
export function getBook(sha256) {
  return _getJson(`/api/books/${sha256}`);
}

// URL первой страницы книги (изображение; для не-PDF — заглушка).
export function firstPageUrl(sha256) {
  return `/api/books/${sha256}/first-page`;
}

export { JSON_HEADERS };
