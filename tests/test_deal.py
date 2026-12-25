from decimal import Decimal as D

import pytest

from tieout.deal import CapTable, Preferred, Safe, fund_view, price, priced_round, waterfall


def near(a, b, tol="0.01"):
    return abs(D(a) - D(b)) <= D(tol)


def test_price_on_both_arr_figures():
    p = price(D(38_000_000), D(9_500_000), D(4_000_000), D(2_500_000))
    assert (p.ownership, p.multiple_claimed, p.multiple_paid) == (D("20.0"), D("9.5"), D("15.2"))
    assert p.same_multiple_pre == 23_750_000 and p.difference == 14_250_000


def test_plain_round():
    r = priced_round(CapTable({"Founders": D(8_000_000)}), D(12), D(4))
    assert near(r.table.percent("New investor"), 25) and r.table.shares["Founders"] == 8_000_000


def test_pool_top_up_is_paid_for_by_existing_holders():
    r = priced_round(CapTable({"Founders": D(8_000_000)}), D(15_000_000), D(5_000_000), pool_after=D("0.15"))
    assert near(r.table.percent("Option pool"), 15) and near(r.table.percent("New investor"), 25)
    assert near(r.effective_pre, 12_000_000, "1")


def test_existing_pool_counts_towards_the_target():
    t = CapTable({"Founders": D(9_000_000), "Option pool": D(1_000_000)})
    r = priced_round(t, D(15_000_000), D(5_000_000), pool_after=D("0.10"))
    assert near(r.table.percent("Option pool"), 10) and near(r.table.percent("New investor"), 25)


def test_stacked_post_money_safes_fall_on_the_founders():
    safes = [Safe("A", D(500_000), D(10_000_000)), Safe("B", D(1_000_000), D(10_000_000)), Safe("C", D(1_000_000), D(10_000_000))]
    r = priced_round(CapTable({"Founders": D(1_000_000)}), D(20_000_000), D(5_000_000), safes=safes)
    assert near(r.table.percent("A"), 4) and near(r.table.percent("B"), 8)         # 5% and 10%, then diluted by 20%
    assert near(r.table.percent("Founders"), 60) and near(r.table.percent("New investor"), 20)


def test_a_safe_takes_whichever_of_cap_and_discount_is_better():
    r = priced_round(CapTable({"Founders": D(1)}), D(10_000_000), D(2_500_000),
                     safes=[Safe("A", D(500_000), D(50_000_000), D("0.2"))])
    assert near(r.table.percent("A"), 5)           # 500k at 20% off a 12.5m post


def test_rounds_that_cannot_work_say_so():
    with pytest.raises(ValueError, match="does not work"):
        priced_round(CapTable({"F": D(1)}), D(5), D(5), safes=[Safe("A", D(3), D(3))])


SERIES_A = dict(invested=D(25), shares=D(25))
COMMON = {"Founders": D(35)}


@pytest.mark.parametrize("sale, plain, capped, full", [
    (20, 20, 20, 20), (40, 25, "31.25", "31.25"), (60, 25, "39.58", "39.58"), (100, "41.67", "56.25", "56.25"),
    (150, "62.5", 75, "77.08"), (180, 75, 75, "89.58"), (250, "104.17", "104.17", "118.75")])
def test_three_versions_of_a_preference(sale, plain, capped, full):
    for want, kw in ((plain, {}), (capped, dict(participating=True, cap=D(3))), (full, dict(participating=True))):
        got = waterfall(D(sale), COMMON, [Preferred("A", **SERIES_A, **kw)])
        assert near(got["A"], want) and near(sum(got.values()), sale, "0.02")


def test_senior_money_is_paid_first():
    got = waterfall(D(15), {"F": D(50)}, [Preferred("A", D(10), D(25), seniority=1), Preferred("B", D(10), D(25), seniority=2)])
    assert got["B"] == 10 and got["A"] == 5 and got["F"] == 0


def test_equal_ranks_share_a_shortfall():
    got = waterfall(D(9), {"F": D(50)}, [Preferred("A", D(10), D(25)), Preferred("B", D(5), D(25))])
    assert got["A"] == 6 and got["B"] == 3


def test_fund_needs():
    v = fund_view(D(300_000_000), D(9_500_000), D(20), D("0.4"), D(10), fund_share=D("0.3333333333"), paid_arr=D(2_500_000))
    assert v.ownership_at_exit == 12 and near(v.exit_for_fund, 833_333_333, "10") and v.growth_needed > 70
