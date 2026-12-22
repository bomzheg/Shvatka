import typing
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from shvatka.core.utils.doc_pages import DocPage

if typing.TYPE_CHECKING:
    from shvatka.core.models import dto


class SHError(Exception):
    notify_user = "Ошибка"
    doc_page: DocPage | None = None
    """The documentation page that explains the rule this error is about.

    Set it on the class when every instance means the same thing, or pass it to
    the constructor for a one-off. The edges turn it into a link — the core
    never knows where the docs are published.
    """

    def __init__(
        self,
        text: str = "",
        user_id: int | None = None,
        player_id: int | None = None,
        chat_id: int | None = None,
        team_id: int | None = None,
        game_id: int | None = None,
        user: "dto.User | None" = None,
        player: "dto.Player | None" = None,
        chat: "dto.Chat | None" = None,
        team: "dto.Team | None" = None,
        game: "dto.Game | None" = None,
        alarm: bool | None = False,
        notify_user: str | None = None,
        doc_page: DocPage | None = None,
        confidential: str | None = None,
        *args: Any,
        **kwargs,
    ) -> None:
        super().__init__(args, kwargs)
        self.text = text
        self.user_id = user_id
        self.player_id = player_id
        self.chat_id = chat_id
        self.team_id = team_id
        self.game_id = game_id
        self.user = user
        if self.user_id is None and self.user is not None:
            self.user_id = self.user.db_id
        self.player = player
        if self.player_id is None and self.player is not None:
            self.player_id = self.player.id
        self.chat = chat
        if self.chat_id is None and self.chat is not None:
            self.chat_id = self.chat.db_id
        self.team = team
        if self.team_id is None and self.team is not None:
            self.team_id = self.team.id
        self.game = game
        if self.game_id is None and self.game is not None:
            self.game_id = self.game.id
        self.alarm = alarm
        self.notify_user = notify_user or self.notify_user
        self.doc_page = doc_page or self.doc_page
        self.confidential = confidential

    def get_properties(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "player_id": self.player_id,
            "chat_id": self.chat_id,
            "team_id": self.team_id,
            "game_id": self.game_id,
            "alarm": self.alarm,
        }

    def __repr__(self) -> str:
        result_msg = f"Error: {self.text}"
        if self.user_id:
            result_msg += f", by user {self.user_id}"
        if self.chat_id:
            result_msg += f", in chat {self.chat_id}"
        if self.team_id:
            result_msg += f", team {self.team_id}"
        if self.notify_user:
            result_msg += f". Information for user: {self.notify_user}"
        return result_msg

    def __str__(self) -> str:
        return (
            f"Error.\ntype: {self.__class__.__name__}\n"
            f"text: {self.text}\n"
            f"player: {self.player_id} user: {self.user_id} team: {self.team_id}\n"
            f"notify info: {self.notify_user}"
        )


class ScenarioNotCorrect(SHError):
    notify_user = "JSON-файл некорректен"
    doc_page = DocPage.LEVEL_CREATE

    def __init__(
        self, *args: Any, level_id: int | None = None, name_id: str | None = None, **kwargs
    ) -> None:
        super().__init__(*args, **kwargs)
        self.level_id = level_id
        self.name_id = name_id

    def __str__(self) -> str:
        result = super().__str__()
        if self.level_id:
            result += f"\nProblem level_id: {self.level_id}"
        return result


class ScenarioErrors(ScenarioNotCorrect):
    """A scenario that can't be loaded, with every broken rule found in it.

    Always this type, whether the rules broken are none (the document is
    malformed: what is wrong is only logged), one or many, so callers handle
    one exception and the author sees every error at once.
    """

    notify_user = "Сценарий не может быть загружен"

    def __init__(self, errors: Sequence[SHError] = (), *args: Any, **kwargs) -> None:
        super().__init__(
            *args,
            text="; ".join(e.text for e in errors) or "scenario can't be loaded",
            notify_user="\n".join(e.notify_user for e in errors if e.notify_user) or None,
            **kwargs,
        )
        self.errors = list(errors)

    def get_properties(self) -> dict[str, Any]:
        return {
            **super().get_properties(),
            "errors": [
                {"type": type(e).__name__, "text": e.text, "description": e.notify_user}
                for e in self.errors
            ],
        }


class ChatNotFound(SHError):
    notify_user = "Такой чат не найден"
    doc_page = DocPage.CREATE_CHAT


class FileNotFound(SHError, AttributeError):
    notify_user = "Файл не найден"


class FileIsUsed(SHError):
    notify_user = "Файл используется"


class UnsupportedFileFormat(SHError):
    notify_user = "Формат файла не поддерживается"


class FileRejectedByTelegram(SHError):
    notify_user = "Telegram отклонил файл"

    def __init__(
        self,
        *args: Any,
        guid: str | None = None,
        filename: str | None = None,
        reason: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.guid = guid
        self.filename = filename
        self.reason = reason
        if not kwargs.get("notify_user") and filename:
            # naming the file is the whole point: an author uploading a package
            # has to know which one of them to fix
            self.notify_user = f"«{filename}»: {reason}" if reason else f"«{filename}»"


class FilesCantBeSentToTg(SHError):
    notify_user = "Не все файлы удалось отправить в Telegram"

    def __init__(self, errors: list[FileRejectedByTelegram], *args: Any, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.errors = errors
        if not kwargs.get("notify_user"):
            # every edge shows notify_user, and "some files failed" is no use
            # without naming them — so the list is part of the message itself
            self.notify_user = "; ".join(str(e.notify_user) for e in errors)


class ActionCantBeNow(SHError):
    notify_user = "Действие не может быть выполнено сейчас"


class SHDataBreach(SHError):
    notify_user = "Действие приведёт к нарушению целостности данных"


class SaltError(SHError):
    def __init__(self, token: str | None = None, *args: Any, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.token = token


class SaltNotExist(SaltError):
    notify_user = "Этот запрос устарел, попробуйте ещё раз"


class GameError(SHError):
    notify_user = "Ошибка связанная с игрой"


class GameConditionsError(GameError):
    notify_user = "Ошибка в бонусных ключах игры"


class GameHasAnotherAuthor(GameError):
    notify_user = "У этой игры другой автор"


class GameWouldBeRewritten(GameError):
    notify_user = "Игра с таким названием уже есть"

    def __init__(self, *args: Any, game_name: str | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.game_name = game_name
        if not kwargs.get("notify_user") and game_name:
            self.notify_user = f"Игра «{game_name}» уже есть, импорт перезапишет её"


class GameDraftConflict(GameError):
    notify_user = "Черновик изменён в другом месте"

    def __init__(
        self,
        *args: Any,
        draft_version: int | None = None,
        draft_updated_at: datetime | None = None,
        **kwargs,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.draft_version = draft_version
        self.draft_updated_at = draft_updated_at

    def get_properties(self) -> dict[str, Any]:
        return {
            **super().get_properties(),
            "draft_version": self.draft_version,
            "draft_updated_at": (
                self.draft_updated_at.isoformat() if self.draft_updated_at else None
            ),
        }


class GameDraftNotCorrect(GameError):
    notify_user = "Черновик не похож на сценарий игры"


class GameDraftTooLarge(GameError):
    notify_user = "Черновик слишком большой"


class GameStatusError(GameError):
    def __init__(self, game_status: str | None = None, *args: Any, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.game_status = game_status

    notify_user = "Статус игры не соответствует запрошенному действию"


class AnotherGameIsActive(GameStatusError):
    notify_user = (
        "Другая игра уже помечена активной, т.е. "
        "собирает вейверы, начата, или награждение не проведено"
    )


class HaveNotActiveGame(GameStatusError):
    notify_user = (
        "Нет игры, которая была бы помечена активной, т.е. "
        "собирала вейверы, начата, или не закончена"
    )


class AnotherGameWasStarted(AnotherGameIsActive):
    notify_user = "Другая игра уже начата"


class GameNotCompleted(GameStatusError):
    notify_user = "Данная игра не завершена. Невозможно отобразить её данные"
    doc_page = DocPage.SPY


class CantDeleteActiveGame(GameStatusError):
    notify_user = "Нельзя удалить игру которая сейчас активна"


class CantEditGame(GameStatusError):
    notify_user = "Нельзя удалить игру которая сейчас активна или завершена"


class CantDeleteCompletedGame(GameStatusError):
    notify_user = "Нельзя удалить завершённую игру"


class GameNotFinished(GameStatusError):
    notify_user = "Игра не завершена. Данное действие можно выполнить только с завершённой игрой"


class TeamCurrentLevelNotFound(GameError):
    notify_user = "Текущий уровень команды не найден. Не заявлена?"
    doc_page = DocPage.WAIVERS


class TeamAlreadyFinished(GameError):
    notify_user = "Команда уже финишировала, ключи больше не принимаются"


class GameNotFound(GameError, AttributeError):
    notify_user = "Игра не найдена"


class LevelError(SHError):
    notify_user = "Ошибка связанная с уровнем"
    doc_page = DocPage.LEVEL_CREATE

    def __init__(self, level_id: int | None = None, *args: Any, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.level_id = level_id


class LevelNameTaken(LevelError):
    notify_user = "Уровень с таким id уже есть"


class LevelNotLinked(LevelError):
    notify_user = "Уровень не привязан к игре"
    doc_page = DocPage.GAME_LEVELS


class PermissionsError(SHError):
    notify_user = "Ошибка связанная с полномочиями"

    def __init__(self, permission_name: str | None = None, *args: Any, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.permission_name = permission_name


class IsNotOrganizer(SHError):
    notify_user = "Игрок не является организатором"
    doc_page = DocPage.GAME_ORGS


class PlayerAlreadyOrganizer(SHError):
    notify_user = "Игрок уже является организатором этой игры"
    doc_page = DocPage.GAME_ORGS


class PromoteError(PermissionsError):
    notify_user = "Ошибка распространения права быть автором"
    permission_name = "can_be_author"
    doc_page = DocPage.PROMOTION


class CantBeAuthor(PermissionsError):
    notify_user = "Пользователь не имеет права быть автором"
    permission_name = "can_be_author"
    doc_page = DocPage.PROMOTION


class TestingNotAllowed(PermissionsError, LevelError):
    notify_user = "Тестирование этого уровня не доступно для этого пользователя"
    permission_name = "level_test"


class NotAuthorizedForEdit(PermissionsError):
    notify_user = "Редактирование недоступно для этого пользователя"
    permission_name = "level_edit"


class NotAuthorizedForAdmin(PermissionsError):
    notify_user = "Админ-панель доступна только суперпользователям"
    permission_name = "admin"


class TeamError(SHError):
    notify_user = "Проблема связанные с командой"
    doc_page = DocPage.CREATE_TEAM


class TeamNotFound(TeamError):
    notify_user = "Команда не найдена"


class TeamHasNoChat(TeamError):
    notify_user = (
        "У команды нет чата в Telegram. Капитан может привязать его в управлении командой"
    )


class PlayerNotFoundError(SHError):
    notify_user = "Игрок не найден"


class IdentityWithoutPlayer(PlayerNotFoundError):
    pass


class PlayerUsernameOccupied(SHError):
    notify_user = "username уже занят"


class PlayerTgAlreadyLinked(SHError):
    notify_user = "Этот телеграм-аккаунт уже привязан к другому игроку"
    doc_page = DocPage.AUTH


class MergeError(SHError):
    notify_user = "Невозможно выполнить объединение"


class PlayerInvalidUsername(SHError):
    notify_user = "некорректный username"


class EmailError(SHError):
    notify_user = "Проблема, связанная с электронной почтой"
    doc_page = DocPage.AUTH


class EmailAlreadyExist(EmailError):
    notify_user = "Эта электронная почта уже используется"


class EmailNotFound(EmailError):
    notify_user = "Электронная почта не найдена"


class EmailInvalid(EmailError):
    notify_user = "Некорректный адрес электронной почты"


class EmailNotVerified(EmailError):
    notify_user = "Электронная почта не подтверждена"


class EmailConfirmationCodeInvalid(EmailError):
    notify_user = "Неверный или устаревший код подтверждения"


class RateLimitExceeded(SHError):
    notify_user = "Слишком много запросов, попробуйте позже"


class PlayerTeamError(SHError):
    notify_user = "Проблема связанные с членством игрока в команде"
    doc_page = DocPage.JOIN_TEAM


class PlayerAlreadyInTeam(PlayerTeamError):
    notify_user = "Игрок уже состоит в команде"


class PlayerRestoredInTeam(PlayerTeamError):
    notify_user = "Игрок восстановлен в команде"


class PlayerNotInTeam(PlayerTeamError):
    notify_user = "Игрок не в команде"
    doc_page = DocPage.JOIN_TEAM


class RequestError(SHError):
    notify_user = "Проблема, связанная с запросом"


class RequestNotFound(RequestError):
    notify_user = "Запрос не найден"


class RequestNotPending(RequestError):
    notify_user = "Этот запрос уже обработан"


class RequestPermissionError(RequestError):
    notify_user = "Недостаточно прав для этого запроса"


class AnotherTeamInChat(PlayerTeamError):
    notify_user = "В чате уже есть другая команда"
    doc_page = DocPage.CREATE_TEAM


class UserNotFoundError(SHError):
    notify_user = "Не удалось найти пользователя"


class IdentityWithoutUser(UserNotFoundError):
    pass


class UsernameResolverError(UserNotFoundError):
    notify_user = "Не удалось найти пользователя по username"

    def __init__(self, username: str | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self.username = username


class NoUsernameFound(UsernameResolverError):
    notify_user = "К сожалению по этому username ничего не найдено"


class MultipleUsernameFound(UsernameResolverError):
    notify_user = "К сожалению по этому username найдено несколько пользователей"


class WaiverError(GameError):
    notify_user = "Ошибка вейверов"
    doc_page = DocPage.WAIVERS


class WaiverForbidden(WaiverError):
    notify_user = "данному игроку запрещено подавать вейверы на эту игру"


class InvalidKey(SHError):
    notify_user = (
        "Это не ключ. Например начинается не с SH/СХ, используется что-то кроме букв и цифр"
    )
    doc_page = DocPage.PLAY_KEYS

    def __init__(self, key: str | None = None, *args: Any, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.key = key


class SeasonError(SHError):
    notify_user = "Ошибка расписания сезона"


class SeasonNotFound(SeasonError):
    notify_user = "Расписание на этот год ещё не опубликовано"


class SeasonAlreadyExists(SeasonError):
    notify_user = "Расписание на этот год уже опубликовано"


class SlotNotFound(SeasonError):
    notify_user = "Такой даты в расписании нет"


class SlotIsBusy(SeasonError):
    """Somebody else's edit of this date has not finished yet.

    Queueing behind it would mean deciding against the row as it was *before*
    their edit and then writing over it, so the answer is to say so and let
    the caller look again.
    """

    notify_user = "Эту дату прямо сейчас редактирует кто-то ещё, попробуйте ещё раз"


class SlotAuthorInvalid(SeasonError, PermissionsError):
    notify_user = "Записать команду на дату может только капитан"
    permission_name = "slot_author"


class SlotAlreadyLinked(SeasonError):
    notify_user = "К этой дате уже привязана игра"


class GameAlreadyInSchedule(SeasonError):
    notify_user = "Эта игра уже стоит в расписании на другую дату"
