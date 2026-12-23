"""TicketHunter: checks open alerts (GitHub issues) and pushes a phone notification via ntfy.sh."""
import datetime as dt
import json
import os
import re
import time
import urllib.parse
import urllib.request

API = "https://api.github.com"
UA = "Mozilla/5.0 (compatible; TicketHunter/1.0)"
HOSTS = {"www.district.in", "district.in", "in.bookmyshow.com"}
MAX_PER_USER, MAX_TOTAL = 3, 30
IGNORE = {"cinema", "cinemas", "the"}


def http(url, data=None, method=None, headers=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, body, {"User-Agent": UA, **(headers or {})}, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.geturl(), r.read().decode("utf-8", "replace")


def github(path, data=None, method=None):
    headers = {"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
               "Accept": "application/vnd.github+json"}
    return json.loads(http(f"{API}/repos/{os.environ['GITHUB_REPOSITORY']}{path}", data, method, headers)[1])


def notify(topic, title, message, link):
    http("https://ntfy.sh/", {"topic": topic, "title": title, "message": message,
                              "click": link, "priority": 5}, "POST")


def today():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()


def parse_alert(body):
    """Read the fields of a submitted issue form. Raises ValueError with a readable reason."""
    fields = {k.strip(): v.strip() for k, v in
              re.findall(r"^### (.+?)\r?\n(.*?)(?=^### |\Z)", body or "", re.M | re.S)}
    link = fields.get("Movie page link", "")
    theatre = fields.get("Theatre name", "")
    topic = fields.get("Notification code", "")
    parts = urllib.parse.urlsplit(link)
    if parts.scheme != "https" or parts.netloc not in HOSTS:
        raise ValueError("The link must be a District or BookMyShow https link.")
    if not words(theatre):
        raise ValueError("Enter the theatre name, for example: PVR Phoenix.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{12,64}", topic):
        raise ValueError("The notification code must be 12-64 letters, numbers, - or _.")
    try:
        date = dt.date.fromisoformat(fields.get("Show date (YYYY-MM-DD)", ""))
    except ValueError:
        raise ValueError("The date must look like 2026-12-31.") from None
    path = parts.path.rstrip("/")
    if "bookmyshow" in parts.netloc:
        m = re.fullmatch(r"(/movies/[^/]+/[^/]+/buytickets/ET\d+)(/\d{8})?", path)
        if not m:
            raise ValueError("Use the BookMyShow showtimes link (it contains /buytickets/ET...).")
        url = f"https://in.bookmyshow.com{m[1]}/{date:%Y%m%d}"
    else:
        if not re.fullmatch(r"/movies/[a-z0-9-]+-MV\d+", path, re.I):
            raise ValueError("Use the District movie page link (it ends in -MV and a number).")
        url = f"https://www.district.in{path}?fromdate={date.isoformat()}"
    return {"url": url, "theatre": theatre, "date": date, "topic": topic}


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - IGNORE


def district_matches(html, theatre, date):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise RuntimeError("District page has no showtime data")
    state = json.loads(m[1])["props"]["pageProps"]["data"]["serverState"]
    found = []
    for entry in (state.get("movieSessions") or {}).values():
        # When a date is not open, District shows another date. Skip those.
        if entry.get("searchDate") != date.isoformat():
            continue
        page = entry.get("pageData") or {}
        for cinema in (page.get("nearbyCinemas") or []) + (page.get("farCinemas") or []):
            name = (cinema.get("cinemaInfo") or {}).get("name") or ""
            shows = [s for s in cinema.get("sessions") or []
                     if s.get("showDate") in (None, "", date.isoformat())]
            if shows and words(theatre) <= words(name):
                found.append(name)
    return found


def bms_matches(html, theatre, date):
    # A page without any BookMyShow cinema link is a block or challenge page, not "closed".
    if "/buytickets/" not in html:
        raise RuntimeError("BookMyShow page has no showtime data")
    slugs = re.findall(rf"/cinemas/[a-z-]+/([a-z0-9-]+)/buytickets/[A-Z0-9]+/{date:%Y%m%d}", html)
    return sorted({s.replace("-", " ").title() for s in slugs if words(theatre) <= words(s)})


def check(alert):
    last = None
    for attempt in range(2):
        try:
            final, html = http(alert["url"])
            if urllib.parse.urlsplit(final).netloc not in HOSTS:
                raise RuntimeError("redirected to another site")
            match = bms_matches if "bookmyshow" in alert["url"] else district_matches
            return match(html, alert["theatre"], alert["date"])
        except Exception as e:
            last = e
            if attempt == 0:
                time.sleep(5)
    raise last


def comment(number, text):
    github(f"/issues/{number}/comments", {"body": text}, "POST")


def close(number, text):
    comment(number, text)
    github(f"/issues/{number}", {"state": "closed"}, "PATCH")


def label(number, name):
    github(f"/issues/{number}/labels", {"labels": [name]}, "POST")


def handle(issue):
    n, labels = issue["number"], {l["name"] for l in issue["labels"]}
    try:
        alert = parse_alert(issue.get("body"))
    except ValueError as e:
        return close(n, f"Could not start this alert. {e}")
    if alert["date"] < today():
        return close(n, "The show date has passed, so this alert is closed.")
    try:
        found = check(alert)
    except Exception as e:
        print(f"#{n}: check failed: {e}")
        if "cannot-read" not in labels:
            notify(alert["topic"], "TicketHunter cannot check yet",
                   "The booking page could not be read. Please also check it yourself.", alert["url"])
            comment(n, "The booking page could not be read. I will keep trying, but do not rely on this alert.")
            label(n, "cannot-read")
        return
    if found:
        notify(alert["topic"], "Tickets are open!",
               f"{', '.join(found)} has shows on {alert['date']:%d %b}. Tap to book.", alert["url"])
        return close(n, "Tickets are open. Notification sent.")
    print(f"#{n}: not open yet")
    if "watching" not in labels:
        notify(alert["topic"], "TicketHunter is watching",
               f"You will be told when {alert['theatre']} opens for {alert['date']:%d %b}.", alert["url"])
        label(n, "watching")


def main():
    issues = github("/issues?state=open&per_page=100&sort=created&direction=asc")
    alerts = [i for i in issues if "pull_request" not in i and i["title"].startswith("[Alert]")]
    per_user, total = {}, 0
    for issue in alerts:
        user = issue["user"]["login"]
        per_user[user] = per_user.get(user, 0) + 1
        total += 1
        try:
            if per_user[user] > MAX_PER_USER or total > MAX_TOTAL:
                close(issue["number"], "Alert limit reached. Close an older alert and try again.")
            else:
                handle(issue)
        except Exception as e:  # one bad alert must not stop the others
            print(f"#{issue['number']}: {e}")


if __name__ == "__main__":
    main()
