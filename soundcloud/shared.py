"""Helpers shared by the SoundCloud endpoint modules: numeric-offset pages,
cursor pages, the lists of profiles (with their social links on request),
station hydration and the in-process lookup tables (chart selections,
trending-by-genre shelves) several routes resolve names against."""
import threading
import time

from soundcloud import parsers as P
from soundcloud.fetch import (SoundCloudBadRequest, SoundCloudNotFound, SoundCloudUpstreamError, api_get,
                              collection, hydrate, next_offset, run_parallel)


LOOKUP_TTL = 3600          # seconds an in-process lookup table is reused
_lookup_lock = threading.Lock()
_lookups = {}


def lookup(key, build):
    """Memoise build() for LOOKUP_TTL seconds (chart / discover shelves)."""
    now = time.time()
    with _lookup_lock:
        hit = _lookups.get(key)
        if hit and hit[0] > now:
            return hit[1]
    value = build()
    with _lookup_lock:
        _lookups[key] = (now + LOOKUP_TTL, value)
    return value


def offset_of(page, limit):
    return (page - 1) * limit


def paged(path, page, limit, *, params=None, parser=P.item, max_results=None, label=None):
    """One numeric-offset page of an api-v2 list -> (raw body, parsed
    entries, pagination block). `max_results` is SoundCloud's hard depth
    (search: 300 rows) — asking past it is a 400, and the last reachable
    page is shortened to end exactly there."""
    offset = offset_of(page, limit)
    if max_results is not None and offset >= max_results:
        last = (max_results + limit - 1) // limit
        raise ValueError(f"SoundCloud serves only the first {max_results} results of a search: "
                         f"with limit={limit} the last page is {last}; narrow the query or filters instead")
    size = min(limit, max_results - offset) if max_results is not None else limit
    body = api_get(path, {**(params or {}), "offset": offset, "limit": size}, label=label)
    raw = collection(body)
    entries = P.items(raw, parser)
    has_more = bool(raw) and next_offset(body) is not None
    if max_results is not None and offset + size >= max_results:
        has_more = False
    total = body.get("total_results") if isinstance(body, dict) else None
    return body, entries, P.pagination(page, limit, has_more, total, max_results)


def cursor_list(path, cursor, limit, key, *, parser=P.item, params=None, label=None, prepare=None):
    """One cursor page of an api-v2 list -> {key: entries, next_cursor,
    has_more}. `prepare(raw_items)` may enrich the raw rows first."""
    body = api_get(path, {**(params or {}), "offset": cursor, "limit": limit},
                   label=label, cursor_param="offset")
    raw = collection(body)
    if prepare:
        raw = prepare(raw)
    return P.cursor_page(P.items(raw, parser), body, key)


def social_links_of(uid):
    """The links a profile shows next to its bio (website, Instagram,
    Spotify, …). Only the URN form of the id works here: the bare number
    answers 400."""
    body = api_get(f"/users/soundcloud:users:{uid}/web-profiles", label=f"social links of user {uid}")
    return P.items(body if isinstance(body, list) else [], P.web_profile)


def _social_links_or_none(uid):
    try:
        return social_links_of(uid)
    except (SoundCloudUpstreamError, SoundCloudBadRequest, SoundCloudNotFound):
        return None


def profile_list(path, cursor, limit, label, include_social_links=False):
    """One cursor page of a list of profiles (followers, followings, likers,
    reposters) -> {users, next_cursor, has_more}. With include_social_links
    every profile also carries `social_links`: one call per profile, run
    side by side; a profile whose call fails gets None, so one refused call
    does not cost the page."""
    page = cursor_list(path, cursor, limit, "users", parser=P.user, label=label)
    if include_social_links:
        found = run_parallel([lambda uid=u["id"]: _social_links_or_none(uid) for u in page["users"]])
        for profile, links in zip(page["users"], found):
            profile["social_links"] = links
    return page


def station(obj, limit):
    """A system playlist (station / trending-by-genre) with its first
    `limit` tracks hydrated and numbered."""
    out = P.system_playlist(obj) or {}
    tracks = [t for t in (obj or {}).get("tracks") or [] if isinstance(t, dict)]
    out["tracks"] = P.numbered(hydrate(tracks[:limit]))
    return out


def mixed_selections():
    """The Discover page shelves (buzzing, curated, promos, trending by
    genre), memoised for an hour."""
    return lookup(("soundcloud", "mixed-selections"),
                  lambda: collection(api_get("/mixed-selections", {"limit": 20}, label="discover page")))


def chart_selections():
    """The official Music Charts US / UK shelves, memoised for an hour."""
    return lookup(("soundcloud", "chart-selections"),
                  lambda: collection(api_get("/charts/selections", label="chart list")))
