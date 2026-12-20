import math
from typing import Any, Generic, List, Sequence, TypeVar

from fastapi import Query
from pydantic import BaseModel

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 500

T = TypeVar("T")


class PageParams(BaseModel):
    page: int
    limit: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.limit


def page_params(
        page: int = Query(1, ge=1, description="1-based page number."),
        limit: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE, description="Items per page."),
) -> PageParams:
    """FastAPI dependency that validates and bundles pagination query parameters."""
    return PageParams(page=page, limit=limit)


class Page(BaseModel, Generic[T]):
    items: List[T]
    total: int
    page: int
    limit: int
    pages: int

    @classmethod
    def build(cls, items: Sequence[Any], total: int, params: PageParams) -> "Page[T]":
        return cls(
            items=list(items),
            total=total,
            page=params.page,
            limit=params.limit,
            pages=math.ceil(total / params.limit),
        )
