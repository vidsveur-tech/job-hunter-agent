import asyncio

import httpx
import pytest

from src.services.aggregator_apply_parser import (
    extract_apply_url_from_html,
    fetch_and_extract_apply_url,
    is_aggregator_url,
)


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        follow_redirects=True,
    )


class TestIsAggregatorUrl:
    @pytest.mark.parametrize(
        "url",
        [
            "https://jobicy.com/jobs/12345-qa-engineer",
            "https://www.himalayas.app/companies/acme/jobs/qa",
            "https://remoteok.com/remote-jobs/12345",
            "https://remoteok.io/remote-jobs/12345",
            "https://www.arbeitnow.com/view/qa-engineer-123",
            "https://hh.ru/vacancy/99999",
            "https://spb.hh.ru/vacancy/99999",
            "https://www.adzuna.co.uk/jobs/details/123",
            "https://de.jooble.org/desc/123",
            "https://www.linkedin.com/jobs/view/123",
            "https://career.habr.com/vacancies/123",
            "https://weworkremotely.com/remote-jobs/acme-qa",
        ],
    )
    def test_known_aggregators(self, url):
        assert is_aggregator_url(url) is True

    @pytest.mark.parametrize(
        "url",
        [
            "https://boards.greenhouse.io/acme/jobs/123",
            "https://job-boards.greenhouse.io/acme/jobs/123",
            "https://jobs.lever.co/acme/abc-123",
            "https://jobs.ashbyhq.com/acme/def-456",
            "https://careers.acme.com/jobs/qa",
            "https://apply.workable.com/acme/j/12345/",
            "",
            "not-a-url",
            "mailto:jobs@acme.com",
        ],
    )
    def test_non_aggregators(self, url):
        assert is_aggregator_url(url) is False


class TestSiteSpecificExtractors:
    def test_jobicy_apply_button(self):
        html = """
        <html><body>
          <a href="https://jobicy.com/login">Login</a>
          <a class="job-apply btn" href="https://boards.greenhouse.io/acme/jobs/42" target="_blank">
            Apply Now
          </a>
        </body></html>
        """
        result = extract_apply_url_from_html(
            html,
            "https://jobicy.com/jobs/42-qa",
            source="jobicy",
        )
        assert result == "https://boards.greenhouse.io/acme/jobs/42"

    def test_himalayas_next_data(self):
        html = """
        <html><head>
          <script id="__NEXT_DATA__" type="application/json">
            {"props":{"pageProps":{"job":{"applicationLink":"https://jobs.lever.co/acme/role-1"}}}}
          </script>
        </head><body><a href="https://himalayas.app/companies/acme">Company</a></body></html>
        """
        result = extract_apply_url_from_html(
            html,
            "https://himalayas.app/companies/acme/jobs/qa",
            source="himalayas",
        )
        assert result == "https://jobs.lever.co/acme/role-1"

    def test_remoteok_action_apply_and_data_url(self):
        html = """
        <html><body>
          <a class="button action-apply" data-url="https://jobs.ashbyhq.com/acme/123">Apply</a>
          <a href="https://twitter.com/remoteok">Twitter</a>
        </body></html>
        """
        result = extract_apply_url_from_html(
            html,
            "https://remoteok.com/remote-jobs/123",
            source="remoteok",
        )
        assert result == "https://jobs.ashbyhq.com/acme/123"

    def test_remoteok_inline_json_apply_url(self):
        html = """
        <html><head><script>
          window.__JOB__ = {"apply_url": "https:\\/\\/apply.workable.com\\/acme\\/j\\/99\\/"};
        </script></head><body></body></html>
        """
        result = extract_apply_url_from_html(
            html,
            "https://remoteok.com/remote-jobs/99",
            source="remoteok",
        )
        assert result == "https://apply.workable.com/acme/j/99/"

    def test_arbeitnow_german_apply_text(self):
        html = """
        <html><body>
          <a href="https://www.arbeitnow.com/blog">Blog</a>
          <a class="btn-apply" href="https://acme.teamtailor.com/jobs/77-qa">Jetzt bewerben</a>
        </body></html>
        """
        result = extract_apply_url_from_html(
            html,
            "https://www.arbeitnow.com/view/qa-77",
            source="arbeitnow",
        )
        assert result == "https://acme.teamtailor.com/jobs/77-qa"

    def test_generic_json_ld_jobposting(self):
        html = """
        <html><head>
          <script type="application/ld+json">
            {
              "@context": "https://schema.org",
              "@type": "JobPosting",
              "title": "QA Automation Engineer",
              "url": "https://careers.acme.com/positions/qa-automation"
            }
          </script>
        </head><body></body></html>
        """
        result = extract_apply_url_from_html(html, "https://hh.ru/vacancy/12345", source="hh")
        assert result == "https://careers.acme.com/positions/qa-automation"

    def test_generic_russian_apply_link(self):
        html = """
        <html><body>
          <a href="https://careers.acme.com/apply/101">Откликнуться</a>
        </body></html>
        """
        result = extract_apply_url_from_html(html, "https://example-board.org/job/101")
        assert result == "https://careers.acme.com/apply/101"

    def test_generic_meta_refresh(self):
        html = """
        <html><head>
          <meta http-equiv="refresh" content="0;url=https://jobs.lever.co/acme/refresh-1">
        </head></html>
        """
        result = extract_apply_url_from_html(html, "https://example-board.org/go/1")
        assert result == "https://jobs.lever.co/acme/refresh-1"

    def test_generic_form_action_apply(self):
        html = """
        <html><body>
          <form class="apply-form" action="https://careers.acme.com/submit-application"></form>
        </body></html>
        """
        result = extract_apply_url_from_html(html, "https://example-board.org/job/2")
        assert result == "https://careers.acme.com/submit-application"

    def test_prefers_known_ats_over_generic_external(self):
        html = """
        <html><body>
          <a class="apply" href="https://acme.com/careers">Apply</a>
          <a class="apply" href="https://boards.greenhouse.io/acme/jobs/555">Apply Now</a>
        </body></html>
        """
        result = extract_apply_url_from_html(html, "https://jobicy.com/jobs/555")
        assert result == "https://boards.greenhouse.io/acme/jobs/555"

    def test_button_data_apply_url_and_onclick(self):
        html = """
        <html><body>
          <button onclick="window.open('https://jobs.ashbyhq.com/acme/onclick-1')">Apply Now</button>
        </body></html>
        """
        result = extract_apply_url_from_html(html, "https://example-board.org/job/3")
        assert result == "https://jobs.ashbyhq.com/acme/onclick-1"


class TestRedirectUnwrapping:
    @pytest.mark.parametrize("param", ["url", "u", "redirect", "dest", "target", "next"])
    def test_unwraps_tracking_query_params(self, param):
        target = "https://boards.greenhouse.io/acme/jobs/123"
        html = (
            f'<a class="apply" '
            f'href="https://jobicy.com/out?{param}=https%3A%2F%2Fboards.greenhouse.io%2Facme%2Fjobs%2F123">'
            f"Apply</a>"
        )
        result = extract_apply_url_from_html(html, "https://jobicy.com/jobs/123", source="jobicy")
        assert result == target

    def test_unwraps_relative_redirect_wrapper(self):
        html = (
            '<a class="apply" '
            'href="/l/redirect?url=https%3A%2F%2Fjobs.lever.co%2Facme%2Fabc">Apply Now</a>'
        )
        result = extract_apply_url_from_html(html, "https://remoteok.com/remote-jobs/1", source="remoteok")
        assert result == "https://jobs.lever.co/acme/abc"

    def test_unwraps_nested_wrapper(self):
        html = (
            '<a class="apply" '
            'href="https://jobicy.com/r?u=https%3A%2F%2Fremoteok.com%2Fout%3Fdest%3D'
            'https%253A%252F%252Fjobs.ashbyhq.com%252Facme%252Frole">Apply</a>'
        )
        result = extract_apply_url_from_html(html, "https://jobicy.com/jobs/9", source="jobicy")
        assert result == "https://jobs.ashbyhq.com/acme/role"


class TestFilteringAndSafety:
    def test_rejects_aggregator_same_domain_and_social(self):
        html = """
        <html><body>
          <a class="apply" href="https://jobicy.com/jobs/1/apply">Apply</a>
          <a class="apply" href="https://www.linkedin.com/jobs/view/1">Apply on LinkedIn</a>
          <a class="apply" href="https://twitter.com/intent/tweet?text=hi">Share</a>
          <a class="apply" href="https://facebook.com/sharer/sharer.php">FB</a>
          <a class="apply" href="https://t.me/jobs_channel">Telegram</a>
          <a class="apply" href="https://indeed.com/viewjob?jk=123">Indeed</a>
          <a class="apply" href="mailto:hr@acme.com">Email</a>
          <a class="apply" href="tel:+123456789">Call</a>
          <a class="apply" href="javascript:void(0)">JS</a>
          <a class="apply" href="https://acme.com/login">Login</a>
          <a class="apply" href="https://acme.com/signup">Signup</a>
          <a class="apply" href="https://acme.com/privacy-policy">Privacy</a>
          <a class="apply" href="https://acme.com/assets/app.js">Asset</a>
        </body></html>
        """
        assert extract_apply_url_from_html(html, "https://jobicy.com/jobs/1", source="jobicy") is None

    def test_json_ld_aggregator_url_is_ignored(self):
        html = """
        <script type="application/ld+json">
          {"@type":"JobPosting","url":"https://www.arbeitnow.com/view/qa-1"}
        </script>
        """
        assert extract_apply_url_from_html(html, "https://www.arbeitnow.com/view/qa-1") is None

    def test_malformed_html_and_invalid_inputs_return_none(self):
        assert extract_apply_url_from_html("", "https://jobicy.com/jobs/1") is None
        assert extract_apply_url_from_html(None, "https://jobicy.com/jobs/1") is None  # type: ignore[arg-type]
        malformed = "<html><div><a class='apply' href='<<<bad>>>" "<script type='application/ld+json'>{broken"
        assert extract_apply_url_from_html(malformed, "https://jobicy.com/jobs/1") is None

    def test_malformed_html_still_extracts_valid_link(self):
        malformed = (
            "<html><body><div><unclosed>"
            "<script type='application/ld+json'>{not json}</script>"
            "<a class='apply-button' href='https://jobs.lever.co/acme/broken-html'>Apply</a>"
        )
        assert (
            extract_apply_url_from_html(malformed, "https://himalayas.app/jobs/1", source="himalayas")
            == "https://jobs.lever.co/acme/broken-html"
        )


class TestFetchAndExtractApplyUrl:
    def test_extracts_from_fetched_html(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                text='<a class="job-apply" href="https://boards.greenhouse.io/acme/jobs/7">Apply</a>',
            )

        async def _run():
            async with _mock_client(handler) as client:
                return await fetch_and_extract_apply_url(
                    client,
                    "https://jobicy.com/jobs/7",
                    source="jobicy",
                )

        assert asyncio.run(_run()) == "https://boards.greenhouse.io/acme/jobs/7"

    def test_uses_http_redirect_destination_when_external(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "remoteok.com":
                return httpx.Response(
                    302,
                    headers={"Location": "https://jobs.ashbyhq.com/acme/redirected"},
                )
            return httpx.Response(200, text="<html><body>Job page</body></html>")

        async def _run():
            async with _mock_client(handler) as client:
                return await fetch_and_extract_apply_url(
                    client,
                    "https://remoteok.com/l/123",
                    source="remoteok",
                )

        assert asyncio.run(_run()) == "https://jobs.ashbyhq.com/acme/redirected"

    @pytest.mark.parametrize("status_code", [403, 404, 429, 500, 503])
    def test_http_errors_return_none(self, status_code):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code, text="error")

        async def _run():
            async with _mock_client(handler) as client:
                return await fetch_and_extract_apply_url(client, "https://jobicy.com/jobs/1", source="jobicy")

        assert asyncio.run(_run()) is None

    def test_timeout_returns_none(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        async def _run():
            async with _mock_client(handler) as client:
                return await fetch_and_extract_apply_url(client, "https://jobicy.com/jobs/1", source="jobicy")

        assert asyncio.run(_run()) is None

    def test_invalid_url_returns_none_without_request(self):
        called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            return httpx.Response(200, text="")

        async def _run():
            async with _mock_client(handler) as client:
                return await fetch_and_extract_apply_url(client, "javascript:alert(1)")

        assert asyncio.run(_run()) is None
        assert called is False
