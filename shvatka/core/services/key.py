import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from shvatka.core.games.level_leaver import LevelLeaver
from shvatka.core.interfaces.current_game import CurrentGameProvider
from shvatka.core.interfaces.dal.game_play import GamePlayerDao
from shvatka.core.models import dto
from shvatka.core.models.dto import action
from shvatka.core.models.dto.action import Effects
from shvatka.core.utils import exceptions
from shvatka.core.utils.input_validation import is_key_valid

logger = logging.getLogger(__name__)


@dataclass
class KeyProcessor:
    dao: GamePlayerDao
    current_game: CurrentGameProvider
    level_leaver: LevelLeaver

    async def check_key(
        self,
        key: str,
        team: dto.Team,
        player: dto.Player,
        now: datetime,
    ) -> dto.InsertedKey | None:
        if not is_key_valid(key):
            raise exceptions.InvalidKey(
                key=key, team=team, player=player, game=await self.current_game.get_required_game()
            )
        return await self.submit_key(key=key, player=player, team=team, now=now)

    async def submit_key(
        self,
        key: str,
        player: dto.Player,
        team: dto.Team,
        now: datetime,
    ) -> dto.InsertedKey | None:
        game = await self.current_game.get_required_full_game()
        position = await self.dao.get_position(team, game)
        if position.is_finished:
            # a routed key of the last level would bring the team back into the game
            raise exceptions.TeamAlreadyFinished(team=team, game=game, player=player)
        level_time, decision = await self.check_position(key, team, game, position)
        lvl = game.levels[level_time.level_number]
        if not isinstance(decision, action.TypedKeyDecision):
            # a key the level knows is always the level's (SHEP-0020).
            # A level without key conditions (only timers) decides nothing
            # about a typed key, and a game key still counts there.
            decision = await self.check_game_wide(key, team, game, decision)
        if isinstance(decision, action.KeyDecision):
            if isinstance(decision, action.KeyEffectsDecision):
                event = await self.dao.save_event(
                    team=team, game=game, effects=decision.effects, level_time=level_time
                )
            else:
                event = None
            saved_key = await self.dao.save_key(
                key=decision.key_text,
                team=team,
                level_time=level_time,
                game=game,
                player=player,
                type_=decision.key_type,
                is_duplicate=decision.duplicate,
                event=event,
                at=now,
            )
            is_level_up = False
            if isinstance(decision, action.KeyEffectsDecision) and (
                is_level_up := decision.effects.level_up
            ):
                next_level_number = await define_next_level(
                    dao=self.dao,
                    game=game,
                    level=lvl,
                    level_name=decision.effects.next_level,
                )
                await self.level_leaver(
                    team=team,
                    level_time=level_time,
                    game=game,
                    targets=[next_level_number],
                    at=now,
                )

            return dto.InsertedKey.from_key_time(
                saved_key,
                level_time_id=level_time.id,
                is_level_up=is_level_up,
                parsed_key=decision_to_parsed_key(decision),
            )
        elif isinstance(decision, action.NotImplementedActionDecision):
            logger.warning("impossible key decision here cant be not implemented")
            return None
        else:
            logger.warning("impossible key decision here is %s", type(decision))
            return None

    async def check_position(
        self,
        key: str,
        team: dto.Team,
        game: dto.FullGame,
        position: dto.Position,
    ) -> tuple[dto.LevelTime, action.Decision]:
        """The branch whose level knows the key; a key no level knows goes to the first one."""
        decisions = []
        for branch in position.branches:
            decision = await self.check_level(key, team, game, branch)
            if isinstance(decision, action.TypedKeyDecision):
                return branch, decision
            decisions.append((branch, decision))
        return decisions[0]

    async def check_level(
        self, key: str, team: dto.Team, game: dto.FullGame, level_time: dto.LevelTime
    ) -> action.Decision:
        correct_keys = await self.dao.get_correct_typed_keys(
            level_time=level_time, game=game, team=team
        )
        all_typed = await self.dao.get_team_typed_keys(game, team, level_time=level_time)
        return game.levels[level_time.level_number].scenario.check(
            action_=action.TypedKeyAction(key=key),
            state=action.InMemoryKeyStateHolder(
                typed_correct=correct_keys,
                all_typed={k.text for k in all_typed},
            ),
        )

    async def check_game_wide(
        self,
        key: str,
        team: dto.Team,
        game: dto.Game,
        level_decision: action.Decision,
    ) -> action.Decision:
        game_wide = await self.dao.get_game_wide(game)
        if game_wide.is_empty():
            return level_decision
        # game-wide keys count once per game: only a correct one is ever a duplicate
        typed = await self.dao.get_typed_game_bonus_keys(game, team)
        decision = game_wide.check(
            action_=action.TypedKeyAction(key=key),
            state=action.InMemoryKeyStateHolder(typed_correct=typed, all_typed=typed),
        )
        if isinstance(decision, action.TypedKeyDecision):
            return decision
        # wrong for the whole game too: the level's decision stands,
        # so wrong keys and their duplicates are counted per level as before
        return level_decision


async def define_next_level(
    dao: GamePlayerDao,
    game: dto.FullGame,
    level: dto.Level,
    level_name: str | None = None,
) -> int | None:
    if level_name is None:
        assert level.number_in_game is not None
        if len(game.levels) == level.number_in_game + 1:
            return None
        next_level_ = await dao.get_next_level(level, game)
        assert next_level_.number_in_game is not None
        return next_level_.number_in_game
    else:
        next_level = await dao.get_level_by_name(level_name, game)
        if next_level is None:
            raise exceptions.ScenarioNotCorrect(text="Level name not found", name_id=level_name)
        assert next_level.number_in_game is not None
        return next_level.number_in_game


def decision_to_parsed_key(
    decision: action.KeyDecision,
) -> dto.ParsedKey:
    match decision:
        case action.KeyEffectsDecision(key_type=key_type, key=key, effects=effects):
            return dto.ParsedKey(type_=key_type, text=key, effect=effects)
        case action.WrongKeyDecision():
            return dto.ParsedKey(
                type_=decision.key_type,
                text=decision.key_text,
                effect=action.Effects(
                    id=uuid.uuid4(),
                ),
            )
        case action.TypedKeyDecision():
            return dto.ParsedKey(
                type_=decision.key_type,
                text=decision.key_text,
                effect=action.Effects(
                    id=uuid.uuid4(),
                    level_up=decision.is_level_up(),
                ),
            )
        case _:
            raise NotImplementedError(f"unknown decision type {type(decision)}")


@dataclass
class TimerProcessor:
    dao: GamePlayerDao
    current_game: CurrentGameProvider
    level_leaver: LevelLeaver

    async def process(
        self,
        team: dto.Team,
        now: datetime,
        started_level_time_id: int,
    ) -> list[action.Effects]:
        game = await self.current_game.get_required_full_game()
        position = await self.dao.get_position(team, game)
        level_time = position.get_branch(started_level_time_id)
        if level_time is None:
            logger.info("team %s has left lt %s, so no timer", team.id, started_level_time_id)
            return []
        lvl = game.levels[level_time.level_number]
        decision = lvl.scenario.check(
            action_=action.LevelTimerAction(now=now),
            state=action.InMemoryTimerStateHolder(
                started_level_time_id=started_level_time_id,
                current_level_time_id=level_time.id,
                applied_effects=[
                    e.effects
                    for e in await self.dao.get_team_level_events(team=team, level_time=level_time)
                ],
                started_at=level_time.start_at,
            ),
        )
        logger.debug("found decision %s %s", type(decision), decision)
        if isinstance(decision, action.LevelTimerEffectsDecision):
            await self.find_and_process_level_up_if_needed(
                team,
                lvl,
                level_time,
                [decision.effects],
                now=now,
                started_at=level_time.start_at,
            )
            return [decision.effects]
        elif isinstance(decision, action.MultipleEffectsDecision):
            await self.find_and_process_level_up_if_needed(
                team,
                lvl,
                level_time,
                decision.effects,
                now=now,
                started_at=level_time.start_at,
            )
            logger.debug("found multiple effects %s", decision.effects)
            return decision.effects
        elif isinstance(decision, action.NotImplementedActionDecision):
            logger.warning("impossible timer decision here cant be not implemented")
            return []
        else:
            logger.warning("impossible timer decision here is %s", type(decision))
            return []

    async def find_and_process_level_up_if_needed(
        self,
        team: dto.Team,
        lvl: dto.Level,
        level_time: dto.LevelTime,
        effects_list: list[action.Effects],
        now: datetime,
        started_at: datetime,
    ) -> None:
        level_up_effect: Effects | None = None
        game = await self.current_game.get_required_full_game()
        for effects in effects_list:
            if effects.level_up:
                if level_up_effect is not None:
                    raise RuntimeError("unprocessable - have multiple level up")
                level_up_effect = effects
        if level_up_effect:
            next_level_number = await define_next_level(
                dao=self.dao,
                game=game,
                level=lvl,
                level_name=level_up_effect.next_level,
            )
            await self.level_leaver(
                team=team,
                level_time=level_time,
                game=game,
                targets=[next_level_number],
                at=calculate_timer_level_up_time(
                    lvl=lvl,
                    effects=level_up_effect,
                    started_at=started_at,
                    now=now,
                ),
            )


def calculate_timer_level_up_time(
    lvl: dto.Level,
    effects: Effects,
    started_at: datetime,
    now: datetime,
) -> datetime:
    action_time = lvl.scenario.get_timer_action_time(effects.id)
    if action_time is None:
        logger.warning(
            "level %s has no timer condition for effects %s, fallback to wall clock",
            lvl.db_id,
            effects.id,
        )
        return now
    return min(started_at + action_time, now)
