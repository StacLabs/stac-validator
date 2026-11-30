import json
import os
import re
import stat
import subprocess
import sys
import textwrap

import fastjsonschema
import pytest
import requests
from click.testing import CliRunner

from stac_validator import fast_validator
from stac_validator.stac_validator import cli

VERSION = "9.0.0"
BASE_URI = f"https://schemas.stacspec.org/v{VERSION}/item-spec/json-schema/item.json"
GEOMETRY_URI = "https://geometry.example/geometry.json"
POINT_URI = "https://geometry.example/point.json"
EXTENSION_URI = "https://extension.example/v1.0.0/schema.json#"
EXTENSION_DEFS_URI = "https://extension.example/v1.0.0/defs.json"

SCHEMAS = {
    BASE_URI: {
        "type": "object",
        "required": ["id"],
        "properties": {"geometry": {"$ref": GEOMETRY_URI}},
    },
    GEOMETRY_URI: {"oneOf": [{"type": "null"}, {"$ref": POINT_URI}]},
    POINT_URI: {"type": "object", "required": ["type"]},
    EXTENSION_URI.rstrip("#"): {
        "type": "object",
        "required": ["properties"],
        "properties": {
            "properties": {
                "type": "object",
                "required": ["ext:value"],
                "properties": {
                    "ext:value": {"$ref": f"{EXTENSION_DEFS_URI}#/definitions/value"}
                },
            }
        },
    },
    EXTENSION_DEFS_URI: {"definitions": {"value": {"type": "integer"}}},
}


def _item(**properties):
    return {
        "type": "Feature",
        "stac_version": VERSION,
        "stac_extensions": [EXTENSION_URI],
        "id": "x",
        "geometry": {"type": "Point"},
        "properties": properties,
    }


def _response(url, status, body=b"{}"):
    response = requests.Response()
    response.status_code = status
    response.reason = "test"
    response.url = url
    response._content = body
    return response


@pytest.fixture
def schema_host(tmp_path, monkeypatch):
    """Serve SCHEMAS through SCHEMA_HTTP_SESSION.get into an empty cache directory."""

    class Host:
        def __init__(self):
            self.schemas = dict(SCHEMAS)
            self.down = set()
            self.requested = []

        def get(self, url, timeout=None):
            self.requested.append(url)
            document = url.split("#")[0]  # HTTP clients don't send the fragment
            if document in self.down:
                raise requests.ConnectionError(f"connection refused: {document}")
            if document not in self.schemas:
                return _response(url, 404)
            return _response(url, 200, json.dumps(self.schemas[document]).encode())

    host = Host()
    cache_dir = tmp_path / "cache"
    monkeypatch.delenv("STAC_VALIDATOR_CACHE_DIR", raising=False)
    monkeypatch.setattr(fast_validator, "LOCAL_SCHEMA_DIR", str(cache_dir))
    monkeypatch.setattr(fast_validator.SCHEMA_HTTP_SESSION, "get", host.get)
    monkeypatch.setattr(fast_validator, "SCHEMA_CACHE", {})
    monkeypatch.setattr(fast_validator, "VALIDATOR_CACHE", {})
    monkeypatch.setattr(fast_validator, "VALIDATOR_BUILDS", {})
    host.cache_dir = cache_dir
    return host


OFFLINE_CHECK = textwrap.dedent(
    """
    import json, sys
    from stac_validator import fast_validator as fv

    attempts = []

    def refuse(url, *args, **kwargs):
        attempts.append(url)
        raise fv.requests.ConnectionError("offline")

    fv.SCHEMA_HTTP_SESSION.get = refuse
    valid, invalid = json.loads(sys.argv[1])
    validator, _ = fv.get_validator(
        "Item", valid["stac_version"], valid["stac_extensions"], quiet=True
    )
    validator(valid)
    try:
        validator(invalid)
        rejected = None
    except fv.FastSTACMultiValidationError as e:
        rejected = str(e)
    print(json.dumps({"attempts": attempts, "rejected": rejected}))
    """
)


class TestPrefetchSchemas:
    def test_persists_every_requested_uri_for_an_offline_process(
        self, schema_host, tmp_path
    ):
        cached = fast_validator.prefetch_schemas([_item(**{"ext:value": 1})])

        assert set(cached) == {
            BASE_URI,
            GEOMETRY_URI,
            POINT_URI,
            EXTENSION_URI,
            EXTENSION_DEFS_URI,
        }
        for uri in cached:
            assert os.path.exists(fast_validator.get_local_path_for_uri(uri))

        records = [_item(**{"ext:value": 1}), _item(**{"ext:value": "not a number"})]
        env = {**os.environ, "STAC_VALIDATOR_CACHE_DIR": str(schema_host.cache_dir)}
        result = subprocess.run(
            [sys.executable, "-c", OFFLINE_CHECK, json.dumps(records)],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        outcome = json.loads(result.stdout.strip().splitlines()[-1])
        assert outcome["attempts"] == []
        assert EXTENSION_URI in outcome["rejected"]
        assert "ext:value" in outcome["rejected"]

    def test_infers_type_and_version_like_the_validator(self, schema_host, monkeypatch):
        built = []
        monkeypatch.setattr(
            fast_validator,
            "_build_validator",
            lambda stac_type, version, extensions, quiet: built.append(
                (stac_type, version)
            ),
        )

        fast_validator.prefetch_schemas(
            [
                {"stac_version": "0.8.0", "id": "c", "extent": {}},
                {"stac_version": "0.8.0", "id": "cat"},
                {"type": "Feature", "id": "i"},
            ]
        )

        assert built == [
            ("Catalog", "0.8.0"),
            ("Collection", "0.8.0"),
            ("Item", "1.0.0"),
        ]

    @pytest.mark.parametrize(
        "stac_object, message",
        [
            ([1, 2], "expected a JSON object"),
            ({"type": "FeatureCollection"}, "'features' must be a list of objects"),
            ({"type": "Feature", "stac_extensions": None}, "'stac_extensions' a list"),
            (
                {"type": "Feature", "stac_version": {}},
                "'stac_version' must be a string",
            ),
            ({"type": ["Feature"]}, "'type' must be a string"),
        ],
    )
    def test_malformed_input_raises_value_error(
        self, schema_host, stac_object, message
    ):
        with pytest.raises(ValueError, match=message):
            fast_validator.prefetch_schemas([stac_object])

    def test_accepts_files_and_feature_collections(self, schema_host, tmp_path):
        path = tmp_path / "items.json"
        path.write_text(
            json.dumps({"type": "FeatureCollection", "features": [_item()]})
        )

        assert EXTENSION_URI in fast_validator.prefetch_schemas([str(path)])
        assert EXTENSION_URI in fast_validator.prefetch_schemas([path])

    @pytest.mark.parametrize("content", [b"{not json", b"\xff\xfe"])
    def test_unreadable_file_raises_value_error_naming_it(
        self, schema_host, tmp_path, content
    ):
        path = tmp_path / "bad.json"
        path.write_bytes(content)

        with pytest.raises(ValueError, match=re.escape(str(path))):
            fast_validator.prefetch_schemas([path])

    def test_uri_missing_from_the_schema_cache_fails_and_is_named(self, schema_host):
        host_get = schema_host.get

        def get(url, timeout=None):
            if url.split("#")[0] == EXTENSION_URI.rstrip("#"):
                raise ValueError("not a requests error")
            return host_get(url, timeout)

        fast_validator.SCHEMA_HTTP_SESSION.get = get

        with pytest.raises(RuntimeError, match="Schema prefetch failed") as excinfo:
            fast_validator.prefetch_schemas([_item()])

        assert f"{EXTENSION_URI}: requested but not in the schema cache" in str(
            excinfo.value
        )

    def test_unavailable_extension_fails_then_a_retry_fills_the_cache(
        self, schema_host
    ):
        schema_host.down.add(EXTENSION_URI.rstrip("#"))

        with pytest.raises(RuntimeError, match="Schema prefetch failed") as excinfo:
            fast_validator.prefetch_schemas([_item()])

        assert EXTENSION_URI in str(excinfo.value)
        assert not os.path.exists(fast_validator.get_local_path_for_uri(EXTENSION_URI))

        schema_host.down.clear()
        cached = fast_validator.prefetch_schemas([_item()])
        assert os.path.exists(fast_validator.get_local_path_for_uri(EXTENSION_URI))
        assert EXTENSION_DEFS_URI in cached

    def test_cached_reduced_validator_does_not_satisfy_prefetch(self, schema_host):
        key = ("Item", VERSION, (EXTENSION_URI,))
        fast_validator.VALIDATOR_CACHE[key] = lambda data: None

        cached = fast_validator.prefetch_schemas([_item()])

        assert EXTENSION_URI in cached
        assert EXTENSION_URI in schema_host.requested

    def test_base_that_needs_the_jsonschema_fallback_cannot_be_prepared(
        self, schema_host, monkeypatch
    ):
        def fail_compile(*args, **kwargs):
            raise fastjsonschema.JsonSchemaDefinitionException("forced")

        monkeypatch.setattr(fast_validator, "compile_unrolled_schema", fail_compile)
        monkeypatch.setattr(fast_validator.fastjsonschema, "compile", fail_compile)
        item = _item()
        item["stac_extensions"] = []

        with pytest.raises(RuntimeError, match="cannot be prepared offline"):
            fast_validator.prefetch_schemas([item])

    def test_uris_sharing_a_cache_file_fail_and_are_named(self, schema_host):
        first, second = "https://a.example/x/y.json", "https://a.example/x_y.json"
        schema_host.schemas[first] = {"type": "object"}
        schema_host.schemas[second] = {"type": "object", "required": ["id"]}
        schema_host.schemas[BASE_URI] = {"allOf": [{"$ref": first}, {"$ref": second}]}
        item = _item()
        item["stac_extensions"] = []

        with pytest.raises(RuntimeError, match="share the cache file") as excinfo:
            fast_validator.prefetch_schemas([item])

        assert first in str(excinfo.value)
        assert second in str(excinfo.value)

    def test_write_error_fails(self, schema_host):
        blocked = fast_validator.get_local_path_for_uri(POINT_URI)
        os.makedirs(blocked)  # a directory where the schema file should go

        with pytest.raises(RuntimeError, match="Could not cache") as excinfo:
            fast_validator.prefetch_schemas([_item()])

        assert POINT_URI in str(excinfo.value)
        assert not [
            name
            for name in os.listdir(fast_validator.LOCAL_SCHEMA_DIR)
            if name.endswith(".tmp")
        ]

    @pytest.mark.parametrize("umask, readable", [(0o022, True), (0o077, False)])
    def test_cached_file_mode_follows_umask(
        self, schema_host, monkeypatch, umask, readable
    ):
        previous = os.umask(umask)
        try:
            # Prefetch must not touch the process-wide umask
            with monkeypatch.context() as m:
                m.setattr(os, "umask", lambda *_: pytest.fail("umask changed"))
                fast_validator.prefetch_schemas([_item()])
        finally:
            os.umask(previous)

        mode = os.stat(fast_validator.get_local_path_for_uri(BASE_URI)).st_mode
        assert bool(mode & stat.S_IROTH) is readable

    def test_matching_private_entry_keeps_its_mode(self, schema_host):
        path = fast_validator.get_local_path_for_uri(BASE_URI)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(SCHEMAS[BASE_URI], f)
        os.chmod(path, 0o600)

        fast_validator.prefetch_schemas([_item()])

        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600

    def test_replaced_private_entry_keeps_its_mode(self, schema_host):
        fast_validator.SCHEMA_CACHE[BASE_URI] = SCHEMAS[BASE_URI]
        path = fast_validator.get_local_path_for_uri(BASE_URI)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump({"stale": True}, f)
        os.chmod(path, 0o600)

        fast_validator.prefetch_schemas([_item()])

        with open(path) as f:
            assert json.load(f) == SCHEMAS[BASE_URI]
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600

    def test_schema_warm_in_ram_but_missing_on_disk_is_written(self, schema_host):
        fast_validator.SCHEMA_CACHE[BASE_URI] = SCHEMAS[BASE_URI]

        fast_validator.prefetch_schemas([_item()])

        assert BASE_URI not in schema_host.requested
        with open(fast_validator.get_local_path_for_uri(BASE_URI)) as f:
            assert json.load(f) == SCHEMAS[BASE_URI]


class TestPrefetchCommand:
    def test_exit_status_reports_success_and_failure(self, schema_host, tmp_path):
        path = tmp_path / "item.json"
        path.write_text(json.dumps(_item()))
        runner = CliRunner()

        ok = runner.invoke(cli, ["prefetch", str(path)])
        assert ok.exit_code == 0, ok.output
        assert "Cached 5 schema(s)" in ok.output

        schema_host.down.add(EXTENSION_DEFS_URI)
        fast_validator.SCHEMA_CACHE.clear()
        os.remove(fast_validator.get_local_path_for_uri(EXTENSION_DEFS_URI))
        failed = runner.invoke(cli, ["prefetch", str(path)])
        assert failed.exit_code == 1
        assert EXTENSION_DEFS_URI in failed.output

    def test_unusable_cache_dir_exits_non_zero_and_names_it(self, tmp_path):
        blocker = tmp_path / "file"
        blocker.write_text("")
        cache_dir = blocker / "cache"
        # Without the guard, prefetching nothing would succeed with no network
        item = tmp_path / "empty.json"
        item.write_text(json.dumps({"type": "FeatureCollection", "features": []}))
        env = {
            **os.environ,
            "HOME": str(tmp_path / "home"),
            "STAC_VALIDATOR_CACHE_DIR": str(cache_dir),
        }

        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "stac_validator.stac_validator",
                "prefetch",
                str(item),
            ],
            capture_output=True,
            text=True,
            env=env,
        )

        assert result.returncode != 0
        assert f"STAC_VALIDATOR_CACHE_DIR ({cache_dir}) is not usable" in result.stderr
