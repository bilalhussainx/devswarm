from __future__ import annotations

import asyncio
import os
import re
import shlex
import shutil
import time
from pathlib import Path


class TerminalServer:
    """Allowlisted command execution, started in a target repository.

    Commands run without a shell, one at a time, so the allowlist applies to
    everything that is started here. This is a guardrail, not a sandbox: allowed
    programs such as python, node and npm can still run any code. Use a container
    for repositories or prompts you don't trust.
    """

    ALLOWED_COMMANDS = {
        "npm", "npx", "node", "git", "cat", "ls", "find", "grep", "echo",
        "mkdir", "cp", "mv", "python", "python3", "pytest", "jest", "tsc",
        "eslint", "prettier",
    }

    # Characters that make up shell operators such as ;  &&  |  >  and (
    SHELL_OPERATORS = frozenset("();<>|&")

    # Windows runs .cmd and .bat files (npm, npx) through cmd.exe, which would
    # interpret these inside an argument.
    CMD_SPECIAL = frozenset('&|<>^%!"\r\n')

    BLOCKED_PATTERNS = [
        r"\brm\s+-rf\s+/",     # rm -rf /
        r"\bsudo\b",
        r"\bcurl\b",
        r"\bwget\b",
        r"\bchmod\b",
        r"\bchown\b",
        r"\bkill\b",
        r"\bkillall\b",
        r"\bshutdown\b",
        r"\breboot\b",
        r"\bmkfs\b",
        r"\bdd\b",
        r"\bformat\b",
        r">\s*/dev/",
        r"\|.*\bsh\b",
        r"\|.*\bbash\b",
    ]

    def __init__(self, repo_path: str) -> None:
        self._root = Path(repo_path).resolve()

    # ── Security checks ─────────────────────────────────────────────────

    def _validate_command(self, command: str) -> list[str]:
        """Return the command as an argument list, or raise if it isn't allowed."""
        # Check blocked patterns first
        for pattern in self.BLOCKED_PATTERNS:
            if re.search(pattern, command):
                raise PermissionError(
                    f"Command blocked by security policy: matches '{pattern}'"
                )

        tokens = self._tokenize(command)
        if not tokens:
            raise ValueError("Empty command")

        if any(set(token) <= self.SHELL_OPERATORS for token in tokens if token):
            raise PermissionError(
                "Shell operators (; && | > and similar) are not supported. "
                "Run one command at a time and use cwd to change directory."
            )

        # A path could point at a file that only borrows an allowed name
        base_cmd = tokens[0].lower()
        if "/" in base_cmd or "\\" in base_cmd:
            raise PermissionError(
                f"Use a command name, not a path: '{tokens[0]}'"
            )

        # Strip .exe/.cmd suffix on Windows
        for suffix in (".exe", ".cmd", ".bat"):
            if base_cmd.endswith(suffix):
                base_cmd = base_cmd[: -len(suffix)]

        if base_cmd not in self.ALLOWED_COMMANDS:
            raise PermissionError(
                f"Command '{base_cmd}' is not in the allowed list. "
                f"Allowed: {', '.join(sorted(self.ALLOWED_COMMANDS))}"
            )
        return tokens

    @staticmethod
    def _tokenize(command: str) -> list[str]:
        """Split like a shell would, with unquoted operators as separate tokens."""
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        if os.name == "nt":
            lexer.escape = ""  # keep backslashes in Windows paths
        return list(lexer)

    def _resolve_program(self, args: list[str]) -> list[str]:
        """Find the program on PATH, which also finds npm.cmd on Windows."""
        program = shutil.which(args[0])
        if program is None:
            raise ValueError(f"Command '{args[0]}' is not installed")
        if program.lower().endswith((".cmd", ".bat")) and any(
            self.CMD_SPECIAL & set(arg) for arg in args[1:]
        ):
            raise PermissionError(
                f"Arguments to '{args[0]}' contain characters that cmd.exe would interpret"
            )
        return [program, *args[1:]]

    def _resolve_cwd(self, cwd: str | None) -> str:
        """Resolve working directory, ensuring it stays within repo."""
        if cwd is None:
            return str(self._root)
        resolved = (self._root / cwd).resolve()
        if not resolved.is_relative_to(self._root):
            raise PermissionError(
                f"Working directory '{cwd}' resolves outside the target repo"
            )
        return str(resolved)

    # ── 1. run_command ──────────────────────────────────────────────────

    async def run_command(
        self,
        command: str,
        cwd: str | None = None,
        timeout: int = 30,
    ) -> dict:
        """Execute one command in the target repo, without a shell.

        Returns {stdout, stderr, exit_code, duration_ms}.
        """
        args = self._resolve_program(self._validate_command(command))
        work_dir = self._resolve_cwd(cwd)

        start = time.monotonic()
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                cwd=work_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            elapsed = int((time.monotonic() - start) * 1000)
            return {
                "stdout": "",
                "stderr": f"Command timed out after {timeout}s",
                "exit_code": -1,
                "duration_ms": elapsed,
            }
        except Exception as e:
            elapsed = int((time.monotonic() - start) * 1000)
            return {
                "stdout": "",
                "stderr": str(e),
                "exit_code": -1,
                "duration_ms": elapsed,
            }

        elapsed = int((time.monotonic() - start) * 1000)
        return {
            "stdout": stdout_bytes.decode("utf-8", errors="replace").strip(),
            "stderr": stderr_bytes.decode("utf-8", errors="replace").strip(),
            "exit_code": proc.returncode,
            "duration_ms": elapsed,
        }

    # ── 2. run_tests ────────────────────────────────────────────────────

    async def run_tests(
        self,
        test_command: str = "npm test",
        test_file: str | None = None,
    ) -> dict:
        """Run tests and parse results into structured output.

        Returns {passed, failed, total, output, duration_ms, coverage}.
        """
        cmd = test_command
        if test_file:
            cmd = f"{cmd} -- {test_file}"

        result = await self.run_command(cmd, timeout=120)
        output = result["stdout"] + "\n" + result["stderr"]

        passed, failed, total = self._parse_test_output(output)

        return {
            "passed": passed,
            "failed": failed,
            "total": total,
            "output": output,
            "duration_ms": result["duration_ms"],
            "exit_code": result["exit_code"],
            "coverage": self._parse_coverage(output),
        }

    def _parse_test_output(self, output: str) -> tuple[int, int, int]:
        """Try to parse Jest or pytest output for pass/fail counts."""
        # Jest pattern: "Tests:  2 passed, 1 failed, 3 total"
        jest_match = re.search(
            r"Tests:\s+(?:(\d+)\s+passed)?[,\s]*(?:(\d+)\s+failed)?[,\s]*(\d+)\s+total",
            output,
        )
        if jest_match:
            passed = int(jest_match.group(1) or 0)
            failed = int(jest_match.group(2) or 0)
            total = int(jest_match.group(3) or 0)
            return passed, failed, total

        # Pytest pattern: "2 passed, 1 failed" or "3 passed"
        pytest_match = re.search(
            r"(\d+)\s+passed(?:.*?(\d+)\s+failed)?",
            output,
        )
        if pytest_match:
            passed = int(pytest_match.group(1))
            failed = int(pytest_match.group(2) or 0)
            return passed, failed, passed + failed

        return 0, 0, 0

    def _parse_coverage(self, output: str) -> dict | None:
        """Try to extract coverage percentage from output."""
        # Jest coverage: "All files  |  85.71 |  80.00 |  100  |  85.71"
        cov_match = re.search(
            r"All files\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)",
            output,
        )
        if cov_match:
            return {
                "statements": float(cov_match.group(1)),
                "branches": float(cov_match.group(2)),
                "functions": float(cov_match.group(3)),
                "lines": float(cov_match.group(4)),
            }

        # Pytest-cov: "TOTAL    500    85    83%"
        pycov_match = re.search(r"TOTAL\s+\d+\s+\d+\s+(\d+)%", output)
        if pycov_match:
            return {"lines": float(pycov_match.group(1))}

        return None

    # ── 3. install_dependency ───────────────────────────────────────────

    async def install_dependency(
        self,
        package: str,
        dev: bool = False,
    ) -> dict:
        """Install an npm or pip package.

        Returns {success, package, version_installed}.
        """
        # Determine package manager based on what's in the repo
        has_package_json = (self._root / "package.json").exists()
        has_pyproject = (self._root / "pyproject.toml").exists() or (
            self._root / "requirements.txt"
        ).exists()

        if has_package_json:
            dev_flag = " --save-dev" if dev else ""
            cmd = f"npm install {package}{dev_flag}"
        elif has_pyproject:
            cmd = f"pip install {package}"
        else:
            return {
                "success": False,
                "package": package,
                "version_installed": None,
                "error": "No package.json or pyproject.toml found in repo root",
            }

        result = await self.run_command(cmd, timeout=120)

        # Try to extract installed version from output
        version = None
        ver_match = re.search(
            rf"{re.escape(package)}@([\d.]+)", result["stdout"]
        )
        if ver_match:
            version = ver_match.group(1)

        return {
            "success": result["exit_code"] == 0,
            "package": package,
            "version_installed": version,
            "output": result["stdout"] or result["stderr"],
        }
