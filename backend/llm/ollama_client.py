"""Small client for the local Ollama chat and model-list endpoints."""

from dataclasses import dataclass
import ipaddress
import json
import os
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

from dotenv import load_dotenv


class OllamaError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class Ollama:
    url: str
    model: str
    timeout: float

    @classmethod
    def from_env(cls, project):
        load_dotenv(project / ".env")
        address = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        model = os.getenv("OLLAMA_MODEL", "").strip()
        try:
            url = urlsplit(address)
            host = url.hostname or ""
            local = host == "localhost" or ipaddress.ip_address(host).is_loopback
            port = url.port
            if (not local or url.scheme not in ("http", "https") or url.username is not None
                    or url.password is not None or url.path or url.query or url.fragment
                    or (port is not None and not 0 < port <= 65535)):
                raise ValueError
        except ValueError as exc:
            raise OllamaError("Set OLLAMA_URL to a loopback HTTP address such as "
                              "http://127.0.0.1:11434.") from exc
        try:
            timeout = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "12"))
            if not 1 <= timeout <= 60:
                raise ValueError
        except ValueError as exc:
            raise OllamaError("OLLAMA_TIMEOUT_SECONDS must be between 1 and 60.") from exc
        return cls(address, model, timeout)

    def request(self, path, payload=None):
        encoded = json.dumps(payload).encode() if payload is not None else None
        request = Request(self.url + path, data=encoded,
                          headers={"Content-Type": "application/json"})
        opener = build_opener(ProxyHandler({}), NoRedirect())
        try:
            with opener.open(request, timeout=min(self.timeout, 3) if payload is None else self.timeout) as reply:
                result = json.loads(reply.read(1_000_000))
            if not isinstance(result, dict):
                raise ValueError("Expected a response object")
            return result
        except (OSError, ValueError, OverflowError) as exc:
            raise OllamaError(f"Ollama could not complete the local request ({type(exc).__name__}).") from exc

    def available_model(self):
        models = self.request("/api/tags").get("models")
        if not isinstance(models, list):
            raise OllamaError("Ollama returned an unexpected model list.")
        names = [
            item["name"] for item in models
            if isinstance(item, dict) and isinstance(item.get("name"), str)
            and "cloud" not in item["name"].casefold()
            and not item.get("remote_host") and not item.get("remote_model")
        ]
        if self.model:
            if self.model in names:
                return self.model
            if ":" not in self.model and self.model + ":latest" in names:
                return self.model + ":latest"
            raise OllamaError("The configured model is unavailable locally. Check OLLAMA_MODEL and ollama list.")
        if not names:
            raise OllamaError("Ollama is running. No local model is installed.")
        return sorted(names)[0]

    def chat_json(self, model, instruction, payload, schema):
        result = self.request("/api/chat", {
            "model": model,
            "stream": False,
            "format": schema,
            "options": {"temperature": 0, "num_predict": 180},
            "messages": [
                {"role": "system", "content": instruction},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
        })
        try:
            response = json.loads(result["message"]["content"])
            if not isinstance(response, dict):
                raise ValueError
            return response
        except (KeyError, TypeError, ValueError) as exc:
            raise OllamaError("The model did not return the expected JSON object.") from exc
