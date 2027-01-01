"""Интеграционные тесты REST API /v1/books на реальной PostgreSQL."""

import httpx
import pytest

pytestmark = pytest.mark.asyncio

SHA_A = "a" * 64
SHA_B = "b" * 64
CREATE_PAYLOAD = {"sha256": SHA_A, "s3_key": "books/a.epub", "size_bytes": 100, "mime_type": "epub"}


async def test_create_card_returns_201(client: httpx.AsyncClient) -> None:
    """Создание новой карточки возвращает 201 и данные карточки."""
    response = await client.post("/v1/books", json=CREATE_PAYLOAD)

    assert response.status_code == 201
    body = response.json()
    assert body["sha256"] == SHA_A
    assert body["s3_key"] == "books/a.epub"


async def test_create_card_with_description_returns_201(client: httpx.AsyncClient) -> None:
    """Создание с описанием возвращает 201 и описание в ответе."""
    payload = {**CREATE_PAYLOAD, "description": "Текст сообщения Telegram"}
    response = await client.post("/v1/books", json=payload)

    assert response.status_code == 201
    assert response.json()["description"] == "Текст сообщения Telegram"


async def test_create_card_without_description(client: httpx.AsyncClient) -> None:
    """Создание без описания возвращает пустое описание."""
    response = await client.post("/v1/books", json=CREATE_PAYLOAD)

    assert response.status_code == 201
    assert response.json()["description"] is None


async def test_create_card_with_filename_returns_201(client: httpx.AsyncClient) -> None:
    """Создание с именем файла возвращает 201 и имя файла в ответе."""
    payload = {**CREATE_PAYLOAD, "filename": "Изучаем Python.pdf"}
    response = await client.post("/v1/books", json=payload)

    assert response.status_code == 201
    assert response.json()["filename"] == "Изучаем Python.pdf"


async def test_get_card_returns_filename(client: httpx.AsyncClient) -> None:
    """Чтение карточки возвращает сохранённое имя файла."""
    payload = {**CREATE_PAYLOAD, "filename": "book.pdf"}
    await client.post("/v1/books", json=payload)

    response = await client.get(f"/v1/books/{SHA_A}")
    assert response.json()["filename"] == "book.pdf"


async def test_update_card_changes_filename(client: httpx.AsyncClient) -> None:
    """Обновление filename через PATCH меняет его, не затирая mime_type."""
    payload = {**CREATE_PAYLOAD, "filename": "old.pdf"}
    await client.post("/v1/books", json=payload)

    response = await client.patch(f"/v1/books/{SHA_A}", json={"filename": "new.pdf"})

    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "new.pdf"
    assert body["mime_type"] == "epub"  # mime_type не затёрт (exclude_unset)


async def test_get_card_returns_description(client: httpx.AsyncClient) -> None:
    """Чтение карточки возвращает сохранённое описание."""
    payload = {**CREATE_PAYLOAD, "description": "Описание книги"}
    await client.post("/v1/books", json=payload)

    response = await client.get(f"/v1/books/{SHA_A}")

    assert response.status_code == 200
    assert response.json()["description"] == "Описание книги"


async def test_create_duplicate_card_returns_200(client: httpx.AsyncClient) -> None:
    """Повторный тот же SHA-256 возвращает 200 без дубликата."""
    await client.post("/v1/books", json=CREATE_PAYLOAD)
    response = await client.post("/v1/books", json=CREATE_PAYLOAD)

    assert response.status_code == 200
    assert response.json()["sha256"] == SHA_A


async def test_create_invalid_sha256_returns_422(client: httpx.AsyncClient) -> None:
    """Некорректный SHA-256 отклоняется с 422."""
    payload = {**CREATE_PAYLOAD, "sha256": "bad"}
    response = await client.post("/v1/books", json=payload)

    assert response.status_code == 422


async def test_get_card_returns_200(client: httpx.AsyncClient) -> None:
    """Чтение существующей карточки возвращает 200."""
    await client.post("/v1/books", json=CREATE_PAYLOAD)
    response = await client.get(f"/v1/books/{SHA_A}")

    assert response.status_code == 200
    assert response.json()["sha256"] == SHA_A


async def test_get_missing_card_returns_404(client: httpx.AsyncClient) -> None:
    """Чтение отсутствующей карточки возвращает 404."""
    response = await client.get(f"/v1/books/{SHA_B}")

    assert response.status_code == 404


async def test_list_cards_returns_page(client: httpx.AsyncClient) -> None:
    """Список возвращает карточки в пределах страницы."""
    await client.post("/v1/books", json=CREATE_PAYLOAD)
    await client.post("/v1/books", json={**CREATE_PAYLOAD, "sha256": SHA_B})
    response = await client.get("/v1/books", params={"limit": 1, "offset": 0})

    assert response.status_code == 200
    assert len(response.json()) == 1


async def test_update_card_changes_mime(client: httpx.AsyncClient) -> None:
    """Обновление MIME-типа возвращает карточку с изменённым значением."""
    await client.post("/v1/books", json=CREATE_PAYLOAD)
    response = await client.patch(f"/v1/books/{SHA_A}", json={"mime_type": "application/pdf"})

    assert response.status_code == 200
    assert response.json()["mime_type"] == "application/pdf"


async def test_update_missing_card_returns_404(client: httpx.AsyncClient) -> None:
    """Обновление отсутствующей карточки возвращает 404."""
    response = await client.patch(f"/v1/books/{SHA_B}", json={"mime_type": "epub"})

    assert response.status_code == 404


async def test_delete_card_returns_204(client: httpx.AsyncClient) -> None:
    """Удаление существующей карточки возвращает 204."""
    await client.post("/v1/books", json=CREATE_PAYLOAD)
    response = await client.delete(f"/v1/books/{SHA_A}")

    assert response.status_code == 204
    assert (await client.get(f"/v1/books/{SHA_A}")).status_code == 404


async def test_delete_missing_card_returns_404(client: httpx.AsyncClient) -> None:
    """Удаление отсутствующей карточки возвращает 404."""
    response = await client.delete(f"/v1/books/{SHA_B}")

    assert response.status_code == 404