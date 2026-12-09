"""Library data contracts: the request bodies of the library routes."""

from typing import List

from pydantic import BaseModel, Field


class LibrarySourceEntry(BaseModel):
    """One extra library source with an optional display name."""
    path: str
    name: str = ""


class LibraryPathsRequest(BaseModel):
    """Extra folders or files to scan for agent definitions (absolute or repo-relative)."""
    paths: List[str | LibrarySourceEntry] = Field(default_factory=list)
