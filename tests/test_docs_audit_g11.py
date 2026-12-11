import zipfile

import pytest

from jsonl_diff import InputError, diff


def _write_zip(path, member_name, content):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member_name, content)


class TestZipSources:
    """
    G11 (#64): a `.zip` file passed as a source is rejected.

    The archives used here contain valid JSONL/JSON members on purpose:
    the rejection is about the container, not about corrupt content.
    The assertions only pin the public contract (`InputError` with
    "invalid input").
    """

    def test_zip_archive_is_rejected_for_jsonl(self, tmp_path):
        # Arrange: a well-formed ZIP whose only member is valid JSONL.
        old = tmp_path / "old.zip"
        new = tmp_path / "new.jsonl"
        _write_zip(old, "old.jsonl", b'{"id":1,"value":"same"}\n')
        new.write_text('{"id":1,"value":"same"}\n', encoding="utf-8")

        # Act / Assert
        with pytest.raises(InputError, match="invalid input"):
            with diff(old, new, key="id"):
                pass

    def test_zip_archive_is_rejected_for_json_format(self, tmp_path):
        # Arrange: a well-formed ZIP whose only member is a valid JSON array.
        old = tmp_path / "old.zip"
        new = tmp_path / "new.json"
        _write_zip(old, "old.json", b'[{"id":1,"value":"same"}]')
        new.write_text('[{"id":1,"value":"same"}]', encoding="utf-8")

        # Act / Assert
        with pytest.raises(InputError, match="invalid input"):
            with diff(old, new, key="id", format="json"):
                pass
