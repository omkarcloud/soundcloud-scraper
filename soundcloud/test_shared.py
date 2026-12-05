"""Lists of profiles (soundcloud/shared.py profile_list): the bio's emails on
every profile, and each profile's social links when asked for. Offline, no
network.

    python -m pytest soundcloud/test_shared.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from soundcloud import shared as S  # noqa: E402
from soundcloud.fetch import SoundCloudBlocked  # noqa: E402

PAGE = {
    "collection": [
        {"id": 1, "kind": "user", "username": "TroyBoi", "permalink_url": "https://soundcloud.com/troyboi",
         "description": "Management: sunsetent@icloud.com\nBookings: WME"},
        {"id": 2, "kind": "user", "username": "Swerv50z", "permalink_url": "https://soundcloud.com/swerv50z"},
    ],
    "next_href": "https://api-v2.soundcloud.com/users/9/followers?offset=1764460800000,user-follow,2&limit=2",
}
# what /users/soundcloud:users:1/web-profiles answers (2026-12-04, shortened)
LINKS = [
    {"network": "instagram", "title": "Instagram", "username": "troyboi", "url": "https://www.instagram.com/troyboi"},
    {"network": "personal", "title": "Website", "username": None, "url": "https://troyboi.com"},
]


def fake_api(calls):
    def api_get(path, params=None, **kwargs):
        calls.append(path)
        if path == "/users/9/followers":
            return PAGE
        if path == "/users/soundcloud:users:1/web-profiles":
            return LINKS
        raise SoundCloudBlocked("refused")      # profile 2: the links call fails
    return api_get


def test_every_profile_carries_the_emails_of_its_bio(monkeypatch):
    calls = []
    monkeypatch.setattr(S, "api_get", fake_api(calls))
    page = S.profile_list("/users/9/followers", None, 2, "followers of user 9")
    assert [u["emails"] for u in page["users"]] == [["sunsetent@icloud.com"], []]
    assert "social_links" not in page["users"][0]
    assert page["next_cursor"] == "1764460800000,user-follow,2" and page["has_more"] is True
    assert calls == ["/users/9/followers"]                   # no extra call unless asked


def test_social_links_on_request_a_failed_call_costs_only_that_profile(monkeypatch):
    calls = []
    monkeypatch.setattr(S, "api_get", fake_api(calls))
    page = S.profile_list("/users/9/followers", None, 2, "followers of user 9", include_social_links=True)
    assert page["users"][0]["social_links"] == [
        {"network": "instagram", "title": "Instagram", "username": "troyboi", "link": "https://www.instagram.com/troyboi"},
        {"network": "personal", "title": "Website", "username": None, "link": "https://troyboi.com"},
    ]
    assert page["users"][1]["social_links"] is None
    assert sorted(calls[1:]) == ["/users/soundcloud:users:1/web-profiles", "/users/soundcloud:users:2/web-profiles"]
