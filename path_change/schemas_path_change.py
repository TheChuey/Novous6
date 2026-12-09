"""Path-change data shapes: the keys of path_change/paths.json."""

from typing import TypedDict


class FileManagerRoot(TypedDict):
    """One folder the File Manager and the agents' file tools may use."""

    name: str
    path: str


class PathsFile(TypedDict, total=False):
    """path_change/paths.json. Every key is optional; a missing or empty one means the default."""

    sandbox_root: str                          # code_sandbox: folder of the sandbox venv
    file_manager_roots: list[FileManagerRoot]  # file_manager / editor: written by the Files tab
    active_file_manager_root: str              # file_manager: the selected root
    file_manager_root: str                     # file_manager: older name of the selected root
    rag_folder: str                            # ragMemory: the RAG-Memory app folder
    rag_home: str                              # ragMemory: its data (database) folder; empty = rag_folder
