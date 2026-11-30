"""Deterministic mailbox search: AND-combined filters, then hand-written BM25 without stopwords."""
import math
import re
from collections import Counter
from datetime import date

from fixture_mailbox.store import Message, Store

K1 = 1.5
B = 0.75
TOKEN = re.compile(r"\w+")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
FILTER_KEYS = ("sender", "date_from", "date_to", "labels")
# Function words only; "may" stays searchable because it is also a month.
STOPWORDS: frozenset[str] = frozenset("""
a an the
i me my mine myself we us our ours you your yours he him his she her hers it its they them their theirs
this that these those
am is are was were be been being do does did done have has had having
will would shall should can could might must
about above across after against along among around at before behind below between by during for from
in into near of off on onto over per since through to toward towards under until upon via with within without
and or but nor if so than then also too very just
what when where which who whom whose why how
any some all each every there here
say says said tell tells told please
""".split())


def tokenize(text: str) -> list[str]:
    """Answers the BM25 tokens of a text: lowercase \\w+ runs minus STOPWORDS, no stemming."""
    return [t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]


def document_text(m: Message) -> str:
    """Answers the text BM25 indexes for a message; attachment text is excluded."""
    return f"{m.subject}\n{m.body}\n{m.sender}"


def parse_day(name: str, value: str) -> date:
    """Answers the calendar day at the start of a filter value; raises ValueError if there is none."""
    head = DAY.match(value or "")
    if head:
        try:
            return date.fromisoformat(head.group(0))
        except ValueError:
            pass
    raise ValueError(f"{name} must start with a YYYY-MM-DD date, got {value!r}")


def matches(m: Message, filters: dict) -> bool:
    """Answers whether a message passes every given filter; empty values impose no constraint."""
    sender = filters.get("sender")
    if sender and sender.lower() not in m.sender.lower():
        return False
    if filters.get("date_from") and m.date.date() < parse_day("date_from", filters["date_from"]):
        return False
    if filters.get("date_to") and m.date.date() > parse_day("date_to", filters["date_to"]):
        return False
    labels = filters.get("labels")
    if labels and m.label.lower() not in {name.lower() for name in labels}:
        return False
    return True


def _newest_first(m: Message) -> tuple:
    return (-m.date.timestamp(), m.id)


def search(store: Store, query: str, k: int, filters: dict | None) -> list[Message]:
    """Answers the top k messages; a query with no tokens lists the filtered messages, or nothing when unfiltered."""
    filters = filters or {}
    for key in ("date_from", "date_to"):
        if filters.get(key):
            parse_day(key, filters[key])
    candidates = [m for m in store.messages if matches(m, filters)]
    # dict.fromkeys keeps first-seen order, so float sums do not depend on hash seeds.
    terms = list(dict.fromkeys(tokenize(query)))
    if not terms:
        filtered = any(filters.get(key) for key in FILTER_KEYS)
        return sorted(candidates, key=_newest_first)[:max(k, 0)] if filtered else []
    if not candidates:
        return []
    docs = {m.file_id: Counter(tokenize(document_text(m))) for m in store.messages}
    n_docs = len(docs)
    avgdl = sum(sum(tf.values()) for tf in docs.values()) / n_docs
    df = {t: sum(1 for tf in docs.values() if t in tf) for t in terms}
    scored = []
    for m in candidates:
        tf = docs[m.file_id]
        dl = sum(tf.values())
        score = 0.0
        for t in terms:
            f = tf.get(t, 0)
            if f:
                idf = math.log(1 + (n_docs - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * dl / avgdl))
        if score > 0:
            scored.append((score, m))
    scored.sort(key=lambda pair: (-pair[0], *_newest_first(pair[1])))
    return [m for _, m in scored[:max(k, 0)]]
