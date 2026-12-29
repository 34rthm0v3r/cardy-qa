"""Public signatures and behavior of the engine entry points."""

from __future__ import annotations

import inspect
import random
from collections.abc import Callable
from typing import Any

import pytest

from cardy.contracts.config import GameConfig
from cardy.engine import rules, setup


@pytest.mark.parametrize(
    "func,expected_params",
    [
        (setup.create_game, ["config"]),
        (setup.start_game, ["state", "players", "rng"]),
        (rules.play_card, ["state", "player_id", "card_id"]),
        (rules.next_turn, ["state"]),
        (rules.check_end, ["state"]),
        (rules.remove_player, ["state", "player_id"]),
    ],
)
def test_engine_function_parameters(
    func: Callable[..., Any], expected_params: list[str]
) -> None:
    assert list(inspect.signature(func).parameters) == expected_params


def test_start_game_rng_is_optional() -> None:
    rng_param = inspect.signature(setup.start_game).parameters["rng"]
    assert rng_param.default is None


@pytest.mark.parametrize("count", [2, 3, 4])
@pytest.mark.parametrize("seed", [0, 42])
def test_deal_and_first_move_conserve_every_card(count: int, seed: int) -> None:
    config = GameConfig(deck_size=17, initial_hand_size=3, min_players=2, max_players=4)
    initial = setup.create_game(config)
    players = [(str(i), f"Player {i}") for i in range(count)]
    dealt = setup.start_game(initial, players, random.Random(seed))
    card = dealt.players[0].hand.cards[0]
    played = rules.play_card(dealt, players[0][0], card.card_id)

    assert dealt.table.cards == ()
    assert played.table.cards == (card,)
    assert played.active_player_id == players[1][0]
    hands = [c for player in played.players for c in player.hand.cards]
    all_cards = hands + list(played.deck.cards) + list(played.table.cards)
    assert len(all_cards) == config.deck_size
    assert set(all_cards) == set(initial.deck.cards)
