import random
from datetime import date
from decimal import Decimal as D

import pytest

from bench.generate import make
from bench.run import score
from tests.helpers import DAY, contract, invoice, money_in, room
from tieout.arr import REASONS, RUNGS, annual_rate, build_ladder
from tieout.ingest import load
from tieout.model import Claim


def reasons(ladder):
    return {d.reason: d.amount for d in ladder.drops}


def paid_room(c=None, **kw):
    return room([c or contract()], [invoice()], [money_in()], **kw)


def test_a_paid_contract_makes_it_all_the_way_down():
    lad = build_ladder(paid_room())
    assert lad.paid == lad.claimed == 12000 and not lad.drops


@pytest.mark.parametrize("change, reason", [
    (dict(kind="pilot"), "pilot"), (dict(kind="services"), "one_off"),
    (dict(signed=None), "unsigned"), (dict(signed=date(2026, 12, 2)), "unsigned"),
    (dict(start=date(2027, 1, 1)), "not_live"), (dict(end=date(2026, 10, 31)), "churned"),
    (dict(terminated=date(2026, 11, 30)), "churned"), (dict(opt_out_until=date(2027, 1, 31)), "opt_out"),
])
def test_whole_contract_drops_out_for_one_reason(change, reason):
    lad = build_ladder(paid_room(contract(**change)))
    assert reasons(lad) == {reason: 12000} and lad.paid == 0


def test_dates_on_the_boundary_are_still_live():
    for change in (dict(end=DAY), dict(start=DAY), dict(signed=DAY), dict(opt_out_until=DAY)):
        assert build_ladder(paid_room(contract(**change))).paid == 12000


def test_a_later_price_step_only_removes_the_difference():
    lad = build_ladder(paid_room(contract(value=20000, current_annual_value=D(12000))))
    assert reasons(lad) == {"ramp": 8000} and lad.paid == 12000


def test_no_invoice_overdue_and_waiting_are_three_different_things():
    assert reasons(build_ladder(room([contract()]))) == {"unbilled": 12000}
    late = invoice(due=date(2026, 10, 1))
    assert reasons(build_ladder(room([contract()], [late]))) == {"overdue": 12000}
    assert reasons(build_ladder(room([contract()], [invoice()]))) == {"not_yet_due": 12000}


def test_a_good_payer_whose_latest_invoice_is_not_due_still_counts():
    older = invoice("INV-0000", issued=date(2026, 10, 1), due=date(2026, 10, 31),
                    start=date(2026, 10, 1), end=date(2026, 10, 31))
    lad = build_ladder(room([contract()], [older, invoice()], [money_in(day=date(2026, 10, 20))]))
    assert lad.paid == 12000


def test_a_renewal_is_not_churn():
    old = contract("C0", end=date(2025, 12, 31), start=date(2025, 1, 1), signed=date(2024, 12, 1), value=9000)
    lad = build_ladder(room([old, contract()], [invoice()], [money_in()], schedule=[("Alder Strata", 12000)]))
    assert lad.paid == 12000 and not lad.drops


def test_we_never_deduct_what_the_company_already_left_out():
    pilot = contract("C2", customer="Cobalt Foods", kind="pilot", value=50000)
    lad = build_ladder(room([contract(), pilot], [invoice()], [money_in()], schedule=[("Alder Strata Pty Ltd", 12000)]))
    assert lad.claimed == lad.paid == 12000 and not lad.drops


def test_a_company_that_understates_gets_the_credit():
    lad = build_ladder(paid_room(schedule=[("Alder Strata", 9000)]))
    assert lad.claimed == 9000 and lad.understated == 3000 and lad.paid == 12000


def test_deck_above_schedule_is_its_own_line():
    r = paid_room(schedule=[("Alder Strata", 12000)])
    r.claims = [Claim("arr", "arr", D(15000), "money", "$15k ARR", "deck p.2")]
    lad = build_ladder(r)
    assert reasons(lad) == {"deck_gap": 3000} and lad.paid == 12000


def test_foreign_contracts_use_the_given_rate_or_fail_loudly():
    c = contract(currency="USD")
    i, b = invoice(currency="USD"), money_in(currency="USD")
    assert build_ladder(room([c], [i], [b], fx={"USD": D("1.5")})).paid == 18000
    with pytest.raises(ValueError, match="USD"):
        build_ladder(room([c], [i], [b]))


def test_yearly_rate_of_an_invoice():
    q = invoice(net=3000, start=date(2026, 9, 1), end=date(2026, 11, 30))
    assert annual_rate(q) == 12000
    assert annual_rate(invoice(net=12000, start=date(2026, 2, 15), end=date(2027, 2, 14))) == 12000
    assert annual_rate(invoice(net=100, start=date(2026, 11, 1), end=date(2026, 11, 10))) == 3650


@pytest.mark.parametrize("seed", random.Random(7).sample(range(10_000, 99_999), 40))
def test_the_bridge_always_adds_up(seed):
    lad = build_ladder(load(make(seed, messy=seed % 2 == 0).files))
    assert lad.claimed + lad.understated - sum(d.amount for d in lad.drops) == lad.paid
    levels = [lad.claimed + lad.understated] + [lad.rung(r) for r in RUNGS]
    assert levels == sorted(levels, reverse=True) and levels[-1] >= 0
    assert all(d.amount > 0 and d.reason in REASONS for d in lad.drops)
    # The company total is the sum of its customers.
    assert sum(l.paid for l in lad.customers) == lad.paid


@pytest.mark.parametrize("seed", range(500, 525))
def test_planted_mistakes_are_found_and_nothing_else_is(seed):
    r = score(make(seed))
    assert not r["missed"] and not r["extra"] and abs(r["error"]) < 1


@pytest.mark.parametrize("seed", range(700, 725))
def test_on_untidy_files_we_may_say_too_little_but_never_too_much(seed):
    assert score(make(seed, messy=True))["error"] < 1


def test_a_company_with_hundreds_of_customers_is_checked_in_seconds():
    import itertools
    import time

    from bench.generate import FIRST, SECOND, Builder
    b = Builder(5)
    b.names = [f"{a}{n} {c}" for n in range(4) for a, c in itertools.product(FIRST, SECOND)][:420]
    for _ in range(400):
        b.good()
    case = b.finish("Large")
    started = time.perf_counter()
    assert float(build_ladder(load(case.files)).paid) == case.truth.paid
    assert time.perf_counter() - started < 5
