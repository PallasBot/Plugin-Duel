from types import SimpleNamespace

import nonebot

nonebot.init()


def test_idle_and_active_duel_filters(monkeypatch):
    from pallas_plugin_duel import duel_penalty, duel_qte, duel_qte_msg

    event = SimpleNamespace(group_id=7, user_id=11)
    accepts = duel_qte_msg.__pallas_event_prefilter__
    assert not accepts(event)
    monkeypatch.setitem(duel_qte._sessions, ("7", "11"), object())
    assert accepts(event)
    event.user_id = 12
    assert not accepts(event)
    monkeypatch.setitem(duel_qte._race_sessions, "7", object())
    assert accepts(event)
    monkeypatch.setitem(duel_penalty._restore_tasks, (7, 11), object())
    penalty = duel_penalty.duel_penalty_msg.__pallas_event_prefilter__
    assert not penalty(event)
    event.user_id = 11
    assert penalty(event)
