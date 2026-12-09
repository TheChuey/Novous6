"""Editor data contracts: what the workspace file service returns."""

from typing import TypedDict


class FileContent(TypedDict):
    """read_file_content: a file's text (GET /api/file/read returns this)."""
    path: str
    content: str


class FileWritten(TypedDict):
    """write_file_content: the file written and its size in UTF-8 bytes."""
    path: str
    bytes_written: int


class PathDeleted(TypedDict):
    path: str
    deleted: bool


class PathCreated(TypedDict):
    """create_path: ``created`` is the kind made, "file" or "directory"."""
    path: str
    created: str


class TreeNode(TypedDict, total=False):
    """get_directory_tree: one file or folder; folders carry their children."""
    name: str
    type: str
    path: str
    children: list["TreeNode"]
