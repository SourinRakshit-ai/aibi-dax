"""Tests for model loading and measure enumeration."""

from aibi_dax import model_io

READY_FEATURES = {
    "tables": [
        {
            "name": "Calendar",
            "columns": [{"name": "Date"}],
            "measures": [
                {"name": "Calendar fans", "expression": "DISTINCTCOUNT(Calendar[Date])"},
            ],
        },
        {
            "name": "Sales",
            "columns": [{"name": "Amount"}],
            "measures": [
                {"name": "Revenue", "expression": "[Amount Fan]"},
            ],
        },
    ],
}


def test_load_model_rejects_arrays(tmp_path):
    bad = tmp_path / "model.json"
    bad.write_text("[]", encoding="utf-8")
    try:
        model_io.load_model(str(bad))
    except TypeError as exc:
        assert "JSON object" in str(exc)
    else:
        raise AssertionError("expected TypeError for non-object JSON")


def test_list_measures_flattens_with_table_annotation():
    measures = model_io.list_measures(READY_FEATURES)
    assert [(m["table"], m["name"]) for m in measures] == [
        ("Calendar", "Calendar fans"),
        ("Sales", "Revenue"),
    ]


def test_load_model_accepts_utf8_bom(tmp_path):
    path = tmp_path / "m.json"
    path.write_bytes(b"\xef\xbb\xbf" + b'{"tables": []}')
    assert model_io.load_model(path) == {"tables": []}


def test_validate_model_checks_top_level_measures():
    import pytest

    with pytest.raises(TypeError, match="measures must be a list"):
        model_io.validate_model({"measures": "nope"})
    with pytest.raises(TypeError, match="measures\\[0\\] must be an object"):
        model_io.validate_model({"measures": [1]})
    with pytest.raises(TypeError, match="measures must be a list"):
        model_io.validate_model({"tables": [], "measures": "nope"})
    assert model_io.validate_model({"measures": [{"name": "M", "expression": "1"}]}) == {
        "measures": [{"name": "M", "expression": "1"}]
    }


def test_list_measures_includes_top_level_measures():
    model = {
        "tables": [{"name": "Sales", "measures": [{"name": "Revenue"}]}],
        "measures": [{"name": "Global", "expression": "1"}],
    }
    assert [(m["table"], m["name"]) for m in model_io.list_measures(model)] == [
        ("Sales", "Revenue"),
        ("?", "Global"),
    ]
