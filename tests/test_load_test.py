from __future__ import annotations

import json

from scripts.load_test import PREFERENCES, is_write_request


def test_load_profile_uses_ninety_percent_reads_and_ten_percent_writes() -> None:
    writes = sum(is_write_request(index, 10) for index in range(100))
    reads = sum(not is_write_request(index, 10) for index in range(100))

    assert writes == 10
    assert reads == 90


def test_load_write_payload_includes_all_preference_fields() -> None:
    preferences = json.loads(PREFERENCES)

    assert preferences == {
        "email": True,
        "sms": False,
        "push": True,
        "marketing_consent": True,
        "language": "en-ZA",
    }
