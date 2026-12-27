"""Поиск папки чатов Telegram и перечитывание её состава.

Источник диалогов — папка (dialog filter) в аккаунте Telegram. Сервис находит
фильтр по названию через ``GetDialogFiltersRequest()`` и берёт его чаты;
название и username диалога уточняются позже при чтении сообщений, здесь
достаточно peer id и типа. Периодическое перечитывание состава сводится к
повторному вызову :func:`list_folder_dialogs`.
"""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from telethon.tl.functions.messages import GetDialogFiltersRequest


class FolderNotFound(Exception):
    """Папка с указанным названием отсутствует в аккаунте."""

    def __init__(self, title: str) -> None:
        super().__init__(f"Папка чатов «{title}» не найдена в аккаунте Telegram")
        self.title = title


class FolderEmpty(Exception):
    """Папка найдена, но не содержит ни одного диалога."""

    def __init__(self, title: str) -> None:
        super().__init__(f"Папка чатов «{title}» не содержит диалогов")
        self.title = title


@dataclass(frozen=True)
class FolderDialog:
    """Диалог из папки: peer id и тип (channel/group/private)."""

    id: int
    kind: str


@runtime_checkable
class RequestExecutor(Protocol):
    """Минимальный интерфейс выполнения MTProto-запроса (Telethon-клиент)."""

    async def __call__(self, request): ...


def _folder_title(folder) -> str:
    """Заголовок папки строкой; Telethon отдаёт его как TextWithEntities."""
    title = getattr(folder, "title", None)
    text = getattr(title, "text", title)
    return text.strip() if isinstance(text, str) else ""


async def find_folder(executor: RequestExecutor, title: str):
    """Возвращает фильтр диалогов по названию или бросает ``FolderNotFound``.

    Сравнение без учёта регистра и краевых пробелов: ``books`` находит ``Books``.
    """
    wanted = title.strip().casefold()
    result = await executor(GetDialogFiltersRequest())
    for folder in getattr(result, "filters", None) or []:
        if _folder_title(folder).casefold() == wanted:
            return folder
    raise FolderNotFound(title)


def _iter_peers(folder) -> list:
    """Собирает peer-ссылки из папки, разворачивая обёртки ``FolderPeer``."""
    peers: list = []
    for attribute in ("pinned_peers", "include_peers"):
        for peer in getattr(folder, attribute, None) or []:
            peers.append(getattr(peer, "peer", peer))
    return peers


def _to_dialog(peer) -> FolderDialog | None:
    """Преобразует peer в ``FolderDialog`` по типу идентификатора."""
    channel_id = getattr(peer, "channel_id", None)
    if channel_id is not None:
        return FolderDialog(id=channel_id, kind="channel")
    chat_id = getattr(peer, "chat_id", None)
    if chat_id is not None:
        return FolderDialog(id=chat_id, kind="group")
    user_id = getattr(peer, "user_id", None)
    if user_id is not None:
        return FolderDialog(id=user_id, kind="private")
    return None


async def list_folder_dialogs(
    executor: RequestExecutor, title: str
) -> list[FolderDialog]:
    """Возвращает уникальные диалоги папки в порядке появления в фильтре.

    Бросает ``FolderNotFound``, если папки нет, и ``FolderEmpty``, если она
    пуста. Повторный вызов перечитывает состав папки.
    """
    folder = await find_folder(executor, title)
    dialogs = [dialog for dialog in (_to_dialog(peer) for peer in _iter_peers(folder)) if dialog]
    unique = list({dialog.id: dialog for dialog in dialogs}.values())
    if not unique:
        raise FolderEmpty(title)
    return unique