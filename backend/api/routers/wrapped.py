from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session
from core.schemas import YearWrapped
from core.services import wrapped

router = APIRouter(tags=["wrapped"])


@router.get("/wrapped/years")
async def list_wrapped_years(session: AsyncSession = Depends(get_session)) -> list[int]:
    return await wrapped.list_wrapped_years(session)


@router.get("/wrapped/{year}")
async def get_year_wrapped(
    year: Annotated[int, Path(ge=1, le=9998)], session: AsyncSession = Depends(get_session)
) -> YearWrapped:
    return await wrapped.get_year_wrapped(session, year)
