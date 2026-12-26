"""LangChain tool wrappers for terminal/command execution."""

from __future__ import annotations

from langchain_core.tools import tool

from config import settings
from mcp.terminal_server import TerminalServer

_server: TerminalServer | None = None


def _get_server() -> TerminalServer:
    global _server
    if _server is None:
        _server = TerminalServer(settings.TARGET_REPO_PATH)
    return _server


@tool
async def run_command(command: str, cwd: str | None = None, timeout: int = 30) -> str:
    """Run one command in the project directory.

    Only allowlisted commands work (npm, node, git, python, pytest, etc.).
    There is no shell: don't use ;, &&, pipes or redirects. Use cwd to change
    directory. stdout and stderr are both returned.

    Args:
        command: The command to run (e.g. "npm run build", "python -m pytest")
        cwd: Working directory relative to project root (default: project root)
        timeout: Max seconds to wait (default 30)
    """
    try:
        result = await _get_server().run_command(command, cwd, timeout)
        output_parts = []
        if result["stdout"]:
            output_parts.append(f"stdout:\n{result['stdout']}")
        if result["stderr"]:
            output_parts.append(f"stderr:\n{result['stderr']}")
        output_parts.append(f"exit_code: {result['exit_code']}")
        output_parts.append(f"duration: {result['duration_ms']}ms")
        return "\n\n".join(output_parts)
    except (PermissionError, ValueError) as e:
        return f"Error: {e}"


@tool
async def run_tests(
    test_command: str = "npm test", test_file: str | None = None
) -> str:
    """Run the project's test suite and get structured results.

    Parses Jest and pytest output to extract pass/fail counts and coverage.

    Args:
        test_command: The test command to run (default "npm test")
        test_file: Optional specific test file to run
    """
    try:
        result = await _get_server().run_tests(test_command, test_file)
        parts = [
            f"Tests: {result['passed']} passed, {result['failed']} failed, {result['total']} total",
            f"Exit code: {result['exit_code']}",
            f"Duration: {result['duration_ms']}ms",
        ]
        if result["coverage"]:
            cov = result["coverage"]
            parts.append(f"Coverage: {cov}")
        parts.append(f"\nFull output:\n{result['output'][:3000]}")
        return "\n".join(parts)
    except (PermissionError, ValueError) as e:
        return f"Error: {e}"


@tool
async def install_dependency(package: str, dev: bool = False) -> str:
    """Install a package dependency in the project.

    Automatically detects npm (package.json) or pip (pyproject.toml/requirements.txt).

    Args:
        package: Package name to install (e.g. "lodash" or "requests")
        dev: If True, install as a dev dependency
    """
    try:
        result = await _get_server().install_dependency(package, dev)
        if result["success"]:
            version = result.get("version_installed") or "unknown"
            return f"Successfully installed {package}@{version}"
        return f"Failed to install {package}: {result.get('output', result.get('error', 'Unknown error'))}"
    except (PermissionError, ValueError) as e:
        return f"Error: {e}"
