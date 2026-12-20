"""The three shared building blocks every Novus7 part reuses, so no squad re-implements them
(the third of the three costs in ``Novus7/02_agent_parts_v2_what_builds_an_agent.md``):

- ``options`` numbers and letters the candidates and caps them, so the model picks from a closed set;
- ``check_choices`` accepts ``PICK`` / ``SKIP`` / ``NONE`` lines against that set, or names each problem;
- ``assemble_from_picks`` builds the deliverable from accepted lines, so the model never copies a quote,
  URL or number by hand (lessons 2, 27, 32, 37).

They are generalised from code that today lives inside squads: the numbering in
``orchestration/logic_topic_plan.open_pages``, the ``check_*_results`` tools, and ``build_topic_plan``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# A passage's letters run a, b, c, ...; a group's id is given by the caller (``1``, ``2`` or ``D1``).
_LETTERS = "abcdefghijklmnopqrstuvwxyz"
DEFAULT_MAX_GROUPS = 10
DEFAULT_CAP_CHARS = 12_000
_LINE = re.compile(
    r"^\s*(?P<verb>PICK|SKIP|NONE)\b\s*(?P<rest>.*)$", re.IGNORECASE
)


@dataclass
class Passage:
    letter: str
    text: str


@dataclass
class OptionGroup:
    id: str                       # the number or tag the model cites, e.g. "1" or "D1"
    title: str = ""
    url: str = ""
    page: str = ""                # a PDF page, when the group is one PDF page
    passages: list[Passage] = field(default_factory=list)


@dataclass
class PreparedOptions:
    groups: list[OptionGroup] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not any(group.passages for group in self.groups)

    def group(self, group_id: str) -> OptionGroup | None:
        return next((g for g in self.groups if g.id == str(group_id)), None)

    def passage(self, group_id: str, letter: str) -> tuple[OptionGroup, Passage] | None:
        group = self.group(group_id)
        if group is None:
            return None
        passage = next((p for p in group.passages if p.letter == str(letter).lower()), None)
        return (group, passage) if passage else None

    def render(self) -> str:
        """The options block the model reads. Each group is a numbered heading; each passage a lettered line."""
        lines: list[str] = []
        for group in self.groups:
            head = group.id
            if group.title:
                head += f" — {group.title}"
            if group.page:
                head += f" (p.{group.page})"
            if group.url:
                head += f"  <{group.url}>"
            lines.append(head)
            for passage in group.passages:
                lines.append(f"  {passage.letter}) {passage.text}")
            lines.append("")
        return "\n".join(lines).strip()


def options(
    groups: list[dict[str, Any]],
    *,
    max_groups: int = DEFAULT_MAX_GROUPS,
    cap_chars: int = DEFAULT_CAP_CHARS,
) -> PreparedOptions:
    """Number and letter candidate passages into a closed set, capped so the model sees a bounded choice.

    Each entry in ``groups`` is ``{"id"?, "title"?, "url"?, "page"?, "passages": [str | {"text": str}]}``.
    Ids default to ``1``, ``2`` ...; passage letters to ``a``, ``b`` .... Groups past ``max_groups`` and text
    past ``cap_chars`` (across all passages) are dropped. A group whose passages are all dropped is omitted.
    """
    prepared = PreparedOptions()
    used = 0
    for index, raw in enumerate(groups[:max_groups], start=1):
        group_id = str(raw.get("id") or index)
        group = OptionGroup(
            id=group_id,
            title=str(raw.get("title") or ""),
            url=str(raw.get("url") or ""),
            page=str(raw.get("page") or ""),
        )
        for letter_index, passage in enumerate(raw.get("passages") or []):
            text = passage if isinstance(passage, str) else str((passage or {}).get("text") or "")
            text = " ".join(text.split())
            if not text:
                continue
            if used + len(text) > cap_chars:
                remaining = max(0, cap_chars - used)
                if remaining < 40:  # not enough left to be a useful option
                    break
                text = text[:remaining].rstrip() + "…"
            used += len(text)
            group.passages.append(Passage(_LETTERS[letter_index] if letter_index < len(_LETTERS)
                                          else f"z{letter_index}", text))
            if letter_index + 1 >= len(_LETTERS):
                break
        if group.passages:
            prepared.groups.append(group)
        if used >= cap_chars:
            break
    return prepared


@dataclass
class ChoiceResult:
    accepted: list[dict[str, Any]] = field(default_factory=list)   # {group_id, letter, text, url, title, page}
    skipped: list[dict[str, Any]] = field(default_factory=list)    # {group_id, why}
    none: bool = False
    none_reason: str = ""
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def check_choices(reply: str, opts: PreparedOptions) -> ChoiceResult:
    """Parse the model's fixed lines against the prepared options, or name every problem.

    Accepts, one per line:
      ``PICK <group id> <letter>``   — a passage that answers the question
      ``SKIP <group id> <why>``      — a group that does not
      ``NONE <why>``                 — nothing fits (the part's named exit; a gap, not a failure)
    An unknown group id, a missing letter, a duplicate pick, or a reply with no recognised line is a problem.
    """
    result = ChoiceResult()
    seen: set[tuple[str, str]] = set()
    recognised = 0
    for line in reply.splitlines():
        if not line.strip():
            continue
        match = _LINE.match(line)
        if not match:
            continue
        recognised += 1
        verb = match.group("verb").upper()
        rest = match.group("rest").strip()
        if verb == "NONE":
            result.none = True
            result.none_reason = rest
            continue
        parts = rest.split(None, 1)
        if not parts:
            result.problems.append(f"'{line.strip()}' names no group id.")
            continue
        group_id = parts[0]
        tail = parts[1] if len(parts) > 1 else ""
        if verb == "SKIP":
            result.skipped.append({"group_id": group_id, "why": tail})
            continue
        # PICK: the tail is a single passage letter.
        letter = tail.split()[0].lower() if tail else ""
        if not letter:
            result.problems.append(f"PICK {group_id} names no passage letter.")
            continue
        found = opts.passage(group_id, letter)
        if found is None:
            if opts.group(group_id) is None:
                result.problems.append(f"PICK {group_id} {letter}: there is no group '{group_id}'.")
            else:
                result.problems.append(f"PICK {group_id} {letter}: group '{group_id}' has no passage '{letter}'.")
            continue
        if (group_id, letter) in seen:
            result.problems.append(f"PICK {group_id} {letter} is a duplicate.")
            continue
        seen.add((group_id, letter))
        group, passage = found
        result.accepted.append({
            "group_id": group_id, "letter": letter, "text": passage.text,
            "url": group.url, "title": group.title, "page": group.page,
        })
    if recognised == 0:
        result.problems.append("No PICK, SKIP or NONE line found. Reply with those lines only.")
    if not result.accepted and not result.none and not result.problems:
        result.problems.append("No passage was picked and no NONE line was given.")
    return result


def assemble_from_picks(opts: PreparedOptions, accepted: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build the deliverable records from accepted picks, taking every quote, URL, title and page from
    the prepared options (never from the model's own text). Returns one record per accepted pick."""
    records: list[dict[str, Any]] = []
    for pick in accepted:
        found = opts.passage(pick["group_id"], pick["letter"])
        if found is None:
            continue  # check_choices already rejected unknown picks; belt and braces
        group, passage = found
        records.append({
            "group_id": group.id, "letter": passage.letter, "quote": passage.text,
            "url": group.url, "title": group.title, "page": group.page,
        })
    return records
