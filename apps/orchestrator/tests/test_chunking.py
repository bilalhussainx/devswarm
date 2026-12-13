from __future__ import annotations

from rag.chunking import MAX_CHUNK_SIZE, MIN_CHUNK_SIZE, chunk_file


def python_module(n_functions: int, body_lines: int = 12) -> str:
    parts = ["import os\nimport sys\n"]
    for i in range(n_functions):
        body = "\n".join(f"    value_{j} = compute_something({i}, {j})" for j in range(body_lines))
        parts.append(f"def function_{i}(x):\n{body}\n    return x\n")
    return "\n".join(parts)


def test_empty_file_has_no_chunks():
    assert chunk_file("a.py", "   \n  ") == []


def test_small_files_are_kept_as_one_chunk():
    chunks = chunk_file("config.json", '{"port": 8000}')
    assert len(chunks) == 1
    assert chunks[0].content == '{"port": 8000}'
    assert (chunks[0].start_line, chunks[0].end_line) == (1, 1)


def test_large_python_files_split_at_function_boundaries():
    source = python_module(10)
    assert len(source) > MAX_CHUNK_SIZE
    chunks = chunk_file("module.py", source)
    function_chunks = [c for c in chunks if c.chunk_type == "function"]
    assert len(function_chunks) >= 9
    assert all(c.content.lstrip().startswith(("def ", "import")) for c in chunks)


def test_line_numbers_cover_the_file_in_order():
    source = python_module(10)
    chunks = chunk_file("module.py", source)
    assert chunks[0].start_line == 1
    for prev, nxt in zip(chunks, chunks[1:]):
        assert nxt.start_line == prev.end_line + 1
    assert chunks[-1].end_line == len(source.split("\n"))


def test_short_functions_are_not_lost():
    filler = "\n".join(f"    step_{j} = run({j})" for j in range(120))
    source = f"def big():\n{filler}\n\ndef tiny():\n    return 1\n"
    joined = "\n".join(c.content for c in chunk_file("m.py", source))
    assert "def tiny" in joined


def test_no_chunk_is_below_the_minimum_unless_the_file_is():
    for chunk in chunk_file("module.py", python_module(10, body_lines=2)):
        assert len(chunk.content.strip()) >= MIN_CHUNK_SIZE


def test_unknown_extensions_fall_back_to_line_chunks():
    text = "\n".join(f"line {i} of a long markdown document with words" for i in range(200))
    chunks = chunk_file("notes.md", text)
    assert len(chunks) > 1
    assert {c.chunk_type for c in chunks} == {"block"}


def test_typescript_exports_are_boundaries():
    fn = "\n".join(f"  const v{j} = doThing({j});" for j in range(15))
    source = "\n".join(f"export function handler{i}() {{\n{fn}\n}}" for i in range(8))
    chunks = chunk_file("api.ts", source)
    assert sum(c.content.startswith("export function") for c in chunks) == 8


def test_merging_small_chunks_never_exceeds_the_maximum_size():
    tiny_functions = python_module(300, body_lines=0)
    chunks = chunk_file("many.py", tiny_functions)
    assert len(chunks) > 1
    assert all(len(c.content) <= MAX_CHUNK_SIZE for c in chunks)
    markdown = "\n".join("7" for _ in range(5000))
    assert all(len(c.content) <= MAX_CHUNK_SIZE for c in chunk_file("digits.md", markdown))


def test_a_small_import_header_does_not_relabel_the_next_function():
    chunks = chunk_file("module.py", python_module(10))
    assert chunks[0].content.startswith("import os")
    assert chunks[0].chunk_type == "function"
