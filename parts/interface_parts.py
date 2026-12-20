"""Public API of the parts pillar. Other components import from here, not from the logic module."""

from __future__ import annotations

from . import blocks
from .blocks import (
    ChoiceResult,
    OptionGroup,
    Passage,
    PreparedOptions,
    assemble_from_picks,
    check_choices,
    options,
)
from .logic_parts import (
    AGENTS_ROOT,
    LoadedPart,
    PartBudgetError,
    PartContext,
    PartError,
    PartResult,
    PartTask,
    build_prompt,
    contracts,
    default_assemble,
    is_part,
    list_parts_ids,
    load_part,
    part_folder,
    read_definition,
    run_part,
)
from .modes import MODE_ASSEMBLE, MODE_CHECK
from .schemas_parts import Contract, Limits, PartDefinition, ReliabilityBar, Tolerance

__all__ = [
    "blocks", "options", "check_choices", "assemble_from_picks",
    "PreparedOptions", "OptionGroup", "Passage", "ChoiceResult",
    "run_part", "load_part", "read_definition", "is_part", "contracts", "part_folder", "list_parts_ids",
    "build_prompt", "default_assemble", "AGENTS_ROOT", "MODE_CHECK", "MODE_ASSEMBLE",
    "PartTask", "PartContext", "PartResult", "LoadedPart", "PartError", "PartBudgetError",
    "PartDefinition", "Contract", "Limits", "ReliabilityBar", "Tolerance",
]
