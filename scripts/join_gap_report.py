"""Join-gap report: who filled in the join form but is not in the Slack workspace.

Runs on GitHub Actions (Tue and Thu). Reads HubSpot contacts whose first or most recent
conversion was the Slack registration form, reads Slack's live roster, matches them,
rewrites the "Join gaps" tab of the Community intro outreach tracker, and sends James a
Slack DM from the LPC Member Sync bot. Read-only everywhere except that one tab.

The "Asked again on" column is James's: it is read before the rewrite and carried over
by email, so his notes survive every run.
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


def find_in_slack(sub, by_email, roster):
    hit = by_email.get(norm_email(sub["email"]))
    if hit:
        return hit, "email"
    # Tight name fallback: first AND last token must both match exactly.
    # A substring match once paired "Shanti Lall" with "Emily Lallier".
    t = tokens(sub["name"])
    if len(t) >= 2:
        for p in roster:
            for n in p["names"]:
                pt = tokens(n)
                if len(pt) >= 2 and pt[0] == t[0] and pt[-1] == t[-1]:
                    return p, "name"
    return None, None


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

    gaps, new, joined = [], [], []
    for s in subs:
        p, how = find_in_slack(s, by_email, roster)
        s["days"] = (NOW - s["submitted"]).days
        if p:
            joined.append(s)
        elif s["days"] >= WAIT_DAYS:
            gaps.append(s)
        else:
            new.append(s)
    gaps.sort(key=lambda s: s["submitted"], reverse=True)
    new.sort(key=lambda s: s["submitted"], reverse=True)

    print("submitters %d | joined %d | gaps %d | new %d | roster %d"
          % (len(subs), len(joined), len(gaps), len(new), len(roster)))
    for s in gaps:
        print("GAP", s["days"], "days", s["name"])
    for s in new:
        print("NEW", s["days"], "days", s["name"])

    svc = sheets()
    asked = read_asked(svc)
    stamp = NOW.astimezone(dt.timezone(dt.timedelta(hours=-5))).strftime("%a %d %b %Y, %-I:%M%p ET")
    hdr = ["Name", "Email", "Submitted", "Days since", "Asked again on", "HubSpot"]

    def row(s):
        return [s["name"], s["email"], s["submitted"].strftime("%Y-%m-%d"), s["days"],
                asked.get(s["email"], ""),
                "https://app.hubspot.com/contacts/4852423/record/0-1/%s" % s["id"]]

    rate = (100 * len(joined) // max(1, len(joined) + len(gaps)))
    values = [
        ["Join gaps: filled in the join form, not in Slack"],
        ["Refreshed " + stamp + " by the Tue/Thu job. Rewritten every run except the Asked again on column, which is yours."],
        ["Join link to send", JOIN_LINK],
        ["Submitted %d · Joined %d · Not joined after %d+ days %d · Too new to chase %d · Join rate %d%%"
         % (len(subs), len(joined), WAIT_DAYS, len(gaps), len(new), rate)],
        [],
        ["Ask again (%d+ days, still not in Slack)" % WAIT_DAYS],
        hdr,
    ] + [row(s) for s in gaps] + [
        [],
        ["Too new to chase (under %d days)" % WAIT_DAYS],
        hdr,
    ] + [row(s) for s in new]

    if DRY:
        print("Dry run: sheet and DM skipped. %d rows would be written." % len(values))
        return

    ensure_tab(svc)
    svc.spreadsheets().values().clear(spreadsheetId=SHEET, range="'%s'!A1:Z500" % TAB).execute()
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
    if new:
        lines.append("Too new to chase: " + ", ".join(s["name"] for s in new))
    lines.append("<%s|Open the dashboard>  ·  Join link to send: %s" % (SHEET_URL, JOIN_LINK))
    d = http("https://slack.com/api/chat.postMessage", os.environ["SLACK_BOT_TOKEN"],
             {"channel": JAMES_SLACK_ID, "text": "\n".join(lines), "unfurl_links": False}, "POST")
    if not d.get("ok"):
        sys.exit("Slack DM failed: %s" % d.get("error"))
    print("DM sent to James.")


if __name__ == "__main__":
    main()
