from __future__ import annotations

import asyncio
import html
import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import MessageEntityType, ParseMode, StickerType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    MessageEntity,
)

from bot.config import Config, load_config
from bot.database import Database

PAGE_SIZE = 10
MAX_CUSTOM_EMOJI_PER_MESSAGE = 10
router = Router()


def is_admin(user_id: int | None, config: Config) -> bool:
    return bool(user_id is not None and user_id in config.admin_ids)


def display_user(first_name: str, username: str | None, user_id: int) -> str:
    name = html.escape(first_name)
    if username:
        return f"{name} (@{html.escape(username)}, <code>{user_id}</code>)"
    return f"{name} (<code>{user_id}</code>)"


def admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Пользователи", callback_data="admin:users:0")],
            [InlineKeyboardButton(text="Последние emoji", callback_data="admin:events:0")],
        ]
    )


def required_channel_kb(channel: str) -> InlineKeyboardMarkup:
    subscribe_url = f"https://t.me/{channel.lstrip('@')}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Подписаться", url=subscribe_url)],
            [InlineKeyboardButton(text="Проверить подписку", callback_data="sub:check")],
        ]
    )


def paginated_kb(section: str, page: int, total: int) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    nav: list[InlineKeyboardButton] = []

    if page > 0:
        nav.append(
            InlineKeyboardButton(
                text="⬅️ Назад", callback_data=f"admin:{section}:{page - 1}"
            )
        )
    if (page + 1) * PAGE_SIZE < total:
        nav.append(
            InlineKeyboardButton(
                text="Вперёд ➡️", callback_data=f"admin:{section}:{page + 1}"
            )
        )

    if nav:
        rows.append(nav)

    rows.append([InlineKeyboardButton(text="Меню", callback_data="admin:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def sticker_pack_link(set_name: str | None, sticker_type: StickerType | None) -> str | None:
    if not set_name:
        return None
    if sticker_type == StickerType.CUSTOM_EMOJI:
        return f"https://t.me/addemoji/{set_name}"
    return f"https://t.me/addstickers/{set_name}"


def utf16_entity_text(text: str, offset: int, length: int) -> str | None:
    if not text:
        return None

    raw = text.encode("utf-16-le")
    start = offset * 2
    end = (offset + length) * 2
    if start < 0 or end <= start or start >= len(raw):
        return None

    try:
        return raw[start:end].decode("utf-16-le")
    except UnicodeDecodeError:
        return None


def utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


@router.message(CommandStart())
async def cmd_start(message: Message, config: Config) -> None:
    lines = [
        "Отправь custom emoji или sticker, и я верну его ID + ссылку на пак.",
    ]
    if config.require_channel:
        lines.append(f"Для использования требуется подписка на {config.required_channel}.")
    await message.answer("\n".join(lines))


async def is_user_subscribed(bot: Bot, user_id: int, channel: str) -> bool:
    member = await bot.get_chat_member(chat_id=channel, user_id=user_id)
    return member.status not in {"left", "kicked"}


async def ensure_subscription(message: Message, config: Config) -> bool:
    if not config.require_channel:
        return True

    user = message.from_user
    if user is None:
        return False

    try:
        if await is_user_subscribed(message.bot, user.id, config.required_channel):
            return True
    except (TelegramBadRequest, TelegramForbiddenError):
        await message.answer(
            "Не удалось проверить подписку на канал. "
            "Убедись, что бот добавлен в канал и попробуй снова.",
            reply_markup=required_channel_kb(config.required_channel),
        )
        return False

    await message.answer(
        f"Для использования бота нужна подписка на {config.required_channel}.",
        reply_markup=required_channel_kb(config.required_channel),
    )
    return False


@router.message(Command("admin"))
async def cmd_admin(message: Message, config: Config) -> None:
    if not is_admin(message.from_user.id if message.from_user else None, config):
        await message.answer("Нет доступа.")
        return

    await message.answer("Админка", reply_markup=admin_menu_kb())


async def build_users_page(page: int, db: Database) -> tuple[str, InlineKeyboardMarkup]:
    total = await db.users_count()
    if total == 0:
        return "Пользователей пока нет.", paginated_kb("users", 0, 0)

    max_page = (total - 1) // PAGE_SIZE
    page = min(max(page, 0), max_page)
    users = await db.get_users(limit=PAGE_SIZE, offset=page * PAGE_SIZE)

    lines = [f"<b>Пользователи</b> ({total})", f"Страница {page + 1}/{max_page + 1}", ""]
    for row in users:
        lines.append(f"• {display_user(row.first_name, row.username, row.user_id)}")
        lines.append(f"emoji: {row.emoji_count}")
        lines.append(f"последний пак: {html.escape(row.last_pack_link or '—')}")
        lines.append(f"last_seen: <code>{row.last_seen}</code>")
        lines.append("")

    return "\n".join(lines).strip(), paginated_kb("users", page, total)


async def build_events_page(page: int, db: Database) -> tuple[str, InlineKeyboardMarkup]:
    total = await db.events_count()
    if total == 0:
        return "Событий emoji пока нет.", paginated_kb("events", 0, 0)

    max_page = (total - 1) // PAGE_SIZE
    page = min(max(page, 0), max_page)
    events = await db.get_events(limit=PAGE_SIZE, offset=page * PAGE_SIZE)

    lines = [f"<b>Последние emoji</b> ({total})", f"Страница {page + 1}/{max_page + 1}", ""]
    for row in events:
        user_text = display_user(row.first_name, row.username, row.user_id)
        lines.append(f"• {user_text}")
        lines.append(f"emoji: {html.escape(row.emoji_symbol or '—')}")
        lines.append(f"id: <code>{html.escape(row.emoji_id)}</code>")
        lines.append(f"pack: {html.escape(row.pack_link or '—')}")
        lines.append(f"at: <code>{row.created_at}</code>")
        lines.append("")

    return "\n".join(lines).strip(), paginated_kb("events", page, total)


@router.callback_query(F.data.startswith("admin:"))
async def admin_callbacks(
    callback: CallbackQuery,
    config: Config,
    db: Database,
) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None, config):
        await callback.answer("Нет доступа", show_alert=True)
        return

    data = callback.data or ""
    parts = data.split(":")

    if len(parts) < 2:
        await callback.answer("Неверная команда", show_alert=True)
        return

    section = parts[1]

    if section == "menu":
        if callback.message:
            try:
                await callback.message.edit_text(
                    "Админка",
                    reply_markup=admin_menu_kb(),
                    disable_web_page_preview=True,
                )
            except TelegramBadRequest as exc:
                if "message is not modified" not in str(exc).lower():
                    raise
        await callback.answer()
        return

    if len(parts) != 3 or not parts[2].isdigit():
        await callback.answer("Неверная команда", show_alert=True)
        return

    page = int(parts[2])

    if section == "users":
        text, kb = await build_users_page(page, db)
    elif section == "events":
        text, kb = await build_events_page(page, db)
    else:
        await callback.answer("Неизвестный раздел", show_alert=True)
        return

    if callback.message:
        try:
            await callback.message.edit_text(
                text,
                reply_markup=kb,
                disable_web_page_preview=True,
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer()


@router.callback_query(F.data == "sub:check")
async def sub_check_callback(callback: CallbackQuery, config: Config) -> None:
    user = callback.from_user
    if user is None:
        await callback.answer("Не удалось определить пользователя", show_alert=True)
        return

    if not config.require_channel:
        await callback.answer("Проверка подписки отключена")
        return

    try:
        subscribed = await is_user_subscribed(callback.bot, user.id, config.required_channel)
    except (TelegramBadRequest, TelegramForbiddenError):
        await callback.answer("Не удалось проверить подписку", show_alert=True)
        return

    if not subscribed:
        await callback.answer("Подписка не найдена", show_alert=True)
        return

    if callback.message:
        try:
            await callback.message.edit_text(
                "Подписка подтверждена. Отправляй emoji или sticker.",
                disable_web_page_preview=True,
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer("Подписка подтверждена")


def extract_custom_emoji_entities(message: Message) -> list[tuple[str, str | None]]:
    text = message.text or ""
    entities = message.entities or []
    result: list[tuple[str, str | None]] = []

    for entity in entities:
        if entity.type != MessageEntityType.CUSTOM_EMOJI or not entity.custom_emoji_id:
            continue

        symbol = utf16_entity_text(text, entity.offset, entity.length)
        result.append((entity.custom_emoji_id, symbol))

    return result


@router.message(F.text)
async def handle_text_emoji(message: Message, db: Database, config: Config) -> None:
    if message.text and message.text.startswith("/"):
        return

    extracted = extract_custom_emoji_entities(message)
    if not extracted:
        text = (message.text or "").strip()
        if text and not any(ch.isalnum() for ch in text):
            await message.answer("Это обычный Unicode emoji, у него нет Telegram ID.")
        return

    if len(extracted) > MAX_CUSTOM_EMOJI_PER_MESSAGE:
        await message.answer(
            f"Можно отправить максимум {MAX_CUSTOM_EMOJI_PER_MESSAGE} custom emoji в одном сообщении."
        )
        return

    if not await ensure_subscription(message, config):
        return

    ids = list({emoji_id for emoji_id, _ in extracted})
    links_by_id: dict[str, str | None] = {emoji_id: None for emoji_id in ids}

    try:
        stickers = await message.bot.get_custom_emoji_stickers(custom_emoji_ids=ids)
    except TelegramBadRequest:
        stickers = []

    symbols_by_id: dict[str, str | None] = {}
    for sticker in stickers:
        if sticker.custom_emoji_id and sticker.emoji:
            symbols_by_id[sticker.custom_emoji_id] = sticker.emoji
        if sticker.custom_emoji_id and sticker.set_name:
            links_by_id[sticker.custom_emoji_id] = f"https://t.me/addemoji/{sticker.set_name}"

    response_items: list[tuple[str, str, str | None]] = []
    user = message.from_user
    if user is None:
        return

    for emoji_id, symbol in extracted:
        resolved_symbol = symbol or symbols_by_id.get(emoji_id)
        pack_link = links_by_id.get(emoji_id)
        await db.save_event(
            user_id=user.id,
            first_name=user.first_name,
            username=user.username,
            emoji_id=emoji_id,
            emoji_symbol=resolved_symbol,
            pack_link=pack_link,
        )
        response_items.append((emoji_id, pack_link or "не найден", resolved_symbol))

    text_parts: list[str] = []
    entities: list[MessageEntity] = []
    for index, (emoji_id, pack_text, _) in enumerate(response_items):
        if index > 0:
            text_parts.append("\n\n")

        prefix = "emoji: "
        marker = "🙂"
        line = f"{prefix}{marker}\nid: {emoji_id}\npack: {pack_text}"
        current_text = "".join(text_parts)
        entity_offset = utf16_len(current_text + prefix)
        entities.append(
            MessageEntity(
                type=MessageEntityType.CUSTOM_EMOJI,
                offset=entity_offset,
                length=utf16_len(marker),
                custom_emoji_id=emoji_id,
            )
        )
        text_parts.append(line)

    try:
        await message.answer(
            "".join(text_parts),
            entities=entities,
            parse_mode=None,
            disable_web_page_preview=True,
        )
    except TelegramBadRequest:
        fallback_lines: list[str] = []
        for emoji_id, pack_text, symbol in response_items:
            fallback_lines.append(f"emoji: {symbol or '—'}")
            fallback_lines.append(f"id: {emoji_id}")
            fallback_lines.append(f"pack: {pack_text}")
            fallback_lines.append("")
        await message.answer(
            "\n".join(fallback_lines).strip(),
            parse_mode=None,
            disable_web_page_preview=True,
        )


@router.message(F.sticker)
async def handle_sticker(message: Message, db: Database, config: Config) -> None:
    sticker = message.sticker
    user = message.from_user
    if not sticker or not user:
        return

    if not await ensure_subscription(message, config):
        return

    emoji_id = sticker.custom_emoji_id or sticker.file_id
    pack_link = sticker_pack_link(sticker.set_name, sticker.type)

    await db.save_event(
        user_id=user.id,
        first_name=user.first_name,
        username=user.username,
        emoji_id=emoji_id,
        emoji_symbol=sticker.emoji,
        pack_link=pack_link,
    )

    # Возвращаем сам стикер, чтобы в ответе он отображался "нормально".
    # Для некоторых forwarded сообщений Telegram может запретить повторную отправку.
    try:
        await message.answer_sticker(sticker.file_id)
    except (TelegramBadRequest, TelegramForbiddenError):
        pass

    if sticker.custom_emoji_id:
        prefix = "emoji: "
        marker = "🙂"
        text = f"{prefix}{marker}\nid: {emoji_id}\npack: {pack_link or 'не найден'}"
        entity = MessageEntity(
            type=MessageEntityType.CUSTOM_EMOJI,
            offset=utf16_len(prefix),
            length=utf16_len(marker),
            custom_emoji_id=sticker.custom_emoji_id,
        )
        try:
            await message.answer(
                text,
                entities=[entity],
                parse_mode=None,
                disable_web_page_preview=True,
            )
        except TelegramBadRequest:
            await message.answer(
                "\n".join(
                    [
                        f"emoji: {sticker.emoji or '—'}",
                        f"id: {emoji_id}",
                        f"pack: {pack_link or 'не найден'}",
                    ]
                ),
                parse_mode=None,
                disable_web_page_preview=True,
            )
    else:
        await message.answer(
            "\n".join(
                [
                    f"emoji: {sticker.emoji or '—'}",
                    f"id: {emoji_id}",
                    f"pack: {pack_link or 'не найден'}",
                ]
            ),
            parse_mode=None,
            disable_web_page_preview=True,
        )


async def main() -> None:
    logging.basicConfig(level=logging.INFO)

    config = load_config()
    db = Database(config.db_path)
    await db.connect()

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = Dispatcher()
    dp.include_router(router)

    try:
        await dp.start_polling(bot, config=config, db=db)
    finally:
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
