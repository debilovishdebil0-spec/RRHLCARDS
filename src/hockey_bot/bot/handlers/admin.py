"""Private chat controls for operators configured through ADMIN_IDS."""
import shlex
from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from datetime import UTC, datetime

from hockey_bot.game import (
    admin,
    preseason,
    promos as promo_service,
    settings_store,
)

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
    "\n\nПредсезонный турнир:\n"
    '/preseason_add "Команда 1" "Команда 2"\n'
    "/preseason_list\n"
    '/preseason_edit ID "Команда 1" "Команда 2"\n'
    "/preseason_delete ID\n"
    "/preseason_freeze on|off\n"
    "/preseason_result ID 1|2"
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

    @router.message(Command("preseason_add"))
    async def preseason_add(
        message: Message,
        command: CommandObject,
        sf,
    ) -> None:
        try:
            args = shlex.split(command.args or "")

            if len(args) != 2:
                raise ValueError

            async with sf() as session, session.begin():
                match = await preseason.add_match(
                    session,
                    args[0],
                    args[1],
                )

        except ValueError:
            await message.answer(
                'Формат:\n'
                '<code>/preseason_add "Команда 1" "Команда 2"</code>'
            )
            return

        except GameError as exc:
            await message.answer(exc.message)
            return

        await message.answer(
            "✅ Матч добавлен!\n\n"
            f"<b>Матч {match.id}:</b>\n"
            f"{match.home_name} — {match.away_name}"
        )


    @router.message(Command("preseason_list"))
    async def preseason_list(
        message: Message,
        sf,
    ) -> None:
        async with sf() as session:
            matches = await preseason.list_matches(session)

        if not matches:
            await message.answer("Матчи ещё не добавлены.")
            return

        lines = ["🏒 <b>Матчи предсезонного турнира</b>", ""]

        for match in matches:
            if match.status == "settled":
                winner = (
                    match.home_name
                    if match.winner == "home"
                    else match.away_name
                )
                status = f"Завершён · победитель: {winner}"
            else:
                status = "Открыт"

            lines.append(
                f"<b>Матч {match.id}:</b> "
                f"{match.home_name} — {match.away_name}\n"
                f"Статус: {status}"
            )
            lines.append("")

        await message.answer("\n".join(lines))


    @router.message(Command("preseason_edit"))
    async def preseason_edit(
        message: Message,
        command: CommandObject,
        sf,
    ) -> None:
        try:
            args = shlex.split(command.args or "")

            if len(args) != 3 or not args[0].isdigit():
                raise ValueError

            match_id = int(args[0])

            async with sf() as session, session.begin():
                match = await preseason.edit_match(
                    session,
                    match_id,
                    args[1],
                    args[2],
                )

        except ValueError:
            await message.answer(
                'Формат:\n'
                '<code>/preseason_edit 1 "Команда 1" "Команда 2"</code>'
            )
            return

        except GameError as exc:
            await message.answer(exc.message)
            return

        await message.answer(
            f"✅ Матч {match.id} обновлён:\n"
            f"{match.home_name} — {match.away_name}"
        )


    @router.message(Command("preseason_delete"))
    async def preseason_delete(
        message: Message,
        command: CommandObject,
        sf,
    ) -> None:
        try:
            args = shlex.split(command.args or "")

            if len(args) != 1 or not args[0].isdigit():
                raise ValueError

            match_id = int(args[0])

            async with sf() as session, session.begin():
                await preseason.delete_match(
                    session,
                    match_id,
                )

        except ValueError:
            await message.answer(
                "Формат: <code>/preseason_delete 1</code>"
            )
            return

        except GameError as exc:
            await message.answer(exc.message)
            return

        await message.answer(
            f"✅ Матч {match_id} удалён."
        )

    @router.message(Command("preseason_freeze"))
    async def preseason_freeze(
        message: Message,
        command: CommandObject,
        sf,
    ) -> None:
        args = shlex.split(command.args or "")

        if len(args) != 1 or args[0] not in ("on", "off"):
            await message.answer(
                "Неверный формат команды.\n\n"
                "<code>/preseason_freeze on</code> — "
                "заморозить все предикты.\n\n"
                "<code>/preseason_freeze off</code> — "
                "разморозить все предикты."
            )
            return

        frozen = args[0] == "on"

        async with sf() as session, session.begin():
            await settings_store.set_preseason_frozen(
                session,
                frozen,
            )

        if frozen:
            await message.answer(
                "🔒 <b>Все предикты заморожены!</b>\n\n"
                "Игроки больше не могут выбирать или менять "
                "варианты ответа ни в одном матче."
            )
        else:
            await message.answer(
                "🔓 <b>Все предикты разморожены!</b>\n\n"
                "Игроки снова могут выбирать и менять "
                "варианты ответа во всех открытых матчах."
            )

    @router.message(Command("preseason_result"))
    async def preseason_result(
        message: Message,
        command: CommandObject,
        sf,
    ) -> None:
        try:
            args = shlex.split(command.args or "")

            if (
                len(args) != 2
                or not args[0].isdigit()
                or args[1] not in ("1", "2")
            ):
                raise ValueError

            match_id = int(args[0])
            winner_side = "home" if args[1] == "1" else "away"

            async with sf() as session, session.begin():
                winner_name, rewarded = await preseason.set_result(
                    session,
                    match_id,
                    winner_side,
                    datetime.now(UTC),
                )

        except ValueError:
            await message.answer(
                "Формат:\n"
                "<code>/preseason_result 1 1</code>\n\n"
                "1 — победила первая команда.\n"
                "2 — победила вторая команда."
            )
            return

        except GameError as exc:
            await message.answer(exc.message)
            return

        amount = len(rewarded) * preseason.REWARD_COINS

        await message.answer(
            "🏆 <b>Результат матча объявлен!</b>\n\n"
            f"Матч: {match_id}\n"
            f"Победитель: <b>{winner_name}</b>\n\n"
            f"Правильных прогнозов: <b>{len(rewarded)}</b>\n"
            f"Награда каждому: <b>650 монет</b>\n"
            f"Всего начислено: <b>{amount}</b> монет."
        )

    return router
