import asyncio
import json
import shutil
import sys
from pathlib import Path

import pytest

from tieout.mcp_server import Deals

DEMO = Path(__file__).parent.parent / "demo"


@pytest.fixture
def deals(tmp_path):
    shutil.copytree(DEMO / "lintel", tmp_path / "lintel")
    return Deals(tmp_path)


def test_check_then_trace_to_rows(deals):
    assert deals.list_deals() == ["lintel"]
    out = deals.check_deal("lintel")
    step = next(s for s in out["ladder"]["steps"] if s["reason"] == "overdue")
    traced = deals.trace_customer("lintel", step["customers"][0])
    assert traced["paid"] == 0 and any(r["row"].startswith("invoices.csv") for r in traced["rows"])
    json.dumps(out)


@pytest.mark.parametrize("deal", ["..", ".", "/etc", "../lintel", "nope"])
def test_cannot_leave_the_root(deals, deal):
    with pytest.raises(ValueError):
        deals.check_deal(deal)


@pytest.mark.parametrize("ref", ["../../etc/passwd:1", "company.json:2", "bank.csv:1", "bank.csv:999999", "bank.csv"])
def test_only_real_rows_can_be_opened(deals, ref):
    with pytest.raises(ValueError):
        deals.show_rows("lintel", [ref])


def test_memo_tool_refuses_typed_figures(deals):
    assert not deals.write_memo("lintel", "ARR is 4m")["accepted"]
    assert deals.write_memo("lintel", "ARR is {{arr.paid}}")["accepted"]
    assert deals.write_memo("lintel")["accepted"]


def test_edited_files_are_read_again(deals):
    before = deals.report("lintel")["ladder"]["paid"]
    path = deals.root / "lintel" / "bank.csv"
    path.write_text("\n".join(path.read_text().splitlines()[:2]))
    assert deals.report("lintel")["ladder"]["paid"] < before


def test_a_pass_comes_back_when_the_numbers_do(deals):
    deals.record_decision("Lintel", "pass", "Too early", "HM", reopen_if=[{"metric": "arr.paid", "at_least": 1}])
    assert deals.passes_to_reopen()[0]["company"] == "Lintel"


def test_over_the_real_protocol(deals):
    """Start the server the way Claude does and talk to it."""
    pytest.importorskip("mcp")
    from mcp import Client, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "tieout", "mcp", "--root", str(deals.root)],
                                       cwd=str(DEMO.parent))
        async with Client(stdio_client(params)) as c:
            tools = (await c.list_tools()).tools
            got = await c.call_tool("check_deal", {"deal": "lintel"})
            bad = await c.call_tool("check_deal", {"deal": "../x"})
            return tools, got, bad

    tools, got, bad = asyncio.run(go())
    assert {"check_deal", "trace_customer", "write_memo"} <= {t.name for t in tools}
    assert all(t.description for t in tools)
    assert json.loads(got.content[0].text)["company"] == "Lintel" and bad.is_error
