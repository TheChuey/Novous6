import json


def _normal(text):
    return " ".join(text.casefold().split())


def rephrase_query(topic, candidate, strategy, anchor, previous_queries):
    """Record a distinct proposed research query for a specified retry strategy."""
    if not all(isinstance(value, str) for value in (topic, candidate, strategy, anchor, previous_queries)):
        print("RESULT: BLOCKED rephrase_query: all arguments must be text")
        return
    topic, candidate, strategy, anchor = topic.strip(), candidate.strip(), strategy.strip().lower(), anchor.strip()
    if not topic or not candidate or len(topic) > 500 or len(candidate) > 200:
        print("RESULT: BLOCKED rephrase_query: topic and candidate must be nonempty and within the length limits")
        return
    if "\n" in candidate or "\r" in candidate:
        print("RESULT: BLOCKED rephrase_query: candidate must be a single search phrase")
        return
    if strategy not in ("synonyms", "use-case", "industry"):
        print("RESULT: BLOCKED rephrase_query: strategy must be synonyms, use-case, or industry")
        return
    if not anchor or _normal(anchor) not in _normal(topic) or _normal(anchor) not in _normal(candidate):
        print("RESULT: BLOCKED rephrase_query: the anchor must occur in both topic and candidate")
        return
    try:
        previous = json.loads(previous_queries)
    except (ValueError, TypeError):
        print("RESULT: BLOCKED rephrase_query: previous_queries must be a JSON list of search phrases")
        return
    if not isinstance(previous, list) or not all(isinstance(item, str) and item.strip() for item in previous):
        print("RESULT: BLOCKED rephrase_query: previous_queries must be a JSON list of nonempty search phrases")
        return
    if _normal(candidate) in {_normal(item) for item in [topic, *previous]}:
        print("RESULT: BLOCKED rephrase_query: candidate repeats the original topic or a previous search")
        return
    print(f"RESULT: PASS rephrase_query: {candidate} (strategy: {strategy})")
