# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""
Authentication handling for Certora Prover API.
"""

import base64
import json
import os
import time
from typing import Dict, Literal
from urllib.parse import quote, urlsplit

import requests

from .exceptions import AuthenticationError

LoginEnv = Literal["prod", "stg", "dev"]
_VALID_AISS_ENVS: frozenset[str] = frozenset(("dev", "stg", "prod"))


def resolve_login_env() -> LoginEnv:
    """
    Resolve which Certora login environment to authenticate against.

    Precedence:
      1. If ``AISS_ENV`` is set, it must be one of ``{dev, stg, prod}`` and is used
         directly. Any other value raises ``AuthenticationError``.
      2. Otherwise, fall back to the legacy ``GITHUB_ENVIRONMENT`` mapping:
         ``staging`` -> ``stg``, ``development`` -> ``dev``, anything else -> ``prod``.

    Per the AISS deployment contract, only one of the two variables is set at a time.
    """
    aiss_env = os.environ.get("AISS_ENV")
    if aiss_env is not None:
        if aiss_env not in _VALID_AISS_ENVS:
            raise AuthenticationError(
                f"Invalid AISS_ENV={aiss_env!r}; expected one of {sorted(_VALID_AISS_ENVS)}"
            )
        return aiss_env  # type: ignore[return-value]

    github_env = os.environ.get("GITHUB_ENVIRONMENT", "")
    if github_env == "staging":
        return "stg"
    if github_env == "development":
        return "dev"
    return "prod"


# Login env -> certoraRun `--server` value. The canonical source of truth so
# every component (autosetup, AIComposer, PreAudit) picks the same backend for a
# given env instead of hand-rolling it. Note 'dev' -> 'vaas-dev', not 'dev'.
_SERVER_BY_LOGIN_ENV: Dict[LoginEnv, str] = {
    "prod": "production",
    "stg": "staging",
    "dev": "vaas-dev",
}

# Login env -> Prover web-UI base URL (what `--server` resolves to in
# certoraUtils.SupportedServers): the host that serves job output pages.
_PROVER_FRONTEND_BY_LOGIN_ENV: Dict[LoginEnv, str] = {
    "prod": "https://prover.certora.com",
    "stg": "https://vaas-stg.certora.com",
    "dev": "https://vaas-dev.certora.com",
}


def cloud_server_for_env() -> str:
    """The certoraRun ``--server`` value for the current login env
    (:func:`resolve_login_env`). Raises ``AuthenticationError`` on an invalid
    ``AISS_ENV`` (via ``resolve_login_env``)."""
    return _SERVER_BY_LOGIN_ENV[resolve_login_env()]


def prover_frontend_url() -> str:
    """Base URL of the Prover web UI for the current login env."""
    return _PROVER_FRONTEND_BY_LOGIN_ENV[resolve_login_env()]


#: The environment variable holding the Certora key, the one certora-cli reads,
#: so one value serves submitting a job and reading its results.
KEY_ENV_VAR = "CERTORAKEY"


def organization_api_key() -> str | None:
    """The organization API key, if one is set.

    This is the key issued on the organization's API page, the same one
    certora-cli submits jobs with. The API accepts it on the ``Authorization``
    header and exchanges it for a short-lived token itself, so a caller that
    has one needs no browser login.
    """
    return (os.environ.get(KEY_ENV_VAR) or "").strip() or None


#: Set to ``1`` to authenticate with a GitHub Actions OIDC token instead of the key.
OIDC_ENV_VAR = "CERTORA_GITHUB_OIDC"

_OIDC_HINT = "The workflow needs `permissions: id-token: write`."

#: A cached token is replaced when fewer than this many seconds remain before it expires.
_OIDC_REFRESH_MARGIN_S = 60


def oidc_audience(api_base_url: str) -> str:
    """The OIDC audience the Data API at ``api_base_url`` expects: its origin plus ``/ci/github``."""
    parts = urlsplit(api_base_url)
    return f"{parts.scheme}://{parts.netloc}/ci/github"


class GitHubOIDCTokenProvider:
    """Fetches and caches a GitHub Actions OIDC token for one audience."""

    def __init__(self, audience: str):
        self._audience = audience
        self._request_url = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")
        self._request_token = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
        if not self._request_url or not self._request_token:
            raise AuthenticationError(
                "GitHub OIDC is not available: ACTIONS_ID_TOKEN_REQUEST_URL or "
                f"ACTIONS_ID_TOKEN_REQUEST_TOKEN is missing. {_OIDC_HINT}"
            )
        self._token: str | None = None
        self._exp = 0.0

    def get_token(self) -> str:
        """The current token. Requests a new one when fewer than 60 seconds remain."""
        if self._token is None or self._exp - time.time() < _OIDC_REFRESH_MARGIN_S:
            self._token = self._fetch()
            self._exp = _jwt_exp(self._token)
        return self._token

    def _fetch(self) -> str:
        response = requests.get(
            f"{self._request_url}&audience={quote(self._audience, safe='')}",
            headers={"Authorization": f"bearer {self._request_token}"},
            timeout=30,
        )
        if not response.ok:
            raise AuthenticationError(
                f"GitHub OIDC token request failed with HTTP {response.status_code}. {_OIDC_HINT}"
            )
        return response.json()["value"]


def _jwt_exp(token: str) -> float:
    """The ``exp`` claim of a JWT. The signature is not checked."""
    payload = token.split(".")[1]
    return float(json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["exp"])


class ProverAuth(requests.auth.AuthBase):
    """Adds the Data API credential to requests for the Data API host.

    The credential is a GitHub Actions OIDC token when ``CERTORA_GITHUB_OIDC=1``,
    otherwise the key in ``CERTORAKEY``. Requests to any other host get no
    ``Authorization`` header.
    """

    def __init__(self, api_base_url: str):
        self._host = urlsplit(api_base_url).netloc
        self._key: str | None = None
        self._oidc: GitHubOIDCTokenProvider | None = None
        if os.environ.get(OIDC_ENV_VAR) == "1":
            self._oidc = GitHubOIDCTokenProvider(oidc_audience(api_base_url))
        else:
            self._key = organization_api_key()
            if self._key is None:
                raise AuthenticationError(
                    f"No credential found. Set {KEY_ENV_VAR} to the Certora API key that you create "
                    f"at https://app.certora.com, or set "
                    f"{OIDC_ENV_VAR}=1 to use a GitHub Actions OIDC token. {_OIDC_HINT}"
                )

    def __call__(self, request: requests.PreparedRequest) -> requests.PreparedRequest:
        if urlsplit(request.url).netloc == self._host:
            credential = self._oidc.get_token() if self._oidc else self._key
            request.headers["Authorization"] = f"Bearer {credential}"
        return request
