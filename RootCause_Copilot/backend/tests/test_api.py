import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from app.collectors.base import PodInfo
from app.core.config import get_settings
from app.diagnosis.validator import REJECTED_FOR_CAUSE
from app.models import (
    AuditLog,
    DiagnosisResult,
    FaultInjectionRun,
    HypothesisCitation,
    Incident,
    KnowledgeChunk,
    KnowledgeDocument,
    RemediationAction,
    RootCauseHypothesis,
)
from app.services.evaluation import summarise, sync_scores
from conftest import make_user

pytestmark = pytest.mark.requires_db

API = "/api/v1"


# --- Envelope, health, errors ---


def test_health_is_public_and_enveloped(client):
    assert client.get("/health").json() == {"data": {"status": "ok"}, "error": None}
    assert client.get("/health/ready").status_code == 200


def test_errors_use_the_same_envelope(client, auth_headers):
    response = client.get(f"{API}/incidents/{uuid.uuid4()}", headers=auth_headers("viewer"))
    body = response.json()
    assert response.status_code == 404 and body["data"] is None and body["error"]["code"] == "http_404"


def test_validation_errors_are_clean(client, auth_headers):
    response = client.get(f"{API}/incidents", params={"status": "'; DROP TABLE incidents;--"}, headers=auth_headers("viewer"))
    assert response.status_code == 422 and response.json()["error"]["code"] == "validation_error"


def test_openapi_docs_exist(client):
    assert "/api/v1/incidents" in client.get("/openapi.json").json()["paths"]


# --- Authentication and authorisation ---


def test_login_flow(client, db):
    make_user(db, "alice", "viewer")
    token = client.post(f"{API}/auth/login", data={"username": "alice", "password": "correct-horse-battery"}).json()["access_token"]
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).json()["data"]
    assert me == {"username": "alice", "role": "viewer"}


def test_wrong_password_is_rejected_and_audited(client, db):
    make_user(db, "alice")
    assert client.post(f"{API}/auth/login", data={"username": "alice", "password": "nope"}).status_code == 401
    assert db.query(AuditLog).filter(AuditLog.action == "auth.login_failed").count() == 1


def test_passwords_are_hashed(db):
    assert "correct-horse" not in make_user(db, "bob").password_hash


def test_login_is_rate_limited(client):
    codes = [client.post(f"{API}/auth/login", data={"username": "x", "password": "y"}).status_code for _ in range(11)]
    assert codes[-1] == 429 and set(codes[:10]) == {401}


@pytest.mark.parametrize(
    "path",
    ["/incidents", "/cluster/overview", "/evidence", "/knowledge/documents", "/remediation/actions", "/faults/runs", "/evaluation/summary", "/settings/thresholds", "/audit", "/system/status", "/logs/payment", "/traces"],
)
def test_every_api_requires_a_token(client, path):
    assert client.get(API + path).status_code == 401


def test_forged_and_expired_tokens_are_rejected(client, db):
    make_user(db, "alice", "admin")
    forged = jwt.encode({"sub": "alice", "role": "admin", "exp": datetime.now(UTC) + timedelta(hours=1)}, "wrong-secret-" + "y" * 32, algorithm="HS256")
    expired = jwt.encode({"sub": "alice", "role": "admin", "exp": datetime.now(UTC) - timedelta(hours=1)}, get_settings().jwt_secret, algorithm="HS256")
    none_alg = jwt.encode({"sub": "alice", "role": "admin"}, "", algorithm="none")
    for token in (forged, expired, none_alg):
        assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_viewer_cannot_change_anything(client, auth_headers, incident):
    headers = auth_headers("viewer")
    attempts = [
        ("post", f"/incidents/{incident.id}/diagnose", {"mode": "rules"}),
        ("post", "/incidents", {"service_name": "a", "title": "abc"}),
        ("post", "/faults/run", {"scenarios": ["control"]}),
        ("put", "/settings/thresholds", {"cpu_percent": 50}),
        ("post", f"/remediation/actions/{uuid.uuid4()}/execute", None),
        ("post", f"/remediation/actions/{uuid.uuid4()}/approve", None),
    ]
    for method, path, body in attempts:
        assert getattr(client, method)(API + path, json=body, headers=headers).status_code == 403, path


def test_only_admin_reads_audit_log_and_manages_users(client, auth_headers):
    engineer = auth_headers("engineer")
    assert client.get(f"{API}/audit", headers=engineer).status_code == 403
    assert client.post(f"{API}/auth/users", json={"username": "newuser", "password": "long-enough-password"}, headers=engineer).status_code == 403
    admin = auth_headers("admin")
    assert client.get(f"{API}/audit", headers=admin).status_code == 200
    assert client.post(f"{API}/auth/users", json={"username": "newuser", "password": "long-enough-password"}, headers=admin).status_code == 201


def test_weak_password_is_refused(client, auth_headers):
    response = client.post(f"{API}/auth/users", json={"username": "newuser", "password": "short"}, headers=auth_headers("admin"))
    assert response.status_code == 422


# --- Incidents and monitoring ---


def test_incident_list_filters_and_search(client, db, auth_headers):
    db.add_all(
        [
            Incident(service_name="payment", type="a", title="Payment down", severity="critical", status="open"),
            Incident(service_name="inventory", type="b", title="Inventory slow", severity="warning", status="resolved"),
        ]
    )
    db.commit()
    headers = auth_headers("viewer")
    get = lambda **params: client.get(f"{API}/incidents", params=params, headers=headers).json()["data"]  # noqa: E731
    assert get()["total"] == 2
    assert [i["title"] for i in get(status="open")["items"]] == ["Payment down"]
    assert [i["title"] for i in get(severity="warning")["items"]] == ["Inventory slow"]
    assert [i["title"] for i in get(q="slow")["items"]] == ["Inventory slow"]
    assert get(service="payment")["total"] == 1


def test_manual_incident_collects_evidence_and_queues_rules(client, db, auth_headers, gateway):
    gateway.pod_list = [PodInfo("payment", "payment", "shop", "Running", True)]
    headers = auth_headers()
    data = client.post(f"{API}/incidents", json={"service_name": "payment", "title": "Odd behaviour"}, headers=headers).json()["data"]
    assert data["evidence_collected_at"] is not None
    assert db.query(DiagnosisResult).filter(DiagnosisResult.incident_id == uuid.UUID(data["id"]), DiagnosisResult.mode == "rules").count() == 1


def test_cannot_diagnose_before_evidence_is_frozen(client, auth_headers, incident):
    response = client.post(f"{API}/incidents/{incident.id}/diagnose", json={"mode": "rules"}, headers=auth_headers())
    assert response.status_code == 409


def test_cluster_overview_shows_real_gateway_data(client, auth_headers, gateway):
    gateway.pod_list = [PodInfo("payment", "payment", "shop", "Running", True), PodInfo("inventory", "inventory", "shop", "CrashLoopBackOff", False, 4)]
    data = client.get(f"{API}/cluster/overview", headers=auth_headers("viewer")).json()["data"]
    assert data["total_pods"] == 2 and data["healthy_pods"] == 1 and data["pods"][1]["restart_count"] == 4


def test_logs_endpoint_rejects_unknown_service_and_can_search(client, auth_headers, gateway):
    headers = auth_headers("viewer")
    assert client.get(f"{API}/logs/..%2f..%2fetc", headers=headers).status_code == 404
    gateway.log_map[("payment", False)] = "alpha\nbeta boom\ngamma"
    assert client.get(f"{API}/logs/payment", params={"search": "boom"}, headers=headers).json()["data"]["lines"] == ["beta boom"]


def test_thresholds_round_trip_and_validation(client, auth_headers):
    headers = auth_headers()
    saved = client.put(f"{API}/settings/thresholds", json={"cpu_percent": 55}, headers=headers).json()["data"]
    assert saved["cpu_percent"] == 55 and client.get(f"{API}/settings/thresholds", headers=headers).json()["data"]["cpu_percent"] == 55
    assert client.put(f"{API}/settings/thresholds", json={"error_ratio": 5}, headers=headers).status_code == 422


# --- Remediation safety ---


@pytest.fixture
def action(db, incident):
    item = RemediationAction(incident_id=incident.id, action_type="restart_deployment", target="payment", parameters={}, risk="medium", explanation="x")
    db.add(item)
    db.commit()
    return item


def _do(client, action, step, headers):
    return client.post(f"{API}/remediation/actions/{action.id}/{step}", headers=headers)


def test_nothing_executes_without_approval(client, auth_headers, action, control):
    headers = auth_headers()
    assert _do(client, action, "execute", headers).status_code == 409
    assert control.calls == []


def test_full_approval_flow_is_audited(client, db, auth_headers, action, control):
    headers = auth_headers()
    assert _do(client, action, "approve", headers).json()["data"]["status"] == "approved"
    assert _do(client, action, "execute", headers).json()["data"]["status"] == "verified"
    assert control.calls == [("restart", "payment")]
    logged = {row.action for row in db.query(AuditLog).all()}
    assert {"remediation.approved", "remediation.execute_started", "remediation.verified"} <= logged


def test_runtime_rejection_is_not_reported_as_success(client, db, auth_headers, action, control):
    headers = auth_headers()
    control.restart = lambda service: {"ok": False, "error": "refused by runtime"}
    _do(client, action, "approve", headers)
    payload = _do(client, action, "execute", headers).json()["data"]
    assert payload["status"] == "failed"
    assert payload["result"]["verification"]["status"] == "failed"


def test_supported_local_scale_requirements_are_enforced(client, db, auth_headers, incident, control):
    headers = auth_headers()
    row = RemediationAction(incident_id=incident.id, action_type="scale_deployment", target="payment", parameters={"replicas": 2}, risk="medium", explanation="x", status="approved")
    db.add(row)
    db.commit()
    assert _do(client, row, "execute", headers).status_code == 403
    assert control.calls == []


def test_recovery_verification_marks_action_verified(client, db, auth_headers, action, control):
    headers = auth_headers()
    control.status = lambda service: {"healthy": True, "ready": True, "service": service}
    _do(client, action, "approve", headers)
    payload = _do(client, action, "execute", headers).json()["data"]
    assert payload["status"] == "verified"
    assert payload["result"]["verification"]["status"] == "verified"


def test_action_cannot_run_twice(client, auth_headers, action, control):
    headers = auth_headers()
    _do(client, action, "approve", headers)
    _do(client, action, "execute", headers)
    assert _do(client, action, "execute", headers).status_code == 409
    assert len(control.calls) == 1


def test_dry_run_changes_nothing(client, db, auth_headers, action, control):
    body = _do(client, action, "dry-run", auth_headers()).json()["data"]
    assert body["would_execute"] is True and control.calls == []
    db.refresh(action)
    assert action.status == "proposed"


def test_rejected_action_cannot_execute(client, auth_headers, action, control):
    headers = auth_headers()
    _do(client, action, "reject", headers)
    assert _do(client, action, "execute", headers).status_code == 409 and control.calls == []


def test_tampered_row_is_blocked_by_allowlist_at_execution(client, db, auth_headers, action, control):
    headers = auth_headers()
    _do(client, action, "approve", headers)
    action.action_type = "delete_namespace"
    db.commit()
    assert _do(client, action, "execute", headers).status_code == 403 and control.calls == []


def test_tampered_target_and_advice_only_actions_are_blocked(client, db, auth_headers, incident, control):
    headers = auth_headers()
    for action_type, target, parameters in (("restart_deployment", "kube-system", {}), ("correct_configuration", "payment", {}), ("scale_deployment", "payment", {"replicas": 500})):
        row = RemediationAction(incident_id=incident.id, action_type=action_type, target=target, parameters=parameters, risk="high", explanation="x", status="approved")
        db.add(row)
        db.commit()
        assert _do(client, row, "execute", headers).status_code == 403
    assert control.calls == []


def test_failed_execution_is_recorded(client, db, auth_headers, action, control):
    def explode(_service):
        raise RuntimeError("runtime down")

    control.restart = explode
    headers = auth_headers()
    _do(client, action, "approve", headers)
    assert _do(client, action, "execute", headers).json()["data"]["status"] == "failed"
    assert db.query(AuditLog).filter(AuditLog.action == "remediation.failed").count() == 1


# --- Evaluation: all numbers come from rows ---


def test_summary_is_calculated_from_experiments(db):

    now = datetime.now(UTC)
    batch = uuid.uuid4()

    def experiment(scenario, expected, status, predicted=None):
        incident_id = None
        if predicted is not None:
            incident = Incident(service_name="payment", type="x", title="x", severity="warning", status="resolved")
            db.add(incident)
            db.flush()
            incident_id = incident.id
            diagnosis = DiagnosisResult(incident_id=incident.id, mode="rules", status="done", duration_ms=1000)
            db.add(diagnosis)
            db.flush()
            for rank, cause in enumerate(predicted, start=1):
                db.add(RootCauseHypothesis(diagnosis_id=diagnosis.id, rank=rank, cause_category=cause, title="t", explanation="e", support_level="moderate", origin="rules"))
        db.add(FaultInjectionRun(batch_id=batch, scenario=scenario, runtime="local", expected_cause=expected, status=status, injected_at=now, detected_at=now + timedelta(seconds=30) if incident_id else None, incident_id=incident_id))
        db.flush()

    experiment("pod_crash", "pod_terminated", "detected", ["pod_terminated"])
    experiment("http_500", "application_error", "detected", ["app_crash", "application_error"])
    experiment("cpu_pressure", "cpu_saturation", "detected", ["app_crash"])
    experiment("packet_loss", "packet_loss", "missed")
    db.add(FaultInjectionRun(batch_id=batch, scenario="control", runtime="local", status="clean", injected_at=now))
    db.add(FaultInjectionRun(batch_id=batch, scenario="control", runtime="local", status="false_positive", injected_at=now))
    db.flush()

    assert sync_scores(db) == 3
    assert sync_scores(db) == 0, "scoring twice must not double-count"
    summary = summarise(db, batch)
    rules = summary["modes"][0]
    assert (rules["top1_correct"], rules["top3_correct"], rules["analysed"]) == (1, 2, 3)
    assert rules["top1_accuracy_all_injected"] == 0.25, "a missed detection counts against accuracy"
    assert (summary["fault_runs"], summary["detected"], summary["missed"]) == (4, 3, 1)
    assert summary["mean_detection_delay_seconds"] == 30.0
    assert (summary["control_runs"], summary["false_positives"], summary["false_positive_rate"]) == (2, 1, 0.5)


def _scored_analysis(db, batch, expected, report, cited=()):
    """A finished combined analysis of one experiment, with these chunks cited by the model."""
    incident = Incident(service_name="payment", type="x", title="x", severity="warning", status="resolved")
    db.add(incident)
    db.flush()
    diagnosis = DiagnosisResult(incident_id=incident.id, mode="combined", model_name="m", prompt_version="v3-rules-rank", status="done", duration_ms=1000, validator_report=report)
    db.add(diagnosis)
    db.flush()
    hypothesis = RootCauseHypothesis(diagnosis_id=diagnosis.id, rank=1, cause_category=expected, title="t", explanation="e", support_level="moderate", origin="combined")
    db.add(hypothesis)
    db.flush()
    for chunk in cited:
        db.add(HypothesisCitation(hypothesis_id=hypothesis.id, chunk_id=chunk.id, relation="references"))
    now = datetime.now(UTC)
    db.add(FaultInjectionRun(batch_id=batch, scenario=expected, runtime="local", expected_cause=expected, status="detected", injected_at=now, detected_at=now, incident_id=incident.id))
    db.flush()


def _guide_chunk(db, source, heading):
    document = KnowledgeDocument(title=source, source=f"data/documentation/{source}", kind="documentation", license="project-authored", sha256=f"{source}{heading}".ljust(64, "0")[:64])
    db.add(document)
    db.flush()
    chunk = KnowledgeChunk(document_id=document.id, position=0, heading=heading, text="t")
    db.add(chunk)
    db.flush()
    return chunk


def test_retrieval_and_citations_are_scored_separately(db):
    batch = uuid.uuid4()
    oom = _guide_chunk(db, "oomkilled.md", "What it means")
    network = _guide_chunk(db, "network-latency-and-loss.md", "Latency")

    def found(source, heading="What it means"):
        return {"source": f"data/documentation/{source}", "heading": heading}

    # Right guide found first and cited: both good.
    _scored_analysis(db, batch, "memory_exhaustion", {"retrieved": [found("oomkilled.md")], "evidence_citations": 3, "removed_citations": [], "rejected_documents": []}, [oom])
    # Right guide found second, but the model cited another one and invented a third: retrieval fine, citations poor.
    _scored_analysis(db, batch, "cpu_saturation", {"retrieved": [found("oomkilled.md"), found("cpu-saturation.md")], "evidence_citations": 1, "removed_citations": ["E9", "D7"], "rejected_documents": [{"citation": "D7", "reason": "x"}]}, [oom])
    # Right guide but wrong section retrieved, and the model cited nothing.
    _scored_analysis(db, batch, "packet_loss", {"retrieved": [found("network-latency-and-loss.md", "Latency")], "evidence_citations": 2, "removed_citations": []})
    # Retrieval failed, and the model cited a guide that is right for a different cause.
    _scored_analysis(db, batch, "db_unavailable", {"retrieved": [], "evidence_citations": 1, "removed_citations": []}, [network])
    assert sync_scores(db) == 4

    mode = summarise(db, batch)["modes"][0]
    retrieval, citations = mode["retrieval"], mode["citations"]
    assert (retrieval["scored"], retrieval["document_at_1"], retrieval["document_at_3"], retrieval["section_at_3"]) == (4, 2, 3, 2)
    assert retrieval["mean_reciprocal_rank"] == 0.625
    assert (citations["documents_cited"], citations["documents_valid"], citations["documents_relevant"]) == (4, 3, 1)
    assert (citations["document_citation_validity"], citations["document_citation_accuracy"], citations["document_citation_coverage"]) == (0.75, 0.25, 0.75)
    assert (citations["evidence_cited"], citations["evidence_valid"]) == (8, 7)
    assert citations["documents_fit_claim"] == 1 and citations["citation_fits_claim"] == 0.25


def test_right_guide_cited_for_the_wrong_cause_does_not_fit_the_claim(db):
    """Real result: the model cited an HTTP 500 guide for memory_exhaustion on an HTTP 500 incident."""
    batch = uuid.uuid4()
    guide = _guide_chunk(db, "http-500-errors.md", "Resolution")
    _scored_analysis(db, batch, "application_error", {"retrieved": [{"source": guide.document.source, "heading": "Resolution"}], "evidence_citations": 1, "removed_citations": []}, [guide])
    hypothesis = db.query(RootCauseHypothesis).one()
    hypothesis.cause_category = "memory_exhaustion"
    db.flush()
    sync_scores(db)
    citations = summarise(db, batch)["modes"][0]["citations"]
    assert citations["documents_relevant"] == 1, "it is the right guide for the incident"
    assert citations["documents_fit_claim"] == 0, "but not for what the model used it to support"


def test_citations_rejected_at_the_cause_check_are_valid_but_not_kept(db):
    batch = uuid.uuid4()
    guide = _guide_chunk(db, "oomkilled.md", "What it means")
    report = {"retrieved": [{"source": guide.document.source, "heading": "What it means"}], "evidence_citations": 1, "removed_citations": ["D2", "D3"],
              "rejected_documents": [{"citation": "D2", "reason": REJECTED_FOR_CAUSE, "cause": "memory_exhaustion"}, {"citation": "D3", "reason": "not retrieved for this analysis"}]}
    _scored_analysis(db, batch, "memory_exhaustion", report, [guide])
    sync_scores(db)
    citations = summarise(db, batch)["modes"][0]["citations"]
    assert (citations["documents_cited"], citations["documents_valid"], citations["documents_kept"], citations["rejected_for_cause"]) == (3, 2, 1, 1)
    assert citations["kept_citation_fits_claim"] == 1.0 and citations["citation_fits_claim"] == 0.333


def test_rag_evaluation_refuses_to_run_on_the_demonstration_database():
    import os
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_rag.py"
    environment = {k: v for k, v in os.environ.items() if k != "RAG_SANDBOX"}
    done = subprocess.run([sys.executable, str(script), "--retrieval-only"], env=environment, capture_output=True, text=True, timeout=60)
    assert done.returncode != 0 and "Refusing to run" in done.stderr


def test_results_saved_before_this_scoring_are_still_scored_for_retrieval(db):
    batch = uuid.uuid4()
    _scored_analysis(db, batch, "memory_exhaustion", {"retrieved": [{"source": "data/documentation/oomkilled.md", "heading": "x"}], "removed_citations": ["D4"]})
    sync_scores(db)
    mode = summarise(db, batch)["modes"][0]
    assert mode["retrieval"]["document_at_1"] == 1
    assert mode["citations"]["documents_cited"] == 1 and mode["citations"]["documents_valid"] == 0
    assert mode["citations"]["evidence_citation_validity"] is None, "the old rows didn't record this"


def test_modes_without_retrieval_have_no_retrieval_score(db):
    batch = uuid.uuid4()
    incident = Incident(service_name="payment", type="x", title="x", severity="warning", status="resolved")
    db.add(incident)
    db.flush()
    db.add(DiagnosisResult(incident_id=incident.id, mode="rules", status="done", duration_ms=1))
    now = datetime.now(UTC)
    db.add(FaultInjectionRun(batch_id=batch, scenario="x", runtime="local", expected_cause="app_crash", status="detected", injected_at=now, detected_at=now, incident_id=incident.id))
    db.flush()
    sync_scores(db)
    mode = summarise(db, batch)["modes"][0]
    assert mode["retrieval"] is None and mode["citations"] is None


def _analysis_with_guides(db, incident, chunks, origin="rules", cited=()):
    diagnosis = DiagnosisResult(
        incident_id=incident.id, mode="combined", status="done",
        validator_report={"retrieved": [{"chunk_id": c.id, "title": c.document.title, "source": c.document.source, "heading": c.heading, "score": 0.5} for c in chunks]},
    )
    db.add(diagnosis)
    db.flush()
    hypothesis = RootCauseHypothesis(diagnosis_id=diagnosis.id, rank=1, cause_category="db_unavailable", title="t", explanation="e", support_level="strong", origin=origin)
    db.add(hypothesis)
    db.flush()
    for chunk in cited:
        db.add(HypothesisCitation(hypothesis_id=hypothesis.id, chunk_id=chunk.id, relation="references"))
    db.commit()
    return diagnosis


def _related(client, headers, diagnosis):
    response = client.get(f"{API}/diagnoses/{diagnosis.id}", headers=headers)
    assert response.status_code == 200
    return response.json()["data"]["related_guide_section"]


def _fit_by_heading(monkeypatch, scores):
    monkeypatch.setattr("app.rag.service.section_fit", lambda cause_text, chunk, embedder=None: scores[chunk.heading])


def test_related_section_is_the_closest_by_similarity_and_ignores_the_models_choice(client, auth_headers, db, incident, monkeypatch):
    far, near = _guide_chunk(db, "a.md", "Far"), _guide_chunk(db, "b.md", "Near")
    _fit_by_heading(monkeypatch, {"Far": 0.5, "Near": 0.7})
    related = _related(client, auth_headers(), _analysis_with_guides(db, incident, [far, near], cited=[far]))
    assert (related["title"], related["heading"], related["chunk_id"]) == ("b.md", "Near", near.id)


def test_no_related_section_when_nothing_is_close_enough(client, auth_headers, db, incident, monkeypatch):
    _fit_by_heading(monkeypatch, {"Far": 0.2})
    assert _related(client, auth_headers(), _analysis_with_guides(db, incident, [_guide_chunk(db, "a.md", "Far")])) is None


def test_no_related_section_beside_a_cause_only_the_model_suggested(client, auth_headers, db, incident, monkeypatch):
    _fit_by_heading(monkeypatch, {"Near": 0.9})
    assert _related(client, auth_headers(), _analysis_with_guides(db, incident, [_guide_chunk(db, "a.md", "Near")], origin="llm")) is None


def test_quarantined_document_is_never_the_related_section(client, auth_headers, db, incident, monkeypatch):
    chunk = _guide_chunk(db, "a.md", "Near")
    chunk.document.status = "quarantined"
    _fit_by_heading(monkeypatch, {"Near": 0.9})
    assert _related(client, auth_headers(), _analysis_with_guides(db, incident, [chunk])) is None


def test_analysis_still_opens_when_the_section_cannot_be_chosen(client, auth_headers, db, incident, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("embedding model missing")

    monkeypatch.setattr("app.rag.service.section_fit", broken)
    assert _related(client, auth_headers(), _analysis_with_guides(db, incident, [_guide_chunk(db, "a.md", "Near")])) is None


def test_every_cause_has_a_guide_that_exists():
    from pathlib import Path

    from app.diagnosis.taxonomy import CAUSES
    from app.services.evaluation import RELEVANT_DOCUMENTS

    folder = Path(__file__).resolve().parents[2] / "data" / "documentation"
    assert set(RELEVANT_DOCUMENTS) == set(CAUSES)
    for source, sections in RELEVANT_DOCUMENTS.values():
        text = (folder / source).read_text(encoding="utf-8")
        assert all(f"## {section}" in text for section in sections or []), source


def test_summary_with_no_experiments_reports_nothing_rather_than_inventing(db):
    summary = summarise(db)
    assert summary["modes"] == [] and summary["false_positive_rate"] is None and summary["mean_detection_delay_seconds"] is None
