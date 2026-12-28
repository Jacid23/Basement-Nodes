# Basement Nodes

**17 nodes for ComfyUI** · [Node list](#included-nodes) · [Install](#install) · [Loader wiring](#basement-loader) · [MiniMax H3](#basement-h3-loader) · [ID editor](#basement-node-id-editor)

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

### Approved folders in 2.1.1

**Basement Image Saver** and **Compare Sheet** save under ComfyUI’s output folder by default. Use relative names such as `BasementUI` or `Compare/compare`. Existing absolute destinations inside ComfyUI output still work. Folder browsing, category discovery and preset changes require a browser connected through localhost.

For an external destination, the server owner can create `ComfyUI/config/basement_paths.json` with dedicated absolute folders. For example, a Windows installation might use these settings.

```json
{
  "outputs": ["D:/Art/Exports"],
  "libraries": ["D:/Art/Presets"]
}
```

Only grant folders meant for these nodes. Any workflow can save inside an approved output folder. For a chained saver, approve the originals, images and thumbnails folders individually or use a dedicated common parent. The saver reads sibling image tags only when that folder is also approved. Use the real destination when a subfolder is a link or junction.

The built-in library, shared thumbnail folder and currently selected custom library remain available. List an external library in `libraries` if you want to switch away and return later. Workflows cannot add approved folders. See [security and release rules](SECURITY.md) for the checks used when publishing.

### Upgrading from 1.x to 2.0

Version 2.0 adds **Prompt Builder**, **Preset Importer** and **Wildcard Lever**. Presets and thumbnails belong to your library and are excluded from the release. Use **Prompt Builder → New preset → Library location** to select an existing library on localhost.

Three nodes were removed. Check older workflows before updating. Keep version **1.2.0** for graphs that still need them.

| Removed node | How to migrate |
| --- | --- |
| Basement Diffusion Loader (Thumbnails + GPU) | Select the model, encoder and VAE in **Basement Loader** and reconnect the `MODEL` output. |
| Basement Image Metadata | Drop the image onto **BasementUI Metadata Viewer** and reconnect the fields you need. The old `meta_info` and `raw_metadata` outputs have no direct equivalents. |
| BasementUI Re-save Library | Keep 1.2.0 for batch re-saving. **Basement Image Saver** saves new images only. |

### Older workflows

Older workflows can still use the Node ID Editor. For new workflows, open **Live Preview → Node IDs**.

For older workflows, six deprecated nodes are registered by default. Set `BASEMENT_LEGACY_NODES=1` before launch to show Model Picker, Story Loader, Scene Preset, Action Batcher, Scene Composer and Conditioning Preset in search. Set `BASEMENT_LEGACY_NODES=0` to disable them and their story and preset routes. Keep a copy of your old `presets/scenes` folder when changing installations.

## Included nodes

Use the display names to search the canvas. The identifiers below them are the `class_type` values in an API export. The [Node IDs tab](#basement-node-id-editor) in Live Preview runs entirely in the browser.

### Prompt and references

| Node | What it does | Model and requirements |
| --- | --- | --- |
| Basement Scene Loader<br>`BasementSceneLoader` | Pick framing, camera angle, composition, lighting and scene in one node. Outputs a combined prompt plus camera, lighting and location text. | Any text prompt. Uses a folder of self-contained PNG cards. |
| Basement Prompt Builder<br>`BasementPromptBuilder` | Join any number of strings in order, then optionally add a preset or typed text. | Any workflow that accepts a string. |
| Basement Wildcard Lever<br>`BasementWildcardLever` | Pull to roll the Prompt Builders set to Lever in this workflow. | Wireless. No model required. |
| Basement Preset Importer<br>`BasementPresetImporter` | Browse a folder and save a comment or a prompt preset from each image. | Works without a model. Accepts an optional caption from any STRING output. |
| Basement Reference Image<br>`BasementReference` | Accepts an image upload. A slot may stay empty on a disabled lazy branch. | Any image workflow. Select an image before enabling the branch. |
| Basement Krea 2 Box References<br>`BasementKrea2BoxReferences` | Guides two regions early in sampling using the two VAE-encoded references, fitted in drawing order. | **Krea 2 stills only.** Requires the correct 16-channel VAE, two boxes from KJNodes and the canvas dimensions. Guides appearance and placement. Likeness can vary. |

Wire your scene and action text into **Basement Scene Loader**. Use the first output on its own, or use the other three to assemble the text yourself. Combining both paths repeats the same descriptions.

| Output | Text |
| --- | --- |
| `prompt` | Camera, lighting, incoming prompt, then location. With every pick off, the input passes through unchanged. |
| `camera` | Framing + Camera angle + Composition |
| `lighting` | Lighting |
| `location` | Scene |

Click a row to open the scrollable gallery. On desktop, drag the thumbnail size slider to see larger previews or more choices per row. The browser remembers the size independently of the workflow. Each pick takes effect immediately. The power button pauses a selection and remembers it. Clear removes it from the current prompt. Existing workflows with Basement Camera & Lighting or Basement Location still load.

### Basement Prompt Builder

Connect any **STRING** output to **String In**. A new socket appears below it. To insert text in a chain, connect the previous builder’s **String Out** to **String In**, then plug extra text into **String In 2**, **String In 3**, and so on. The builder reads the sockets from top to bottom and adds its own text or preset last. Unwired sockets are skipped. API exports use `string_in`, `string_in_2`, `string_in_3` and output slot 0 (`string_out`).

Choose **Strings only** in the top preset menu to join the inputs and skip this block’s text, preset and wildcard. Choose **Restore previous selection** to bring it back. The **Off** power button bypasses the block and passes only the first input through. Select a picture from **Browse presets** or type directly. Each block keeps its own editable text in the workflow and API export, even if its original PNG moves. Editing this text leaves the shared preset alone.

The separator goes between nonempty inputs and before the local text. Click **Period** or **Comma**, open **Separator** for Space, Line, Paragraph or None, or enter a custom delimiter in the adjacent field. Use `\n` for a line break, `\n\n` for a paragraph, and `\t` for a tab. The punctuation shortcuts respect complete sentences.

Open **New preset → Library location → Change folder** on localhost. Browse approved libraries or paste the full path of an approved folder, then click **Use folder**. The change applies to Prompt Builder, Scene Loader and Preset Importer on this server. It rescans the library without moving files or changing model and LoRA thumbnail paths. **Default folder** selects the built-in library. **Shared library** returns to the configured thumbnail folder when one exists. The path stays on the server, outside your workflow.

The **Folder** or **Group** field selects where to save a single card inside that library. The default is `Prompt Library/Custom/<group>`. A custom PNG has a readable `Comment` plus the structured `BasementPrompt` field. Use **Import PNG card** for a shared preset, or **PNG comment** to build one from plain Comment or Description text. Different custom groups may reuse a name.

The preview shows *incoming text* and **the part this block adds**. Edits to supported text fields update downstream builders and directly connected Preview as Text nodes. **Format Text** follows simple placeholders such as `{b} at {a}`, including wired fields inside nested subgraphs. Select a group to limit the gallery and arrows. Choose **All presets** to unlock it.

Computed strings such as captions may need a run. **Pull text** rereads connected inputs and asks before queuing any required upstream nodes and temporary text previews. Those runs appear in ComfyUI history and may use GPU time or external services. The preview shows **Last result** for previously computed text. Pull again to refresh it, or run the workflow normally.

### Basement Wildcard Lever

Add the lever anywhere in the workflow. Pick a preset or group on each participating builder, then choose a mode.

| Mode | Behavior |
| --- | --- |
| **Fixed** | Default. Keep the current text until you change it. |
| **Lever** | Click or drag down the red handle to choose a different preset when possible. The result stays put between runs. |
| **On run** | Pick a card from the group when the block executes. Click **Keep** after a run to make that result fixed. |

Only enabled builders in **Lever** mode roll together. The lever reaches active nested subgraphs in the same workflow. Each participating builder gets a picture reel. Up to five appear at a time. Use the arrows beside **Wildcard** to see additional picks without rolling again. Paused blocks keep their selections. The handle also works with Enter or Space.

- **Run after spin** queues the active workflow once when the reels stop. Leave it off to review your picks first.
- **Blind spin** hides the new choices on the reels, builders and chain preview until you click **Reveal**. Workflow data, API exports, history and other preview nodes can still contain the actual text.

Both switches start off when the lever loads. A manual roll needs the browser. An exported API prompt retains the rolled text. **On run** randomization works on the server and needs the same preset group there.

### Basement Preset Importer

Open ComfyUI on localhost in Edge or Chrome. Click **Choose folder**, grant access to the folder of images, and edit the text under a thumbnail. The gallery shows the direct contents of that folder. Use the disk button on the image to save. The two destinations can be switched independently.

Existing comments and descriptions take priority. With no text, the importer looks for one matching model or LoRA in that folder. For example, `Ink.v2.preview.png` beside `Ink.v2.safetensors` starts with `Ink.v2.safetensors` as an editable draft. It reads filenames only. Missing or ambiguous matches leave the field empty. The **Process image** hint is never saved. **String Out** carries the filename as text. The destination must accept a string, and some loaders require the path relative to their model folder.

- **Write file comments** updates the selected file in place without recompressing its pixels. It writes PNG Comment, JPEG COM, or a standalone WebP EXIF UserComment. Existing Basement PNG card text is kept in sync. Ambiguous metadata, animated WebP and WebP with other EXIF are protected. Switch off file comments to save a library copy instead.
- **Save to Prompt Builder** creates a smaller PNG under **Custom** using the folder name as the default group. Replacing a managed custom preset archives its previous version. Browsers without write access can use the library copy option.

Optionally connect a captioner's STRING output to **caption** and run it. Click the quote button on the matching picture to copy the latest draft, edit it, then save. Running the graph never writes these files. Folder access and unsaved drafts last only for the current node session. Check the text before sharing files because comments travel with the image.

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
| [Basement H3 Loader](#basement-h3-loader)<br>`BasementH3Loader` | Load MiniMax H3 video weights, choose devices and set resolution and duration. | Requires native MiniMax H3 video support in ComfyUI and separate video and audio VAEs. |
| [Basement LoRA Loader](#basement-lora-loader)<br>`BasementLoraLoader` | Browse, order and apply a LoRA stack with separate strengths. | Requires [ComfyUI LoRA Manager](https://github.com/willmiao/ComfyUI-Lora-Manager) and a compatible base model. CLIP is optional. |
| [Basement Lora Dealer](#basement-lora-dealer)<br>`BasementLoraDealer` | Keep large sets of LoRA cards preloaded in named groups and switch between saved setups. | Requires LoRA Manager. Match each LoRA to the base model and any text encoder it changes. |

Click the model preview in either Basement loader to browse models. The empty preview works too. With the preview focused, press **Enter** or **Space**.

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

## Basement H3 Loader

Choose **Basement → Loaders → Basement H3 Loader** for local MiniMax H3 video. Select the H3 diffusion model, its Qwen3-VL encoder, the video VAE and the audio VAE. The encoder type is fixed to `minimax`. Each component has its own device selector. Choose `default` to let ComfyUI manage placement.

1. Connect `MODEL` to the guider and scheduler, or through a separate Turbo LoRA first. Keep the step switch in the sampling path.
2. Connect `CLIP`, `VIDEO_VAE`, `width`, `height` and `length` to **MiniMax H3 Image to Video**. Supply your prompt and optional first and last frames there.
3. Connect `VIDEO_VAE` to **VAE Decode**, `AUDIO_VAE` to **VAE Decode Audio**, and both decoders to **Create Video**. Wire `fps` to **Create Video** for 24 fps playback.

The preview shows the actual size, frame count and running time before you queue. Aspect ratio and megapixels follow ComfyUI’s Resolution Selector with both sides rounded to the nearest 32 pixels. Duration is in seconds. H3 rounds the frame count up to the next valid length (5, 22, 39, …). The defaults of 1:1, 0.4 MP and 5 seconds give **640 × 640** and **124 frames** (5.17 seconds). An externally wired control is marked as linked.

## Basement Node ID Editor

Add **Basement Live Preview** on the main workflow canvas and open **Node IDs**. No wires or queue run are needed. Switch back to **Denoise** at any time. Switching tabs keeps your edits and the latest preview. Both tabs follow your ComfyUI theme. Enter positive whole numbers in **New ID**. Leave unchanged rows blank. Enter advances one field, Shift+Enter goes back, and Escape clears the current edit. Final IDs must be unique. To swap two IDs, edit both rows before reviewing.

Use **Review changes** to check IDs and affected connections. Inside a subgraph, edit the local number. For example, changing the inner ID in `189:162` to `602` produces `189:602`. A shared definition affects all its instances. Clicking a node name centers the canvas on that node or its outer subgraph.

- **Save workflow copy** creates a separate editable JSON file in the root of the server's Workflows list. Existing names are refused. Open the copy to continue editing it.
- **Export API** downloads a `.api.json` copy for external apps. Update any mappings in those apps separately.
- The archive icon downloads the latest original saved by the editor in this browser's storage. The next save or export attempt replaces that single backup.

The editor leaves the open canvas unchanged. Copies keep Live Preview and update its selected sampler ID. Existing workflows with the old standalone ID editor still load, and copies omit that standalone utility. Ordinary ComfyUI Save keeps the original IDs. Pending edits live only in the editor until you save a copy or export. Refreshing the list discards them. Check third-party widgets that store IDs in their own custom data, since the editor preserves unrecognized fields.

The prebuilt browser extension is included. To rebuild after modifying `id-editor/` or `selectors/`, run `npm ci`, `npm test`, and `npm run build:ids` in the repository root.

## Local paths

### Shared thumbnail folder

To use numbered folders, put one absolute folder path in `ComfyUI/Basement/thumbnail_root.txt` without quotes. Create the folder first. `BASEMENT_THUMBNAIL_ROOT` overrides that file. The preset library follows this shared location until you choose a different one. The folder picker saves its choice in `ComfyUI/Basement/prompt_library.json` and detects existing numbered folders such as `Line 1`. Ordinary folders use the standard PNG card layout. `BASEMENT_VISUAL_ROOT` takes priority and makes the picker read-only. Model previews still use the shared folder.

| Folder under the shared root | Used for |
| --- | --- |
| Line 1 | Camera Angle, Camera Framing, Composition and Lighting |
| Line 2 | Scene presets and Themes covers |
| Line 3 - Line 6 | Individual character and composition folders |
| Line 7/Location | Locations grouped by setting |
| diffusion_models and loras | Previews matching registered model names |

Choose a numbered folder in **New preset** or **Preset Importer**. Empty custom folders appear as destinations. For pictures already in place, use **Write file comments** on a PNG, JPEG or WebP. A plain comment makes it a preset. An image without text stays out of the roll. The importer can only see the folder name, so check the destination when working with an external folder that has the same name as a library folder.

Each numbered custom folder is an independent wildcard group. Choose its full path to roll it. The general **Custom** pool excludes these groups. The picker follows line numbers and the final string follows the wires. Use a **Line** separator on the first builder for each new line.

Model previews use the registered relative filename with an image extension or a preview suffix. A first-level folder link can point to a registered model library. Missing shared previews fall back to the model's sibling image or LoRA Manager. Staged renders and model folders stay out of the prompt picker.

**BasementUI Compare Sheet** defaults to `Compare/compare` under ComfyUI output. See [approved folders](#approved-folders-in-211) for other destinations.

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
category, tags, original byte size, and file names. Seed/steps/dimensions/byte size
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
