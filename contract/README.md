# The shared format that vakr reads

`contract/netops/` is a copy, word for word, of three things from [netops-contract](https://github.com/robert-patrick-texas/netops-contract): `contract/`, `tools/contract.py` and `LICENSE.md`.

**The copy is contract 1.2.0, from netops-contract's branch `vakr-catalog`, on commit `c34d045`** (netops-contract D-21: hirdir's catalog in the bundle). It replaces this line with that branch's commit once it is committed. The format is still a draft there, and has no release yet. vakr reads no catalog yet (ADR-038 phase 1b): a pull passes `vendors` and `catalog_entries` over.

hirdir writes its inventory in this format, and vakr reads it. The rules are in the blueprint, [Appendix E.43](../tool-blueprint.md#e43-inventory-from-hirdir-adr-037-part-2).

- **Don't edit the copy.** Change the format in netops-contract, then copy all three again and write the new commit here.
- **Copy the interface names twice.** vakr needs the table when it runs, so `src/vakr/defaults/interface-names.json` is the same file. A test compares the two.
- **No build fetches anything from netops-contract.** vakr's tests read the examples in this copy.
- Ruff, ty, the version check and the published documents leave `contract/netops/` out.

To check a bundle by the format's own rules, run:

```text
uv run contract/netops/tools/contract.py validate --strict bundle.json
```
