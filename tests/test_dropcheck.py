from slap.dropcheck import check_drop

# Made-up evidence: the real numbers live only in the owner's private star.json.
EVIDENCE = ("Cut query cost 38% ... saving $12K a month. 25+ partner teams. "
            "Completed runs rose from 91% to over 98%. 6+ years. Acme raised a Series B in 2025.")
GOOD = ("Cut query cost 38% by routing each step to a cheaper model, saving about $12K a month "
        "at unchanged eval scores.")


def test_clean_drop_has_no_warnings():
    assert check_drop({"experience_1": GOOD, "background_line": "I have 6+ years in data and ML."},
                      evidence=EVIDENCE) == []


def test_invented_number_is_flagged():
    out = check_drop({"experience_1": GOOD.replace("38%", "52%")}, evidence=EVIDENCE)
    assert out == ['experience_1: "52%" is not in star.json, the fixed facts or the JD']


def test_jd_numbers_count_as_evidence():
    assert check_drop({"signal": "you raised a Series B in 2025"}, evidence=EVIDENCE) == []


def test_money_and_hours_need_about():
    out = check_drop({"experience_1": GOOD.replace("about $12K", "$12K")}, evidence=EVIDENCE)
    assert out == ['experience_1: "$12K" needs "about" in front']
    hours = check_drop({"background_line": "saving 40 analyst hours a week"}, evidence=EVIDENCE + " 40 hours")
    assert hours == ['background_line: "40 analyst hours" needs "about" in front']


def test_generic_banned_phrases():
    out = check_drop({"company_take": "a seamless product \u2014 not just fast, but calm"}, evidence=EVIDENCE)
    assert "company_take: em dash; use a period or a comma" in out
    assert 'company_take: "seamless"' in out
    assert 'company_take: "not just X, but Y"' in out


def test_extra_banned_patterns_from_the_private_rules():
    extra = [(r"\bwizard\b", '"wizard": say what you built')]
    out = check_drop({"background_line": "I was the data wizard for 6+ years."}, evidence=EVIDENCE,
                     extra_banned=extra)
    assert out == ['background_line: "wizard": say what you built']
    assert check_drop({"background_line": "I was the data wizard for 6+ years."}, evidence=EVIDENCE) == []


def test_bullet_shape():
    out = check_drop({"experience_2": "Built evals."}, evidence=EVIDENCE)
    assert out == ["experience_2: 2 words; keep it to 15 to 30", "experience_2: no number"]


def test_owner_and_capture_fields_are_skipped():
    assert check_drop({"note": "I loved the 3 demos \u2014 seriously", "question_a": "the first 90 days",
                       "company": "Acme 2"}, evidence=EVIDENCE) == []
