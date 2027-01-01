// Клиент JSON API book-web. Все функции возвращают распарсенный JSON
// или бросают Error при неуспешном ответе.

const JSON_HEADERS = { "Content-Type": "application/json" };

// Приводит поле authors к массиву строк. Каталог может вернуть authors строкой
// (JSON-строка массива, например '["Имя"]', либо 'null') — разбираем её; null/
// undefined/«null» — пустой массив. Защита рендера от падения, если тип поля
// окажется отличным от массива (иначе .join у строки бросает TypeError).
export function asAuthorList(value) {
  if (Array.isArray(value)) return value;
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (!trimmed || trimmed === "null") return [];
    try {
      const parsed = JSON.parse(trimmed);
      if (Array.isArray(parsed)) return parsed;
      if (typeof parsed === "string") return [parsed];
    } catch {
      // не JSON — считаем строку одним автором
    }
    return [trimmed];
  }
  return [];
}

async function _getJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Ошибка ${response.status}: ${url}`);
  }
  return response.json();
}

// Поиск/список книг: q — строка полнотекстового поиска (совместимость),
// fields — {поле: значение} для поиска по отдельным полям (логическое И),
// limit/offset — пагинация.
export function searchBooks({ q = "", fields = {}, limit = 20, offset = 0 } = {}) {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (q) params.set("q", q);
  for (const [key, value] of Object.entries(fields)) {
    if (value) params.set(key, value);
  }
  return _getJson(`/api/books?${params.toString()}`);
}

// URL скачивания оригинала книги (используется в <a download>).
export function downloadBookUrl(sha256) {
  return `/api/books/${sha256}/download`;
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

// Семантический поиск по смыслу (book-search + Qdrant): запрос на естественном
// языке, результат — найденные фрагменты Markdown со ссылкой на книгу.
export function semanticSearch(query, topK = 10) {
  const params = new URLSearchParams({ q: query, top_k: String(topK) });
  return _getJson(`/api/semantic-search?${params.toString()}`);
}

// URL первой страницы книги (изображение; для не-PDF — заглушка).
export function firstPageUrl(sha256) {
  return `/api/books/${sha256}/first-page`;
}

// Список книг без метаданных: импортированные (book-cards), но не дошедшие
// до каталога (нет записи в book_metadata). Каждая — с признаком has_markdown.
export function listBooksWithoutMetadata(limit = 100) {
  const params = new URLSearchParams({ limit: String(limit) });
  return _getJson(`/api/books/without-metadata?${params.toString()}`);
}

// Повторная обработка книги: публикация события в RabbitMQ (book.converted
// или book.ingested — сервер решает по наличию markdown в S3).
export async function reprocessBook(sha256) {
  const response = await fetch(`/api/books/${sha256}/reprocess`, { method: "POST" });
  if (!response.ok) {
    throw new Error(`Ошибка ${response.status}: не удалось запустить повторную обработку`);
  }
  return response.json();
}

export { JSON_HEADERS };
