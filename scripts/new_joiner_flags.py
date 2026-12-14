"""New joiner flags: tell James about people joining the community, soon after they join.

Runs on GitHub Actions, hourly through the waking day. Reads HubSpot contacts whose
first or most recent conversion was the Slack registration form, looks at the role and
organisation they typed into the form, sorts them into three verdicts, DMs James from
the LPC Member Sync bot when there is anyone new, and appends a row per person to the
"New joiners" tab of the Community intro outreach tracker.

Why it exists. The join form is open and the Slack invitation is instant, so the first
anyone at JLX hears of a new member is usually their intro post, or a pitch. In December
2026 somebody joined to sell AI automation services to the room. Nothing was watching.
This is the thing that watches. It gates nobody: the invitation still goes out the moment
the form is submitted, and this only puts the new name in front of James while it is
still a new name.

What it is NOT. It is not a judgement about whether somebody belongs. A good share of
this community are consultants, founders and owners who sell something for a living, and
the verdict here cannot tell them apart from someone who joined to work the room. The
flag means "worth thirty seconds of your attention", and nothing more than that.

The three verdicts, in the order they are tried:
  clear     the role, the organisation or the email domain says learning, teaching,
            training or education somewhere. Listed by name only, no detail.
  flag      none of that, AND the role or organisation is sell-side language: marketing,
            sales, growth, GTM, lead generation, automation as a service. This is the
            loud one, with the matched word quoted so James can see why.
  unclear   none of that either way. Listed quietly. Mostly consultants and founders
            whose form answer simply did not mention what they do.

Measured against all 81 form submissions as of 2026-12-14: 4 flags, about 17 unclear,
the rest clear. One of the four flags is the December case this was built for.

The tab is append-only and keyed by email, so a person is reported exactly once however
often this runs and whatever their HubSpot record does afterwards. James's own columns
on it are never written by this script.
"""
import datetime as dt
import json
import os
import sys
import urllib.request

SHEET = "1-EM01DJqlgs81bvGDj6v_wifJLb5t_oxkGlTabvmwRI"
TAB = "New joiners"
SHEET_URL = "https://docs.google.com/spreadsheets/d/%s/edit" % SHEET
JAMES_SLACK_ID = "U0A304MAKQW"
HEADERS = ["Name", "Email", "Role (from form)", "Organisation (from form)",
           "Form submitted", "Verdict", "Why", "Reported", "What James did"]

# How far back to look. Long enough that a day or two of failed runs still catches
# everyone, short enough that the first run does not dump five months of history into
# a single DM. Anyone already in the tab is skipped regardless, so this is only a floor.
LOOKBACK_DAYS = 14

# Test submissions and JLX staff. Lowercase emails. James's own addresses are public
# anyway; everyone else's live in the repo secret LPC_EXCLUDE_EMAILS, because this
# repo is public.
EXCLUDE = {"snorkeljammer@gmail.com", "info@jamesaltman.com", "psa@woodchuckinn.com"} | {
    e.strip().lower() for e in os.environ.get("LPC_EXCLUDE_EMAILS", "").split(",") if e.strip()
}

# Substrings. Deliberately stemmed: "learn" catches learning, e-learning, Lori2Learn and
# learning-rubrics.com; "educat" catches education, educational and educator; "instruct"
# catches instructional and instructor. Checked against the role, the organisation and
# the email domain together, because the signal lands in a different one each time.
LEARNING = [
    "learn", "teach", "train", "educat", "instruct", "curricul", "course", "pedagog",
    "academ", "school", "universit", "college", "facult", "professor", "student",
    "enablement", "onboarding", "upskill", "reskill", "coach", "mentor", "tutor",
    "workforce", "talent development", "dean", "literac", "edtech", "andragog",
    "assessment", "e-learning", "elearning", "lms", "lxd", "edu",
]
# Short ones that would match inside ordinary words, so they are matched as whole tokens.
LEARNING_TOKENS = {"id", "ids", "l&d", "ld", "cbt", "ott", "ed", "lx", "isd"}

# Sell-side language. These only ever matter when nothing in LEARNING matched, so a
# "Learning Automation Specialist" or a "Customer Education Marketing Manager" never
# reaches this list.
SELL_SIDE = [
    "market", "sales", "selling", "growth", "gtm", "go-to-market", "business development",
    "bizdev", "demand gen", "lead gen", "lead generation", "seo", "sdr", "bdr",
    "account executive", "revenue", "agency", "automation", "outreach", "prospect",
    "affiliate", "dropship", "ecommerce", "e-commerce", "funnel", "crypto", "web3",
]

DRY = os.environ.get("DRY_RUN", "false").lower() == "true"
NOW = dt.datetime.now(dt.timezone.utc)


def http(url, token, data=None, method=None):
    headers = {"Authorization": "Bearer " + token}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    return json.load(urllib.request.urlopen(req))


# ---------- HubSpot ----------
def submitters():
    tok = os.environ["HUBSPOT_TOKEN"]
    props = ["firstname", "lastname", "email", "jobtitle", "company",
             "first_conversion_event_name", "first_conversion_date",
             "recent_conversion_event_name", "recent_conversion_date"]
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
            when = None
            for k in ("recent", "first"):
                if "Slack Registration" in (p.get(k + "_conversion_event_name") or ""):
                    when = p.get(k + "_conversion_date")
                    break
            if not when:
                continue
            name = ("%s %s" % (p.get("firstname") or "", p.get("lastname") or "")).strip()
            out[email] = {
                "id": r["id"], "email": email, "name": name or email,
                "title": (p.get("jobtitle") or "").strip(),
                "company": (p.get("company") or "").strip(),
                "submitted": dt.datetime.fromisoformat(when.replace("Z", "+00:00")),
            }
        after = d.get("paging", {}).get("next", {}).get("after")
        if not after:
            break
    return list(out.values())


# ---------- the verdict ----------
def tokens(text):
    out, word = [], ""
    for ch in text:
        if ch.isalnum() or ch == "&":
            word += ch
        else:
            if word:
                out.append(word)
            word = ""
    if word:
        out.append(word)
    return out


def verdict(sub):
    """Returns (verdict, why). Never raises: a blank form answer is 'unclear'."""
    domain = sub["email"].split("@")[-1]
    if domain in ("gmail.com", "googlemail.com", "outlook.com", "hotmail.com",
                  "yahoo.com", "icloud.com", "me.com", "mac.com", "aol.com",
                  "proton.me", "protonmail.com", "live.com", "msn.com"):
        domain = ""  # a personal mailbox says nothing about the work
    # Joined with a bar, not a space: "Operations Lead" + "Generation Colombia"
    # ran together into "lead gen" and flagged a workforce-training nonprofit as
    # a lead generator. A separator no pattern contains stops every such match
    # across a field boundary.
    hay = " | ".join([sub["title"], sub["company"], domain]).lower()
    if not hay.replace("|", "").strip():
        return "unclear", "the form answers are empty"
    toks = set(tokens(hay))
    for w in LEARNING:
        if w in hay:
            return "clear", w
    hit = toks & LEARNING_TOKENS
    if hit:
        return "clear", sorted(hit)[0]
    for w in SELL_SIDE:
        if w in hay:
            return "flag", w
    return "unclear", "nothing in the form says learning"


# ---------- Sheets ----------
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
            return
    svc.spreadsheets().batchUpdate(spreadsheetId=SHEET, body={"requests": [
        {"addSheet": {"properties": {"title": TAB,
                                     "gridProperties": {"frozenRowCount": 1}}}}]}).execute()
    svc.spreadsheets().values().update(
        spreadsheetId=SHEET, range="'%s'!A1" % TAB, valueInputOption="RAW",
        body={"values": [HEADERS]}).execute()


def already_reported(svc):
    vals = svc.spreadsheets().values().get(
        spreadsheetId=SHEET, range="'%s'!A1:I2000" % TAB).execute().get("values", [])
    if not vals:
        return set(), 1
    seen = set()
    for row in vals[1:]:
        if len(row) > 1 and row[1].strip():
            seen.add(row[1].strip().lower())
    return seen, len(vals) + 1


# ---------- Slack ----------
def dm(text):
    d = http("https://slack.com/api/chat.postMessage", os.environ["SLACK_BOT_TOKEN"],
             {"channel": JAMES_SLACK_ID, "text": text, "unfurl_links": False}, "POST")
    if not d.get("ok"):
        sys.exit("Slack DM failed: %s" % d.get("error"))


def describe(s):
    bits = [b for b in (s["title"], s["company"]) if b]
    return " at ".join(bits) if len(bits) == 2 else (bits[0] if bits else "no role given")


def main():
    subs = submitters()
    floor = NOW - dt.timedelta(days=LOOKBACK_DAYS)
    recent = sorted([s for s in subs if s["submitted"] >= floor],
                    key=lambda s: s["submitted"])
    print("%d form submissions in all, %d in the last %d days."
          % (len(subs), len(recent), LOOKBACK_DAYS))

    svc = None
    seen, first_free = set(), 1
    if not DRY:
        svc = sheets()
        ensure_tab(svc)
        seen, first_free = already_reported(svc)
    else:
        try:
            svc = sheets()
            seen, first_free = already_reported(svc)
        except Exception as e:                                  # noqa: BLE001
            print("Dry run could not read the tab (%s). Treating everyone as new." % e)

    new = [s for s in recent if s["email"] not in seen]
    if not new:
        print("Nobody new. No DM sent.")
        return

    for s in new:
        s["verdict"], s["why"] = verdict(s)
    flagged = [s for s in new if s["verdict"] == "flag"]
    unclear = [s for s in new if s["verdict"] == "unclear"]
    clear = [s for s in new if s["verdict"] == "clear"]

    lines = ["*New in the community* · %s" % NOW.strftime("%a %-d %b, %-I:%M%p UTC")]
    for s in flagged:
        lines.append(":rotating_light: *%s* · %s · %s"
                     % (s["name"], describe(s), s["email"]))
        lines.append("    Nothing in their form answer says learning, and it says "
                     "“%s”. Worth a look before they post." % s["why"])
    for s in unclear:
        lines.append(":grey_question: %s · %s · %s" % (s["name"], describe(s), s["email"]))
    if clear:
        lines.append(":white_check_mark: " + ", ".join(
            "%s (%s)" % (s["name"], s["title"] or "no role given") for s in clear))
    if flagged or unclear:
        lines.append("_The red ones sell something and did not mention learning. "
                     "The grey ones left the question open. Neither is a verdict on "
                     "whether they belong._")
    lines.append("<%s|Open the tracker> · New joiners tab" % SHEET_URL)
    text = "\n".join(lines)

    rows = [[s["name"], s["email"], s["title"], s["company"],
             s["submitted"].strftime("%Y-%m-%d"), s["verdict"], s["why"],
             NOW.strftime("%Y-%m-%d %H:%M"), ""] for s in new]

    if DRY:
        print(text)
        print("\nWould append %d row(s) at row %d." % (len(rows), first_free))
        return

    svc.spreadsheets().values().update(
        spreadsheetId=SHEET, range="'%s'!A%d" % (TAB, first_free),
        valueInputOption="RAW", body={"values": rows}).execute()
    dm(text)
    print("Reported %d new joiner(s): %d flag, %d unclear, %d clear."
          % (len(new), len(flagged), len(unclear), len(clear)))


if __name__ == "__main__":
    main()
