"""CodeBuilder doorway: the code-running engine's public API. It has no HTTP routes.

Novous5 has no Code Builder page; squads still run code through this component:

Public API (for other components):
    execute_python_code(req)   run Python in an isolated child process -> CodeExecutionResult
                               (the run_python_code tool, the code squad, skill commands)
    CodeExecutionRequest, CodeExecutionResult, DiagnosticItem
"""

from codebuilder.logic_codebuilder import execute_python_code
from codebuilder.schemas_codebuilder import CodeExecutionRequest, CodeExecutionResult, DiagnosticItem

__all__ = ["CodeExecutionRequest", "CodeExecutionResult", "DiagnosticItem", "execute_python_code"]
