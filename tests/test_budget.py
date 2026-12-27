from mf_faq.budget import DAY, MINUTE, GroqBudget


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_tokens_per_minute():
    clock = Clock()
    budget = GroqBudget(8000, 100, clock)

    assert not isinstance(budget.reserve(5000), str)
    assert budget.reserve(3001) == "tokens_per_minute"
    assert not isinstance(budget.reserve(3000), str)
    clock.now += MINUTE
    assert not isinstance(budget.reserve(8000), str)


def test_real_use_replaces_the_estimate():
    budget = GroqBudget(8000, 100, Clock())

    budget.settle(budget.reserve(5000), 1000)

    assert not isinstance(budget.reserve(7000), str)
    assert budget.reserve(1) == "tokens_per_minute"


def test_requests_per_day():
    clock = Clock()
    budget = GroqBudget(8000, 100, clock)
    for _ in range(100):
        assert not isinstance(budget.reserve(1000), str)
        clock.now += MINUTE

    assert budget.reserve(1) == "requests_per_day"
    clock.now = 1000 + DAY
    assert not isinstance(budget.reserve(1), str)
    assert budget.reserve(1) == "requests_per_day"
