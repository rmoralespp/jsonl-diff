import io
import json
import sqlite3
import sys
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from jsonl_diff import (
    ChangeOperation,
    ConfigurationError,
    DiffConfig,
    DiffResult,
    DuplicateKeyError,
    DuplicatePolicy,
    FieldSummary,
    InputError,
    MissingKeyPolicy,
    ResourceError,
    SchemaChangeOperation,
    SchemaSummary,
    Summary,
    _cli,
    _result,
    _storage,
    _where,
    diff,
)


class TestDiffSummary:
    def test_json_array_format_compares_array_elements(self, tmp_path):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1,"value":"before"}]', encoding="utf-8")
        new.write_text('[{"id":1,"value":"after"}]', encoding="utf-8")

        # Act
        with diff(old, new, key="id", format="json") as result:
            change = next(result.changes())

        # Assert
        assert change.operation == ChangeOperation.MODIFIED

    def test_json_array_content_preserves_parsed_numeric_representation(self, tmp_path):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1,"value":1.0}]', encoding="utf-8")
        new.write_text('[{"id":1,"value":1e0}]', encoding="utf-8")

        # Act
        with diff(old, new, key="id", format="json") as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=0, added=0, deleted=0, modified=1)

    @pytest.mark.parametrize(
        "input_format,old_content,new_content",
        [
            (
                "jsonl",
                '{"id":1,"value":%s}\n',
                '{"id":1,"value":1e100}\n',
            ),
            (
                "json",
                '[{"id":1,"value":%s}]',
                '[{"id":1,"value":1e100}]',
            ),
        ],
    )
    def test_arbitrary_size_integer_content_differs_from_exponent_notation(
        self,
        tmp_path,
        input_format,
        old_content,
        new_content,
    ):
        # Arrange
        old = tmp_path / ("old." + input_format)
        new = tmp_path / ("new." + input_format)
        old.write_text(old_content % ("1" + "0" * 100), encoding="utf-8")
        new.write_text(new_content, encoding="utf-8")

        # Act
        with diff(old, new, key="id", format=input_format) as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=0, added=0, deleted=0, modified=1)

    def test_json_array_locations_are_one_based_element_ordinals(self, tmp_path):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1},{"id":2}]', encoding="utf-8")
        new.write_text('[{"id":1},{"id":3}]', encoding="utf-8")

        # Act
        with diff(old, new, key="id", format="json") as result:
            changes = list(result.changes())

        # Assert
        assert [(change.operation, change.old_line, change.new_line) for change in changes] == [
            (ChangeOperation.DELETED, 2, None),
            (ChangeOperation.ADDED, None, 2),
        ]

    def test_json_array_duplicate_locations_are_element_ordinals(self, tmp_path):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1},{"id":1}]', encoding="utf-8")
        new.write_text('[{"id":1}]', encoding="utf-8")

        # Act
        with diff(old, new, key="id", format="json", duplicates="first") as result:
            duplicate = next(result.duplicates())

        # Assert
        assert (duplicate.selected_line, duplicate.discarded_line) == (1, 2)

    def test_records_in_different_physical_order_are_classified_by_identity(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [
                {"id": 1, "value": "same"},
                {"id": 2, "value": "deleted"},
                {"id": 3, "value": "before"},
            ],
        )
        new = write_jsonl(
            "new.jsonl",
            [
                {"id": 3, "value": "after"},
                {"id": 4, "value": "added"},
                {"value": "same", "id": 1},
            ],
        )

        # Act
        with diff(old, new, key="id") as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=1, added=1, deleted=1, modified=1)

    def test_summary_properties_expose_classification(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, {"id": 2}])
        new = write_jsonl("new.jsonl", [{"id": 2, "changed": True}, {"id": 3}])

        # Act
        with diff(old, new, key="id") as result:
            values = (result.equal, result.added, result.deleted, result.modified, result.different)

        # Assert
        assert values == (0, 1, 1, 1, True)

    def test_equal_inputs_report_not_different(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with diff(old, new, key="id") as result:
            different = result.different

        # Assert
        assert different is False


class TestIdentityKeys:
    @pytest.mark.parametrize(
        "identity",
        [
            {"region": "ES", "customer": 7},
            ["ES", 7, {"active": True}],
        ],
    )
    def test_structured_identity_values_are_supported(self, write_jsonl, identity):
        old = write_jsonl("old.jsonl", [{"id": identity, "value": "before"}])
        new = write_jsonl("new.jsonl", [{"id": identity, "value": "after"}])

        with diff(old, new, key="id") as result:
            change = next(result.changes())

        assert change.key == (identity,)
        assert change.operation == ChangeOperation.MODIFIED

    def test_identity_object_member_order_is_ignored(self, write_jsonl):
        old = write_jsonl("old.jsonl", ['{"id":{"a":1,"b":{"x":2,"y":3}}}'])
        new = write_jsonl("new.jsonl", ['{"id":{"b":{"y":3,"x":2},"a":1}}'])

        with diff(old, new, key="id") as result:
            summary = result.summary

        assert summary == Summary(equal=1, added=0, deleted=0, modified=0)

    def test_identity_array_order_is_significant(self, write_jsonl):
        old = write_jsonl("old.jsonl", ['{"id":[1,2]}'])
        new = write_jsonl("new.jsonl", ['{"id":[2,1]}'])

        with diff(old, new, key="id") as result:
            summary = result.summary

        assert summary == Summary(equal=0, added=1, deleted=1, modified=0)

    def test_nested_numeric_identity_representation_is_significant(self, write_jsonl):
        old = write_jsonl("old.jsonl", ['{"id":{"version":1,"values":[2.0]}}'])
        new = write_jsonl("new.jsonl", ['{"id":{"version":1.0,"values":[2e0]}}'])

        with diff(old, new, key="id") as result:
            summary = result.summary

        assert summary == Summary(equal=0, added=1, deleted=1, modified=0)

    def test_composite_key_is_returned_as_typed_tuple(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"country": "ES", "customer": 7, "value": "before"}])
        new = write_jsonl("new.jsonl", [{"country": "ES", "customer": 7, "value": "after"}])

        # Act
        with diff(old, new, key=("country", "customer")) as result:
            change = next(result.changes())

        # Assert
        assert change.key == ("ES", 7)
        assert [type(value) for value in change.key] == [str, int]

    def test_key_numbers_use_the_same_types_as_patch_values(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", ['{"id":[7,1.5],"v":1}'])
        new = write_jsonl("new.jsonl", ['{"id":[7,1.5],"v":2.5}'])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            change = next(result.changes())

        # Assert
        (key,) = change.key
        (field_change,) = change.patch
        assert [type(value) for value in key] == [type(field_change.old), type(field_change.value)] == [int, Decimal]

    def test_composite_key_option_order_does_not_change_identity(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"a": 1, "b": 2, "value": "old"}])
        new = write_jsonl("new.jsonl", [{"a": 1, "b": 2, "value": "new"}])

        # Act
        with diff(old, new, key=("a", "b")) as first:
            first_change = next(first.changes())
        with diff(old, new, key=("b", "a")) as second:
            second_change = next(second.changes())

        # Assert
        assert first_change.key == second_change.key == (1, 2)

    @pytest.mark.parametrize(
        "old_key,new_key",
        [
            ('"1"', "1"),
            ("true", "1"),
        ],
    )
    def test_identity_scalar_types_are_significant(self, write_jsonl, old_key, new_key):
        # Arrange
        old = write_jsonl("old.jsonl", ['{"id":%s}' % old_key])
        new = write_jsonl("new.jsonl", ['{"id":%s}' % new_key])

        # Act
        with diff(old, new, key="id") as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=0, added=1, deleted=1, modified=0)

    @pytest.mark.parametrize(
        "old_number,new_number",
        [
            ("1", "1.0"),
            ("1.0", "1e0"),
            ("-0", "0.0"),
        ],
    )
    def test_different_numeric_identity_representations_are_added_and_deleted(
        self,
        write_jsonl,
        old_number,
        new_number,
    ):
        # Arrange
        old = write_jsonl("old.jsonl", ['{"id":%s,"value":%s}' % (old_number, old_number)])
        new = write_jsonl("new.jsonl", ['{"id":%s,"value":%s}' % (new_number, new_number)])

        # Act
        with diff(old, new, key="id") as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=0, added=1, deleted=1, modified=0)

    def test_numeric_identity_spellings_with_same_parsed_representation_match(
        self,
        write_jsonl,
    ):
        old = write_jsonl("old.jsonl", ['{"id":1}'])
        new = write_jsonl("new.jsonl", ['{"id":1e0}'])

        with diff(old, new, key="id") as result:
            summary = result.summary

        assert summary == Summary(equal=1, added=0, deleted=0, modified=0)

    @pytest.mark.parametrize("input_format", ["jsonl", "json"])
    @pytest.mark.parametrize("exponent", [50000000, 999999999999999999])
    def test_extreme_exponents_remain_compact(self, write_jsonl, input_format, exponent):
        # Arrange
        record = '{"id":1e%d,"value":1e-%d}' % (exponent, exponent)
        records = [record] if input_format == "jsonl" else ["[" + record + "]"]
        old = write_jsonl("old." + input_format, records)
        new = write_jsonl("new." + input_format, records)

        # Act
        with diff(old, new, key="id", format=input_format) as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=1, added=0, deleted=0, modified=0)


class TestContentComparison:
    def test_nested_object_member_order_is_ignored(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", ['{"id":1,"data":{"a":1,"b":2}}'])
        new = write_jsonl("new.jsonl", ['{"data":{"b":2,"a":1},"id":1}'])

        # Act
        with diff(old, new, key="id") as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=1, added=0, deleted=0, modified=0)

    def test_array_member_order_is_significant(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "items": [1, 2, 3]}])
        new = write_jsonl("new.jsonl", [{"id": 1, "items": [3, 2, 1]}])

        # Act
        with diff(old, new, key="id") as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=0, added=0, deleted=0, modified=1)


class TestIgnoredFields:
    def test_exact_pointer_does_not_ignore_same_name_at_another_depth(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "updated_at": "old", "metadata": {"updated_at": "old"}}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 1, "updated_at": "new", "metadata": {"updated_at": "new"}}],
        )

        # Act
        with diff(old, new, key="id", ignore=("/updated_at",)) as result:
            summary = result.summary

        # Assert
        assert summary.modified == 1

    @pytest.mark.parametrize(
        "pointer,field",
        [
            ("/a~1b", "a/b"),
            ("/tilde~0name", "tilde~name"),
        ],
    )
    def test_pointer_escapes_select_exact_object_member(self, write_jsonl, pointer, field):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, field: "old"}])
        new = write_jsonl("new.jsonl", [{"id": 1, field: "new"}])

        # Act
        with diff(old, new, key="id", ignore=(pointer,)) as result:
            summary = result.summary

        # Assert
        assert summary.equal == 1

    def test_absent_pointer_is_not_an_error(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "volatile": "new"}])

        # Act
        with diff(old, new, key="id", ignore=("/volatile",)) as result:
            summary = result.summary

        # Assert
        assert summary.equal == 1

    def test_pointer_traversing_array_is_rejected(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "items": [{"volatile": "old"}]}])
        new = write_jsonl("new.jsonl", [{"id": 1, "items": [{"volatile": "new"}]}])

        # Act / Assert
        with pytest.raises(InputError, match="ignore paths may not traverse arrays"):
            with diff(old, new, key="id", ignore=("/items/0/volatile",)):
                pass

    def test_ignored_identity_field_is_rejected(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act / Assert
        with pytest.raises(ConfigurationError, match="identity field 'id' cannot be ignored"):
            diff(old, new, key="id", ignore=("/id",))

    @pytest.mark.parametrize("pointer", ["updated_at", "/bad~escape"])
    def test_invalid_pointer_is_rejected(self, write_jsonl, pointer):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act / Assert
        with pytest.raises(ConfigurationError):
            diff(old, new, key="id", ignore=(pointer,))


class TestWhereFiltering:
    def test_where_omitted_behaves_like_before(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "country": "ES"}, {"id": 2, "country": "FR"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "country": "ES"}, {"id": 2, "country": "FR"}])

        # Act
        with diff(old, new, key="id") as result:
            summary = result.summary

        # Assert
        assert result.config.where is None
        assert summary == Summary(equal=2, added=0, deleted=0, modified=0)

    def test_where_selects_matching_records_only(self, write_jsonl):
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
        with diff(old, new, key="id", where='country == `"ES"`') as result:
            summary = result.summary

        # Assert: id=2 (FR) never enters the comparison at all.
        assert summary == Summary(equal=0, added=0, deleted=0, modified=1)

    @pytest.mark.parametrize(
        "value,modified",
        [
            ("0", 1),
            ("0.0", 1),
            ("-0.00", 1),
            ("1", 1),
            ("true", 1),
            ("false", 0),
            ("null", 0),
            ('""', 0),
            ("[]", 0),
            ("{}", 0),
            ('"0"', 1),
            ("[0]", 1),
            ('{"n":0}', 1),
        ],
    )
    def test_where_uses_jmespath_truthiness(self, write_jsonl, value, modified):
        record = '{"id":1,"value":%s,"version":%%s}' % value
        old = write_jsonl("old.jsonl", [record % 1])
        new = write_jsonl("new.jsonl", [record % 2])

        with diff(old, new, key="id", where="value") as result:
            assert result.summary == Summary(equal=0, added=0, deleted=0, modified=modified)

    @pytest.mark.parametrize("old_value,new_value", [(0, 1), (1, 0)])
    def test_where_zero_transition_remains_a_modification(self, write_jsonl, old_value, new_value):
        old = write_jsonl("old.jsonl", [{"id": 1, "amount": old_value}])
        new = write_jsonl("new.jsonl", [{"id": 1, "amount": new_value}])

        with diff(old, new, key="id", where="amount") as result:
            assert result.summary == Summary(equal=0, added=0, deleted=0, modified=1)

    def test_where_is_applied_independently_per_side(self, write_jsonl):
        # Arrange: id=2 only matches the filter in NEW, so it must appear as
        # an addition rather than modified/equal.
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "active": True}, {"id": 2, "active": False}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 1, "active": True}, {"id": 2, "active": True}],
        )

        # Act
        with diff(old, new, key="id", where="active == `true`") as result:
            summary = result.summary
            changes = list(result.changes())

        # Assert
        assert summary == Summary(equal=1, added=1, deleted=0, modified=0)
        assert changes[0].operation == ChangeOperation.ADDED
        assert changes[0].key == (2,)

    def test_filtered_records_are_not_reported_as_changes(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "active": False, "value": "old"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "active": False, "value": "new"}])

        # Act
        with diff(old, new, key="id", where="active == `true`") as result:
            summary = result.summary
            changes = list(result.changes())

        # Assert
        assert summary == Summary(equal=0, added=0, deleted=0, modified=0)
        assert changes == []

    @pytest.mark.parametrize("input_format", ["jsonl", "json"])
    @pytest.mark.parametrize(
        "amount,literal,modified",
        [
            ("0.1", "0.1", 1),
            ("0.1000000000000000000000000001", "0.1000000000000000000000000001", 1),
            ("0.1000000000000000000000000001", "0.1", 0),
            ("1e1000", "1e1000", 1),
        ],
    )
    def test_where_preserves_decimal_literal_precision(self, tmp_path, input_format, amount, literal, modified):
        old = tmp_path / ("old." + input_format)
        new = tmp_path / ("new." + input_format)
        for path, version in ((old, 1), (new, 2)):
            record = '{"id":1,"amount":%s,"version":%s}' % (amount, version)
            path.write_text("[" + record + "]" if input_format == "json" else record + "\n", encoding="utf-8")

        with diff(old, new, key="id", format=input_format, where="amount == `%s`" % literal) as result:
            assert result.summary == Summary(equal=0, added=0, deleted=0, modified=modified)

    @pytest.mark.parametrize(
        "expression,modified",
        [
            ("abs(amount) == `0.1` && type(amount) == 'number'", 1),
            ("abs(`-0.12345678901234567890123456789`) == `0.12345678901234567890123456789`", 1),
            ("to_number(amount) == `0.1` && to_number(text) == `0.1`", 1),
            ("to_number(amount) == `0`", 0),
            ("sum(values) == `1.3` && sort(values) == `[0.1,0.2,1]`", 1),
            ("max(values) == `1` && min(values) == `0.1`", 1),
            ("avg(`[0.1,0.2]`) == `0.15`", 1),
            ("avg(int_values) == `0.1`", 1),
            ("ceil(amount) == `1` && floor(amount) == `0`", 1),
            (
                "sort_by(items, &amount)[0].amount == `0.1`"
                " && max_by(items, &amount).amount == `1` && min_by(items, &amount).amount == `0.1`",
                1,
            ),
            ("to_string(amount) == '0.1' && to_string(values) == '[0.1,0.2,1]'", 1),
            ('payload == `{"numbers":[0.1,0.2],"text":"a\\`b"}`', 1),
            ("amount > `0.1`", 0),
            (
                "to_number('invalid') == `null` && to_number('12') == `12`"
                " && to_number(`true`) == `null` && to_number('NaN') == `null` && type('x') == 'string'",
                1,
            ),
            ("avg(`[]`) == `null` && abs(`-2`) == `2` && to_string('x') == 'x'", 1),
        ],
    )
    def test_where_numeric_functions_support_decimals(self, write_jsonl, expression, modified):
        record = (
            '{"id":1,"amount":0.1,"text":"0.1","values":[0.1,0.2,1],'
            '"int_values":[0,0,1,0,0,0,0,0,0,0],"items":[{"amount":1},{"amount":0.1}],'
            '"payload":{"numbers":[0.1,0.2],"text":"a`b"},"version":%s}'
        )
        old = write_jsonl("old.jsonl", [record % 1])
        new = write_jsonl("new.jsonl", [record % 2])

        with diff(old, new, key="id", where=expression) as result:
            assert result.summary == Summary(equal=0, added=0, deleted=0, modified=modified)

    @pytest.mark.parametrize(
        "payload",
        [
            {"b": "\u00f1", "a": 1},
            {"\u4e2d": "\U0001f600"},
            ["\x7f", "\"\\/\b\f\n\r\t"],
            {"literal": r"\u00f1", "text": "\u00f1"},
            "\u00f1\U0001f600",
        ],
    )
    def test_where_to_string_preserves_standard_json_escaping(self, write_jsonl, payload):
        old = write_jsonl("old.jsonl", [{"id": 1, "payload": payload, "version": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "payload": payload, "version": 2}])
        expected = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
        expression = "to_string(payload) == `%s`" % json.dumps(expected)

        with diff(old, new, key="id", where=expression) as result:
            assert result.summary == Summary(equal=0, added=0, deleted=0, modified=1)

    def test_where_to_string_preserves_escaping_with_decimal_numbers(self, write_jsonl):
        record = (
            r'{"id":1,"payload":{"b":"\u00f1","a":[0.10000000000000000001,"\ud83d\ude00"]},'
            r'"version":%s}'
        )
        old = write_jsonl("old.jsonl", [record % 1])
        new = write_jsonl("new.jsonl", [record % 2])
        expected = r'{"b":"\u00f1","a":[0.10000000000000000001,"\ud83d\ude00"]}'
        expression = "to_string(payload) == `%s`" % json.dumps(expected)

        with diff(old, new, key="id", where=expression) as result:
            assert result.summary == Summary(equal=0, added=0, deleted=0, modified=1)

    def test_where_rejects_nonfinite_numeric_literals_before_reading_inputs(self):
        with pytest.raises(ConfigurationError, match="invalid --where expression"):
            diff("missing-old.jsonl", "missing-new.jsonl", key="id", where="amount == `NaN`")

    def test_where_extreme_numeric_literal_follows_decimal_support(
        self, write_jsonl, decimal_supports_extreme_exponents,
    ):
        expression = "amount == `1e9999999999999999999`"
        if not decimal_supports_extreme_exponents:
            with pytest.raises(ConfigurationError, match="invalid --where expression"):
                diff("missing-old.jsonl", "missing-new.jsonl", key="id", where=expression)
            return

        old = write_jsonl("old.jsonl", ['{"id":1,"amount":1e9999999999999999999,"version":1}'])
        new = write_jsonl("new.jsonl", ['{"id":1,"amount":1e9999999999999999999,"version":2}'])

        with diff(old, new, key="id", where=expression) as result:
            assert result.summary == Summary(equal=0, added=0, deleted=0, modified=1)

    def test_where_decimal_arithmetic_failure_reports_source_and_line(self, write_jsonl):
        source = write_jsonl("data.jsonl", ['{"id":1,"values":[1e1000000]}'])

        with pytest.raises(InputError, match="OLD at line 1"):
            with diff(source, source, key="id", where="sum(values) > `0`"):
                pass

    def test_where_decimal_support_does_not_change_default_jmespath(self, write_jsonl):
        import jmespath

        source = write_jsonl("data.jsonl", ['{"id":1,"amount":0.1}'])
        expression = "amount == `0.1`"
        with diff(source, source, key="id", where=expression) as result:
            assert result.equal == 1

        assert jmespath.search(expression, {"amount": 0.1}) is True

    def test_filtered_records_do_not_trigger_duplicate_detection(self, write_jsonl):
        # Arrange: two records share id=1 but only one passes the filter.
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "active": True}, {"id": 1, "active": False}],
        )
        new = write_jsonl("new.jsonl", [{"id": 1, "active": True}])

        # Act
        with diff(old, new, key="id", where="active == `true`") as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=1, added=0, deleted=0, modified=0)

    def test_where_runtime_type_error_is_reported_as_input_error(self, write_jsonl):
        # Arrange: sum() requires an array of numbers; "values" holds strings.
        old = write_jsonl("old.jsonl", [{"id": 1, "values": ["a", "b"]}])
        new = write_jsonl("new.jsonl", [])

        # Act / Assert
        with pytest.raises(InputError, match="OLD at line 1"):
            with diff(old, new, key="id", where="sum(values) > `0`"):
                pass

    def test_where_supports_nested_field_expressions(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "meta": {"active": True}, "value": "old"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "meta": {"active": True}, "value": "new"}])
        skipped_old = write_jsonl("old_skip.jsonl", [{"id": 1, "meta": {"active": False}}])
        skipped_new = write_jsonl("new_skip.jsonl", [{"id": 1, "meta": {"active": False}}])

        # Act
        with diff(old, new, key="id", where="meta.active == `true`") as matched:
            matched_summary = matched.summary
        with diff(skipped_old, skipped_new, key="id", where="meta.active == `true`") as skipped:
            skipped_summary = skipped.summary

        # Assert
        assert matched_summary == Summary(equal=0, added=0, deleted=0, modified=1)
        assert skipped_summary == Summary(equal=0, added=0, deleted=0, modified=0)

    def test_where_supports_array_expressions(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "tags": ["a", "b"], "value": "old"}, {"id": 2, "tags": ["c"], "value": "old"}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 1, "tags": ["a", "b"], "value": "new"}, {"id": 2, "tags": ["c"], "value": "new"}],
        )

        # Act
        with diff(old, new, key="id", where='contains(tags, `"a"`)') as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=0, added=0, deleted=0, modified=1)

    def test_where_filtering_out_all_records_is_not_an_error(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "active": False}])
        new = write_jsonl("new.jsonl", [{"id": 2, "active": False}])

        # Act
        with diff(old, new, key="id", where="active == `true`") as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=0, added=0, deleted=0, modified=0)

    def test_invalid_where_expression_is_a_configuration_error(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act / Assert
        with pytest.raises(ConfigurationError):
            diff(old, new, key="id", where="country ==")

    def test_where_combined_with_composite_key(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"a": 1, "b": 2, "country": "ES", "value": "old"}, {"a": 3, "b": 4, "country": "FR", "value": "old"}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"a": 1, "b": 2, "country": "ES", "value": "new"}, {"a": 3, "b": 4, "country": "FR", "value": "new"}],
        )

        # Act
        with diff(old, new, key=("a", "b"), where='country == `"ES"`') as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=0, added=0, deleted=0, modified=1)

    def test_where_combined_with_ignore(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "country": "ES", "updated_at": "t0", "value": "same"}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 1, "country": "ES", "updated_at": "t1", "value": "same"}],
        )

        # Act
        with diff(old, new, key="id", where='country == `"ES"`', ignore=("/updated_at",)) as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=1, added=0, deleted=0, modified=0)

    def test_where_expression_is_compiled_once_and_reused(self, write_jsonl, monkeypatch):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "active": True}, {"id": 2, "active": True}])
        new = write_jsonl("new.jsonl", [{"id": 1, "active": True}, {"id": 2, "active": True}])
        calls = []
        original_compile = _where._compile_where

        def counting_compile(expression):
            calls.append(expression)
            return original_compile(expression)

        monkeypatch.setattr(_result, "_compile_where", counting_compile)

        # Act
        with diff(old, new, key="id", where="active == `true`") as result:
            summary = result.summary

        # Assert: compiled once during eager configuration validation and reused
        # for every record (4 records total).
        assert summary == Summary(equal=2, added=0, deleted=0, modified=0)
        assert calls == ["active == `true`"]


class TestInputValidation:
    @pytest.mark.parametrize(
        "record",
        [
            '{"id":1',
            '{"id":NaN}',
            '{"id":Infinity}',
            '{"id":-Infinity}',
        ],
    )
    def test_invalid_json_is_rejected(self, write_jsonl, record):
        # Arrange
        old = write_jsonl("old.jsonl", [record])
        new = write_jsonl("new.jsonl", [])

        # Act / Assert
        with pytest.raises(InputError):
            with diff(old, new, key="id"):
                pass

    def test_duplicate_object_keys_follow_last_wins(self, write_jsonl):
        # Arrange: a repeated property keeps the last occurrence, so both records
        # collapse to {"id": 2} and compare equal.
        old = write_jsonl("old.jsonl", ['{"id":1,"id":2}'])
        new = write_jsonl("new.jsonl", ['{"id":2}'])

        # Act
        with diff(old, new, key="id") as result:
            summary = result.summary

        # Assert
        assert summary == Summary(equal=1, added=0, deleted=0, modified=0)

    @pytest.mark.parametrize("record", ["[]", '"record"', "1", "true", "null"])
    def test_non_object_record_is_rejected(self, write_jsonl, record):
        # Arrange
        old = write_jsonl("old.jsonl", [record])
        new = write_jsonl("new.jsonl", [])

        # Act / Assert
        with pytest.raises(InputError, match="each record must be a JSON object"):
            with diff(old, new, key="id"):
                pass

    @pytest.mark.parametrize(
        "record,message",
        [
            ({}, "missing identity field"),
            ({"id": None}, "must not be null for a single-field identity"),
        ],
    )
    def test_invalid_identity_component_is_rejected(self, write_jsonl, record, message):
        # Arrange
        old = write_jsonl("old.jsonl", [record])
        new = write_jsonl("new.jsonl", [])

        # Act / Assert
        with pytest.raises(InputError, match=message):
            with diff(old, new, key="id"):
                pass

    def test_null_component_is_accepted_in_composite_identity(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"a": 1, "b": None, "value": "old"}])
        new = write_jsonl("new.jsonl", [{"a": 1, "b": None, "value": "new"}])

        # Act
        with diff(old, new, key=("a", "b")) as result:
            change = next(result.changes())

        # Assert
        assert change.key == (1, None)
        assert change.operation == ChangeOperation.MODIFIED

    def test_null_component_still_distinguishes_composite_identities(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"a": 1, "b": None, "value": "one"}, {"a": 2, "b": None, "value": "two"}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"a": 1, "b": None, "value": "one"}, {"a": 2, "b": None, "value": "changed"}],
        )

        # Act
        with diff(old, new, key=("a", "b")) as result:
            summary = result.summary

        # Assert
        assert summary == Summary(added=0, deleted=0, equal=1, modified=1)

    def test_missing_identity_field_defaults_to_error(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"value": "old"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "value": "new"}])

        # Act / Assert
        with pytest.raises(InputError, match="missing identity field"):
            with diff(old, new, key="id"):
                pass

    def test_missing_composite_identity_field_defaults_to_error(self, write_jsonl):
        old = write_jsonl("old.jsonl", [{"a": 1, "value": "old"}])
        new = write_jsonl("new.jsonl", [{"a": 1, "b": 2, "value": "new"}])

        with pytest.raises(InputError, match="missing identity field 'b'"):
            with diff(old, new, key=("a", "b")):
                pass

    def test_missing_key_null_policy_treats_absent_field_as_null(self, write_jsonl):
        # Arrange: "b" is absent from OLD and explicitly null in NEW; with the
        # "null" policy both are treated as the same composite identity.
        old = write_jsonl("old.jsonl", [{"a": 1, "value": "old"}])
        new = write_jsonl("new.jsonl", [{"a": 1, "b": None, "value": "new"}])

        # Act
        with diff(old, new, key=("a", "b"), missing_key=MissingKeyPolicy.NULL) as result:
            change = next(result.changes())

        # Assert
        assert change.key == (1, None)
        assert change.operation == ChangeOperation.MODIFIED

    def test_missing_key_null_policy_still_rejects_single_field_identity(self, write_jsonl):
        # Arrange: a single-field identity may not collapse to null, so the
        # "null" policy still raises for the missing field, same as an
        # explicit null value would.
        old = write_jsonl("old.jsonl", [{"value": "old"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "value": "new"}])

        # Act / Assert
        with pytest.raises(InputError, match="must not be null for a single-field identity"):
            with diff(old, new, key="id", missing_key="null"):
                pass

    def test_missing_key_null_policy_can_collide_across_missing_records(self, write_jsonl):
        # Arrange: two distinct OLD records both missing "b" collapse into one
        # (1, None) identity under the "null" policy, matching the documented
        # collision risk of explicit composite nulls.
        old = write_jsonl(
            "old.jsonl",
            [{"a": 1, "value": "first"}, {"a": 1, "value": "second"}],
        )
        new = write_jsonl("new.jsonl", [])

        # Act / Assert
        with pytest.raises(DuplicateKeyError):
            with diff(old, new, key=("a", "b"), missing_key="null"):
                pass

    def test_invalid_missing_key_policy_is_rejected(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act / Assert
        with pytest.raises(ConfigurationError, match="invalid missing-key policy"):
            with diff(old, new, key="id", missing_key="bogus"):
                pass

    def test_duplicate_identity_reports_source_and_physical_lines(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, {"id": 2}, {"id": 1}])
        new = write_jsonl("new.jsonl", [])

        # Act
        with pytest.raises(DuplicateKeyError) as captured:
            with diff(old, new, key="id"):
                pass

        # Assert
        assert captured.value.lines == (1, 3)
        assert captured.value.source == "OLD"

    def test_duplicate_identity_uses_msgspec_numeric_notation(self, write_jsonl):
        old = write_jsonl("old.jsonl", ['{"id":1e3}', '{"id":1e3}'])
        new = write_jsonl("new.jsonl", [])

        with pytest.raises(DuplicateKeyError, match=r"duplicate key \[1E\+3\]"):
            with diff(old, new, key="id"):
                pass

    def test_duplicate_identity_is_detected_across_insert_batches(self, write_jsonl):
        # A duplicate whose two occurrences are separated by more than one
        # insert batch must still report the exact first and duplicate physical
        # lines, exercising the batched-insert cleanup-and-replay path.
        span = _storage._INSERT_BATCH + 500
        records = [{"id": index + 100_000} for index in range(span)]
        records[-1] = {"id": 100_000}
        old = write_jsonl("old.jsonl", records)
        new = write_jsonl("new.jsonl", [])

        # Act
        with pytest.raises(DuplicateKeyError) as captured:
            with diff(old, new, key="id"):
                pass

        # Assert
        assert captured.value.key == (100_000,)
        assert captured.value.lines == (1, span)
        assert captured.value.source == "OLD"

    @pytest.mark.parametrize(
        "policy,expected",
        [
            (
                DuplicatePolicy.FIRST,
                Summary(equal=1, added=0, deleted=0, modified=0, old_duplicates=1),
            ),
            (
                DuplicatePolicy.LAST,
                Summary(equal=0, added=0, deleted=0, modified=1, old_duplicates=1),
            ),
        ],
    )
    def test_duplicate_policy_selects_record(self, write_jsonl, policy, expected):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "value": "first"}, {"id": 1, "value": "last"}],
        )
        new = write_jsonl("new.jsonl", [{"id": 1, "value": "first"}])

        # Act
        with diff(old, new, key="id", duplicates=policy) as result:
            summary = result.summary

        # Assert
        assert summary == expected

    @pytest.mark.parametrize(
        "policy,selected_line,discarded",
        [
            (DuplicatePolicy.FIRST, 1, [(2, False), (3, True)]),
            (DuplicatePolicy.LAST, 3, [(1, True), (2, False)]),
        ],
    )
    def test_tolerated_duplicates_report_selected_and_discarded_occurrences(
        self,
        write_jsonl,
        policy,
        selected_line,
        discarded,
    ):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [
                {"id": 1, "value": "selected"},
                {"id": 1, "value": "conflicting"},
                {"id": 1, "value": "selected"},
            ],
        )
        new = write_jsonl("new.jsonl", [{"id": 1, "value": "selected"}])

        # Act
        with diff(old, new, key="id", duplicates=policy) as result:
            summary = result.summary
            duplicates = list(result.duplicates())

        # Assert
        assert summary == Summary(
            equal=1,
            added=0,
            deleted=0,
            modified=0,
            old_duplicates=2,
        )
        assert summary.different is False
        assert summary.has_duplicates is True
        assert summary.has_issues is True
        assert [
            (
                duplicate.source,
                duplicate.key,
                duplicate.selected_line,
                duplicate.discarded_line,
                duplicate.content_equal,
            )
            for duplicate in duplicates
        ] == [
            ("OLD", (1,), selected_line, line, content_equal)
            for line, content_equal in discarded
        ]

    def test_duplicate_counts_are_extra_occurrences_on_each_side(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, {"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}, {"id": 1}, {"id": 1}])

        # Act
        with diff(old, new, key="id", duplicates="first") as result:
            summary = result.summary
            sources = [duplicate.source for duplicate in result.duplicates()]

        # Assert
        assert summary.old_duplicates == 1
        assert summary.new_duplicates == 2
        assert sources == ["OLD", "NEW", "NEW"]

    def test_duplicate_content_equality_uses_ignored_content(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [
                {"id": 1, "value": "same", "metadata": "first"},
                {"id": 1, "value": "same", "metadata": "last"},
            ],
        )
        new = write_jsonl("new.jsonl", [{"id": 1, "value": "same"}])

        # Act
        with diff(old, new, key="id", ignore=("/metadata",), duplicates="first") as result:
            duplicate = next(result.duplicates())

        # Assert
        assert duplicate.content_equal is True

    def test_invalid_duplicate_policy_is_rejected(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [])
        new = write_jsonl("new.jsonl", [])

        # Act / Assert
        with pytest.raises(ConfigurationError, match="invalid duplicate policy"):
            diff(old, new, key="id", duplicates="unknown")

    def test_malformed_record_reports_physical_line(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, '{"id":'])
        new = write_jsonl("new.jsonl", [])

        # Act
        with pytest.raises(InputError) as captured:
            with diff(old, new, key="id"):
                pass

        # Assert
        assert captured.value.line == 2

    @pytest.mark.parametrize("input_format", ["jsonl", "json"])
    @pytest.mark.parametrize("number", ["1e9999999999999999999", "1e-9999999999999999999"])
    def test_extreme_exponents_follow_decimal_support(
        self, write_jsonl, input_format, number, decimal_supports_extreme_exponents,
    ):
        old_records = ['{"id":1}']
        new_records = ['{"id":1}', '{"id":2,"value":%s}' % number]
        if input_format == "json":
            old_records = ["[" + ",".join(old_records) + "]"]
            new_records = ["[" + ",".join(new_records) + "]"]
        old = write_jsonl("old." + input_format, old_records)
        new = write_jsonl("new." + input_format, new_records)

        if decimal_supports_extreme_exponents:
            with diff(old, new, key="id", format=input_format) as result:
                assert result.summary == Summary(equal=1, added=1, deleted=0, modified=0)
            return

        with pytest.raises(InputError, match=r"invalid input \(InvalidOperation\)") as captured:
            with diff(old, new, key="id", format=input_format):
                pass

        assert captured.value.source == "NEW"
        if input_format == "jsonl":
            assert captured.value.line == 2

    def test_blank_line_is_rejected_at_its_physical_line(self, tmp_path, write_jsonl):
        # Arrange
        old = tmp_path / "old.jsonl"
        old.write_text('{"id":1}\n\n{"id":2}\n', encoding="utf-8")
        new = write_jsonl("new.jsonl", [])

        # Act
        with pytest.raises(InputError) as captured:
            with diff(old, new, key="id"):
                pass

        # Assert
        assert captured.value.line == 2


class TestSchemaDiff:
    def test_diff_config_preserves_positional_where_expression(self):
        # Arrange
        expression = object()

        # Act
        config = DiffConfig(
            ("id",),
            (),
            None,
            DuplicatePolicy.ERROR,
            expression,
        )

        # Assert
        assert config.where_expression is expression
        assert config.schema_diff is False
        assert config.schema_ignore == ()

    def test_reports_field_type_nullability_and_requiredness_changes(self, write_jsonl):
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

        # Act
        with diff(old, new, key="id", schema_diff=True) as result:
            summary = result.summary
            changes = list(result.schema_changes())

        # Assert
        assert summary.schema == SchemaSummary(
            fields_added=1,
            types_changed=1,
            nullability_changed=1,
            requiredness_changed=1,
        )
        assert summary.has_schema_changes is True
        assert summary.has_issues is True
        assert [(change.operation, change.path) for change in changes] == [
            (SchemaChangeOperation.TYPES_CHANGED, "/age"),
            (SchemaChangeOperation.FIELD_ADDED, "/country"),
            (SchemaChangeOperation.NULLABILITY_CHANGED, "/email"),
            (SchemaChangeOperation.REQUIREDNESS_CHANGED, "/email"),
        ]
        email = changes[-1]
        assert email.old.parent_objects == 2
        assert email.old.present == 2
        assert email.old.nulls == 1
        assert email.old.type_counts == {"string": 1}
        assert email.new.missing == 1

    def test_nested_objects_use_escaped_pointers_and_arrays_are_terminal(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "meta": {"a/b": 1}, "items": [{"value": 1}]}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 1, "meta": {"a/b": "1"}, "items": [{"other": True}]}],
        )

        # Act
        with diff(old, new, key="id", schema_diff=True) as result:
            changes = list(result.schema_changes())

        # Assert
        assert [(change.operation, change.path) for change in changes] == [
            (SchemaChangeOperation.TYPES_CHANGED, "/meta/a~1b"),
        ]
        assert all(not change.path.startswith("/items/") for change in changes)

    def test_nested_requiredness_is_relative_to_parent_objects(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "profile": {"city": "Madrid"}}, {"id": 2}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 1, "profile": {"city": "Madrid"}}, {"id": 2, "profile": {}}],
        )

        # Act
        with diff(old, new, key="id", schema_diff=True) as result:
            changes = list(result.schema_changes(SchemaChangeOperation.REQUIREDNESS_CHANGED))

        # Assert
        city = next(change for change in changes if change.path == "/profile/city")
        assert city.old.parent_objects == 1
        assert city.old.required is True
        assert city.new.parent_objects == 2
        assert city.new.required is False

    def test_schema_ignore_is_independent_from_content_ignore(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "legacy": "value"}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with diff(old, new, key="id", ignore=("/legacy",), schema_diff=True) as observed:
            observed_summary = observed.summary
        with diff(
            old,
            new,
            key="id",
            ignore=("/legacy",),
            schema_diff=True,
            schema_ignore=("/legacy",),
        ) as ignored:
            ignored_summary = ignored.summary

        # Assert
        assert observed_summary.different is False
        assert observed_summary.has_schema_changes is True
        assert ignored_summary.has_issues is False

    def test_schema_profile_includes_discarded_duplicate_occurrences(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, {"id": 1, "extra": True}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with diff(old, new, key="id", duplicates="first", schema_diff=True) as result:
            changes = list(result.schema_changes())
            summary = result.summary

        # Assert
        assert summary.different is False
        assert summary.old_duplicates == 1
        assert [(change.operation, change.path) for change in changes] == [
            (SchemaChangeOperation.FIELD_REMOVED, "/extra"),
        ]

    def test_schema_counts_are_aggregated_across_batches(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": index, "value": index} for index in range(1025)],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": index, "value": str(index)} for index in range(1025)],
        )

        # Act
        with diff(old, new, key="id", schema_diff=True) as result:
            change = next(
                result.schema_changes(SchemaChangeOperation.TYPES_CHANGED),
            )

        # Assert
        assert change.path == "/value"
        assert change.old.type_counts == {"integer": 1025}
        assert change.new.type_counts == {"string": 1025}

    def test_schema_types_follow_json_value_semantics(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [
                {"id": 1, "value": True},
                {"id": 2, "value": 1.0},
                {"id": 3, "value": 1.5},
            ],
        )
        new = write_jsonl(
            "new.jsonl",
            [
                {"id": 1, "value": "true"},
                {"id": 2, "value": "1.0"},
                {"id": 3, "value": "1.5"},
            ],
        )

        # Act
        with diff(old, new, key="id", schema_diff=True) as result:
            change = next(
                result.schema_changes(SchemaChangeOperation.TYPES_CHANGED),
            )

        # Assert
        assert change.old.type_counts == {
            "boolean": 1,
            "integer": 1,
            "number": 1,
        }
        assert change.new.type_counts == {"string": 3}

    def test_same_field_name_under_different_parents_is_profiled_separately(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "a": {"x": 1}, "b": {"x": 1}, "a/x": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "a": {"x": "1"}, "b": {"x": 1}, "a/x": 1}])

        # Act
        with diff(old, new, key="id", schema_diff=True) as result:
            changes = [(change.operation, change.path) for change in result.schema_changes()]

        # Assert
        assert changes == [(SchemaChangeOperation.TYPES_CHANGED, "/a/x")]

    def test_schema_types_for_json_array_input(self, tmp_path):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1,"meta":{"value":2}},{"id":2,"meta":{"value":2.5}}]', encoding="utf-8")
        new.write_text('[{"id":1,"meta":{"value":"2"}},{"id":2,"meta":{"value":"2.5"}}]', encoding="utf-8")

        # Act
        with diff(old, new, key="id", schema_diff=True, format="json") as result:
            change = next(result.schema_changes(SchemaChangeOperation.TYPES_CHANGED))

        # Assert
        assert (change.path, change.old.type_counts) == ("/meta/value", {"integer": 1, "number": 1})

    def test_schema_profile_only_includes_records_selected_by_where(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [
                {"id": 1, "active": True, "legacy": "selected"},
                {"id": 2, "active": False, "ignored_by_where": "old"},
            ],
        )
        new = write_jsonl(
            "new.jsonl",
            [
                {"id": 1, "active": True},
                {"id": 2, "active": False, "new_but_ignored": "new"},
            ],
        )

        # Act
        with diff(
            old,
            new,
            key="id",
            where="active == `true`",
            schema_diff=True,
        ) as result:
            changes = list(result.schema_changes())

        # Assert
        assert [(change.operation, change.path) for change in changes] == [
            (SchemaChangeOperation.FIELD_REMOVED, "/legacy"),
        ]

    def test_schema_ignore_requires_schema_diff(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [])
        new = write_jsonl("new.jsonl", [])

        # Act / Assert
        with pytest.raises(ConfigurationError, match="schema_ignore requires schema_diff"):
            diff(old, new, key="id", schema_ignore=("/metadata",))

    def test_schema_iteration_requires_enabled_open_result(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act / Assert
        with diff(old, new, key="id") as result:
            with pytest.raises(RuntimeError, match="schema diff was not enabled"):
                next(result.schema_changes())


class TestChanges:
    def test_changed_records_include_original_physical_lines(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 9}, {"id": 2, "value": "old"}, {"id": 1}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 3}, {"id": 9}, {"id": 2, "value": "new"}],
        )

        # Act
        with diff(old, new, key="id") as result:
            changes = {
                change.operation: (change.old_line, change.new_line)
                for change in result.changes()
            }

        # Assert
        assert changes == {
            ChangeOperation.ADDED: (None, 1),
            ChangeOperation.DELETED: (3, None),
            ChangeOperation.MODIFIED: (2, 3),
        }

    def test_changes_can_be_filtered_by_operation(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, {"id": 2}])
        new = write_jsonl("new.jsonl", [{"id": 2, "changed": True}, {"id": 3}])

        # Act
        with diff(old, new, key="id") as result:
            added = list(result.changes(ChangeOperation.ADDED))

        # Assert
        assert [(change.operation, change.key) for change in added] == [
            (ChangeOperation.ADDED, (3,)),
        ]

    @pytest.mark.parametrize(
        "operation,expected_key",
        [
            (ChangeOperation.DELETED, (1,)),
            (ChangeOperation.MODIFIED, (2,)),
        ],
    )
    def test_changes_filtered_by_operation_return_only_that_operation(
        self, write_jsonl, operation, expected_key,
    ):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, {"id": 2}])
        new = write_jsonl("new.jsonl", [{"id": 2, "changed": True}, {"id": 3}])

        # Act
        with diff(old, new, key="id") as result:
            changes = list(result.changes(operation))

        # Assert
        assert [(change.operation, change.key) for change in changes] == [(operation, expected_key)]

    def test_changes_interleave_operations_in_identity_order(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 4}, {"id": 2, "value": "old"}, {"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 3}, {"id": 2, "value": "new"}, {"id": 5}, {"id": 1}])

        # Act
        with diff(old, new, key="id") as result:
            changes = [(change.key, change.operation) for change in result.changes()]

        # Assert
        assert changes == [
            ((2,), ChangeOperation.MODIFIED),
            ((3,), ChangeOperation.ADDED),
            ((4,), ChangeOperation.DELETED),
            ((5,), ChangeOperation.ADDED),
        ]

    def test_changes_have_stable_canonical_order(self, write_jsonl):
        # Arrange
        records = [
            '{"id":"a"}',
            '{"id":100}',
            '{"id":true}',
            '{"id":2}',
            '{"id":false}',
            '{"id":10}',
        ]
        first = write_jsonl("first.jsonl", records)
        second = write_jsonl("second.jsonl", reversed(records))
        new = write_jsonl("new.jsonl", [])

        # Act
        with diff(first, new, key="id") as result:
            first_keys = [change.key for change in result.changes()]
        with diff(second, new, key="id") as result:
            second_keys = [change.key for change in result.changes()]

        # Assert
        assert first_keys == second_keys

    def test_changes_returns_lazy_iterator(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [])
        new = write_jsonl("new.jsonl", [{"id": 1}])

        # Act
        with diff(old, new, key="id") as result:
            changes = result.changes()

            # Assert
            assert isinstance(changes, Iterator)

    def test_closed_result_rejects_change_iteration(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [])
        new = write_jsonl("new.jsonl", [{"id": 1}])
        result = diff(old, new, key="id")
        result.close()

        # Act / Assert
        with pytest.raises(RuntimeError, match="diff result is closed"):
            next(result.changes())

    def test_context_manager_cleans_disk_backed_workspace(self, tmp_path, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [])
        new = write_jsonl("new.jsonl", [{"id": 1}])
        result = diff(old, new, key="id")

        # Act
        with result:
            workspace = result._workspace.name
            exists_while_open = Path(workspace).is_dir()

        # Assert
        assert exists_while_open
        assert not Path(workspace).exists()

    def test_result_before_enter_rejects_summary_access(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [])
        new = write_jsonl("new.jsonl", [])
        result = diff(old, new, key="id")

        # Act / Assert
        with pytest.raises(RuntimeError, match="must be used as a context manager"):
            bool(result.equal)

    def test_result_cannot_be_entered_twice(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [])
        new = write_jsonl("new.jsonl", [])
        result = diff(old, new, key="id")
        with result:
            pass

        # Act / Assert
        with pytest.raises(RuntimeError, match="cannot be entered more than once"):
            with result:
                pass


class TestFieldDiff:
    @pytest.mark.parametrize(
        "old_line,new_line,expected",
        [
            ('{"id":1,"v":1}', '{"id":1,"v":1.0}', [("replace", "/v", 1, Decimal("1.0"))]),
            ('{"id":1,"v":1.0}', '{"id":1,"v":1.00}', [("replace", "/v", Decimal("1.0"), Decimal("1.00"))]),
            ('{"id":1,"v":1}', '{"id":1,"v":true}', [("replace", "/v", 1, True)]),
            ('{"id":1,"v":{"a":1,"b":2}}', '{"id":1,"v":{"b":3,"a":1}}', [("replace", "/v/b", 2, 3)]),
            ('{"id":1,"v":{"a":[1.0]}}', '{"id":1,"v":{"a":[1.00]}}',
             [("replace", "/v/a", [Decimal("1.0")], [Decimal("1.00")])]),
            ('{"id":1,"v":[1,2]}', '{"id":1,"v":[2,1]}', [("replace", "/v", [1, 2], [2, 1])]),
            ('{"id":1,"gone":null}', '{"id":1,"new":null}',
             [("remove", "/gone", None, None), ("add", "/new", None, None)]),
            ('{"id":1,"a/b":1,"c~d":1}', '{"id":1,"a/b":2,"c~d":2}',
             [("replace", "/a~1b", 1, 2), ("replace", "/c~0d", 1, 2)]),
            ('{"id":1,"v":{"a":1}}', '{"id":1,"v":"x"}', [("replace", "/v", {"a": 1}, "x")]),
            ('{"id":1,"n":{"a":1.0},"v":1}', '{"id":1,"n":{"a":1.0},"v":2}', [("replace", "/v", 1, 2)]),
        ],
    )
    def test_patch_lists_representation_sensitive_field_operations(self, write_jsonl, old_line, new_line, expected):
        # Arrange
        old = write_jsonl("old.jsonl", [old_line])
        new = write_jsonl("new.jsonl", [new_line])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            (change,) = result.changes()

        # Assert
        assert [(item.op, item.path, item.old, item.value) for item in change.patch] == expected

    @pytest.mark.skipif(
        sys.version_info < (3, 12),
        reason="before 3.12, msgspec decoding shares the Python recursion limit, so indexing rejects this depth",
    )
    def test_patch_supports_nesting_deeper_than_the_recursion_limit(self, write_jsonl):
        # Arrange
        depth = 1200
        old = write_jsonl("old.jsonl", ['{"id":1,"v":' + '{"a":' * depth + "1" + "}" * depth + "}"])
        new = write_jsonl("new.jsonl", ['{"id":1,"v":' + '{"a":' * depth + "2" + "}" * depth + "}"])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            (change,) = result.changes()

        # Assert
        assert [(item.op, item.path, item.old, item.value) for item in change.patch] == [
            ("replace", "/v" + "/a" * depth, 1, 2),
        ]

    def test_patch_lists_nested_operations_before_later_siblings(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "a": 1, "b": {"x": 1, "y": {"z": 1}}, "c": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "a": 2, "b": {"x": 2, "y": {"z": 2}}, "c": 2}])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            (change,) = result.changes()

        # Assert
        assert [item.path for item in change.patch] == ["/a", "/b/x", "/b/y/z", "/c"]

    def test_patch_excludes_ignored_fields(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "meta": {"at": 1, "by": "a"}, "v": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "meta": {"at": 2, "by": "b"}, "v": 2}])

        # Act
        with diff(old, new, key="id", ignore=["/meta/at"], field_diff=True) as result:
            (change,) = result.changes()

        # Assert
        assert [item.path for item in change.patch] == ["/meta/by", "/v"]

    @pytest.mark.parametrize("operation", [None, ChangeOperation.MODIFIED])
    def test_patches_follow_identity_order_regardless_of_physical_order(self, write_jsonl, operation):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 3, "v": "o3"}, {"id": 1, "v": "o1"}, {"id": 4}, {"id": 2, "v": "o2"}])
        new = write_jsonl("new.jsonl", [{"id": 2, "v": "n2"}, {"id": 5}, {"id": 1, "v": "n1"}, {"id": 3, "v": "n3"}])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            changes = [
                (change.key[0], None if change.patch is None else change.patch[0].value)
                for change in result.changes(operation)
            ]

        # Assert
        expected = [(1, "n1"), (2, "n2"), (3, "n3"), (4, None), (5, None)]
        assert changes == (expected if operation is None else expected[:3])

    def test_patch_is_absent_without_field_diff(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": 2}])

        # Act
        with diff(old, new, key="id") as result:
            (change,) = result.changes()

        # Assert
        assert change.patch is None

    def test_patch_uses_the_retained_duplicate(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": "a"}, {"id": 1, "v": "b"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": "c"}])

        # Act
        with diff(old, new, key="id", duplicates="last", field_diff=True) as result:
            (change,) = result.changes()

        # Assert
        assert [(item.old, item.value) for item in change.patch] == [("b", "c")]

    def test_patch_supports_json_array_format(self, tmp_path):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1,"v":1.0},{"id":2}]', encoding="utf-8")
        new.write_text('[{"id":2},{"id":1,"v":1.00}]', encoding="utf-8")

        # Act
        with diff(old, new, key="id", format="json", field_diff=True) as result:
            (change,) = result.changes()

        # Assert
        assert [(item.op, item.path, item.old, item.value) for item in change.patch] == [
            ("replace", "/v", Decimal("1.0"), Decimal("1.00")),
        ]

    def test_json_array_patches_use_bodies_staged_while_indexing(self, tmp_path, monkeypatch):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1,"v":1,"s":"a\\nb"},{"id":2,"v":1},{"id":3,"v":1}]', encoding="utf-8")
        new.write_text('[{"id":3,"v":2},{"id":2,"v":1},{"id":1,"v":2,"s":"a\\nb"}]', encoding="utf-8")
        original = DiffResult._store_field_bodies
        staged = []

        def rewrite_then_store(result):
            staged.extend(result._body_paths)
            old.write_text("[]", encoding="utf-8")
            new.unlink()
            original(result)

        monkeypatch.setattr(DiffResult, "_store_field_bodies", rewrite_then_store)

        # Act
        with diff(old, new, key="id", format="json", where="id != `2`", field_diff=True) as result:
            patches = [
                (change.key[0], [(item.old, item.value) for item in change.patch]) for change in result.changes()
            ]
            leftover = [path for path in staged if Path(path).exists()]

        # Assert
        assert patches == [(1, [(1, 2)]), (3, [(1, 2)])]
        assert leftover == []

    def test_staged_bodies_flush_once_the_byte_limit_is_reached(self, monkeypatch):
        # Arrange
        monkeypatch.setattr(_storage, "_FIELD_BODY_BATCH_BYTES", 10)
        monkeypatch.setattr(_result, "_FIELD_BODY_BATCH_BYTES", 10)
        stream = io.BytesIO()
        stager = _storage._BodyStager(stream)

        # Act
        stager.add(b'{"a":1}')
        before_limit = stream.getvalue()
        stager.add(b'{"b":2}')

        # Assert
        assert (before_limit, stream.getvalue()) == (b"", b'{"a":1}\n{"b":2}\n')

    def test_staged_bodies_flush_without_pending_bodies_writes_nothing(self):
        # Arrange
        stream = io.BytesIO()
        stager = _storage._BodyStager(stream)

        # Act
        stager.flush()

        # Assert
        assert stream.getvalue() == b""

    def test_staged_bodies_write_failure_ko(self):
        # Arrange
        class FullDisk(io.BytesIO):
            def write(self, data):
                raise OSError("disk full")

        stager = _storage._BodyStager(FullDisk())
        stager.add(b'{"a":1}')

        # Act / Assert
        with pytest.raises(ResourceError, match="could not write the temporary input"):
            stager.flush()

    @pytest.mark.parametrize(
        ("staged", "message"),
        [
            (b'{"id":1,"v":3}\n', "source changed during comparison in NEW at line 1"),
            (b"", "source changed during comparison in NEW$"),
        ],
        ids=["corrupted", "truncated"],
    )
    def test_corrupted_staged_body_is_rejected(self, tmp_path, monkeypatch, staged, message):
        # Arrange
        old = tmp_path / "old.json"
        new = tmp_path / "new.json"
        old.write_text('[{"id":1,"v":1}]', encoding="utf-8")
        new.write_text('[{"id":1,"v":2}]', encoding="utf-8")
        original = DiffResult._store_field_bodies

        def corrupt_then_store(result):
            with open(result._body_paths[1], "wb") as stream:
                stream.write(staged)
            original(result)

        monkeypatch.setattr(DiffResult, "_store_field_bodies", corrupt_then_store)

        # Act / Assert
        with pytest.raises(InputError, match=message):
            with diff(old, new, key="id", format="json", field_diff=True):
                pass

    @pytest.mark.parametrize(
        "rewritten",
        [
            '{"id":1,"v":"tampered"}\n',
            '{"id":1,\n',
            "",
        ],
    )
    def test_source_changed_between_passes_is_rejected(self, write_jsonl, monkeypatch, rewritten):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": "a"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": "b"}])
        original = DiffResult._store_field_bodies

        def rewrite_then_store(result):
            old.write_text(rewritten, encoding="utf-8")
            original(result)

        monkeypatch.setattr(DiffResult, "_store_field_bodies", rewrite_then_store)

        # Act / Assert
        with pytest.raises(InputError, match="source changed during comparison in OLD"):
            with diff(old, new, key="id", field_diff=True):
                pass

    def test_source_removed_between_passes_is_rejected(self, write_jsonl, monkeypatch):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": "a"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": "b"}])
        original = DiffResult._store_field_bodies

        def remove_then_store(result):
            new.unlink()
            original(result)

        monkeypatch.setattr(DiffResult, "_store_field_bodies", remove_then_store)

        # Act / Assert
        with pytest.raises(InputError, match="invalid input .* in NEW"):
            with diff(old, new, key="id", field_diff=True):
                pass

    def test_patches_span_multiple_insert_batches(self, write_jsonl):
        # Arrange
        count = 2 * 2048 + 1
        old = write_jsonl("old.jsonl", [{"id": number, "v": number} for number in range(count)])
        new = write_jsonl("new.jsonl", [{"id": number, "v": -number - 1} for number in reversed(range(count))])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            values = {change.key[0]: change.patch[0].value for change in result.changes()}

        # Assert
        assert values == {number: -number - 1 for number in range(count)}

    @pytest.mark.parametrize("input_format", ["jsonl", "json"])
    @pytest.mark.parametrize(
        "byte_limit,record_limit,expected_inserted",
        [
            (28, 2048, [0, 0, 2, 2, 4]),
            (13, 2048, [0, 1, 2, 3, 4]),
            (42, 2, [0, 0, 2, 2, 4]),
        ],
        ids=["byte-limit", "oversized-body", "record-limit"],
    )
    def test_field_body_batches_flush_before_reading_more_records(
        self, write_jsonl, monkeypatch, input_format, byte_limit, record_limit, expected_inserted,
    ):
        # Each canonical body is 14 bytes, so two bodies exactly fill the 28-byte limit.
        old_records = [{"id": number, "v": 0} for number in range(1, 6)]
        new_records = [{"id": number, "v": 1} for number in range(1, 6)]
        old = write_jsonl("old." + input_format, old_records if input_format == "jsonl" else [old_records])
        new = write_jsonl("new." + input_format, new_records if input_format == "jsonl" else [new_records])
        monkeypatch.setattr(_storage, "_FIELD_BODY_BATCH_BYTES", byte_limit)
        monkeypatch.setattr(_result, "_FIELD_BODY_BATCH_BYTES", byte_limit)
        monkeypatch.setattr(_storage, "_INSERT_BATCH", record_limit)
        monkeypatch.setattr(_result, "_INSERT_BATCH", record_limit)
        inserted = {0: [], 1: []}
        original_insert = DiffResult._insert_field_bodies

        def observe_insert(result, items, side, name, parse):
            def observe_items():
                for item in items:
                    count = result._connection.execute(
                        "SELECT COUNT(*) FROM field_bodies WHERE side = ?", (side,),
                    ).fetchone()[0]
                    inserted[side].append(count)
                    yield item

            original_insert(result, observe_items(), side, name, parse)

        monkeypatch.setattr(DiffResult, "_insert_field_bodies", observe_insert)

        with diff(old, new, key="id", format=input_format, field_diff=True) as result:
            patches = [
                (change.key[0], [(item.op, item.path, item.old, item.value) for item in change.patch])
                for change in result.changes()
            ]

        assert inserted == {0: expected_inserted, 1: expected_inserted}
        assert patches == [(number, [("replace", "/v", 0, 1)]) for number in range(1, 6)]

    def test_comparison_without_modified_records_skips_the_reread(self, write_jsonl, tmp_path):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}, {"id": 2}])
        new = write_jsonl("new.jsonl", [{"id": 1}, {"id": 3}])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            old.unlink()
            changes = [(change.operation, change.patch) for change in result.changes()]

        # Assert
        assert changes == [(ChangeOperation.DELETED, None), (ChangeOperation.ADDED, None)]

    def test_unreadable_line_during_reread_reports_its_line(self, write_jsonl, monkeypatch):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": "a"}, {"id": 2, "v": "a"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": "a"}, {"id": 2, "v": "b"}])
        original = DiffResult._store_field_bodies

        def corrupt_then_store(result):
            old.write_bytes(b'{"id":1,"v":"\xff"}\n{"id":2,"v":"a"}\n')
            original(result)

        monkeypatch.setattr(DiffResult, "_store_field_bodies", corrupt_then_store)

        # Act / Assert
        with pytest.raises(InputError, match=r"invalid input \(UnicodeDecodeError\) in OLD at line 1"):
            with diff(old, new, key="id", field_diff=True):
                pass

    def test_missing_field_body_is_detected_instead_of_mispairing(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": "a"}, {"id": 2, "v": "a"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": "b"}, {"id": 2, "v": "b"}])

        # Act / Assert
        with diff(old, new, key="id", field_diff=True) as result:
            result._connection.execute("DELETE FROM field_bodies WHERE side = 1 AND identity = ?", (b"[1]",))
            with pytest.raises(RuntimeError, match="out of step"):
                list(result.changes())

    @pytest.mark.parametrize("failing_step", ["create", "insert", "index"])
    def test_field_body_storage_failure_is_a_resource_error(self, write_jsonl, monkeypatch, failing_step):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": "a"}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": "b"}])
        original_summary = DiffResult._calculate_summary
        conflicting = {
            "create": "CREATE TABLE field_bodies (x)",
            "index": "CREATE INDEX field_bodies_identity ON records (line)",
        }

        def summary_with_conflicting_object(result):
            result._connection.execute(conflicting[failing_step])
            return original_summary(result)

        def failing_insert(*args):
            raise sqlite3.OperationalError("disk full")

        if failing_step == "insert":
            monkeypatch.setattr(DiffResult, "_insert_field_bodies", failing_insert)
        else:
            monkeypatch.setattr(DiffResult, "_calculate_summary", summary_with_conflicting_object)

        # Act / Assert
        with pytest.raises(ResourceError, match="could not write the temporary index"):
            with diff(old, new, key="id", field_diff=True):
                pass

    def test_field_summary_aggregates_operations_by_path(self, write_jsonl):
        # Arrange
        old = write_jsonl(
            "old.jsonl",
            [{"id": 1, "a": 1, "b": 1}, {"id": 2, "a": 1, "c": 1}, {"id": 3, "a": 1}, {"id": 4}],
        )
        new = write_jsonl(
            "new.jsonl",
            [{"id": 1, "a": 2, "z": 1}, {"id": 2, "a": 2, "b": 1}, {"id": 3, "a": 1}, {"id": 5}],
        )

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            summary = list(result.field_summary())

        # Assert
        assert summary == [
            FieldSummary("/a", added=0, removed=0, replaced=2),
            FieldSummary("/b", added=1, removed=1, replaced=0),
            FieldSummary("/c", added=0, removed=1, replaced=0),
            FieldSummary("/z", added=1, removed=0, replaced=0),
        ]

    def test_field_summary_is_repeatable(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": 2}])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            first = list(result.field_summary())
            second = list(result.field_summary())

        # Assert
        assert first == second == [FieldSummary("/v", added=0, removed=0, replaced=1)]

    def test_details_report_reuses_field_summary_totals(self, write_jsonl, tmp_path):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": 1}, {"id": 2, "v": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": 2}, {"id": 2, "w": 1}])
        details = tmp_path / "details.jsonl"

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            api = list(result.field_summary())
            _cli._write_details(result, details)

        # Assert
        reported = [
            FieldSummary(item["path"], item["added"], item["removed"], item["replaced"])
            for item in map(json.loads, details.read_text(encoding="utf-8").splitlines())
            if item["type"] == "field_summary"
        ]
        assert reported == api == [
            FieldSummary("/v", added=0, removed=1, replaced=1),
            FieldSummary("/w", added=1, removed=0, replaced=0),
        ]

    @pytest.mark.parametrize("consumed", [1, 2])
    def test_field_summary_during_a_suspended_count_pass_is_not_double_counted(
        self, write_jsonl, monkeypatch, consumed,
    ):
        # Arrange
        monkeypatch.setattr(_storage, "_INSERT_BATCH", 1)
        monkeypatch.setattr(_result, "_INSERT_BATCH", 1)
        old = write_jsonl("old.jsonl", [{"id": 1, "v": 1}, {"id": 2, "a": 1, "b": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": 2}, {"id": 2, "a": 2, "b": 2}])
        expected = [
            FieldSummary("/a", added=0, removed=0, replaced=1),
            FieldSummary("/b", added=0, removed=0, replaced=1),
            FieldSummary("/v", added=0, removed=0, replaced=1),
        ]

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            suspended = result._changes_with_field_counts()
            for _ in range(consumed):
                next(suspended)
            during = list(result.field_summary())
            list(suspended)
            after = list(result.field_summary())

        # Assert
        assert during == after == expected

    def test_field_summary_during_a_suspended_details_pass_is_not_double_counted(self, write_jsonl, monkeypatch):
        # Arrange
        monkeypatch.setattr(_storage, "_INSERT_BATCH", 1)
        monkeypatch.setattr(_result, "_INSERT_BATCH", 1)
        old = write_jsonl("old.jsonl", [{"id": 1, "v": 1}, {"id": 2, "a": 1, "b": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": 2}, {"id": 2, "a": 2, "b": 2}])
        expected = [
            FieldSummary("/a", added=0, removed=0, replaced=1),
            FieldSummary("/b", added=0, removed=0, replaced=1),
            FieldSummary("/v", added=0, removed=0, replaced=1),
        ]

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            uninterrupted = list(result._change_lines())
        with diff(old, new, key="id", field_diff=True) as result:
            suspended = result._change_lines()
            lines = [next(suspended)]
            during = list(result.field_summary())
            lines.extend(suspended)
            after = list(result.field_summary())

        # Assert
        assert lines == uninterrupted
        assert during == after == expected

    def test_counting_pass_after_field_counts_are_ready_does_not_recount(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": 2}])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            before = list(result.field_summary())
            changes = list(result._changes_with_field_counts())
            after = list(result.field_summary())

        # Assert
        assert len(changes) == 1
        assert before == after == [FieldSummary("/v", added=0, removed=0, replaced=1)]

    def test_counting_pass_over_every_change_counts_only_patches(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": 1}, {"id": 2, "v": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": 2}, {"id": 3, "w": 1}])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            operations = {change.operation for change in result._changes_with_field_counts()}
            summary = list(result.field_summary())

        # Assert
        assert operations == set(ChangeOperation)
        assert summary == [FieldSummary("/v", added=0, removed=0, replaced=1)]

    def test_details_lines_require_an_open_result(self, write_jsonl):
        # Arrange
        source = write_jsonl("data.jsonl", [{"id": 1}])
        with diff(source, source, key="id", field_diff=True) as result:
            pass

        # Act / Assert
        with pytest.raises(RuntimeError, match="the diff result is closed"):
            list(result._change_lines())

    def test_field_summary_is_empty_without_modified_records(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1}])
        new = write_jsonl("new.jsonl", [{"id": 2}])

        # Act
        with diff(old, new, key="id", field_diff=True) as result:
            summary = list(result.field_summary())

        # Assert
        assert summary == []

    def test_field_summary_requires_field_diff(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": 2}])

        # Act / Assert
        with diff(old, new, key="id") as result:
            with pytest.raises(RuntimeError, match="field diff was not enabled"):
                list(result.field_summary())

    def test_field_summary_requires_an_open_result(self, write_jsonl):
        # Arrange
        old = write_jsonl("old.jsonl", [{"id": 1, "v": 1}])
        new = write_jsonl("new.jsonl", [{"id": 1, "v": 2}])
        with diff(old, new, key="id", field_diff=True) as result:
            pass

        # Act / Assert
        with pytest.raises(RuntimeError, match="the diff result is closed"):
            list(result.field_summary())
