from __future__ import annotations

import json

import pytest

from book_consultant.llm import (
    ProtocolError,
    fallback_response,
    parse_response,
    partial_reply,
    repair_message,
)
from book_consultant.llm.protocol import RESPONSE_SCHEMA


def _valid(**overrides) -> str:
    payload = {
        "reply_markdown": "Ecco la proposta.",
        "actions": [
            {
                "tool": "proposal.rewrite",
                "args_json": json.dumps({"block_id": "blk_1", "text": "Nuovo"}),
            }
        ],
        "done": True,
    }
    payload.update(overrides)
    return json.dumps(payload)


def test_schema_is_strict_and_uses_args_json_string():
    schema = RESPONSE_SCHEMA["json_schema"]["schema"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["reply_markdown", "actions", "done"]
    item = schema["properties"]["actions"]["items"]
    assert item["additionalProperties"] is False
    assert item["properties"]["args_json"] == {"type": "string"}


def test_parse_valid_response_converts_args():
    response = parse_response(
        _valid(reply_markdown=" testo ", done=False)
    )

    assert response.reply_markdown == " testo "
    assert response.done is False
    assert len(response.actions) == 1
    action = response.actions[0]
    assert action.tool == "proposal.rewrite"
    assert action.args == {"block_id": "blk_1", "text": "Nuovo"}
    assert json.loads(action.args_json) == action.args


def test_parse_accepts_code_fence():
    response = parse_response("```json\n" + _valid() + "\n```")
    assert response.actions[0].tool == "proposal.rewrite"


def test_parse_empty_response_raises():
    with pytest.raises(ProtocolError, match="vuota"):
        parse_response("   ")


def test_parse_invalid_json_raises_with_text():
    with pytest.raises(ProtocolError) as caught:
        parse_response("non è json")

    assert "JSON non valido" in caught.value.reason
    assert caught.value.text == "non è json"


def test_parse_rejects_extra_fields():
    payload = json.loads(_valid())
    payload["extra"] = 1

    with pytest.raises(ProtocolError, match="Campi non ammessi"):
        parse_response(json.dumps(payload))


def test_parse_rejects_missing_field():
    payload = json.loads(_valid())
    del payload["done"]

    with pytest.raises(ProtocolError, match="done"):
        parse_response(json.dumps(payload))


def test_parse_rejects_non_boolean_done():
    with pytest.raises(ProtocolError, match="booleano"):
        parse_response(_valid(done="true"))


def test_parse_rejects_args_json_object():
    payload = json.loads(_valid())
    payload["actions"][0]["args_json"] = {"block_id": "blk_1"}

    with pytest.raises(ProtocolError, match="deve essere una stringa"):
        parse_response(json.dumps(payload))


def test_parse_rejects_broken_args_json():
    payload = json.loads(_valid())
    payload["actions"][0]["args_json"] = "{non json"

    with pytest.raises(ProtocolError, match="non è JSON valido"):
        parse_response(json.dumps(payload))


def test_parse_rejects_non_object_args():
    payload = json.loads(_valid())
    payload["actions"][0]["args_json"] = "[1, 2]"

    with pytest.raises(ProtocolError, match="deve essere un oggetto"):
        parse_response(json.dumps(payload))


def test_parse_rejects_extra_action_fields():
    payload = json.loads(_valid())
    payload["actions"][0]["extra"] = True

    with pytest.raises(ProtocolError, match="Campi non ammessi nell'azione 1"):
        parse_response(json.dumps(payload))


def test_parse_rejects_empty_tool():
    payload = json.loads(_valid())
    payload["actions"][0]["tool"] = "  "

    with pytest.raises(ProtocolError, match="tool dell'azione 1"):
        parse_response(json.dumps(payload))


def test_repair_message_mentions_error_and_truncates():
    error = ProtocolError("JSON non valido", text="x")
    message = repair_message(error, "a" * 5000)

    assert message.role == "user"
    assert "JSON non valido" in message.content
    assert "args_json" in message.content
    assert len(message.content) < 5000


def test_fallback_has_no_actions():
    response = fallback_response("testo libero")

    assert response.reply_markdown == "testo libero"
    assert response.actions == ()
    assert response.done is True


def test_partial_reply_extracts_streaming_text():
    assert partial_reply('{"reply_markdown": "Ciao') == "Ciao"
    assert partial_reply('{"done": true, "reply_markdown": "Ecco') == "Ecco"
    assert partial_reply('{"reply_markdown": "Ciao\\nmondo') == "Ciao\nmondo"
    assert partial_reply('{"reply_markdown": "Ciao \\"qui\\"') == (
        'Ciao "qui"'
    )
    assert partial_reply('{"reply_markdown": "Ciao \\u00e8') == "Ciao è"


def test_partial_reply_returns_empty_before_the_field():
    assert partial_reply("") == ""
    assert partial_reply('{"actions": []}') == ""
    assert partial_reply('{"reply_markdown"') == ""
    assert partial_reply('{"reply_markdown":') == ""
    assert partial_reply('{"reply_markdown": "Ciao \\u00') == "Ciao "
