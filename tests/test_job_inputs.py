# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

import io
import zipfile

import pytest
import requests

from prover_output_utility.api.base_data_fetcher import BaseDataFetcher
from prover_output_utility.api.data_fetcher import DataFetcher
from prover_output_utility.api.local_data_fetcher import LocalDataFetcher
from prover_output_utility.api.main import ProverOutputAPI
from prover_output_utility.exceptions import ProverAPIError

BASE = "https://data-api.example"
JOB = "0123456789abcdef0123456789abcdef"


def _zip() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(".certora_metadata.json", '{"CLI_package_name": "certora-cli"}')
        z.writestr(".certora_sources/src/A.sol", "// ’\n")
    return out.getvalue()


class FakeSession:
    def __init__(self, status: int, body: bytes) -> None:
        self.status, self.body = status, body
        self.urls: list[str] = []

    def get(self, url: str, **_kwargs: object) -> requests.Response:
        self.urls.append(url)
        r = requests.Response()
        r.status_code, r._content, r.url = self.status, self.body, url
        return r


def _api(session: FakeSession) -> ProverOutputAPI:
    api = ProverOutputAPI.__new__(ProverOutputAPI)
    api.use_local = False
    api.data_fetcher = DataFetcher(session, api_base_url=BASE)
    return api


def test_inputs_are_the_zip_as_served() -> None:
    body = _zip()
    session = FakeSession(200, body)
    assert _api(session).get_job_inputs(JOB) == body
    assert session.urls == [f"{BASE}/v1/domain/jobs/{JOB}/f/inputs"]


def test_missing_inputs_raise() -> None:
    with pytest.raises(ProverAPIError, match="Inputs not found"):
        _api(FakeSession(404, b"")).get_job_inputs(JOB)


def test_a_fetcher_without_inputs_raises() -> None:
    assert "fetch_inputs" not in BaseDataFetcher.__abstractmethods__
    with pytest.raises(ProverAPIError, match="does not fetch job inputs"):
        LocalDataFetcher().fetch_inputs(JOB)
