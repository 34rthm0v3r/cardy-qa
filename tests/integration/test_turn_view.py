"""An opt-in rule module exercised with the real engine and two TCP clients."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from cardy.contracts.config import GameConfig
from cardy.contracts.engine import GameAction
from cardy.contracts.errors import InvalidActionError, InvalidConfigError
from cardy.contracts.view import TurnView
from cardy.engine.adapter import make_engine
from cardy.engine.model import with_custom_state
from cardy.networking import CardyClient, CardyServer, GameSessionRouter, LobbyManager
from cardy.networking.serializer import serialize_state_for_player
from cardy.protocol.messages import MessageType
from cardy.ui.table_screen import format_card_label, format_table_screen
from tests.tcp_helpers import wait_for_lobby

CONFIGS = Path(__file__).resolve().parents[2] / "configs"
PLAYERS = [("a", "Ada"), ("b", "Ben")]


def view(state):
    if "marked" not in state.custom_state:
        return TurnView(("mark",))
    return TurnView(
        ("play",), {"Stage": "Ready"}, {state.custom_state["marked"]: ("READY",)}
    )


def validate(state, action):
    if action.action_type == "mark" and dict(action.payload) == {"choice": "left"}:
        return
    if action.action_type == "play" and "marked" in state.custom_state:
        return
    raise InvalidActionError("Invalid selection.")


def apply(state, action):
    if action.action_type == "mark":
        return with_custom_state(
            state, {"marked": action.player_id, "private": "hidden-token"}
        )
    from cardy.engine.rules import move_cards_to_table

    return move_cards_to_table(state, action.player_id, action.payload["card_ids"])


def configured():
    base = GameConfig.from_json_file(CONFIGS / "sample.json")
    return replace(
        base,
        turn_view=f"{__name__}:view",
        hooks={
            "validate_action": f"{__name__}:validate",
            "apply_action": f"{__name__}:apply",
        },
    )


def receive(client, kind):
    msg = client.receive(timeout=3)
    assert msg and msg.type is kind, msg
    return msg.payload


def test_extra_verb_is_scoped_to_the_turn_and_validated_on_server():
    cfg = configured()
    engine = make_engine(cfg)
    server = CardyServer(socket_timeout=0.05)
    GameSessionRouter(server, engine, LobbyManager(cfg))
    with server, CardyClient() as ada, CardyClient() as ben:
        ada.connect(server.host, server.port, "Ada")
        ben.connect(server.host, server.port, "Ben")
        for client in (ada, ben):
            wait_for_lobby(client, 2)
        ada.send_start_game()
        first = receive(ada, MessageType.STATE_UPDATE)
        other = receive(ben, MessageType.STATE_UPDATE)
        assert first["available_actions"] == ["mark"]
        assert "available_actions" not in other
        before = engine.get_state()
        ben.send_action("mark", {"choice": "left"})
        assert receive(ben, MessageType.ERROR)["code"] == "OUT_OF_TURN"
        ada.send_action("unknown")
        assert receive(ada, MessageType.ERROR)["code"] == "INVALID_ACTION"
        ada.send_action("mark", {"choice": "invalid"})
        assert receive(ada, MessageType.ERROR)["code"] == "INVALID_ACTION"
        assert engine.get_state() is before

        ada.send_action("mark", {"choice": "left", "player_id": ben.player_id})
        previous = receive(ada, MessageType.STATE_UPDATE)
        active = receive(ben, MessageType.STATE_UPDATE)
        assert "available_actions" not in previous
        assert active["available_actions"] == ["play"]
        assert active["last_action"]["player_id"] == ada.player_id
        assert active["last_action"]["action_type"] == "mark"
        assert active["public_state"] == {"Stage": "Ready"}
        assert active["players"][0]["tags"] == ["READY"]
        assert "[READY]" in format_table_screen(active)
        assert "Stage: Ready" in format_table_screen(active)
        for msg in (previous, active):
            assert "hidden-token" not in json.dumps(msg)
            assert "choice" not in json.dumps(msg)
        assert all(c["card_id"] not in json.dumps(active) for c in first["you"]["hand"])
        assert engine.get_state().turn_number == 0
        ben.send_action("mark", {"choice": "left"})
        assert receive(ben, MessageType.ERROR)["code"] == "INVALID_ACTION"
        ben.send_play([active["you"]["hand"][0]["card_id"]])
        assert (
            receive(ben, MessageType.STATE_UPDATE)["active_player_id"] == ada.player_id
        )
        assert engine.get_state().turn_number == 1


def test_blank_and_president_pass_options_track_the_actual_table():
    for name in ("sample", "president"):
        cfg = GameConfig.from_json_file(CONFIGS / f"{name}.json")
        engine = make_engine(replace(cfg, shuffle_seed=11))
        state = engine.start_game(PLAYERS)
        assert serialize_state_for_player(state, "a")["available_actions"] == ["play"]
        card = next(
            c for c in state.players[0].hand.cards if c.attributes.get("rank") != "2"
        )
        state = engine.handle_action(
            GameAction("a", "play", {"card_ids": [card.card_id]})
        ).state
        actions = serialize_state_for_player(state, "b")["available_actions"]
        if name == "sample":
            assert actions == ["play"]
        else:
            assert actions == ["play", "pass"]
            state = engine.handle_action(GameAction("b", "pass", {})).state
            assert serialize_state_for_player(state, "a")["available_actions"] == [
                "play"
            ]


def test_deck_labels_and_fallbacks():
    assert format_card_label({"card_id": "x", "symbol": "d"}) == "x"
    assert (
        format_card_label({"card_id": "x", "shape": "circle", "label": "Moon"})
        == "Moon"
    )
    assert format_card_label({"card_id": "x", "shape": "circle", "size": "S"}) == "x"


def test_malformed_projection_config_or_output_is_rejected():
    with pytest.raises(InvalidConfigError):
        replace(configured(), turn_view="bad")
    with pytest.raises(InvalidConfigError):
        make_engine(replace(configured(), turn_view=f"{__name__}:absent"))
    with pytest.raises(InvalidConfigError):
        TurnView(("play", "play"))
    with pytest.raises(InvalidConfigError):
        TurnView(("play",), {"Nested": {"oops": "secret"}})
    with pytest.raises(InvalidConfigError):
        TurnView(("play",), player_tags={"id": "tag"})


def test_extension_without_rule_handlers_does_not_commit_a_new_state():
    engine = make_engine(replace(configured(), hooks=None))
    lobby = engine.get_state()
    with pytest.raises(InvalidConfigError):
        engine.start_game(PLAYERS)
    assert engine.get_state() is lobby


def test_turn_options_block_hidden_play_even_if_a_rule_would_allow_it():
    cfg = configured()
    hooks = dict(
        cfg.hooks, validate_action="cardy.engine.default_hooks:validate_action"
    )
    engine = make_engine(replace(cfg, hooks=hooks))
    state = engine.start_game(PLAYERS)
    cid = state.players[0].hand.cards[0].card_id
    with pytest.raises(InvalidActionError, match="not available"):
        engine.handle_action(GameAction("a", "play", {"card_ids": [cid]}))
    assert engine.get_state() is state


def test_old_configs_work_without_a_projection_and_reject_new_verbs():
    legacy = replace(configured(), hooks=None, turn_view=None)
    assert "turn_view" not in legacy.to_dict()
    engine = make_engine(GameConfig.from_dict(legacy.to_dict()))
    state = engine.start_game(PLAYERS)
    assert "available_actions" not in serialize_state_for_player(state, "a")
    with pytest.raises(InvalidActionError):
        engine.handle_action(GameAction("a", "mark", {"choice": "left"}))
    assert engine.get_state() is state


@pytest.mark.parametrize(
    "held, expected",
    [("3", ["pass"]), ("A", ["play", "pass"]), ("2", ["play", "pass"])],
)
def test_only_active_player_sees_legal_moves_against_an_ace(held, expected):
    from cardy.engine.hooks import load_hooks
    from cardy.engine.model import Card, Hand, Table
    from cardy.engine.rules import handle_action
    from cardy.networking.serializer import serialize_state_per_player

    config = GameConfig.from_json_file(CONFIGS / "president.json")
    initial = make_engine(config).start_game(PLAYERS)
    actor, other = initial.players
    card = Card("held", {"rank": held, "suit": "hearts"})
    top = Card("high", {"rank": "A", "suit": "clubs"})
    state = replace(
        initial,
        players=(replace(actor, hand=Hand((card,))), other),
        table=Table((top,)),
        custom_state={"last_play_player_id": "b"},
    )
    views = serialize_state_per_player(state)
    assert views["a"]["available_actions"] == expected
    assert "available_actions" not in views["b"]
    assert "held" not in json.dumps(views["b"])
    assert state.active_player_id == "a"
    after = handle_action(state, GameAction("a", "pass", {}), load_hooks(config))
    assert after.active_player_id == "b"
    assert after.table.top_card is None


def test_public_view_is_computed_once_per_broadcast_and_copied(monkeypatch):
    from cardy.engine import hooks
    from cardy.networking.serializer import serialize_state_per_player

    state = make_engine(configured()).start_game(PLAYERS)
    calls = []

    def project(snapshot):
        calls.append(snapshot)
        return TurnView(("mark",), {"Round": "1"}, {"b": ("READY",)})

    monkeypatch.setattr(hooks, "load_turn_view", lambda spec: project)
    views = serialize_state_per_player(state)
    assert calls == [state]
    views["a"]["public_state"]["Round"] = "2"
    views["a"]["players"][1]["tags"].clear()
    assert views["b"]["public_state"] == {"Round": "1"}
    assert views["b"]["players"][1]["tags"] == ["READY"]


def test_turn_view_must_accept_a_single_state():
    with pytest.raises(InvalidConfigError, match="turn_view"):
        make_engine(replace(configured(), turn_view=f"{__name__}:validate"))
