# Scene prompts

> This guide covers the deprecated scene nodes in older workflows. For new projects, use [Basement Scene Loader](README.md#scene-library). To add the old nodes from search, start ComfyUI with `BASEMENT_LEGACY_NODES=1`.

Restart ComfyUI and refresh its browser tab. Search for these nodes under **Basement / Scene**:

- **Basement Scene Preset** — use copies for camera shot, location, character A, character B, and optional lighting.
- **Basement Action Batcher** — use two copies, one per character.
- **Basement Scene Composer** — assembles the text and collects the selected LoRAs.

Load `examples/scene-prompts.json` for a connected text-only starter. It previews the composed text live without loading models. The starter uses example descriptions only; it does not create entries in your library.

## Configure a preset

Choose its `kind` (character, location, shot, or lighting), enter a `preset_name`, and write its `description` exactly as it should appear in the prompt. Include any LoRA trigger words in that description. Pick an optional `lora_name` and its model/CLIP strengths. **None** means text only. Shots, locations, and lighting support optional LoRAs too.

The LoRA dropdown includes both ComfyUI's standard LoRA folders and LoRA Manager's configured primary and extra LoRA folders. Restart ComfyUI and refresh the browser after updating this extension or changing library roots. The selected relative filename resolves against these same folders when creating the loader stack.

**Upload thumbnail** selects a local image and stores it in the configured ComfyUI input folder under `basement-scenes`. Only presets have thumbnail controls; action batchers contain text.

**Save preset** saves this combination in the shared library. Replacing an existing name in the same category requires confirmation. **Choose preset** opens the searchable thumbnail grid. Choose a card to fill all fields together. Fields remain editable, so one-off scene changes do not alter the saved library unless you save again.

Descriptions, LoRA choices, strengths and thumbnail paths are saved with the workflow. The shared library lives at `presets/scenes/*.json` inside this extension; back up that folder and your input thumbnails. Workflows contain snapshots, so changing a library entry does not silently change other workflows. Reselect a preset to load its latest saved version.

## Actions and pairing

Paste one action per line into each Action Batcher. Connect their `actions` outputs to `actions_a` and `actions_b` on the composer. For multi-line actions, choose `--- between prompts` and put a line containing only `---` between entries. Internal line breaks are preserved. You can convert the text widget to an input to connect another STRING node.

**matching rows** pairs A's first action with B's first action, then second with second. One entry on either side repeats alongside all entries on the other side. Two longer lists with different lengths produce an explanatory error rather than silently skipping actions.

**all combinations** pairs every A action with every B action (two entries each produces four prompts).

The text order is:

`prepend → camera shot → location → lighting (optional) → character A description → action A → middle → character B description → action B → postpend`

Empty sections are skipped. Each section starts on a new line. Supply punctuation in descriptions/actions. Any preset or either action batcher may be disconnected, including character B for solo scenes.

## Generate images

1. Connect composer's `prompt` to the positive text encoder's text input.
2. Connect composer's `lora_stack` to the optional `lora_stack` input on your **Basement LoRA Loader**. Leave that loader's own LoRA list empty unless you intentionally want extra LoRAs.
3. Feed the base diffusion `MODEL` into that loader. Use its patched `MODEL` for sampling. If using CLIP LoRAs, also feed the base `CLIP` through it and use its patched `CLIP` for encoding. With a separate text encoder that does not accept CLIP, only connect MODEL and use `strength_clip = 0`.
4. Keep latent **batch_size = 1** for one image per composed prompt.
5. In **all prompts in one run**, queue once to render the entire list. Do not also queue ten runs unless you want ten repeats of the list.
6. Alternatively choose **cycle one per queued run**, set `index` to 0 and its `control_after_generate` to **increment**, then queue ten runs for ten successive prompts. The index wraps at the end. With **fixed**, the current prompt repeats.

The composer preview updates live as you type, select presets, change pairing/index, or reconnect these nodes. It uses the same composition function as generation, without queueing jobs or loading models. Direct Scene Preset/Action Batcher connections, reroutes, and Primitive text inputs are supported. Other upstream processing nodes require execution; the live preview reports when it cannot evaluate a connection. `total_prompts` is the number of combinations before cycle selection. It is not a latent batch size.

Both characters' LoRAs are active together, across the image. Their position in the prompt does not limit a LoRA to one person or image region. Regional identity control requires an appropriate conditioning workflow. The nodes add no persistent model patch state: feed the loader a base model, and switching to a text-only preset removes that preset's LoRA from the next stack. Identical LoRAs selected in multiple presets are included once; conflicting strengths for the same file produce an error.

The nodes compose text and select LoRAs; they do not change a running server until it is restarted. They require no new Python or JavaScript dependencies.
