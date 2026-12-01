# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

import base64
import json
import time

import pytest
import requests

from prover_output_utility.api.data_fetcher import default_api_base_url
from prover_output_utility.auth import (
    GitHubOIDCTokenProvider,
    ProverAuth,
    oidc_audience,
)
from prover_output_utility.exceptions import AuthenticationError

BASE_URL = "https://data-api-dev.certora.com"


def fake_jwt(exp: float) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


class FakeGet:
    """Stands in for requests.get and records each call."""

    def __init__(self, token: str):
        self.token = token
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps({"value": self.token}).encode()
        return response


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("CERTORAKEY", "CERTORA_GITHUB_OIDC", "AISS_ENV", "GITHUB_ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_URL", "https://actions.example/token?api=1")
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "request-token")


def prepare(url: str, auth_obj: ProverAuth) -> requests.PreparedRequest:
    return auth_obj(requests.Request("GET", url).prepare())


def test_provider_caches_token(monkeypatch):
    fake = FakeGet(fake_jwt(time.time() + 3600))
    monkeypatch.setattr(requests, "get", fake)
    provider = GitHubOIDCTokenProvider("aud")
    assert provider.get_token() == provider.get_token()
    assert len(fake.calls) == 1


def test_provider_refreshes_near_expiry(monkeypatch):
    fake = FakeGet(fake_jwt(time.time() + 30))
    monkeypatch.setattr(requests, "get", fake)
    provider = GitHubOIDCTokenProvider("aud")
    provider.get_token()
    provider.get_token()
    assert len(fake.calls) == 2


@pytest.mark.parametrize("missing", ["ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"])
def test_provider_requires_actions_variables(monkeypatch, missing):
    monkeypatch.delenv(missing)
    with pytest.raises(AuthenticationError, match="id-token: write"):
        GitHubOIDCTokenProvider("aud")


@pytest.mark.parametrize("env", ["dev", "stg", "prod"])
def test_audience_per_environment(monkeypatch, env):
    monkeypatch.setenv("AISS_ENV", env)
    base_url = default_api_base_url()
    audience = oidc_audience(base_url)
    assert audience == f"{base_url}/ci/github"
    fake = FakeGet(fake_jwt(time.time() + 3600))
    monkeypatch.setattr(requests, "get", fake)
    GitHubOIDCTokenProvider(audience).get_token()
    url, kwargs = fake.calls[0]
    assert "audience=" + requests.utils.quote(audience, safe="") in url
    assert kwargs["headers"] == {"Authorization": "bearer request-token"}


def test_prover_auth_uses_key(monkeypatch):
    monkeypatch.setenv("CERTORAKEY", "the-key")
    request = prepare(BASE_URL + "/v1/domain/jobs", ProverAuth(BASE_URL))
    assert request.headers["Authorization"] == "Bearer the-key"


def test_prover_auth_uses_oidc(monkeypatch):
    token = fake_jwt(time.time() + 3600)
    monkeypatch.setattr(requests, "get", FakeGet(token))
    monkeypatch.setenv("CERTORA_GITHUB_OIDC", "1")
    monkeypatch.setenv("CERTORAKEY", "the-key")
    request = prepare(BASE_URL + "/v1/domain/jobs", ProverAuth(BASE_URL))
    assert request.headers["Authorization"] == f"Bearer {token}"


def test_prover_auth_needs_a_credential():
    with pytest.raises(AuthenticationError) as excinfo:
        ProverAuth(BASE_URL)
    assert "CERTORAKEY" in str(excinfo.value)
    assert "CERTORA_GITHUB_OIDC" in str(excinfo.value)


def test_prover_auth_skips_other_hosts(monkeypatch):
    monkeypatch.setenv("CERTORAKEY", "the-key")
    request = prepare("https://example.com/x", ProverAuth(BASE_URL))
    assert "Authorization" not in request.headers
