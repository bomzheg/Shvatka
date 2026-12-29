import asyncio
import json
import logging
import typing
from collections.abc import Iterable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime

from adaptix import Retort
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, ReactionTypeCustomEmoji, ReactionTypeEmoji, ReactionTypePaid
from aiogram.utils.markdown import html_decoration as hd

from shvatka.core.interfaces.dal.game_play import GamePreparer
from shvatka.core.models import dto, enums
from shvatka.core.models.dto import KeyTime, action, hints
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.core.views.game import (
    AnyViewTask,
    DuplicateKey,
    EffectsKey,
    Event,
    GameFinished,
    GameFinishedByAll,
    GameLogEvent,
    GameLogType,
    GameLogWriter,
    GameView,
    GameViewPreparer,
    InputContainer,
    LevelLeft,
    LevelTestCompleted,
    LevelUp,
    NewOrg,
    OrgNotifier,
    SendHint,
    SendPuzzle,
    ShowEffects,
    WrongKey,
    group_by_team,
)
from shvatka.tgbot.views.bot_alert import BotAlert
from shvatka.tgbot.views.hint_sender import HintSender, SentHint
from shvatka.tgbot.views.keys import KeyEmoji
from shvatka.tgbot.views.pinner import MessagePinner, PinCategory

PREPARE_GAME_TEMPLATE = (
    "Игра {game_name} начнётся через {second_left} сек. \n"
    "Ваша команда {team_name} будет получать уровни и подсказки прямо тут.\n"
    "Ключи так же вводите прямо сюда. Один ключ - одно сообщение. "
    "Формат ключей SHСЛОВО или СХСЛОВО. Все буквы обязательно большими. Удачи!"
)

logger = logging.getLogger(__name__)


@dataclass
class BotInputContainer(InputContainer):
    message: Message

    def get_message_id(self) -> int | None:
        return self.message.message_id if self.message else None


async def get_message_id(input_container: InputContainer) -> int | None:
    if isinstance(input_container, BotInputContainer):
        return input_container.get_message_id()
    else:
        return None


def format_level(level: dto.Level | None) -> str:
    if level is None or level.number_in_game is None:
        return ""
    return f"Уровень №{level.number_in_game + 1}. "


def format_bonus(bonus: float) -> str:
    if bonus >= 0:
        return f"Бонус: {bonus:.2f} мин."
    else:
        return f"Штраф: {bonus:.2f} мин."


def format_bonus_key(bonus: float, key: KeyTime) -> str:
    if bonus >= 0:
        return (
            f"{KeyEmoji.bonus.value}Бонусный ключ {hd.code(key.text)}.\n"
            f"Бонус: {bonus:.2f} мин."
        )
    else:
        return (
            f"{KeyEmoji.bonus.value}Штрафной ключ {hd.code(key.text)}.\n"
            f"Штраф: {bonus:.2f} мин."
        )


def map_effect_to_reaction(
    effect: action.Effects,
) -> list[ReactionTypeEmoji | ReactionTypeCustomEmoji | ReactionTypePaid]:
    if effect.moves_team():
        return [ReactionTypeEmoji(emoji="👍")]
    elif effect.hints_:
        return [ReactionTypeEmoji(emoji="🤓")]
    elif effect.bonus_minutes:
        return [ReactionTypeEmoji(emoji="🤩")]
    elif effect.is_no_effects():
        return [ReactionTypeEmoji(emoji="👍")]
    else:
        return []


@dataclass
class BotView(GameViewPreparer, GameView):
    bot: Bot
    hint_sender: HintSender
    bot_alert: BotAlert
    pinner: MessagePinner

    async def prepare_game_view(
        self,
        game: dto.Game,
        teams: Iterable[dto.Team],
        orgs: Iterable[dto.Organizer],
        dao: GamePreparer,
    ) -> None:
        # TODO set bot commands for orgs, hide bot commands for players
        if not game.start_at:
            await self.bot_alert.alert(f"Not set up game.start_at for game_id={game.id}")
            logger.error("not set up game.start_at", extra={"game_id": game.id})
            raise RuntimeError("not set up game.start_at")
        prepared: list[int] = []
        for team in teams:
            if (chat_id := team.get_chat_id()) is None:
                continue
            await self._prepare_team(game=game, team=team, chat_id=chat_id, dao=dao)
            prepared.append(chat_id)
        # a previous game could be finished abnormally and leave pinned messages.
        # cleaning them up is the least important part of the preparation, so it
        # goes last: a flood limit hit here doesn't cost anyone the prepare message
        for chat_id in prepared:
            await self.unpin_all(chat_id)

    async def _prepare_team(
        self, game: dto.Game, team: dto.Team, chat_id: int, dao: GamePreparer
    ) -> None:
        assert game.start_at is not None
        try:
            await self.bot.send_message(
                chat_id=chat_id,
                text=PREPARE_GAME_TEMPLATE.format(
                    game_name=hd.quote(game.name),
                    second_left=(game.start_at - datetime.now(tz_utc)).seconds,
                    team_name=hd.quote(team.name),
                ),
            )
        except TelegramAPIError as e:
            logger.exception(
                "can't send prepare message to team",
                exc_info=e,
                extra={"team_id": team.id, "chat_id": chat_id},
            )
            await self.bot_alert.alert(
                f"can't send prepare message to team {team.id} [{e.__class__.__name__}]"
            )
        try:
            await self.bot.edit_message_reply_markup(
                chat_id=chat_id,
                message_id=await dao.get_poll_msg(team=team, game=game),
                reply_markup=None,
            )
        except TelegramAPIError as e:
            logger.warning("can't remove waivers keyboard for team %s", team.id, exc_info=e)

    async def show(self, tasks: Sequence[AnyViewTask]) -> None:
        await asyncio.gather(*(self._show_to_team(group) for group in group_by_team(tasks)))

    async def _show_to_team(self, tasks: Sequence[AnyViewTask]) -> None:
        for task in tasks:
            await self._show_one(task)

    async def _show_one(self, task: AnyViewTask) -> None:
        match task:
            case SendPuzzle():
                await self.send_puzzle(task.team, task.level)
            case LevelLeft():
                await self.level_left(task.team, task.level)
            case SendHint():
                await self.send_hint(task.team, task.hint_number, task.level)
            case DuplicateKey():
                await self.duplicate_key(task.key, task.input_container)
            case WrongKey():
                await self.wrong_key(task.key, task.input_container)
            case EffectsKey():
                await self.effects_key(task.key, task.effects, task.input_container, task.level)
            case GameFinished():
                await self.game_finished(task.team, task.input_container)
            case GameFinishedByAll():
                await self.game_finished_by_all(task.team)
            case ShowEffects():
                await self.effects(task.team, task.effects, task.input_container, task.level)
            case _:
                typing.assert_never(task)

    async def send_puzzle(self, team: dto.Team, level: dto.Level) -> None:
        assert level.number_in_game is not None
        if (chat_id := team.get_chat_id()) is None:
            return
        # an admin may send it again
        await self.pinner.unpin(chat_id, PinCategory.level, level.number_in_game)
        sent = await self.hint_sender.send_hints(
            chat_id=chat_id,
            hint_containers=level.get_hint(0).hint,
            caption=hd.bold(f"Уровень № {level.number_in_game + 1}"),
        )
        await self.pin_level(chat_id, sent, level)

    async def level_left(self, team: dto.Team, level: dto.Level) -> None:
        if (chat_id := team.get_chat_id()) is None:
            return
        await self.pinner.unpin(chat_id, PinCategory.level, level.number_in_game)

    async def pin_level(self, chat_id: int, sent: SentHint, level: dto.Level) -> None:
        await self.pinner.pin(
            chat_id,
            sent.parts,
            PinCategory.level,
            caption=sent.caption,
            level_number=level.number_in_game,
        )

    async def send_hint(self, team: dto.Team, hint_number: int, level: dto.Level) -> None:
        assert level.number_in_game is not None
        hint = level.get_hint(hint_number)
        if level.is_last_hint(hint_number):
            hint_caption = (
                f"Последняя подсказка уровня №{level.number_in_game + 1} ({hint.time} мин.):\n"
            )
        else:
            hint_caption = f"Уровень №{level.number_in_game + 1}. Подсказка ({hint.time} мин.):\n"
        if (chat_id := team.get_chat_id()) is None:
            return
        sent = await self.hint_sender.send_hints(
            chat_id=chat_id,
            hint_containers=hint.hint,
            caption=hint_caption,
        )
        await self.pin_level(chat_id, sent, level)

    async def duplicate_key(self, key: dto.KeyTime, input_container: InputContainer) -> None:
        if (chat_id := key.team.get_chat_id()) is None:
            return
        reply_to = await get_message_id(input_container)
        try:
            await self.bot.send_message(
                reply_to_message_id=reply_to,
                chat_id=chat_id,
                text=(
                    f"{KeyEmoji.duplicate.value}Ключ {hd.code(key.text)} "
                    f"({'не' if key.type_ == enums.KeyType.wrong else ''}верный) "
                    f"уже был введён ранее."
                ),
            )
        except TelegramAPIError as e:
            logger.exception("can't send view about duplicate key", exc_info=e)
        if reply_to is not None:
            await self.bot.set_message_reaction(
                chat_id=chat_id, message_id=reply_to, reaction=[ReactionTypeEmoji(emoji="😴")]
            )

    async def correct_key(
        self, key: dto.KeyTime, input_container: InputContainer, level: dto.Level | None
    ) -> None:
        if (chat_id := key.team.get_chat_id()) is None:
            return
        reply_to = await get_message_id(input_container)
        try:
            await self.bot.send_message(
                reply_to_message_id=reply_to,
                chat_id=chat_id,
                text=(
                    f"{format_level(level)}"
                    f"{KeyEmoji.correct.value}Ключ {hd.code(key.text)} верный! Поздравляю!"
                ),
            )
        except TelegramAPIError as e:
            logger.exception("can't send view about correct key", exc_info=e)

    async def wrong_key(self, key: dto.KeyTime, input_container: InputContainer) -> None:
        if (chat_id := key.team.get_chat_id()) is None:
            return
        reply_to = await get_message_id(input_container)
        try:
            await self.bot.send_message(
                reply_to_message_id=reply_to,
                chat_id=chat_id,
                text=f"{KeyEmoji.incorrect.value}Ключ {hd.code(key.text)} неверный.",
            )
        except TelegramAPIError as e:
            logger.exception("can't send view about wrong key", exc_info=e)
        if reply_to is not None:
            await self.bot.set_message_reaction(
                chat_id=chat_id, message_id=reply_to, reaction=[ReactionTypeEmoji(emoji="👎")]
            )

    async def effects_key(
        self,
        key: dto.KeyTime,
        effects: action.Effects,
        input_container: InputContainer,
        level: dto.Level | None,
    ) -> None:
        await self.correct_key(key, input_container, level)
        if effects.bonus_minutes:
            await self.bonus_key(key, effects.bonus_minutes, input_container)
        if effects.hints_:
            await self.hint(key.team, effects.hints_, input_container, level)

        if (reply_to := await get_message_id(input_container)) is not None:
            if (chat_id := key.team.get_chat_id()) is None:
                return
            if reaction := map_effect_to_reaction(effects):
                try:
                    await self.bot.set_message_reaction(
                        chat_id=chat_id, message_id=reply_to, reaction=reaction
                    )
                except Exception as e:
                    logger.exception("can't set message reaction as effects", exc_info=e)

    async def bonus_key(
        self, key: dto.KeyTime, bonus: float, input_container: InputContainer
    ) -> None:
        if (chat_id := key.team.get_chat_id()) is None:
            return
        reply_to = await get_message_id(input_container)
        try:
            await self.bot.send_message(
                reply_to_message_id=reply_to,
                chat_id=chat_id,
                text=format_bonus_key(bonus, key),
            )
        except TelegramAPIError as e:
            logger.exception("can't send view bonus key", exc_info=e)

    async def game_finished(self, team: dto.Team, input_container: InputContainer) -> None:
        if (chat_id := team.get_chat_id()) is None:
            return
        try:
            await self.bot.send_message(
                chat_id=chat_id,
                text="Игра завершена! Поздравляю!",
            )
        except TelegramAPIError as e:
            logger.exception("can't send game finished to team %s", team.id, exc_info=e)
        await self.unpin_all(chat_id)

    async def game_finished_by_all(self, team: dto.Team) -> None:
        # TODO change bot commands
        if (chat_id := team.get_chat_id()) is None:
            return
        await self.unpin_all(chat_id)

    async def unpin_all(self, chat_id: int) -> None:
        await self.pinner.unpin(chat_id, PinCategory.level)
        await self.pinner.unpin(chat_id, PinCategory.bonus)

    async def hint(
        self,
        team: dto.Team,
        hint: Sequence[hints.AnyHint],
        input_container: InputContainer,
        level: dto.Level | None,
    ):
        if (chat_id := team.get_chat_id()) is None:
            return
        sent = await self.hint_sender.send_hints(
            chat_id=chat_id,
            hint_containers=hint,
            caption=f"{format_level(level)}Бонусная подсказка",
            reply_to_message_id=await get_message_id(input_container),
        )
        await self.pinner.pin(chat_id, sent.parts, PinCategory.bonus, caption=sent.caption)

    async def bonus(
        self,
        team: dto.Team,
        bonus: float,
        input_container: InputContainer,
        level: dto.Level | None,
    ) -> None:
        if (chat_id := team.get_chat_id()) is None:
            return
        try:
            await self.bot.send_message(
                reply_to_message_id=await get_message_id(input_container),
                chat_id=chat_id,
                text=f"{format_level(level)}{format_bonus(bonus)}",
            )
        except TelegramAPIError as e:
            logger.exception("can't send view bonus key", exc_info=e)

    async def effects(
        self,
        team: dto.Team,
        effects: action.Effects,
        input_container: InputContainer,
        level: dto.Level | None,
    ) -> None:
        if effects.bonus_minutes:
            await self.bonus(team, effects.bonus_minutes, input_container, level)
        if effects.hints_:
            await self.hint(team, effects.hints_, input_container, level)


@dataclass
class GameBotLog(GameLogWriter):
    bot: Bot
    log_chat_id: int

    async def log(self, event_log: GameLogEvent) -> None:
        match event_log:
            case GameLogEvent(GameLogType.GAME_WAIVERS_STARTED):
                text = "Начался сбор вейверов на игру {game}"
            case GameLogEvent(GameLogType.GAME_PLANED):
                text = "Начало игры {game} запланировано на {at}"
            case GameLogEvent(GameLogType.GAME_STARTED):
                text = "Игра {game} началась"
            case GameLogEvent(GameLogType.GAME_FINISHED):
                text = "Игра {game} завершена"
            case GameLogEvent(GameLogType.TEAMS_MERGED):
                text = (
                    "Капитан {captain} объединил "
                    "свою команду {primary_team} с форумной {secondary_team}"
                )
            case GameLogEvent(GameLogType.PLAYERS_MERGED):
                text = "Игрок в боте {primary} объединён с форумным {secondary}"
            case GameLogEvent(GameLogType.TEAM_CREATED):
                text = "Создана команда {team}. Капитан: {captain}"
            case _:
                raise ValueError
        data = {k: hd.quote(v) for k, v in event_log.data.items()}
        await self.bot.send_message(chat_id=self.log_chat_id, text=text.format_map(data))


@dataclass
class BotOrgNotifier(OrgNotifier):
    bot: Bot
    retort: Retort

    async def notify(self, event: Event) -> None:
        match event:
            case LevelUp():
                for org in event.orgs_list:
                    if org.player.get_chat_id() is None:
                        logger.warning("player %s have no user chat_id", org.player)
                        continue
                    with suppress(TelegramAPIError):
                        await self.notify_level_up(event, org)
            case NewOrg():
                for org in event.orgs_list:
                    if org.player.get_chat_id() is None:
                        logger.warning("player %s have no user chat_id", org.player)
                        continue
                    with suppress(TelegramAPIError):
                        await self.notify_new_org(event, org)
            case LevelTestCompleted():
                for org in event.orgs_list:
                    if org.player.get_chat_id() is None:
                        logger.warning("player %s have no user chat_id", org.player)
                        continue
                    with suppress(TelegramAPIError):
                        await self.level_test_completed(event, org)

    async def notify_level_up(self, level_up: LevelUp, org: dto.Organizer):
        assert level_up.new_level.number_in_game is not None
        await self.bot.send_message(
            chat_id=org.player.get_chat_id(),  # type: ignore[arg-type]
            text=f"Команда {hd.quote(level_up.team.name)} перешла "
            f"на уровень {level_up.new_level.number_in_game + 1} "
            f"({level_up.new_level.name_id})",
        )

    async def notify_new_org(self, new_org: NewOrg, org: dto.Organizer):
        await self.bot.send_message(
            chat_id=org.player.get_chat_id(),  # type: ignore[arg-type]
            text=f"На игру {hd.quote(new_org.game.name)} "
            f"добавлен новый орг {hd.quote(new_org.org.player.name_mention)}",
        )

    async def level_test_completed(self, event: LevelTestCompleted, org: dto.Organizer):
        results = json.dumps(self.retort.dump(event.result.full_data), ensure_ascii=False)[:3000]
        await self.bot.send_message(
            chat_id=org.player.get_chat_id(),  # type: ignore[arg-type]
            text=f"Тестирование уровня {event.suite.level.name_id}.\n"
            f"Игрок {hd.quote(event.suite.tester.player.name_mention)} "
            f"закончил тестирование уровня за {event.result.td.seconds // 60} минут "
            f"{event.result.td.seconds % 60} c.\n"
            f"{hd.pre(hd.quote(results))}",
        )
