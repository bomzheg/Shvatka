import logging
from typing import Annotated

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, HTTPException
from fastapi.params import Body, Path, Query

from shvatka.api.app.config.models.main import ApiConfig
from shvatka.api.app.dependencies.auth import AuthProperties
from shvatka.api.players import requests, responses
from shvatka.api.shared import responses as shared
from shvatka.core.interfaces.identity import IdentityProvider
from shvatka.core.players.interactors import (
    GetPlayerInteractor,
    GetPlayerStatInteractor,
    SearchPlayersInteractor,
)
from shvatka.core.players.player import get_player_by_id, set_password, set_player_username
from shvatka.infrastructure.db.dao.holder import HolderDao

logger = logging.getLogger(__name__)


@inject
async def read_users_me(
    identity: FromDishka[IdentityProvider],
    dao: FromDishka[HolderDao],
    config: FromDishka[ApiConfig],
) -> responses.PlayerWithIdentities:
    player_ = await identity.get_player()
    if player_ is None:
        raise HTTPException(status_code=401, detail="User not found")
    identities = await dao.player.get_identities_by_id(player_.id)
    email = await dao.email.get_by_player_id(identities.id)
    pending_email = await dao.email_confirm.get_pending_email(identities.id)
    return responses.PlayerWithIdentities.from_core(
        identities, email, config.superusers, pending_email
    )


@inject
async def search_users(
    interactor: FromDishka[SearchPlayersInteractor],
    username: Annotated[str | None, Query()] = None,
    name: Annotated[str | None, Query()] = None,
    active: Annotated[bool, Query()] = True,
    archive: Annotated[bool, Query()] = False,
) -> shared.Items[shared.Player]:
    players = await interactor(
        username=username,
        name=name,
        active=active,
        archive=archive,
    )
    return shared.Items([shared.Player.from_core(player) for player in players])


@inject
async def read_user(
    dao: FromDishka[HolderDao],
    id_: int = Path(alias="id"),  # type: ignore[assignment]
) -> shared.Player:
    return shared.Player.from_core(await get_player_by_id(id_, dao.player))


@inject
async def read_user_details(
    interactor: FromDishka[GetPlayerInteractor],
    id_: Annotated[int, Path(alias="id")],
) -> responses.FullPlayer:
    info = await interactor(id_)
    return responses.FullPlayer.from_core(info.player, info.team_player)


@inject
async def read_user_stat(
    interactor: FromDishka[GetPlayerStatInteractor],
    id_: Annotated[int, Path(alias="id")],
) -> responses.PlayerStat:
    stat = await interactor(id_)
    return responses.PlayerStat.from_core(stat)


@inject
async def set_password_route(
    auth: FromDishka[AuthProperties],
    identity: FromDishka[IdentityProvider],
    dao: FromDishka[HolderDao],
    password: str = Body(),  # type: ignore[assignment]
) -> None:
    hashed_password = await auth.get_password_hash(password)
    await set_password(identity, hashed_password, dao.player)
    raise HTTPException(status_code=200)


@inject
async def set_username_route(
    identity: FromDishka[IdentityProvider],
    dao: FromDishka[HolderDao],
    body: Annotated[requests.ChangeUsername, Body()],
) -> None:
    player = await identity.get_required_player()
    await set_player_username(player, body.username, dao.player)
    await dao.commit()
    raise HTTPException(status_code=200)


# users in API is players in core and db
def setup() -> APIRouter:
    router = APIRouter(prefix="/users", tags=["users"])
    router.add_api_route("", search_users, methods=["GET"])
    router.add_api_route("/me", read_users_me, methods=["GET"])
    router.add_api_route("/me/password", set_password_route, methods=["PUT"])
    router.add_api_route("/me/username", set_username_route, methods=["PUT"])
    router.add_api_route("/{id}/details", read_user_details, methods=["GET"])
    router.add_api_route("/{id}/stat", read_user_stat, methods=["GET"])
    router.add_api_route("/{id}", read_user, methods=["GET"])
    return router
