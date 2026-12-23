"""Transaction-scoped PostgreSQL tenant context helpers."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def set_tenant_context(session: AsyncSession, organization_id: UUID) -> None:
    """Set the only tenant identity consulted by PostgreSQL RLS policies.

    ``SET LOCAL`` confines the value to the current database transaction, so a
    pooled connection cannot accidentally retain a previous tenant's context.
    """

    await session.execute(
        text("SELECT set_config('app.organization_id', :organization_id, true)"),
        {"organization_id": str(organization_id)},
    )
