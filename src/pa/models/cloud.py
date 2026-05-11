from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Optional

from pydantic import BaseModel

from pa.models.base import ModelRequest, ModelResponse


class CloudModelConfig(BaseModel):
    provider: str
    model: str
    base_url: Optional[str] = None
    api_key_env: Optional[str] = None
    enabled: bool = False
    timeout_seconds: int = 60


class CloudModelProvider:
    """OpenAI-compatible chat/completions adapter, disabled unless configured."""

    name: str
    model: str

    def __init__(self, config: CloudModelConfig):
        self.config = config
        self.name = config.provider
        self.model = config.model

    def generate(self, request: ModelRequest) -> ModelResponse:
        if not self.config.enabled:
            raise RuntimeError("Cloud model adapters are disabled by default.")
        if not self.config.base_url:
            raise RuntimeError("Cloud model base_url is required when enabled.")
        api_key = os.environ.get(self.config.api_key_env or "")
        if self.config.api_key_env and not api_key:
            raise RuntimeError(f"Missing API key environment variable: {self.config.api_key_env}")
        payload = {
            "model": self.config.model,
            "messages": [message.model_dump() for message in request.messages],
            "temperature": request.temperature,
        }
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        url = self.config.base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        http_request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(http_request, timeout=self.config.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise RuntimeError("Cloud model authentication failed.") from exc
            raise RuntimeError(f"Cloud model request failed with HTTP {exc.code}.") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Cloud model request failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError("Cloud model request timed out.") from exc
        content = raw.get("choices", [{}])[0].get("message", {}).get("content", "")
        return ModelResponse(content=content, provider=self.name, model=self.model, raw=raw)
