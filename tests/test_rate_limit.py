from mf_faq.rate_limit import RateLimiter


def test_limit_applies_per_client_and_resets():
    now = [0.0]
    limiter = RateLimiter(2, clock=lambda: now[0])

    assert [limiter.allow("a") for _ in range(3)] == [True, True, False]
    assert limiter.allow("b")
    now[0] = 60.0
    assert limiter.allow("a")


def test_idle_clients_are_forgotten():
    now = [0.0]
    limiter = RateLimiter(2, clock=lambda: now[0])
    limiter.allow("a")
    now[0] = 200.0
    limiter.allow("b")

    assert set(limiter._requests) == {"b"}
