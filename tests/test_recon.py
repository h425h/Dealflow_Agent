from datetime import date
from decimal import Decimal as D

from tests.helpers import invoice, money_in, room
from tieout.names import best_match, link
from tieout.recon import reconcile


def rules(r):
    return [a.rule for a in r.allocations]


def test_invoice_number_beats_everything():
    r = reconcile(room(invoices=[invoice("INV-0001"), invoice("INV-0002")],
                       bank=[money_in(text="DIRECT CREDIT SOMEONE ELSE INV-0002")]))
    assert r.settled == {"INV-0001": False, "INV-0002": True}


def test_longer_invoice_number_is_not_mistaken_for_a_shorter_one():
    r = reconcile(room(invoices=[invoice("INV-100"), invoice("INV-1001")], bank=[money_in(text="CREDIT INV-1001")]))
    assert r.settled == {"INV-100": False, "INV-1001": True}


def test_short_by_a_bank_fee_counts_as_paid_with_or_without_the_number():
    for text in ("TRANSFER FROM ALDER STRATA", "CREDIT INV-0001"):
        assert reconcile(room(invoices=[invoice()], bank=[money_in(1087.5, text)])).settled["INV-0001"]


def test_short_by_more_than_a_fee_is_a_part_payment():
    r = reconcile(room(invoices=[invoice()], bank=[money_in(700)]))
    assert rules(r) == ["partial"] and not r.settled["INV-0001"] and r.paid["INV-0001"] == 700


def test_one_payment_for_three_invoices():
    inv = [invoice(f"INV-000{i}", net=n) for i, n in enumerate((1000, 1500, 2100), 1)]
    r = reconcile(room(invoices=inv, bank=[money_in(D("5060"))]))
    assert set(rules(r)) == {"batch"} and all(r.settled.values())


def test_two_customers_with_the_same_open_amount_are_not_guessed_between():
    inv = [invoice("INV-0001"), invoice("INV-0002", customer="Cobalt Foods", cid="C2")]
    r = reconcile(room(invoices=inv, bank=[money_in(text="TRANSFER FROM NOMINEE SERVICES")]))
    assert not r.allocations and len(r.unmatched) == 1


def test_unknown_payer_is_linked_by_its_pattern_and_marked_weak():
    a = [invoice("INV-0001"), invoice("INV-0002", net=1300)]
    b = [invoice("INV-0003", customer="Cobalt Foods", cid="C2")]
    r = reconcile(room(invoices=a + b, bank=[money_in(1100, "TRANSFER FROM NOMINEE SERVICES 12"),
                                             money_in(1430, "TRANSFER FROM NOMINEE SERVICES 12")]))
    assert rules(r) == ["payer_pattern"] * 2 and all(x.weak for x in r.allocations)
    assert not r.settled["INV-0003"]


def test_investor_money_never_pays_an_invoice():
    r = reconcile(room(invoices=[invoice()], bank=[money_in(category="financing")]))
    assert not r.allocations


def test_a_credit_note_reduces_what_is_owed():
    r = reconcile(room(invoices=[invoice(), invoice("CN-1", net=-400, credits="INV-0001")], bank=[money_in(660)]))
    assert r.settled["INV-0001"]


def test_receipt_long_before_the_invoice_does_not_pay_it():
    assert not reconcile(room(invoices=[invoice()], bank=[money_in(day=date(2026, 9, 1))])).allocations


def test_names_survive_what_banks_do_to_them():
    people = ["Harbour City Strata Pty Ltd", "Harbour Foods Pty Ltd"]
    assert best_match("OSKO PAYMENT HARBOUR CITY STRA", people) == ("Harbour City Strata Pty Ltd", False)
    assert best_match("DIRECT CREDIT HARBOUR FOOD", people) == ("Harbour Foods Pty Ltd", False)
    assert best_match("WOOLWORTHS 1234", people) == (None, False)
    assert best_match("TRANSFER FROM NORTH STAR", ["North Star Pty Ltd", "North Star Group"]) == (None, True)


def test_spelling_link_refuses_to_choose_between_near_twins():
    assert link(["AlderStrata", "Alder Stata"], ["Alder Strata Pty Ltd", "Cobalt Foods"]) == {
        "AlderStrata": "Alder Strata Pty Ltd", "Alder Stata": "Alder Strata Pty Ltd"}
    assert link(["Region 3 Foods"], ["Region 1 Foods", "Region 2 Foods"]) == {}
