# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright 2026 Brock Graham and Open Civic Web contributors
"""The Money section, place first.

The user (Dec 1, 2026): "the money section could use some retooling. lot of info there, hard to digest. unable to
find the specific payments you mentioned in the guide", and, asked what Money should open with, "Pick a place,
then money". So:

  companies.html                      the front door: pick a city or county (grouped by county, in the organized
                                      style), then money actually paid, statewide lists, a company search
  money/<government>.html             one government: what it approved, the companies it approved the most for,
                                      and every decision to pay a company, grouped by company, year or month
  payments/<clerk>.html               one Clerk's payments: who was paid the most, the largest payments, and every
                                      payee, each linking to the company's page or, when no decision we read names
                                      it, to a page of its own payments
  payments/<clerk>/<payee>.html       those payees' own payments
  companies/all.html                  every company, searchable (moved off the front door, which it made 1.3 MB)

Approved is not paid: the pages keep saying which is which, and payments show only where a Clerk's records are read.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from . import organize
from .explain import dollars
from .jurisdictions import JURISDICTIONS
from .money import FLAGS, FLAG_ORDER, HOW, _e, _flag_tags, county_of, key, slug

TOP = 10


def _passed(x: dict) -> bool:
    return bool(x["row"]["facts"] and x["row"]["facts"].get("passed"))


def _stage(x: dict) -> str:
    f = x["row"]["facts"]
    return "passed" if f and f.get("passed") else "no" if f else "agenda"


def _county_label(g: str) -> str:
    return f"{county_of(g)} County"


def _size(v: float) -> tuple[str, str]:
    """A bucket for an amount: (label, sort value that orders biggest first under "desc")."""
    for floor, label in ((10_000_000, "$10 million or more"), (1_000_000, "$1 million to $10 million"),
                         (100_000, "$100,000 to $1 million"), (10_000, "$10,000 to $100,000"), (0.01, "Under $10,000")):
        if v >= floor:
            return label, f"{floor:015.2f}"
    return "No amount counted", "0"


def stats(companies: dict[str, dict]) -> dict[str, dict]:
    """government -> {total, n (decisions that passed), companies {key: approved}, look, first, last}."""
    out: dict[str, dict] = {}
    for k, c in companies.items():
        for x in c["paid"]:
            g = out.setdefault(x["county"], {"total": 0.0, "n": 0, "all": 0, "companies": defaultdict(float),
                                             "look": 0, "first": x["date"], "last": x["date"], "voted": False,
                                             "listed": 0.0, "listed_n": 0, "listed_by": defaultdict(float)})
            g["companies"][k] += 0
            g["listed_by"][k] += 0
            g["all"] += 1
            g["voted"] |= bool(x["row"]["facts"]) and x["row"]["facts"].get("passed") is not None
            if not x.get("repeat"):  # what the agendas listed, vote or not (for governments without votes)
                g["listed_n"] += 1
                if x["counted"]:
                    g["listed"] += x["amount"] or 0
                    g["listed_by"][k] += x["amount"] or 0
            g["look"] += bool(x["flags"])
            g["first"], g["last"] = min(g["first"], x["date"]), max(g["last"], x["date"])
            if _passed(x) and not x.get("repeat"):
                g["n"] += 1
                if x["counted"]:
                    g["total"] += x["amount"] or 0
                    g["companies"][k] += x["amount"] or 0
    return out


def _paid_summary(clerk: str, d: dict) -> dict:
    rows = d["payments"]
    by: dict[str, list[dict]] = defaultdict(list)
    for p in rows:
        by[p["vendor"]].append(p)
    return {"total": sum(p["amount"] for p in rows), "lines": len(rows), "payees": len(by),
            "first": min((p["paid"] for p in rows), default=""), "last": max((p["paid"] for p in rows), default=""),
            "by": by}


def _rank(entries: list[tuple[str, str]]) -> str:
    """[(name html, figure text)] as the numbered list Top companies uses."""
    return ('<ol class="rank">' + "".join(f'<li><p class="nm">{n}</p><p class="fig">{_e(f)}</p></li>' for n, f in entries)
            + "</ol>")


# --- one government ---------------------------------------------------------------------------------------------

def _decision_card(x: dict, name: str, href: str, depth: int, today: str, wording: bool = True) -> str:
    from .explain import explain
    from .people import cityify, long_date, outcome, record_link
    it, f = x["row"]["item"], x["row"]["facts"]
    j = JURISDICTIONS[x["county"]]
    up = "../" * depth
    how = outcome(f) if f else ("On an upcoming agenda" if x["date"] > today else "On the agenda; no vote recorded")
    if x["amount"]:
        amt = "For this company: " + dollars(x["amount"]) + (" (its share)" if x["shared"] else "") + (
            " (a decrease: not counted)" if x.get("decrease") else " (recorded again: counted once)" if x.get("repeat")
            else " (a close-out: not added again)" if not x["counted"] else "")
    else:
        amt = "Amount not stated for this company"
    head = explain(it.get("motion") or it["title"], it.get("matter_type") or "")["headline"]
    if j.get("govt") == "city":
        head = cityify(head, j.get("body_short", "Council") == "Council")
    head = head if len(head) <= 150 else head[:150].rsplit(" ", 1)[0].rstrip(",;:-–") + "…"
    full = re.sub(r"\s+", " ", (it.get("motion") or it["title"] or "")).strip()
    return (f'<p class="title"><a href="{href}">{_e(name)}</a></p>' + _flag_tags(x["flags"], depth)
            + f'<p class="headline">{_e(head)}</p>'
            + f'<p class="meta">{_e(amt)} · <a href="{up}meetings/{x["county"]}/{x["date"]}.html">{_e(long_date(x["date"]))}</a>'
            + f' · {_e(how)}</p>'
            + (f'<details class="more"><summary>Official wording</summary><p>{_e(full[:500])}{"…" if len(full) > 500 else ""}</p>'
               + record_link(it) + "</details>" if wording else ""))


def government_html(g: str, companies: dict[str, dict], slugs: dict[str, str], st: dict, paid: dict | None,
                    today: str) -> str:
    from . import site
    j = JURISDICTIONS[g]
    s = st.get(g)
    year_ago = (date.fromisoformat(today) - timedelta(days=365)).isoformat()
    pay_box = ""
    if paid:
        pay_box = (f'<section class="soon" aria-labelledby="paid-h"><h2 id="paid-h">Money actually paid</h2>'
                   f'<p>The Clerk\'s records show <mark>{_e(dollars(paid["total"]))}</mark> paid to {paid["payees"]:,} '
                   f'businesses in {paid["lines"]:,} payment lines, from {_e(site.long_date(paid["first"]))} to '
                   f'{_e(site.long_date(paid["last"]))}.</p><p><a href="../payments/{g}.html">See who was paid, and each '
                   f'payment</a></p></section>')
    if not s:
        body = f"""<h1>Money: {_e(j["name"])}</h1>
<p class="role">What the {_e(j["board"])} agreed to pay companies</p>
<p class="lede">None of the {_e(j["board"])}'s agenda items we've read names a company together with an amount.</p>
<p class="fair">Many agendas name the company only in attached documents, which we don't read for money yet.
<a href="../meetings/{g}.html">See the {_e(j["board"])}'s meetings</a>.</p>{pay_box}"""
        return site.page(f"Money: {j['name']}", body, 1, path=f"money/{g}.html", crumbs=[("Money", "companies.html")],
                         here=j["short"], description=f"Public money {j['name']} agreed to pay companies.")
    xs = sorted(((k, x) for k, c in companies.items() for x in c["paid"] if x["county"] == g),
                key=lambda kx: (kx[1]["date"], kx[1]["row"]["item"]["key"]), reverse=True)
    voted = s["voted"]
    totals = dict(s["companies"] if voted else s["listed_by"])
    top = sorted((kv for kv in totals.items() if kv[1] > 0), key=lambda kv: (-kv[1], companies[kv[0]]["name"].lower()))[:TOP]
    n_dec = defaultdict(int)
    for k, x in xs:
        if (_passed(x) or not voted) and not x.get("repeat"):
            n_dec[k] += 1
    word = "approved" if voted else "on the agendas"
    rank = _rank([(f'<a href="../companies/{slugs[k]}.html">{_e(companies[k]["name"])}</a>',
                   f"{dollars(v)} {word} in {n_dec[k]:,} {('decision' if n_dec[k] == 1 else 'decisions') if voted else ('item' if n_dec[k] == 1 else 'items')}")
                  for k, v in top])
    items = []
    for k, x in xs:
        c = companies[k]
        y, m = int(x["date"][:4]), int(x["date"][5:7])
        items.append(organize.Item(
            _decision_card(x, c["name"], f"../companies/{slugs[k]}.html", 1, today),
            {"company": (c["name"], f"{totals.get(k, 0):018.2f}"),
             "year": (str(y), str(y)), "month": (f"{date(y, m, 1):%B %Y}", x["date"][:7]),
             "size": _size(x["amount"] or 0)},
            {"show": "look" if x["flags"] else "", "stage": _stage(x)}, x["date"]))
    listing = organize.render(
        "money", items,
        [organize.Grouping("company", "Company (most approved first)" if voted else "Company (biggest first)", "desc"), organize.Grouping("year", "Year", "desc"),
         organize.Grouping("month", "Month", "desc"), organize.Grouping("size", "Size of the amount", "desc")],
        [organize.Filter("show", "Show", [("", "Every decision")] + ([("look", "Worth a second look")] if s["look"] else [])),
         organize.Filter("stage", "Where it stands", [("", "Any"), ("passed", "Passed"), ("agenda", "On the agenda"),
                                                      ("no", "Didn't pass or put off")]),
         organize.Filter("when", "When", [("", "Any time"), (f"span:{year_ago}:{today}", "Last 12 months"),
                                          (f"min:{today[:4]}-01-01", f"This year ({today[:4]})")])],
        level=3, noun=("decision", "decisions"), label="Arrange the decisions")
    since = site.long_date(s["first"])
    n_co = sum(1 for v in totals.values() if v > 0)
    if voted:
        lede = (f'<p class="lede">Since {_e(since)}, the {_e(j["board"])} approved <mark>{_e(dollars(s["total"]))}</mark> for '
                f'{n_co:,} companies and organizations in {s["n"]:,} decisions that named a company and an amount.</p>')
    else:  # Dec 1, 2026: "approved $0" was false for the governments whose votes we don't have
        lede = (f'<p class="lede">Since {_e(since)}, {s["listed_n"]:,} items on the {_e(j["board"])}\'s agendas named a '
                f'company with an amount, adding up to <mark>{_e(dollars(s["listed"]))}</mark> as listed, for {n_co:,} '
                f'companies and organizations.</p><p class="small">{_e(j["name"])} records its votes in its minutes, which '
                "we don't read yet, so we can't say which of these were approved. Each links to the official record.</p>")
    body = f"""<h1>Money: {_e(j["name"])}</h1>
<p class="role">What the {_e(j["board"])} agreed to pay companies</p>
{lede}
<p class="fair">{"These are amounts approved, usually a contract's ceiling, not money paid." if voted else
"These are amounts as the agendas list them, usually a contract's ceiling, not money paid."} They're read by fixed rules from
each agenda's wording, which can be misread; each decision links to the official record. Decisions whose agenda
doesn't name the company and the amount aren't counted. <a href="../companies.html#how">How this works</a>.</p>
{pay_box}
<h2 id="top">{"Approved the most" if voted else "Named the most on its agendas"}</h2>
{rank if top else '<p>No decision that passed named an amount.</p>' if voted else '<p>No item named an amount.</p>'}
<h2 id="decisions">{"Every decision to pay a company" if voted else "Every agenda item to pay a company"}</h2>
<p class="small">Grouped by company, biggest first. Open a group to read its decisions, newest first; choose another
grouping or narrow them down above the list.</p>
{listing}
<p class="small">Every decision, for every government, is also in <a href="../companies.csv">companies.csv</a> (spreadsheet).</p>
<script src="../organize.js" defer></script>"""
    return site.page(f"Money: {j['name']}", body, 1, path=f"money/{g}.html", crumbs=[("Money", "companies.html")],
                     here=j["short"],
                     description=(f"{dollars(s['total'])} {j['name']} approved for companies in {s['n']:,} decisions, "
                                  "each with its vote and official record."),
                     jsonld=[{"@type": "CollectionPage", "name": f"Money: {j['name']}"}])


# --- one Clerk's payments ---------------------------------------------------------------------------------------

def payee_targets(clerk: str, summary: dict, companies: dict[str, dict], slugs: dict[str, str]) -> dict[str, tuple[str, bool]]:
    """payee name -> (path from the site root, matched to a company page). A payee is matched the way company pages
    are (the money tracker's name key, and a decision by this government); the rest get a page of their own."""
    out, used = {}, defaultdict(int)
    for v in sorted(summary["by"]):
        k = key(v)
        if k in companies and clerk in companies[k]["governments"]:
            out[v] = (f"companies/{slugs[k]}.html#pay-{clerk}", True)
        else:
            s = slug(v) or "payee"
            used[s] += 1
            out[v] = (f"payments/{clerk}/{s if used[s] == 1 else f'{s}-{used[s]}'}.html", False)
    return out


def _source(p: dict, regs: dict, agenda: bool, up: str) -> str:
    from . import site
    r = regs.get(p["register"], {})
    if not r.get("url"):
        return ""
    if agenda:
        return f'<a href="{_e(r["url"])}">list filed with the {_e(site.long_date(r.get("meeting_date", "")))} agenda</a> (PDF)'
    return f'<a href="{_e(r["url"])}#page={p["page"]}">register, week through {_e(site.long_date(r.get("week", "")))}</a> (PDF)'


def payments_html(clerk: str, d: dict, summary: dict, targets: dict[str, tuple[str, bool]], today: str) -> str:
    from . import payments, site
    c = payments.CLERKS[clerk]
    agenda = c.get("kind") == "agenda"
    gov = JURISDICTIONS[clerk]["short"] if clerk in JURISDICTIONS else clerk
    regs = d["registers"]
    live = [r for r in regs.values() if not r.get("duplicate_of") and r.get("lines", 1)]
    unread = [r for r in regs.values() if not r.get("duplicate_of") and not r.get("lines", 1)]
    if agenda:
        held = (f"the {len(live)} payment lists the Clerk filed with the County Commission's agendas"
                + (f"; {len(unread)} newer {'list uses' if len(unread) == 1 else 'lists use'} a layout we don't read yet"
                   if unread else ""))
    else:
        held = f"the Clerk's weekly payment registers ({len(live)} weeks; the Clerk keeps {c['kept_online']} online)"
    by = summary["by"]
    tot = {v: sum(p["amount"] for p in ps) for v, ps in by.items()}
    top = sorted(tot, key=lambda v: (-tot[v], v))[:TOP]

    def link(v: str) -> str:
        return f'<a href="../{targets[v][0]}">{_e(v)}</a>'
    rank = _rank([(link(v), f"{dollars(tot[v])} in {len(by[v]):,} {'payment' if len(by[v]) == 1 else 'payments'}")
                  for v in top])
    big = sorted(d["payments"], key=lambda p: (-p["amount"], p["paid"]))[:TOP]
    big_rows = "".join(
        f'<tr><td>{link(p["vendor"])}</td><td class="num">{_e(payments._money(p["amount"]))}</td>'
        f'<td>{_e(site.long_date(p["paid"]))}</td><td>{_source(p, regs, agenda, "../")}</td></tr>' for p in big)
    items = []
    for v in sorted(by, key=lambda v: -tot[v]):
        ps = by[v]
        first, last = min(p["paid"] for p in ps), max(p["paid"] for p in ps)
        when = site.long_date(last) if first == last else f"{site.long_date(first)} to {site.long_date(last)}"
        matched = targets[v][1]
        letter = (re.sub(r"[^A-Za-z0-9]", "", v)[:1] or "#").upper()
        letter = letter if letter.isalpha() else "0–9"
        items.append(organize.Item(
            f'<p class="title">{link(v)}</p><p class="meta">{_e(dollars(tot[v]))} in {len(ps):,} '
            f'{"payment" if len(ps) == 1 else "payments"} · {_e(when)}'
            + (" · also named in agenda decisions" if matched else "") + "</p>",
            {"size": _size(tot[v]), "letter": (letter, letter),
             "last": (f"{date(int(last[:4]), int(last[5:7]), 1):%B %Y}", last[:7])},
            {"match": "yes" if matched else "no"}, last))
    listing = organize.render(
        "payees", items,
        [organize.Grouping("size", "Total paid", "desc"), organize.Grouping("letter", "First letter", "asc"),
         organize.Grouping("last", "Month last paid", "desc")],
        [organize.Filter("match", "Show", [("", "Every business paid"), ("yes", "Also named in agenda decisions"),
                                           ("no", "Not named in a decision we read")])],
        level=3, noun=("business", "businesses"), label="Arrange the businesses paid")
    n_match = sum(1 for v in by if targets[v][1])
    body = f"""<h1>Payments: {_e(gov)} County</h1>
<p class="role">Money the {_e(c["name"])} recorded as actually paid</p>
<p class="lede">From {_e(site.long_date(summary["first"]))} to {_e(site.long_date(summary["last"]))}, the Clerk recorded
<mark>{_e(dollars(summary["total"]))}</mark> paid to {summary["payees"]:,} businesses in {summary["lines"]:,} payment lines.</p>
<p class="fair">Read from {_e(held)}. Only payees whose names end in Inc., LLC, Corp. and the like are kept; payments to
people, lines paid on a person's behalf, and anything the Clerk blacked out are left out. A payment here is money
sent, not a board's approval; the lists don't say which decision a payment belongs to. {n_match:,} of these businesses
are also named in an agenda decision we read, and their pages show both. No payment here doesn't mean none was made.
<a href="../companies.html#how">How this works</a>.</p>
<p><a href="../money/{clerk}.html">What the County Commission approved</a> · <a href="{clerk}.csv">Every payment line (spreadsheet)</a></p>
<h2 id="most">Paid the most</h2>
{rank}
<h2 id="largest">Largest single payments</h2>
<div class="scroll" role="region" aria-labelledby="cap-big" tabindex="0"><table class="data">
<caption id="cap-big">The {TOP} largest payment lines</caption>
<thead><tr><th scope="col">Paid to</th><th scope="col">Amount</th><th scope="col">Paid</th><th scope="col">Source</th></tr></thead>
<tbody>{big_rows}</tbody></table></div>
<h2 id="all">Every business paid</h2>
<p class="small">Grouped by how much each was paid. Open a group, then a business, to see each payment.</p>
{listing}
<script src="../organize.js" defer></script>"""
    return site.page(f"Payments: {gov} County", body, 1, path=f"payments/{clerk}.html", crumbs=[("Money", "companies.html")],
                     here=f"{gov} payments",
                     description=(f"{dollars(summary['total'])} the {c['name']} recorded as paid to {summary['payees']:,} "
                                  "businesses, with each payment and its source."),
                     jsonld=[{"@type": "CollectionPage", "name": f"Payments: {gov} County"}])


def payee_html(clerk: str, name: str, path: str, rows: list[dict], registers: dict) -> str:
    from . import payments, site
    gov = JURISDICTIONS[clerk]["short"] if clerk in JURISDICTIONS else clerk
    rows = sorted(rows, key=lambda p: (p["paid"], p["check"], p.get("invoice", "")), reverse=True)
    body = f"""<h1>{_e(name)}</h1>
<p class="role">Payments {_e(gov)} County's Clerk recorded</p>
<p class="small">No agenda decision we've read names this business by this name, so there's no approval to set these
payments beside. <a href="../{clerk}.html">Every business {_e(gov)} County paid</a>.</p>
""" + payments.section_html(clerk, name, rows, registers, [], 2, alone=True)
    return site.page(f"{name}: payments, {gov} County", body, 2, path=path,
                     crumbs=[("Money", "companies.html"), (f"{gov} payments", f"payments/{clerk}.html")], here=name,
                     description=f"Payments the {payments.CLERKS[clerk]['name']} recorded to {name}.")


# --- the front door ---------------------------------------------------------------------------------------------

def index_html(companies: dict[str, dict], slugs: dict[str, str], st: dict, paid: dict[str, dict],
               collected: set[str]) -> str:
    from . import site
    total = sum(c["approved_total"] for c in companies.values())
    places = []
    for g in sorted(collected | set(st), key=lambda g: JURISDICTIONS[g]["name"]):
        j, s = JURISDICTIONS[g], st.get(g)
        if s and s["voted"]:
            bits = [f"{dollars(s['total'])} approved in {s['n']:,} {'decision' if s['n'] == 1 else 'decisions'}"]
        elif s:
            bits = [f"{dollars(s['listed'])} on its agendas in {s['listed_n']:,} {'item' if s['listed_n'] == 1 else 'items'} (votes not read)"]
        else:
            bits = ["No agenda item naming a company and amount yet"]
        if g in paid:
            bits.append(f"{dollars(paid[g]['total'])} in payments recorded")
        kind = "county" if j.get("govt") == "county" else "city"
        places.append(organize.Item(
            f'<p class="title"><a href="money/{g}.html">{_e(j["name"])}</a></p><p class="meta">{_e(" · ".join(bits))}</p>',
            {"county": (_county_label(g), county_of(g)), "size": _size((s["total"] if s["voted"] else s["listed"]) if s else 0),
             "kind": ("County commissions" if kind == "county" else "Cities, towns and villages",) * 2},
            {"has": " ".join(x for x in ("money" if s and s["listed_n"] else "", "paid" if g in paid else "") if x)}))
    listing = organize.render(
        "place-list", places,
        [organize.Grouping("county", "County", "asc"), organize.Grouping("size", "Amount (approved, or listed where votes aren't read)", "desc"),
         organize.Grouping("kind", "County or city", "asc")],
        [organize.Filter("has", "Show", [("", "Every government we follow"), ("money", "With money on its agendas"),
                                         ("paid", "With payment records")])],
        level=3, noun=("government", "governments"), label="Find your government")
    paid_cards = "".join(
        f'<li><p class="title"><a href="payments/{g}.html">{_e(JURISDICTIONS[g]["short"])} County</a></p>'
        f'<p class="meta">{_e(dollars(p["total"]))} to {p["payees"]:,} businesses · {_e(site.long_date(p["first"]))} to '
        f'{_e(site.long_date(p["last"]))}</p></li>'
        for g, p in sorted(paid.items(), key=lambda kv: JURISDICTIONS[kv[0]]["short"]))
    flagged = sorted((dict(x, company=companies[k]["name"], ck=k) for k in companies for x in companies[k]["paid"] if x["flags"]),
                     key=lambda x: (x["date"], x["row"]["item"]["key"]), reverse=True)
    seen, recent = set(), []
    for x in flagged:  # one entry per decision, even when it names several companies
        if x["row"]["item"]["key"] not in seen:
            seen.add(x["row"]["item"]["key"])
            recent.append(x)
    counts = {f: sum(1 for x in recent if f in x["flags"]) for f in FLAG_ORDER}
    from .money import decision_html
    flag_dl = "".join(f"<dt>{_e(t)}</dt><dd>{_e(dd)}</dd>" for t, dd in FLAGS.values())
    body = f"""<h1>Money</h1>
<p class="role">What our local governments agreed to pay companies, and what they paid</p>
<p class="lede">The governments we follow approved <mark>{_e(dollars(total))}</mark> for {len(companies):,} companies
and organizations. Three county Clerks' records also show what was actually paid.</p>
<p class="fair">An approval is permission to spend up to an amount; a payment is money sent. Amounts are read by fixed
rules from the official wording, which can be misread, and each one links to its source. <a href="#how">How this works</a>.</p>
<h2 id="places">Pick your city or county</h2>
<p class="small">Grouped by county. Open a county, then pick a government to see what it approved, who it approved the
most for, and every decision.</p>
{listing}
<h2 id="paid">Money actually paid</h2>
<p>Where a county Clerk publishes its payments in a form we can read, every payment to a business is listed, with
who was paid the most and the largest payments.</p>
<ol class="cards">{paid_cards}</ol>
<h2 id="statewide">Across Florida</h2>
<ul class="links">
<li><a href="top-companies.html">Top companies</a>: the ten with the most money approved and the ten with the most
contracts, statewide or for one county or city.</li>
<li><a href="companies/all.html">Every company</a>, by amount approved, with a search.</li>
<li><a href="companies.csv">Every decision as a spreadsheet</a> (companies.csv).</li>
</ul>
<h2 id="all">Find a company</h2>
<form class="search" role="search" action="companies/all.html" method="get"><label for="cq">Company name</label>
<div class="row"><input type="search" id="cq" name="q" autocomplete="off" placeholder="for example: construction">
<button type="submit" class="btn">Search</button></div></form>
<h2 id="look">Worth a second look</h2>
<p>{" · ".join(f"{_e(FLAGS[f][0])}: {counts[f]:,}" for f in FLAG_ORDER if counts[f])}. Newest first; none of these means
anything improper happened. Each government's page can show only these, under "Show".</p>
<ol class="decisions">{''.join(decision_html(x, 0, x["company"], f"companies/{slugs[x['ck']]}.html") for x in recent[:3])}</ol>
<p><a href="companies/second-look.html">All {len(recent):,} decisions worth a second look</a>, grouped by kind,
county, government or month.</p>
{HOW.format(flags=flag_dl, repo=site.REPO)}
<script src="organize.js" defer></script>"""
    return site.page("Money", body, 0, path="companies.html",
                     description=(f"Public money Florida city and county governments agreed to pay {len(companies):,} "
                                  "companies, and what three county Clerks recorded as paid, by place."),
                     jsonld=[{"@type": "CollectionPage", "name": "Money"}])


def second_look_html(companies: dict[str, dict], slugs: dict[str, str], today: str) -> str:
    """Every decision worth a second look, in the organized style (it used to be a folded list on the front door)."""
    from . import site
    seen, items = set(), []
    year_ago = (date.fromisoformat(today) - timedelta(days=365)).isoformat()
    xs = sorted(((k, x) for k in companies for x in companies[k]["paid"] if x["flags"]),
                key=lambda kx: (kx[1]["date"], kx[1]["row"]["item"]["key"]), reverse=True)
    for k, x in xs:
        if x["row"]["item"]["key"] in seen:  # one entry per decision, even when it names several companies
            continue
        seen.add(x["row"]["item"]["key"])
        j = JURISDICTIONS[x["county"]]
        y, m = int(x["date"][:4]), int(x["date"][5:7])
        first = FLAGS[x["flags"][0]][0]
        items.append(organize.Item(
            _decision_card(x, companies[k]["name"], f"{slugs[k]}.html", 1, today, wording=False)
            .replace('<p class="meta">', f'<p class="meta">{_e(j["short"])} · ', 1),
            {"flag": (first, first), "county": (_county_label(x["county"]), county_of(x["county"])),
             "government": (j["name"], j["short"]), "month": (f"{date(y, m, 1):%B %Y}", x["date"][:7])},
            {"flag": " ".join(x["flags"]), "stage": _stage(x)}, x["date"]))
    listing = organize.render(
        "look", items,
        [organize.Grouping("flag", "Kind"), organize.Grouping("county", "County", "asc"),
         organize.Grouping("government", "City or county government", "asc"), organize.Grouping("month", "Month", "desc")],
        [organize.Filter("flag", "Show", [("", "Every kind")] + [(f, FLAGS[f][0]) for f in FLAG_ORDER]),
         organize.Filter("stage", "Where it stands", [("", "Any"), ("passed", "Passed"), ("agenda", "On the agenda"),
                                                      ("no", "Didn't pass or put off")]),
         organize.Filter("when", "When", [("", "Any time"), (f"span:{year_ago}:{today}", "Last 12 months")])],
        level=2, noun=("decision", "decisions"), label="Arrange the decisions")
    flag_dl = "".join(f"<dt>{_e(t)}</dt><dd>{_e(dd)}</dd>" for t, dd in FLAGS.values())
    body = f"""<h1>Worth a second look</h1>
<p class="role">Decisions to pay a company that people most often want to read closely</p>
<p class="lede"><mark>{len(items):,} decisions</mark> carry at least one of these tags.</p>
<p class="fair">The tags state plain facts from the official record. <strong>None of them means anything improper
happened</strong>, and none of them is about a person. <a href="../companies.html#how">How this works</a>.</p>
<dl>{flag_dl}</dl>
<p class="small">Each decision's official wording and record are on its company's page.</p>
{listing}
<script src="../organize.js" defer></script>"""
    return site.page("Worth a second look", body, 1, path="companies/second-look.html", crumbs=[("Money", "companies.html")],
                     description=f"{len(items):,} decisions to pay a company marked worth a second look: no-bid purchases, "
                                 "money added to contracts and more.")


def all_html(companies: dict[str, dict], slugs: dict[str, str]) -> str:
    """Every company, searchable: the list that used to fill the front door. ?q= and ?gov= preset the search."""
    from . import site
    ranked = sorted(companies, key=lambda k: (-companies[k]["approved_total"], companies[k]["name"].lower()))
    rows = []
    for k in ranked:
        c = companies[k]
        n_flags = sum(1 for x in c["paid"] for _ in x["flags"])
        rows.append(
            f'<li data-name="{_e(c["name"].lower())}" data-gov="{_e(" ".join(c["governments"]))}"><p class="title">'
            f'<a href="{slugs[k]}.html">{_e(c["name"])}</a></p>'
            f'<p>{_e(dollars(c["approved_total"]) if c["approved_total"] else "No amount counted")} approved in '
            f'{c["approved_n"]:,} {"decision" if c["approved_n"] == 1 else "decisions"} · '
            f'{_e(", ".join(JURISDICTIONS[g]["short"] for g in c["governments"]))} · latest {_e(site.long_date(c["latest"]))}'
            + (f' · <span class="hl">{n_flags} worth a second look</span>' if n_flags else "") + "</p></li>")
    govs = sorted({g for c in companies.values() for g in c["governments"]}, key=lambda g: JURISDICTIONS[g]["board"])
    gov_options = "".join(f'<option value="{_e(g)}">{_e(JURISDICTIONS[g]["board"])}</option>' for g in govs)
    body = f"""<h1>Every company</h1>
<p class="role">Companies and organizations our local governments agreed to pay, by amount approved</p>
<p class="fair">Amounts approved, not money paid. <a href="../companies.html#how">How this works</a>.</p>
<form class="search" role="search" onsubmit="return false"><label for="cq">Find a company</label>
<div class="row"><input type="search" id="cq" autocomplete="off" placeholder="for example: construction"></div>
<label for="cg">Paid by</label>
<div class="row"><select id="cg"><option value="">Every government</option>{gov_options}</select></div></form>
<p class="small" id="ccount" role="status"></p>
<ol class="records" id="clist">{''.join(rows)}</ol>
<script>
(function () {{
  var q = document.getElementById('cq'), g = document.getElementById('cg'), n = document.getElementById('ccount');
  var p = new URLSearchParams(location.search);
  if (p.get('q')) q.value = p.get('q');
  if (p.get('gov') && Array.prototype.some.call(g.options, function (o) {{ return o.value === p.get('gov'); }})) g.value = p.get('gov');
  function show() {{
    var text = q.value.trim().toLowerCase(), gov = g.value, shown = 0;
    document.querySelectorAll('#clist > li').forEach(function (li) {{
      var hide = (text && li.getAttribute('data-name').indexOf(text) < 0) ||
                 (gov && (' ' + li.getAttribute('data-gov') + ' ').indexOf(' ' + gov + ' ') < 0);
      li.hidden = hide;
      if (!hide) shown++;
    }});
    n.textContent = (text || gov) ? shown + (shown === 1 ? ' company' : ' companies') + ' shown' : '';
  }}
  q.addEventListener('input', show);
  g.addEventListener('change', show);
  show();
}})();
</script>"""
    return site.page("Every company", body, 1, path="companies/all.html", crumbs=[("Money", "companies.html")],
                     description=f"Every one of {len(companies):,} companies Florida local governments agreed to pay, searchable.")


def write(companies: dict[str, dict], slugs: dict[str, str], pay_data: dict, out: Path, collected: set[str],
          today: str) -> dict:
    st = stats(companies)
    paid = {cl: _paid_summary(cl, d) for cl, d in pay_data.items() if d["payments"]}
    (out / "money").mkdir(parents=True, exist_ok=True)
    (out / "companies").mkdir(parents=True, exist_ok=True)
    govs = sorted(collected | set(st))
    for g in govs:
        (out / "money" / f"{g}.html").write_text(
            government_html(g, companies, slugs, st, paid.get(g), today), "utf-8")
    payee_pages = 0
    for cl, summary in paid.items():
        targets = payee_targets(cl, summary, companies, slugs)
        (out / "payments").mkdir(parents=True, exist_ok=True)
        (out / "payments" / f"{cl}.html").write_text(payments_html(cl, pay_data[cl], summary, targets, today), "utf-8")
        (out / "payments" / cl).mkdir(parents=True, exist_ok=True)
        for v, (path, matched) in targets.items():
            if not matched:
                (out / path).write_text(payee_html(cl, v, path, summary["by"][v], pay_data[cl]["registers"]), "utf-8")
                payee_pages += 1
    (out / "companies.html").write_text(index_html(companies, slugs, st, paid, collected), "utf-8")
    (out / "companies" / "all.html").write_text(all_html(companies, slugs), "utf-8")
    (out / "companies" / "second-look.html").write_text(second_look_html(companies, slugs, today), "utf-8")
    return {"government_pages": len(govs), "payment_pages": len(paid), "payee_pages": payee_pages}
