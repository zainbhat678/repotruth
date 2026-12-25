from repotruth.models import CheckResult, Severity, Verdict, compute_score


def result(verdict: Verdict) -> CheckResult:
    return CheckResult("x.y", "t", "docs", verdict, Severity.INFO, "m")


def test_score_formula() -> None:
    score = compute_score(
        [result(Verdict.VERIFIED)] * 3
        + [result(Verdict.CONTRADICTED)]
        + [result(Verdict.UNVERIFIED)] * 2
        + [result(Verdict.NOT_APPLICABLE)] * 5
    )
    assert score.score == 75.0
    assert score.coverage == 4 / 6  # NA excluded, unverified lowers coverage


def test_score_none_when_nothing_decided() -> None:
    score = compute_score([result(Verdict.UNVERIFIED), result(Verdict.NOT_APPLICABLE)])
    assert score.score is None
    assert score.coverage == 0.0


def test_score_empty() -> None:
    score = compute_score([])
    assert score.score is None
    assert score.coverage == 0.0


def test_unverified_never_counts_as_verified() -> None:
    score = compute_score([result(Verdict.VERIFIED), result(Verdict.UNVERIFIED)] * 10)
    assert score.score == 100.0
    assert score.coverage == 0.5


def test_result_to_dict_shape() -> None:
    data = result(Verdict.VERIFIED).to_dict()
    for key in (
        "check_id",
        "title",
        "category",
        "verdict",
        "severity",
        "message",
        "explanation",
        "evidence",
        "file_path",
        "line_number",
        "recommendation",
        "execution_status",
    ):
        assert key in data
