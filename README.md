# Basement Nodes

**12 nodes for ComfyUI** · [Node list](#included-nodes) · [Install](#install) · [Loader wiring](#basement-loader) · [ID editor](#basement-node-id-editor)

**Using a model other than Krea 2?** Leave `preset` disconnected on **Basement Loader** and **BasementUI Sampler Control**. Skip **Basement Krea 2 Box References**. Choose encoders, VAEs and LoRAs that match your model.

## Install

Search for **Basement Nodes** by **jacid23** in ComfyUI Manager. For a Git install, run the following commands with ComfyUI’s Python environment active.

```sh
cd ComfyUI/custom_nodes
git clone https://github.com/Jacid23/Basement-Nodes.git basement-nodes
cd basement-nodes
python -m pip install -r requirements.txt
```

Restart ComfyUI and refresh the browser. Keep **one active copy**. Older installs named `comfyui-basement-loaders` register the same nodes. Back up local presets and thumbnails before moving an existing installation. For a Git install, update with `git pull --ff-only` in the existing pack directory.

ComfyUI supplies PyTorch, NumPy, Pillow, safetensors and aiohttp. The pack adds `piexif`. Node.js is only needed to rebuild the frontend. ComfyUI-MultiGPU is optional.

### Older workflows

The eight retired nodes from v1.1.0 remain registered for existing workflows and API prompts. ComfyUI marks Model Picker, Re-save Library, Image Metadata, Story Loader, Scene Preset, Action Batcher, Scene Composer and Conditioning Preset as deprecated. The old Node ID Editor still opens in saved workflows. Use **Live Preview → Node IDs** for new ones.

Set `BASEMENT_LEGACY_NODES=1` before launch to show the eight retired nodes in search, or `BASEMENT_LEGACY_NODES=0` to disable them and their story and preset routes. Leave the variable unset for the default compatibility mode. Keep a copy of your old `presets/scenes` folder when changing installations.

## Included nodes

Use the display names to search the canvas. The identifiers below them are the `class_type` values in an API export. The [Node IDs tab](#basement-node-id-editor) in Live Preview runs entirely in the browser.

### Prompt and references

| Node | What it does | Model and requirements |
| --- | --- | --- |
| Basement Scene Loader<br>`BasementSceneLoader` | Pick framing, camera angle, composition, lighting and scene in one node. Outputs a combined prompt plus camera, lighting and location text. | Any text prompt. Uses a folder of self-contained PNG cards. |
| Basement Reference Image<br>`BasementReference` | Accepts an image upload. A slot may stay empty on a disabled lazy branch. | Any image workflow. Select an image before enabling the branch. |
| Basement Krea 2 Box References<br>`BasementKrea2BoxReferences` | Guides two regions early in sampling using the two VAE-encoded references, fitted in drawing order. | **Krea 2 stills only.** Requires the correct 16-channel VAE, two boxes from KJNodes and the canvas dimensions. Guides appearance and placement. Likeness can vary. |

Wire your scene and action text into **Basement Scene Loader**. Connect its first output to the text encoder. Click a row to browse. Each pick takes effect immediately. The power button pauses a selection and remembers it. Clear removes it from the current prompt. With every field off the incoming prompt passes through unchanged. Existing workflows with Basement Camera & Lighting or Basement Location still load.

### Scene library

The library starts empty. Open **Browse library → Add card**, choose an image, enter a name, group and prompt, and save. The first card creates `ComfyUI/Basement/Prompt Library` outside the node package. Use the `BASEMENT_VISUAL_ROOT` environment variable to point to a different absolute folder. Each PNG stores its preview and a UTF-8 iTXt entry named `BasementPrompt` containing version 1, field, label, group and text. No sidecar files are needed.

- **Add card** takes a picture, name and description. **Import PNG card** reads an existing card. Both make a copy inside the library.
- **Archive** moves a selected PNG into `.archive` under the library. Use **Undo archive** immediately, or move the PNG back later and click **Refresh**. Clear affects just the workflow.
- You can also copy cards into subfolders and refresh. Names must be unique within each field. Metadata determines the category and group. Editing or re-exporting a PNG in another app can strip its metadata.
- Workflows keep the text for selected and paused cards in case the file disappears. Clear private choices before sharing a workflow or an image that embeds it. An available card takes priority over the saved text. The thumbnail requires the original card.
- Add, archive and restore are local to this computer. Open ComfyUI through `localhost` or `127.0.0.1` to manage cards. People who can access this ComfyUI server can view the library and prompt text.

### Workflow and sampling

| Node | What it does | Model and requirements |
| --- | --- | --- |
| [Basement Live Preview](#basement-live-preview)<br>`BasementLivePreview` | Follow the active sampler or select one. Use **Node IDs** to edit IDs on a copy. | Any sampler that sends ComfyUI live previews. Enable previews first. |
| BasementUI Sampler Control<br>`BasementUISamplerControl` | Share seed, steps, CFG, scheduler and other settings across samplers. | General KSampler and KSampler Advanced controls. Only the `preset` output targets **Krea 2**. |

### Models and LoRAs

| Node | What it does | Model and requirements |
| --- | --- | --- |
| [Basement Loader](#basement-loader)<br>`BasementLoader` | Load a diffusion model, one text encoder and a VAE with individual device choices. Set dimensions and batch size in the same node. | Uses ComfyUI’s standalone loaders. Only `preset` targets **Krea 2**. Use a separate loader for multiple text encoders. |
| Basement Diffusion Loader (Thumbnails + GPU)<br>`DiffusionThumbnailLoaderMultiGPU` | Pick a diffusion model by thumbnail and output `MODEL`. | Standalone diffusion weights supported by ComfyUI. Supply text encoding and VAE decoding separately. |
| [Basement LoRA Loader](#basement-lora-loader)<br>`BasementLoraLoader` | Browse, order and apply a LoRA stack with separate strengths. | Requires [ComfyUI LoRA Manager](https://github.com/willmiao/ComfyUI-Lora-Manager) and a compatible base model. CLIP is optional. |
| [Basement Lora Dealer](#basement-lora-dealer)<br>`BasementLoraDealer` | Keep large sets of LoRA cards preloaded in named groups and switch between saved setups. | Requires LoRA Manager. Match each LoRA to the base model and any text encoder it changes. |

The thumbnail picker also extends compatible model loaders. It reads previews beside model files and stores resized thumbnails in `cache/`.

### Saving, comparison and metadata

| Node | What it does | Model and requirements |
| --- | --- | --- |
| Basement Image Saver<br>`BasementUISave` | Save PNG, WebP or JPEG batches and chain copies through `meta_info`. | Direct `IMAGE` works without a model or LoRA Manager. For `LATENT`, use a matching VAE and LoRA Manager unless passing an existing recipe. |
| [BasementUI Metadata Viewer](#basementui-metadata-viewer)<br>`BasementUIMetaViewer` | Drop an image or connect `meta_info` to inspect a recipe and apply settings to selected nodes. | No model needed to inspect. Applying settings depends on matching local files and nodes. |
| BasementUI Compare Sheet<br>`BasementUICompareSheet` | Save the first image from each of up to six inputs and build a contact sheet by seed. | Any `IMAGE` input. Choose a writable comparison folder. |

## Basement Loader

In **Basement → Loaders**, choose a diffusion model, a text encoder with its matching type and a VAE. Set the device for each separately. The loader adds no dependencies. Existing API calls can omit all five optional widgets. The original `MODEL`, `CLIP` and `VAE` sockets keep their positions, followed by `preset`, `width`, `height` and `batch_size`.

| Optional widget | Default | What it controls |
| --- | --- | --- |
| `preset` | `detail` | Krea 2 conditioning, only when wired. |
| `aspect_ratio` | `1:1` | One of 15 named ratios matching Comfyui-utils-nodes. |
| `size` | `1k` | `1k` uses the base dimensions. `2k` doubles both dimensions and `4k` quadruples them. |
| `divisible_by` | `none` | `8` or `16` rounds each dimension down to a multiple of that number. |
| `batch_size` | `1` | Number of images in the batch. |

The ratios are `1:1`, `1:2`, `3:5`, `5:3`, `2:1`, `3:1`, `1:3`, `9:16`, `16:9`, `3:4`, `4:3`, `2:3`, `3:2`, `9:21` and `21:9`. For example, `16:9` at `2k` gives 2688 × 1536. Choose a ratio directly. There is no `auto` mode or `input_width` / `input_height` input.

1. Connect `MODEL` to the sampler, `CLIP` to the prompt encoder and `VAE` to VAE Decode. If using LoRAs, route `MODEL` and optionally `CLIP` through a compatible LoRA loader first.
2. Connect `width`, `height` and `batch_size` to the matching inputs on your latent node. Connect its latent output to the sampler.
3. **Krea 2 only** — wire `preset` to the `preset` input of [Krea 2 Conditioning Control](https://github.com/huwhitememes/comfyui-krea2-conditioning) (`ConditioningKrea2Rebalance`) on the conditioning path. Selecting a preset alone has no effect. If Sampler Control already supplies the preset, leave the loader’s `preset` disconnected.

## Basement Node ID Editor

Add **Basement Live Preview** on the main workflow canvas and open **Node IDs**. No wires or queue run are needed. Switch back to **Denoise** at any time. Switching tabs keeps your edits and the latest preview. Both tabs follow your ComfyUI theme. Enter positive whole numbers in **New ID**. Leave unchanged rows blank. Enter advances one field, Shift+Enter goes back, and Escape clears the current edit. Final IDs must be unique. To swap two IDs, edit both rows before reviewing.

Use **Review changes** to check IDs and affected connections. Inside a subgraph, edit the local number. For example, changing the inner ID in `189:162` to `602` produces `189:602`. A shared definition affects all its instances. Clicking a node name centers the canvas on that node or its outer subgraph.

- **Save workflow copy** creates a separate editable JSON file in the root of the server's Workflows list. Existing names are refused. Open the copy to continue editing it.
- **Export API** downloads a `.api.json` copy for external apps. Update any mappings in those apps separately.
- The archive icon downloads the latest original saved by the editor in this browser's storage. The next save or export attempt replaces that single backup.

The editor leaves the open canvas unchanged. Copies keep Live Preview and update its selected sampler ID. Existing workflows with the old standalone ID editor still load, and copies omit that standalone utility. Ordinary ComfyUI Save keeps the original IDs. Pending edits live only in the editor until you save a copy or export. Refreshing the list discards them. Check third-party widgets that store IDs in their own custom data, since the editor preserves unrecognized fields.

The prebuilt browser extension is included. To rebuild after modifying `id-editor/` or `selectors/`, run `npm ci`, `npm test`, and `npm run build:ids` in the repository root.

## Local paths

**BasementUI Compare Sheet** defaults to `D:\Shared Outputs\ComfyUI\Compare\compare`. Choose a writable folder on your ComfyUI machine.

Fingerprint databases and thumbnail caches stay local. `py/g2_fingerprint.py` comes from the Image Tools kit's `duplicate_fingerprint_lab.py`; preserve its fingerprint contract.

## Development checks

From this folder, use Node.js 18+ with `npm ci`, then `npm test`. With ComfyUI's Python environment and ComfyUI on the import path, run:

```sh
python -m unittest discover -s tests -p "test_*.py"
```

## Basement Live Preview

In **Basement/Preview**, add **Basement Live Preview** and select a sampler in
its dropdown, or leave **Follow active sampler** selected. No wires are needed;
the regular KSampler → VAE Decode → Save connections stay as they are. Samplers
inside subgraphs are listed by instance path. The selection and node size are
saved with the workflow.

The node mirrors ComfyUI's live preview stream with step progress, keeps the last
frame after completion, and performs no sampling or VAE decoding. Enable live
previews in ComfyUI before queuing the normal workflow. Cached samplers generate
no new denoising frames. The original sampler's preview remains available.

Restart ComfyUI and refresh once to register this new node.

## Basement Lora Dealer

One grouped LoRA rack in **Basement/Loaders**, with one shared search, active-only,
grid/list and actions toolbar. **Active only** merges enabled cards into a single
grid without group headings. The original Basement LoRA Loader remains available.
Switching **Active only / Show all** refits the node: active view uses a compact
width, while Show all restores the browsing width and fits the expanded groups.
Manual sizing stays unchanged until you switch views again.

- Use **⋯ → + Group** to add any number of groups. Edit a group name inline;
  its menu enables/disables, reorders, or removes the group while keeping its LoRAs.
- Group order, then card order, determines loading order. Drag cards within a group
  or onto another group's header; Alt + arrow keys reorder within a group.
- Search has an **Add to** group selector. LoRA Manager sends use that group too;
  Shift + send replaces only that group's contents. The same LoRA can appear in
  different groups with independent strengths.
- A card's **⋯** or right-click opens group, separate-CLIP and remove options.
  The main strength arrows adjust by 0.05 without clamping.
- **⋯ → Presets** saves named setups in the workflow and imports/exports JSON.
  Groups, collapsed states, toggles, strengths and the grid/active view are retained.
- Connect MODEL/CLIP normally. The combined `loaded_loras` text can go directly
  to Basement Image Saver, or continue through another loader.

To copy an existing setup, select its Basement or LoRA Manager loader nodes,
right-click one and choose **Copy selected LoRA loaders to Basement Lora Dealer**.
Card stacks become named groups in connection order; the first loader's incoming
connections are copied. Originals stay connected. Reconnect the Dealer's outputs
to the downstream workflow when ready. Additional stack inputs on later source
loaders are not merged by this card-stack copy action.

Restart ComfyUI and refresh after installing the Dealer to register its new node.

Model thumbnail rings use stored quantization metadata and weight types, not
filenames: BF16 violet, FP16 blue, FP8 coral red, INT8 green, NVFP4 orange, INT4 yellow,
NF4 pink. The picker includes a legend; hover a ring to see its detected format.
Mixed formats use purple; unknown or unsupported files use gray. Detection reads
Safetensors headers and small quantization records without loading model weights.
The colors describe the saved model, independent of a loader's compute dtype.

## Basement LoRA Loader

`BasementLoraLoader` lives in **Basement/Loaders**. Its grid, controls, and
styles belong to this pack, so updating LoRA Manager does not replace them.
LoRA Manager must remain installed: its library APIs, validation, and registered
loader handle model loading, LoRA stacks, Nunchaku, and trigger-word outputs.

Right-click an existing **Lora Loader (LoraManager)** and choose **Copy stack to
Basement LoRA Loader**. This creates a separate node, preserving all entries,
disabled states, strengths, and incoming connections. Reconnect the new node's
outputs when ready; the original node and its output connections stay intact.

Use the **search icon** to open a thumbnail search popup. Choose **Library** to
add LoRAs or **This stack** to find and jump to an existing card. Library items
already in the stack are dimmed; adding a LoRA keeps the popup open for more.
Library search defaults to **All folders**; select a folder to narrow it and use
**Load more** to browse beyond the first 60 matches.
Use **Paste stack** to import `<lora:name:strength>` entries.
LoRA Manager's **Send to workflow** also lists this node; normal send appends,
and Shift + send replaces its stack. Reload existing workflows after restart
to register the Basement target, including targets inside subgraphs.
The grid scrolls within the node; full names appear on hover or keyboard focus.
Drag the reorder handle, or use Alt + arrow keys on it. **Show list** restores
visible filenames. Save the workflow to retain entries and the view choice.
Restart ComfyUI once after installing this node, then refresh its browser page.

The thumbnail browser sorts by name A–Z, name Z–A, folder, or detected quantization.
Its sort choice is saved per node. Quantization sorting reads model headers with
up to four requests at a time; unknown formats sort last.

To chain loaders, connect each loader's `MODEL` (and `CLIP` when used) to the
next loader, and its `loaded_loras` output to the next loader's `loaded_loras`
input. The text list accumulates without applying earlier LoRAs again. Connect
the final list to **Basement Image Saver**'s `loaded_loras` input to use it in the
saved recipe and G2 name. An unconnected save input keeps automatic detection;
a connected empty list records no LoRAs. Later savers inherit the recipe through
`meta_info`.

The model thumbnail picker supports Nodes 1.0 and Nodes 2.0. It uses a DOM
widget with a 150 px minimum height; click it or press Enter to browse models.

## Basement Image Saver (`BasementUISave`)

Find **Basement Image Saver** under **Basement/Save**. Connect either source:

- **`images`** accepts an IMAGE or batch from Load Image, VAE Decode, an upscaler, or another saver. It takes priority if both sources are connected. Without LoRA Manager, direct images still save with available metadata.
- **`latent` + `vae`** decodes internally as before. The first saver on this path requires LoRA Manager to collect the recipe.

To save several versions without decoding again, connect both `images` and
`meta_info` to the matching inputs on the next saver. The table shows a
three-saver chain for the Prompt Organizer.

| Saver | save_folder | file_format | metadata | resize_longest | suffix | Writes |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `<library>\originals` | png | full | original | | `G2_XXXX.png` (graph, parameters, Explorer slots) |
| 2 | `<library>\images` | webp | normalized | original | | `G2_XXXX.webp` (clean recipe only) |
| 3 | `<library>\thumbnails` | webp | title + tags | 512 | `.thumb` | `G2_XXXX.thumb.webp` |

The metadata viewer uses single-line negative-prompt and tags fields. Base-model
labels come from LoRA Manager when known; renamed Krea 2 models are also identified
from their Safetensors keys without loading weights. Header detection identifies
the Krea 2 family; a Turbo variant requires known library metadata.

- With LoRA Manager enabled, the first saver reads the recipe from its
  runtime metadata collector, narrowed to the nodes that feed it, and names the
  image `G2_` + recipe + its saved file's byte size, exactly as the field kit
  does (`py/g2_fingerprint.py` is a verbatim copy of the kit's
  `duplicate_fingerprint_lab.py`; keep them identical).
- A later saver reuses the upstream name as-is, prefix and suffix included, and
  adds its own `filename_prefix` / `filename_suffix`; category, tags and recipe
  flow down too. The Prompt Organizer imports only plain `G2_` names (and
  `.thumb` thumbnails).
- Connect `file_name` to supply a name instead of generating one. Use one name
  per line for a batch. Prefixes and suffixes still apply.
  A Metadata Overwrite (LoraManager) node on the canvas still
  applies automatically.
- `save_folder` has an inline folder icon (explorer); its folders fill the
  `category` dropdown. The category's `tag.txt` (in the save folder, else the
  matching folder in the library's images folder beside it) pretags the image;
  the `tags` box adds more.
- Other settings: `quality`, `lossless_webp`, `webp_method`, `embed_workflow`.
- Outputs: `latent` and `vae` (passed through when connected),
  `images` (the full-size images before any resizing), `meta_info` (for the next
  saver or the **BasementUI Metadata Viewer**) and `file_name` (the saved name, one
  per line).

## BasementUI Metadata Viewer

Connect `meta_info` from **Basement Image Saver** or drop an image directly onto the viewer.

The viewer exposes each entry as an output: prompt, negative, seed, steps, CFG,
sampler, scheduler, model/base model, LoRA text list, dimensions, encoders, name,
category, tags, original byte size, and file paths. Seed/steps/dimensions/byte size
are INT; CFG is FLOAT; other fields are STRING. Convert a destination widget to
an input and connect the matching output. Connected widget inputs fill immediately
when metadata arrives; ordinary downstream nodes receive the values on execution.
Missing numeric values block their output rather than substituting zero. Combo
inputs need a suitable text-to-combo adapter. For batches, outputs use the last
image; paging changes the display and the image used by the Apply button.

Reading an image automatically updates Basement Loader (model, encoder,
encoder type and VAE), Sampler Control (including seed, steps, CFG, sampler and
scheduler), and the LoRA stack without control links or queuing. Disable automatic
application to inspect first, then use **Apply image settings**. Target selectors
choose specific nodes when more than one exists; **Leave unchanged** skips a group.
Missing metadata and linked inputs stay unchanged. Filenames must resolve uniquely
to installed files; missing LoRAs stop application. Structured ComfyUI metadata
preserves paths, stack order and separate model/CLIP strengths. Settings absent
from the image cannot be reconstructed. Saved workflows restore the image and
target selections without automatically applying old metadata on opening.

Reads ComfyUI prompt graphs, InvokeAI metadata/graphs, A1111 parameters, SD WebUI
JSON, and the Image Tools kit's older Explorer slots. Uses ExifTool from PATH or
`%LOCALAPPDATA%\Programs\ExifTool\ExifTool.exe` for EXIF/XMP and other formats;
without ExifTool, embedded PNG text is still read. Only the selected image is read,
and missing fields stay `N/A`. No kit jobs or image modifications run.
