# Releasing Resovo

Resovo follows the OVO Lab release rule: develop on a branch, open a PR against `main`, wait for green CI, merge to `main`, tag on `main`, and cut the GitHub Release from the tag.

## 1. Pre-release Checklist

- [ ] `python3 -m py_compile resovo/*.py`
- [ ] `python3 -m unittest discover -s tests -v`
- [ ] `python3 -m resovo.cli bench`
- [ ] `printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python3 -m resovo.mcp`
- [ ] Confirm `resovo/__init__.py` (`__version__`) and `pyproject.toml` (`version`) match.
- [ ] Update `CHANGELOG.md` and `docs/feature-status.md`.

## 2. Branch, PR, and Merge

```bash
git checkout -b release/vX.Y.Z
git add <files>
git commit -m "release: vX.Y.Z"
git push -u origin release/vX.Y.Z
gh pr create --base main --head release/vX.Y.Z --title "release: Resovo vX.Y.Z"
```

Merge only after `.github/workflows/tests.yml` passes.

## 3. Tag and Release

```bash
git checkout main
git pull --ff-only origin main
git tag -a vX.Y.Z -m "Resovo vX.Y.Z"
git push origin vX.Y.Z
```

The `.github/workflows/release.yml` workflow verifies that the tag is on `origin/main`, matches `resovo.__version__`, builds wheel/sdist, and publishes the GitHub Release automatically.
