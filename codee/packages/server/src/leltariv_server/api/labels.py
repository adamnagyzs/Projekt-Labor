"""Címkenyomtatás: a kijelölt eszközök vonalkódos címkelapja PDF-ben."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from leltariv_contracts.labels import LabelRequest
from leltariv_infrastructure.db.models import AppUser, Asset
from leltariv_infrastructure.db.session import get_db_session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from leltariv_server.dependencies import require_permission
from leltariv_server.services.label_codes import label_code
from leltariv_server.services.label_pdf import label_sheet_pdf

router = APIRouter(prefix="/api/v1", tags=["labels"])


@router.post(
    "/labels",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
    summary="Vonalkódos címkelap (A4, 3 × 8) a kijelölt eszközökre",
)
def print_labels(
    request: LabelRequest,
    _current_user: AppUser = Depends(require_permission("label")),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    found = session.scalars(select(Asset).where(Asset.id.in_(request.asset_ids))).all()
    by_id = {asset.id: asset for asset in found}
    if any(asset_id not in by_id for asset_id in request.asset_ids):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Egy vagy több eszköz nem található.",
        )

    try:
        # A kód kiadását a label_code dönti el (leltárszám, meglévő vagy új saját kód);
        # az új kódok a végén egyetlen commit-tal kerülnek be.
        pairs = [
            (label_code(session, by_id[asset_id]), by_id[asset_id].name)
            for asset_id in request.asset_ids
        ]
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Közben más is címkét nyomtatott ezekre az eszközökre, próbáld újra.",
        ) from error

    return Response(
        content=label_sheet_pdf(pairs),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="cimkek.pdf"'},
    )
