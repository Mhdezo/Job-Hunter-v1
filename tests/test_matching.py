"""Phase 2 tests: vocabulary scan, requirement classification, scoring, matcher."""

from __future__ import annotations

from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.domain.enums import Confidence, Priority, RequirementType
from jobhunterai.domain.locations import infer_country
from jobhunterai.domain.models import NormalizedJob, ProfileBundle, SkillView
from jobhunterai.domain.requirements import RequirementClassifier
from jobhunterai.domain.vocab import scan_terms
from jobhunterai.matchers.base import matcher_registry
from jobhunterai.matchers.embedding.tfidf import TfidfBackend
from jobhunterai.matchers.hybrid import HybridMatcher

SAMPLE_JD = """\
Senior QA Engineer - Fintech (Riyadh)

Requirements:
- Must have API testing experience with Postman and SQL.
- Proven experience automating tests with Selenium or Playwright.
- ISTQB certification required.
- Experience testing banking or payments platforms is essential.

Nice to have:
- Experience with Cypress is a plus.
- Exposure to AWS is desirable.
- Kubernetes knowledge would be great.
"""


def _mohammad_bundle(locations=None) -> ProfileBundle:
    profile = ProfileRecord(
        name="Senior QA — KSA",
        job_titles=["Senior QA Engineer", "QA Engineer"],
        locations=locations or ["Riyadh", "Saudi Arabia"],
        exclude_keywords=["Junior", "Intern"],
        minimum_score=75,
    )
    skills = [
        SkillView("Manual Testing"), SkillView("API Testing"), SkillView("Postman"),
        SkillView("Selenium"), SkillView("Playwright"), SkillView("JMeter"),
        SkillView("SQL"), SkillView("Jira"), SkillView("Agile"),
        SkillView("CI/CD"), SkillView("Banking Domain"), SkillView("Fintech Domain"),
        SkillView("Payments Domain"), SkillView("ISTQB Foundation"),
    ]
    return ProfileBundle(profile=profile, skills=skills, knowledge_text="", cv_texts={})


# -- vocabulary -------------------------------------------------------------
def test_scan_terms_finds_known_tools_and_skills() -> None:
    found = scan_terms("We use Selenium and Postman for API testing in CI/CD.")
    assert "Selenium" in found
    assert "Postman" in found
    assert "API Testing" in found
    assert "CI/CD" in found


def test_infer_country_gcc() -> None:
    assert infer_country("Riyadh, Saudi Arabia") == "SA"
    assert infer_country("Dubai") == "AE"
    assert infer_country("Doha, Qatar") == "QA"
    assert infer_country("London, UK") is None


# -- requirement classification --------------------------------------------
def test_classifier_splits_required_and_bonus() -> None:
    reqs = RequirementClassifier().classify(SAMPLE_JD)
    term_types = RequirementClassifier.aggregate_terms(reqs)
    # Required-section / "required"/"essential" cues
    assert term_types.get("API Testing") == RequirementType.REQUIRED
    assert term_types.get("ISTQB Foundation") == RequirementType.REQUIRED
    # "a plus" / "desirable" / "would be great" → bonus
    assert term_types.get("Cypress") == RequirementType.BONUS
    assert term_types.get("AWS") in (RequirementType.PREFERRED, RequirementType.BONUS)


# -- tfidf ------------------------------------------------------------------
def test_tfidf_similarity_bounds_and_relevance() -> None:
    be = TfidfBackend()
    s_same = be.similarity("api testing selenium qa", "selenium api testing qa engineer")
    s_diff = be.similarity("api testing selenium qa", "marketing social media content")
    assert 0.0 <= s_diff <= s_same <= 1.0
    assert s_same > s_diff


# -- matcher end-to-end -----------------------------------------------------
def test_hybrid_matcher_scores_strong_fit_high() -> None:
    job = NormalizedJob(
        url="x", source_name="t", title="Senior QA Engineer",
        location="Riyadh, Saudi Arabia", description=SAMPLE_JD,
    )
    result = HybridMatcher().match(job, _mohammad_bundle())
    assert result.score >= 80
    assert result.priority in (Priority.HIGH, Priority.RECOMMENDED)
    # Cypress/AWS/Kubernetes are BONUS here (not penalized), so they are not in
    # missing_skills, but they ARE tracked as requested terms in the breakdown.
    assert result.missing_skills == []
    tracked = set(result.breakdown["required_terms"]) | set(result.breakdown["preferred_terms"])
    # Required terms the candidate has should be reflected as matched.
    assert "API Testing" in result.breakdown["matched_required"]


def test_missing_required_is_listed_and_penalized() -> None:
    # A candidate WITHOUT API Testing / Selenium / ISTQB should see those as gaps.
    profile = ProfileRecord(name="p", job_titles=["QA Engineer"],
                            locations=["Riyadh"], minimum_score=70)
    weak_bundle = ProfileBundle(
        profile=profile,
        skills=[SkillView("Manual Testing"), SkillView("SQL")],
        knowledge_text="", cv_texts={},
    )
    job = NormalizedJob(url="x", source_name="t", title="Senior QA Engineer",
                        location="Riyadh, Saudi Arabia", description=SAMPLE_JD)
    strong = HybridMatcher().match(job, _mohammad_bundle())
    weak = HybridMatcher().match(job, weak_bundle)

    missing = " ".join(weak.missing_skills).lower()
    assert "api testing" in missing or "selenium" in missing or "istqb" in missing
    assert weak.score < strong.score  # missing required costs a large penalty


def test_country_priority_orders_ksa_above_uae_above_qatar() -> None:
    matcher = HybridMatcher()
    bundle = _mohammad_bundle(locations=["Saudi Arabia", "UAE", "Qatar"])

    def score_for(location: str) -> int:
        job = NormalizedJob(url="x", source_name="t", title="Senior QA Engineer",
                            location=location, description=SAMPLE_JD)
        return matcher.match(job, bundle).score

    ksa = score_for("Riyadh, Saudi Arabia")
    uae = score_for("Dubai, UAE")
    qatar = score_for("Doha, Qatar")
    assert ksa >= uae >= qatar


def test_low_confidence_for_short_jd() -> None:
    job = NormalizedJob(url="x", source_name="t", title="QA", description="QA needed.")
    result = HybridMatcher().match(job, _mohammad_bundle())
    assert result.confidence == Confidence.LOW


def test_thin_or_offdomain_jd_does_not_score_high() -> None:
    # Regression: an empty/off-domain JD (no recognized requirements) must be
    # treated as unassessable — LOW confidence, capped below the Recommended band.
    for title, desc in [("HVAC Engineer", ""), ("Project Engineer", "Civil site supervision.")]:
        job = NormalizedJob(url="x", source_name="t", title=title,
                            location="Saudi Arabia", description=desc)
        result = HybridMatcher().match(job, _mohammad_bundle())
        assert result.confidence == Confidence.LOW
        assert result.score <= 65
        assert result.priority in (Priority.REVIEW, Priority.IGNORE)


def test_learnable_gap_gets_partial_credit_and_label() -> None:
    # JD requires Appium + TestNG (plus things both candidates have).
    jd = (
        "QA Engineer for our digital banking platform in Riyadh.\n"
        "Requirements:\n"
        "- Must have hands-on Appium for mobile automation.\n"
        "- TestNG experience is required.\n"
        "- API testing with Postman is required.\n"
        "- Experience testing banking platforms is essential.\n"
        "- Strong Agile and Regression testing background.\n"
    )
    job = NormalizedJob(url="x", source_name="t", title="QA Engineer",
                        location="Riyadh, Saudi Arabia", description=jd)
    profile = ProfileRecord(name="p", job_titles=["QA Engineer"],
                            locations=["Riyadh"], minimum_score=70)
    common = [SkillView("Postman"), SkillView("Banking Domain"),
              SkillView("Agile"), SkillView("Regression Testing")]
    # Candidate WITH adjacency (Selenium+Java ⇒ Appium/TestNG learnable).
    strong = ProfileBundle(profile=profile,
                           skills=common + [SkillView("Selenium"), SkillView("Java")],
                           knowledge_text="", cv_texts={})
    # Candidate WITHOUT adjacency (manual only) ⇒ Appium/TestNG are hard gaps.
    weak = ProfileBundle(profile=profile,
                         skills=common + [SkillView("Manual Testing")],
                         knowledge_text="", cv_texts={})

    r_strong = HybridMatcher().match(job, strong)
    r_weak = HybridMatcher().match(job, weak)

    assert r_strong.score > r_weak.score          # learnable gaps cost less
    assert "Appium" in r_strong.breakdown["learnable_gaps"]
    assert "Appium" in r_weak.breakdown["hard_gaps"]
    assert any("quick to learn" in rec.lower() for rec in r_strong.recommendations)


def test_hybrid_is_registered() -> None:
    assert "hybrid-v1" in matcher_registry
    assert matcher_registry.resolve("hybrid-v1") is HybridMatcher
