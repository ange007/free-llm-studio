import os
import json

from conftest import load_symbols_from_script


ROOT = os.path.dirname(os.path.dirname(__file__))
SERVERKIT = os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore", "serverkit.py")


def _decode(result):
    fn = load_symbols_from_script(SERVERKIT, ["_tool_result"], {"json": json})["_tool_result"]
    return fn(result)


def test_list_tool_content_blocks_are_all_returned():
    got = _decode({"content": [
        {"type": "text", "text": '{"id": 1, "name": "one"}'},
        {"type": "text", "text": '{"id": 2, "name": "two"}'},
    ]})
    assert got == [{"id": 1, "name": "one"}, {"id": 2, "name": "two"}]


def test_single_json_content_block_keeps_its_shape():
    assert _decode({"content": [{"type": "text", "text": '[{"id": 1}]'}]}) == [{"id": 1}]


def test_structured_result_keeps_the_existing_unwrap_behavior():
    assert _decode({"structuredContent": {"result": {"ok": True}}}) == {"ok": True}


def test_non_json_text_keeps_the_existing_output_fallback():
    assert _decode({"content": [{"type": "text", "text": "plain output"}]}) == {
        "output": "plain output", "exit_code": None}


def test_later_non_json_block_does_not_replace_the_first_result():
    assert _decode({"content": [
        {"type": "text", "text": '{"id": 1}'},
        {"type": "text", "text": "extra note"},
    ]}) == {"id": 1}
