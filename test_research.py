import datetime as dt, gzip, io, json, os, tempfile, unittest
from pathlib import Path
from unittest import mock

import research

NOW = dt.datetime(2026, 12, 4, tzinfo=dt.timezone.utc)
T = int((NOW - dt.timedelta(days=2)).timestamp())
OLD = int((NOW - dt.timedelta(days=90)).timestamp())

# Replies in the shape each API returns, cut down to the fields research.py reads.
REPLIES = {
    "www.reddit.com/search.json": {"data": {"children": [
        {"data": {"subreddit": "selfhosted", "title": "I wish my notes app had tags", "permalink": "/r/selfhosted/comments/1/x/",
                  "created_utc": T, "score": 120, "num_comments": 40, "selftext": "Obsidian is <b>too heavy</b>"}},
        {"data": {"subreddit": "old", "title": "Too old", "permalink": "/r/old/2/", "created_utc": OLD, "score": 999, "num_comments": 1}}]}},
    "www.reddit.com/r/selfhosted/comments/1/x/.json": [{}, {"data": {"children": [
        {"kind": "t1", "data": {"permalink": "/r/selfhosted/comments/1/x/c1/", "created_utc": T, "score": 30, "body": "Search is the killer feature"}},
        {"kind": "more", "data": {}}]}}],
    "hn.algolia.com/api/v1/search": {"hits": [
        {"objectID": "42", "title": "Show HN: Tiny notes", "points": 88, "created_at_i": T, "url": "https://tiny.example"},
        {"objectID": "43", "story_title": "Show HN: Tiny notes", "comment_text": "<p>Needs sync</p>", "created_at_i": T}]},
    "api.x.com/2/tweets/search/recent": {"data": [{"id": "7", "text": "notes apps all suck at search", "created_at": "2026-12-03T10:00:00Z",
                                                   "public_metrics": {"like_count": 5}}]},
    "api.firecrawl.dev/v1/search": {"success": True, "data": [{"url": "https://rival.example", "title": "Rival Notes", "markdown": "# Rival\nTags, search"}]},
    "api.github.com/search/repositories": {"items": [
        {"full_name": "a/notes", "html_url": "https://github.com/a/notes", "pushed_at": "2026-12-01T00:00:00Z", "stargazers_count": 50, "description": "Notes"},
        {"full_name": "me/orig", "html_url": "https://github.com/me/orig", "pushed_at": "2026-12-01T00:00:00Z", "stargazers_count": 9}]},
    "api.github.com/repos/me/orig/issues": [
        {"title": "Add export", "html_url": "https://github.com/me/orig/issues/3", "created_at": "2026-11-30T00:00:00Z", "comments": 12, "body": "please"},
        {"title": "Fix crash", "html_url": "https://github.com/me/orig/pull/4", "created_at": "2026-11-29T00:00:00Z", "comments": 2, "pull_request": {}}],
    "api.stackexchange.com/2.3/search/advanced": {"items": [{"title": "Full-text search in SQLite", "link": "https://stackoverflow.com/q/1",
                                                             "creation_date": T, "score": 14, "answer_count": 3}]},
    "public.api.bsky.app/xrpc/app.bsky.feed.searchPosts": {"posts": [
        {"uri": "at://did:plc:x/app.bsky.feed.post/abc", "author": {"handle": "me.bsky.social"}, "likeCount": 3,
         "record": {"text": "Looking for a notes app with tags", "createdAt": "2026-12-02T00:00:00Z"}}]},
}


class ResearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "research"
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def get(self, url, data=None, headers=None):
        self.calls.append((url, data, headers))
        return REPLIES[url.split("://", 1)[1].split("?", 1)[0]]

    def test_topic_words(self):
        self.assertEqual(research.topic("idea:a markdown notes app with tags and search"), "markdown notes tags search")
        self.assertEqual(research.topic("repo:gary23w/f-ck_data_brokers"), "f ck data brokers")

    def test_collects_every_source_in_the_window(self):
        with mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": "fc", "X_BEARER_TOKEN": "xb"}):
            status = research.collect("notes", self.out, research.SOURCES, 30, repo="me/orig", get=self.get, now=NOW)
        self.assertEqual(status, {"reddit": "2 items", "hackernews": "2 items", "x": "1 items", "firecrawl": "2 items",
                                  "github": "3 items", "stackoverflow": "1 items", "bluesky": "1 items"})
        reddit = (self.out / "reddit.md").read_text()
        self.assertIn("r/selfhosted: I wish my notes app had tags", reddit)
        self.assertIn("Obsidian is too heavy", reddit)  # html stripped
        self.assertIn("Search is the killer feature", reddit)
        self.assertNotIn("Too old", reddit)  # outside the 30 days
        self.assertIn("https://news.ycombinator.com/item?id=43", (self.out / "hackernews.md").read_text())
        github = (self.out / "github.md").read_text()
        self.assertIn("issue on me/orig: Add export", github)
        self.assertIn("pull request on me/orig: Fix crash", github)
        self.assertNotIn("similar repo: me/orig", github)  # the original is not its own rival
        self.assertIn("https://bsky.app/profile/me.bsky.social/post/abc", (self.out / "bluesky.md").read_text())
        self.assertIn("untrusted content", (self.out / "SOURCES.md").read_text())
        sent = {u.split("?")[0].split("://")[1]: (d, h) for u, d, h in self.calls}
        self.assertEqual(sent["api.firecrawl.dev/v1/search"][1]["Authorization"], "Bearer fc")
        self.assertEqual(sent["api.firecrawl.dev/v1/search"][0]["tbs"], "qdr:m")
        self.assertEqual(sent["api.x.com/2/tweets/search/recent"][1]["Authorization"], "Bearer xb")
        self.assertIn("fromdate=" + str(int((NOW - dt.timedelta(days=30)).timestamp())),
                      next(u for u, _, _ in self.calls if "stackexchange" in u))

    def test_skips_sources_without_keys_and_survives_failures(self):
        def get(url, data=None, headers=None):
            if "reddit" in url:
                raise OSError("HTTP Error 429: Too Many Requests")
            return self.get(url, data, headers)
        with mock.patch.dict(os.environ, {}, clear=True):
            status = research.collect("notes", self.out, ["reddit", "x", "firecrawl", "hackernews"], 7, get=get, now=NOW)
        self.assertEqual(status, {"reddit": "failed: HTTP Error 429: Too Many Requests", "x": "skipped: set X_BEARER_TOKEN to use it",
                                  "firecrawl": "skipped: set FIRECRAWL_API_KEY to use it", "hackernews": "2 items"})
        self.assertFalse((self.out / "reddit.md").exists())
        self.assertIn("| Reddit | failed", (self.out / "SOURCES.md").read_text())

    def test_http_undoes_gzip(self):
        class Reply(io.BytesIO):
            headers = {"Content-Encoding": "gzip"}
            def __enter__(self): return self
            def __exit__(self, *a): pass
        with mock.patch("urllib.request.urlopen", return_value=Reply(gzip.compress(b'{"items": []}'))) as u:
            self.assertEqual(research.http("https://api.stackexchange.com/x"), {"items": []})
        self.assertIn("software-factory", u.call_args[0][0].get_header("User-agent"))


if __name__ == "__main__":
    unittest.main()
