"""Model and tool gateways with a deliberately narrow, auditable authority boundary."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from opentelemetry import trace
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from recall_radar_api.auth.service import AuthContext, DomainError
from recall_radar_api.config import Settings
from recall_radar_api.db.models import AuditEvent, Incident
from recall_radar_api.db.tenant import set_tenant_context

MODEL_ALIASES = {
    "recall-extraction": "generation",
    "recall-reasoning": "generation",
    "recall-drafting": "generation",
    "recall-embedding": "embedding",
}
CONTINUITY_WARNING = (
    "Continuity mode: this output was produced by a local model and requires human verification."
)


class ModelGateway(Protocol):
    def model_for(self, alias: str) -> str: ...

    async def generate(self, alias: str, prompt: str) -> str: ...

    async def embed(self, text: str) -> list[float]: ...


def deterministic_embedding(text: str) -> list[float]:
    """Stable 384-dimension test double; it never downloads or calls a model."""
    vector = [0.0] * 384
    for token in re.findall(r"[a-z0-9]+", text.casefold()):
        vector[int(hashlib.sha256(token.encode()).hexdigest(), 16) % len(vector)] += 1
    norm = math.sqrt(sum(item * item for item in vector)) or 1
    return [item / norm for item in vector]


@dataclass(frozen=True)
class DeterministicModelGateway:
    settings: Settings

    def model_for(self, alias: str) -> str:
        if alias not in MODEL_ALIASES:
            raise ValueError(f"Unknown model alias: {alias}")
        return "deterministic-test-double"

    async def generate(self, alias: str, prompt: str) -> str:
        self.model_for(alias)
        return "Deterministic draft only; human verification is required."

    async def embed(self, text: str) -> list[float]:
        return deterministic_embedding(text)


@dataclass(frozen=True)
class LiteLLMOllamaGateway:
    """Optional local-only runtime gateway. It is not selected in CI by default."""

    settings: Settings

    def model_for(self, alias: str) -> str:
        kind = MODEL_ALIASES.get(alias)
        if kind is None:
            raise ValueError(f"Unknown model alias: {alias}")
        return self.settings.ai_embedding_model if kind == "embedding" else self.settings.ai_ollama_model

    async def generate(self, alias: str, prompt: str) -> str:
        if MODEL_ALIASES.get(alias) != "generation":
            raise ValueError(f"{alias} is not a generation alias")
        from litellm import acompletion

        with trace.get_tracer(__name__).start_as_current_span("ai.generate") as span:
            span.set_attribute("ai.alias", alias)
            span.set_attribute("ai.model", self.model_for(alias))
            response = await acompletion(
                model=self.model_for(alias),
                api_base=self.settings.ai_ollama_api_base,
                timeout=self.settings.ai_gateway_timeout_seconds,
                temperature=0,
                messages=[{"role": "user", "content": prompt}],
                extra_body={"think": False, "options": {"num_ctx": self.settings.ai_ollama_num_ctx}},
            )
        content = response.choices[0].message.content
        if not isinstance(content, str):
            raise RuntimeError("Ollama returned no textual response")
        return content

    async def embed(self, text: str) -> list[float]:
        from litellm import aembedding

        with trace.get_tracer(__name__).start_as_current_span("ai.embed") as span:
            span.set_attribute("ai.alias", "recall-embedding")
            span.set_attribute("ai.model", self.model_for("recall-embedding"))
            response = await aembedding(
                model=self.model_for("recall-embedding"),
                api_base=self.settings.ai_ollama_api_base,
                timeout=self.settings.ai_gateway_timeout_seconds,
                input=[text],
            )
        values = response.data[0]["embedding"]
        if not isinstance(values, list) or not all(isinstance(value, (float, int)) for value in values):
            raise RuntimeError("Ollama returned an invalid embedding")
        return [float(value) for value in values]


def build_model_gateway(settings: Settings) -> ModelGateway:
    """CI is deterministic; local model execution must be explicitly enabled."""
    if settings.ai_enable_real_model:
        return LiteLLMOllamaGateway(settings)
    return DeterministicModelGateway(settings)


class AIToolGateway:
    """The only path an AI workflow may use to request a deterministic tool."""

    _allowed_tools = frozenset({"traceability.run"})

    def __init__(self, *, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = session_factory

    async def authorize(
        self,
        *,
        context: AuthContext,
        incident_id: UUID,
        tool_name: str,
        request_id: str,
    ) -> None:
        denial_reason: str | None = None
        async with self._sessions() as session, session.begin():
            await set_tenant_context(session, context.organization_id)
            if tool_name not in self._allowed_tools:
                denial_reason = "tool_not_allowlisted"
            elif not context.allows("traceability:read"):
                denial_reason = "permission_denied"
            else:
                incident = await session.scalar(select(Incident).where(Incident.id == incident_id))
                # RLS intentionally makes a cross-tenant ID indistinguishable from an absent ID.
                if incident is None:
                    denial_reason = "tenant_scope_denied"
                elif incident.state != "investigating":
                    denial_reason = "incident_state_denied"
            if denial_reason is not None:
                self._audit_denial(
                    session, context, tool_name, incident_id, request_id, denial_reason
                )
        if denial_reason is not None:
            raise DomainError(403, "ai_tool_denied", "This AI tool call is not permitted.")

    @staticmethod
    def _audit_denial(
        session: AsyncSession,
        context: AuthContext,
        tool_name: str,
        incident_id: UUID,
        request_id: str,
        reason: str,
    ) -> None:
        session.add(
            AuditEvent(
                organization_id=context.organization_id,
                actor_user_id=context.user_id,
                event_type="ai.tool_denied",
                outcome="denied",
                target_type="ai_tool",
                target_id=tool_name,
                request_id=request_id,
                metadata_json={"reason": reason, "incident_id": str(incident_id)},
            )
        )
