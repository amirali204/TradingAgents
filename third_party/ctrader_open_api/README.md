# cTrader Open API compatibility wheel

Mission 004 uses the official `ctrader-open-api` protobuf client but does not use
its OAuth HTTP helper. Upstream `0.9.2` pins `requests==2.32.3`, which conflicts
with TradingAgents' security floor of `requests>=2.32.4`.

The compatibility build starts from the official universal wheel:

- Distribution: `ctrader_open_api`
- Version: `0.9.2`
- Filename: `ctrader_open_api-0.9.2-py3-none-any.whl`
- SHA-256: `dd163d9c590b264196146cc3fb2e3daf42d7331148ab9b15e03dfa0685f0fc53`

The builder rejects every other artifact. It changes only:

- package version `0.9.2` to `0.9.2.post1`
- `requests==2.32.3` to `requests>=2.32.4,<3`

SDK Python files, generated protobuf files, endpoints, authentication behavior,
and Twisted behavior remain byte-identical. The compatibility wheel is generated
under `dist/`, which is ignored by Git, and must not be committed.

## Build

Use Python 3.12 and an already acquired official wheel. The builder performs no
download or network request.

```powershell
py -3.12 tools/build_ctrader_open_api_compat.py `
  --upstream-wheel C:\path\to\ctrader_open_api-0.9.2-py3-none-any.whl
```

The command prints the generated wheel's SHA-256. Repeating it with the same
input produces the same bytes.

Expected compatibility wheel SHA-256:
`cf9b3e9f948153d6c23a93d86dfc94534315737a365b3e44d28a48a14cb12b0f`.

## Bootstrap installation

The wheel is deliberately not referenced by a relative path in `pyproject.toml`.
Install the generated artifact explicitly, then install the project with the
Python 3.12 constraints. Both commands use normal pip dependency resolution.

```powershell
py -3.12 -m venv C:\path\to\ctrader-runtime
C:\path\to\ctrader-runtime\Scripts\python.exe -m pip install `
  --constraint constraints\ctrader-py312.txt `
  dist\ctrader-compat\ctrader_open_api-0.9.2.post1-py3-none-any.whl
C:\path\to\ctrader-runtime\Scripts\python.exe -m pip install `
  --constraint constraints\ctrader-py312.txt -e ".[ctrader,dev]"
C:\path\to\ctrader-runtime\Scripts\python.exe -m pip check
```

The cTrader-enabled runtime is supported on Python 3.12 only. This process does
not patch or omit `twisted-iocpsupport` and does not support Python 3.14.
