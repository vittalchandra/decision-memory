"""Typed HTTP client for the Decision Memory FastAPI backend."""

from __future__ import annotations

import os
from typing import Any

import httpx

DEFAULT_API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")


class APIClientError(RuntimeError):
    """Raised when the FastAPI backend returns an error or is unreachable."""


class DecisionMemoryClient:
    def __init__(self, base_url: str | None = None, timeout: float = 60.0) -> None:
        self.base_url = (base_url or DEFAULT_API_BASE).rstrip("/")
        self.timeout = timeout

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.request(method, url, **kwargs)
        except httpx.RequestError as exc:
            raise APIClientError(
                f"Cannot reach FastAPI backend at {self.base_url}: {exc}"
            ) from exc
        if resp.status_code >= 400:
            detail = resp.text[:400]
            try:
                detail = resp.json().get("detail", detail)
            except Exception:
                pass
            raise APIClientError(f"API error ({resp.status_code}): {detail}")
        return resp.json()

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def analytics(self) -> dict[str, Any]:
        return self._request("GET", "/api/analytics")

    def list_projects(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/projects")

    def list_documents(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/documents")

    def upload_document(
        self, filename: str, content: bytes, content_type: str, project: str | None = None, auto_extract: bool = True
    ) -> dict[str, Any]:
        files = {"file": (filename, content, content_type or "application/octet-stream")}
        data = {"auto_extract": str(auto_extract).lower()}
        if project:
            data["project"] = project
        return self._request("POST", "/api/documents/upload", files=files, data=data)

    def reprocess_document(self, doc_id: int) -> dict[str, Any]:
        return self._request("POST", f"/api/documents/{doc_id}/reprocess")

    def delete_document(self, doc_id: int) -> dict[str, Any]:
        return self._request("DELETE", f"/api/documents/{doc_id}")

    def list_decisions(self, **params: Any) -> list[dict[str, Any]]:
        clean = {k: v for k, v in params.items() if v not in (None, "", "All")}
        return self._request("GET", "/api/decisions", params=clean)

    def get_decision(self, identifier: str | int) -> dict[str, Any]:
        return self._request("GET", f"/api/decisions/{identifier}")

    def update_decision(self, decision_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/api/decisions/{decision_id}", json=payload)

    def get_archaeology(self, identifier: str | int) -> dict[str, Any]:
        return self._request("GET", f"/api/decisions/{identifier}/archaeology")

    def get_graph(self, project: str | None = None) -> dict[str, Any]:
        params = {"project": project} if project and project != "All" else {}
        return self._request("GET", "/api/graph", params=params)

    def list_relationships(self, decision_id: int | None = None) -> list[dict[str, Any]]:
        params = {"decision_id": decision_id} if decision_id else {}
        return self._request("GET", "/api/relationships", params=params)

    def verify_relationship(self, rel_id: int, verified: bool = True, comment: str = "") -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/relationships/{rel_id}/verify",
            params={"verified": str(verified).lower(), "comment": comment},
        )

    def discover_unverified_links(self) -> list[dict[str, Any]]:
        return self._request("POST", "/api/relationships/discover-unverified")

    def list_drift_alerts(self, status: str | None = None, project: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, str] = {}
        if status and status != "All":
            params["status"] = status
        if project and project != "All":
            params["project"] = project
        return self._request("GET", "/api/drift", params=params)

    def scan_drift(self) -> dict[str, Any]:
        return self._request("POST", "/api/drift/scan")

    def review_drift(self, alert_id: int, status: str, comment: str = "") -> dict[str, Any]:
        return self._request(
            "POST", f"/api/drift/{alert_id}/review", json={"status": status, "comment": comment}
        )

    def get_counterfactual(self, identifier: str | int) -> dict[str, Any]:
        return self._request("GET", f"/api/decisions/{identifier}/counterfactual")

    def explore_counterfactual(
        self, decision_id: int, hypothetical_alternative: str, scenario_note: str | None = None
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/counterfactual/explore",
            json={
                "decision_id": decision_id,
                "hypothetical_alternative": hypothetical_alternative,
                "scenario_note": scenario_note or None,
            },
        )

    def chat(
        self,
        question: str,
        project: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        top_k: int = 6,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"question": question, "top_k": top_k}
        if project and project != "All":
            payload["project"] = project
        if date_from:
            payload["date_from"] = date_from
        if date_to:
            payload["date_to"] = date_to
        return self._request("POST", "/api/chat", json=payload)

    def submit_feedback(self, entity_type: str, entity_id: int, feedback_type: str, comment: str = "") -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/feedback",
            json={
                "entity_type": entity_type,
                "entity_id": entity_id,
                "feedback_type": feedback_type,
                "comment": comment,
            },
        )

    # ---------------- Document Intelligence Platform Extensions ----------------

    def summarize_document(self, document_id: int, mode: str = "all") -> dict[str, Any]:
        return self._request("GET", f"/api/intelligence/summarize/{document_id}", params={"mode": mode})

    def semantic_search(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/intelligence/search", json=payload)

    def compare_documents(self, document_ids: list[int], focus_query: str | None = None) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/intelligence/compare",
            json={"document_ids": document_ids, "focus_query": focus_query or None},
        )

    def scan_conflicts(
        self,
        project: str | None = None,
        document_ids: list[int] | None = None,
        min_confidence: float = 0.5,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"min_confidence": min_confidence}
        if project and project != "All":
            payload["project"] = project
        if document_ids:
            payload["document_ids"] = document_ids
        return self._request("POST", "/api/intelligence/conflicts", json=payload)

    def conversational_qa(
        self,
        question: str,
        history: list[dict[str, str]] | None = None,
        project: str | None = None,
        document_ids: list[int] | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        top_k: int = 6,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "question": question,
            "history": history or [],
            "top_k": top_k,
        }
        if project and project != "All":
            payload["project"] = project
        if document_ids:
            payload["document_ids"] = document_ids
        if date_from:
            payload["date_from"] = date_from
        if date_to:
            payload["date_to"] = date_to
        return self._request("POST", "/api/intelligence/qa", json=payload)
