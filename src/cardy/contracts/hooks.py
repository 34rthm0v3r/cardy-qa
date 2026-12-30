"""Contracts for the five rule callbacks.

State-changing callbacks return the same state type as their input. Cardy's
built-in engine uses its immutable GameState. A read-only network snapshot
alone need not support the updates performed by that engine.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, TypeVar, runtime_checkable

from cardy.contracts.engine import GameAction, GameStateProtocol

StateT = TypeVar("StateT", bound=GameStateProtocol)

ValidateActionHook = Callable[[StateT, GameAction], None]
"""Raise ``InvalidActionError`` or ``InvalidCardError`` for an illegal move.

Never returns a state. Runs after the generic checks (phase, player, turn,
action type, card ids in hand).
"""

ApplyActionHook = Callable[[StateT, GameAction], StateT]
"""Move the cards, update ``custom_state`` and clear the table if needed.

Does not change the turn and does not check for the end of the game.
"""

NextTurnHook = Callable[[StateT, GameAction], StateT]
"""Set ``active_player_id`` after an action that did not end the game."""

CheckEndHook = Callable[[StateT], StateT]
"""Finish the game if an end condition holds, otherwise return it unchanged."""

PlayerRemovedHook = Callable[[StateT, StateT, str], StateT]
"""Fix sub-round state after a player left: ``(before, after, player_id)``.

``after`` is the state after the generic removal. Runs before ``check_end``.
"""


@runtime_checkable
class RulesHooks(Protocol[StateT]):
    """The five hook points, as one object."""

    def validate_action(self, state: StateT, action: GameAction) -> None: ...

    def apply_action(self, state: StateT, action: GameAction) -> StateT: ...

    def next_turn(self, state: StateT, action: GameAction) -> StateT: ...

    def check_end(self, state: StateT) -> StateT: ...

    def on_player_removed(
        self, before: StateT, after: StateT, player_id: str
    ) -> StateT: ...


__all__ = [
    "ApplyActionHook",
    "CheckEndHook",
    "NextTurnHook",
    "PlayerRemovedHook",
    "RulesHooks",
    "ValidateActionHook",
]
