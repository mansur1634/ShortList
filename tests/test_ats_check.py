import ats_check


def test_split_items_keeps_commas_inside_brackets():
    assert ats_check.split_items("AWS (EC2, S3), Docker, Python [a, b]") == [
        "AWS (EC2, S3)", "Docker", "Python [a, b]"]


def test_resume_vocabulary_expands_brackets_and_skips_versions():
    content = {"skills": {"Cloud": {"value": "AWS (EC2, S3, v2), Docker, Angular (v13, v18)"}}}
    assert ats_check.resume_vocabulary(content) == ["AWS", "EC2", "S3", "Docker", "Angular"]


def test_resume_vocabulary_dedupes_case_insensitively():
    content = {"skills": {"A": {"value": "Python, python"}}}
    assert ats_check.resume_vocabulary(content) == ["Python"]


def test_literal_re_needs_whole_term():
    rx = ats_check.literal_re("Go")
    assert not rx.search("Django")
    assert rx.search("We write Go services")


def test_literal_re_short_acronyms_need_capitals():
    rx = ats_check.literal_re("AWS")
    assert rx.search("We use AWS.")
    assert not rx.search("we use aws")


def test_content_text_skips_contact_block():
    content = {"contact": {"name": "Secret Name"}, "summary": {"general": "hello"},
               "skills": {"a": {"value": "b"}}}
    text = ats_check.content_text(content)
    assert "Secret Name" not in text
    assert "hello" in text and "b" in text


def test_keyword_report_scores_found_and_missing():
    content = {"skills": {"ML": {"value": "PyTorch, Kubernetes"}}}
    job = {"title": "ML Engineer", "excerpt": "PyTorch, AWS and Rust required"}
    report = ats_check.keyword_report("Built models with PyTorch on AWS", job, content)
    assert "PyTorch" in report["found"]
    assert "AWS" in report["found"]
    assert "Rust" in report["missing"]
    assert report["total"] == len(report["found"]) + len(report["missing"])
    assert report["score"] == round(100 * len(report["found"]) / report["total"])


def test_keyword_report_without_keywords_has_no_score():
    report = ats_check.keyword_report("anything", {"title": "Gardener"}, {"skills": {}})
    assert report["score"] is None
    assert report["total"] == 0


def test_keyword_report_ignores_line_wraps():
    job = {"title": "x", "excerpt": "GitHub Actions"}
    report = ats_check.keyword_report("we use GitHub \n Actions daily", job,
                                      {"skills": {"CI": {"value": "GitHub Actions"}}})
    assert report["missing"] == []
