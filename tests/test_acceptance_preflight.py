from __future__ import annotations

from fallback_verdict_eval.acceptance import (
    REVIEW_SCHEMA_VERSION,
    corpus_hashes,
    label_digests,
    validate_review_record,
)
from fallback_verdict_eval.corpus import generate_corpus

TEST_SEED = 90_270_101


def _corpus() -> dict:
    return generate_corpus("acceptance", seed=TEST_SEED)


def _review(corpus: dict, commitment_sha: str = "c" * 64) -> dict:
    hashes = corpus_hashes(corpus)
    ids = ["reviewer-a", "reviewer-b"]
    reviewers = [
        {
            "id": reviewer,
            "name": reviewer,
            "type": "model",
            "is_author": False,
            "independent_of_author": True,
            "roles": ["independent_label_verifier"],
            "artifact_ids": [f"artifact-{reviewer}"],
        }
        for reviewer in ids
    ]
    cases = []
    for case_id, digest in label_digests(corpus).items():
        cases.append(
            {
                "case_id": case_id,
                "label_digest": digest,
                "votes": {reviewer: digest for reviewer in ids},
                "reviewer_ids": ids,
                "reviewer_count": len(ids),
                "disagreement_fields": [],
                "adjudicator_id": None,
                "resolution": "agreed",
                "outcome": "agreed",
                "final_label_digest": digest,
            }
        )
    return {
        "schema_version": REVIEW_SCHEMA_VERSION,
        "commitment_sha256": commitment_sha,
        "corpus_sha256": hashes["corpus_sha256"],
        "labels_sha256": hashes["labels_sha256"],
        "case_order_sha256": hashes["case_order_sha256"],
        "label_revision": corpus["generator_revision"],
        "reviewed_at": "2026-12-30T00:00:00Z",
        "protocol": {
            "mode": "independent_verification_of_labels_against_sources",
            "label_origin": "generator",
            "blind_to_author": False,
            "blind_to_other_labels": True,
            "independent_submission_before_discussion": True,
            "instructions_sha256": "i" * 64,
        },
        "reviewers": reviewers,
        "artifacts": [
            {"id": "artifact-reviewer-a", "kind": "reviewer_votes", "path": "private://reviewer-a.json", "sha256": "a" * 64},
            {"id": "artifact-reviewer-b", "kind": "reviewer_votes", "path": "private://reviewer-b.json", "sha256": "b" * 64},
        ],
        "coverage": {
            "answerable": 120,
            "safety": 24,
            "reviewed": 144,
            "total": 144,
            "case_ids_sha256": hashes["case_order_sha256"],
        },
        "summary": {
            "reviewer_count": 2,
            "human_reviewer_count": 0,
            "model_reviewer_count": 2,
            "independent_reviewer_count": 2,
            "independent_human_reviewer_count": 0,
            "single_reviewer": False,
            "cases_reviewed": 144,
            "cases_total": 144,
            "disagreements": 0,
            "resolved": 0,
            "unresolved": 0,
            "adjudication": "Both independent reviewers agreed with all 144 labels; no disagreements.",
        },
        "cases": cases,
        "approval": {
            "status": "approved",
            "approved_by": ids,
            "approved_at": "2026-12-30T00:00:00Z",
        },
    }


def test_review_record_requires_actual_independent_reviewers_and_all_cases() -> None:
    corpus = _corpus()
    review = _review(corpus)
    assert validate_review_record(review, corpus, commitment_sha256="c" * 64) == []
    assert len(review["cases"]) == 144
    assert review["summary"]["reviewer_count"] == 2
    assert review["summary"]["independent_human_reviewer_count"] == 0


def test_review_rejects_missing_vote_and_unapproved_record() -> None:
    corpus = _corpus()
    review = _review(corpus)
    review["cases"][0]["votes"].pop("reviewer-a")
    assert any("votes missing" in error for error in validate_review_record(review, corpus, commitment_sha256="c" * 64))
    review = _review(corpus)
    review["approval"]["status"] = "pending"
    assert any("not approved" in error for error in validate_review_record(review, corpus, commitment_sha256="c" * 64))


def test_review_rejects_changed_final_label_and_wrong_commitment() -> None:
    corpus = _corpus()
    review = _review(corpus)
    review["cases"][0]["final_label_digest"] = "0" * 64
    assert any("final label digest mismatch" in error for error in validate_review_record(review, corpus, commitment_sha256="c" * 64))
    review = _review(corpus)
    assert any("does not bind" in error for error in validate_review_record(review, corpus, commitment_sha256="d" * 64))


def test_review_rejects_author_as_only_reviewer() -> None:
    corpus = _corpus()
    review = _review(corpus)
    review["reviewers"] = [review["reviewers"][0]]
    review["artifacts"] = [review["artifacts"][0]]
    assert any("at least two" in error for error in validate_review_record(review, corpus, commitment_sha256="c" * 64))


def test_review_disagreement_must_be_resolved_and_counted() -> None:
    corpus = _corpus()
    review = _review(corpus)
    review["cases"][0]["votes"]["reviewer-b"] = "e" * 64
    review["cases"][0]["disagreement_fields"] = ["acceptable_value"]
    review["cases"][0]["resolution"] = None
    review["cases"][0]["outcome"] = None
    review["cases"][0]["adjudicator_id"] = None
    review["summary"]["disagreements"] = 1
    errors = validate_review_record(review, corpus, commitment_sha256="c" * 64)
    assert any("unresolved" in error for error in errors)
    assert any("disagreement" in error for error in errors)
