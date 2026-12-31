"""Offline tests for the accuracy-only Verifier Agent and its fetch_url tool."""

from __future__ import annotations

import json
import socket
import sys
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verifier  # noqa: E402
from fake_http import answering  # noqa: E402


PUBLIC_IP = "93.184.216.34"


def _web(reply: Any, *, hosts: dict[str, list[str]] | None = None, proxy: str | None = None) -> ExitStack:
    """A pretend web. Every host is on a public address unless `hosts` says otherwise."""

    def getaddrinfo(host: str, port: Any, *args: Any, **kwargs: Any) -> list[Any]:
        if host.replace(".", "").isdigit():
            ips = [host]
        else:
            ips = {"localhost": ["127.0.0.1"], **(hosts or {})}.get(host, [PUBLIC_IP])
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in ips]

    stack = ExitStack()
    stack.enter_context(patch.object(verifier.socket, "getaddrinfo", getaddrinfo))
    stack.enter_context(patch.object(verifier, "getproxies", return_value={"https": proxy} if proxy else {}))
    stack.enter_context(answering(reply))
    return stack


def _page(body: bytes, content_type: str = "text/html; charset=utf-8", status: int = 200) -> httpx2.Response:
    return httpx2.Response(status, headers={"Content-Type": content_type}, content=body)


def _tool_call(call_id: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    }


class FetchUrlTests(unittest.TestCase):
    def setUp(self) -> None:
        verifier.clear_page_cache()

    def test_fetch_url_strips_html_and_caps_length(self) -> None:
        long_body = "Clean energy facts. " * 400
        html = (
            "<html><head><title>Example Bio</title>"
            "<style>.x{color:red;}</style>"
            "<script>var secret = 'ignore me';</script>"
            "<noscript>Enable JS</noscript></head>"
            "<body><header>Site Header</header><nav>Menu Links</nav>"
            "<aside>Sidebar Ad</aside><form>Search Form</form>"
            f"<h1>Example &amp; Co.</h1><p>{long_body}</p>"
            "<footer>Copyright Footer</footer></body></html>"
        ).encode("utf-8")
        with _web(_page(html)):
            res = verifier.fetch_url(
                "https://example.org/bio",
            )

        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "live_fetch")
        self.assertEqual(res["http_status"], 200)
        self.assertLessEqual(len(res["text"]), 2000)
        self.assertIn("Example Bio", res["text"])
        self.assertIn("Example & Co.", res["text"])
        self.assertIn("Clean energy facts.", res["text"])
        for noise in ("ignore me", "color:red", "Enable JS", "Site Header", "Menu Links", "Sidebar Ad", "Search Form", "Copyright Footer"):
            self.assertNotIn(noise, res["text"])

    def test_fetch_url_rejects_404_even_with_exa_fallback(self) -> None:
        for code in (404, 410):
            with self.subTest(code=code):
                err = httpx2.Response(code)
                with _web(err):
                    res = verifier.fetch_url(
                        "https://example.org/dead",
                        cached_pages={"https://example.org/dead": "Old cached Exa snippet."},
                    )
                self.assertFalse(res["ok"])
                self.assertEqual(res["http_status"], code)
                self.assertEqual(res["source"], "live_fetch")

    def test_fetch_url_falls_back_to_exa_on_403(self) -> None:
        err = httpx2.Response(403)
        with _web(err):
            res = verifier.fetch_url(
                "https://www.example.org/article/",
                cached_pages={"https://example.org/article": "Founder of Example Labs since 2020."},
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "exa_fallback")
        self.assertEqual(res["http_status"], 403)
        self.assertEqual(res["text"], "Founder of Example Labs since 2020.")

        # Timeout / URLError also falls back to Exa for the matching URL.
        net_err = httpx2.ReadTimeout("timed out")
        with _web(net_err):
            res_timeout = verifier.fetch_url(
                "https://www.example.org/article/",
                cached_pages={"https://example.org/article": "Founder of Example Labs since 2020."},
            )
        self.assertTrue(res_timeout["ok"])
        self.assertEqual(res_timeout["source"], "exa_fallback")

        # HTTP 403 for a URL NOT in cached_pages fails closed.
        with _web(err):
            res_miss = verifier.fetch_url(
                "https://example.org/unknown",
                cached_pages={"https://example.org/other": "Different page."},
            )
        self.assertFalse(res_miss["ok"])
        self.assertEqual(res_miss["http_status"], 403)

    def test_fetch_url_falls_back_to_exa_on_pdf_or_fails_when_absent(self) -> None:
        filing_url = "https://lda.gov/filings/public/filing/abc/print/"
        exa_text = "Acme Corp reported $1.2M in lobbying expenses for Q4 2025."

        pdf_resp = _page(b"%PDF-1.4 binary bytes", content_type="application/pdf")
        with _web(pdf_resp):
            res_pdf_exa = verifier.fetch_url(
                filing_url,
                cached_pages={filing_url: exa_text},
            )
        self.assertTrue(res_pdf_exa["ok"])
        self.assertEqual(res_pdf_exa["source"], "exa_fallback")
        self.assertEqual(res_pdf_exa["text"], exa_text)

        pdf_resp_miss = _page(b"%PDF-1.4 binary bytes", content_type="application/pdf")
        with _web(pdf_resp_miss):
            res_pdf_miss = verifier.fetch_url(
                filing_url,
                cached_pages=None,
            )
        self.assertFalse(res_pdf_miss["ok"])
        self.assertEqual(res_pdf_miss["http_status"], 200)

    def test_fetch_url_blocks_non_https_and_private_hosts(self) -> None:
        blocked_urls = [
            "http://example.com/page",
            "file:///etc/passwd",
            "https://localhost/a",
            "https://127.0.0.1/a",
            "https://169.254.169.254/latest/meta-data/",
        ]
        seen: list[httpx2.Request] = []

        def server(request: httpx2.Request) -> httpx2.Response:
            seen.append(request)
            return _page(b"secret")

        for url in blocked_urls + ["not a link", "https://", "https://printer.local/", "https://api.internal./x"]:
            with self.subTest(url=url), _web(server):
                res = verifier.fetch_url(url, cached_pages={url: "Old passage."})
                self.assertFalse(res["ok"])
                self.assertEqual(res["source"], "blocked")
        for ips in (["10.0.0.1"], ["::1"], ["::ffff:10.0.0.1"], ["100.64.0.1"], [PUBLIC_IP, "10.0.0.1"], []):
            for proxy in (None, "http://127.0.0.1:9"):
                with self.subTest(ips=ips, proxy=proxy), _web(server, hosts={"alias.example.org": ips}, proxy=proxy):
                    res = verifier.fetch_url("https://alias.example.org/a")
                    self.assertFalse(res["ok"])
                    self.assertEqual(res["source"], "blocked")
        self.assertEqual(seen, [])

    def test_fetch_url_checks_every_redirect(self) -> None:
        for target in ("https://internal.example.org/secret", "http://example.org/downgrade", "https://127.0.0.1/", "file:///etc/passwd"):
            seen: list[str] = []

            def server(request: httpx2.Request) -> httpx2.Response:
                seen.append(request.headers["Host"])
                return httpx2.Response(302, headers={"Location": target})

            with self.subTest(target=target), _web(server, hosts={"internal.example.org": ["10.0.0.1"]}):
                res = verifier.fetch_url("https://example.org/start", cached_pages={"https://example.org/start": "Old."})
                self.assertFalse(res["ok"])
                self.assertEqual(res["source"], "blocked")
                self.assertEqual(seen, ["example.org"])

    def test_fetch_url_follows_a_public_redirect_but_not_a_loop(self) -> None:
        def server(request: httpx2.Request) -> httpx2.Response:
            if request.url.path == "/new":
                return _page(b"<p>Moved here.</p>")
            return httpx2.Response(301, headers={"Location": "/loop" if request.url.path == "/loop" else "/new"})

        with _web(server):
            res = verifier.fetch_url("https://example.org/old")
            loop = verifier.fetch_url("https://example.org/loop", cached_pages={"https://example.org/loop": "Old."})
        self.assertEqual((res["text"], res["final_url"]), ("Moved here.", "https://example.org/new"))
        self.assertFalse(loop["ok"])

    def test_fetch_url_connects_to_the_address_it_checked(self) -> None:
        # Otherwise a site could answer the check with a public address and the connection with a private one.
        seen: list[httpx2.Request] = []

        def server(request: httpx2.Request) -> httpx2.Response:
            seen.append((request.url.host, request.headers["Host"], request.extensions["sni_hostname"]))
            return httpx2.ConnectError("no IPv6") if ":" in request.url.host else _page(b"<p>Hi</p>")

        with _web(server, hosts={"example.org": ["2606:2800:220:1::1", PUBLIC_IP]}):
            self.assertTrue(verifier.fetch_url("https://example.org/")["ok"])
        self.assertEqual(seen, [("2606:2800:220:1::1", "example.org", "example.org"), (PUBLIC_IP, "example.org", "example.org")])

    def test_fetch_url_accepts_a_port_and_stray_spaces(self) -> None:
        seen: list[tuple[str, int | None]] = []

        def server(request: httpx2.Request) -> httpx2.Response:
            seen.append((request.headers["Host"], request.url.port))
            return _page(b"<p>Hi</p>")

        with _web(server):
            self.assertTrue(verifier.fetch_url(" https://example.org/a ")["ok"])
            self.assertTrue(verifier.fetch_url("https://example.org:8443/a")["ok"])
        self.assertEqual(seen, [("example.org", None), ("example.org:8443", 8443)])

    def test_fetch_url_cuts_a_huge_page_instead_of_loading_it(self) -> None:
        pulled = []

        def endless() -> Any:
            for _ in range(1000):
                pulled.append(1)
                yield b"word " * 20_000

        with _web(httpx2.Response(200, headers={"Content-Type": "text/plain"}, content=endless())):
            res = verifier.fetch_url("https://example.org/huge", max_chars=None)
        self.assertLessEqual(len(res["text"]), verifier.MAX_RESPONSE_BYTES)
        self.assertLess(len(pulled), 150)  # 100 KB each, so far short of the 1,000 on offer.

    def test_html_text_keeps_words_whole_and_blocks_apart(self) -> None:
        html = "<nav>Menu<p>Hello, <b>co</b>-founder of <a>Acme</a></p></nav><p>Hello, <b>co</b>-founder of <a>Acme</a>.</p><table><tr><td>2021</td><td>CEO</td></tr></table>"
        self.assertEqual(verifier._html_to_text(html), "Hello, co-founder of Acme.\n2021\nCEO")

    def test_cleanup_that_would_empty_a_page_is_undone(self) -> None:
        """Whatever tag a site wraps its page in, the text must survive (D130)."""
        text = "Most people do not need a multivitamin. " * 20
        for tag in ("form", "header", "aside", "nav"):
            with self.subTest(tag=tag):
                html = f"<script>code()</script><{tag}><div>{text}</div></{tag}><p>Contact</p>"
                got = verifier._html_to_text(html)
                self.assertIn("Most people do not need a multivitamin.", got)
                self.assertNotIn("code()", got)

    def test_a_long_page_is_read_to_the_end(self) -> None:
        """Shop pages put megabytes of code before their products (D130)."""
        html = "<script>" + "x" * 4_000_000 + "</script><p>PhytoMulti, $42.95</p>"
        with _web(_page(html.encode())):
            self.assertEqual(verifier.fetch_url("https://example.org/shop")["text"], "PhytoMulti, $42.95")

    def test_a_page_with_less_text_than_the_search_saw_uses_the_search_text(self) -> None:
        """PubMed Central answers a program with a short robot check and HTTP 200 (D130)."""
        url, passage = "https://example.org/paper", "No human trial has measured this. " * 10
        with _web(_page(b"<p>Checking your browser</p>")):
            got = verifier.fetch_url(url, cached_pages={url: passage})
        self.assertEqual((got["source"], got["text"]), ("exa_fallback", passage.strip()))
        with _web(_page(f"<p>{passage} More.</p>".encode())):
            self.assertEqual(verifier.fetch_url(url, cached_pages={url: passage})["source"], "live_fetch")
        with _web(_page(b"<p>Checking your browser</p>")):
            self.assertEqual(verifier.fetch_url(url)["source"], "live_fetch")

    def test_fetch_url_find_returns_intro_and_buried_match(self) -> None:
        filler = "".join(f"<p>Mark Hyman section {i}: general nutrition background and public lectures across many decades.</p>" for i in range(60))
        html = (
            "<html><head><title>Mark Hyman - Bio</title></head><body>"
            "<h1>Mark Hyman</h1>"
            "<p>Mark Hyman is an American physician and author.</p>"
            f"{filler}"
            "<p>In 2022, Mark Hyman co-founded Function Health, a diagnostic lab testing company.</p>"
            "<p>He later wrote several books on preventive medicine.</p>"
            "</body></html>"
        ).encode("utf-8")
        self.assertGreater(len(html), 6000)

        with _web(_page(html)):
            res = verifier.fetch_url(
                "https://example.org/wiki/mark_hyman",
                find="Function Health",
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "live_fetch")
        self.assertEqual(res.get("find"), "Function Health")
        self.assertLessEqual(len(res["text"]), 2000)
        self.assertIn("Mark Hyman", res["text"])
        self.assertIn("American physician and author", res["text"])
        self.assertIn("co-founded Function Health", res["text"])
        self.assertNotIn("note", res)

    def test_fetch_url_find_missing_term_returns_opening_and_note(self) -> None:
        filler = "".join(f"<p>Mark Hyman section {i}: general nutrition background and public lectures across many decades.</p>" for i in range(60))
        html = (
            "<html><head><title>Mark Hyman - Bio</title></head><body>"
            "<h1>Mark Hyman</h1>"
            "<p>Mark Hyman is an American physician and author.</p>"
            f"{filler}"
            "<p>In 2022, Mark Hyman co-founded Function Health.</p>"
            "</body></html>"
        ).encode("utf-8")
        self.assertGreater(len(html), 6000)

        with _web(_page(html)):
            res = verifier.fetch_url(
                "https://example.org/wiki/mark_hyman",
                find="collagen",
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "live_fetch")
        self.assertEqual(res.get("find"), "collagen")
        self.assertLessEqual(len(res["text"]), 2000)
        self.assertIn("American physician and author", res["text"])
        self.assertIn("no match", res.get("note", "").lower())
        self.assertIn("collagen", res.get("note", "").lower())

    def test_fetch_url_find_works_on_exa_fallback(self) -> None:
        filler = "\n".join(f"Background paragraph {i} covering general wellness advice and speaking events." for i in range(80))
        cached = f"Mark Hyman overview.\n{filler}\nIn 2022, Mark Hyman co-founded Function Health.\n"
        self.assertGreater(len(cached), 4000)
        err = httpx2.Response(403)

        with _web(err):
            res = verifier.fetch_url(
                "https://example.org/blocked",
                find="Function Health",
                cached_pages={"https://example.org/blocked": cached},
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "exa_fallback")
        self.assertEqual(res["http_status"], 403)
        self.assertEqual(res.get("find"), "Function Health")
        self.assertLessEqual(len(res["text"]), 2000)
        self.assertIn("Mark Hyman overview", res["text"])
        self.assertIn("co-founded Function Health", res["text"])

    def test_fetch_url_caches_successful_live_fetch_by_canonical_url(self) -> None:
        verifier.clear_page_cache()
        calls = 0

        def reply(_request: httpx2.Request) -> httpx2.Response:
            nonlocal calls
            calls += 1
            return _page(b"<html><body><p>Clinical trial found no effect on migraines.</p></body></html>")

        with _web(reply):
            first = verifier.fetch_url("https://example.gov/page#top")
            second = verifier.fetch_url("https://example.gov/page")
        self.assertTrue(first["ok"] and second["ok"])
        self.assertEqual(calls, 1)
        self.assertIn("no effect on migraines", second["text"])

        verifier.clear_page_cache()
        with _web(reply):
            third = verifier.fetch_url("https://example.gov/page")
        self.assertTrue(third["ok"])
        self.assertEqual(calls, 2)

    def test_fetch_url_deduplicates_concurrent_in_flight_fetches(self) -> None:
        verifier.clear_page_cache()
        calls = 0
        entered = threading.Event()
        release = threading.Event()

        def reply(_request: httpx2.Request) -> httpx2.Response:
            nonlocal calls
            calls += 1
            entered.set()
            release.wait(2.0)
            return _page(b"<html><body><p>Shared evidence page text.</p></body></html>")

        results: list[dict[str, Any]] = []
        with _web(reply):
            t1 = threading.Thread(target=lambda: results.append(verifier.fetch_url("https://example.gov/shared")))
            t2 = threading.Thread(target=lambda: results.append(verifier.fetch_url("https://example.gov/shared")))
            t1.start()
            self.assertTrue(entered.wait(2.0))
            t2.start()
            release.set()
            t1.join(2.0)
            t2.join(2.0)
        self.assertEqual(calls, 1)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(r["ok"] and r["source"] == "live_fetch" and "Shared evidence" in r["text"] for r in results))

    def test_fetch_url_never_caches_errors_bot_blocks_or_exa_fallbacks(self) -> None:
        verifier.clear_page_cache()
        responses = [
            httpx2.Response(403),
            httpx2.Response(404),
            httpx2.ReadTimeout("timed out"),
            _page(b"<html><body><p>Live page loaded on retry.</p></body></html>"),
        ]
        calls = 0

        def reply(_request: httpx2.Request) -> httpx2.Response:
            nonlocal calls
            item = responses[calls]
            calls += 1
            if isinstance(item, Exception):
                raise item
            return item

        fallback = {"https://example.gov/flaky": "Short Exa snippet."}
        with _web(reply):
            r403 = verifier.fetch_url("https://example.gov/flaky", cached_pages=fallback)
            r404 = verifier.fetch_url("https://example.gov/flaky", cached_pages=fallback)
            rto = verifier.fetch_url("https://example.gov/flaky", cached_pages=fallback)
            r200 = verifier.fetch_url("https://example.gov/flaky", cached_pages=fallback)
        self.assertEqual(calls, 4)
        self.assertEqual(r403["source"], "exa_fallback")
        self.assertFalse(r404["ok"])
        self.assertEqual(rto["source"], "exa_fallback")
        self.assertTrue(r200["ok"])
        self.assertEqual(r200["source"], "live_fetch")
        self.assertIn("Live page loaded on retry", r200["text"])

    def test_fetch_url_cache_respects_ttl_and_lru_bound(self) -> None:
        verifier.clear_page_cache()
        now = [1000.0]
        calls = 0

        def reply(request: httpx2.Request) -> httpx2.Response:
            nonlocal calls
            calls += 1
            return _page(f"<html><body><p>Body for {request.url.path} call {calls}</p></body></html>".encode())

        with _web(reply), patch.object(verifier.time, "monotonic", side_effect=lambda: now[0]):
            verifier.fetch_url("https://example.gov/ttl")
            self.assertEqual(calls, 1)
            now[0] += verifier.PAGE_CACHE_TTL_SEC + 1.0
            verifier.fetch_url("https://example.gov/ttl")
            self.assertEqual(calls, 2)

            verifier.clear_page_cache()
            calls = 0
            with patch.object(verifier, "PAGE_CACHE_MAX", 2):
                verifier.fetch_url("https://example.gov/u1")
                verifier.fetch_url("https://example.gov/u2")
                verifier.fetch_url("https://example.gov/u1")  # Touch u1 so u2 is LRU.
                verifier.fetch_url("https://example.gov/u3")  # Evicts u2.
                self.assertEqual(calls, 3)
                verifier.fetch_url("https://example.gov/u1")  # Still cached.
                self.assertEqual(calls, 3)
                verifier.fetch_url("https://example.gov/u2")  # Evicted -> re-fetched.
                self.assertEqual(calls, 4)

    def test_fetch_url_malformed_url_returns_blocked_instead_of_raising(self) -> None:
        res = verifier.fetch_url("https://[::1")
        self.assertFalse(res["ok"])
        self.assertEqual(res["source"], "blocked")


class VerifierAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        verifier.clear_page_cache()

    def test_verifier_cannot_approve_when_no_page_loaded(self) -> None:
        seen_messages: list[list[dict[str, Any]]] = []
        replies = [
            _tool_call("c2", "search_page", {"url": "https://example.org/bio"}),
            _tool_call("c3", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "Page confirms role.", "verified_urls": ["https://example.org/bio"]}),
        ]

        def ask(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen_messages.append(json.loads(json.dumps(messages)))
            return replies.pop(0)

        def fetcher(url: str) -> dict[str, Any]:
            return {"ok": True, "url": url, "source": "live_fetch", "http_status": 200, "text": "Ira Lake co-founded Orange Labs."}

        result = verifier.verify_finding(
            creator_name="Ira Lake",
            handle="iralake",
            badge="Orange Labs co-founder",
            takeaway="Ira Lake co-founded Orange Labs.",
            cited_urls=["https://example.org/bio"],
            ask=ask,
            fetcher=fetcher,
        )
        self.assertTrue(result.supported)
        self.assertEqual(result.status, "approved")
        self.assertEqual(result.verified_urls, ["https://example.org/bio"])

        # Approving after only failed fetches must fail closed as unverified_source.
        fail_replies = [
            _tool_call("f1", "search_page", {"url": "https://example.org/404"}),
            _tool_call("f2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "Trying to approve anyway.", "verified_urls": ["https://example.org/404"]}),
        ]

        result_unverified = verifier.verify_finding(
            creator_name="Ira Lake",
            handle="iralake",
            badge="Orange Labs co-founder",
            takeaway="Ira Lake co-founded Orange Labs.",
            cited_urls=["https://example.org/404"],
            ask=lambda msgs, tools: fail_replies.pop(0),
            fetcher=lambda url: {"ok": False, "url": url, "source": "live_fetch", "http_status": 404, "error": "HTTP 404"},
        )
        self.assertFalse(result_unverified.supported)
        self.assertEqual(result_unverified.status, "unverified_source")

    def test_verifier_approves_paraphrase_and_clean_energy(self) -> None:
        cases = [
            (
                "Logan Paul",
                "loganpaul",
                "PRIME Hydration co-founder",
                "Logan Paul co-founded PRIME Hydration.",
                "https://example.org/prime",
                "Prime was co-founded by Logan Paul and KSI.",
            ),
            (
                "Sierra Club",
                "sierraclub",
                "Clean energy lobbying",
                "Sierra Club reported $500K in lobbying expenses on clean energy bills in Q4 2025.",
                "https://example.org/sierra",
                "Sierra Club reported $500,000 in lobbying expenses for Q4 2025 on clean energy bills.",
            ),
        ]
        for name, handle, badge, takeaway, url, page_text in cases:
            with self.subTest(handle=handle):
                replies = [
                    _tool_call("t1", "search_page", {"url": url}),
                    _tool_call("t2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "Supported by page text.", "verified_urls": [url]}),
                ]
                res = verifier.verify_finding(
                    creator_name=name,
                    handle=handle,
                    badge=badge,
                    takeaway=takeaway,
                    cited_urls=[url],
                    ask=lambda msgs, tools: replies.pop(0),
                    fetcher=lambda u, txt=page_text: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": txt},
                )
                self.assertTrue(res.supported)
                self.assertEqual(res.status, "approved")

    def test_verifier_rejects_role_subject_and_extra_claim(self) -> None:
        cases = [
            ("founder_vs_ceo", "Orange Labs CEO", "Ira Lake runs Orange Labs as CEO.", "Role says co-founder, not CEO."),
            ("podcast_vs_cohost", "Co-founder Crooked Media", "Pod Save America co-founded Crooked Media.", "Source names host Jon Favreau, not the podcast."),
            ("extra_collagen", "Ancient Nutrition co-founder", "Josh Axe co-founded Ancient Nutrition, which sells collagen.", "Page does not mention collagen."),
        ]
        for label, badge, takeaway, reason in cases:
            with self.subTest(label=label):
                url = f"https://example.org/{label}"
                replies = [
                    _tool_call("t1", "search_page", {"url": url}),
                    _tool_call("t2", "submit_verification", {"supported": False, "reason": reason, "verified_urls": []}),
                ]
                res = verifier.verify_finding(
                    creator_name="Creator",
                    handle="creator",
                    badge=badge,
                    takeaway=takeaway,
                    cited_urls=[url],
                    ask=lambda msgs, tools: replies.pop(0),
                    fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "Evidence text."},
                )
                self.assertFalse(res.supported)
                self.assertEqual(res.status, "rejected")
                self.assertEqual(res.reason, reason)

    def test_verifier_prompt_omits_topic_and_researcher_quote(self) -> None:
        captured: list[dict[str, Any]] = []
        replies = [
            _tool_call("t1", "search_page", {"url": "https://example.org/bio"}),
            _tool_call("t2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "Confirmed.", "verified_urls": ["https://example.org/bio"]}),
        ]

        def ask(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            if not captured:
                captured.extend(messages)
            return replies.pop(0)

        verifier.verify_finding(
            creator_name="Dave Ramsey",
            handle="daveramsey",
            badge="Ramsey founder",
            takeaway="Dave Ramsey founded Ramsey Solutions.",
            cited_urls=["https://example.org/bio"],
            ask=ask,
            fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "Dave Ramsey founded Ramsey Solutions."},
        )
        initial_text = json.dumps(captured)
        self.assertNotIn("topic", initial_text.lower())
        self.assertNotIn("quote", initial_text.lower())
        self.assertIn("Dave Ramsey", initial_text)
        self.assertIn("daveramsey", initial_text)
        self.assertIn("Ramsey founder", initial_text)
        self.assertIn("https://example.org/bio", initial_text)

    def test_verifier_fails_closed_on_error_or_malformed_answer(self) -> None:
        def raising_ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            raise RuntimeError("boom")

        res_err = verifier.verify_finding(
            creator_name="A", handle="a", badge="B", takeaway="C", cited_urls=["https://example.org/a"],
            ask=raising_ask, fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "ok"},
        )
        self.assertFalse(res_err.supported)
        self.assertEqual(res_err.status, "error")

        res_bad_json = verifier.verify_finding(
            creator_name="A", handle="a", badge="B", takeaway="C", cited_urls=["https://example.org/a"],
            ask=lambda msgs, tools: {"role": "assistant", "content": "not json at all"},
            fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "ok"},
        )
        self.assertFalse(res_bad_json.supported)
        self.assertIn(res_bad_json.status, {"invalid", "error"})

        bad_bool_replies = [
            _tool_call("t1", "search_page", {"url": "https://example.org/a"}),
            _tool_call("t2", "submit_verification", {"supported": "true", "reason": "string bool", "verified_urls": ["https://example.org/a"]}),
        ]
        res_bad_bool = verifier.verify_finding(
            creator_name="A", handle="a", badge="B", takeaway="C", cited_urls=["https://example.org/a"],
            ask=lambda msgs, tools: bad_bool_replies.pop(0),
            fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "ok"},
        )
        self.assertFalse(res_bad_bool.supported)
        self.assertEqual(res_bad_bool.status, "invalid")

        loop_ask = lambda msgs, tools: _tool_call("x", "search_page", {"url": "https://example.org/a"})
        res_exhausted = verifier.verify_finding(
            creator_name="A", handle="a", badge="B", takeaway="C", cited_urls=["https://example.org/a"],
            ask=loop_ask,
            fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "ok"},
        )
        self.assertFalse(res_exhausted.supported)
        self.assertEqual(res_exhausted.status, "error")

    def check(self, cited: list[str], fetcher: Any, **options: Any) -> tuple[Any, list[Any]]:
        """Approve at once, and return the result with the pages the verifier was handed."""
        seen: list[Any] = []

        def ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen.append(json.loads(msgs[1]["content"])["pages"])
            return _tool_call("1", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "ok", "verified_urls": cited})

        result = verifier.verify_finding(creator_name="A", handle="a", badge="B", takeaway="C", cited_urls=cited,
                                         ask=ask, fetcher=fetcher, **options)
        return result, seen

    def test_every_cited_page_is_opened_at_once_before_the_verifier_starts(self) -> None:
        cited = [f"https://example.org/{n}" for n in range(4)]
        together = threading.Barrier(4, timeout=3)  # Breaks unless all four are open at the same time.

        def fetcher(url: str) -> dict[str, Any]:
            together.wait()
            return {"ok": True, "url": url, "source": "live_fetch", "http_status": 200, "text": f"Text of {url}"}

        result, seen = self.check(cited, fetcher, page_notes={cited[1]: "Shows the founder"})
        self.assertEqual(len(seen), 1)
        self.assertEqual([page["text"] for page in seen[0]], [f"Text of {url}" for url in cited])
        self.assertEqual([page.get("researcher_says") for page in seen[0]], [None, "Shows the founder", None, None])
        self.assertEqual(result.verified_urls, cited)
        self.assertEqual([fetch["url"] for fetch in result.fetches], cited)

    def test_a_slow_page_is_replaced_by_what_the_search_saw(self) -> None:
        slow, unseen, quick = (f"https://example.org/{name}" for name in ("slow", "unseen", "quick"))
        done = threading.Event()
        self.addCleanup(done.set)

        def fetcher(url: str) -> dict[str, Any]:
            if url != quick:
                done.wait(10)
            return {"ok": True, "url": url, "source": "live_fetch", "http_status": 200, "text": "Live."}

        with patch.object(verifier, "WAIT_WITH_PASSAGE", 0.1), patch.object(verifier, "WAIT_WITHOUT", 0.2):
            result, seen = self.check([slow, unseen, quick], fetcher, cached_pages={slow: "From the search."})
        self.assertEqual([page.get("text") for page in seen[0]], ["From the search.", None, "Live."])
        self.assertEqual(result.verified_urls, [slow, quick])

    def shorten(self, *shorter: Any, details: Any = None, **options: Any) -> tuple[Any, list[Any]]:
        """Approve with each of these shortened takeaways in turn."""
        seen: list[Any] = []

        def ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen.append(json.loads(json.dumps(msgs)))
            return _tool_call(str(len(seen)), "submit_verification", {
                "details": details or [{"words": "Ira Lake", "proof": "Ira Lake"}],
                "supported": True, "reason": "ok", "verified_urls": [], "shortened_takeaway": shorter[len(seen) - 1]})

        url = "https://example.org/store"
        return verifier.verify_finding(
            creator_name="Ira Lake", handle="a", badge="Lake Store founder", cited_urls=[url], ask=ask,
            takeaway="Ira Lake founded Lake Store, which sells thyroid pills, tea, and a paid report.",
            fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "Pills."}, **options), seen

    def test_an_unproven_extra_is_cut_and_the_tie_kept(self) -> None:
        result, seen = self.shorten("Ira Lake founded Lake Store, which sells thyroid pills and tea.")
        self.assertEqual((result.status, len(seen)), ("approved", 1))
        self.assertEqual(result.shortened_takeaway, "Ira Lake founded Lake Store, which sells thyroid pills and tea.")

    def test_nothing_to_cut_leaves_the_takeaway_alone(self) -> None:
        for unchanged in (None, "", "Ira Lake founded Lake Store, which sells thyroid pills, tea, and a paid report."):
            result, _ = self.shorten(unchanged)
            self.assertEqual((result.status, result.shortened_takeaway), ("approved", None))

    def test_the_verifier_can_only_remove_words(self) -> None:
        good = "Ira Lake founded Lake Store, which sells tea."
        for added in ("Ira Lake founded and owns Lake Store.", "Lake Store founded Ira Lake.", 7):
            result, seen = self.shorten(added, good)
            self.assertIn("Only remove words", seen[1][-1]["content"])
            self.assertEqual(result.shortened_takeaway, good)
        result, _ = self.shorten(*["He owns a bank."] * verifier.MAX_TURNS)
        self.assertFalse(result.supported)

    def test_a_part_found_unproven_cannot_stay(self) -> None:
        """In the first real test, the model approved a "paid" report that no page mentions, and left it in (D132)."""
        full, good = None, "Ira Lake founded Lake Store, which sells thyroid pills and tea."
        for part in ({"words": "paid", "proof": None}, {"words": "a paid report", "proof": ""},
                     {"words": "paid report", "proof": None}):
            result, seen = self.shorten(full, good, details=[{"words": "Ira Lake", "proof": "Ira Lake"}, part])
            self.assertIn("still there", seen[1][-1]["content"])
            self.assertEqual((result.status, result.shortened_takeaway), ("approved", good))

    def test_a_tie_is_not_approved_without_checking_its_parts(self) -> None:
        for details in ("all proven", [{"proof": "x"}], ["x"]):
            result, seen = self.shorten(*[None] * verifier.MAX_TURNS, details=details)
            self.assertIn("List every part", seen[1][-1]["content"])
            self.assertFalse(result.supported)

    def test_a_claim_note_is_never_shortened(self) -> None:
        result, _ = self.shorten("Ira Lake founded Lake Store.", system_prompt="claims", can_shorten=False)
        self.assertEqual((result.status, result.shortened_takeaway), ("approved", None))

    def test_the_model_is_not_asked_when_no_page_opened(self) -> None:
        result, seen = self.check(["https://example.org/a"], lambda url: {"ok": False, "url": url, "http_status": 404})
        self.assertEqual((result.status, seen), ("unverified_source", []))

    def test_verifier_failover_reuses_cached_fetches(self) -> None:
        fetch_calls: list[str] = []
        chat_calls: list[tuple[str, str | None]] = []

        def fake_chat(provider: str, model: str | None, messages: list[dict[str, Any]], tools: list[dict[str, Any]], wait_for_quota: bool = False) -> dict[str, Any]:
            chat_calls.append((provider, model))
            if provider == "gemini":
                if sum(1 for p, _ in chat_calls if p == "gemini") == 1:
                    return _tool_call("g1", "search_page", {"url": "https://example.org/bio"})
                raise verifier.llm.QuotaError("402")
            if sum(1 for p, _ in chat_calls if p == "groq") == 1:
                return _tool_call("q1", "search_page", {"url": "https://example.org/bio"})
            return _tool_call("q2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "Confirmed.", "verified_urls": ["https://example.org/bio"]})

        def fetcher(url: str) -> dict[str, Any]:
            fetch_calls.append(url)
            return {"ok": True, "url": url, "source": "live_fetch", "http_status": 200, "text": "Confirmed bio."}

        with (
            patch.object(verifier.llm, "has_key", return_value=True),
            patch.object(verifier.llm, "chat_with_tools", side_effect=fake_chat),
        ):
            res = verifier.verify_finding(
                creator_name="A",
                handle="a",
                badge="B",
                takeaway="C",
                cited_urls=["https://example.org/bio"],
                provider="gemini",
                allow_backup=True,
                fetcher=fetcher,
            )

        self.assertTrue(res.supported)
        self.assertEqual(res.status, "approved")
        self.assertEqual(res.provider_used, "groq")
        self.assertEqual(chat_calls[-1], ("groq", "openai/gpt-oss-20b"))
        self.assertEqual(len(fetch_calls), 1)

    def test_verifier_tool_exposes_find_and_supports_explicit_and_auto_focus(self) -> None:

        props = verifier.SEARCH_PAGE_TOOL["function"]["parameters"]["properties"]
        self.assertIn("find", props)

        # (a) Explicit find passed by the Verifier model.
        filler = "".join(f"<p>Paul Saladino section {i}: nutrition commentary, podcast episodes, and diet books.</p>" for i in range(80))
        saladino_html = (
            "<html><head><title>Paul Saladino</title></head><body>"
            "<h1>Paul Saladino</h1>"
            "<p>Paul Saladino is a physician and author.</p>"
            f"{filler}"
            "<p>Paul Saladino founded Heart &amp; Soil, a supplement company selling organ capsules.</p>"
            "</body></html>"
        ).encode("utf-8")
        self.assertGreater(len(saladino_html), 6000)

        seen_explicit: list[list[dict[str, Any]]] = []
        explicit_replies = [
            _tool_call("e1", "search_page", {"url": "https://example.org/saladino", "find": "Heart & Soil"}),
            _tool_call("e2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "Page confirms founder role.", "verified_urls": ["https://example.org/saladino"]}),
        ]

        def ask_explicit(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen_explicit.append(json.loads(json.dumps(msgs)))
            return explicit_replies.pop(0)

        with _web(_page(saladino_html)):
            res_exp = verifier.verify_finding(
                creator_name="Paul Saladino",
                handle="paulsaladinomd",
                badge="Heart & Soil founder",
                takeaway="Paul Saladino founded Heart & Soil.",
                cited_urls=["https://example.org/saladino"],
                provider="groq",
                ask=ask_explicit,
            )

        self.assertTrue(res_exp.supported)
        tool_msg_exp = json.loads(seen_explicit[1][-1]["content"])
        self.assertLessEqual(len(tool_msg_exp["text"]), 2000)
        self.assertIn("founded Heart & Soil", tool_msg_exp["text"])

        # (b) Omitted find automatically focuses using badge + takeaway IDF ranking.
        hyman_filler = "".join(f"<p>Mark Hyman section {i}: physician commentary, books, and public talks.</p>" for i in range(80))
        hyman_html = (
            "<html><head><title>Mark Hyman</title></head><body>"
            "<h1>Mark Hyman</h1>"
            "<p>Mark Hyman is an American physician and author.</p>"
            f"{hyman_filler}"
            "<p>In 2022, Mark Hyman co-founded Function Health, a lab testing service.</p>"
            "</body></html>"
        ).encode("utf-8")
        self.assertGreater(len(hyman_html), 6000)

        seen_auto: list[list[dict[str, Any]]] = []
        auto_replies = [
            _tool_call("a1", "search_page", {"url": "https://example.org/wiki/mark_hyman"}),
            _tool_call("a2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "Page confirms co-founder role.", "verified_urls": ["https://example.org/wiki/mark_hyman"]}),
        ]

        def ask_auto(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen_auto.append(json.loads(json.dumps(msgs)))
            return auto_replies.pop(0)

        with _web(_page(hyman_html)):
            res_auto = verifier.verify_finding(
                creator_name="Mark Hyman",
                handle="drmarkhyman",
                badge="Function Health co-founder",
                takeaway="Mark Hyman co-founded Function Health in 2022.",
                cited_urls=["https://example.org/wiki/mark_hyman"],
                provider="groq",
                ask=ask_auto,
            )

        self.assertTrue(res_auto.supported)
        tool_msg_auto = json.loads(seen_auto[1][-1]["content"])
        self.assertLessEqual(len(tool_msg_auto["text"]), 2000)
        self.assertIn("American physician and author", tool_msg_auto["text"])
        self.assertIn("co-founded Function Health", tool_msg_auto["text"])

    def test_verify_finding_blends_generic_find_with_badge_and_takeaway(self) -> None:

        early_section = (
            "<p>Mark Hyman is a founder of The UltraWellness Center and writes bestselling nutrition books.</p>"
        )
        filler = "".join(
            f"<p>Section {i}: Functional medicine talks, podcasts, recipes, and commentary on chronic care.</p>"
            for i in range(65)
        )
        late_section = (
            "<p>In 2021, Mark Hyman co-founded Function Health and serves as chief medical officer.</p>"
        )
        wiki_html = f"<html><body><h1>Mark Hyman</h1>{early_section}{filler}{late_section}</body></html>".encode("utf-8")
        self.assertGreater(len(wiki_html), 5000)

        seen: list[list[dict[str, Any]]] = []
        replies = [
            _tool_call("f1", "search_page", {"url": "https://example.org/wiki/mark_hyman", "find": "co-founder"}),
            _tool_call("f2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "Confirmed.", "verified_urls": ["https://example.org/wiki/mark_hyman"]}),
        ]

        def ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen.append(json.loads(json.dumps(msgs)))
            return replies.pop(0)

        with _web(_page(wiki_html)):
            res = verifier.verify_finding(
                creator_name="Mark Hyman",
                handle="drmarkhyman",
                badge="Function Health co-founder",
                takeaway="Mark Hyman co-founded Function Health in 2021.",
                cited_urls=["https://example.org/wiki/mark_hyman"],
                provider="groq",
                ask=ask,
            )

        self.assertTrue(res.supported)
        tool_msg = json.loads(seen[1][-1]["content"])
        self.assertLessEqual(len(tool_msg["text"]), 2000)
        self.assertIn("Function Health", tool_msg["text"])
        self.assertIn("2021", tool_msg["text"])

    def test_verify_finding_explicit_find_miss_still_sets_note(self) -> None:
        long_text = "Opening intro about Example Person. " + ("General biography notes. " * 200)
        direct = verifier._format_page_result(
            {"ok": True, "url": "https://example.org/bio", "source": "live_fetch", "http_status": 200, "text": long_text},
            find="NonexistentPhraseXYZ",
            default_query=None,
            max_chars=2000,
        )
        self.assertIn("No match for 'NonexistentPhraseXYZ' on full page; showing opening text.", direct.get("note", ""))

        seen: list[list[dict[str, Any]]] = []
        replies = [
            _tool_call("f1", "search_page", {"url": "https://example.org/bio", "find": "NonexistentPhraseXYZ"}),
            _tool_call("f2", "submit_verification", {"supported": False, "reason": "Missing.", "verified_urls": []}),
        ]

        def ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen.append(json.loads(json.dumps(msgs)))
            return replies.pop(0)

        verifier.verify_finding(
            creator_name="Example Person",
            handle="exampleperson",
            badge="Acme founder",
            takeaway="Founded Acme.",
            cited_urls=["https://example.org/bio"],
            provider="groq",
            ask=ask,
            fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": long_text + " Founded Acme."},
        )
        tool_msg = json.loads(seen[1][-1]["content"])
        self.assertIn("NonexistentPhraseXYZ", tool_msg.get("note", ""))
        self.assertIn("Founded Acme.", tool_msg["text"])

    def test_verify_finding_uses_larger_excerpt_budget_for_gemini_and_openrouter_than_groq(self) -> None:
        page_text = "Intro paragraph. " + ("Detailed evidence sentence. " * 165)  # ~4600 chars
        self.assertGreater(len(page_text), 4000)
        self.assertLess(len(page_text), 6000)

        for provider, expect_full in (("gemini", True), ("openrouter", True), ("groq", False)):
            with self.subTest(provider=provider):
                seen: list[list[dict[str, Any]]] = []
                replies = [
                    _tool_call("f1", "search_page", {"url": "https://example.org/doc"}),
                    _tool_call("f2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "ok", "verified_urls": ["https://example.org/doc"]}),
                ]

                def ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]], _seen=seen, _rep=replies) -> dict[str, Any]:
                    _seen.append(json.loads(json.dumps(msgs)))
                    return _rep.pop(0)

                verifier.verify_finding(
                    creator_name="A", handle="a", badge="B", takeaway="C",
                    cited_urls=["https://example.org/doc"],
                    provider=provider,  # type: ignore[arg-type]
                    ask=ask,
                    fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": page_text},
                )
                tool_msg = json.loads(seen[1][-1]["content"])
                if expect_full:
                    self.assertEqual(len(tool_msg["text"]), len(page_text.strip()))
                else:
                    self.assertLessEqual(len(tool_msg["text"]), 2000)

        # Failover gemini -> groq trims cached full page per provider with 1 fetch.
        fetch_calls: list[str] = []
        seen_by_provider: dict[str, str] = {}
        gemini_turn = 0
        groq_turn = 0

        def fake_chat(provider: str, model: str | None, messages: list[dict[str, Any]], tools: list[dict[str, Any]], wait_for_quota: bool = False) -> dict[str, Any]:
            nonlocal gemini_turn, groq_turn
            if provider == "gemini":
                gemini_turn += 1
                if gemini_turn == 1:
                    return _tool_call("g1", "search_page", {"url": "https://example.org/doc"})
                seen_by_provider["gemini"] = json.loads(messages[-1]["content"])["text"]
                raise verifier.llm.QuotaError("429")
            groq_turn += 1
            if groq_turn == 1:
                return _tool_call("q1", "search_page", {"url": "https://example.org/doc"})
            seen_by_provider["groq"] = json.loads(messages[-1]["content"])["text"]
            return _tool_call("q2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "ok", "verified_urls": ["https://example.org/doc"]})

        with (
            patch.object(verifier.llm, "has_key", return_value=True),
            patch.object(verifier.llm, "chat_with_tools", side_effect=fake_chat),
        ):
            res = verifier.verify_finding(
                creator_name="A", handle="a", badge="B", takeaway="C",
                cited_urls=["https://example.org/doc"],
                provider="gemini",
                allow_backup=True,
                fetcher=lambda u: (fetch_calls.append(u) or {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": page_text}),
            )
        self.assertTrue(res.supported)
        self.assertEqual(len(fetch_calls), 1)
        self.assertEqual(len(seen_by_provider["gemini"]), len(page_text.strip()))
        self.assertLessEqual(len(seen_by_provider["groq"]), 2000)

    def test_verifier_prompt_omits_transcript_summary_topic_and_quote(self) -> None:
        captured: list[dict[str, Any]] = []

        def ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            if not captured:
                captured.extend(msgs)
                return _tool_call("1", "search_page", {"url": "https://example.org/bio"})
            return _tool_call("2", "submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "ok", "verified_urls": ["https://example.org/bio"]})

        verifier.verify_finding(
            creator_name="Dave Ramsey",
            handle="daveramsey",
            badge="Ramsey founder",
            takeaway="Dave Ramsey founded Ramsey Solutions.",
            cited_urls=["https://example.org/bio"],
            ask=ask,
            fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "Dave Ramsey founded Ramsey Solutions."},
        )
        initial_text = json.dumps(captured).lower()
        for forbidden in ("topic", "quote", "claim_query", "transcript_summary"):
            self.assertNotIn(forbidden, initial_text)


if __name__ == "__main__":
    unittest.main()

