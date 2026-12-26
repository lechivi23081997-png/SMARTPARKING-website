"""Refund request endpoints (/api/v1/refunds)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, require_roles
from app.core.database import get_db
from app.schemas.billing import RefundCreateRequest, RefundResponse
from app.services.refund_service import RefundService

router = APIRouter(prefix="/refunds", tags=["refunds"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=RefundResponse)
def create_refund_request(
    body: RefundCreateRequest,
    ctx: TokenContext = Depends(require_roles("user", "admin")),
    db: Session = Depends(get_db),
) -> RefundResponse:
    refund = RefundService().create_refund(
        db,
        payment_id=body.payment_id,
        amount_vnd=body.amount_vnd,
        reason=body.reason,
        actor_account_id=ctx.account.id,
        actor_role=ctx.role,
    )
    return RefundResponse.model_validate(refund)
