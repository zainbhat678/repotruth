from repotruth import extractors


def test_links_skip_code_fences_and_mark_images() -> None:
    text = "[a](docs/a.md) ![logo](img/logo.png) [web](https://x.dev)\n```\n[not](a/link.md)\n```\n"
    links = extractors.extract_links(text)
    assert [(ln.target, ln.is_image) for ln in links] == [
        ("docs/a.md", False),
        ("img/logo.png", True),
        ("https://x.dev", False),
    ]
    assert extractors.is_local_target("docs/a.md")
    assert not extractors.is_local_target("https://x.dev")
    assert not extractors.is_local_target("#anchor")


def test_code_blocks_and_shell_lines() -> None:
    text = "```bash\n$ demo --verbose\n# comment\n```\n\n```python\nx = 1\n```\n"
    blocks = extractors.extract_code_blocks(text)
    assert [b.language for b in blocks] == ["bash", "python"]
    assert extractors.shell_lines(blocks)[0][0] == "demo --verbose"


def test_unterminated_fence_still_a_block() -> None:
    blocks = extractors.extract_code_blocks("```bash\ndemo --help\n")
    assert len(blocks) == 1


def test_install_targets_strip_extras_and_pins() -> None:
    targets = extractors.extract_install_targets(
        "pip install demo[cli]==1.2.3\npipx install other-tool\n"
    )
    assert [t for t, _ in targets] == ["demo", "other-tool"]


def test_python_versions_range_and_single() -> None:
    versions = extractors.extract_python_versions(
        "Python 3.11–3.13 supported; also Python 3.10 legacy."
    )
    assert versions == {(3, 10), (3, 11), (3, 12), (3, 13)}


def test_env_vars_and_paths() -> None:
    text = "Set `DEMO_API_KEY` and see `docs/guide.md` and `pyproject.toml`.\n"
    assert "DEMO_API_KEY" in extractors.extract_env_vars(text)
    paths = [p for p, _ in extractors.extract_referenced_paths(text)]
    assert "docs/guide.md" in paths and "pyproject.toml" in paths


def test_documented_flags_only_for_program() -> None:
    commands = [("demo --verbose --format=json", 3), ("other --nope", 4)]
    assert set(extractors.documented_flags(commands, "demo")) == {"--verbose", "--format"}
