"""Offline tests for the accuracy-only Verifier Agent and its fetch_url tool."""

from __future__ import annotations

import io
import json
import socket
import sys
import unittest
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verifier  # noqa: E402


def _public_dns(host: str, port: Any, *args: Any, **kwargs: Any) -> list[Any]:
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]


def _private_dns(ip: str) -> Any:
    def resolver(host: str, port: Any, *args: Any, **kwargs: Any) -> list[Any]:
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (ip, 0))]

    return resolver


class _FakeResponse:
    def __init__(self, body: bytes, content_type: str = "text/html; charset=utf-8", url: str = "https://example.org/page", status: int = 200) -> None:
        self._stream = io.BytesIO(body)
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self._url = url
        self.status = status

    def read(self, n: int = -1) -> bytes:
        return self._stream.read(n)

    def geturl(self) -> str:
        return self._url

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: Any) -> None:
        return None


class _FakeOpener:
    def __init__(self, outcome: Any) -> None:
        self.outcome = outcome
        self.calls: list[urllib.request.Request] = []

    def open(self, req: urllib.request.Request, timeout: float = 0) -> Any:
        self.calls.append(req)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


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
        opener = _FakeOpener(_FakeResponse(html))

        res = verifier.fetch_url(
            "https://example.org/bio",
            opener=opener,
            resolve_host=_public_dns,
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
                err = urllib.error.HTTPError("https://example.org/dead", code, "Missing", Message(), io.BytesIO(b""))
                res = verifier.fetch_url(
                    "https://example.org/dead",
                    cached_pages={"https://example.org/dead": "Old cached Exa snippet."},
                    opener=_FakeOpener(err),
                    resolve_host=_public_dns,
                )
                self.assertFalse(res["ok"])
                self.assertEqual(res["http_status"], code)
                self.assertEqual(res["source"], "live_fetch")

    def test_fetch_url_falls_back_to_exa_on_403(self) -> None:
        err = urllib.error.HTTPError("https://www.example.org/article/", 403, "Forbidden", Message(), io.BytesIO(b""))
        res = verifier.fetch_url(
            "https://www.example.org/article/",
            cached_pages={"https://example.org/article": "Founder of Example Labs since 2020."},
            opener=_FakeOpener(err),
            resolve_host=_public_dns,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "exa_fallback")
        self.assertEqual(res["http_status"], 403)
        self.assertEqual(res["text"], "Founder of Example Labs since 2020.")

        # Timeout / URLError also falls back to Exa for the matching URL.
        net_err = urllib.error.URLError("timed out")
        res_timeout = verifier.fetch_url(
            "https://www.example.org/article/",
            cached_pages={"https://example.org/article": "Founder of Example Labs since 2020."},
            opener=_FakeOpener(net_err),
            resolve_host=_public_dns,
        )
        self.assertTrue(res_timeout["ok"])
        self.assertEqual(res_timeout["source"], "exa_fallback")

        # HTTP 403 for a URL NOT in cached_pages fails closed.
        res_miss = verifier.fetch_url(
            "https://example.org/unknown",
            cached_pages={"https://example.org/other": "Different page."},
            opener=_FakeOpener(err),
            resolve_host=_public_dns,
        )
        self.assertFalse(res_miss["ok"])
        self.assertEqual(res_miss["http_status"], 403)

    def test_fetch_url_falls_back_to_exa_on_pdf_or_fails_when_absent(self) -> None:
        filing_url = "https://lda.gov/filings/public/filing/abc/print/"
        exa_text = "Acme Corp reported $1.2M in lobbying expenses for Q4 2025."

        pdf_resp = _FakeResponse(b"%PDF-1.4 binary bytes", content_type="application/pdf", url=filing_url)
        res_pdf_exa = verifier.fetch_url(
            filing_url,
            cached_pages={filing_url: exa_text},
            opener=_FakeOpener(pdf_resp),
            resolve_host=_public_dns,
        )
        self.assertTrue(res_pdf_exa["ok"])
        self.assertEqual(res_pdf_exa["source"], "exa_fallback")
        self.assertEqual(res_pdf_exa["text"], exa_text)

        pdf_resp_miss = _FakeResponse(b"%PDF-1.4 binary bytes", content_type="application/pdf", url=filing_url)
        res_pdf_miss = verifier.fetch_url(
            filing_url,
            cached_pages=None,
            opener=_FakeOpener(pdf_resp_miss),
            resolve_host=_public_dns,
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
        for url in blocked_urls:
            with self.subTest(url=url):
                opener = _FakeOpener(_FakeResponse(b"secret"))
                res = verifier.fetch_url(url, opener=opener, resolve_host=_public_dns)
                self.assertFalse(res["ok"])
                self.assertEqual(res["source"], "blocked")
                self.assertEqual(opener.calls, [])

        for private_ip in ("10.0.0.1", "::1"):
            with self.subTest(ip=private_ip):
                opener = _FakeOpener(_FakeResponse(b"secret"))
                res = verifier.fetch_url(
                    "https://internal-alias.example.org/a",
                    opener=opener,
                    resolve_host=_private_dns(private_ip),
                )
                self.assertFalse(res["ok"])
                self.assertEqual(res["source"], "blocked")
                self.assertEqual(opener.calls, [])

        handler = verifier._SafeRedirectHandler(resolve_host=_private_dns("10.0.0.1"))
        req = urllib.request.Request("https://example.org/start")
        with self.assertRaises(urllib.error.URLError):
            handler.redirect_request(req, None, 302, "Found", Message(), "https://internal.example.org/secret")
        with self.assertRaises(urllib.error.URLError):
            handler.redirect_request(req, None, 302, "Found", Message(), "http://example.org/downgrade")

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

        res = verifier.fetch_url(
            "https://example.org/wiki/mark_hyman",
            find="Function Health",
            opener=_FakeOpener(_FakeResponse(html)),
            resolve_host=_public_dns,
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

        res = verifier.fetch_url(
            "https://example.org/wiki/mark_hyman",
            find="collagen",
            opener=_FakeOpener(_FakeResponse(html)),
            resolve_host=_public_dns,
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
        err = urllib.error.HTTPError("https://example.org/blocked", 403, "Forbidden", Message(), io.BytesIO(b""))

        res = verifier.fetch_url(
            "https://example.org/blocked",
            find="Function Health",
            cached_pages={"https://example.org/blocked": cached},
            opener=_FakeOpener(err),
            resolve_host=_public_dns,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "exa_fallback")
        self.assertEqual(res["http_status"], 403)
        self.assertEqual(res.get("find"), "Function Health")
        self.assertLessEqual(len(res["text"]), 2000)
        self.assertIn("Mark Hyman overview", res["text"])
        self.assertIn("co-founded Function Health", res["text"])


class VerifierAgentTests(unittest.TestCase):
    def test_verifier_requires_successful_fetch_before_approving(self) -> None:
        seen_messages: list[list[dict[str, Any]]] = []
        replies = [
            _tool_call("c1", "submit_verification", {"supported": True, "reason": "Looks right.", "verified_urls": ["https://example.org/bio"]}),
            _tool_call("c2", "fetch_url", {"url": "https://example.org/bio"}),
            _tool_call("c3", "submit_verification", {"supported": True, "reason": "Page confirms role.", "verified_urls": ["https://example.org/bio"]}),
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
        self.assertTrue(any("fetch_url" in m.get("content", "") for m in seen_messages[1] if m.get("role") == "tool"))

        # Approving after only failed fetches must fail closed as unverified_source.
        fail_replies = [
            _tool_call("f1", "fetch_url", {"url": "https://example.org/404"}),
            _tool_call("f2", "submit_verification", {"supported": True, "reason": "Trying to approve anyway.", "verified_urls": ["https://example.org/404"]}),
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
                    _tool_call("t1", "fetch_url", {"url": url}),
                    _tool_call("t2", "submit_verification", {"supported": True, "reason": "Supported by page text.", "verified_urls": [url]}),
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
                    _tool_call("t1", "fetch_url", {"url": url}),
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
            _tool_call("t1", "fetch_url", {"url": "https://example.org/bio"}),
            _tool_call("t2", "submit_verification", {"supported": True, "reason": "Confirmed.", "verified_urls": ["https://example.org/bio"]}),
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
            _tool_call("t1", "fetch_url", {"url": "https://example.org/a"}),
            _tool_call("t2", "submit_verification", {"supported": "true", "reason": "string bool", "verified_urls": ["https://example.org/a"]}),
        ]
        res_bad_bool = verifier.verify_finding(
            creator_name="A", handle="a", badge="B", takeaway="C", cited_urls=["https://example.org/a"],
            ask=lambda msgs, tools: bad_bool_replies.pop(0),
            fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "ok"},
        )
        self.assertFalse(res_bad_bool.supported)
        self.assertEqual(res_bad_bool.status, "invalid")

        loop_ask = lambda msgs, tools: _tool_call("x", "fetch_url", {"url": "https://example.org/a"})
        res_exhausted = verifier.verify_finding(
            creator_name="A", handle="a", badge="B", takeaway="C", cited_urls=["https://example.org/a"],
            ask=loop_ask,
            fetcher=lambda u: {"ok": True, "url": u, "source": "live_fetch", "http_status": 200, "text": "ok"},
        )
        self.assertFalse(res_exhausted.supported)
        self.assertEqual(res_exhausted.status, "error")

    def test_verifier_enforces_max_fetches_two(self) -> None:
        fetch_calls: list[str] = []
        seen_msgs: list[list[dict[str, Any]]] = []
        replies = [
            _tool_call("f1", "fetch_url", {"url": "https://example.org/1"}),
            _tool_call("f2", "fetch_url", {"url": "https://example.org/2"}),
            _tool_call("f3", "fetch_url", {"url": "https://example.org/3"}),
            _tool_call("done", "submit_verification", {"supported": True, "reason": "Confirmed.", "verified_urls": ["https://example.org/1"]}),
        ]

        def ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen_msgs.append(json.loads(json.dumps(msgs)))
            return replies.pop(0)

        def fetcher(url: str) -> dict[str, Any]:
            fetch_calls.append(url)
            return {"ok": True, "url": url, "source": "live_fetch", "http_status": 200, "text": "Confirmed."}

        res = verifier.verify_finding(
            creator_name="A",
            handle="a",
            badge="B",
            takeaway="C",
            cited_urls=["https://example.org/1", "https://example.org/2", "https://example.org/3"],
            ask=ask,
            fetcher=fetcher,
        )
        self.assertEqual(verifier.MAX_FETCHES, 2)
        self.assertEqual(len(fetch_calls), 2)
        self.assertIn("No fetches left", seen_msgs[-1][-1]["content"])
        self.assertTrue(res.supported)

    def test_verifier_failover_reuses_cached_fetches(self) -> None:
        from unittest.mock import patch

        fetch_calls: list[str] = []
        chat_calls: list[tuple[str, str | None]] = []

        def fake_chat(provider: str, model: str | None, messages: list[dict[str, Any]], tools: list[dict[str, Any]], wait_for_quota: bool = False) -> dict[str, Any]:
            chat_calls.append((provider, model))
            if provider == "gemini":
                if sum(1 for p, _ in chat_calls if p == "gemini") == 1:
                    return _tool_call("g1", "fetch_url", {"url": "https://example.org/bio"})
                raise verifier.llm.QuotaError("402")
            if sum(1 for p, _ in chat_calls if p == "groq") == 1:
                return _tool_call("q1", "fetch_url", {"url": "https://example.org/bio"})
            return _tool_call("q2", "submit_verification", {"supported": True, "reason": "Confirmed.", "verified_urls": ["https://example.org/bio"]})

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
        from unittest.mock import patch

        props = verifier.FETCH_URL_TOOL["function"]["parameters"]["properties"]
        self.assertIn("find", props)
        self.assertNotIn("find", verifier.FETCH_URL_TOOL["function"]["parameters"].get("required", []))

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
            _tool_call("e1", "fetch_url", {"url": "https://example.org/saladino", "find": "Heart & Soil"}),
            _tool_call("e2", "submit_verification", {"supported": True, "reason": "Page confirms founder role.", "verified_urls": ["https://example.org/saladino"]}),
        ]

        def ask_explicit(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen_explicit.append(json.loads(json.dumps(msgs)))
            return explicit_replies.pop(0)

        with (
            patch.object(verifier, "_validate_public_https_url", return_value=(True, "")),
            patch.object(verifier.urllib.request, "build_opener", return_value=_FakeOpener(_FakeResponse(saladino_html))),
        ):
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
        self.assertEqual(res_exp.fetches[0].get("find"), "Heart & Soil")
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
            _tool_call("a1", "fetch_url", {"url": "https://example.org/wiki/mark_hyman"}),
            _tool_call("a2", "submit_verification", {"supported": True, "reason": "Page confirms co-founder role.", "verified_urls": ["https://example.org/wiki/mark_hyman"]}),
        ]

        def ask_auto(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen_auto.append(json.loads(json.dumps(msgs)))
            return auto_replies.pop(0)

        with (
            patch.object(verifier, "_validate_public_https_url", return_value=(True, "")),
            patch.object(verifier.urllib.request, "build_opener", return_value=_FakeOpener(_FakeResponse(hyman_html))),
        ):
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
        from unittest.mock import patch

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
            _tool_call("f1", "fetch_url", {"url": "https://example.org/wiki/mark_hyman", "find": "co-founder"}),
            _tool_call("f2", "submit_verification", {"supported": True, "reason": "Confirmed.", "verified_urls": ["https://example.org/wiki/mark_hyman"]}),
        ]

        def ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen.append(json.loads(json.dumps(msgs)))
            return replies.pop(0)

        with (
            patch.object(verifier, "_validate_public_https_url", return_value=(True, "")),
            patch.object(verifier.urllib.request, "build_opener", return_value=_FakeOpener(_FakeResponse(wiki_html))),
        ):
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
            _tool_call("f1", "fetch_url", {"url": "https://example.org/bio", "find": "NonexistentPhraseXYZ"}),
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
        from unittest.mock import patch

        page_text = "Intro paragraph. " + ("Detailed evidence sentence. " * 165)  # ~4600 chars
        self.assertGreater(len(page_text), 4000)
        self.assertLess(len(page_text), 6000)

        for provider, expect_full in (("gemini", True), ("openrouter", True), ("groq", False)):
            with self.subTest(provider=provider):
                seen: list[list[dict[str, Any]]] = []
                replies = [
                    _tool_call("f1", "fetch_url", {"url": "https://example.org/doc"}),
                    _tool_call("f2", "submit_verification", {"supported": True, "reason": "ok", "verified_urls": ["https://example.org/doc"]}),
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
                    return _tool_call("g1", "fetch_url", {"url": "https://example.org/doc"})
                seen_by_provider["gemini"] = json.loads(messages[-1]["content"])["text"]
                raise verifier.llm.QuotaError("429")
            groq_turn += 1
            if groq_turn == 1:
                return _tool_call("q1", "fetch_url", {"url": "https://example.org/doc"})
            seen_by_provider["groq"] = json.loads(messages[-1]["content"])["text"]
            return _tool_call("q2", "submit_verification", {"supported": True, "reason": "ok", "verified_urls": ["https://example.org/doc"]})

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
                return _tool_call("1", "fetch_url", {"url": "https://example.org/bio"})
            return _tool_call("2", "submit_verification", {"supported": True, "reason": "ok", "verified_urls": ["https://example.org/bio"]})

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

