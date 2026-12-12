"""CostTracker unit tests with an in-memory counter store (no Redis needed)."""
import pytest

from app.services import cost_tracker as ct


class FakeRedis:
    def __init__(self):
        self.c = {}

    async def increment_counter(self, key, amount=1):
        self.c[key] = self.c.get(key, 0) + amount

    async def get_counter(self, key):
        return self.c.get(key, 0)


@pytest.fixture()
def tracker(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(ct, "redis_client", fake)
    return ct.CostTracker(), fake


async def test_cost_for_known_model(tracker):
    t, _ = tracker
    r = await t.track_request("gpt-4o", 1000, 1000)
    assert r["cost_usd"] == pytest.approx(0.0025 + 0.01)
    assert r["total_tokens"] == 2000


async def test_unknown_model_falls_back_to_mini_pricing(tracker):
    t, _ = tracker
    r = await t.track_request("mystery-model", 2000, 1000)
    assert r["cost_usd"] == pytest.approx(2 * 0.00015 + 0.0006)


async def test_user_and_session_counters(tracker):
    t, fake = tracker
    await t.track_request("gpt-4o-mini", 100, 50, user_id="u1", session_id="s1")
    assert fake.c["user_tokens:u1"] == 150
    assert fake.c["session_tokens:s1"] == 150
    stats = await t.get_user_stats("u1")
    assert stats["total_tokens"] == 150


async def test_totals_accumulate(tracker):
    t, _ = tracker
    await t.track_request("gpt-4o-mini", 100, 100)
    await t.track_request("gpt-4o-mini", 300, 200)
    totals = await t.get_total_tokens()
    assert totals == {"input_tokens": 400, "output_tokens": 300, "total_tokens": 700}
    daily = await t.get_daily_stats()
    assert daily["total_tokens"] == 700


async def test_alert_logged_over_threshold(tracker, monkeypatch, caplog):
    t, _ = tracker
    monkeypatch.setattr(ct.settings, "cost_alert_threshold_usd", 0.0)
    with caplog.at_level("WARNING"):
        await t.track_request("gpt-4o", 10000, 10000)
    assert any("Cost alert" in m for m in caplog.messages)
