import io
import json
import types
from decimal import Decimal

import pytest

import jsonl_diff
from jsonl_diff import FieldOperation, diff, main


class _BrokenOutput:
    def write(self, value):
        raise OSError("consumer closed")


def _different_sources(write_jsonl):
    old = write_jsonl(
        "old.jsonl",
        [{"id": 1}, {"id": 2, "value": "before"}],
    )
    new = write_jsonl(
        "new.jsonl",
        [{"id": 2, "value": "after"}, {"id": 3}],
    )
    return old, new


class TestCliExitCodes:
    def test_json_format_compares_array_inputs(self, tmp_path, capsys):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1}]', encoding="utf-8")
        new.write_text('[{"id":1},{"id":2}]', encoding="utf-8")

        # Act
        exit_code = main([str(old), str(new), "--key", "id", "--format", "json"])
        captured = capsys.readouterr()

        # Assert
        assert exit_code == 1
        assert "added:     1" in captured.out

    def test_json_format_reads_stdin(self, tmp_path, monkeypatch, capsys):
        # Arrange
        new = tmp_path / "new.json"
        new.write_text('[{"id":1}]', encoding="utf-8")
        stdin = types.SimpleNamespace(buffer=io.BytesIO(b'[{"id":1},{"id":2}]'))
        monkeypatch.setattr(jsonl_diff.sys, "stdin", stdin)

        # Act
        exit_code = main(["-", str(new), "--key", "id", "--format", "json"])
        captured = capsys.readouterr()

        # Assert
        assert exit_code == 1
        assert "deleted:   1" in captured.out

    def test_equal_inputs_return_zero(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        exit_code = main([str(old), str(new), "--key", "id", "--quiet"])
        captured = capsys.readouterr()

        # Assert
        assert exit_code == 0
        assert captured == ("", "")

    def test_different_inputs_return_one(self, write_jsonl, capsys):
        # Arrange
        old, new = _different_sources(write_jsonl)

        # Act
        exit_code = main([str(old), str(new), "--key", "id", "--quiet"])
        captured = capsys.readouterr()

        # Assert
        assert exit_code == 1
        assert captured == ("", "")

    def test_input_error_returns_two_without_normal_output(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", ['{"id":'])

        # Act
        exit_code = main([str(old), str(new), "--key", "id"])
        captured = capsys.readouterr()

        # Assert
        assert exit_code == 2
        assert not captured.out

    @pytest.mark.parametrize("bad_side", ["OLD", "NEW"])
    def test_extreme_exponent_follows_decimal_support(
        self, write_jsonl, capsys, bad_side, decimal_supports_extreme_exponents,
    ):
        valid = write_jsonl("valid.jsonl", [{"id": 1}])
        extreme = write_jsonl("extreme.jsonl", ['{"id":1}', '{"id":2,"value":1e9999999999999999999}'])
        old, new = (extreme, valid) if bad_side == "OLD" else (valid, extreme)

        exit_code = main([str(old), str(new), "--key", "id"])
        captured = capsys.readouterr()

        if decimal_supports_extreme_exponents:
            assert exit_code == 1
            assert "{}:".format("deleted" if bad_side == "OLD" else "added") in captured.out
            assert not captured.err
        else:
            assert exit_code == 2
            assert not captured.out
            assert captured.err == "ERROR: invalid input (InvalidOperation) in {} at line 2\n".format(bad_side)

    def test_output_error_returns_two(self, write_jsonl, capsys, monkeypatch):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with monkeypatch.context() as patch:
            patch.setattr(jsonl_diff.sys, "stdout", _BrokenOutput())
            exit_code = main([str(old), str(new), "--key", "id"])
        captured = capsys.readouterr()

        # Assert
        assert exit_code == 2
        assert "ERROR: output failed (OSError)" in captured.err

    def test_invalid_usage_exits_with_three(self, capsys):
        # Arrange
        arguments = ["old.jsonl", "new.jsonl"]

        # Act
        with pytest.raises(SystemExit) as captured_exit:
            main(arguments)
        captured = capsys.readouterr()

        # Assert
        assert captured_exit.value.code == 3
        assert "the following arguments are required: --key" in captured.err

    def test_help_describes_options_and_exit_codes(self, capsys):
        with pytest.raises(SystemExit) as captured_exit:
            main(["--help"])
        captured = capsys.readouterr()

        assert captured_exit.value.code == 0
        assert "JMESPath expression" in captured.out
        assert "file:// or HTTP/HTTPS URL" in captured.out
        assert "Exit codes:" in captured.out

    def test_where_filters_records_before_comparison(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "country": "ES", "value": "old"}, {"id": 2, "country": "FR", "value": "old"}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 1, "country": "ES", "value": "new"}, {"id": 2, "country": "FR", "value": "new"}],
        )

        # Act
        exit_code = main(
            [str(old), str(new), "--key", "id", "--where", 'country == `"ES"`', "--quiet"],
        )

        # Assert: only id=1 (ES) participates, and it is modified.
        assert exit_code == 1
        assert capsys.readouterr() == ("", "")

    def test_invalid_where_expression_exits_with_three(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with pytest.raises(SystemExit) as captured_exit:
            main([str(old), str(new), "--key", "id", "--where", "country =="])
        captured = capsys.readouterr()

        # Assert
        assert captured_exit.value.code == 3
        assert not captured.out

    def test_decimal_where_does_not_hide_modified_records(self, write_jsonl, capsys):
        old = write_jsonl("old.jsonl", ['{"id":1,"amount":0.1,"value":"before"}'])
        new = write_jsonl("new.jsonl", ['{"id":1,"amount":0.1,"value":"after"}'])

        exit_code = main([str(old), str(new), "--key", "id", "--where", "amount == `0.1`"])
        captured = capsys.readouterr()

        assert exit_code == 1
        assert "modified:  1" in captured.out
        assert not captured.err

    @pytest.mark.parametrize("expression", ["amount", "length(items)"])
    def test_zero_where_result_does_not_hide_modified_records(self, write_jsonl, capsys, expression):
        old = write_jsonl("old.jsonl", [{"id": 1, "amount": 0, "items": [], "value": "before"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "amount": 0, "items": [], "value": "after"}])

        exit_code = main([str(old), str(new), "--key", "id", "--where", expression])
        captured = capsys.readouterr()

        assert exit_code == 1
        assert "modified:  1" in captured.out
        assert not captured.err

    def test_cli_and_python_api_agree_on_where_filtering(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "active": True, "value": "old"}, {"id": 2, "active": False, "value": "old"}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 1, "active": True, "value": "new"}, {"id": 2, "active": False, "value": "new"}],
        )

        # Act
        exit_code = main(
            [str(old), str(new), "--key", "id", "--where", "active == `true`", "--quiet"],
        )
        capsys.readouterr()
        with jsonl_diff.diff(old, new, key="id", where="active == `true`") as result:
            api_summary = result.summary

        # Assert
        assert (exit_code == 1) == api_summary.different
        assert api_summary == jsonl_diff.Summary(equal=0, added=0, deleted=0, modified=1)

    def test_duplicate_policy_first_keeps_first_record(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, {"id": 1, "ignored": True}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        exit_code = main(
            [str(old), str(new), "--key", "id", "--duplicates", "first", "--quiet"],
        )

        # Assert
        assert exit_code == 1
        assert capsys.readouterr() == ("", "")

    def test_missing_key_defaults_to_error(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl("old.jsonl", [{"value": "old"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "value": "new"}])

        # Act
        exit_code = main([str(old), str(new), "--key", "id", "--quiet"])

        # Assert
        assert exit_code == 2
        assert "missing identity field" in capsys.readouterr().err

    def test_missing_key_null_policy_tolerates_absent_composite_component(
        self,
        write_jsonl,
        capsys,
    ):
        # Arrange
        old = write_jsonl("old.jsonl", [{"a": 1, "value": "old"}])
        new = write_jsonl("new.jsonl", [{"a": 1, "b": None, "value": "new"}])

        # Act
        exit_code = main(
            [
                str(old),
                str(new),
                "--key",
                "a,b",
                "--missing-key",
                "null",
                "--quiet",
            ],
        )

        # Assert
        assert exit_code == 1
        assert capsys.readouterr() == ("", "")

    @pytest.mark.parametrize("stdin_side", ["old", "new"])
    def test_dash_reads_one_source_from_stdin(
        self,
        write_jsonl,
        capsys,
        monkeypatch,
        stdin_side,
    ):
        # Arrange
        source = write_jsonl("source.jsonl", [{"id": 1}])
        monkeypatch.setattr(
            jsonl_diff.sys,
            "stdin",
            io.TextIOWrapper(io.BytesIO(b'{"id":1}\n'), encoding="utf-8"),
        )
        arguments = (
            ["-", str(source), "--key", "id", "--quiet"]
            if stdin_side == "old"
            else [str(source), "-", "--key", "id", "--quiet"]
        )

        # Act
        exit_code = main(arguments)

        # Assert
        assert exit_code == 0
        assert capsys.readouterr() == ("", "")

    def test_both_sources_from_stdin_are_rejected(self, capsys):
        # Act
        with pytest.raises(SystemExit) as captured_exit:
            main(["-", "-", "--key", "id"])

        # Assert
        assert captured_exit.value.code == 3
        assert "cannot both read from stdin" in capsys.readouterr().err

    def test_schema_ignore_without_schema_diff_is_rejected(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with pytest.raises(SystemExit) as captured_exit:
            main([str(old), str(new), "--key", "id", "--schema-ignore", "/metadata"])

        # Assert
        assert captured_exit.value.code == 3
        assert "--schema-ignore requires --schema-diff" in capsys.readouterr().err

    def test_field_diff_without_details_is_rejected(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with pytest.raises(SystemExit) as captured_exit:
            main([str(old), str(new), "--key", "id", "--field-diff"])

        # Assert
        assert captured_exit.value.code == 3
        assert "--field-diff requires --details" in capsys.readouterr().err

    @pytest.mark.parametrize("details", ["", "   ", "\t"])
    def test_blank_details_path_is_rejected(self, write_jsonl, capsys, details):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with pytest.raises(SystemExit) as captured_exit:
            main([str(old), str(new), "--key", "id", "--details", details])

        # Assert
        assert captured_exit.value.code == 3
        assert "--details requires a non-empty file path" in capsys.readouterr().err


class TestKeyOptionParsing:
    def test_comma_separated_keys_with_surrounding_whitespace_are_trimmed(
        self,
        write_jsonl,
        capsys,
    ):
        # Arrange
        old = write_jsonl("old.jsonl", [{"country": "ES", "customer": 1, "value": "before"}])
        new = write_jsonl("new.jsonl", [{"country": "ES", "customer": 1, "value": "after"}])

        # Act
        exit_code = main(
            [str(old), str(new), "--key", " country , customer ", "--quiet"],
        )

        # Assert
        assert exit_code == 1
        assert capsys.readouterr() == ("", "")

    def test_empty_key_name_after_trimming_is_a_configuration_error(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with pytest.raises(SystemExit) as captured_exit:
            main([str(old), str(new), "--key", "id, "])

        # Assert
        assert captured_exit.value.code == 3

    def test_whitespace_only_key_name_is_a_configuration_error(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with pytest.raises(SystemExit) as captured_exit:
            main([str(old), str(new), "--key", "   "])

        # Assert
        assert captured_exit.value.code == 3


class TestTextOutput:
    def test_summary_format_ok(self, write_jsonl, capsys):
        # Arrange
        old, new = _different_sources(write_jsonl)

        # Act
        exit_code = main([str(old), str(new), "--key", "id"])
        captured = capsys.readouterr()

        # Assert
        assert exit_code == 1
        assert captured.out == (
            "Records:\n"
            "  equal:     0\n"
            "  added:     1\n"
            "  deleted:   1\n"
            "  modified:  1\n"
            "  OLD duplicates:  0\n"
            "  NEW duplicates:  0\n"
        )

    @pytest.mark.parametrize("target", ["old", "new", "old_alias"])
    def test_details_rejects_input_path(self, write_jsonl, tmp_path, capsys, target):
        # Arrange
        old, new = _different_sources(write_jsonl)
        alias = tmp_path / "." / "old.jsonl"
        details = {"old": old, "new": new, "old_alias": alias}[target]
        before = (old.read_bytes(), new.read_bytes())

        # Act
        with pytest.raises(SystemExit) as exit_info:
            main([str(old), str(new), "--key", "id", "--details", str(details)])
        captured = capsys.readouterr()

        # Assert
        assert exit_info.value.code == 3
        assert "--details must not be the same file" in captured.err
        assert (old.read_bytes(), new.read_bytes()) == before

    @pytest.mark.parametrize("target", ["old", "new"])
    @pytest.mark.parametrize("authority", ["", "localhost", "127.0.0.1"])
    def test_details_rejects_file_uri_input(self, write_jsonl, capsys, target, authority):
        # Arrange
        old = write_jsonl("old #%.jsonl", [{"id": 1, "value": "before"}])
        new = write_jsonl("new #%.jsonl", [{"id": 1, "value": "after"}])
        sources = [path.as_uri().replace("file://", "file://" + authority, 1) for path in (old, new)]
        details = {"old": old, "new": new}[target]
        before = (old.read_bytes(), new.read_bytes())

        # Act
        with pytest.raises(SystemExit) as exit_info:
            main([*sources, "--key", "id", "--details", str(details)])
        captured = capsys.readouterr()

        # Assert
        assert exit_info.value.code == 3
        assert "--details must not be the same file as {}".format(target.upper()) in captured.err
        assert not captured.out
        assert (old.read_bytes(), new.read_bytes()) == before

    @pytest.mark.parametrize("file_uri", [False, True])
    def test_details_rejects_hard_link_to_input(self, write_jsonl, tmp_path, capsys, file_uri):
        # Arrange
        old, new = _different_sources(write_jsonl)
        link = tmp_path / "link.jsonl"
        try:
            link.hardlink_to(old)
        except (OSError, NotImplementedError):
            pytest.skip("hard links unavailable")
        before = old.read_bytes()

        # Act
        with pytest.raises(SystemExit) as exit_info:
            main([old.as_uri() if file_uri else str(old), str(new), "--key", "id", "--details", str(link)])

        # Assert
        assert exit_info.value.code == 3
        assert old.read_bytes() == before

    def test_file_uri_inputs_allow_separate_details_output(self, write_jsonl, tmp_path, capsys):
        # Arrange
        old, new = _different_sources(write_jsonl)
        details = tmp_path / "changes.jsonl"
        details.write_text("previous report\n", encoding="utf-8")
        before = (old.read_bytes(), new.read_bytes())

        # Act
        exit_code = main([old.as_uri(), new.as_uri(), "--key", "id", "--details", str(details), "--quiet"])
        captured = capsys.readouterr()
        events = [json.loads(line) for line in details.read_text(encoding="utf-8").splitlines()]

        # Assert
        assert exit_code == 1
        assert captured == ("", "")
        assert events[-1]["type"] == "summary"
        assert events[-1]["modified"] == 1
        assert (old.read_bytes(), new.read_bytes()) == before

    def test_details_do_not_change_stdout_summary(self, write_jsonl, tmp_path, capsys):
        # Arrange
        old, new = _different_sources(write_jsonl)
        details = tmp_path / "changes.jsonl"

        # Act
        main([str(old), str(new), "--key", "id", "--details", str(details)])
        output = capsys.readouterr().out

        # Assert
        assert output == (
            "Records:\n"
            "  equal:     0\n"
            "  added:     1\n"
            "  deleted:   1\n"
            "  modified:  1\n"
            "  OLD duplicates:  0\n"
            "  NEW duplicates:  0\n"
        )

    def test_tolerated_duplicates_are_reported_for_each_source(
        self,
        write_jsonl,
        capsys,
    ):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, {"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}, {"id": 1}, {"id": 1}])

        # Act
        exit_code = main([str(old), str(new), "--key", "id", "--duplicates", "first"])
        output = capsys.readouterr().out

        # Assert
        assert exit_code == 1
        assert output.endswith(
            "  OLD duplicates:  1\n"
            "  NEW duplicates:  2\n",
        )

    def test_schema_diff_adds_observed_schema_summary(self, write_jsonl, capsys):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "legacy": "value"}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        exit_code = main(
            [
                str(old),
                str(new),
                "--key",
                "id",
                "--ignore",
                "/legacy",
                "--schema-diff",
            ],
        )
        output = capsys.readouterr().out

        # Assert
        assert exit_code == 1
        assert output == (
            "Records:\n"
            "  equal:     1\n"
            "  added:     0\n"
            "  deleted:   0\n"
            "  modified:  0\n"
            "  OLD duplicates:  0\n"
            "  NEW duplicates:  0\n"
            "\n"
            "Observed schema:\n"
            "  fields added:          0\n"
            "  fields removed:        1\n"
            "  type changes:          0\n"
            "  nullability changes:   0\n"
            "  requiredness changes:  0\n"
        )


class TestDetailsNumberOutput:
    def test_counts_and_lines_are_written_as_plain_integers(self, write_jsonl, tmp_path):
        # Arrange
        old, new = _different_sources(write_jsonl)
        details = tmp_path / "changes.jsonl"

        # Act
        main([str(old), str(new), "--key", "id", "--details", str(details), "--quiet"])
        lines = details.read_text(encoding="utf-8").splitlines()

        # Assert
        assert lines[1] == '{"key":[1],"old_line":1,"op":"deleted","type":"change"}'
        assert lines[-1] == (
            '{"added":1,"deleted":1,"equal":0,"modified":1,'
            '"new_duplicates":0,"old_duplicates":0,"type":"summary"}'
        )

    @pytest.mark.parametrize(
        "value",
        [
            "12345678901234567890",
            "0.12345678901234567890123456789",
        ],
    )
    def test_numeric_key_is_written_without_precision_loss(self, write_jsonl, tmp_path, value):
        # Arrange
        old = write_jsonl("old.jsonl", ['{"id":%s}' % value])
        new = write_jsonl("new.jsonl", [])
        details = tmp_path / "changes.jsonl"

        # Act
        main([str(old), str(new), "--key", "id", "--details", str(details), "--quiet"])
        line = details.read_text(encoding="utf-8").splitlines()[1]
        event = json.loads(line, parse_int=Decimal, parse_float=Decimal)

        # Assert
        assert event["key"] == [Decimal(value)]

    @pytest.mark.parametrize(
        "value,expected",
        [
            ("1e3", "1E+3"),
            ("1e50000000", "1E+50000000"),
            ("1e-50000000", "1E-50000000"),
        ],
    )
    def test_numeric_key_uses_compact_decimal_notation(
        self,
        write_jsonl,
        tmp_path,
        value,
        expected,
    ):
        # Arrange
        old = write_jsonl("old.jsonl", ['{"id":%s}' % value])
        new = write_jsonl("new.jsonl", [])
        details = tmp_path / "changes.jsonl"

        # Act
        main([str(old), str(new), "--key", "id", "--details", str(details), "--quiet"])
        line = details.read_text(encoding="utf-8").splitlines()[1]

        # Assert
        assert '"key":[{}]'.format(expected) in line


class TestDetailsOutput:
    @pytest.mark.parametrize("stdin_side", [None, "old"])
    def test_field_diff_writes_patches_and_field_summaries(
        self, write_jsonl, tmp_path, monkeypatch, capsys, stdin_side,
    ):
        # Arrange
        old_records = ['{"id":1,"a":1,"b":{"c":1.0}}', '{"id":2,"a":1,"gone":[1]}', '{"id":3}']
        old = write_jsonl("old.jsonl", old_records)
        new = write_jsonl("new.jsonl", ['{"id":2,"a":2,"z":true}', '{"id":1,"a":2,"b":{"c":1.00}}', '{"id":4}'])
        details = tmp_path / "changes.jsonl"
        old_argument = str(old)
        if stdin_side == "old":
            stdin = types.SimpleNamespace(buffer=io.BytesIO(old.read_bytes()))
            monkeypatch.setattr(jsonl_diff.sys, "stdin", stdin)
            old_argument = "-"

        # Act
        exit_code = main([old_argument, str(new), "--key", "id", "--details", str(details), "--field-diff", "--quiet"])
        lines = details.read_text(encoding="utf-8").splitlines()

        # Assert
        assert exit_code == 1
        assert not capsys.readouterr().out
        assert lines == [
            '{"duplicates":"error","field_diff":true,"ignore":[],"key":["id"],"missing_key":"error",'
            '"type":"meta","where":null}',
            '{"key":[1],"new_line":2,"old_line":1,"op":"modified","patch":['
            '{"old":1,"op":"replace","path":"/a","value":2},'
            '{"old":1.0,"op":"replace","path":"/b/c","value":1.00}],"type":"change"}',
            '{"key":[2],"new_line":1,"old_line":2,"op":"modified","patch":['
            '{"old":1,"op":"replace","path":"/a","value":2},'
            '{"old":[1],"op":"remove","path":"/gone"},'
            '{"op":"add","path":"/z","value":true}],"type":"change"}',
            '{"key":[3],"old_line":3,"op":"deleted","type":"change"}',
            '{"key":[4],"new_line":3,"op":"added","type":"change"}',
            '{"added":0,"path":"/a","removed":0,"replaced":2,"type":"field_summary"}',
            '{"added":0,"path":"/b/c","removed":0,"replaced":1,"type":"field_summary"}',
            '{"added":0,"path":"/gone","removed":1,"replaced":0,"type":"field_summary"}',
            '{"added":1,"path":"/z","removed":0,"replaced":0,"type":"field_summary"}',
            '{"added":1,"deleted":1,"equal":0,"modified":2,"new_duplicates":0,"old_duplicates":0,"type":"summary"}',
        ]

    def test_details_lines_end_with_lf_on_every_platform(self, write_jsonl, tmp_path):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "a": 1}, {"id": 2}])
        new = write_jsonl("new.jsonl", [{"id": 1, "a": 2}, {"id": 3}])
        details = tmp_path / "changes.jsonl"

        # Act
        main([str(old), str(new), "--key", "id", "--details", str(details), "--field-diff", "--quiet"])
        content = details.read_bytes()

        # Assert
        assert b"\r" not in content
        assert content.endswith(b"}\n")

    def test_details_change_events_match_the_changes_api(self, write_jsonl, tmp_path):
        # Arrange: escaped pointers, non-ASCII, exact decimals, nested objects, and structured keys.
        old = write_jsonl("old.jsonl", [
            '{"id":{"k":"\u00e9"},"n":2,"a/b":1,"t~":{"x":1.50,"y":[1]},"gone":null}',
            '{"id":{"k":"del"},"v":1}',
            '{"id":[1,2.0],"v":"\U0001f600"}',
        ])
        new = write_jsonl("new.jsonl", [
            '{"id":[1,2.0],"v":"\\ud83d\\ude00"}',
            '{"t~":{"x":1.5,"y":[1],"z":{}},"a/b":"1","id":{"k":"\u00e9"},"n":2}',
            '{"id":{"k":"add"},"v":1}',
        ])
        details = tmp_path / "changes.jsonl"

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            expected = [
                {
                    "type": "change",
                    "op": change.operation.value,
                    "key": list(change.key),
                    **({} if change.old_line is None else {"old_line": change.old_line}),
                    **({} if change.new_line is None else {"new_line": change.new_line}),
                    **({} if change.patch is None else {"patch": [
                        {
                            "op": field.op.value,
                            "path": field.path,
                            **({} if field.op is FieldOperation.ADD else {"old": field.old}),
                            **({} if field.op is FieldOperation.REMOVE else {"value": field.value}),
                        }
                        for field in change.patch
                    ]}),
                }
                for change in result.changes()
            ]
            jsonl_diff._write_details(result, details)
        reported = [
            event
            for event in (json.loads(line, parse_float=Decimal) for line in details.read_text("utf-8").splitlines())
            if event["type"] == "change"
        ]

        # Assert
        assert reported == expected
        assert [event["op"] for event in reported] == ["added", "deleted", "modified"]

    def test_field_summaries_spilled_to_disk_keep_totals_and_path_order(self, write_jsonl, tmp_path, monkeypatch):
        # Arrange: tiny batches force repeated SQLite merges of the same path.
        monkeypatch.setattr(jsonl_diff, "_INSERT_BATCH", 2)
        names = ["a", "b", "\u00e9", "\uff21", "\U0001f600"]
        old = write_jsonl("old.jsonl", [{"id": 1, "m": dict.fromkeys(names, 1)}, {"id": 2, "m": {"a": 1}}])
        new = write_jsonl("new.jsonl", [{"id": 1, "m": dict.fromkeys(names, 2)}, {"id": 2, "m": {"a": 2, "z": 1}}])
        details = tmp_path / "changes.jsonl"

        # Act
        main([str(old), str(new), "--key", "id", "--details", str(details), "--field-diff", "--quiet"])
        lines = [json.loads(line) for line in details.read_text(encoding="utf-8").splitlines()]

        # Assert
        summaries = [
            (line["path"], line["added"], line["replaced"]) for line in lines if line["type"] == "field_summary"
        ]
        assert summaries == [
            ("/m/a", 0, 2),
            ("/m/b", 0, 1),
            ("/m/z", 1, 0),
            ("/m/\u00e9", 0, 1),
            ("/m/\uff21", 0, 1),
            ("/m/\U0001f600", 0, 1),
        ]

    def test_field_diff_without_modified_records_writes_no_field_summaries(self, write_jsonl, tmp_path):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}, {"id": 2}])
        details = tmp_path / "changes.jsonl"

        # Act
        main([str(old), str(new), "--key", "id", "--details", str(details), "--field-diff", "--quiet"])
        types_written = [json.loads(line)["type"] for line in details.read_text(encoding="utf-8").splitlines()]

        # Assert
        assert types_written == ["meta", "change", "summary"]

    def test_file_contains_versioned_metadata_and_summary(self, write_jsonl, tmp_path, capsys):
        # Arrange
        old = write_jsonl("old.jsonl", [{"country": "ES", "customer": 1, "volatile": "old"}])
        new = write_jsonl("new.jsonl", [{"country": "ES", "customer": 1, "volatile": "new"}])
        details = tmp_path / "changes.jsonl"

        # Act
        exit_code = main(
            [
                str(old),
                str(new),
                "--key",
                "country,customer",
                "--ignore",
                "/volatile",
                "--details",
                str(details),
                "--quiet",
            ],
        )
        records = [
            json.loads(line, parse_int=Decimal, parse_float=Decimal)
            for line in details.read_text(encoding="utf-8").splitlines()
        ]

        # Assert
        assert exit_code == 0
        assert not capsys.readouterr().out
        assert records == [{
            "type": "meta",
            "key": ["country", "customer"],
            "ignore": ["/volatile"],
            "where": None,
            "duplicates": "error",
            "missing_key": "error",
        }, {
            "type": "summary",
            "equal": 1,
            "added": 0,
            "deleted": 0,
            "modified": 0,
            "old_duplicates": 0,
            "new_duplicates": 0,
        }]

    def test_file_contains_deterministically_ordered_changes(
        self,
        write_jsonl,
        tmp_path,
        capsys,
    ):
        # Arrange
        old, new = _different_sources(write_jsonl)
        details = tmp_path / "changes.jsonl"

        # Act
        main([str(old), str(new), "--key", "id", "--details", str(details)])
        records = [json.loads(line) for line in details.read_text(encoding="utf-8").splitlines()]
        capsys.readouterr()

        # Assert
        assert records[1:-1] == [
            {
                "type": "change",
                "op": "deleted",
                "key": [1],
                "old_line": 1,
            },
            {
                "type": "change",
                "op": "modified",
                "key": [2],
                "old_line": 2,
                "new_line": 1,
            },
            {
                "type": "change",
                "op": "added",
                "key": [3],
                "new_line": 2,
            },
        ]

    def test_large_numeric_key_is_written_without_precision_loss(
        self,
        write_jsonl,
        tmp_path,
    ):
        # Arrange
        old = write_jsonl("old.jsonl", ['{"id":12345678901234567890}'])
        new = write_jsonl("new.jsonl", [])
        details = tmp_path / "changes.jsonl"

        # Act
        main([str(old), str(new), "--key", "id", "--details", str(details), "--quiet"])
        records = [
            json.loads(line, parse_int=Decimal, parse_float=Decimal)
            for line in details.read_text(encoding="utf-8").splitlines()
        ]

        # Assert
        assert records[1]["key"] == [12345678901234567890]

    def test_structured_key_is_written_to_details_as_json(
        self,
        write_jsonl,
        tmp_path,
    ):
        old = write_jsonl(
            "old.jsonl",
            [{"id": {"region": "ES", "customer": 7}, "value": "before"}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": {"customer": 7, "region": "ES"}, "value": "after"}],
        )
        details = tmp_path / "changes.jsonl"

        main([str(old), str(new), "--key", "id", "--details", str(details), "--quiet"])
        records = [json.loads(line) for line in details.read_text(encoding="utf-8").splitlines()]

        assert records[1]["key"] == [{"customer": 7, "region": "ES"}]

    def test_duplicate_events_follow_meta_and_include_policy_outcome(
        self,
        write_jsonl,
        tmp_path,
        capsys,
    ):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [
                {"id": 1, "value": "selected"},
                {"id": 1, "value": "selected"},
                {"id": 1, "value": "conflicting"},
            ],
        )
        new = write_jsonl("new.jsonl", [{"id": 1, "value": "selected"}])
        details = tmp_path / "changes.jsonl"

        # Act
        exit_code = main(
            [
                str(old),
                str(new),
                "--key",
                "id",
                "--duplicates",
                "first",
                "--details",
                str(details),
                "--quiet",
            ],
        )
        records = [json.loads(line) for line in details.read_text(encoding="utf-8").splitlines()]

        # Assert
        assert exit_code == 1
        assert capsys.readouterr() == ("", "")
        assert records[0]["duplicates"] == "first"
        assert records[1:3] == [
            {
                "type": "duplicate",
                "source": "OLD",
                "key": [1],
                "selected_line": 1,
                "discarded_line": 2,
                "content_equal": True,
            },
            {
                "type": "duplicate",
                "source": "OLD",
                "key": [1],
                "selected_line": 1,
                "discarded_line": 3,
                "content_equal": False,
            },
        ]
        assert records[-1]["old_duplicates"] == 2
        assert records[-1]["new_duplicates"] == 0

    def test_schema_events_follow_meta_and_precede_record_changes(
        self,
        write_jsonl,
        tmp_path,
        capsys,
    ):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [
                {"id": 1, "age": 36, "email": None},
                {"id": 2, "age": 41, "email": "alan@example.com"},
            ],
        )
        new = write_jsonl(
            "new.jsonl",
            [
                {"id": 1, "age": "36", "email": "ada@example.com", "country": "ES"},
                {"id": 2, "age": "41", "country": "UK"},
            ],
        )
        details = tmp_path / "changes.jsonl"

        # Act
        exit_code = main(
            [
                str(old),
                str(new),
                "--key",
                "id",
                "--schema-diff",
                "--details",
                str(details),
                "--quiet",
            ],
        )
        records = [json.loads(line) for line in details.read_text(encoding="utf-8").splitlines()]

        # Assert
        assert exit_code == 1
        assert capsys.readouterr() == ("", "")
        assert records[0]["schema_diff"] is True
        assert records[0]["schema_ignore"] == []
        assert [(event["op"], event["path"]) for event in records[1:5]] == [
            ("types_changed", "/age"),
            ("field_added", "/country"),
            ("nullability_changed", "/email"),
            ("requiredness_changed", "/email"),
        ]
        assert records[1]["old"]["types"] == {"integer": 2}
        assert records[1]["new"]["types"] == {"string": 2}
        assert [event["type"] for event in records[5:7]] == ["change", "change"]
        assert records[-1]["schema"] == {
            "fields_added": 1,
            "fields_removed": 0,
            "types_changed": 1,
            "nullability_changed": 1,
            "requiredness_changed": 1,
        }


class TestQuietOutput:
    def test_quiet_suppresses_summary_but_writes_details(self, write_jsonl, tmp_path, capsys):
        # Arrange
        old, new = _different_sources(write_jsonl)
        details = tmp_path / "changes.jsonl"

        # Act
        exit_code = main(
            [
                str(old),
                str(new),
                "--key",
                "id",
                "--details",
                str(details),
                "--quiet",
            ],
        )
        captured = capsys.readouterr()

        # Assert
        assert exit_code == 1
        assert not captured.out
        assert details.is_file()
