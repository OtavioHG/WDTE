import csv
import hashlib
import io
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit
from xml.etree import ElementTree as ET

from .db import audit, connection, dump, now
from .network import NetworkError, get_json, last_http_status, request
from .storage import LockBusy, lock

MAX_IMPORT = 2_000_000
MAX_RECORDS = 5_000
HN = "https://hacker-news.firebaseio.com/v0"
GH = "https://api.github.com"


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template"}:
            self.hidden += 1
        elif tag in {"p", "br", "div", "li", "blockquote"} and not self.hidden:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template"}:
            self.hidden = max(0, self.hidden - 1)
        elif tag in {"p", "div", "li", "blockquote"} and not self.hidden:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def clean(value, limit, html=True):
    if not isinstance(value, str):
        return ""
    value = value[:limit * 4]
    if html:
        parser = PlainText()
        parser.feed(value)
        parser.close()
        value = "".join(parser.parts)
    value = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", " ", value)
    return "\n".join(line for row in value.splitlines() if (line := " ".join(row.split())))[:limit]


def language(text):
    words = set(re.findall(r"[^\W\d_]+", text.casefold()))
    pt = words & set("uma não que para estou pagaria ferramenta aplicativo preciso existe você são muito".split())
    en = words & set("the there this that what would looking tool need with have app because".split())
    if max(len(pt), len(en)) == 0 or len(pt) == len(en):
        return "und"
    return "pt" if len(pt) > len(en) else "en"


def timestamp(value):
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            dt = datetime.fromtimestamp(value, timezone.utc)
        elif isinstance(value, str):
            try:
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                dt = parsedate_to_datetime(value)
        else:
            return None
        return dt.replace(tzinfo=dt.tzinfo or timezone.utc).astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (ValueError, OverflowError, OSError, TypeError):
        return None


def evidence_url(value):
    if not isinstance(value, str) or len(value) > 1800 or any(ord(c) < 33 for c in value):
        raise ValueError("URL de evidência inválida.")
    parsed = urlsplit(value)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username is not None:
        raise ValueError("A evidência deve apontar para um link HTTP(S) sem credenciais.")
    return value


@dataclass
class Batch:
    records: list
    cursor: dict
    message: str = ""
    partial: bool = False


def split_env(name):
    return list(dict.fromkeys(v.strip() for v in os.getenv(name, "").split(",") if v.strip()))[:8]


def limit():
    maximum = 500 if os.getenv("WDTE_MODE") == "intensivo" else 100
    return max(1, min(maximum, int(os.getenv("WDTE_BATCH", "100"))))


def github_headers():
    token = os.getenv("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def github_repos():
    repos = split_env("WDTE_GITHUB_REPOS")
    if any(not re.fullmatch(r"[\w.-]+/[\w.-]+", r, re.ASCII) for r in repos):
        raise ValueError("WDTE_GITHUB_REPOS deve usar owner/repo.")
    return repos


def hn(_, cursor):
    seen = set(cursor.get("seen", []))
    ids = get_json(f"{HN}/askstories.json")
    if not isinstance(ids, list) or any(type(item) is not int for item in ids):
        raise ValueError("Hacker News: lista de IDs inválida.")
    pending = [i for i in ids if isinstance(i, int) and i not in seen][:min(limit(), 16)]
    rows = []
    complete = []
    failure = None
    for item_id in pending:
        try:
            item = get_json(f"{HN}/item/{item_id}.json")
        except NetworkError as exc:
            failure = exc
            break
        complete.append(item_id)
        if item and item.get("type") == "story" and not (item.get("dead") or item.get("deleted")):
            rows.append({"id": item_id, "url": f"https://news.ycombinator.com/item?id={item_id}",
                         "title": item.get("title"), "body": item.get("text"), "published_at": item.get("time")})
    if failure and not complete:
        raise failure
    checkpoint = {"seen": [i for i in ids if i in seen or i in complete][:500]}
    if failure and failure.retry_at:
        checkpoint["not_before"] = failure.retry_at
    return Batch(rows, checkpoint, str(failure) if failure else "", partial=bool(failure))


def github(config, cursor):
    """GitHub Issues.

    Two modes, chosen by configuration:
      * search mode (preferred): `query`, `labels`, `min_reactions` build a
        relevance-targeted /search/issues request. Collecting every recently
        updated issue turns the radar into a bug tracker feed.
      * repo mode (legacy): plain /repos/{owner}/{repo}/issues listing.
    """
    repos = github_repos() if not config.get("repos") else [r for r in config["repos"]
                                                            if re.fullmatch(r"[\w.-]+/[\w.-]+", r, re.ASCII)]
    query = (config.get("query") or "").strip()
    labels = [l for l in (config.get("labels") or []) if re.fullmatch(r"[\w .:/-]{1,50}", str(l))]
    min_reactions = int(config.get("min_reactions") or 0)
    rows, checkpoints = [], dict(cursor)

    if query or labels or min_reactions:
        terms = [query] if query else []
        terms.append("is:issue")
        for label in labels:
            terms.append(f'label:"{label}"')
        for repo in repos:
            terms.append(f"repo:{repo}")
        q = " ".join(t for t in terms if t)
        page = cursor.get("search_page", 1)
        per_page = min(100, limit())
        params = urlencode({"q": q, "sort": "reactions", "order": "desc",
                            "per_page": per_page, "page": page})
        result = get_json(f"{GH}/search/issues?{params}", headers=github_headers(), conditional=True)
        if result.get("incomplete_results"):
            raise NetworkError("GitHub retornou uma busca incompleta. A página será consultada novamente.")
        items = result["items"]
        if not isinstance(items, list):
            raise ValueError("GitHub: lista de issues inválida.")
        for item in items:
            if "pull_request" in item:
                continue
            if min_reactions and (item.get("reactions") or {}).get("total_count", 0) < min_reactions:
                continue
            rows.append({"id": item["id"], "url": item["html_url"], "title": item["title"],
                         "body": item.get("body"), "published_at": item.get("created_at"),
                         "html": False})
        total = result.get("total_count", 1000)
        checkpoints["search_page"] = page + 1 if len(items) == per_page and page * per_page < min(total, 1000) else 1
        return Batch(rows, checkpoints)

    for repo in repos:
        state = cursor.get(repo, {})
        since = state.get("since", (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        per_page = min(100, limit())
        page = state.get("page", 1)
        params = urlencode(dict(state="all", sort="updated", direction="asc", per_page=per_page,
                                since=since, page=page))
        items = get_json(f"{GH}/repos/{repo}/issues?{params}", headers=github_headers(), conditional=True)
        if not isinstance(items, list):
            raise ValueError("GitHub: lista de issues inválida.")
        for item in items:
            if "pull_request" not in item:
                rows.append({"id": item["id"], "url": item["html_url"], "title": item["title"],
                             "body": item.get("body"), "published_at": item.get("created_at"),
                             "html": False})
        if len(items) == per_page:
            checkpoints[repo] = {"since": since, "page": page + 1, "last": items[-1]["updated_at"]}
        else:
            last = items[-1]["updated_at"] if items else state.get("last", since)
            checkpoints[repo] = {"since": last, "page": 1}
    return Batch(rows, checkpoints)


def trustpilot(config, cursor):
    """Trustpilot public API. Reviews of one business unit, newest first.

    Requires TRUSTPILOT_API_KEY and `business_unit_id` in the source config.
    Only public review content is read; nothing is estimated.
    """
    key = os.getenv("TRUSTPILOT_API_KEY", "").strip()
    unit = (config.get("business_unit_id") or "").strip()
    if not key or not unit:
        raise NetworkError("Trustpilot exige TRUSTPILOT_API_KEY e business_unit_id.", "BLOCKED")
    if not re.fullmatch(r"[A-Za-z0-9]{8,40}", unit):
        raise ValueError("business_unit_id inválido.")
    page = int(cursor.get("page", 1))
    params = urlencode({"apikey": key, "page": page, "perPage": min(100, limit()),
                        "orderBy": "recency"})
    result = get_json(f"https://api.trustpilot.com/v1/business-units/{unit}/reviews?{params}")
    reviews = result.get("reviews", [])
    rows = []
    for review in reviews:
        title = review.get("title") or ""
        text = review.get("text") or ""
        rows.append({"id": review.get("id"), "url": f"https://www.trustpilot.com/reviews/{review.get('id')}",
                     "title": title, "body": text, "published_at": review.get("createdAt"),
                     "html": False})
    total_pages = (result.get("links") or [{}])
    has_next = any("next" in (link.get("rel") or "") for link in total_pages if isinstance(link, dict))
    return Batch(rows, {"page": page + 1 if has_next and reviews else 1})


def discussions(_, cursor):
    rows, checkpoints = [], dict(cursor)
    query = """query($owner:String!,$repo:String!,$after:String,$count:Int!){
      repository(owner:$owner,name:$repo){discussions(first:$count,after:$after,orderBy:{field:CREATED_AT,direction:DESC}){
      nodes{id url title bodyText createdAt} pageInfo{hasNextPage endCursor}}}}"""
    for repository in github_repos():
        owner, repo = repository.split("/")
        saved = cursor.get(repository, {})
        result = get_json(f"{GH}/graphql", headers=github_headers(),
                          payload={"query": query, "variables": {"owner": owner, "repo": repo,
                                   "count": min(40, limit()), "after": saved.get("after")}})
        if result.get("errors") or not result.get("data", {}).get("repository"):
            raise NetworkError("GitHub GraphQL recusou a consulta.", "BLOCKED")
        listing = result["data"]["repository"]["discussions"]
        cutoff = saved.get("cutoff", "")
        items = listing["nodes"]
        for item in items:
            if item["createdAt"] > cutoff:
                rows.append({"id": item["id"], "url": item["url"], "title": item["title"],
                             "body": item["bodyText"], "published_at": item["createdAt"], "html": False})
        newest = saved.get("newest") or (items[0]["createdAt"] if items else cutoff)
        if items and listing["pageInfo"]["hasNextPage"] and items[-1]["createdAt"] > cutoff:
            checkpoints[repository] = {"after": listing["pageInfo"]["endCursor"], "cutoff": cutoff, "newest": newest}
        else:
            checkpoints[repository] = {"cutoff": newest}
    return Batch(rows, checkpoints)


def reddit(_, cursor):
    rows = []
    token = os.environ["REDDIT_ACCESS_TOKEN"]
    for sub in split_env("WDTE_REDDIT_SUBREDDITS"):
        if not re.fullmatch(r"[A-Za-z0-9_]{2,25}", sub):
            raise ValueError("Subreddit inválido.")
        response = get_json(f"https://oauth.reddit.com/r/{sub}/new?limit={min(100, limit())}",
                            headers={"Authorization": f"Bearer {token}"})
        for node in response["data"]["children"]:
            item = node["data"]
            rows.append({"id": item["name"], "url": "https://www.reddit.com" + item["permalink"],
                         "title": item["title"], "body": item.get("selftext"),
                         "published_at": item.get("created_utc"), "html": False})
    return Batch(rows, cursor)


def producthunt(_, cursor):
    query = """query($after: String, $count: Int!, $since: DateTime){
      posts(first: $count, after: $after, postedAfter: $since, order: NEWEST){
      nodes{id url name tagline description createdAt} pageInfo{hasNextPage endCursor}}}"""
    since = cursor.get("since") or (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    result = get_json("https://api.producthunt.com/v2/api/graphql",
                      headers={"Authorization": "Bearer " + os.environ["PRODUCT_HUNT_TOKEN"]},
                      payload={"query": query, "variables": {"after": cursor.get("after"),
                               "count": min(40, limit()), "since": since}})
    if result.get("errors") or not result.get("data"):
        raise NetworkError("Product Hunt GraphQL recusou a consulta.", "BLOCKED")
    listing = result["data"]["posts"]
    items = listing["nodes"]
    newest = cursor.get("newest") or (items[0]["createdAt"] if items else since)
    info = listing["pageInfo"]
    checkpoint = ({"after": info["endCursor"], "since": since, "newest": newest}
                  if info["hasNextPage"] else {"since": newest})
    return Batch([{"id": x["id"], "url": x["url"], "title": x["name"],
                   "body": (x.get("tagline") or "") + "\n" + (x.get("description") or ""),
                   "published_at": x["createdAt"]} for x in items], checkpoint)


def stackoverflow(config, cursor):
    query = config.get("query", "").strip()
    params = dict(site="stackoverflow", order="asc", sort="creation", q=query,
                  pagesize=min(50, limit()), page=cursor.get("page", 1), filter="withbody",
                  fromdate=cursor.get("fromdate", int((datetime.now(timezone.utc) - timedelta(days=7)).timestamp())))
    if os.getenv("STACKEXCHANGE_KEY"):
        params["key"] = os.environ["STACKEXCHANGE_KEY"]
    if cursor.get("not_before", 0) > datetime.now(timezone.utc).timestamp():
        raise NetworkError("O conector está aguardando o backoff solicitado pela fonte.")
    result = get_json("https://api.stackexchange.com/2.3/search/advanced?" + urlencode(params))
    items = result["items"]
    last = items[-1]["creation_date"] if items else cursor.get("last", params["fromdate"])
    checkpoint = ({"fromdate": params["fromdate"], "page": params["page"] + 1, "last": last}
                  if result.get("has_more") else {"fromdate": last, "page": 1})
    if result.get("backoff"):
        checkpoint["not_before"] = datetime.now(timezone.utc).timestamp() + result["backoff"]
    return Batch([{"id": x["question_id"], "url": x["link"], "title": x["title"],
                   "body": x.get("body"), "published_at": x["creation_date"]} for x in items], checkpoint)


def xml_text(element, names):
    for name in names:
        for child in element:
            if child.tag.rsplit("}", 1)[-1] == name:
                return "".join(child.itertext()).strip()
    return ""


def feed(config, cursor):
    url = config["url"]
    headers = {key: cursor[key] for key in ("If-None-Match", "If-Modified-Since") if key in cursor}
    status, headers, body = request(url, custom=True, headers=headers)
    if status == 304:
        return Batch([], cursor, "Feed sem alterações (HTTP 304).")
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)|\x00", body, re.I):
        raise NetworkError("XML com DTD ou codificação incompatível.", "BLOCKED")
    root = ET.fromstring(body)
    entries = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1] in {"item", "entry"}]
    fingerprint = hashlib.sha256(body).hexdigest()
    offset = cursor.get("offset", 0) if cursor.get("fingerprint") == fingerprint else 0
    rows = []
    for entry in entries[offset:offset + limit()]:
        link = next((e.attrib.get("href", "") or (e.text or "") for e in entry
                     if e.tag.rsplit("}", 1)[-1] == "link" and e.attrib.get("rel", "alternate") == "alternate"), "")
        if link:
            link = urljoin(url, link.strip())
            rows.append({"id": xml_text(entry, ("guid", "id")) or link, "url": link,
                         "title": xml_text(entry, ("title",)), "body": xml_text(entry, ("encoded", "content", "description", "summary")),
                         "published_at": xml_text(entry, ("pubDate", "published", "updated", "date"))})
    if offset + limit() < len(entries):
        checkpoint = {"offset": offset + limit(), "fingerprint": fingerprint}
    else:
        checkpoint = {key: headers[header] for key, header in (("If-None-Match", "etag"),
                      ("If-Modified-Since", "last-modified")) if header in headers}
    return Batch(rows, checkpoint)


CONNECTORS = {"hackernews": hn, "github": github, "github-discussions": discussions,
              "reddit": reddit, "producthunt": producthunt, "stackoverflow": stackoverflow,
              "feed": feed, "trustpilot": trustpilot}


def ready(kind, config):
    if kind == "github":
        return bool(github_repos() or config.get("repos") or config.get("query") or config.get("labels"))
    if kind == "trustpilot":
        return bool(os.getenv("TRUSTPILOT_API_KEY") and config.get("business_unit_id"))
    if kind == "github-discussions":
        return bool(github_repos() and os.getenv("GITHUB_TOKEN"))
    if kind == "reddit":
        return bool(split_env("WDTE_REDDIT_SUBREDDITS") and os.getenv("REDDIT_ACCESS_TOKEN")
                    and os.getenv("WDTE_REDDIT_AUTHORIZED") == "1")
    if kind == "producthunt":
        return bool(os.getenv("PRODUCT_HUNT_TOKEN") and os.getenv("WDTE_PRODUCT_HUNT_AUTHORIZED") == "1")
    if kind == "feed":
        return bool(config.get("url"))
    if kind == "stackoverflow":
        return bool(config.get("query", "").strip())
    return kind in CONNECTORS


def unavailable_status(kind, config):
    if kind == "mock":
        return "MOCK"
    credentials = {
        "github-discussions": "GITHUB_TOKEN", "reddit": "REDDIT_ACCESS_TOKEN",
        "producthunt": "PRODUCT_HUNT_TOKEN", "trustpilot": "TRUSTPILOT_API_KEY",
    }
    if kind in credentials and not os.getenv(credentials[kind]):
        return "AUTH_REQUIRED"
    authorization = {"reddit": "WDTE_REDDIT_AUTHORIZED", "producthunt": "WDTE_PRODUCT_HUNT_AUTHORIZED"}
    if kind in authorization and os.getenv(authorization[kind]) != "1":
        return "BLOCKED"
    return "NOT_CONFIGURED"


def ingest(db, source, run, records, origin, *, metrics=None):
    inserted = rejected = filtered = duplicates = 0
    keywords = [] if origin != "LIVE" else [word.casefold() for word in split_env("WDTE_KEYWORDS")]
    for record in records:
        try:
            url = evidence_url(record.get("url"))
            title = clean(record.get("title"), 350, record.get("html", True))
            body = clean(record.get("body"), 12000, record.get("html", True))
            external = str(record.get("id") or url)[:600]
            if not title and not body:
                raise ValueError("Documento vazio.")
            combined = f"{title}\n{body}"
            if keywords and not any(word in combined.casefold() for word in keywords):
                filtered += 1
                continue
            digest = hashlib.sha256(" ".join(combined.casefold().split()).encode()).hexdigest()
            cursor = db.execute("""INSERT INTO raw_documents(source_id,run_id,external_id,url,title,body,published_at,
                                collected_at,language,digest,origin) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                                ON CONFLICT DO NOTHING""",
                                (source, run, external, url, title, body, timestamp(record.get("published_at")),
                                 now(), language(combined), digest, origin))
            inserted += cursor.rowcount
            duplicates += 1 - cursor.rowcount
        except (ValueError, AttributeError, TypeError):
            rejected += 1
    if metrics is not None:
        metrics.update(rejected=rejected, filtered=filtered, duplicates=duplicates)
    return inserted, rejected


def collect_one(source):
    if not re.fullmatch(r"[a-z-]{2,45}", source):
        raise ValueError("Fonte inválida.")
    try:
        with lock(exclusive=True, tag=f"source-{source}"):
            return _collect_one(source)
    except LockBusy:
        return {"source": source, "status": "RUNNING"}


def _collect_one(source):
    with connection(write=True) as db:
        row = db.execute("SELECT * FROM sources WHERE id=?", (source,)).fetchone()
        if not row:
            raise ValueError("Fonte desconhecida.")
        kind, config, checkpoint = row["kind"], json.loads(row["config"]), json.loads(row["checkpoint"])
        if not ready(kind, config):
            status = unavailable_status(kind, config)
            db.execute("UPDATE sources SET status=?,message='' WHERE id=?", (status, source))
            return {"source": source, "status": status}
        db.execute("""UPDATE collection_runs SET status='DEGRADED',finished_at=?,message='Execução interrompida'
                      WHERE source_id=? AND status='RUNNING'""", (now(), source))
        cooldown = checkpoint.get("not_before", 0)
        if kind in {"github", "github-discussions"}:
            for saved in db.execute("SELECT checkpoint FROM sources WHERE kind IN ('github','github-discussions')"):
                cooldown = max(cooldown, json.loads(saved[0]).get("not_before", 0))
        if cooldown > datetime.now(timezone.utc).timestamp():
            return {"source": source, "status": "RATE_LIMITED", "retry_at": cooldown,
                    "message": "Aguardando o horário de retomada informado pela fonte."}
        started = now()
        cursor = db.execute("""INSERT INTO collection_runs(source_id,started_at,status) VALUES(?,?,'RUNNING')
                              ON CONFLICT DO NOTHING""", (source, started))
        if not cursor.rowcount:
            return {"source": source, "status": "RUNNING"}
        run = cursor.lastrowid
    batch = None
    status, message = "LIVE", ""
    http_status = None
    retry_at = reason = None
    marker = last_http_status.set(None)
    try:
        batch = CONNECTORS[kind](config, checkpoint)
        if not isinstance(batch.records, list):
            raise ValueError("Formato de lote inválido.")
    except NetworkError as exc:
        status, message = exc.status, str(exc)
        http_status = exc.http_status
        retry_at, reason = exc.retry_at, exc.reason
    except (ValueError, TypeError, KeyError, AttributeError, ET.ParseError, RecursionError):
        status, message = "DEGRADED", "Formato ou configuração de origem inválida."
    finally:
        http_status = http_status or last_http_status.get()
        last_http_status.reset(marker)
    with connection(write=True) as db:
        inserted = fetched = rejected = 0
        metrics = dict(rejected=0, filtered=0, duplicates=0)
        if batch is not None:
            fetched = len(batch.records)
            inserted, rejected = ingest(db, source, run, batch.records, "LIVE", metrics=metrics)
            message = batch.message
            if batch.partial:
                status = "DEGRADED"
            if rejected:
                status, message = "DEGRADED", f"{rejected} documento(s) inválido(s)."
            db.execute("UPDATE sources SET checkpoint=? WHERE id=? AND config=?",
                       (dump(batch.cursor), source, row["config"]))
        if retry_at:
            checkpoint["not_before"] = retry_at
            db.execute("UPDATE sources SET checkpoint=? WHERE id=?", (dump(checkpoint), source))
        db.execute("UPDATE sources SET status=?,checked_at=?,message=? WHERE id=?",
                   ("OPERATIONAL" if status == "LIVE" and fetched > rejected else
                    row["status"] if status == "LIVE" and row["status"] in {"LIVE", "OPERATIONAL"} else
                    "DEGRADED" if status == "LIVE" else status, now(), message, source))
        finished = now()
        db.execute("""UPDATE collection_runs SET finished_at=?,status=?,fetched=?,inserted=?,message=?,
                      rejected=?,filtered=?,duplicates=?,http_status=? WHERE id=?""",
                   (finished, status, fetched, inserted, message, rejected,
                    metrics["filtered"], metrics["duplicates"], http_status, run))
        audit(db, "info" if status == "LIVE" else "warning", "collection", source=source, status=status,
              fetched=fetched, inserted=inserted, message=message, reason=reason, retry_at=retry_at)
    return {"source": source, "status": status, "run_id": run, "started_at": started,
            "finished_at": finished, "fetched": fetched, "inserted": inserted, **metrics,
            "http_status": http_status, "message": message, "reason": reason, "retry_at": retry_at}


def collect(source=None):
    if source:
        return [collect_one(source)]
    with connection() as db:
        sources = [row["id"] for row in db.execute("SELECT id,kind,config FROM sources")
                   if ready(row["kind"], json.loads(row["config"]))]
    with ThreadPoolExecutor(max_workers=max(1, min(8, int(os.getenv("WDTE_WORKERS", "2"))))) as pool:
        return list(pool.map(collect_one, sources))


def import_records(records, *, source="import", mock=False):
    if not isinstance(records, list) or len(records) > MAX_RECORDS or not all(isinstance(r, dict) for r in records):
        raise ValueError(f"Envie uma lista de até {MAX_RECORDS} documentos.")
    origin = "MOCK" if mock else "IMPORT"
    with connection(write=True) as db:
        configured = db.execute("SELECT kind FROM sources WHERE id=?", (source,)).fetchone()
        if not configured or (configured["kind"] == "mock") != mock:
            raise ValueError("Fonte incompatível com a origem da importação.")
        run = db.execute("INSERT INTO collection_runs(source_id,started_at,status,channel) VALUES(?,?,?,?)",
                         (source, now(), origin, "mock" if mock else "import")).lastrowid
        metrics = {}
        inserted, rejected = ingest(db, source, run, records, origin, metrics=metrics)
        db.execute("""UPDATE collection_runs SET finished_at=?,fetched=?,inserted=?,message=?,
                      rejected=?,filtered=?,duplicates=? WHERE id=?""",
                   (now(), len(records), inserted, f"{rejected} rejeitado(s).", rejected,
                    metrics["filtered"], metrics["duplicates"], run))
        audit(db, "info", "import", source=source, origin=origin, inserted=inserted, rejected=rejected)
    return {"source": source, "origin": origin, "inserted": inserted, **metrics}


def parse_import(data, fmt):
    if len(data) > MAX_IMPORT:
        raise ValueError("Importação excede 2 MB.")
    content = data.decode("utf-8-sig")
    if fmt == "csv":
        return list(csv.DictReader(io.StringIO(content)))
    if fmt == "json":
        return json.loads(content)
    raise ValueError("Formato deve ser CSV ou JSON.")
