from web_search.config import Settings
from web_search.searxng import _classify_engine_issue, _engine_diagnostics


def test_duckduckgo_is_primary_default_engine():
    settings = Settings()
    assert settings.searxng_engines == "duckduckgo"
    assert settings.searxng_fallback_engines == "google,bing"


def test_engine_diagnostics_classify_timeout_not_as_verification():
    payload = {"unresponsive_engines": [["duckduckgo", "Suspended: timeout"]]}

    diagnostics = _engine_diagnostics(payload)

    assert diagnostics == [
        {
            "engine": "duckduckgo",
            "category": "timeout",
            "reason": "Suspended: timeout",
        }
    ]


def test_engine_diagnostics_classify_human_verification():
    assert _classify_engine_issue("captcha required: unusual traffic verification") == "verification"


def test_engine_diagnostics_classify_rate_limit():
    assert _classify_engine_issue("Suspended: too many requests") == "rate_limited"


def test_engine_diagnostics_replaces_blank_reason():
    payload = {"unresponsive_engines": [["duckduckgo", ""]]}

    assert _engine_diagnostics(payload) == [
        {
            "engine": "duckduckgo",
            "category": "unknown",
            "reason": "unresponsive",
        }
    ]
