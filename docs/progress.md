# Progress

## Task 1: in progress
- Done: Git, `.venv`, `.gitignore`, `.env.example`, `pyproject.toml`, `tests/test_store.py`,
  `tests/test_config.py`.
- Library install was started from another session with `.cache/wanted.txt`; its log is
  `.cache/install.log`. It must have finished before continuing: the log ends with
  `Successfully installed`. If it stopped early, run the same install again.
- Next: run the tests and see them fail; write `config.py`, `models.py`, `store.py`; write
  `requirements.txt` with the libraries in `.cache/wanted.txt` pinned to their installed versions.
- Change from the plan: the two keys in `Settings` are `SecretStr`, so they cannot be shown by accident.

## Tasks 2 to 10: not started
