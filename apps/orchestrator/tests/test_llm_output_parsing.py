"""Parsing the free-form text an LLM returns: JSON plans and file writes."""

from __future__ import annotations

import pytest

from agents.base_agent import BaseAgent


class TestExtractJson:
    def test_reads_a_fenced_json_block(self):
        text = 'Here is the plan:\n```json\n{"subtasks": []}\n```'
        assert BaseAgent._extract_json(text) == {"subtasks": []}

    def test_prefers_the_last_fenced_block(self):
        text = '```json\n{"draft": true}\n```\nRevised:\n```json\n{"final": true}\n```'
        assert BaseAgent._extract_json(text) == {"final": True}

    def test_finds_raw_json_without_fences(self):
        text = 'Thinking... the answer is {"a": {"b": 1}} done'
        assert BaseAgent._extract_json(text) == {"a": {"b": 1}}

    def test_repairs_trailing_commas(self):
        assert BaseAgent._extract_json('```json\n{"a": [1, 2,],}\n```') == {"a": [1, 2]}

    def test_repairs_single_quotes(self):
        assert BaseAgent._extract_json("{'a': 'b'}") == {"a": "b"}

    def test_raises_when_there_is_no_json(self):
        with pytest.raises(ValueError, match="Could not parse JSON"):
            BaseAgent._extract_json("no json here")


class TestExtractFileWrites:
    CODE = "body {\n  background: crimson;\n  margin: 0;\n}"

    def test_path_from_a_file_label(self):
        text = f"File: src/styles/app.css\n```css\n{self.CODE}\n```"
        assert BaseAgent._extract_file_writes_from_text(text) == [
            {"path": "src/styles/app.css", "content": self.CODE}
        ]

    def test_path_from_backticks_before_the_block(self):
        text = f"I'll modify `src/App.css`:\n```css\n{self.CODE}\n```"
        assert BaseAgent._extract_file_writes_from_text(text)[0]["path"] == "src/App.css"

    def test_path_from_a_comment_on_the_first_line(self):
        text = f"```css\n/* src/theme.css */\n{self.CODE}\n```"
        writes = BaseAgent._extract_file_writes_from_text(text)
        assert writes[0]["path"] == "src/theme.css"
        assert "src/theme.css" not in writes[0]["content"]

    def test_skips_json_and_tiny_blocks(self):
        text = 'File: a.json\n```json\n{"summary": "done", "files": 3}\n```\nFile: b.css\n```css\nx{}\n```'
        assert BaseAgent._extract_file_writes_from_text(text) == []

    def test_keeps_dotfile_paths_intact(self):
        yaml = "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest"
        text = f"File: .github/workflows/ci.yml\n```yaml\n{yaml}\n```"
        assert BaseAgent._extract_file_writes_from_text(text)[0]["path"] == ".github/workflows/ci.yml"

    def test_rejects_paths_that_escape_the_repo(self):
        text = f"File: src/../../etc/app.css\n```css\n{self.CODE}\n```"
        assert BaseAgent._extract_file_writes_from_text(text) == []


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("./src/a.ts", "src/a.ts"),
        ("/src/a.ts", "src/a.ts"),
        (".env.example", ".env.example"),
        ("src\\win\\a.ts", "src/win/a.ts"),
        ("../secret.txt", None),
        ("", None),
    ],
)
def test_normalize_relative_path(raw, expected):
    assert BaseAgent._normalize_relative_path(raw) == expected
