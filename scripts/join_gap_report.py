"""Join-gap report: who filled in the join form but is not in the Slack workspace.

Runs on GitHub Actions (Tue and Thu). Reads HubSpot contacts whose first or most recent
conversion was the Slack registration form, reads Slack's live roster, matches them,
rewrites the "Join gaps" tab of the Community intro outreach tracker, and sends James a
Slack DM from the LPC Member Sync bot.

It also keeps the member tab in step with Slack. This is the only job that can see the
whole workspace: the Claude connector cannot list members, so every other job rebuilds
the roster from people who happened to post, and quietly loses anyone who joins and says
nothing. Here the write-back appends a row for each member with no row, and reports
anyone whose row no longer matches a live account. It appends only. It never edits or
deletes a row that already exists, and it never sets Status, because whether James knows
somebody is a judgement no script can make.

Three tabs, three rules:
  "Join gaps"  rewritten every run, except the "Asked again on" column, which is James's.
  the member tab  appended to only, and only when its header row matches MEMBER_HEADERS.
  "Aliases"  read, never written: James's confirmed form-address to Slack-ID pairs.
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.parse
import urllib.request

SHEET = "1-EM01DJqlgs81bvGDj6v_wifJLb5t_oxkGlTabvmwRI"
TAB = "Join gaps"
ALIAS_TAB = "Aliases"

# The member tab's sheetId, which is the gid in its URL. A tab keeps this through a
# rename and a reorder, so it is the tab's real name. Identity comes from here;
# MEMBER_HEADERS below is only the safety check on the columns. Finding the tab by
# its headers alone meant that editing one header word hid the tab from all three
# jobs at once, when what you actually want is to be told which header moved.
MEMBER_SHEET_ID = 408674940

# The member tab contract.
#
# Two Claude routines and this script all read the member tab by column letter, so a
# column that moves corrupts whatever writes next. That has happened twice. The tab is
# therefore found by matching this header row exactly, never by name or position: a
# renamed or reordered tab is still found, and a moved, renamed or inserted column
# matches nothing, which skips the roster write-back and says so instead of writing
# into the wrong cells.
MEMBER_HEADERS = [
    "Name", "Email", "Slack ID", "Status", "In HubSpot", "Activity (from Hubspot)",
    "DM sent (from James)", "Replied", "Booked", "Notes", "Joined (Slack)",
    "Form submitted", "Last checked",
]
SHEET_URL = "https://docs.google.com/spreadsheets/d/%s/edit" % SHEET
JOIN_LINK = "https://join.slack.com/t/ai-forum-jlx/shared_invite/zt-3sdyvrhlh-yixcZKLVzqgq_CuO7z72YQ"
JAMES_SLACK_ID = "U0A304MAKQW"
WAIT_DAYS = 7  # under this, the person is still "new", not a gap

# Test submissions and JLX staff. Lowercase emails.
# James's own addresses are public anyway; everyone else's live in the repo secret
# LPC_EXCLUDE_EMAILS (comma-separated), because this repo is public.
EXCLUDE = {"snorkeljammer@gmail.com", "info@jamesaltman.com"} | {
    e.strip().lower() for e in os.environ.get("LPC_EXCLUDE_EMAILS", "").split(",") if e.strip()
}

DRY = os.environ.get("DRY_RUN", "false").lower() == "true"
NOW = dt.datetime.now(dt.timezone.utc)


def http(url, token, data=None, method=None):
    headers = {"Authorization": "Bearer " + token}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    return json.load(urllib.request.urlopen(req))


# ---------- HubSpot ----------
def hubspot_submitters():
    tok = os.environ["HUBSPOT_TOKEN"]
    props = ["firstname", "lastname", "email", "first_conversion_event_name",
             "first_conversion_date", "recent_conversion_event_name", "recent_conversion_date"]
    groups = [
        {"filters": [{"propertyName": "recent_conversion_event_name",
                      "operator": "CONTAINS_TOKEN", "value": "Registration"}]},
        {"filters": [{"propertyName": "first_conversion_event_name",
                      "operator": "CONTAINS_TOKEN", "value": "Registration"}]},
    ]
    out, after = {}, None
    while True:
        payload = {"filterGroups": groups, "properties": props, "limit": 100}
        if after:
            payload["after"] = after
        d = http("https://api.hubapi.com/crm/v3/objects/contacts/search", tok, payload, "POST")
        for r in d.get("results", []):
            p = r["properties"]
            email = (p.get("email") or "").strip().lower()
            if not email or email in EXCLUDE:
                continue
            # Date of the registration submission: whichever conversion was the form.
            when = None
            for k in ("recent", "first"):
                if "Slack Registration" in (p.get(k + "_conversion_event_name") or ""):
                    when = p.get(k + "_conversion_date")
                    break
            if not when:
                continue
            name = ("%s %s" % (p.get("firstname") or "", p.get("lastname") or "")).strip()
            out[email] = {"id": r["id"], "name": name or email, "email": email,
                          "submitted": dt.datetime.fromisoformat(when.replace("Z", "+00:00"))}
        after = d.get("paging", {}).get("next", {}).get("after")
        if not after:
            break
    return list(out.values())


# ---------- Slack ----------
def slack(method, **q):
    tok = os.environ["SLACK_BOT_TOKEN"]
    url = "https://slack.com/api/" + method
    if q:
        url += "?" + urllib.parse.urlencode(q)
    return http(url, tok)


def slack_roster():
    cur, people = None, []
    while True:
        q = {"limit": 200}
        if cur:
            q["cursor"] = cur
        d = slack("users.list", **q)
        if not d.get("ok"):
            sys.exit("users.list failed: %s" % d.get("error"))
        for u in d["members"]:
            if u.get("is_bot") or u.get("deleted") or u.get("id") == "USLACKBOT":
                continue
            p = u.get("profile", {})
            people.append({"id": u["id"], "email": p.get("email") or "",
                           "names": [p.get("real_name") or "", p.get("display_name") or ""]})
        cur = d.get("response_metadata", {}).get("next_cursor")
        if not cur:
            break
    if len(people) < 100:
        sys.exit("Implausible roster size %d, refusing to report" % len(people))
    return people


def norm_email(e):
    u, _, d = e.lower().strip().partition("@")
    u = u.split("+")[0]
    if d in ("gmail.com", "googlemail.com"):
        u = u.replace(".", "")
    return u + "@" + d


def tokens(s):
    return re.sub(r"[^a-z ]", " ", s.lower()).split()


def find_in_slack(sub, by_email, by_id, roster, aliases):
    hit = by_email.get(norm_email(sub["email"]))
    if hit:
        return hit, "email"
    # James has confirmed this person signs up on one address and chats on another.
    alias = aliases.get(norm_email(sub["email"]))
    if alias and alias in by_id:
        return by_id[alias], "alias"
    # Tight name fallback: first AND last token must both match exactly.
    # A substring match once paired "Shanti Lall" with "Emily Lallier".
    # It is deliberately strict, so it misses "AJ Vega" against "A.J. Vega". Those
    # near misses come back as suggestions in candidate_pairs rather than as matches.
    t = tokens(sub["name"])
    if len(t) >= 2:
        for p in roster:
            for n in p["names"]:
                pt = tokens(n)
                if len(pt) >= 2 and pt[0] == t[0] and pt[-1] == t[-1]:
                    return p, "name"
    return None, None


def person_name(p):
    return next((n.strip() for n in p["names"] if n and n.strip()), "") or p["email"]


def candidate_pairs(gaps, roster, claimed):
    """Form submitters nobody could place, beside Slack members nobody has claimed.

    A suggestion for James to confirm, never an automatic match. Two people were listed
    as having never joined on 10 Dec 2026 while posting in Slack that week, because their
    form address and their Slack address differ and the name fallback above is strict.
    """
    free = [p for p in roster if p["id"] not in claimed]
    out = []
    for s in gaps:
        st = {t for t in tokens(s["name"]) if len(t) >= 4}
        surname = (tokens(s["name"]) or [""])[-1]
        local = norm_email(s["email"]).split("@")[0]
        for p in free:
            pt = {t for n in p["names"] if n for t in tokens(n) if len(t) >= 4}
            shared = st & pt
            if len(shared) >= 2:
                why = "two name words match: " + ", ".join(sorted(shared))
            elif len(surname) >= 4 and surname in pt:
                why = "surname matches: " + surname
            elif local and p["email"] and local == norm_email(p["email"]).split("@")[0]:
                why = "same name before the @"
            else:
                continue
            out.append((s, p, why))
    return out


# ---------- Google Sheets ----------
def sheets():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    info = json.loads(os.environ["GOOGLE_SA_JSON"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    return build("sheets", "v4", credentials=creds, cache_discovery=False)


def ensure_tab(svc):
    meta = svc.spreadsheets().get(spreadsheetId=SHEET, fields="sheets.properties").execute()
    for s in meta["sheets"]:
        if s["properties"]["title"] == TAB:
            return s["properties"]["sheetId"]
    r = svc.spreadsheets().batchUpdate(spreadsheetId=SHEET, body={"requests": [
        {"addSheet": {"properties": {"title": TAB, "gridProperties": {"frozenRowCount": 0}}}}]}).execute()
    return r["replies"][0]["addSheet"]["properties"]["sheetId"]


def sheet_titles(svc):
    meta = svc.spreadsheets().get(spreadsheetId=SHEET, fields="sheets.properties").execute()
    return [sh["properties"]["title"] for sh in meta["sheets"]]


def find_member_tab(svc):
    """The member tab by gid, then its header row checked.

    Returns (title, problem). A title with problem None is safe to write to. A problem
    is a sentence naming what is wrong, and means write nothing to it.
    """
    meta = svc.spreadsheets().get(spreadsheetId=SHEET, fields="sheets.properties").execute()
    title = None
    for sh in meta["sheets"]:
        if sh["properties"]["sheetId"] == MEMBER_SHEET_ID:
            title = sh["properties"]["title"]
            break
    if title is None:
        return None, ("No tab with gid %d. The member tab was deleted, or this is the "
                      "wrong spreadsheet." % MEMBER_SHEET_ID)
    rows = svc.spreadsheets().values().get(
        spreadsheetId=SHEET, range="'%s'!A1:M1" % title).execute().get("values", [])
    head = [c.strip() for c in rows[0]] if rows else []
    if head == MEMBER_HEADERS:
        return title, None
    diffs = []
    for i in range(max(len(head), len(MEMBER_HEADERS))):
        want = MEMBER_HEADERS[i] if i < len(MEMBER_HEADERS) else "(nothing)"
        got = head[i] if i < len(head) else "(nothing)"
        if want != got:
            diffs.append("%s: expected %r, found %r" % (chr(65 + i), want, got))
    return title, "Header row of %r has changed. %s" % (title, "; ".join(diffs))


def read_aliases(svc, titles):
    """Form address -> Slack user ID, confirmed by James. Read only, never written."""
    if ALIAS_TAB not in titles:
        return {}
    vals = svc.spreadsheets().values().get(
        spreadsheetId=SHEET, range="'%s'!A2:B300" % ALIAS_TAB).execute().get("values", [])
    out = {}
    for r in vals:
        if len(r) >= 2 and r[0].strip() and r[1].strip().upper().startswith("U"):
            out[norm_email(r[0])] = r[1].strip()
    return out


def ensure_alias_tab(svc, titles):
    if ALIAS_TAB in titles:
        return
    svc.spreadsheets().batchUpdate(spreadsheetId=SHEET, body={"requests": [
        {"addSheet": {"properties": {"title": ALIAS_TAB}}}]}).execute()
    svc.spreadsheets().values().update(
        spreadsheetId=SHEET, range="'%s'!A1" % ALIAS_TAB, valueInputOption="RAW",
        body={"values": [
            ["Form email", "Slack ID", "Who", "Confirmed on"],
            ["One row for each person who filled in the form on one address and joined "
             "Slack on another. The Tue/Thu job reads this tab and never writes to it, "
             "so anything you put here is permanent.", "", "", ""],
            ["The job suggests pairs at the bottom of the Join gaps tab. Copy a line "
             "here once you are sure the two are the same person.", "", "", ""],
        ]}).execute()
    print("Created the Aliases tab.")


def plan_roster_sync(svc, tab, roster, sub_by_id):
    """Rows to append to the member tab, and anyone in it who is no longer in Slack.

    Appends only. Status (column D) is left blank on purpose: the Monday outreach job
    treats a blank Status as not eligible, so a new arrival can never be cold DMed
    before somebody has checked whether James already knows them.
    """
    vals = svc.spreadsheets().values().get(
        spreadsheetId=SHEET, range="'%s'!A2:C3000" % tab).execute().get("values", [])
    # values().get drops trailing empty rows, so the first free row is exactly this.
    # Worked out here rather than left to values().append, so the dry run can show it
    # and a stray value far down the sheet cannot push new rows into the wrong place.
    first_free = len(vals) + 2
    have = {r[2].strip() for r in vals if len(r) > 2 and r[2].strip()}
    live = {p["id"] for p in roster}
    departed = [(r[0].strip() if r and r[0] else "(no name)", r[2].strip()) for r in vals
                if len(r) > 2 and r[2].strip() and r[2].strip() not in live]
    today = NOW.strftime("%Y-%m-%d")
    note = ("Added %s by the join gap job, from the Slack roster. Status is blank on "
            "purpose: nobody has checked whether James knows them, so they are not "
            "eligible for outreach until someone sets it." % today)
    rows = []
    for p in sorted((p for p in roster if p["id"] not in have),
                    key=lambda x: x["id"]):
        sub = sub_by_id.get(p["id"])
        rows.append([
            person_name(p), p["email"], p["id"], "",
            "yes" if sub else "", "", "", "", "", note, "",
            sub["submitted"].strftime("%Y-%m-%d") if sub else "", today,
        ])
    return rows, departed, first_free


def read_asked(svc):
    """email -> James's 'Asked again on' note, from the current tab."""
    try:
        vals = svc.spreadsheets().values().get(
            spreadsheetId=SHEET, range="'%s'!A1:G300" % TAB).execute().get("values", [])
    except Exception:
        return {}
    asked, col_e, col_a = {}, None, None
    for row in vals:
        if "Email" in row and "Asked again on" in row:
            col_e, col_a = row.index("Email"), row.index("Asked again on")
            continue
        if col_e is not None and len(row) > max(col_e, col_a) and row[col_a].strip():
            asked[row[col_e].strip().lower()] = row[col_a].strip()
    return asked


def main():
    subs = hubspot_submitters()
    roster = slack_roster()
    by_email = {norm_email(p["email"]): p for p in roster if p["email"]}
    by_id = {p["id"]: p for p in roster}

    svc = sheets()
    titles = sheet_titles(svc)
    member_tab, member_problem = find_member_tab(svc)
    aliases = read_aliases(svc, titles)

    gaps, new_subs, joined, claimed, sub_by_id = [], [], [], set(), {}
    for s in subs:
        p, how = find_in_slack(s, by_email, by_id, roster, aliases)
        s["days"] = (NOW - s["submitted"]).days
        if p:
            joined.append(s)
            claimed.add(p["id"])
            sub_by_id.setdefault(p["id"], s)
        elif s["days"] >= WAIT_DAYS:
            gaps.append(s)
        else:
            new_subs.append(s)
    gaps.sort(key=lambda s: s["submitted"], reverse=True)
    new_subs.sort(key=lambda s: s["submitted"], reverse=True)

    pairs = candidate_pairs(gaps + new_subs, roster, claimed)

    print("submitters %d | joined %d | gaps %d | new %d | roster %d | aliases %d"
          % (len(subs), len(joined), len(gaps), len(new_subs), len(roster), len(aliases)))
    for s in gaps:
        print("GAP", s["days"], "days", s["name"])
    for s in new_subs:
        print("NEW", s["days"], "days", s["name"])
    for s, p, why in pairs:
        print("MAYBE", s["name"], "<->", person_name(p), p["id"], "|", why)

    # ---------- the member tab ----------
    append_rows, departed, first_free = [], [], 0
    if member_problem:
        print("MEMBER TAB PROBLEM: %s" % member_problem)
        print("Skipping the roster write-back and reporting it instead.")
        member_tab = None
    else:
        append_rows, departed, first_free = plan_roster_sync(svc, member_tab, roster, sub_by_id)
        print("MEMBER TAB %r: %d rows to add at row %d, %d rows with no live Slack account."
              % (member_tab, len(append_rows), first_free, len(departed)))
        for r in append_rows:
            print("  ADD", r[2], r[0], r[1])
        for name, uid in departed:
            print("  GONE", uid, name)

    asked = read_asked(svc)
    stamp = NOW.astimezone(dt.timezone(dt.timedelta(hours=-5))).strftime("%a %d %b %Y, %-I:%M%p ET")
    hdr = ["Name", "Email", "Submitted", "Days since", "Asked again on", "HubSpot"]

    def row(s):
        return [s["name"], s["email"], s["submitted"].strftime("%Y-%m-%d"), s["days"],
                asked.get(s["email"], ""),
                "https://app.hubspot.com/contacts/4852423/record/0-1/%s" % s["id"]]

    rate = (100 * len(joined) // max(1, len(joined) + len(gaps)))
    if member_problem:
        roster_line = ["Member tab: NOT UPDATED. " + member_problem +
                       " The job refused to write into columns it cannot trust. Put that "
                       "header back, or update MEMBER_HEADERS in join_gap_report.py."]
    else:
        roster_line = ["Member tab: %d in Slack, %d row%s added this run, %d row%s with no "
                       "live Slack account. New rows have a blank Status and are not "
                       "eligible for outreach until you set it."
                       % (len(roster), len(append_rows), "" if len(append_rows) == 1 else "s",
                          len(departed), "" if len(departed) == 1 else "s")]

    values = [
        ["Join gaps: filled in the join form, not in Slack"],
        ["Refreshed " + stamp + " by the Tue/Thu job. Rewritten every run except the Asked again on column, which is yours."],
        ["Join link to send", JOIN_LINK],
        ["Submitted %d · Joined %d · Not joined after %d+ days %d · Too new to chase %d · Join rate %d%%"
         % (len(subs), len(joined), WAIT_DAYS, len(gaps), len(new_subs), rate)],
        roster_line,
        [],
        ["Ask again (%d+ days, still not in Slack)" % WAIT_DAYS],
        hdr,
    ] + [row(s) for s in gaps] + [
        [],
        ["Too new to chase (under %d days)" % WAIT_DAYS],
        hdr,
    ] + [row(s) for s in new_subs]

    if pairs:
        values += [
            [],
            ["Possibly the same person, for you to confirm"],
            ["Signed up on one address and joined Slack on another. Nothing is matched "
             "automatically. If you are sure, copy the form email and the Slack ID into "
             "the Aliases tab and this job will treat them as one person from then on."],
            ["Form name", "Form email", "Slack name", "Slack email", "Slack ID", "Why"],
        ] + [[s["name"], s["email"], person_name(p), p["email"], p["id"], why]
             for s, p, why in pairs]

    if departed:
        values += [
            [],
            ["In the member tab with no live Slack account"],
            ["Nothing has been changed or deleted. Check these yourself: a deactivated "
             "account, someone who left, or a row typed in by hand with the wrong ID."],
            ["Name", "Slack ID"],
        ] + [[name, uid] for name, uid in departed]

    if DRY:
        print("Dry run. Nothing written, nothing sent. "
              "%d rows for the Join gaps tab, %d rows for the member tab starting at row %d."
              % (len(values), len(append_rows), first_free))
        return

    if member_tab and append_rows:
        target = "'%s'!A%d" % (member_tab, first_free)
        svc.spreadsheets().values().update(
            spreadsheetId=SHEET, range=target, valueInputOption="USER_ENTERED",
            body={"values": append_rows}).execute()
        print("Wrote %d rows to %s." % (len(append_rows), target))

    if pairs:
        ensure_alias_tab(svc, titles)

    ensure_tab(svc)
    svc.spreadsheets().values().clear(spreadsheetId=SHEET, range="'%s'!A1:Z800" % TAB).execute()
    svc.spreadsheets().values().update(
        spreadsheetId=SHEET, range="'%s'!A1" % TAB, valueInputOption="USER_ENTERED",
        body={"values": values}).execute()

    # Slack DM to James. Names only for gaps; the sheet has the rest.
    unasked = [s for s in gaps if s["email"] not in asked]
    lines = ["*Join gaps, %s*" % NOW.strftime("%a %-d %b"),
             "%d people filled in the join form %d+ days ago and are not in Slack." % (len(gaps), WAIT_DAYS)]
    if unasked:
        lines.append("Not yet asked again: " + ", ".join("%s (%dd)" % (s["name"], s["days"]) for s in unasked))
    else:
        lines.append("Everyone on the list has been asked again.")
    if new_subs:
        lines.append("Too new to chase: " + ", ".join(s["name"] for s in new_subs))
    if member_problem:
        lines.append(":warning: " + member_problem + " The roster was NOT updated and "
                     "nothing was written to that tab.")
    elif append_rows:
        lines.append("Added %d new member%s to the tracker, with a blank Status until you "
                     "say whether you know them: %s"
                     % (len(append_rows), "" if len(append_rows) == 1 else "s",
                        ", ".join(r[0] for r in append_rows[:8])
                        + (", and more" if len(append_rows) > 8 else "")))
    if departed:
        lines.append("%d row%s in the tracker no longer match a live Slack account."
                     % (len(departed), "" if len(departed) == 1 else "s"))
    if pairs:
        lines.append("%d possible duplicate%s to confirm at the bottom of the tab."
                     % (len(pairs), "" if len(pairs) == 1 else "s"))
    lines.append("<%s|Open the dashboard>  ·  Join link to send: %s" % (SHEET_URL, JOIN_LINK))
    d = http("https://slack.com/api/chat.postMessage", os.environ["SLACK_BOT_TOKEN"],
             {"channel": JAMES_SLACK_ID, "text": "\n".join(lines), "unfurl_links": False}, "POST")
    if not d.get("ok"):
        sys.exit("Slack DM failed: %s" % d.get("error"))
    print("DM sent to James.")


if __name__ == "__main__":
    main()
