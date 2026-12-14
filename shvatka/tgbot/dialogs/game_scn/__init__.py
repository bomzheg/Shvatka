from aiogram import Router

from .dialogs import game_editor, game_wide_keys_dialog, game_writer


def setup(router: Router):
    router.include_router(game_writer)
    router.include_router(game_editor)
    router.include_router(game_wide_keys_dialog)
