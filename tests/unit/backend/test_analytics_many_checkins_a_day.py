"""Several check-ins a day no longer break the Study team response (issue #64).

Before the fix, 43 check-ins over a few days gave `percent` values above 100, which the
`CountOfExpected` DTO (`le=100`) rejected, so `GET /api/v1/analytics` returned HTTP 500.
"""

from __future__ import annotations

import pytest

from backend.schemas.analytics import CountOfExpected
from backend.services.analytics_summary import _count
from tests.unit.analytics.test_aggregates import many_a_day

pytestmark = pytest.mark.unit


@pytest.mark.req("API-087", "FEAT-051-FR-12")
def test_kpis_of_many_checkins_a_day_fit_the_response_model() -> None:
    kpis = many_a_day().analytics.kpis
    received = CountOfExpected.model_validate(_count(kpis["checkins_received"]))
    used = CountOfExpected.model_validate(_count(kpis["used_for_scoring"]))
    assert (received.count, received.expected, received.percent) == (2, 30, 7)
    assert used.percent <= 100
