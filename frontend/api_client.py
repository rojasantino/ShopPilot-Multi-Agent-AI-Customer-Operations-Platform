"""Thin typed wrapper around the ShopPilot API. The UI never touches the database directly."""

import os
from typing import Any

import httpx

def normalize_url(url: str) -> str:
    """Accept 'my-api.onrender.com' or 'https://my-api.onrender.com/' alike."""
    url = url.strip().rstrip("/")
    if url and "://" not in url:
        url = ("http://" if url.startswith(("localhost", "127.", "api:")) else "https://") + url
    return url


API_URL = normalize_url(os.getenv("API_URL", "http://localhost:8000"))
API_KEY = os.getenv("API_KEY", "change-me-dev-key")
# Generous read timeout: a sleeping free Render instance takes ~1 minute to wake up.
TIMEOUT = httpx.Timeout(90.0, connect=15.0)


class ApiError(RuntimeError):
    pass


class ShopPilotClient:
    def __init__(self, base_url: str = API_URL, api_key: str = API_KEY) -> None:
        self.base_url = normalize_url(base_url)
        self._http = httpx.Client(
            base_url=self.base_url, headers={"X-API-Key": api_key}, timeout=TIMEOUT
        )

    def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        last: httpx.HTTPError | None = None
        for _ in range(2):  # one retry: covers a restarting worker or a dropped keep-alive
            try:
                response = self._http.request(method, url, **kwargs)
                break
            except httpx.HTTPError as exc:
                last = exc
        else:
            raise ApiError(
                f"Cannot reach the API at {self.base_url} ({type(last).__name__}: {last}). "
                "Check that the API service is running and that API_URL points to it."
            ) from last
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:  # e.g. an HTML error page from a proxy
                detail = response.text[:200]
            if response.status_code == 401:
                detail = f"{detail} - the UI's API_KEY does not match the API's API_KEY"
            raise ApiError(f"API at {self.base_url} returned {response.status_code}: {detail}")
        return response.json()

    def chat(self, customer_id: str, message: str) -> dict:
        return self._request("POST", "/v1/chat", json={"customer_id": customer_id, "message": message})

    def orders(self, customer_id: str) -> list[dict]:
        return self._request("GET", f"/v1/customers/{customer_id}/orders")

    def approvals(self, status: str | None = None) -> list[dict]:
        return self._request("GET", "/v1/approvals", params={"status": status} if status else None)

    def decide(self, approval_id: int, decision: str, decided_by: str, note: str | None) -> dict:
        return self._request(
            "POST", f"/v1/approvals/{approval_id}/decision",
            json={"decision": decision, "decided_by": decided_by, "note": note},
        )

    def knowledge(self, limit: int = 50) -> list[dict]:
        return self._request("GET", "/v1/admin/knowledge", params={"limit": limit})

    def knowledge_search(self, query: str, k: int = 3) -> list[dict]:
        return self._request("POST", "/v1/admin/knowledge/search", json={"query": query, "k": k})

    def eval_routing(self, cases: list[dict] | None = None) -> dict:
        return self._request("POST", "/v1/eval/routing", json={"cases": cases or []})

    def eval_default_cases(self) -> list[dict]:
        return self._request("GET", "/v1/eval/routing/cases")

    def ready(self) -> dict:
        return self._request("GET", "/ready")
