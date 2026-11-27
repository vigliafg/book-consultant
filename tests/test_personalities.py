from __future__ import annotations

import json

import pytest

from book_consultant.brain import block_hash
from book_consultant.context import TextRange
from book_consultant.db import open_database
from book_consultant.editor import EditorState
from book_consultant.llm import (
    AGENT_LABELS,
    AGENT_PROFILES,
    ChatResult,
    Orchestrator,
    Usage,
    apply_proposal,
    proposal_status,
)


class FakeGateway:
    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def complete(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        return ChatResult(
            text=self.answers.pop(0),
            model="fake/model",
            usage=Usage(prompt_tokens=5, completion_tokens=3, total_tokens=8),
            finish_reason="stop",
        )


def _fixture(tmp_path, name="personalities.db"):
    conn = open_database(tmp_path / name)
    state = EditorState.create(conn, "Libro")
    section = state.tree()[0].section
    block = state.repos.blocks.list_for_section(section.id)[0]
    state.repos.blocks.update_text(block.id, "Testo originale")
    block = state.repos.blocks.require(block.id)
    state.context.focus_block(block.id)
    return conn, state, section, block


def _reply(reply: str = "Fatto.", actions: list[dict] | None = None) -> str:
    return json.dumps(
        {"reply_markdown": reply, "actions": actions or [], "done": True}
    )


def _action(tool: str, **args) -> dict[str, str]:
    return {"tool": tool, "args_json": json.dumps(args)}


def test_profiles_are_five_distinct_roles():
    assert set(AGENT_PROFILES) == {
        "assistente",
        "ricercatore",
        "integratore",
        "rifinitore",
        "illustratore",
        "editore",
    }
    assert AGENT_LABELS["ricercatore"] == "Ricercatore"
    assert AGENT_LABELS["integratore"] == "Integratore"
    assert AGENT_LABELS["rifinitore"] == "Rifinitore"
    assert AGENT_LABELS["illustratore"] == "Illustratore"
    assert AGENT_LABELS["editore"] == "Editore"

    prompts = {name: profile.prompt for name, profile in AGENT_PROFILES.items()}
    assert len(set(prompts.values())) == len(prompts)
    for prompt in prompts.values():
        assert len(prompt) > 200
        assert "tool" in prompt.lower() or "proposal." in prompt


def test_each_prompt_carries_its_role_rules():
    ricercatore = AGENT_PROFILES["ricercatore"].prompt
    assert "citazione diretta" in ricercatore
    assert "Non inventare" in ricercatore
    assert "autori, date" in ricercatore
    assert "web.search" in ricercatore
    assert "non fidato" in ricercatore
    assert "research.note" in ricercatore

    integratore = AGENT_PROFILES["integratore"].prompt
    assert "proposal.outline" in integratore
    assert "proposal.insert" in integratore
    assert "Non riscrivere la prosa" in integratore

    rifinitore = AGENT_PROFILES["rifinitore"].prompt
    assert "start/end" in rifinitore
    assert "voce" in rifinitore
    assert "Non aggiungere fatti" in rifinitore

    illustratore = AGENT_PROFILES["illustratore"].prompt
    assert "proposal.table" in illustratore
    assert "proposal.diagram" in illustratore
    assert "proposal.image" in illustratore
    assert "Mermaid" in illustratore
    assert "Non sostituire mai" in illustratore

    editore = AGENT_PROFILES["editore"].prompt
    assert "Sintesi, Problemi per sezione" in editore
    assert "proposal.rewrite" in editore
    assert "Non inventare fatti" in editore


def test_handoff_suggestions_are_rendered_in_the_system_prompt(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path)
    try:
        orchestrator = Orchestrator(state.brain, FakeGateway())
        prompt = orchestrator._system_prompt("illustratore", "<contesto />")

        assert "Sei Illustratore" in prompt
        assert "Passaggi suggeriti: Rifinitore, Editore." in prompt
        assert "proposal.table" in prompt
        assert "proposal.diagram" in prompt
        assert "proposal.image" in prompt
        assert "proposal.insert" not in prompt
        assert "Non usare altri tool" in prompt
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_ricercatore_cites_sources_without_touching_the_document(tmp_path):
    conn, state, _section, block = _fixture(tmp_path, "ricercatore.db")
    try:
        state.repos.sources.create(
            state.project.id,
            "file",
            "Manuale di struttura",
            extracted_text=(
                "La struttura viene prima della prosa. Il metodo aiuta a "
                "scrivere e a revisionare."
            ),
            status="ready",
        )
        state.brain.reindex_project(state.project.id)
        gateway = FakeGateway(
            _reply(
                "Secondo **Manuale di struttura**, la struttura viene prima "
                "della prosa (p. 1). Non ho altre fonti sul punto."
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(
            state.project.id, agent="ricercatore"
        )

        turn = await orchestrator.send(
            session.id,
            "Che cosa dice la fonte sulla struttura?",
            editor_context=state.context_payload(),
            query="struttura",
        )

        assert turn.permission_errors == ()
        assert turn.proposal is None
        assert turn.response.actions == ()
        assert turn.context["sources"]
        assert turn.context["sources"][0]["title"] == "Manuale di struttura"
        system = gateway.calls[0]["messages"][0].content
        assert "Manuale di struttura" in system
        assert "citazione diretta" in system
        assert state.repos.blocks.require(block.id).text == "Testo originale"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_integratore_proposes_an_outline_and_applies_it(tmp_path):
    conn, state, section, _block = _fixture(tmp_path, "integratore.db")
    try:
        gateway = FakeGateway(
            _reply(
                "Propongo una parte con il capitolo esistente come figlio.",
                actions=[
                    _action(
                        "proposal.outline",
                        sections=[
                            {"section_id": "new_parte1", "title": "Parte I"},
                            {
                                "section_id": section.id,
                                "title": "Introduzione",
                                "parent_id": "new_parte1",
                            },
                        ],
                    )
                ],
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(
            state.project.id, agent="integratore"
        )

        turn = await orchestrator.send(
            session.id, "Sistema l'inizio", editor_context=state.context_payload()
        )

        assert turn.proposal is not None
        assert turn.proposal.target["kind"] == "outline"
        assert turn.proposal.stale is False
        result = apply_proposal(state, turn.assistant_message.id)
        roots = state.repos.sections.children(state.document.id, None)
        assert [item.title for item in roots] == ["Parte I"]
        children = state.repos.sections.children(
            state.document.id, roots[0].id
        )
        assert [item.title for item in children] == ["Introduzione"]
        assert children[0].id == section.id
        assert len(result.changed_section_ids) == 2
        assert proposal_status(result.message) == "applied"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_rifinitore_rewrites_only_the_selection(tmp_path):
    conn, state, _section, block = _fixture(tmp_path, "rifinitore.db")
    try:
        state.repos.blocks.update_text(block.id, "abcdef")
        block = state.repos.blocks.require(block.id)
        state.focus_block(block.id, caret=4, selection=TextRange(2, 4))
        gateway = FakeGateway(
            _reply(
                "Ho reso più chiaro il passaggio selezionato.",
                actions=[
                    _action(
                        "proposal.rewrite",
                        block_id=block.id,
                        expected_hash=block_hash(block),
                        start=2,
                        end=4,
                        text="XY",
                    )
                ],
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(
            state.project.id, agent="rifinitore"
        )

        turn = await orchestrator.send(
            session.id,
            "Semplifica la selezione",
            editor_context=state.context_payload(),
        )

        assert turn.proposal is not None
        assert turn.proposal.target["kind"] == "block"
        assert turn.context["text_selection"]["start"] == 2
        apply_proposal(state, turn.assistant_message.id)
        assert state.repos.blocks.require(block.id).text == "abXYef"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_illustratore_produces_table_diagram_and_figure(tmp_path):
    conn, state, section, _block = _fixture(tmp_path, "illustratore.db")
    try:
        gateway = FakeGateway(
            _reply(
                "Ho preparato una tabella, un diagramma e una figura.",
                actions=[
                    _action(
                        "proposal.table",
                        section_id=section.id,
                        columns=["Voce", "Valore"],
                        rows=[["Alfa", "1"], ["Beta", "2"]],
                        caption="Misure",
                    ),
                    _action(
                        "proposal.diagram",
                        section_id=section.id,
                        title="Dal testo alla revisione",
                        source="flowchart LR\n  A[Testo] --> B[Revisione]",
                    ),
                    _action(
                        "proposal.image",
                        section_id=section.id,
                        prompt="Acquerello di una biblioteca al tramonto",
                        alt="Biblioteca al tramonto",
                        caption="La biblioteca",
                    ),
                ],
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(
            state.project.id, agent="illustratore"
        )

        turn = await orchestrator.send(
            session.id,
            "Aggiungi una tabella e un diagramma",
            editor_context=state.context_payload(),
        )

        assert turn.permission_errors == ()
        assert turn.proposal is not None
        assert len(turn.proposal.actions) == 3
        apply_proposal(state, turn.assistant_message.id)
        blocks = state.repos.blocks.list_for_section(section.id)
        assert [item.type for item in blocks] == [
            "paragraph",
            "table",
            "diagram",
            "image",
        ]
        assert blocks[1].attrs["rows"] == [["Alfa", "1"], ["Beta", "2"]]
        assert blocks[2].attrs["engine"] == "mermaid"
        assert blocks[3].attrs["status"] == "requested"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_editore_writes_a_report_and_proposes_targeted_fixes(tmp_path):
    conn, state, section, block = _fixture(tmp_path, "editore.db")
    try:
        report = (
            "**Sintesi**\nIl testo è coerente.\n\n"
            "**Problemi per sezione**\n- Capitolo 1: frase iniziale debole.\n\n"
            "**Azioni proposte**\n- Riscrivere l'incipit.\n"
            "- Rinominare la sezione."
        )
        gateway = FakeGateway(
            _reply(
                report,
                actions=[
                    _action(
                        "proposal.rewrite",
                        block_id=block.id,
                        expected_hash=block_hash(block),
                        text="Un incipit più diretto.",
                    ),
                    _action(
                        "proposal.section",
                        section_id=section.id,
                        title="Capitolo 1 — Apertura",
                    ),
                ],
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent="editore")

        turn = await orchestrator.send(
            session.id,
            "Porta il documento alla versione finale",
            editor_context=state.context_payload(),
        )

        assert "Sintesi" in turn.response.reply_markdown
        assert "Azioni proposte" in turn.response.reply_markdown
        assert turn.proposal is not None
        assert len(turn.proposal.actions) == 2
        apply_proposal(state, turn.assistant_message.id)
        assert state.repos.blocks.require(block.id).text == (
            "Un incipit più diretto."
        )
        assert state.repos.sections.require(section.id).title == (
            "Capitolo 1 — Apertura"
        )
    finally:
        conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("agent", "tool", "args"),
    [
        (
            "ricercatore",
            "proposal.table",
            {"section_id": "SECTION", "columns": ["A"], "rows": [["1"]]},
        ),
        (
            "integratore",
            "proposal.rewrite",
            {"block_id": "BLOCK", "text": "No"},
        ),
        (
            "rifinitore",
            "proposal.insert",
            {"section_id": "SECTION", "text": "No"},
        ),
        (
            "illustratore",
            "proposal.insert",
            {"section_id": "SECTION", "text": "No"},
        ),
        ("editore", "proposal.delete", {"block_id": "BLOCK"}),
    ],
)
async def test_forbidden_tools_are_blocked_for_each_personality(
    tmp_path, agent, tool, args
):
    conn, state, section, block = _fixture(
        tmp_path, f"forbidden-{agent}.db"
    )
    try:
        resolved = {
            key: (
                section.id
                if value == "SECTION"
                else block.id
                if value == "BLOCK"
                else value
            )
            for key, value in args.items()
        }
        gateway = FakeGateway(_reply("Non posso.", actions=[_action(tool, **resolved)]))
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent=agent)

        turn = await orchestrator.send(
            session.id, "Fai questo", editor_context=state.context_payload()
        )

        assert turn.permission_errors
        assert f"non può usare {tool}" in turn.permission_errors[0]
        assert turn.proposal is None
        assert turn.response.actions == ()
        assert state.repos.blocks.require(block.id).text == "Testo originale"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_profile_limits_change_how_many_sources_enter_the_context(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path, "limits.db")
    try:
        for index in range(5):
            state.repos.sources.create(
                state.project.id,
                "file",
                f"Fonte {index}",
                extracted_text=f"Contenuto della fonte {index}.",
                status="ready",
            )
        gateway = FakeGateway(_reply("Letto."), _reply("Visto."))
        orchestrator = Orchestrator(state.brain, gateway)

        ricercatore = orchestrator.start_session(
            state.project.id, agent="ricercatore"
        )
        first = await orchestrator.send(
            ricercatore.id, "Leggi", editor_context=state.context_payload()
        )
        illustratore = orchestrator.start_session(
            state.project.id, agent="illustratore"
        )
        second = await orchestrator.send(
            illustratore.id, "Guarda", editor_context=state.context_payload()
        )

        assert len(first.context["sources"]) == 5
        assert len(second.context["sources"]) == 1
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_editore_receives_a_document_digest_for_global_analysis(tmp_path):
    conn, state, section, _block = _fixture(tmp_path, "digest.db")
    try:
        document = state.document
        assert document is not None
        second = state.repos.sections.create(document.id, "Metodo")
        state.repos.blocks.create(
            document.id,
            second.id,
            "paragraph",
            "Il metodo si basa su tre passi.",
        )
        gateway = FakeGateway(_reply("Report pronto."))
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent="editore")

        turn = await orchestrator.send(
            session.id, "Analizza tutto", editor_context=state.context_payload()
        )

        digest_ids = [item["id"] for item in turn.context["digest"]]
        assert section.id in digest_ids
        assert second.id in digest_ids
        system = gateway.calls[0]["messages"][0].content
        assert "Documento (estratto per l'analisi globale)" in system
        assert "Il metodo si basa su tre passi." in system
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_read_only_context_tool_never_becomes_a_proposal(tmp_path):
    conn, state, _section, _block = _fixture(tmp_path, "readonly.db")
    try:
        gateway = FakeGateway(
            _reply(
                "Mi serve il contesto.",
                actions=[
                    _action("editor.context", include=["document", "segreto"])
                ],
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent="editore")

        turn = await orchestrator.send(
            session.id, "Analizza", editor_context=state.context_payload()
        )

        assert turn.proposal is None
        assert turn.response.actions[0].tool == "editor.context"
        assert turn.response.reply_markdown == "Mi serve il contesto."
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_mixed_read_and_write_actions_propose_only_mutations(tmp_path):
    conn, state, _section, block = _fixture(tmp_path, "mixed.db")
    try:
        gateway = FakeGateway(
            _reply(
                "Ho letto il contesto e propongo una modifica.",
                actions=[
                    _action("editor.context", include=["outline"]),
                    _action(
                        "proposal.rewrite",
                        block_id=block.id,
                        expected_hash=block_hash(block),
                        text="Testo rivisto",
                    ),
                ],
            )
        )
        orchestrator = Orchestrator(state.brain, gateway)
        session = orchestrator.start_session(state.project.id, agent="editore")

        turn = await orchestrator.send(
            session.id, "Analizza e correggi", editor_context=state.context_payload()
        )

        assert turn.proposal is not None
        assert [action.tool for action in turn.proposal.actions] == [
            "proposal.rewrite"
        ]
        apply_proposal(state, turn.assistant_message.id)
        assert state.repos.blocks.require(block.id).text == "Testo rivisto"
    finally:
        conn.close()
