# ValveCheck

Deterministic synthetic P&ID visual reasoning benchmark and multi-VLM diagnostic evaluation harness.

See [SPEC.md](SPEC.md) for the complete architecture, schemas, and high-level module implementation reference.

## Quickstart

```bash
pip install -r requirements.txt
pip install -e .
valvecheck --help
```

## Docker

```bash
docker build -t valvecheck .
docker run --rm valvecheck --help
```
