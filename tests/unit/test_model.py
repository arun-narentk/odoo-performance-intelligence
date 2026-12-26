import pytest

from opit.model import Evidence, Finding, Frame, Query, Run, SourceLocation, ValidationError


def test_optional_fields_are_explicit_when_missing():
    query = Query(0, "SELECT 1")
    assert (query.duration, query.values_hash, query.stack) == (None, None, ())
    run = Run("op", 0, ())
    assert (run.size, run.odoo_version, run.session, run.skipped) == (None, None, None, 0)


@pytest.mark.parametrize(
    ("factory", "field"),
    [
        (lambda: Frame("", 1, "f"), "file"),
        (lambda: Frame("a", -1, "f"), "line"),
        (lambda: Frame("a", True, "f"), "line"),
        (lambda: Query(0, ""), "template"),
        (lambda: Query(0, "x", float("nan")), "duration"),
        (lambda: Query(0, "x", -1.0), "duration"),
        (lambda: Query(0, "x", stack=[]), "stack"),
        (lambda: Query(0, "x", values_hash=""), "values_hash"),
        (lambda: Run("op", 1, (Query(0, "a"), Query(0, "b"))), "queries"),
        (lambda: Run("op", 1, (), size=0), "size"),
        (lambda: Run("op", 1, (), odoo_version=""), "odoo_version"),
        (lambda: SourceLocation("/abs/x.py", "f", 1), "path"),
        (lambda: SourceLocation("x.py", "f", 1, occurrence=-1), "occurrence"),
        (lambda: Evidence((), (), (), ()), "sizes"),
        (lambda: Evidence((10,), (1, 2), (1,), (None,)), "counts"),
        (lambda: Evidence((100, 10), (1, 1), (1, 1), (None, None)), "sizes"),
        (lambda: Evidence((10,), (1,), (2,), (None,)), "distinct_values"),
        (lambda: Evidence((10,), (1,), (1,), (None,), float("inf")), "growth"),
    ],
)
def test_bad_values_are_rejected(factory, field):
    with pytest.raises(ValidationError, match=field):
        factory()


def test_negative_growth_is_allowed():
    assert Evidence((10, 100), (5, 4), (1, 1), (None, None), -0.01).growth == -0.01


def test_finding_rejects_plain_text_verdict(finding):
    values = {name: getattr(finding, name) for name in Finding.__slots__}
    with pytest.raises(ValidationError, match="verdict"):
        Finding(**{**values, "verdict": "likely_n_plus_one"})


def test_error_message_does_not_repeat_the_value():
    with pytest.raises(ValidationError) as caught:
        Query(0, "x", duration="secret@example.com")
    assert "secret" not in str(caught.value)
