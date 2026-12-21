import pytest

from shvatka.core.models import dto
from shvatka.core.models.enums.chat_type import ChatType
from shvatka.core.utils.exceptions import TeamHasNoChat


def make_team(chat: dto.Chat | None) -> dto.Team:
    return dto.Team(id=1, name="team", captain=None, is_dummy=False, description=None, chat=chat)


def test_team_without_chat_says_so():
    with pytest.raises(TeamHasNoChat):
        make_team(chat=None).get_required_chat_id()


def test_team_with_chat_gives_its_id():
    chat = dto.Chat(tg_id=-100, type=ChatType.supergroup, db_id=2, title="team")
    assert make_team(chat=chat).get_required_chat_id() == -100
