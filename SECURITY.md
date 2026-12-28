# Basement Nodes security and release rules

These rules apply to the whole package, including legacy nodes, helper modules, web routes, linked inputs, saved workflows and background work. A review covers every file in the release, even when the change adds only one node.

## Before changing a node

Identify what can reach disk, what grants access and what leaves the server. Treat all widget values, graph links, metadata, original file names, query parameters and request bodies as untrusted. Check the value at the point of use. A dropdown, browser check or `VALIDATE_INPUTS` alone cannot enforce authorization. Apply the same checks to thumbnails, cache keys, change detectors, tag readers and previews.

| Data | Access rule |
| --- | --- |
| Image uploads and metadata | Resolve an image selection under the ComfyUI input, output or temporary directory. Check the suffix and decoded image format. Return a file name and relative preview coordinates. |
| Generated images, comparison sheets and tags | Start at ComfyUI output or a dedicated server-approved output directory. Check the final name, intermediate folders, temporary files and any sibling tag directory. |
| Prompt libraries and stories | Use an operator-selected library or fixed story directory. Choose existing cards by catalog ID and numbered stories by their listed file names. |
| Models and previews | Use registered model categories, supported weight types and ComfyUI resolution. Read art for the corresponding registered weight only. A configured thumbnail mount must match the registered model. |
| Configuration, cache and history | Keep fixed server-owned locations. Never take a configuration file path, database path or additional root grant from a graph or request. |

## Implement file access

1. Use the checks in [safe_paths.py](py/safe_paths.py). Use `output_folder` for save destinations, `child_path` for a relative name within an approved root and `registered_weight` for model file lookups. Validate a file name as a single component when the feature needs only a name.
2. Check path components before filesystem access. Reject parent references, device paths, unexpected absolute paths, reserved names, control characters and drive-relative paths. Compare resolved paths by components. A string prefix is insufficient.
3. Respect explicitly configured storage mounts. Reject links, junctions and other reparse points below a root unless the feature has a specific, tested mapping to another trusted root. Check files as well as directories. Check again before writing or replacing files.
4. Fail closed when validation fails. Never retry with the original path. Give users a useful error without server paths, raw exceptions or file contents. Keep logs free of credentials and prompt text.
5. Limit folder browsing, library selection and local file mutations to the loopback client using the existing peer, host, origin and request-header checks. A local request still needs normal path validation. Do not enumerate drives.
6. Keep data separate from code. Use a fixed executable and argument list for approved external tools. Do not evaluate user input, run shell commands from workflows, install packages on import or send private data off the machine.

## Required checks before publishing

- [ ] Review the entire diff against the latest public tag. Keep personal presets, saved workflows, generated examples containing private data, machine paths, logs, credentials, histories and local settings out of the package.
- [ ] Add tests for valid selections, off-root paths, Windows and POSIX names, nested links, missing files, malformed settings and sanitized errors. Use temporary fixtures only. Exercise both graph execution and HTTP handlers where applicable.
- [ ] Run `python -m unittest discover -s tests -p "test_*.py"` with ComfyUI on the Python import path. Run `npm ci`, `npm test` and `npm run build:ids` for the browser code. Check the generated bundle against its sources.
- [ ] Load a saved workflow in an isolated ComfyUI session. Confirm approved folders, saved categories, previews and output names still work. Test remote denial for local-only actions.
- [ ] Verify the public commit, matching package versions and tag. Check the actual Registry archive against the public tree and the exclusions in `.comfyignore`.
- [ ] Read the [version history with review reasons](https://api.comfy.org/nodes/basement-nodes/versions?include_status_reason=true). Record the exact version, status and reviewer message. A successful upload alone does not mean the version is Active.

## Responding to review

**Pending** means review is outstanding. Manager can label this a conflict. **Flagged** can mean an initial scanner finding or a completed policy review. Read the current reason before acting. Treat a policy decision as actionable even if the scanner history contains only informational findings.

Correct the underlying behavior and add regression tests. Published versions are immutable. Submit a corrected version under the same package ID and check for **Active**. Earlier records can retain their original status. Avoid repeated unchanged uploads or reducing Manager protections. If clarification is needed, use the [Registry support tracker](https://github.com/Comfy-Org/registry-backend/issues) with the package ID, version, public fix and test summary. Keep sensitive details out of public issues.

See the [Registry overview](https://docs.comfy.org/registry/overview), [maintainer review guidance](https://github.com/Comfy-Org/registry-backend/issues/367#issuecomment-7307286209) and [file handling guidance](https://github.com/Comfy-Org/registry-backend/issues/341#issuecomment-7396353950). Review policies can change. No local checklist guarantees approval.
