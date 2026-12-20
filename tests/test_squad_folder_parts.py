"""Regression: the Squad Developer must open a squad whose members are Novus7 parts.

``folder_detail`` builds a node per member through ``_folder_node``. A part's ``definition_kind`` is None
(its file is ``library/agents/<id>/agent.yaml``, not a root ``.md``/``.yaml``), so a missing parts branch
raised ``ValueError: Unknown definition kind: None`` and the UI showed "Could not open the squad".
"""

from __future__ import annotations

import pytest

from parts import is_part
from squads.logic_squads import squad_architect

# research-full and knowledge-answer were pruned with the tool-less parts; research-lite is the
# surviving part-built squad (web-searcher -> page-reader).
SQUADS = ["research-lite"]


@pytest.mark.parametrize("squad_id", SQUADS)
def test_folder_detail_opens_a_squad_built_from_parts(squad_id):
    detail = squad_architect.folder_detail(squad_id)
    nodes = detail["nodes"]
    assert nodes, f"{squad_id} returned no nodes"
    assert any(node.get("part") for node in nodes.values()), f"{squad_id} has no part members"
    for agent_id, node in nodes.items():
        assert not node.get("missing"), f"{agent_id} came back missing in {squad_id}"


@pytest.mark.parametrize("squad_id", SQUADS)
def test_part_nodes_carry_model_and_prompt_and_are_not_in_the_squad_folder(squad_id):
    nodes = squad_architect.folder_detail(squad_id)["nodes"]
    for agent_id, node in nodes.items():
        if not is_part(agent_id):
            continue
        assert "model" in node and "prompt" in node
        # a part lives in library/agents/<id>/, referenced by id — never copied into the squad folder
        assert node["in_folder"] is False
