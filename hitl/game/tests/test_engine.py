"""The game's rules, without a sandbox: Missions, proof, patching, incidents."""

import pytest

from hitl.engine import LAST, MISSIONS, PATCH_AFTER, Engine, lab


@pytest.fixture
def engine(tmp_path):
    return Engine(tmp_path / "state.json")


def test_every_mission_names_a_todo_in_order():
    assert [m.todo for m in MISSIONS.values()] == [f"TODO {n}" for n in range(1, LAST + 1)]
    assert MISSIONS[6].file == "codec.py"


def test_a_mission_needs_its_deploy_and_proof(engine):
    with pytest.raises(ValueError, match="Deploy TODO 1"):
        engine.complete()
    engine.record_deploy()
    with pytest.raises(ValueError, match="decided"):
        engine.complete()
    engine.flag("decided")
    engine.flag("restarted")
    engine.complete()
    assert engine.state.done == [1]


def test_advance_only_from_a_complete_mission(engine):
    with pytest.raises(ValueError):
        engine.advance()
    engine.record_deploy()
    for f in MISSIONS[1].proof:
        engine.flag(f)
    engine.complete()
    assert engine.advance() == 2
    assert engine.flags() == []


def test_flags_are_per_mission_and_recorded_once(engine):
    assert engine.flag("chat") is True
    assert engine.flag("chat") is False
    assert engine.flags(1) == ["chat"]


def test_patch_is_offered_after_failed_deploys(engine):
    for _ in range(PATCH_AFTER - 1):
        engine.record_deploy_failure()
    assert not engine.can_patch()
    engine.record_deploy_failure()
    assert engine.can_patch()
    engine.record_deploy()
    assert not engine.can_patch()


def test_each_mission_gets_its_own_incident(engine):
    assert engine.incident() is None
    assert engine.new_incident() == "incident-4101"
    assert engine.incident() == "incident-4101"


def test_the_chat_is_sealed_once_mission_6_is_deployed(engine):
    assert not engine.sealed()
    engine.state.mission = 6
    engine.record_deploy()
    assert engine.sealed()


def test_state_survives_a_restart(engine, tmp_path):
    engine.flag("chat")
    engine.record_deploy()
    again = Engine(tmp_path / "state.json")
    assert again.flags() == ["chat"] and again.deployed()


def test_complete_after_the_last_mission(engine):
    engine.state.mission = LAST
    engine.record_deploy()
    engine.flag("codec")
    engine.complete()
    assert engine.finished
    with pytest.raises(ValueError):
        engine.advance()


def test_a_stuck_learner_can_skip_any_mission(engine):
    engine.skip()  # nothing deployed, no proof: skipping still moves on
    assert 1 in engine.state.done and 1 in engine.state.deployed and engine.state.skipped == [1]
    assert engine.advance() == 2
    assert engine.view()["skipped"] == [1]


def test_goto_loads_a_mission_and_counts_earlier_ones_done(engine):
    engine.goto(2)
    assert engine.state.mission == 2
    assert engine.state.done == [1] and engine.state.deployed == [1]
    assert not engine.deployed()
    with pytest.raises(ValueError):
        engine.goto(7)


# --- the full Lab: five Missions on the plain agent, then Human in the Loop ---------------


@pytest.fixture
def full(tmp_path):
    return Engine(tmp_path / "state.json", lab(True))


def test_the_full_lab_puts_the_plain_agent_first(full):
    assert [m.key for m in full.missions.values()] == [
        "build", "break", "retry", "resume", "durable",
        "approve", "timeout", "two-keys", "target-down", "long", "seal"]
    assert full.last == 11 and full.number("seal") == 11
    assert [m.kind for m in full.missions.values()][:5] == ["plain"] * 4 + ["durable"]


def test_a_mission_with_nothing_to_write_needs_no_deploy(full):
    full.state.mission = 2
    assert full.deployed()
    with pytest.raises(ValueError, match="stopped"):
        full.complete()
    for f in ("stopped", "forgot", "crashed"):
        full.flag(f)
    full.complete()
    assert full.advance() == 3 and not full.deployed()


def test_sealing_follows_the_mission_not_its_number(full):
    full.state.mission = 6
    full.record_deploy()
    assert not full.sealed()
    full.state.mission = 11
    full.record_deploy()
    assert full.sealed()


def test_goto_in_the_full_lab_reaches_any_mission(full):
    full.goto(7)
    assert full.state.mission == 7 and full.mission.key == "timeout"
    assert full.state.done == [1, 2, 3, 4, 5, 6]
    full.goto(2)
    assert full.state.mission == 2 and 2 in full.state.done
