import json
import subprocess

import pytest

from stac_validator import stac_validator


def test_correct_sys_exit_error_python():
    with pytest.raises(subprocess.CalledProcessError):
        subprocess.run(
            [
                "stac-validator",
                "validate",
                "tests/test_data/bad_data/bad_item_v090.json",
            ],
            check=True,
        )


def test_correct_sys_exit_error_recursion():
    with pytest.raises(subprocess.CalledProcessError):
        subprocess.run(
            [
                "stac-validator",
                "validate",
                "tests/test_data/v100/catalog-with-bad-item.json",
                "--recursive",
                "--max-depth",
                "10",
            ],
            check=True,
        )


def test_false_sys_exit_error_python():
    subprocess.run(
        [
            "stac-validator",
            "validate",
            "tests/test_data/v090/items/good_item_v090.json",
        ],
        check=True,
    )


def test_cli_schema_cache_size_option():
    subprocess.run(
        [
            "stac-validator",
            "validate",
            "tests/test_data/v090/items/good_item_v090.json",
            "--schema-cache-size",
            "8",
        ],
        check=True,
    )


def test_fast_api_requires_url_scheme():
    result = subprocess.run(
        [
            "stac-validator",
            "fast",
            "--api",
            "stac.opensearch.dataspace.copernicus.eu/v1",
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "Invalid STAC API URL" in (result.stdout + result.stderr)


def _write_list(path, option, sample, bad_indexes):
    """Write a list of 3 STAC objects, those at bad_indexes without an id."""
    with open(f"tests/test_data/v100/{sample}") as f:
        sample_object = json.load(f)
    members = [dict(sample_object, id=f"member-{i}") for i in range(3)]
    for i in bad_indexes:
        del members[i]["id"]
    key = "features" if option == "--item-collection" else "collections"
    path.write_text(json.dumps({"type": "FeatureCollection", key: members}))


@pytest.mark.parametrize("bad_indexes, exit_code", [([], 0), ([0], 1), ([2], 1)])
@pytest.mark.parametrize(
    "option, sample",
    [("--item-collection", "simple-item.json"), ("--collections", "collection.json")],
)
def test_sys_exit_list(tmp_path, option, sample, bad_indexes, exit_code):
    path = tmp_path / "list.json"
    _write_list(path, option, sample, bad_indexes)

    result = subprocess.run(["stac-validator", "validate", str(path), option])

    assert result.returncode == exit_code


def test_item_collection_valid_covers_all_items(tmp_path):
    path = tmp_path / "list.json"
    _write_list(path, "--item-collection", "simple-item.json", [0])

    stac = stac_validator.StacValidate(str(path), item_collection=True)
    stac.validate_item_collection()

    assert [m["valid_stac"] for m in stac.message] == [False, True, True]
    assert not stac.valid


def test_item_collection_not_valid_when_a_page_fails(tmp_path):
    path = tmp_path / "list.json"
    _write_list(path, "--item-collection", "simple-item.json", [])
    content = json.loads(path.read_text())
    content["links"] = [{"rel": "next", "href": str(tmp_path / "missing.json")}]
    path.write_text(json.dumps(content))

    stac = stac_validator.StacValidate(str(path), item_collection=True, pages=2)
    stac.validate_item_collection()

    assert "pagination_error" in stac.message[-1]
    assert not stac.valid
