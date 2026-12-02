# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright 2026 Brock Graham and Open Civic Web contributors
"""Agenda items read from agenda PDFs (agendapdf.py), on text laid out the way pdftotext -layout gives it.

Every case is a real layout surveyed on Dec 1, 2026 (names of places kept; wording shortened). The reader was scored
against CivicClerk's own items for 20 governments that have both: it found 485 of 522 (93%), and 484 of the 586
items it read matched one (83%); most of the rest are real agenda lines CivicClerk files differently."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from opencivic import agendapdf, florida
from opencivic.jurisdictions import JURISDICTIONS


def items(pages):
    return [(r["section"], r["outline"], r["title"]) for r in agendapdf.parse(pages) if not r["is_section"]]


class Layouts(unittest.TestCase):
    def test_numbers_letters_and_no_dot(self):  # Neptune Beach
        page = """          AMENDED AGENDA
          Special Workshop & Town Hall City Council Meeting

1.   CALL TO ORDER / ROLL CALL / PLEDGE OF ALLEGIANCE
2.   PUBLIC COMMENTS
3    ORDINANCES / RESOLUTIONS:
PH   A.   ORDINANCE NO. 2026-13, FIRST READ AND PUBLIC HEARING. An Ordinance of the
          City of Neptune Beach, Florida, Amending Chapter 28. Nuisances
     C.   RESOLUTION NO. 2026-14, A Resolution of the City Council
4.   ITEM FOR CONSIDERATION:
     A.   Agreement between Florida State Lodge, Fraternal Order of Police and the City of
          Neptune Beach
5.   ADJOURN

In accordance with Section 286.0105, Florida Statutes, any person desirous of appealing any decision reached
at this meeting may need a record of the proceedings.
"""
        got = items([page])
        self.assertEqual([g[1] for g in got], ["A.", "C.", "A."])
        self.assertEqual(got[0][0], "ORDINANCES / RESOLUTIONS")
        self.assertTrue(got[0][2].endswith("Amending Chapter 28. Nuisances"))  # wrapped lines joined
        self.assertEqual(got[2], ("ITEM FOR CONSIDERATION", "A.",
                                  "Agreement between Florida State Lodge, Fraternal Order of Police and the City of Neptune Beach"))
        self.assertFalse(any("286.0105" in g[2] for g in got))  # the notice after the last item isn't part of it

    def test_heading_before_a_dash_and_a_phone_number(self):  # Nassau County
        page = """     CONSENT ITEMS – If any board member wishes to move a Consent Item to
     New Business, please do so now.

A.   Approve and authorize the Chair to sign Contract No. CM4196 with U.S. Water Corporation Services for
     professional utility advisory services in the amount of $378,000.00.

     NOTICES

Persons with disabilities requiring accommodations should contact the Board office at
(904) 530-6010, not later than seventy-two (72) hours prior to the proceeding.
"""
        got = items([page])
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][0], "CONSENT ITEMS")

    def test_roman_sections_and_bullets_and_roll_calls(self):  # St. Cloud
        page = """I.     Call to Order
IV.    Roll Call
       •  Mayor Chris Robertson
       •  Deputy Mayor Ken Gilbert
VI.    Presentations
       •    Presentation of the November Employee of the Month
VII. Consent Agenda
1.   Resolution No. 2026-143R, a resolution of the City Council of the City of St. Cloud,
     amending the schedule of fees and charges.
"""
        got = items([page])
        self.assertEqual([g[0] for g in got], ["Presentations", "Consent Agenda"])
        self.assertFalse(any("Robertson" in g[2] for g in got))  # the roll call is procedure, not items

    def test_a_numbered_line_opening_each_page_is_not_a_running_header(self):  # St. Cloud
        pages = [f"Agenda  City Council  November 12, 2026\n{n}.   Resolution No. 2026-14{n}R, a resolution of the City Council\n"
                 f"     of the City of St. Cloud, Florida, about thing {n}.\n" for n in (1, 2, 3)]
        got = items(pages)
        self.assertEqual(len(got), 3)
        self.assertFalse(any("Agenda City Council" in g[2] for g in got))  # the real running header is dropped

    def test_a_rules_page_before_the_agenda(self):  # St. Lucie's Rules of Decorum
        pages = ["""   RULES OF DECORUM
A.   General Guidelines for Appearance Before the BOCC
     1.   Individuals may participate in the public meeting process.
     2.   Individuals will approach the podium and provide their name and address.
""", """1.   CALL TO ORDER
2.   PLEDGE OF ALLEGIANCE
3.   CONSENT AGENDA
     A.   Approve the purchase of two fire engines from Sutphen Corporation.
"""]
        got = items(pages)
        self.assertEqual(got, [("CONSENT AGENDA", "A.", "Approve the purchase of two fire engines from Sutphen Corporation.")])

    def test_a_recommendations_lettered_list_is_its_wording(self):  # Escambia
        page = """9.   Public Hearing(s)
             II.    5:31 p.m. Public Hearing to Consider the Petition to Vacate Turnbuckle Trail

                    That the Board take the following action concerning the Petition to Vacate:

                    A. Approve or deny the Petition to vacate;
                    B. Accept the Hold Harmless Agreement; and
                    C. Adopt the Resolution to Vacate.
             III.   5:32 p.m. Public Hearing to Consider the Petition to Vacate an Easement
"""
        got = items([page])
        self.assertEqual(len(got), 2)
        self.assertIn("A. Approve or deny the Petition to vacate; B. Accept", got[0][2])

    def test_public_comment_headings_written_as_items(self):  # Winter Garden, St. Pete Beach
        page = """1.   Matters From Public - (Limited to 3 minutes per speaker)
     a.   Jane Resident regarding her street
2.   Approval of a contract with Acme Paving LLC.
"""
        rows = agendapdf.parse([page])
        public = [r for r in rows if r["title"].startswith("Matters From Public")]
        self.assertTrue(public and public[0]["is_section"])
        self.assertFalse([r for r in rows if "Jane" in r["title"]])  # never emitted
        self.assertTrue([r for r in rows if "Acme Paving" in r["title"] and not r["is_section"]])

    def test_quoted_law_and_item_reports_are_not_items(self):  # Indian Harbour Beach, Nassau, Highlands (Dec 1)
        page = """5.   First Reading of Ordinance 2025-04: Low-speed vehicles on city streets.

     MOTOR VEHICLES STATE UNIFORM TRAFFIC CONTROL
     (3)  A county or municipality may prohibit the operation of low-speed vehicles or mini trucks on any road.
     (4)  The Department of Transportation may prohibit the operation of low-speed vehicles.

     NOW THEREFORE, BE IT DECLARED
     a.   "sparklers" as defined in Section 791.01(8), Fla. Stat.;

     STATEMENT OF ISSUE
     l.   SCRUTINIZED COMPANIES: The Contractor shall refrain from any of the prohibited business activities.

     Contractor Information
     g.   INDEMNIFICATION: The Contractor shall be fully liable to the extent permitted by law.
6.   Approve a contract with Acme Paving LLC.
"""
        got = [g[2] for g in items([page])]
        self.assertEqual(len(got), 2, got)
        self.assertTrue(got[0].startswith("First Reading of Ordinance 2025-04"))
        self.assertFalse(any("may prohibit" in g or "sparklers" in g or "SCRUTINIZED" in g or "INDEMNIFICATION" in g
                             for g in got))

    def test_one_topic_agenda_in_capitals(self):  # Longwood, DeFuniak Springs
        page = """  1.  CALL TO ORDER
  2.  REVIEW AND DISCUSS THE PROPOSED BUDGET FOR FISCAL YEAR 2025-
  2026
  3.  ADJOURN
"""
        self.assertEqual(items([page]), [("", "2.", "REVIEW AND DISCUSS THE PROPOSED BUDGET FOR FISCAL YEAR 2025- 2026")])

    def test_two_columns(self):  # Clermont
        page = """                                                   CONSENT AGENDA
Item No. 1 - Meeting Minutes                                                 Council approval of the September 8,
                                                                             2026 workshop minutes.
Item No. 4 - RFQ Evaluation                                                  Consider awarding Term Contracts to
On-Call Professional Consult Svcs.                                           the following five (5) firms.
"""
        got = items([page])
        self.assertEqual(got[0][2], "Meeting Minutes: Council approval of the September 8, 2026 workshop minutes.")
        self.assertEqual(got[1][2], "RFQ Evaluation On-Call Professional Consult Svcs.: Consider awarding Term Contracts "
                                    "to the following five (5) firms.")


class Packets(unittest.TestCase):
    def test_agenda_pages_stop_at_another_document(self):  # Indian Harbour Beach, Holly Hill
        agenda = "CITY COUNCIL MEETING\nTuesday, December 9, 2025, at 7:00 PM\n1.  CALL TO ORDER\n2.  Approve a contract.\n"
        page2 = "Regular City Council Agenda\nTuesday, December 9, 2025 Page 2\n3.  Approve another contract.\n"
        minutes = "CITY COUNCIL MEETING\nTuesday, November 12, 2025, at 7:00 PM\n1.  CALL TO ORDER\n"
        memo = "MEMORANDUM\nTo: City Council\n1.  Background\n"
        self.assertEqual(len(agendapdf.agenda_pages([agenda, page2, minutes], "2025-12-09")), 2)
        self.assertEqual(len(agendapdf.agenda_pages([agenda, page2, memo], "2025-12-09")), 2)
        # a date inside an item's wording doesn't end the agenda (Escambia)
        p3 = "November 5, 2026 Page 4\nAGENDA\n1.  Recommendation Concerning Acceptance of the September 30, 2026 report\n"
        self.assertEqual(len(agendapdf.agenda_pages(["AGENDA\nNovember 5, 2026\n1.  A.\n", p3], "2026-11-05")), 2)
        # "Please Limit to 3 Minutes" isn't a page of minutes (Alachua)
        p2 = "      B)   FLORIDA CITY WEEK PROCLAMATION\nII.   COMMENTS FROM CITIZENS\n      (Please Limit to 3 Minutes. Any citizen)\n"
        self.assertEqual(len(agendapdf.agenda_pages(["I.  PRESENTATIONS\n A)  X\n", p2], "2026-10-12")), 2)

    def test_a_packets_backup_pages_after_the_agenda(self):  # Indian Harbour Beach, Highlands
        agenda = "AGENDA\nNovember 5, 2026\n1.  Approve a contract.\n"
        statute = "MOTOR VEHICLES STATE UNIFORM TRAFFIC CONTROL\n(3)  A county or municipality may prohibit the operation\n"
        # a packet (it has bookmarks): a page without the agenda's date or the word "agenda" on top is backup
        self.assertEqual(len(agendapdf.agenda_pages([agenda, statute], "2026-11-05", packet=True)), 1)
        # a long plain agenda's pages often start mid-item (Lee County's 20 pages): kept
        self.assertEqual(len(agendapdf.agenda_pages([agenda, "4.   Approve Petition to Vacate at Flamingo Drive\n"],
                                                    "2026-11-05", packet=False)), 2)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.pdf"
            f.write_bytes(b"%PDF-1.7\n1 0 obj << /Type /Catalog /Pages 2 0 R /Outlines 9 0 R >> endobj")
            self.assertTrue(agendapdf.has_bookmarks(f))
            f.write_bytes(b"%PDF-1.7\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj")
            self.assertFalse(agendapdf.has_bookmarks(f))

    def test_another_bodys_agenda(self):
        for title in ("AGENDA\nFINANCE ADVISORY BOARD\nREGULAR MEETING", "CRA MEETING\nZEPHYRHILLS, FLORIDA",
                      "City of Tarpon Springs\nFirefighters' Pension Trust Fund\nAGENDA",
                      "St. Lucie County and City of Fort Pierce Joint Meeting Agenda"):
            self.assertFalse(agendapdf.is_board_agenda([title]), title)
        for title in ("CITY COUNCIL REGULAR SESSION\nCITY OF LAKE CITY\nOctober 05, 2026",
                      "Agenda\nCity of Cocoa\nRegular Meeting"):
            self.assertTrue(agendapdf.is_board_agenda([title]), title)


class FakeCivicClerk:
    """Two council meetings whose CivicClerk agendas hold only headings: one agenda PDF is the council's, the
    other (filed under the council's category) a CRA's."""

    def __init__(self):
        self.requested = []

    def get_json(self, url):
        self.requested.append(url)
        if "/Events" in url:
            ev = lambda i, d: {"id": i, "eventName": "City Council Meeting", "categoryName": "City Council",
                               "eventDate": d, "startDateTime": d + "T22:00:00Z", "agendaId": 10 + i,
                               "publishedFiles": [{"fileId": 100 + i, "type": "Agenda", "name": "Agenda"}]}
            return {"value": [ev(1, "2026-11-02"), ev(2, "2026-11-09")]}
        if "/Meetings/" in url:
            return {"items": [{"id": 1, "isSection": True, "agendaObjectItemName": "CALL TO ORDER", "childItems": []}]}
        raise AssertionError(url)

    def get_bytes(self, url):
        self.requested.append(url)
        if "fileId=101" in url:
            return b"%PDF-CITY COUNCIL MEETING\n1.  CALL TO ORDER\n2.  Award of bid to Acme Paving LLC.\n"
        return b"%PDF-CRA MEETING\n1.  Approve the CRA budget.\n"


class Collector(unittest.TestCase):
    def test_reads_agenda_pdfs_once_and_skips_other_bodies(self):
        row = {"slug": "testcity", "name": "City of Test", "short": "Test", "place": "Test", "kind": "city",
               "county": "Test", "platform": "civicclerk", "account": "testfl", "body": "City Council",
               "boards": ["City Council"]}
        JURISDICTIONS["testcity"] = {"board_rx": r"^.*\((?:City\ Council)\s*\)$"}
        self.addCleanup(JURISDICTIONS.pop, "testcity")
        text = lambda path, last=agendapdf.MAX_PAGES: [Path(path).read_bytes()[5:].decode()]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(florida, "FLORIDA", [row]), \
                mock.patch.object(agendapdf, "pdf_pages", text), mock.patch.object(agendapdf, "page_count", lambda p: 1):
            f = FakeCivicClerk()
            s = florida.collect(Path(d), 5, 50, 50, fetchers={"civicclerk": f}, today=date(2026, 11, 20))
            self.assertEqual(s["agenda_pdfs"]["pdf_read"], 2)
            self.assertEqual(s["agenda_pdfs"]["pdf_not_board"], 1)
            lst = Path(d) / "listings"
            got = [json.loads(x) for x in (lst / "civicclerk-testfl-items.jsonl").read_text().splitlines()]
            mine = [i for i in got if not i["is_section"]]
            self.assertEqual([(i["event_id"], i["title"]) for i in mine], [(1, "Award of bid to Acme Paving LLC.")])
            self.assertEqual(mine[0]["from_pdf"]["file_id"], 101)
            ledger = {r["event_id"]: r["status"] for r in map(json.loads, (lst / "civicclerk-testfl-pdfagendas.jsonl")
                                                                .read_text().splitlines())}
            self.assertEqual(ledger, {1: "read", 2: "not_board"})
            # the next night: the agendas are re-read from CivicClerk (recent), but the PDFs aren't downloaded again,
            # and the PDF's items are kept
            f2 = FakeCivicClerk()
            s2 = florida.collect(Path(d), 5, 50, 50, fetchers={"civicclerk": f2}, today=date(2026, 11, 21))
            self.assertFalse([u for u in f2.requested if "GetMeetingFileStream" in u])
            self.assertEqual(s2["agenda_pdfs"]["pdf_read"], 0)
            got2 = [json.loads(x) for x in (lst / "civicclerk-testfl-items.jsonl").read_text().splitlines()]
            self.assertEqual([i["title"] for i in got2 if not i["is_section"]], ["Award of bid to Acme Paving LLC."])


if __name__ == "__main__":
    unittest.main()
