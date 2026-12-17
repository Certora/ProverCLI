# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

import logging
from pathlib import Path

import pytest
import requests

from prover_output_utility.api.base_data_fetcher import BaseDataFetcher
from prover_output_utility.api.data_fetcher import DataFetcher
from prover_output_utility.api.local_data_fetcher import LocalDataFetcher
from prover_output_utility.api.main import ProverOutputAPI
from prover_output_utility.exceptions import ProverAPIError
from prover_output_utility.models import SourceFileNode

SOURCE = "// account’s balance, s < n ÷ 2, v ∈ {27, 28}\ncontract C {}\n".encode("utf-8")


class FakeSession:
    """Serves SOURCE as text/plain with no charset, as the source-files endpoint does."""

    def get(self, url, params=None):
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "text/plain"
        response.encoding = requests.utils.get_encoding_from_headers(response.headers)
        response._content = SOURCE
        return response


def _fetcher() -> DataFetcher:
    return DataFetcher(FakeSession(), api_base_url="https://example.invalid")


def test_bytes_are_exact_and_text_is_unchanged():
    fetcher = _fetcher()
    assert fetcher.fetch_source_file_bytes("job", ".certora_sources/C.sol") == SOURCE
    assert fetcher.fetch_source_file_content("job", ".certora_sources/C.sol") == SOURCE.decode("iso-8859-1")


def test_download_sources_writes_the_bytes(tmp_path: Path):
    api = ProverOutputAPI.__new__(ProverOutputAPI)
    api.data_fetcher = _fetcher()
    api.logger = logging.getLogger("test")
    api.use_local = False
    api.get_source_files = lambda job_input: SourceFileNode.from_list(
        [{"name": "C.sol", "output": ".certora_sources/C.sol", "selectable": True}])

    api.fetch_job_sources("0" * 32, tmp_path)

    assert (tmp_path / "inputs" / ".certora_sources" / "C.sol").read_bytes() == SOURCE


def test_a_fetcher_that_does_not_override_it_refuses():
    assert "fetch_source_file_bytes" not in BaseDataFetcher.__abstractmethods__
    with pytest.raises(ProverAPIError):
        LocalDataFetcher().fetch_source_file_bytes("job", ".certora_sources/C.sol")
