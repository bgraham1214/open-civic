# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright 2026 Brock Graham and Open Civic Web contributors
"""The Money section, place first (moneypages.py; the user, Dec 1, 2026: "Pick a place, then money")."""

import json
import tempfile
import unittest
from pathlib import Path

from opencivic import money, site
from tests import test_money


def write_payments(data: Path) -> None:
    lst = data / "listings"
    lst.mkdir(parents=True)
    reg = {"name": "colliercofl:1", "url": "https://example.test/list.pdf", "meeting_date": "2026-01-13",
           "title": "Disbursements Report", "lines": 3, "first_paid": "2026-01-02", "last_paid": "2026-01-09",
           "duplicate_of": ""}
    (lst / "colliercounty-payment-registers.jsonl").write_text(json.dumps(reg) + "\n")
    pays = [{"vendor": "SUN CIVIL LLC", "amount": 400000.0, "paid": "2026-01-05", "check": "1", "page": 1,
             "register": "colliercofl:1", "account_desc": "ROADS"},
            {"vendor": "ACME TRUCKING INC", "amount": 1200.5, "paid": "2026-01-09", "check": "2", "page": 2,
             "register": "colliercofl:1", "account_desc": "FLEET"},
            {"vendor": "ACME TRUCKING INC", "amount": 99.5, "paid": "2026-01-02", "check": "3", "page": 2,
             "register": "colliercofl:1", "account_desc": "FLEET"}]
    (lst / "colliercounty-payments.jsonl").write_text("".join(json.dumps(p) + "\n" for p in pays))


class PlaceFirst(unittest.TestCase):
    def build(self):
        by = test_money.TopCompanies.by(None)
        by["colliercounty"] = {"2026-01-06": [test_money.row("Award of Bid – Sun Civil LLC – Roads – $500,000.00", key="cc",
                                                  county="colliercounty", votes=[], result="")]}
        d = tempfile.TemporaryDirectory()
        out, data = Path(d.name) / "site", Path(d.name) / "data"
        out.mkdir()
        write_payments(data)
        site.configure("https://example.github.io/open-civic/", "2026-12-01T20:00:00Z")
        site.write_assets(out)
        res = money.write(by, out, data, "2026-12-01")
        return d, out, res

    def test_front_door_is_place_first_and_light(self):
        d, out, res = self.build()
        with d:
            idx = (out / "companies.html").read_text()
            self.assertIn("Pick your city or county", idx)
            for anchor in ('id="how"', 'id="all"', 'id="paid"'):  # other pages link to #how and #all
                self.assertIn(anchor, idx)
            self.assertIn('href="money/pasco.html"', idx)
            self.assertIn('href="payments/colliercounty.html"', idx)
            self.assertNotIn('id="clist"', idx)  # the every-company list moved to companies/all.html
            self.assertIn('id="clist"', (out / "companies" / "all.html").read_text())
            self.assertNotIn("Payment records aren't collected yet", idx)
            self.assertEqual(res["pages"]["government_pages"], 4)

    def test_government_pages_say_approved_only_with_votes(self):
        d, out, _ = self.build()
        with d:
            pasco = (out / "money" / "pasco.html").read_text()
            self.assertIn("approved <mark>$1.8 million</mark>", pasco)
            self.assertIn("Approved the most", pasco)
            cc = (out / "money" / "colliercounty.html").read_text()
            self.assertNotIn("approved <mark>$0</mark>", cc)  # Dec 1, 2026: false for governments without votes
            self.assertIn("as listed", cc)
            self.assertIn("we can't say which of these were approved", cc)
            self.assertIn("Money actually paid", cc)

    def test_payments_page_links_every_payee(self):
        d, out, res = self.build()
        with d:
            pay = (out / "payments" / "colliercounty.html").read_text()
            self.assertIn("$401,300", pay)  # every line counted once
            self.assertIn("2 businesses", pay)
            # named in a decision by this government: the company page's payments section
            self.assertIn('href="../companies/sun-civil.html#pay-colliercounty"', pay)
            self.assertIn('id="pay-colliercounty"', (out / "companies" / "sun-civil.html").read_text())
            # named in no decision: a page of its own, with each payment
            self.assertEqual(res["pages"]["payee_pages"], 1)
            payee = (out / "payments" / "colliercounty" / "acme-trucking.html").read_text()
            self.assertIn("$1,200.50", payee)
            self.assertNotIn("decisions above", payee)


if __name__ == "__main__":
    unittest.main()
