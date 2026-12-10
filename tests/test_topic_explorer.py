"""Topic Explorer: the source list and its three checking tools (tools/topic_sources.py), the Build topic
plan step, its micro checker and the squad's graph. Topic Explorer plans and never searches, so these
tests also check that no member has a search or reading tool. Offline: every tool result is scripted."""
import json
import re
from pathlib import Path

import pytest

from micro_agents import logic_micro_agents as micro
from micro_agents.micro_tools.tool_calls import check_topic_plan
from micro_agents.schemas_micro_agents import ToolContext
from novous_steps import interface_novous_steps as novous_steps
from novous_steps.interface_novous_steps import StepInput, ToolResult
from novous_steps.steps import build_topic_plan as step
from orchestration.logic_orchestration import LEAD_NOVOUS_STEPS, LeadDecisionRejected, LeadPattern, MicroAgentsHost, _LeadState
from squads.interface_squads import normalize_pipeline, validate_pipeline
from tools import topic_sources, web_tools

ROOT = Path(__file__).resolve().parents[1]
SQUAD = ROOT / "library" / "squads" / "topic-explorer"
TOPIC = "solar batterys for homes"
READINGS = """TOPIC: solar batteries for homes
ANCHOR: home solar battery
READING 1: Buying a battery for a home solar system
READING 2: Research on how home solar batteries perform
TERMS: residential energy storage; home battery storage
EXCLUDE: car batteries"""
BREAKDOWN = """TOPIC: solar batteries for homes
ANCHOR: home solar battery
READING 1: Buying a battery for a home solar system
SUB 1.1: costs and savings | business | home solar battery cost savings
SUB 1.2: technical reports | engineering | home solar battery engineering report
READING 2: Research on how home solar batteries perform
SUB 2.1: lifespan studies | academic | home solar battery lifespan study
TERMS: residential energy storage; home battery storage
EXCLUDE: car batteries"""
CHOICES = """S1.1: site:biz.example, search:general
S1.2: lookup:ntrs, site:new.example
S2.1: lookup:scholar"""
LIST = {
    "_about": "notes are ignored",
    "categories": {"business": "markets and services", "engineering": "engineering reports",
                   "academic": "research papers", "_note": "ignored"},
    "exclude_domains": ["blocked.example"],
    "remove": ["lookup:wikidata"],
    "sources": [
        {"id": "site:biz.example", "type": "site", "domain": "biz.example", "categories": ["business"], "pdf": True,
         "about": "Business guides", "search_url": "https://biz.example/search?q={q}",
         "start_urls": ["https://biz.example/guides"], "checked": "2026-12-10"},
        {"id": "search:general", "categories": ["business", "academic"]},
        {"id": "lookup:ntrs", "categories": ["engineering"]},
        {"id": "site:new.example", "type": "site", "domain": "new.example", "categories": ["engineering"],
         "about": "Added by hand", "start_urls": ["https://new.example/reports"]},
        {"id": "lookup:scholar", "categories": ["academic"]},
        {"id": "site:blocked.example", "type": "site", "domain": "blocked.example", "categories": ["business"]},
        {"id": "site:bad.example", "type": "site", "domain": "bad.example", "categories": ["academic"],
         "search_url": "ftp://bad.example/{q}", "start_urls": ["not a url", "https://bad.example/ok"]},
        {"id": "lookup:nope", "type": "lookup", "source": "nope", "categories": ["academic"]},
    ],
}


@pytest.fixture
def no_catalog_file(monkeypatch, tmp_path):
    """The built-in sources only, whatever the editable file holds."""
    monkeypatch.setattr(topic_sources, "CATALOG_PATH", tmp_path / "missing.json")


@pytest.fixture
def catalog_file(monkeypatch, tmp_path):
    path = tmp_path / "topic_sources.json"
    path.write_text(json.dumps(LIST), encoding="utf-8")
    monkeypatch.setattr(topic_sources, "CATALOG_PATH", path)
    return path


def _r(tool, content, args=None, agent="agent"):
    return ToolResult(tool, content if isinstance(content, str) else json.dumps(content), json.dumps(args or {}), agent)


def _ok(text):
    data = json.loads(text)
    assert data["ok"] is True, data.get("problems")
    return data


def _plan(breakdown=BREAKDOWN):
    return _ok(topic_sources.check_topic_breakdown(TOPIC, breakdown))["plan"]


def _lookup():
    return _r("factual_lookup", {"query": "home solar battery", "source": "wikipedia", "results": [
        {"title": "Home energy storage", "url": "https://en.wikipedia.org/wiki/Home_energy_storage", "text": "..."}]},
              {"query": "home solar battery", "source": "wikipedia"})


def _results(choices=CHOICES, breakdown=BREAKDOWN):
    return (_lookup(),
            _r("check_topic_breakdown", topic_sources.check_topic_breakdown(TOPIC, breakdown)),
            _r("choose_topic_sources", topic_sources.choose_topic_sources(choices)))


# --- The source list --------------------------------------------------------------------------------

def test_builtin_sources_come_from_the_web_tools(no_catalog_file):
    expected = ({f"search:{mode}" for mode in web_tools.FACTUAL_SOURCES} | {"search:general"}
                | {f"lookup:{name}" for name in web_tools._LOOKUPS})
    assert set(topic_sources.builtin_sources()) == expected
    catalog = topic_sources.load_catalog()
    assert set(catalog["categories"]) == set(topic_sources.CATEGORIES)
    assert "was not found" in catalog["notes"][0]


def test_list_file_sets_categories_urls_and_checks_each_entry(catalog_file):
    catalog = topic_sources.load_catalog()
    assert list(catalog["categories"]) == ["business", "engineering", "academic"]
    assert catalog["categories"]["business"]["sources"] == ["site:biz.example", "search:general"]  # blocked left out
    assert catalog["categories"]["business"]["about"] == "markets and services"
    sources = catalog["sources"]
    assert sources["search:general"]["mode"] == "general" and sources["lookup:ntrs"]["pdf"] is True
    assert sources["site:biz.example"]["search_url"] == "https://biz.example/search?q={q}"
    assert "search_url" not in sources["site:bad.example"]
    assert sources["site:bad.example"]["start_urls"] == ["https://bad.example/ok"]
    assert "lookup:wikidata" not in sources and "site:blocked.example" not in sources and "lookup:nope" not in sources
    notes = " ".join(catalog["notes"])
    assert "search_url must be" in notes and "start_urls must be" in notes and "lookup:nope" in notes
    assert catalog["exclude_domains"] == ["blocked.example"]


def test_categories_can_list_their_sources_in_order(tmp_path):
    path = tmp_path / "topic_sources.json"
    path.write_text(json.dumps({
        "categories": {"health": {"about": "medicine", "sources": ["lookup:pubmed", "site:who.int", "lookup:nope"]}},
        "sources": [{"id": "site:who.int", "type": "site", "domain": "who.int", "pdf": True},
                    {"id": "lookup:pmc", "categories": ["health"]}]}), encoding="utf-8")
    catalog = topic_sources.load_catalog(path)
    assert catalog["categories"] == {"health": {"about": "medicine",
                                                "sources": ["lookup:pubmed", "site:who.int", "lookup:pmc"]}}
    assert any("lists 'lookup:nope'" in note for note in catalog["notes"])


def test_unreadable_list_falls_back_to_the_builtin_sources(monkeypatch, tmp_path):
    path = tmp_path / "topic_sources.json"
    path.write_text("{not json", encoding="utf-8")
    catalog = topic_sources.load_catalog(path)
    assert set(catalog["categories"]) == set(topic_sources.CATEGORIES) and "could not be read" in catalog["notes"][0]


def test_shipped_list_is_valid_wide_and_checked():
    catalog = topic_sources.load_catalog()
    assert not catalog["notes"]
    assert len(catalog["categories"]) >= 15
    sites = [s for s in catalog["sources"].values() if s["type"] == "site"]
    assert len(sites) >= 35
    for entry in catalog["sources"].values():
        if entry.get("search_url") or entry.get("start_urls"):
            assert entry.get("checked"), f"{entry['id']} has URLs no live check read"
            for url in [entry.get("search_url", "https://x.org/{q}"), *entry.get("start_urls", [])]:
                assert url.startswith("https://")
    for name, group in catalog["categories"].items():
        assert group["about"], name
        assert any(catalog["sources"][s].get("pdf") for s in group["sources"]) or name in (
            "news", "reference", "books", "general", "companies"), f"{name} has no PDF source"
    # The prompts' examples use categories and ids from the list.
    for category in ("business", "law", "academic"):
        assert category in catalog["categories"]
    planner = (SQUAD / "source-planner-agent.yaml").read_text(encoding="utf-8")
    for identifier in re.findall(r"\b((?:site|lookup|search):[a-z0-9.\-_]+)", planner):
        assert identifier.rstrip(".") in catalog["sources"], identifier


# --- check_topic_readings ----------------------------------------------------------------------------

def test_empty_readings_return_the_format():
    out = json.loads(topic_sources.check_topic_readings(TOPIC))
    assert out["ok"] is False and "READING 1:" in out["format"] and out["problems"]


def test_valid_readings_are_accepted_with_the_corrected_topic():
    out = _ok(topic_sources.check_topic_readings(TOPIC, READINGS))
    assert out["interpretation"] == {
        "topic": "solar batteries for homes", "anchor": "home solar battery",
        "terms": ["residential energy storage", "home battery storage"], "exclude": ["car batteries"],
        "readings": [{"id": "R1", "text": "Buying a battery for a home solar system"},
                     {"id": "R2", "text": "Research on how home solar batteries perform"}]}
    as_json = json.dumps({"topic": TOPIC, "readings": READINGS.splitlines()})
    assert _ok(topic_sources.check_topic_readings(as_json))["interpretation"]["anchor"] == "home solar battery"


@pytest.mark.parametrize("change, problem", [
    (lambda t: t.replace("ANCHOR: home solar battery\n", ""), "Write the ANCHOR line"),
    (lambda t: t.replace("ANCHOR: home solar battery", "ANCHOR: electric car"), "in words from the topic"),
    (lambda t: t.replace("ANCHOR: home solar battery", "ANCHOR: home solar battery storage systems"), "use 1 to 4"),
    (lambda t: t + "\nREADING 3: Third meaning here\nREADING 4: Fourth meaning here", "at most 3"),
    (lambda t: t.replace("READING 2: Research on how home solar batteries perform", "READING 2: Research"),
     "in a few words"),
    (lambda t: "\n".join(line for line in t.splitlines() if not line.startswith("READING")), "No READING lines"),
])
def test_each_readings_rule_reports_its_own_problem(change, problem):
    out = json.loads(topic_sources.check_topic_readings(TOPIC, change(READINGS)))
    assert out["ok"] is False and any(problem in p for p in out["problems"]), out["problems"]


# --- check_topic_breakdown ---------------------------------------------------------------------------

def test_empty_breakdown_returns_the_categories_and_format(catalog_file):
    out = json.loads(topic_sources.check_topic_breakdown(TOPIC))
    assert out["ok"] is False and "SUB 1.1:" in out["format"]
    assert [c["id"] for c in out["categories"]] == ["business", "engineering", "academic"]


def test_valid_breakdown_gets_ids_and_candidate_sources(catalog_file):
    plan = _plan()
    assert plan["topic"] == "solar batteries for homes" and plan["exclude_domains"] == ["blocked.example"]
    subs = [sub for reading in plan["readings"] for sub in reading["subtopics"]]
    assert [sub["id"] for sub in subs] == ["S1.1", "S1.2", "S2.1"]
    assert subs[0]["candidates"] == [{"id": "site:biz.example", "pdf": True, "url": True},
                                     {"id": "search:general", "pdf": False, "url": False}]
    assert subs[1]["candidates"][1] == {"id": "site:new.example", "pdf": False, "url": True}
    assert "assignments" not in subs[0]  # the breakdown plans; it never searches


@pytest.mark.parametrize("change, problem", [
    (lambda t: t.replace("| business |", "| cooking |"), "is not in the source list"),
    (lambda t: t.replace("home solar battery cost savings", "battery savings"), "use 3 to 7"),
    (lambda t: t.replace("home solar battery cost savings", "cost of solar panels on roofs today"), "must contain the ANCHOR"),
    (lambda t: t.replace("home solar battery lifespan study", "home solar battery cost savings"), "repeats the search phrase"),
    (lambda t: t.replace("SUB 1.2: technical reports | engineering | home solar battery engineering report",
                         "SUB 1.2: x | business | home solar battery a\nSUB 1.3: y | business | home solar battery b\n"
                         "SUB 1.4: z | business | home solar battery c"), "use at most 3"),
    (lambda t: t.replace("SUB 2.1: lifespan studies | academic | home solar battery lifespan study\n", ""), "has no SUB lines"),
    (lambda t: t.replace("| business | home solar battery cost savings", "| business"), "three parts"),
    (lambda t: "SUB 0.1: early | business | home solar battery early line\n" + t, "before any READING"),
])
def test_each_breakdown_rule_reports_its_own_problem(catalog_file, change, problem):
    out = json.loads(topic_sources.check_topic_breakdown(TOPIC, change(BREAKDOWN)))
    assert out["ok"] is False and any(problem in p for p in out["problems"]), out["problems"]


def test_breakdown_allows_eight_subtopics_and_no_more(catalog_file):
    lines = ["ANCHOR: home solar battery"]
    for r in (1, 2, 3):
        lines.append(f"READING {r}: Meaning number {r} here")
        lines += [f"SUB {r}.{s}: part {s} | business | home solar battery part {r}{s}" for s in (1, 2, 3)]
    out = json.loads(topic_sources.check_topic_breakdown(TOPIC, "\n".join(lines)))
    assert any("at most 8 in all" in p for p in out["problems"])
    assert _ok(topic_sources.check_topic_breakdown(TOPIC, "\n".join(lines[:-1])))


def test_the_anchor_matches_other_forms_of_its_words(catalog_file):
    """Live run tr_e177ccff8a5e425d986209334153509a: ANCHOR 'AI agent consultation', phrase '... consulting'."""
    text = BREAKDOWN.replace("ANCHOR: home solar battery", "ANCHOR: home solar batteries")
    assert _ok(topic_sources.check_topic_breakdown(TOPIC, text))
    assert topic_sources._contains("AI agent consulting market size", "AI agent consultation")
    assert not topic_sources._contains("AI chatbot consulting market size", "AI agent consultation")


def test_a_terms_entry_can_stand_in_for_the_anchor(catalog_file):
    text = BREAKDOWN.replace("home solar battery cost savings", "residential energy storage prices")
    assert _ok(topic_sources.check_topic_breakdown(TOPIC, text))


# --- choose_topic_sources ----------------------------------------------------------------------------

def test_empty_choices_return_the_whole_list(catalog_file):
    out = json.loads(topic_sources.choose_topic_sources())
    assert out["ok"] is False and "S1.1:" in out["format"]
    assert out["sources"][0] == {"category": "business", "sources": ["site:biz.example (PDF, URL)", "search:general"]}


def test_valid_choices_return_each_sources_details(catalog_file):
    out = _ok(topic_sources.choose_topic_sources(CHOICES))
    assert out["choices"] == {"S1.1": ["site:biz.example", "search:general"], "S1.2": ["lookup:ntrs", "site:new.example"],
                              "S2.1": ["lookup:scholar"]}
    assert out["details"]["site:biz.example"] == {
        "about": "Business guides", "pdf": True, "search_url": "https://biz.example/search?q={q}",
        "start_urls": ["https://biz.example/guides"], "checked": "2026-12-10"}
    assert out["details"]["site:new.example"] == {"about": "Added by hand", "pdf": False,
                                                  "start_urls": ["https://new.example/reports"]}


def test_choices_copied_with_marks_or_bare_domains_are_read(catalog_file):
    out = _ok(topic_sources.choose_topic_sources("- **S1.1**: biz.example (PDF, URL), www.new.example\nS2.1 = lookup:scholar"))
    assert out["choices"] == {"S1.1": ["site:biz.example", "site:new.example"], "S2.1": ["lookup:scholar"]}
    assert _ok(topic_sources.choose_topic_sources(json.dumps({"choices": {"S1.1": ["search:general"]}})))


@pytest.mark.parametrize("text, problem", [
    ("S1.1: site:unknown.example", "is not in the source list"),
    ("S1.1: lookup:wikidata", "is not in the source list"),  # removed by the list
    ("S1.1: search:general, lookup:ntrs, lookup:scholar, site:biz.example", "choose at most 3"),
    ("S1.1: search:general\nS1.1: lookup:ntrs", "given twice"),
    ("S1.1:", "has no sources"),
    ("I would pick some sources", "No choice lines"),
])
def test_each_choice_rule_reports_its_own_problem(catalog_file, text, problem):
    out = json.loads(topic_sources.choose_topic_sources(text))
    assert out["ok"] is False and any(problem in p for p in out["problems"]), out["problems"]


@pytest.mark.parametrize("name, args", [
    ("check_topic_readings", (TOPIC,)), ("check_topic_readings", (TOPIC, READINGS)),
    ("check_topic_readings", (TOPIC, "ANCHOR: x")),
    ("check_topic_breakdown", (TOPIC,)), ("check_topic_breakdown", (TOPIC, BREAKDOWN)),
    ("check_topic_breakdown", (TOPIC, "ANCHOR: x")),
    ("choose_topic_sources", ()), ("choose_topic_sources", (CHOICES,)), ("choose_topic_sources", ("S1.1: nope",)),
])
def test_every_output_keeps_its_documented_shape(catalog_file, name, args):
    """Novous checks each tool's output against its docstring: no promised key missing, no empty list."""
    function = getattr(topic_sources, name)
    out = function(*args)
    spec = novous_steps.tool_spec(name, function.__doc__, [])
    assert spec.returns, "the docstring documents the JSON shape"
    assert novous_steps.check_output(spec, out).ok, out


# --- The micro checker -------------------------------------------------------------------------------

def test_check_topic_plan_checks_the_last_topic_tool_of_the_turn(catalog_file):
    assert "No check_topic_readings" in json.loads(check_topic_plan(ToolContext()))["error"]
    good = topic_sources.check_topic_breakdown(TOPIC, BREAKDOWN)
    bad = topic_sources.check_topic_breakdown(TOPIC, "ANCHOR: x")
    rejected = ToolContext(turn=[_r("check_topic_breakdown", good), _r("check_topic_breakdown", bad)])
    assert "check_topic_breakdown call rejected the lines" in json.loads(check_topic_plan(rejected))["error"]
    found = {
        "check_topic_breakdown": (good, "check_topic_breakdown returned ok: true with 2 readings and 3 subtopics."),
        "check_topic_readings": (topic_sources.check_topic_readings(TOPIC, READINGS),
                                 "check_topic_readings returned ok: true with 2 readings."),
        "choose_topic_sources": (topic_sources.choose_topic_sources(CHOICES),
                                 "choose_topic_sources returned ok: true with sources for 3 subtopics."),
    }
    for tool, (output, words) in found.items():
        turn = [_r(tool, json.dumps({"ok": False, "problems": ["x"]})), _r(tool, output)]
        assert json.loads(check_topic_plan(ToolContext(turn=turn))) == {"error": "", "found": words}


@pytest.mark.parametrize("lookups, ok", [
    ([{"query": "x", "source": "wikipedia"}], True),
    ([{"query": "x"}], True),
    ([{"query": "x", "source": "wikipedia"}, {"query": "y", "source": "wikipedia"}], False),
    ([{"query": "x", "source": "scholar"}], False),
])
def test_the_interpreter_makes_one_wikipedia_lookup_at_most(lookups, ok):
    turn = [_r("factual_lookup", {"results": []}, args) for args in lookups]
    turn.append(_r("check_topic_readings", topic_sources.check_topic_readings(TOPIC, READINGS)))
    error = json.loads(check_topic_plan(ToolContext(turn=turn)))["error"]
    assert (error == "") is ok, error
    if not ok:
        assert "does not search" in error


def _host(turn, answer=None):
    class Host:
        default_model = "test"

        def tool_spec(self, name):
            return micro.micro_tool_spec(name)

        def ask_for(self, model):
            if answer is None:
                return lambda *args: pytest.fail("the model must not override a deterministic failure")
            return lambda *args: answer

        def call_tool(self, name, args):
            return micro.call_micro_tool(name, args, ToolContext(turn=turn, run=turn))

    return Host()


def test_topic_plan_checker_fails_in_code_and_passes_on_accepted_lines(catalog_file):
    definition, problems, _ = micro.validate(micro.parse((SQUAD / "micro" / "topic-plan-check.yaml").read_text()))
    assert not problems and not definition.strict
    failed = micro.run_group([definition], _host([]), "ANCHOR: home solar battery")
    assert failed.status == "fail" and "check_topic_plan" in " ".join(failed.problems)
    # An accepted breakdown passes in Python: the model is not asked, so it cannot overrule the tool (live run
    # tr_e177ccff8a5e425d986209334153509a: a model read "2 readings and 5 subtopics" as breaking "3 per reading").
    assert definition.pass_when == ["check_topic_plan.found"]
    turn = [_r("check_topic_breakdown", topic_sources.check_topic_breakdown(TOPIC, BREAKDOWN))]
    passed = micro.run_group([definition], _host(turn), BREAKDOWN)
    assert passed.status == "pass"


# --- The Build topic plan step -----------------------------------------------------------------------

def test_step_is_registered_for_lead_squads_and_squad_developer():
    assert novous_steps.get("build-topic-plan") is step and step.KIND == "rewrite"
    assert "build-topic-plan" in LEAD_NOVOUS_STEPS
    js = ROOT / "frontend" / "static" / "js" / "squads" / "pipeline_model.js"
    assert "'build-topic-plan'" in js.read_text(encoding="utf-8")


def test_no_accepted_breakdown_sends_the_subtopic_planner_back(catalog_file):
    out = step.run(StepInput(task="Build the topic plan.", tool_results=(
        _r("check_topic_breakdown", topic_sources.check_topic_breakdown(TOPIC, "ANCHOR: x")),)))
    assert not out.ok
    assert "Send subtopic-planner-agent the task: 'Break each reading into subtopics.'" in out.message


def test_subtopics_without_sources_fail_with_the_exact_rework_task(catalog_file):
    out = step.run(StepInput(task="Build the topic plan.", tool_results=_results("S1.1: search:general")))
    assert not out.ok
    assert "Send source-planner-agent the task: 'Choose sources for S1.2 and S2.1.'" in out.message
    assert "'Build the topic plan with the sources chosen so far.'" in out.message


def test_plan_is_built_from_the_accepted_results_only(catalog_file):
    results = (_r("check_topic_breakdown", topic_sources.check_topic_breakdown(TOPIC, "ANCHOR: x")),) + _results()
    out = step.run(StepInput(task="Build the topic plan.", tool_results=results))
    assert out.ok, out.message
    assert out.message == ("Built the topic plan in code from this run's accepted breakdown and source choices: "
                           "2 readings, 3 subtopics, 5 sources (2 subtopics with a PDF source), 4 suggested URLs.")
    head, detail = out.text.split("\n\n--- Full detail ---\n")
    assert head.startswith("TOPIC PLAN: solar batteries for homes | anchor: home solar battery")
    assert "Readings: R1 Buying a battery for a home solar system; R2 Research on how home solar batteries perform" in head
    assert "Key terms: residential energy storage; home battery storage | Exclude: car batteries" in head
    assert "Never use: blocked.example" in head
    assert 'S1.1 [business] "home solar battery cost savings" (R1: costs and savings)' in head
    assert "  search: site:biz.example (PDF), search:general" in head
    assert "  search: lookup:ntrs (PDF), site:new.example" in head
    assert "Note for the Research Squad: no PDF source was chosen for S2.1" in head
    assert "Background: https://en.wikipedia.org/wiki/Home_energy_storage (Wikipedia: Home energy storage)" in head
    assert ("S1.1 https://biz.example/search?q=home+solar+battery+cost+savings   (biz.example search page, PDF)"
            in head)
    assert "S1.2 https://new.example/reports   (new.example start page, not checked)" in head
    assert "S2.1 none: use its search calls" in head
    assert "https://biz.example/guides" not in head  # the head keeps each subtopic's first URL
    assert ('- site:biz.example: internet_Search_URL_finder(search_term="home solar battery cost savings '
            'site:biz.example", search="general", max_results="6")') in detail
    assert ('- site:biz.example: internet_Search_URL_finder(search_term="home solar battery cost savings filetype:pdf '
            'site:biz.example", search="general", max_results="6")') in detail
    assert ('- lookup:ntrs: factual_lookup(query="home solar battery engineering report", source="ntrs", '
            'max_results="5")') in detail
    assert "filetype:pdf site:new.example" not in detail  # it offers no PDFs
    assert "S1.1 https://biz.example/guides   (biz.example start page, PDF)" in detail
    assert "- site:biz.example: Business guides (PDF; checked 2026-12-10)" in detail
    assert "- lookup:ntrs: NASA technical reports (PDF)" in detail


def test_a_later_choice_wins_for_its_subtopic(catalog_file):
    results = _results() + (_r("choose_topic_sources", topic_sources.choose_topic_sources("S2.1: search:general")),)
    out = step.run(StepInput(task="Build the topic plan.", tool_results=results))
    assert out.ok and "  search: search:general\n" in out.text.split("--- Full detail ---")[0].replace(
        'S2.1 [academic] "home solar battery lifespan study" (R2: lifespan studies)\n', "")


def test_plan_with_the_sources_chosen_so_far(catalog_file):
    out = step.run(StepInput(task="Build the topic plan with the sources chosen so far.",
                             tool_results=_results("S1.1: search:general")))
    assert out.ok and "2 subtopics got their first candidate sources because none was chosen" in out.message
    assert "  search: lookup:ntrs (PDF), site:new.example (its first candidates: none was chosen)" in out.text


def test_suggested_urls_are_shared_capped_and_never_excluded():
    plan = {"exclude_domains": ["blocked.example"], "readings": [{"id": "R1", "subtopics": [
        {"id": f"S1.{n}", "phrase": f"phrase {n}"} for n in (1, 2)]}]}
    known = {"site:a.example": {"pdf": True, "checked": "x", "search_url": "https://a.example/s?q={q}",
                                "start_urls": ["https://a.example/1", "https://a.example/2", "https://a.example/3"]},
             "site:blocked.example": {"checked": "x", "start_urls": ["https://www.blocked.example/p"]}}
    final = {"S1.1": ["site:blocked.example", "site:a.example"], "S1.2": ["site:a.example"]}
    urls = step.suggested_urls(plan, final, known)
    assert [(u["url"], u["subtopics"]) for u in urls["urls"]] == [
        ("https://a.example/s?q=phrase+1", ["S1.1"]), ("https://a.example/1", ["S1.1", "S1.2"]),
        ("https://a.example/2", ["S1.1", "S1.2"]), ("https://a.example/s?q=phrase+2", ["S1.2"])]
    assert urls["background"] is None and urls["none"] == []
    lines = step.url_lines(urls, first_only=True)
    assert lines == ["S1.1 https://a.example/s?q=phrase+1   (a.example search page, PDF)",
                     "S1.1, S1.2 https://a.example/1   (a.example start page, PDF)"]
    many = {f"site:s{n}.example": {"checked": "x", "start_urls": [f"https://s{n}.example/{k}" for k in range(3)]}
            for n in range(9)}
    plan = {"readings": [{"id": "R1", "subtopics": [{"id": f"S1.{n}", "phrase": "p"} for n in range(9)]}]}
    capped = step.suggested_urls(plan, {f"S1.{n}": [f"site:s{n}.example"] for n in range(9)}, many)
    assert len(capped["urls"]) == step.MAX_URLS and capped["none"] == []  # every subtopic's first URL comes first
    per = {f"S1.{n}": sum(1 for u in capped["urls"] if f"S1.{n}" in u["subtopics"]) for n in range(9)}
    assert per["S1.0"] == per["S1.1"] == 3 and per["S1.8"] == 2


def test_head_fits_the_handoff_cut_with_eight_subtopics(catalog_file):
    lines = ["TOPIC: solar batteries for homes", "ANCHOR: home solar battery",
             "TERMS: residential energy storage; home battery storage; domestic battery bank",
             "EXCLUDE: car batteries; phone batteries; battery recycling plants"]
    for r, count in ((1, 3), (2, 3), (3, 2)):
        lines.append(f"READING {r}: A long description of meaning number {r} of the topic, written out in full words")
        lines += [f"SUB {r}.{s}: a very long subtopic title that goes on and on, number {r}.{s} | business | "
                  f"home solar battery long phrase {r}{s}" for s in range(1, count + 1)]
    choices = "\n".join(f"S{r}.{s}: site:biz.example, search:general" for r, count in ((1, 3), (2, 3), (3, 2))
                        for s in range(1, count + 1))
    out = step.run(StepInput(task="Build the topic plan.", tool_results=_results(choices, "\n".join(lines))))
    assert out.ok, out.message
    head = out.text.split("\n\n--- Full detail ---")[0]
    assert len(head) <= step.HEAD_CHARS
    for r, count in ((1, 3), (2, 3), (3, 2)):
        for s in range(1, count + 1):
            assert f"S{r}.{s} [business]" in head


def test_brief_lists_candidates_and_what_is_still_to_choose(catalog_file):
    assert step.brief(()) == ""
    brief = step.brief(_results("S1.1: search:general")[:2])
    assert "S1.1 [business] \"home solar battery cost savings\"\n  candidates: site:biz.example (PDF, URL) | search:general" in brief
    assert "Still to choose: S1.1, S1.2, S2.1." in brief
    after = step.brief(_results("S1.1: search:general"))
    assert "  already chosen: search:general" in after and "Still to choose: S1.2, S2.1." in after


# --- The squad ---------------------------------------------------------------------------------------

def _state(position, tasks):
    squad = json.loads((SQUAD / "squad.json").read_text(encoding="utf-8"))
    pipeline = normalize_pipeline(squad["pipeline"])
    state = _LeadState.__new__(_LeadState)
    state.edges = [tuple(edge) for edge in pipeline["edges"]]
    state.nodes = {node["agent"]: node for node in pipeline["nodes"]}
    state.tasks = tasks
    state.position = position
    return state


def test_squad_pipeline_is_valid_and_checked_before_finish():
    squad = json.loads((SQUAD / "squad.json").read_text(encoding="utf-8"))
    ids = MicroAgentsHost().definitions("topic-explorer")
    assert "topic-plan-check" in ids
    pipeline = normalize_pipeline(squad["pipeline"])
    assert not validate_pipeline(pipeline, squad["lead"], squad["members"], ids, tuple(LEAD_NOVOUS_STEPS))
    assert [source for source, target in pipeline["edges"] if target == "FINISH"] == ["build-topic-plan"]
    assert ["source-planner-agent", "build-topic-plan"] in pipeline["edges"]  # so it gets the step's brief
    assert {member: pipeline["micro"][member] for member in pipeline["micro"]} == {
        member: ["topic-plan-check"] for member in squad["members"] if member != "build-topic-plan"}


def test_no_member_can_search_or_read_pages():
    """Topic Explorer plans; the Research Squad searches. The one exception is the interpreter's
    definition lookup."""
    squad = json.loads((SQUAD / "squad.json").read_text(encoding="utf-8"))
    searching = {"internet_Search_URL_finder", "scrape_urls", "search_knowledge_branch", "web_search"}
    tools = {}
    for member in squad["members"]:
        path = SQUAD / f"{member}.yaml"
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            tools[member] = re.findall(r"^  - (\S+)$", text.split("prompt:")[0], re.M)
    assert tools == {"topic-interpreter-agent": ["factual_lookup", "check_topic_readings"],
                     "subtopic-planner-agent": ["check_topic_breakdown"],
                     "source-planner-agent": ["choose_topic_sources"]}
    assert not searching & {tool for names in tools.values() for tool in names}
    assert not (set(p.name for p in SQUAD.glob("*.yaml")) - {f"{m}.yaml" for m in squad["members"]})


def _decide(state, agent, task):
    return LeadPattern.validate_decision(state, json.dumps({
        "assessment": "ok", "action": "delegate", "agent": agent, "task": task,
        "expected_output": "result", "outcome": "none", "note": ""}))


def test_lead_prompt_tasks_pass_the_decision_rules_in_its_own_words(catalog_file):
    prompt = (SQUAD / "topic-explorer-lead.md").read_text(encoding="utf-8")
    tasks = ['Interpret the topic "<', "Break each reading into subtopics.", "Choose where to search for each subtopic.",
             "Build the topic plan."]
    for words in tasks:
        assert words in prompt
    first = f'Interpret the topic "{TOPIC}".'
    assert _decide(_state("START", []), "topic-interpreter-agent", first)["task"] == first
    done = [{"id": "T1", "agent": "topic-interpreter-agent", "status": "done", "task": first},
            {"id": "T2", "agent": "subtopic-planner-agent", "status": "done", "task": tasks[1]},
            {"id": "T3", "agent": "source-planner-agent", "status": "done", "task": tasks[2]}]
    assert _decide(_state("topic-interpreter-agent", done[:1]), "subtopic-planner-agent", tasks[1])
    assert _decide(_state("subtopic-planner-agent", done[:2]), "source-planner-agent", tasks[2])
    assert _decide(_state("source-planner-agent", done), "build-topic-plan", tasks[3])
    with pytest.raises(LeadDecisionRejected):
        _decide(_state("source-planner-agent", done), "subtopic-planner-agent", tasks[1])  # no such edge
    # The step fails and names the rework task: the Lead sends those exact words, then builds again.
    rework = step.run(StepInput(task=tasks[3], tool_results=_results("S1.1: search:general"))).message
    task = re.search(r"Send source-planner-agent the task: '([^']+)'", rework).group(1)
    failed = done + [{"id": "T4", "agent": "build-topic-plan", "status": "failed", "task": tasks[3]}]
    assert _decide(_state("build-topic-plan", failed), "source-planner-agent", task)["task"] == task
    # Its first task's words are allowed again too: the step ran after it, so it is a new job.
    assert _decide(_state("build-topic-plan", failed), "source-planner-agent", tasks[2])
    again = failed + [{"id": "T5", "agent": "source-planner-agent", "status": "done", "task": task}]
    assert _decide(_state("source-planner-agent", again), "build-topic-plan", tasks[3])
    assert _decide(_state("build-topic-plan", failed), "build-topic-plan",
                   "Build the topic plan with the sources chosen so far.")
    no_plan = step.run(StepInput(task=tasks[3], tool_results=())).message
    task = re.search(r"Send subtopic-planner-agent the task: '([^']+)'", no_plan).group(1)
    assert _decide(_state("build-topic-plan", failed[:1] + failed[3:]), "subtopic-planner-agent", task)


def test_lead_finishes_as_soon_as_the_plan_is_built(catalog_file):
    """Live run tr_222d...: after a successful build the Lead read the plan's no-PDF note as a problem and
    sent the source planner its task again. The prompt now says to finish, and the note reads as one."""
    prompt = (SQUAD / "topic-explorer-lead.md").read_text(encoding="utf-8")
    assert 'When build-topic-plan succeeds, finish at once with outcome "complete"' in prompt
    assert "not problems to fix" in prompt
    built = [{"id": "T1", "agent": "build-topic-plan", "status": "done", "task": "Build the topic plan."}]
    decision = LeadPattern.validate_decision(_state("build-topic-plan", built), json.dumps({
        "assessment": "The plan was built.", "action": "finish", "agent": "none", "task": "",
        "expected_output": "", "outcome": "complete", "note": ""}))
    assert decision["action"] == "finish"
    out = step.run(StepInput(task="Build the topic plan.", tool_results=_results()))
    assert out.ok, out.message
    assert "Note for the Research Squad: no PDF source was chosen for S2.1" in out.text
    assert "No PDF source chosen" not in out.text
