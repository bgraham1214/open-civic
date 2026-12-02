# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright 2026 Brock Graham and Open Civic Web contributors
"""Agenda items read from an agenda PDF, for governments that post their agenda only as a file.

The user (Dec 1, 2026): "pdf agenda reader, should be useful outside of those 2 listed also". On Dec 1, 52 of the
84 CivicClerk governments had governing-board meetings since Jan 2025 with files but no agenda items in CivicClerk's
format (922 meetings; 796 with an "Agenda" or "Agenda Packet" file): the clerk built the agenda in Word or another
system and uploaded the PDF. This reads that PDF into the same rows parse_agenda_items gives (section, outline,
title), so the pages, search and the privacy filters treat them alike (florida.py drops public-comment sections and
residents' requests to speak at save time).

Surveyed on 13 governments' real agendas before writing (Dec 1; how-to rule 18):
  numbering   "1." "A." "a." "i." "6.1" "5.A." "2.B.", and "3  ORDINANCES" with no dot (Neptune Beach)
  sections    ALL-CAPS lines, numbered or not ("CONSENT AGENDA", "4. ITEM FOR CONSIDERATION:"), and Title Case
              headings from a fixed list ("Approval of Consent Agenda", "Proclamations"; Lake City)
  noise       rosters of officials, ADA and appeal notices, civility and decorum paragraphs, "Attachments:" lines,
              running page headers ("Agenda  City Commission  September 23, 2025"), "Page 2 of 8"
  packets     a 228- or 614-page "Agenda" file is the agenda's first pages followed by minutes and backup;
              agenda_pages() stops at the first page that is another document
Text comes from pdftotext -layout: the blank lines between paragraphs end an item, the column gaps after a number
mark an item without a dot. An item's wording is joined from its lines; nothing is guessed or reworded.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
from datetime import date
from pathlib import Path

from .region import PUBLIC_COMMENT_SECTION

READER = 4  # bump to re-read every stored PDF agenda when the rules change

# "1." "12." "A." "a." "iv." "6.1" "6.1." "5.A." "2.B." "1)" "(a)"; "3  ORDINANCES" (no dot, a column gap)
_NUM = (r"(?P<num>\d{1,2}(?:\.(?:\d{1,2}|[A-Za-z]))+\.?|\d{1,2}[.)]|(?:XI{1,3}|XIV|XV|IX|VI{1,3}|IV|II{1,2})[.)]|[A-Z][.)]"
        r"|[a-z][.)]|[ivx]{1,4}[.)]|\((?:[a-z]{1,3}|\d{1,2})\)|[\u2022\u25cf\u25aa\u25e6\uf0b7]|Item No\.? ?\d{1,3} ?[-\u2013:]"
        r"|\d{1,2}(?=\s{2,}))")
ITEM = re.compile(r"^(?:(?:PH|CA|QJ)\s{1,6})?" + _NUM + r"\s+(?P<text>\S.*)$")
# Items that are only the meeting's procedure: kept as sections, never as items (roll calls list officials)
PROCEDURAL = re.compile(r"^(?:(?:meeting )?call(?:ed)? to order\b.*|roll call\b.*|invocation\b.*|pledge\b.*|prayer\b.*|"
                        r"moment of (?:silence|silent reflection).*|(?:motion to )?adjourn(?:ment)?\W*-?|"
                        r"approval of (?:the )?agenda\b.*|agenda (?:approval|update)\b.*|acknowledgement of quorum.*|"
                        r"determination of quorum.*|additions?,? (?:and |or )?deletions?.*)\W*$", re.I)
# A page of rules before the agenda (St. Lucie's Rules of Decorum: numbered and lettered like the agenda itself):
# everything from such a heading until the meeting's procedure starts is skipped
RULES = re.compile(r"decorum|guidelines for (?:appearance|public|speakers)|rules (?:and|&) procedures|rules of (?:order|procedure)|"
                   r"^purpose$|speaker guidelines|public participation guidelines", re.I)
AGENDA_START = re.compile(r"^(?:(?:meeting )?call(?:ed)? to order|invocation|pledge|roll call)\b", re.I)
# A public-comment heading written as an item ("Matters From Public", "Audience Comments"): made a section, so what's
# under it is dropped at save time like any public-comment section (region.PUBLIC_COMMENT_SECTION)
PUBLIC = re.compile(r"^(?:matters from (?:the )?public|audience comments?|(?:general )?public comments?|citizens? comments?|"
                    r"communications? from (?:the )?(?:citizens|public|audience)|"
                    r"comments? from (?:the )?(?:public|citizens|audience)|public (?:input|participation|forum)|"
                    r"citizens? (?:input|participation|forum)|open forum|non-agenda)\b", re.I)
# A recommendation paragraph after an item, past a blank line, is still the item's (Escambia)
RECOMMEND = re.compile(r"^(?:that the (?:board|council|commission|city|town|county)|recommendation:|recommended action:|"
                       r"staff recommend|action requested:|requested action:)", re.I)
# ... and a lettered list after it ("...the following action ...: A. Approve or deny ...") is its wording, not more items
ACTION_LIST = re.compile(r"(?:following|as follows|that the (?:board|council|commission)\b)[^:]{0,600}:\s*$", re.I)
# Headings of an item's report or a law's text, not of the agenda: what's under them isn't agenda items (Highlands'
# "STATEMENT OF ISSUE" over a contract's lettered terms; Nassau's "NOW THEREFORE, BE IT DECLARED" over an
# ordinance's lettered definitions; Dec 1)
REPORT_HEAD = re.compile(r"^(?:statement of (?:the )?issue|background|fiscal impact|staff (?:analysis|comments)|analysis|"
                         r"summary|attachments?|exhibits?|whereas\b|now,? therefore|be it (?:ordained|resolved|declared)|"
                         r"section \d|definitions?|contractor information|scope of (?:work|services)|"
                         r"(?:general |special )?terms and conditions|general conditions|special conditions)\b", re.I)
NONE_SCHEDULED = re.compile(r"\s*(?:[-\u2013:]\s*)?(?:there are no items scheduled|no items|none)\.?\s*$", re.I)
# Title Case lines that are headings (the ALL-CAPS ones are found by case)
HEADINGS = re.compile(
    r"^(?:approval of (?:the )?(?:consent agenda|agenda|minutes)|consent (?:agenda|calendar|items?)|proclamations?|"
    r"presentations?|public hearings?|old business|new business|unfinished business|regular agenda|"
    r"ordinances?|resolutions?|reports?|discussion(?: items?)?|action items?|items? for (?:discussion|consideration)|"
    r"(?:city|town|county) (?:manager|attorney|clerk)(?:'s)? reports?|staff reports?|"
    r"(?:public|citizen|audience) (?:comments?|participation|input|forum)\b.*|comments? from the public.*|"
    r"special business|general business|business items?|quasi-judicial(?: hearings?)?|workshop items?)"
    r"(?:\s*\(.{0,80}\))?\s*:?$", re.I)  # "PUBLIC HEARINGS (Public comments are limited to three minutes)" (Palm Springs)
# A paragraph that starts like this is a notice, never part of an item
NOTICE = re.compile(
    r"^(?:in accordance with|if (?:a|any) person|individuals with disabilities|persons? (?:with|needing|in need)|"
    r"note:|pursuant to (?:section|f\.?s\.?|florida)|any person|this agenda is provided|please (?:turn|note|silence)|"
    r"citizens (?:wishing|are encouraged)|clerk'?s note|civility:|special needs:|quasi-judicial hearings?:|"
    r"appeal of decision:|consent (?:agenda|calendar):|members of the public may|.*is committed to making our website|"
    r"attachments?:|the (?:city|town|county) (?:is|does) not|e-?mail the|leave a voicemail|if you wish to speak|"
    r"to (?:participate|speak|comment) (?:virtually|by phone|remotely)|you (?:must|are requested|are asked)|"
    r"both sides on an issue|during quasi-judicial)", re.I)
# A line anywhere that cites the appeal or disability notice ends the item it would otherwise run into
NOTICE_ANY = re.compile(r"286\.0105|286\.26|americans with disabilities|verbatim record|special accommodations?|"
                        r"record required to appeal|with respect to any matter considered", re.I)
PAGE_MARK = re.compile(r"^(?:page\s+\d+(?:\s+of\s+\d+)?|\d+\s+of\s+\d+|-\s*\d+\s*-|\d{1,3})$", re.I)
# The first lines of a page that is another document, in a packet
OTHER_DOC = re.compile(r"\bminutes\b|memorandum|staff report|agenda (?:item )?(?:report|summary|memo)|"
                       r"item report|request for (?:council|commission|board) action|exhibit\b|printout:", re.I)
_MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december")
DATE_RX = re.compile(rf"\b({_MONTHS})\s+(\d{{1,2}}),?\s+(\d{{4}})\b|\b(\d{{1,2}})/(\d{{1,2}})/(\d{{4}})\b", re.I)
SHORT = 15        # a file this long or shorter is all agenda
MAX_PAGES = 60    # a longer one is read only until another document starts (Escambia's agendas run to 34 pages)


def _norm(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def _caps(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) >= 0.85 * len(letters)


def _dates(text: str) -> set[str]:
    out = set()
    for m in DATE_RX.finditer(text):
        try:
            if m.group(1):
                mo = _MONTHS.split("|").index(m.group(1).lower()) + 1
                out.add(date(int(m.group(3)), mo, int(m.group(2))).isoformat())
            else:
                out.add(date(int(m.group(6)), int(m.group(4)), int(m.group(5))).isoformat())
        except ValueError:
            pass
    return out


def page_count(path: Path) -> int:
    out = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, timeout=60)
    m = re.search(r"^Pages:\s+(\d+)", out.stdout, re.M)
    return int(m.group(1)) if m else 0


def has_bookmarks(path: Path) -> bool:
    """Whether the PDF has an outline (bookmarks). Agenda packets do (agenda software bookmarks each item and its
    backup); a long plain agenda doesn't (Dec 1: every packet among 22 long files had them; Escambia's 34-page,
    Lee's 20-page and Nassau's 19-page agendas didn't). Read from the file's own catalog, without a PDF library."""
    return re.search(rb"/Outlines\s+\d+\s+0\s+R", path.read_bytes()) is not None


def read(path: Path, meeting_date: str) -> list[dict]:
    """The agenda's rows. In a file of more than SHORT pages, the agenda may be followed by its packet: it's read
    only until another document starts (agenda_pages).
    A shorter file is all agenda (items name other dates, "Minutes of September 24, 2026"; Wilton Manors)."""
    pages = pdf_pages(path)
    if page_count(path) <= SHORT:
        return parse(pages)
    return parse(agenda_pages(pages, meeting_date, packet=has_bookmarks(path)))


def pdf_pages(path: Path, last: int = MAX_PAGES) -> list[str]:
    """Each page's text, laid out (pdftotext -layout), up to `last` pages."""
    out = subprocess.run(["pdftotext", "-layout", "-l", str(last), str(path), "-"], capture_output=True, text=True,
                         timeout=300)
    return out.stdout.split("\f")[:last] if out.returncode == 0 else []


def agenda_pages(pages: list[str], meeting_date: str, packet: bool = False) -> list[str]:
    """In a packet, the pages that are the agenda: page 1, then each page until one is another document (a short
    line among its first lines names minutes, a memo or a staff report, or they hold a full date other than the
    meeting's) or holds no numbered item."""
    keep, seen_items = pages[:1], any(ITEM.match(_norm(x)) for x in pages[0].splitlines()) if pages else False
    for p in pages[1:]:
        lines = [_norm(x) for x in p.splitlines() if x.strip()]
        # "minutes", "memorandum" in a short heading line, not in "(Please Limit to 3 Minutes ...)" (Alachua)
        heads = [x for x in lines[:6] if len(x) <= 70 and not x.startswith("(") and not ITEM.match(x)
                 and not re.search(r"approv\w* (?:of )?(?:the )?minutes", x, re.I)]
        # another date counts only in a short header line ("Tuesday, November 12, 2025, at 7:00 PM": the minutes of
        # another meeting), not in an item's wording ("September 30, 2026"; Escambia)
        other_date = any(_dates(x) - {meeting_date} for x in lines[:3] if len(x) <= 50 and not ITEM.match(x))
        if not lines or any(OTHER_DOC.search(x) for x in heads) or other_date:
            break
        # an agenda's later pages carry its date or the word "agenda" at the top ("Regular City Council Agenda /
        # Tuesday, December 9, 2025 Page 2"); a statute or a contract in the packet doesn't (Indian Harbour Beach,
        # Highlands, Dec 1)
        if packet and seen_items and not (meeting_date in _dates(" ".join(lines[:4]))
                                          or re.search(r"\bagenda\b", " ".join(lines[:4]), re.I)):
            break
        has = any(ITEM.match(_norm(x)) or ITEM.match(x.strip()) for x in p.splitlines())
        if seen_items and not has:
            break
        if not seen_items and len(keep) >= 3:  # a cover and rules pages, but no agenda yet
            break
        seen_items = seen_items or has
        keep.append(p)
    return keep


def _running(pages: list[str]) -> set[str]:
    """Lines that repeat at the top or bottom of two or more pages: running headers and footers."""
    seen: dict[str, int] = {}
    for p in pages:
        lines = [_norm(x) for x in p.splitlines() if x.strip()]
        for x in set(lines[:3] + lines[-3:]):
            key = re.sub(r"\d+", "#", x)
            seen[key] = seen.get(key, 0) + 1
    # an item can open several pages the same way ("1. Resolution No. 2026-143R, a resolution of ..."; St. Cloud),
    # so a numbered line is never a running header, and a header repeats on at least half the pages
    need = max(2, (len(pages) + 1) // 2)
    return {k for k, n in seen.items() if n >= need and len(pages) >= 2 and not ITEM.match(k.replace("#", "1"))}


def _listy(text: str) -> bool:
    """A line that reads as one element of a list: it ends in ";", "; and", ", and" or "; or"."""
    return bool(re.search(r"(?:;|;\s*(?:and|or)|,\s*and)\s*$", text))


def _style(num: str, styles: list[str]) -> str:
    n = re.sub(r"\s*[-\u2013:]$", "", num.strip("()").rstrip(".)"))
    if n.startswith("Item"):
        return "itemno"
    if len(n) == 1 and not n.isalnum():
        return "bullet"
    if "." in n:
        return "sub"
    if n.isdigit():
        return "num"
    if re.fullmatch(r"[IVX]+", n) and (len(n) > 1 or "ROMAN" in styles or (n == "I" and "UP" not in styles)):
        return "ROMAN"
    if re.fullmatch(r"[ivx]+", n) and (len(n) > 1 or "roman" in styles or (n == "i" and "low" not in styles)):
        return "roman"
    if n.isupper():
        return "UP"
    return "low"


def parse(pages: list[str], rules: bool = True) -> list[dict]:
    """[{section, outline, level, title, is_section}] in agenda order. rules: skip a page of rules before the agenda;
    if that leaves no item, the agenda is read again without skipping."""
    running = _running(pages)
    rows: list[dict] = []
    styles: list[str] = []   # numbering styles in the order first seen: their index is the level
    section, cur, prev_blank, skipping, skipped, last, pending = "", None, True, False, False, None, ""
    for page in pages:
        prev_blank = True
        for raw in page.splitlines():
            line = _norm(raw)
            if not line:
                cur, prev_blank = None, True
                continue
            if PAGE_MARK.match(line) or re.sub(r"\d+", "#", line) in running:
                continue  # a running header can sit in the middle of an item that goes on over the page
            bare = re.sub(r"^\S{1,6}\s+", "", line) if ITEM.match(line) else line
            if skipping:
                if not (AGENDA_START.match(bare) or (HEADINGS.match(bare) and not RULES.search(bare))):
                    continue
                skipping, styles, section, cur = False, [], "", None
            elif (rules and len(line) <= 70 and RULES.search(bare) and not line.endswith(".")
                  and (_caps(bare) or ITEM.match(line) or bare.istitle() or HEADINGS.match(bare))):
                skipping, cur, skipped = True, None, True
                continue
            if pending:  # "6." alone on its line, its text on the next (Palm Springs)
                line, raw, pending = f"{pending} {line}", f"{pending} {raw.strip()}", ""
            elif re.fullmatch(r"\d{1,2}\.|[A-Z]\.", line):
                pending = line
                continue
            m = ITEM.match(line if not re.match(r"^\d{1,2}\s{2,}", raw.strip()) else raw.strip())
            if m and m.group("num").startswith("("):  # "(3) A county or municipality may ...": a quoted clause
                m = None
            if m and (NOTICE.match(m.group("text")) or (cur and not prev_blank and m.group("text")[:1].islower())):
                m = None  # "1) to Residential ..." inside an ordinance's wording goes on the item (Lake City)
            if m:
                text = _norm(m.group("text"))
                st = _style(m.group("num"), styles)
                if st not in styles:
                    styles.append(st)
                level = styles.index(st)
                if level == 0 and _caps(text) and len(text) <= 90:  # "4. ITEM FOR CONSIDERATION:", "1. CALL TO ORDER"
                    before, section, cur = section, text.rstrip(":").strip(), None
                    rows.append({"section": section, "outline": m.group("num"), "level": 0, "title": section,
                                 "is_section": True, "caps0": before})
                elif last and not _caps(text) and (
                        (ACTION_LIST.search(last["title"]) and (level > last["level"] or _listy(text)))
                        or (last.get("sub") is not None and (level == last["sub"] or _listy(text)))):
                    # "That the Board take the following action ...: A. Approve or deny ...; B. Accept ..." and
                    # "...to the following: 1. Health and Hope Clinic in the amount of $8,000; ..." are the item's own
                    # recommendation (Escambia), not more items
                    last["title"] = f'{last["title"]} {m.group("num")} {text}'
                    if last.get("sub") is None:
                        last["sub"] = level
                    cur, prev_blank = last, False
                    continue
                else:
                    cur = {"section": section, "outline": re.sub(r"\s*[-\u2013:]$", "", m.group("num")), "level": level,
                           "title": text, "is_section": False, "right": ""}
                    gap = re.search(r"\S(\s{6,})(\S)", raw.rstrip())
                    if gap and gap.start(2) > len(raw) * 0.35:  # a second column starts here; keep it apart
                        cur["col"] = gap.start(2)
                        cur["title"] = _norm(raw[raw.find(m.group("num")):gap.start(2)].replace(m.group("num"), "", 1))
                        cur["right"] = _norm(raw[gap.start(2):])
                    rows.append(cur)
                    last = cur
                prev_blank = False
                continue
            if NOTICE.match(line) or (NOTICE_ANY.search(line) and not ITEM.match(line)):
                cur, prev_blank = None, False
                continue
            lead = re.match(r"^([A-Z][A-Z0-9 &/,'.]{3,50}?)\s+[\u2013-]\s+\S", line)  # "CONSENT ITEMS – If any board ..."
            if lead and _caps(lead.group(1)) and not cur:
                line = lead.group(1)
            # a heading starts after a blank line or outside an item: "Public Forum held October 15, 2026" wrapped
            # inside an item that approves its minutes is the item's wording (Escambia)
            heading = len(line) <= 90 and (prev_blank or not cur) and (HEADINGS.match(line) or _caps(line))
            if heading and not (cur and not prev_blank and _caps(cur["title"][-40:]) and _caps(line)):
                section, cur, last = line.rstrip(":").strip(), None, None
                rows.append({"section": section, "outline": "", "level": 0, "title": section, "is_section": True})
            elif last and prev_blank and not cur and RECOMMEND.match(line):
                cur = last
                cur["title"] = (cur["title"] + " " + line).strip()
            elif not cur and not prev_blank and rows and "caps0" in rows[-1] and (_caps(line) or line.isdigit()):
                rows[-1]["title"] = rows[-1]["section"] = f'{rows[-1]["title"]} {line}'  # "...FISCAL YEAR 2025-" "2026"
                section = rows[-1]["title"]
            elif cur and not prev_blank:
                if cur.get("col"):
                    c = cur["col"]
                    left, right = raw[:c].strip(), raw[max(0, c - 3):].strip() if len(raw[:c].strip()) == 0 else raw[c:].strip()
                    cur["title"] = _norm(cur["title"] + " " + left)
                    cur["right"] = _norm(cur["right"] + " " + right)
                else:
                    cur["title"] = (cur["title"] + " " + line).strip()
            prev_blank = False
    # sections with nothing under them (letterheads, "THROUGH THESE DOORS ...", "CALL TO ORDER") are dropped,
    # except procedural ones CivicClerk itself lists as sections; items keep their wording whole
    for i, r in enumerate(rows):
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        if "caps0" in r:  # a numbered ALL-CAPS line is a heading only over deeper items ("2. TOURISM DISCUSSION": an item)
            r.pop("caps0")
            if not (nxt and not nxt["is_section"] and nxt["level"] > 0):
                # the section it belongs to: the last real heading, unless that was procedure or a public-comment
                # heading, which a numbered top-level entry ends ("4. PUBLIC PARTICIPATION" then "5. APPROVAL OF
                # MINUTES"; Holly Hill)
                prev = next((x for x in reversed(rows[:i]) if x["is_section"] and "caps0" not in x), None)
                before = prev["title"] if prev and not (PROCEDURAL.match(prev["title"]) or PUBLIC.match(prev["title"])
                                                        or PUBLIC_COMMENT_SECTION.match(prev["title"])) else ""
                r["is_section"], r["section"] = False, before
                for x in rows[i + 1:]:
                    if x["section"] != r["title"]:
                        break
                    x["section"] = before
        if (not r["is_section"] and r["level"] == 0 and len(r["title"]) <= 80 and nxt and not nxt["is_section"]
                and nxt["level"] > 0):  # "VII. Consent Agenda" over "1. Resolution ...": a heading
            r["is_section"] = True
            r["title"] = r["title"].rstrip(":").strip()
            for x in rows[i + 1:]:
                if x["level"] == 0:
                    break
                x["section"] = r["title"]
        if r.get("right"):
            r["title"] = f'{r["title"]}: {r["right"]}'
        r.pop("right", None), r.pop("col", None), r.pop("sub", None)
        r["title"] = NONE_SCHEDULED.sub("", r["title"]).strip()
        if not r["is_section"] and (PROCEDURAL.match(r["title"]) or PUBLIC.match(r["title"])):
            r["is_section"] = True
            for x in rows[i + 1:]:
                if x["is_section"] or x["level"] <= r["level"]:
                    break
                x["section"] = r["title"]
    # under a roll call or an invocation, a list of names (bullets, sub-items) isn't items
    rows = [r for r in rows if not (not r["is_section"] and PROCEDURAL.match(r["section"] or "")
                                    and (r["level"] > 0 or _style(r["outline"], []) == "bullet"))]
    for r in rows:  # a top-level item ends an item report or a law's text; what's deeper in it isn't items
        if not r["is_section"] and r["level"] == 0 and REPORT_HEAD.match(r["section"] or ""):
            r["section"] = ""
    rows = [r for r in rows if r["is_section"] or not REPORT_HEAD.match(r["section"] or "")]
    # nothing under a public-comment heading is emitted (the guardrail: residents who speak are never stored)
    rows = [r for r in rows if r["is_section"] or not PUBLIC.match(r["section"] or "")]
    out = []
    for i, r in enumerate(rows):
        if r["is_section"] and not any(not x["is_section"] for x in rows[i + 1:i + 2]):
            continue
        out.append(r)
    for r in out:
        r["title"] = r["title"][:3000]
    if skipped and not any(not r["is_section"] for r in out):
        return parse(pages, rules=False)
    if not any(not r["is_section"] for r in out):  # only headings ("PUBLIC INTERVIEW OF CANDIDATES"; DeLand): they're the items
        heads = [r for r in rows if r["is_section"] and not (PROCEDURAL.match(r["title"]) or PUBLIC.match(r["title"])
                                                            or RULES.search(r["title"]) or NOTICE.match(r["title"]))]
        for r in heads:
            r["is_section"], r["section"] = False, ""
        return heads
    return out


# Not the governing board's meeting, though the clerk filed it under the board's category (Dec 1: Wilton Manors'
# Finance Advisory Board, Fernandina Beach's Waterfront Advisory Board and an RFP evaluation committee, Zephyrhills'
# CRA, Lake County's community meeting, Lady Lake's tree raffle)
OTHER_BODY = re.compile(r"advisory|committee|\bCRA\b|redevelopment agency|community meeting|planning (?:and|&) zoning|"
                        r"zoning (?:board|commission)|board of adjustment|code enforcement|magistrate|\braffle\b|"
                        r"task force|pension|retirement|trust fund|library board|joint meeting|citizen of the year|"
                        r"evaluation", re.I)


def is_board_agenda(pages: list[str]) -> bool:
    """Whether an agenda is the governing board's: its title block (first six lines) names no other body. (The
    title block often doesn't name the board at all: Cocoa's "Agenda | City of Cocoa | Regular Meeting".)"""
    top = [_norm(x) for x in (pages[0] if pages else "").splitlines() if x.strip()][:6]
    return not any(OTHER_BODY.search(x) for x in top)


def items_for(tenant: str, meeting, path: Path, file_id: int, file_url: str) -> list[dict]:
    """Rows shaped like civicclerk.parse_agenda_items', marked as read from the agenda PDF."""
    rows = read(path, meeting.date)
    out = []
    for n, r in enumerate(rows, 1):
        h = hashlib.sha256(f"{r['outline']}|{r['title'][:200]}".encode()).hexdigest()[:8]
        out.append({
            "key": f"civicclerk:{tenant}:pdf:{meeting.event_id}:{n}:{h}",
            "item_id": 0,
            "event_id": meeting.event_id,
            "agenda_id": meeting.agenda_id,
            "date": meeting.date,
            "meeting": meeting.name,
            "category": meeting.category,
            "is_section": r["is_section"],
            "section": r["section"] if not r["is_section"] else r["title"],
            "outline": r["outline"],
            "level": r["level"],
            "item_number": "",
            "title": r["title"],
            "description": "",
            "fiscal_impact": "",
            "resolution_number": "",
            "ordinance_number": "",
            "attachments": [],
            "portal_url": meeting.portal_url,
            "from_pdf": {"file_id": file_id, "url": file_url, "reader": READER},
        })
    return out
