import title_match as tm


def test_normalize_turns_punctuation_into_spaces():
    assert tm.normalize("AI/ML Engineer (Remote)") == " ai ml engineer remote "


def test_exact_phrase_matches_inside_longer_title():
    assert tm.title_matches("Senior Machine Learning Engineer", ["machine learning engineer"])


def test_synonym_matches_abbreviation():
    assert tm.title_matches("ML Engineer", ["machine learning engineer"])


def test_unrelated_specialty_does_not_match():
    assert not tm.title_matches("Backend Developer", ["frontend engineer"])
    assert not tm.title_matches("Software Engineer, iOS", ["machine learning engineer"])
    assert not tm.title_matches("Sales Manager", ["machine learning engineer"])


def test_rescue_ok_needs_enough_field_terms_in_description():
    desc = "We build LLM apps with RAG, LangChain, embeddings and prompt engineering"
    ok, terms = tm.rescue_ok("Software Engineer", desc, ["ai engineer"])
    assert ok
    assert {"llm", "rag", "langchain"} <= set(terms)


def test_rescue_ok_rejects_thin_description_and_non_engineering_title():
    assert tm.rescue_ok("Software Engineer", "We build web apps", ["ai engineer"]) == (False, [])
    assert tm.rescue_ok("Sales Manager", "LLM RAG LangChain embeddings", ["ai engineer"]) == (False, [])


def test_extra_queries_adds_synonym_searches():
    assert tm.extra_queries(["ai engineer"]) == [
        "machine learning engineer", "ai software engineer", "llm engineer"]
