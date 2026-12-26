"""RRHL preseason tournament predictions."""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape

from aiogram import F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from hockey_bot.bot import keyboards
from hockey_bot.bot.callbacks import MenuCb, PredCb, PreseasonCb
from hockey_bot.bot.presentation import show
from hockey_bot.bot.routes import RouteTable
from hockey_bot.db.models import User
from hockey_bot.game import preseason, settings_store
from hockey_bot.game.errors import GameError


router = RouteTable("predict")


def _home_text(
    matches,
    predictions_frozen: bool = False,
) -> str:
    lines = [
        "🏒 <b>ПРЕДСЕЗОННЫЙ ТУРНИР РРХЛ</b>",
        "",
        "Выберите матч и укажите команду, которая, по вашему прогнозу, победит.",
        "Прогнозы бесплатные. За каждый правильный ответ начисляется 650 монет.",
        "",
    ]

    if predictions_frozen:
        lines.extend([
            "🔒 <b>Приём прогнозов временно заморожен!</b>",
            "",
        ])

    if not matches:
        lines.append(
            "Матчи пока не добавлены администратором."
        )
        return "\n".join(lines)

    for match, pick in matches:
        home = escape(match.home_name)
        away = escape(match.away_name)

        if match.status == "settled":
            winner = (
                match.home_name
                if match.winner == "home"
                else match.away_name
            )
            state = f"Победитель: {escape(winner)}"

        elif predictions_frozen and pick == "home":
            state = f"🔒 Ваш сохранённый прогноз: {home}"

        elif predictions_frozen and pick == "away":
            state = f"🔒 Ваш сохранённый прогноз: {away}"

        elif predictions_frozen:
            state = "🔒 Выбор варианта ответа закрыт"

        elif pick == "home":
            state = f"Ваш прогноз: {home}"

        elif pick == "away":
            state = f"Ваш прогноз: {away}"

        else:
            state = "Вы ещё не выбрали победителя"

        lines.append(
            f"<b>Матч {match.id}:</b> {home} — {away}\n"
            f"<i>{state}</i>"
        )
        lines.append("")

    return "\n".join(lines)


aasync def _home(
    target,
    sf,
    user: User,
) -> None:
    async with sf() as session:
        matches = await preseason.list_for_user(
            session,
            user.id,
        )

        predictions_frozen = (
            await settings_store.is_preseason_frozen(session)
        )

    await show(
        target,
        _home_text(matches, predictions_frozen),
        keyboards.preseason_home(matches),
        visual=None,
    )


async def _match(
    target,
    sf,
    user: User,
    match_id: int,
) -> None:
    try:
        async with sf() as session:
            match, pick = await preseason.match_for_user(
                session,
                user.id,
                match_id,
            )

            predictions_frozen = (
                await settings_store.is_preseason_frozen(session)
            )
    except GameError as exc:
        if isinstance(target, CallbackQuery):
            await target.answer(exc.message, show_alert=True)
        else:
            await target.answer(exc.message)
        return

    lines = [
        f"🏒 <b>Матч {match.id}</b>",
        "",
        f"<b>{escape(match.home_name)}</b>",
        "против",
        f"<b>{escape(match.away_name)}</b>",
        "",
    ]

    if match.status == "settled":
        winner = (
            match.home_name
            if match.winner == "home"
            else match.away_name
        )

        lines.append(
            f"🏆 Победитель: <b>{escape(winner)}</b>"
        )

        if pick == match.winner:
            lines.append("")
            lines.append(
                "✅ Ваш прогноз правильный. 650 монет начислены."
            )
        elif pick is None:
            lines.append("")
            lines.append("Вы не делали прогноз на этот матч.")
        else:
            lines.append("")
            lines.append("Ваш прогноз не совпал с результатом.")

    else:
        if predictions_frozen:
            lines.append(
                "🔒 <b>Приём прогнозов временно заморожен.</b>"
            )

            if pick == "home":
                lines.append(
                    f"\nВаш сохранённый прогноз: "
                    f"{escape(match.home_name)}"
                )

            elif pick == "away":
                lines.append(
                    f"\nВаш сохранённый прогноз: "
                    f"{escape(match.away_name)}"
                )

            else:
                lines.append(
                    "\nВы не успели сделать прогноз до заморозки."
                )

        else:
            lines.append(
                "Выберите команду, которая, по вашему мнению, победит."
            )

            if pick == "home":
                lines.append(
                    f"\nВаш текущий выбор: {escape(match.home_name)}"
                )

            elif pick == "away":
                lines.append(
                    f"\nВаш текущий выбор: {escape(match.away_name)}"
                )

            lines.append(
                "\nПрогноз можно изменить до объявления результата."
            )

    await show(
        target,
        "\n".join(lines),
        keyboards.preseason_match(
            match,
            pick,
            predictions_frozen,
        ),
        visual=None,
    )


@router.message(Command("predict"))
async def cmd_predict(
    message: Message,
    sf,
    user: User,
) -> None:
    await _home(message, sf, user)


@router.callback_query(MenuCb.filter(F.action == "predict"))
async def on_predict(
    query: CallbackQuery,
    sf,
    user: User,
) -> None:
    await query.answer()
    await _home(query, sf, user)


@router.callback_query(PreseasonCb.filter())
async def on_preseason(
    query: CallbackQuery,
    callback_data: PreseasonCb,
    sf,
    user: User,
) -> None:
    if callback_data.action == "back":
        await query.answer()
        await _home(query, sf, user)
        return

    if callback_data.action == "open":
        await query.answer()
        await _match(
            query,
            sf,
            user,
            callback_data.match_id,
        )
        return

    if callback_data.action == "pick":
        try:
            async with sf() as session, session.begin():
                await preseason.set_pick(
                    session,
                    user.id,
                    callback_data.match_id,
                    callback_data.side,
                    datetime.now(UTC),
                )
        except GameError as exc:
            await query.answer(exc.message, show_alert=True)
            return

        await query.answer("Прогноз сохранён!")

        await _match(
            query,
            sf,
            user,
            callback_data.match_id,
        )
        return

    await query.answer(
        "Неизвестное действие.",
        show_alert=True,
    )


@router.callback_query(PredCb.filter())
async def on_old_prediction(
    query: CallbackQuery,
) -> None:
    await query.answer(
        "Этот прогноз больше не используется. Откройте «Предикты».",
        show_alert=True,
    )
