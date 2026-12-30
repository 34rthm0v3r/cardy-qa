"""Information explicitly selected by a trusted game's turn_view callback."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from cardy.contracts.errors import InvalidConfigError


def _strings(items: tuple[str, ...]) -> bool:
    return isinstance(items, tuple) and all(
        isinstance(s, str) and s.strip() for s in items
    )


@dataclass(frozen=True, slots=True)
class TurnView:
    """Action names go to the active player. Public text and seat tags go to all."""

    available_actions: tuple[str, ...]
    public_state: Mapping[str, str] = field(default_factory=dict, hash=False)
    player_tags: Mapping[str, tuple[str, ...]] = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        if not _strings(self.available_actions) or len(
            set(self.available_actions)
        ) != len(self.available_actions):
            raise InvalidConfigError("Expected unique action names in a tuple.")
        if not isinstance(self.public_state, Mapping) or any(
            not _strings((k, v)) for k, v in self.public_state.items()
        ):
            raise InvalidConfigError("Expected public text fields.")
        if not isinstance(self.player_tags, Mapping) or any(
            not _strings((pid,)) or not _strings(tags)
            for pid, tags in self.player_tags.items()
        ):
            raise InvalidConfigError("Expected player ids mapped to tuples of tags.")
        object.__setattr__(
            self, "public_state", MappingProxyType(dict(self.public_state))
        )
        object.__setattr__(
            self, "player_tags", MappingProxyType(dict(self.player_tags))
        )
