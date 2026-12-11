import zipfile

import pytest

from jsonl_diff import InputError, diff


def _write_zip(path, member_name, content):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member_name, content)


class TestZipSources:
    """G11 (#64): ZIP archives are not opened as sources.

    `jsonl-diff` reads JSONL through `jsonl.load()` and `--format json`
    through `jsonl.open_stream()`. Neither opens ZIP/TAR archives:
    py-jsonl 1.5.4 documents archive support only via
    `jsonl.load_archive()` (or a custom `opener=`), and `open_stream()`
    states it "does not open ZIP/TAR archives". A `.zip` source is
    therefore treated as uncompressed input and its first line fails to
    decode, which `jsonl-diff` reports as `InputError` ("invalid input
    (...)") via the `_READ_ERRORS` mapping in `_read_source`.

    The archives used here contain valid JSONL/JSON members on purpose:
    the rejection is about the container, not about corrupt content.

    Behaviour to be confirmed by CI: the rejection itself follows from
    the py-jsonl documentation quoted above, but the exact inner
    exception type named in the message was derived from the docs and
    from reading `_read_source`, not from executing this test, so the
    assertions only pin the public contract (`InputError` with
    "invalid input"), not the inner type name.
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
