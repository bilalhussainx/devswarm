import pytest

from mcp.filesystem_server import FilesystemServer
from mcp.terminal_server import TerminalServer


@pytest.fixture
def server(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (tmp_path / "repo-other").mkdir()
    return TerminalServer(str(repo))


@pytest.mark.parametrize(
    "command",
    [
        "echo ok; whoami",
        "echo ok;whoami",
        "echo ok && whoami",
        "echo ok || whoami",
        "echo ok | tee out.txt",
        "echo ok & whoami",
        "echo ok > out.txt",
    ],
)
async def test_shell_operators_are_rejected(server, command):
    with pytest.raises(PermissionError, match="Shell operators"):
        await server.run_command(command)


@pytest.mark.parametrize("command", ["echo $(whoami)", "echo `whoami`", "echo $HOME", "echo ok\nwhoami"])
async def test_nothing_is_expanded_or_run_by_a_shell(server, command):
    try:
        result = await server.run_command(command)
    except PermissionError:
        return
    assert result["stdout"] == " ".join(command.split()[1:])


@pytest.mark.parametrize("command", ["whoami", "./git status", "/tmp/evil/git status", "sudo ls"])
async def test_other_programs_are_rejected(server, command):
    with pytest.raises(PermissionError):
        await server.run_command(command)


async def test_empty_command_is_rejected(server):
    with pytest.raises(ValueError):
        await server.run_command("  ")


async def test_quoted_operators_are_plain_text(server):
    result = await server.run_command('echo "a; b && c"')
    assert result["stdout"] == "a; b && c"
    assert result["exit_code"] == 0


async def test_command_runs_in_requested_directory(server):
    (server._root / "src").mkdir()
    (server._root / "src" / "app.css").touch()
    result = await server.run_command("ls", cwd="src")
    assert result["stdout"] == "app.css"


async def test_batch_file_arguments_are_checked(server, monkeypatch):
    monkeypatch.setattr("mcp.terminal_server.shutil.which", lambda name: rf"C:\nodejs\{name}.cmd")
    with pytest.raises(PermissionError, match="cmd.exe"):
        await server.run_command('npm run "build&whoami"')


async def test_injected_test_file_and_package_are_rejected(server):
    with pytest.raises(PermissionError):
        await server.run_tests("npm test", "a.test.ts; whoami")
    (server._root / "package.json").write_text("{}")
    with pytest.raises(PermissionError):
        await server.install_dependency("lodash; whoami")


@pytest.mark.parametrize("path", ["..", "../repo-other"])
def test_paths_outside_the_repo_are_rejected(server, path):
    with pytest.raises(PermissionError):
        server._resolve_cwd(path)
    with pytest.raises(PermissionError):
        FilesystemServer(str(server._root))._safe_path(path)
