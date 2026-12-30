"""The website runs the same cases in web/test/checks.test.ts."""

import json

from make_check_cases import FIXTURE, build


def test_the_saved_cases_match_the_gateway() -> None:
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == build()
