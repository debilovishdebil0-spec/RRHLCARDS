"""Private chat controls for operators configured through ADMIN_IDS."""
import shlex
from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from hockey_bot.game import admin, promos as promo_service
from hockey_bot.game.errors import GameError

HELP = (
    "/creat_promo количество_монет количество_активаций\n"
    "Управление игрой\n"
    "/find_player ник\n"
    "/give_coins #номер сумма\n"
    "/set_balance #номер сумма\n"
    "/give_card #номер код_карты\n"
    "/give_pack #номер тип_пака\n"
    "/clan_rename номер_клана название\n"
    "/matchmaking on или off\n"
    "/opponents on или off"
)


def build_router(admin_ids: frozenset[int]) -> Router:
    router = Router(name="operator")
    router.message.filter(F.chat.type == "private", F.from_user.id.in_(admin_ids))

    @router.message(Command("admin"))
    async def help_screen(message: Message) -> None:
        await message.answer(HELP)

    @router.message(Command("creat_promo"))
    async def create_promo(message: Message, command: CommandObject, sf) -> None:
        try:
            args = shlex.split(command.args or "")

            if len(args) != 2:
                raise ValueError

            coins = int(args[0])
            max_uses = int(args[1])

        except ValueError:
            await message.answer(
                "Неверный формат.\n\n"
                "Пример:\n"
                "<code>/creat_promo 1000 50</code>\n\n"
                "Первое число — количество монет.\n"
                "Второе число — количество активаций."
            )
            return

        if not message.from_user:
            return

        try:
            async with sf() as session, session.begin():
                promo = await promo_service.create(
                    session,
                    coins,
                    max_uses,
                    message.from_user.id,
                )

        except GameError as exc:
            await message.answer(exc.message)
            return

        await message.answer(
            "✅ <b>Промокод создан!</b>\n\n"
            f"Код: <code>{promo.code}</code>\n"
            f"Награда: <b>{promo.coins} монет</b>\n"
            f"Активаций: <b>{promo.max_uses}</b>"
        )

    @router.message(Command("find_player"))
    async def find_player(message: Message, command: CommandObject, sf) -> None:
        query = (command.args or "").strip()

        if not query:
            await message.answer(
                "Укажите один из вариантов:\n"
                "/find_player Иван\n"
                "/find_player @username\n"
                "/find_player 123456789\n"
                "/find_player #15"
            )
            return

        try:
            async with sf() as session:
                users = await admin.find_users(session, query)

        except GameError as exc:
            await message.answer(exc.message)
            return

        lines = ["🔎 <b>Найденные игроки:</b>", ""]

        for player in users:
            username = f"@{player.username}" if player.username else "Не указан"

            lines.append(
                f"👤 <b>{player.display_name}</b>\n"
                f"Username: <code>{username}</code>\n"
                f"Внутренний номер: <code>#{player.id}</code>\n"
                f"Telegram ID: <code>{player.tg_id}</code>"
            )
            lines.append("")

        await message.answer("\n".join(lines))
    
    @router.message(Command("give_coins", "set_balance", "give_card", "give_pack",
                            "clan_rename", "matchmaking", "opponents"))
    async def manage(message: Message, command: CommandObject, sf) -> None:
        if not message.from_user or message.from_user.id not in admin_ids:
            return
        actor = message.from_user.id
        args = (command.args or "").strip()
        action = command.command
        try:
            async with sf() as session, session.begin():
                if action in ("matchmaking", "opponents"):
                    if args not in ("on", "off"):
                        raise ValueError
                    toggle = admin.toggle_matchmaking if action == "matchmaking" else admin.toggle_bots
                    await toggle(session, actor, args == "on")
                else:
                    ref, value = args.split(maxsplit=1)
                    if action == "clan_rename":
                        await admin.clan_rename(session, actor, int(ref), value)
                    elif not ref.startswith("#") or not ref[1:].isdigit():
                        raise ValueError
                    elif action == "give_card":
                        await admin.give_card(session, actor, ref, value)
                    elif action == "give_pack":
                        await admin.give_pack(session, actor, ref, value)
                    elif action == "give_coins":
                        await admin.give_coins(session, actor, ref, int(value))
                    elif action == "set_balance":
                        await admin.set_balance(session, actor, ref, int(value))
        except (ValueError, GameError):
            await message.answer("Операция отклонена. Проверьте аргументы и правила игры. /admin")
            return
        await message.answer("Готово.")

    return router
