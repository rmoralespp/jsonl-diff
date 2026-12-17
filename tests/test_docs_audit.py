"""Tests for the documentation-audit fixes (E1, G1, G6, G9)."""

import json
import runpy
import sys

import pytest

import jsonl_diff
from jsonl_diff import InputError, _cli, diff, main


def _read_meta(details_path):
    # Arrange/Act: the first line of a --details report is the meta record.
    lines = details_path.read_text(encoding="utf-8").splitlines()
    return json.loads(lines[0])


class TestIdentityErrorMessage:
    """E1 (#47): a null single-field identity must not claim scalars only."""

    def test_null_single_field_identity_reports_new_message(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": None}])
        new = write_jsonl("new.jsonl", [])

        # Act / Assert
        with pytest.raises(
            InputError,
            match="identity field 'id' must not be null for a single-field identity",
        ):
            with diff(old, new, key="id"):
                pass

    def test_missing_field_with_null_policy_reports_new_message(self, write_jsonl):
        # Arrange: with missing_key="null" an absent single-field identity is
        # treated as null, so it hits the same error as an explicit null.
        old = write_jsonl("old.jsonl", [{"value": "old"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "value": "new"}])

        # Act / Assert
        with pytest.raises(
            InputError,
            match="must not be null for a single-field identity",
        ):
            with diff(old, new, key="id", missing_key="null"):
                pass

    def test_object_identity_is_accepted(self, write_jsonl):
        # Arrange: an object is a valid (non-null) single-field identity.
        old = write_jsonl("old.jsonl", [{"id": {"a": 1}, "value": "same"}])
        new = write_jsonl("new.jsonl", [{"id": {"a": 1}, "value": "same"}])

        # Act
        with diff(old, new, key="id") as result:
            summary = result.summary

        # Assert
        assert summary.equal == 1
        assert summary.different is False

    def test_array_identity_is_accepted(self, write_jsonl):
        # Arrange: an array is a valid (non-null) single-field identity.
        old = write_jsonl("old.jsonl", [{"id": [1, 2], "value": "same"}])
        new = write_jsonl("new.jsonl", [{"id": [1, 2], "value": "same"}])

        # Act
        with diff(old, new, key="id") as result:
            summary = result.summary

        # Assert
        assert summary.equal == 1
        assert summary.different is False


class TestVersion:
    """G1 (#54): the installed version is exposed as __version__ and --version."""

    def test_module_version_matches_package_version(self):
        # Assert: pyproject.toml declares 0.4.0.
        assert jsonl_diff.__version__ == "0.4.0"

    def test_version_flag_prints_version_and_exits_zero(self, capsys):
        # Act
        with pytest.raises(SystemExit) as captured_exit:
            main(["--version"])
        captured = capsys.readouterr()

        # Assert
        assert captured_exit.value.code == 0
        assert "jsonl-diff 0.4.0" in captured.out

    def test_python_dash_m_runs_the_cli(self, monkeypatch, capsys):
        # Arrange
        monkeypatch.setattr(sys, "argv", ["jsonl-diff", "--version"])

        # Act
        with pytest.raises(SystemExit) as captured_exit:
            runpy.run_module("jsonl_diff", run_name="__main__")
        captured = capsys.readouterr()

        # Assert
        assert captured_exit.value.code == 0
        assert "jsonl-diff 0.4.0" in captured.out


class TestDetailsMetaFormat:
    """G6 (#59): the --details meta record records the effective --format."""

    def test_meta_records_jsonl_format(self, write_jsonl, tmp_path):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "value": "old"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "value": "new"}])
        details = tmp_path / "details.jsonl"

        # Act
        with diff(old, new, key="id") as result:
            _cli._write_details(result, details)

        # Assert
        meta = _read_meta(details)
        assert meta["type"] == "meta"
        assert meta["format"] == "jsonl"

    def test_meta_records_json_format(self, tmp_path):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1,"value":"old"}]', encoding="utf-8")
        new.write_text('[{"id":1,"value":"new"}]', encoding="utf-8")
        details = tmp_path / "details.jsonl"

        # Act
        with diff(old, new, key="id", format="json") as result:
            _cli._write_details(result, details)

        # Assert
        meta = _read_meta(details)
        assert meta["type"] == "meta"
        assert meta["format"] == "json"


class TestPublicSurface:
    """G9 (#62): every name listed in __all__ exists and is importable."""

    def test_all_names_exist_on_the_module(self):
        # Assert
        assert jsonl_diff.__all__
        assert len(jsonl_diff.__all__) == len(set(jsonl_diff.__all__))
        for name in jsonl_diff.__all__:
            assert isinstance(name, str)
            assert hasattr(jsonl_diff, name), "missing from jsonl_diff: {}".format(name)

    def test_all_names_are_importable(self):
        # Act / Assert
        for name in jsonl_diff.__all__:
            imported = getattr(__import__("jsonl_diff", fromlist=[name]), name)
            assert imported is getattr(jsonl_diff, name)

    def test_all_covers_the_documented_public_surface(self):
        # Assert: the entry points and types the docs promise are exported.
        for name in (
            "__version__",
            "diff",
            "main",
            "DiffResult",
            "DiffConfig",
            "Change",
            "Duplicate",
            "Summary",
            "JsonlDiffError",
            "ConfigurationError",
            "InputError",
            "DuplicateKeyError",
            "ResourceError",
        ):
            assert name in jsonl_diff.__all__
