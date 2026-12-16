<div align="center">

# TokenReel

**Write the script. Get a Short or Reel that animates your code, flows and math.**
Runs on your machine, with native generative model capabilities. No watermark, no accounts, no API keys.
Offline narration by default; cloud voices are there only if you opt in.

[![CI](https://github.com/sunilgentyala/tokenreel/actions/workflows/ci.yml/badge.svg)](https://github.com/sunilgentyala/tokenreel/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/tokenreel)](https://pypi.org/project/tokenreel/)
![License](https://img.shields.io/badge/license-Apache--2.0-blue)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)

<img src="assets/demo.gif" alt="TokenReel demo: text, flow, math and code scenes with burned-in captions" width="270">

[Quick start](#quick-start) | [Cloud voices](#cloud-voices-optional) | [Generative models](#native-generative-model-capabilities-experimental) | [Why it is different](#why-tokenreel-is-different) | [Give feedback](#feedback-and-show-your-video)

</div>

## What it does

Give it Markdown or plain text. TokenReel plans the scenes with NLP, then draws, narrates and
captions them for Shorts and Reels (1080x1920).

| Your text | Scene it becomes |
|---|---|
| Prose | **Explainer** card with keyword chips, optionally over moving b-roll |
| "First ... Then ... Finally ..." | **Flow** diagram with numbered steps and arrows |
| Equations and numbers (`x = n / m`, `O(1)`) | **Math** card, spoken as words ("n over m") |
| Fenced code blocks | **Code** panel with line numbers and syntax colors |
| `![caption](img.png)` on its own line | **Image** scene: slow zoom, blurred fill, narrated caption |

Plus offline narration (or an opt-in cloud voice), word-by-word highlighted captions, optional background music that ducks
under the voice, and an MCP server so an AI agent can make the video for you.

## Modes: what works today and what does not

| Mode | Status | How |
|---|---|---|
| **Text to video** | Works | `tokenreel render script.md`: scenes drawn from your text, offline narration, captions |
| **Code, flow and math to video** | Works | Fenced code, "first, then, finally" steps and equations get their own animated cards |
| **Text to AI video (b-roll)** | Optional, you install the model | `--broll-gen wan-mlx` or `wan-cuda` uses a local Wan2.1 text-to-video model for prose backgrounds |
| **Your clips to video** | Works | `--broll-dir my_clips` puts your own `.mp4` clips behind prose scenes |
| **Cloud narration** | Works, opt-in | `--tts openai` (or `elevenlabs`, `azure`, `google`) with your own API key. Scene text goes to that service; the default stays offline |
| **Text + music to video** | Works | `--music beat.mp3`, ducks under the narration |
| **Animated walkthrough** | Works | A ` ```walkthrough ` block over a diagram, screenshot or code: the camera glides and zooms to each step with a cursor, spotlight and numbered callout while the step is narrated. See [Animated walkthrough](#animated-walkthrough) |
| **Talking presenter (lip sync)** | Works | `--presenter` adds a guide whose mouth follows the narration. Mouth shapes come from the word timings, or from the audio with [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync) if you install it. `tokenreel lipsync voice.wav` makes a standalone talking clip. See [Talking presenter](#talking-presenter-and-lip-sync) |
| **Photo-real talking face** | Not built | Needs a GPU model such as LatentSync or MuseTalk. See [Credits and research](#credits-and-research) for why it is not in yet |
| **Image to video** | Works (pan and zoom) | Put `![caption](images/chart.png)` on its own line in your script. The image gets a slow zoom over a blurred fill, and the caption is narrated. AI image-to-video (Wan2.1 I2V) is planned as an optional backend; the MLX example's `img2video.py` needs a 14B model and about 39 GB of RAM, so it will stay optional |
| **Audio to video** | Works | `tokenreel audio voice.mp3`: transcribes your own recording locally with faster-whisper, plans scenes from what you said, and times captions to the real words. Your audio stays the soundtrack |
| **Native generative models (full-frame AI clips)** | Experimental, you install the model | `tokenreel generate "prompt"` and `tokenreel animate "prompt" --image ref.png` run a local Wan2.1 MLX model (Apple Silicon). CUDA, Wan2.2 and LTX are not yet implemented |
| **Video to video** | Not planned | Out of scope |
| **Auto-upload to YouTube or Instagram** | Not planned | You post the mp4 yourself |

Want one of the "not yet" rows sooner? [Say so in an issue](https://github.com/sunilgentyala/tokenreel/issues/new?template=feedback.yml).

## Why TokenReel is different

Most free video generators assemble stock footage under a voiceover, and many lean on online
voices or hosted AI services. That works for lifestyle clips. It falls apart for a technical
explainer, where the point is the code, the pipeline or the equation on screen.

| | TokenReel | Typical stock-footage generators |
|---|---|---|
| Shows your actual code, flow and math | Yes, drawn from your text | Rarely, footage is generic |
| Where your script goes | Stays on your machine, unless you pick a cloud voice | Often sent to hosted LLM or TTS services |
| Accounts and API keys | None by default (cloud voices use your own key) | Often needed |
| Watermark | None | Varies by tool |
| Install | `pip install tokenreel`, zero-dependency core | Larger stacks and web UIs |
| Untrusted scripts | ffmpeg hardened (confined paths, file-only protocol, timeouts) | Usually not a design goal |
| AI backgrounds | Optional, local Wan2.1 you install yourself | Mostly cloud APIs |

This is a comparison of design goals, not a claim that other tools are worse. If you want a
big template library and a web UI, those projects are a good fit. TokenReel is for people who
explain technical things and want the visuals to carry the explanation.

## How it helps

- **Developers and educators:** turn a README section, a blog post or a lesson into a 45 second
  explainer without opening an editor.
- **Teams with private material:** make internal or pre-release explainers with nothing leaving
  the laptop.
- **Creators who batch:** one script file in, one captioned vertical video out, scriptable from the
  CLI or from an agent.
- **Anyone tired of watermarks and subscriptions:** the output is yours, Apache-2.0 tool, no logo.

## Quick start

From a clone of this repo (for the example files), or just `pip install tokenreel` and use your own text.
Contributors: `pip install -e ".[dev]"`.

```bash
pip install tokenreel
tokenreel plan examples/demo.md      # scene plan as JSON, no extras needed
tokenreel srt examples/demo.md       # estimated captions
```

Silent preview video (needs [ffmpeg](https://ffmpeg.org) on PATH and the `render` extra):

```bash
pip install "tokenreel[render]"
tokenreel render examples/demo.md
```

Narrated video with captions burned in, each word highlighted as it is spoken
(`--plain-captions` for static captions):

```bash
pip install "tokenreel[render,tts,align]"
# download kokoro-v1.0.onnx and voices-v1.0.bin (about 350 MB) from the
# kokoro-onnx "model-files-v1.0" release into ~/.tokenreel/models
tokenreel render examples/demo.md --audio --align --burn
```

Output goes to `build/` as `out.mp4` and `captions.srt`.

## Cloud voices (optional)

Kokoro runs offline and stays the default. If you would rather use a hosted voice, pick one with
`--tts` (or `TOKENREEL_TTS`) and put your own API key in the environment. No extra package is
needed: requests use the Python standard library.

```bash
pip install "tokenreel[render,align]"     # no Kokoro model files needed for a cloud voice
export OPENAI_API_KEY=...                  # never commit keys; use your shell or a secrets manager
tokenreel render examples/demo.md --tts openai --voice nova --align --burn
```

| `--tts` | Key and settings | Default voice | `--voice` takes |
|---|---|---|---|
| `openai` | `OPENAI_API_KEY`; optional `TOKENREEL_OPENAI_MODEL` (default `gpt-4o-mini-tts`) and `TOKENREEL_OPENAI_BASE_URL` (any compatible https API) | `alloy` | a voice name such as `nova` or `coral` |
| `elevenlabs` | `ELEVENLABS_API_KEY`; optional `TOKENREEL_ELEVENLABS_MODEL` (default `eleven_multilingual_v2`) | Rachel (`21m00Tcm4TlvDq8ikWAM`) | a voice id from your voice library |
| `azure` | `AZURE_SPEECH_KEY` and `AZURE_SPEECH_REGION` (for example `eastus`) | `en-US-AvaMultilingualNeural` | any neural voice name |
| `google` | `GOOGLE_TTS_API_KEY` (an API key restricted to Cloud Text-to-Speech) | `en-US-Neural2-F` | any voice name |
| `edge` | no key; `pip install "tokenreel[edge]"` (the `edge-tts` package, which sends text to Microsoft's read-aloud service) | `en-US-AriaNeural` | a name such as `te-IN-ShrutiNeural` (female) or `te-IN-MohanNeural` (male); many languages |

Dialogue and other languages: pass several voices to alternate them scene by scene, and a caption font that has the glyphs, for example
`tokenreel render reel.md --tts edge --voice te-IN-ShrutiNeural,te-IN-MohanNeural --caption-font "Nirmala UI" --burn`.

`TOKENREEL_TTS_VOICE` sets a default voice for whichever engine you use. `tokenreel doctor` shows
which engine is chosen and which keys are still missing.

What to know before you switch:

- Each scene's spoken text is sent to the provider you chose, and their terms and pricing apply.
  The CLI prints a one-line notice whenever a cloud voice is used. Nothing is sent otherwise.
- Keys are read from the environment, sent only in request headers over https, and never
  written to disk, URLs or error messages. Redirects are refused so a key is never replayed to
  another host. Requests have a timeout, a response size cap and two retries on rate limits.
- All providers return 24 kHz mono audio, so captions, `--align`, `--burn` and `--music` work
  the same as with Kokoro.
- The MCP server uses a cloud voice only when its operator sets `TOKENREEL_TTS`; an agent cannot
  turn one on. A container started with `--network none` cannot reach a cloud voice.
- Adding another service means subclassing `tokenreel.cloud_tts.Provider` and registering it in
  `tokenreel.cloud_tts.PROVIDERS`.

```python
from tokenreel import cloud_tts

seconds = cloud_tts.get("azure").synth("Caches keep hot data close.", "scene.wav", voice="en-GB-SoniaNeural")
```

## Use it from an AI agent (MCP)

TokenReel ships an [MCP](https://modelcontextprotocol.io) server, `tokenreel-mcp`, so an agent
can plan and render videos for you. It runs locally over stdio.

```bash
pip install "tokenreel[mcp,render]"
claude mcp add tokenreel -- tokenreel-mcp        # Claude Code
```

Or in any MCP client config:

```json
{ "mcpServers": { "tokenreel": { "command": "tokenreel-mcp" } } }
```

| Tool | What it does |
|---|---|
| `plan_scenes` | Split text into scenes (text, flow, math, code) with keywords and flow steps |
| `make_captions` | Estimated SRT captions |
| `render_video` | Render an mp4 plus captions, optionally narrated, aligned and burned in |

Safety: the client never passes file paths. Output goes to `TOKENREEL_OUT` (default
`~/tokenreel-output`), one new folder per render, with a restricted file name. Input size and
scene count are capped.

### Sandboxed, fully offline (container)

Two images are published to GHCR:

| Image | Can do |
|---|---|
| `ghcr.io/sunilgentyala/tokenreel:latest` | plan, captions, silent renders |
| `ghcr.io/sunilgentyala/tokenreel:narrate` | everything, including narration, exact timings and burned captions (1.6 GB) |

The narration image has the small English recognizer baked in. The voice model
(`kokoro-v1.0.onnx`, `voices-v1.0.bin`, about 350 MB, see the quick start) is mounted, not baked:

```bash
claude mcp add tokenreel-sandbox -- docker run -i --rm --network none \
  -v ~/.tokenreel/models:/home/reel/.tokenreel/models:ro \
  -v ~/tokenreel-output:/home/reel/out \
  ghcr.io/sunilgentyala/tokenreel:narrate
```

`--network none` works: nothing needs the network at run time (unless you configure a cloud voice). Paths returned by
`render_video` are inside the container, so use `video_relative` and `captions_relative`
(relative to the mounted output folder).

## Image to video

```markdown
Most lookups never reach the database.

![Most lookups are served straight from the cache](images/cache-hit-rate.png)
```

```bash
tokenreel render examples/image.md --burn
```

<div align="center">
<img src="assets/demo_image.gif" alt="An image scene with a slow zoom and a caption" width="270">
</div>

Images must be `.png` or `.jpg` inside the script's folder (no absolute paths, no `..`). Each is
re-encoded to a clean PNG before ffmpeg sees it, which drops metadata and rejects files that are not
real images. The MCP server does not accept image lines, because agents cannot supply files.

## Animated walkthrough

Turn a diagram, a UI screenshot or a piece of code into a guided tour. Each step gets its own
narration; the camera glides and zooms to the part being explained, a cursor moves there and
clicks, everything else dims, and a numbered callout marks the spot.

<div align="center">
<img src="assets/demo_walkthrough.gif" alt="Walkthrough over an architecture diagram: the camera zooms to each box in turn, with a cursor, spotlight and numbered callout, and a talking guide in the corner" width="270">
</div>

Over an image, give each step a box in percent of the image (left, top, width, height). A step
with no box shows the whole picture:

````markdown
```walkthrough images/architecture.png
Here is the whole system at a glance.
[2, 36, 22, 24] Requests start at the client.
[28, 36, 23, 24] The load balancer spreads them across the app servers.
[80, 22, 18, 56] Hot reads come from the cache, the rest from the database.
```
````

Over code, put the code first, then a `---` line, then one step per line with the lines to
highlight (`[3]`, `[3-5]` or `lines 3-5`):

````markdown
```walkthrough python
def get(key):
    value = cache.get(key)
    if value is not None:
        return value
    return db.read(key)
---
[2-4] A hit is served straight from memory.
[5] A miss falls through to the database.
```
````

```bash
tokenreel render examples/walkthrough.md --burn
```

- Up to 12 steps per walkthrough; boxes are clamped to the image and the zoom is capped at 3x.
- Images follow the same rules as image scenes: `.png` or `.jpg` inside the script's folder,
  up to 25 MB. A walkthrough block with no steps after `---` is an ordinary code card.
- The MCP server takes code walkthroughs; image walkthroughs need files, so they are
  CLI only, like image scenes.
- Frames are drawn with Pillow and streamed to ffmpeg over a pipe (`-protocol_whitelist pipe`),
  so nothing extra is installed and no frame files pile up on disk.

## Talking presenter and lip sync

`--presenter` puts a small guide in the corner whose mouth moves with the narration. It works
with `render` and `audio`, offline:

```bash
tokenreel render script.md --audio --presenter --burn          # built-in guide
tokenreel render script.md --audio --presenter my_mouths/      # your own artwork
tokenreel audio voice.mp3 --presenter --presenter-side left
```

Mouth shapes use the nine-shape set popularised by Rhubarb Lip Sync (A to F, plus optional G, H
and X), which goes back to the classic Hanna-Barbera and Preston Blair mouth charts:

| Shape | Sound | Shape | Sound |
|---|---|---|---|
| A | closed: M, B, P | F | rounded: OO, W, Q |
| B | slightly open: most consonants, EE | G | F, V (teeth on lip) |
| C | open: EH, AE | H | long L |
| D | wide open: AA | X | rest, between words |
| E | slightly rounded: AO, ER | | |

Where the shapes come from (`--lipsync`):

- `words`: built in. Each word's letters are mapped to shapes and spread over the word's
  timing from narration or `--align`. Pauses rest the mouth. Fast, no install.
- `rhubarb`: runs [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync) (MIT, CPU)
  on each scene's audio, with the scene text as a hint. Better sync, especially for recorded
  voices. Install it from its releases page and put `rhubarb` on your PATH, or set
  `TOKENREEL_RHUBARB=/path/to/rhubarb`. `tokenreel doctor` shows whether it was found.
- `auto` (default): Rhubarb when installed, otherwise `words`.

Your own character: a folder with `A.png` to `F.png` (transparent PNG, up to 5 MB each), and
optionally `G.png`, `H.png` and `X.png`. Missing extended shapes fall back to B, C and A. The
images are re-encoded on load, so metadata is dropped and non-images are refused.

A standalone talking clip, for example to lay over a screen recording in your editor:

```bash
tokenreel lipsync voice.wav --out talk.mp4 --text script.txt
```

It renders a square clip on chroma green (`--background 00b140`, `--size 720`) with your voice
as the soundtrack. Word timings come from faster-whisper when installed, otherwise from
`--text`.

When a presenter is on, captions move aside so they do not run under the guide.

## Audio to video

Already recorded a voiceover or a podcast clip? Skip the script.

```bash
pip install "tokenreel[render,align]"
tokenreel audio voice.mp3 --burn
```

<div align="center">
<img src="assets/demo_audio.gif" alt="Video built from a spoken recording, with a flow diagram made from 'first, then, finally'" width="270">
</div>

- Transcription runs locally with faster-whisper. The model (about 75 MB for the default `tiny.en`)
  downloads once from the Hugging Face hub, then is cached.
- Scenes follow your speech: "first, then, finally" becomes a flow diagram, equations become math
  cards, long unpunctuated stretches are split into short scenes.
- Your original audio is the soundtrack. Add `--music beat.mp3` to put music under it.
- Accuracy: the tiny English model is fast but misses names and casing. For better results use
  `TOKENREEL_WHISPER_MODEL=small`. For other languages use `--language fr` (or `auto`) with a
  multilingual model such as `small`.
- Limits: `.mp3` or `.wav`, up to 200 MB and 10 minutes. The MCP server does not take audio files.

## Standalone transcription

Install `pip install "tokenreel[align]"` and FFmpeg. Transcribe locally without rendering a video:

```bash
tokenreel transcribe voice.mp3 --format txt --out transcript.txt
tokenreel transcribe voice.wav --format srt --out captions.srt
tokenreel transcribe voice.wav --format json
```

Formats: `txt`, `json` (word timestamps), `srt`, and `vtt`. The existing MP3/WAV, 200 MB and 10 minute limits apply. Model download is required on first use unless cached. For language auto-detection use a multilingual model (e.g. `TOKENREEL_WHISPER_MODEL=small`) and `--language auto`.

## Background music

```bash
tokenreel render script.md --audio --music beat.mp3 --music-volume 0.18
```

Your own `.mp3` or `.wav` (use royalty-free tracks). It loops to the video length and ducks under the
narration with sidechain compression. Without `--audio` it plays at the set level.

## AI b-roll backgrounds (optional)

Prose scenes can sit on a moving background. Code, math and flow cards stay opaque so they stay readable.

```bash
tokenreel doctor                                   # what is installed, what each feature needs
tokenreel render script.md --broll-dir my_clips    # your own .mp4 clips, cycled over prose scenes
```

<div align="center">
<img src="assets/demo_broll.gif" alt="An explainer card over a moving background clip" width="270"><br>
<sub>Compositing demo: the first scene sits on a moving background. The background here is a procedural gradient made with ffmpeg, not AI output.</sub>
</div>

Or generate clips with a local [Wan2.1 T2V-1.3B](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B)
install (Apache-2.0, no watermark). TokenReel never bundles or downloads the weights; it calls your install.

| Backend | Needs | Setup |
|---|---|---|
| `wan-mlx` | Apple Silicon Mac | `TOKENREEL_WAN_DIR` = `mlx-examples/video/wan2.1`; uses 8-bit weights and TeaCache |
| `wan-cuda` | NVIDIA GPU, about 8 GB VRAM | `TOKENREEL_WAN_DIR` = [Wan-Video/Wan2.1](https://github.com/Wan-Video/Wan2.1) checkout, `TOKENREEL_WAN_CKPT` = weights folder |

```bash
tokenreel render script.md --broll-gen wan-cuda --broll-max 2
```

Set `TOKENREEL_WAN_PYTHON` if the Wan environment is a separate venv. Generation is slow (minutes per
2 s clip on a fast GPU, far longer on a Mac), so clips are cached by prompt and settings and capped by
`--broll-max`. Clips are 480x832 portrait and are upscaled to 1080x1920. Prompts come from scene keywords
only, never the script text.

## Native generative model capabilities (experimental)

TokenReel can drive generative video models directly, with no cloud service. These are initial local workflows, not a complete video editor.

### Full-frame AI clips

Configure the MLX Wan2.1 checkout and model environment (Apple Silicon, `TOKENREEL_WAN_DIR`):

```bash
tokenreel generate "A spacecraft landing" --out clip.mp4
tokenreel animate "Slow camera motion" --image character.png --out animated.mp4
```

Reference-image animation does not guarantee identity consistency or lip sync. CUDA, Wan2.2 and LTX full-frame providers are not yet implemented. Model downloads may occur on first use.

### Reveals, paper storyboards and studio

```bash
pip install "tokenreel[render,paper,studio]"
tokenreel reveal "Client" "Load balancer" "Database" --out flow.mp4
tokenreel reveal "x + 2 = 5" "x = 5 - 2" "x = 3" --kind math --out math.mp4
tokenreel paper manuscript.pdf --out storyboard.md
tokenreel render storyboard.md --burn
tokenreel studio
```

Paper extraction is heuristic and extractive, not scientific summarization; review the storyboard before rendering. PDF extraction is text-only, with no OCR or figure extraction. The local studio previews scene JSON and renders an editable script; it does not yet provide a multitrack timeline. Reveals are stepwise, not LaTeX morphing or arbitrary graph animation. Studio output directories persist until removed by the user.

### Research asset bundles

Install `pip install "tokenreel[paper,render]"` and run:

```bash
tokenreel paper-assets manuscript.pdf --out research-bundle
tokenreel render research-bundle/storyboard.md --out build
# Optional: explicitly select the second column as numeric data
tokenreel paper-assets manuscript.docx --out table-bundle --chart-column 1
```

The bundle contains a reviewable storyboard, source SHA-256, DOI candidates, embedded PDF raster images with first encountered page numbers, detected PDF/DOCX tables as JSON, and optional zero-baseline bar charts. DOCX tables have no stable page number. Charts require explicit numeric-column selection and do not infer units or statistical significance. Inspect the results before rendering: vector figures, captions, OCR, equation parsing, and claim-level citations are not supported. Extraction is bounded to 30 assets, 100 PDF pages and 2000 cells per table. No network service is used.

## How it works

```
text / Markdown
  -> sentence + scene segmentation (code, math, flow, text) and keywords
  -> spoken-form normalization (digits and symbols become words)
  -> TTS (local kokoro-onnx, or an opt-in cloud voice)
  -> word timings (faster-whisper, local; or a calibrated estimate)
  -> frames (Pillow; walkthrough steps streamed through a pipe) -> hardened ffmpeg
  -> optional presenter track (mouth shapes from word timings or Rhubarb) overlaid
  -> mp4 + srt
```

Word-level timing matters because aligners give no time to bare digits or symbols, so
narration text is normalized to spoken words before alignment. When the recognizer hears a
different number of words than the script, its words are used for the captions as-is.

## Feedback and show your video

TokenReel is early and I read every message.

- Run `tokenreel feedback` for the links and a paste-ready environment line. Nothing is sent
  automatically.
- [Tell me what worked and what did not](https://github.com/sunilgentyala/tokenreel/issues/new?template=feedback.yml)
  (two minutes, one required question).
- [Show what you made or ask a question](https://github.com/sunilgentyala/tokenreel/discussions).
- If it saved you time, a star helps other people find it.

Usage numbers come only from public signals (stars, forks, issues, PyPI counts). There is no
tracking in the tool. See [TELEMETRY.md](TELEMETRY.md).

## Security and privacy

- Untrusted input is treated as hostile: paths are confined to a working directory, file
  types are allow-listed, ffmpeg runs with list arguments, `-protocol_whitelist file` and a
  timeout, and untrusted URLs never reach ffmpeg (see CVE-2023-6605 for why).
- Run rendering in a container, ideally with gVisor, with no network and resource limits.
- Releases ship a CycloneDX SBOM, build provenance attestations and Sigstore signatures.
- Cloud voices are off by default. When you choose one, only the spoken scene text is sent, over
  https, to that provider; API keys stay in the environment and redirects are refused.
- Telemetry is off by default and opt-in only. See [TELEMETRY.md](TELEMETRY.md).
- Report vulnerabilities privately. See [SECURITY.md](SECURITY.md).

## Design notes

- Rendering is our own frame generator plus ffmpeg, not Remotion. Remotion's license requires
  a paid company license for larger organizations, which would burden operators of a
  self-hosted tool.
- The core installs with zero dependencies. NLP, TTS, alignment and rendering are optional
  extras. Cloud voices use the standard library's HTTPS client, so they add no dependencies.

## Status and roadmap

Early alpha. Done: scene planning, flow diagrams, offline narration, opt-in cloud voices (OpenAI, ElevenLabs, Azure, Google, Edge with Telugu and many other languages), alternating dialogue voices, caption fonts, exact word timings,
burned-in captions with per-word highlighting, background music with ducking, optional b-roll, experimental local generative clips (Wan2.1 MLX), paper storyboards, research asset bundles, animated walkthroughs and a lip-synced talking presenter.
Next: step-by-step reveal inside walkthroughs, two-character dialogue with a presenter per voice, an optional GPU talking-face backend (LatentSync or MuseTalk), CUDA, Wan2.2 and LTX generative backends, scene transitions, caption style presets and safe zones, math typesetting, architecture
diagrams, more voices and languages, a 16:9 layout. Vote with a thumbs-up on issues you want first.

## Credits and research

The walkthrough and presenter were designed after a survey of existing tools. What was adopted,
and what was not:

- **Rhubarb Lip Sync** by Daniel S. Wolf, MIT license. TokenReel uses its mouth-shape set and
  its JSON output, and runs the `rhubarb` program as an optional external tool. No Rhubarb code
  is copied or bundled.
- **Mouth charts** by Preston Blair and the Hanna-Barbera studio, the source of the shape set.
- **Auto-zoom screen recorders** such as Screen Studio and the open-source Screenize
  (Apache-2.0) inspired the eased camera, cursor glide, click ripple and spotlight. Only the
  ideas were used; the drawing code is our own.
- **Photo-real lip sync** was evaluated and left out for now. LatentSync (Apache-2.0) and
  MuseTalk (MIT) give realistic faces but need an NVIDIA GPU with 8 GB or more and a video of a
  real face, so they fit as a future optional backend. Wav2Lip is non-commercial only, so it
  will not be used. Hosted services (Sync Labs, HeyGen, D-ID) would send your face and voice
  to a third party, which breaks the offline default.
- **Remotion, Motion Canvas and Manim** were considered for the camera work. Remotion's company
  license and the other two's heavier toolchains did not fit a zero-dependency core.

## Contributors

Thanks to everyone who has contributed code.

- [Suresh Kumar Darisi](https://github.com/darisisuresh): standalone `tokenreel transcribe` and input validation (#8), experimental generative, paper, reveal and studio tools (#9)
- [Akhila Kasturi](https://github.com/akhilakasturi): audio timeline preservation, render input validation and regression tests (#10), research asset bundles with PDF and DOCX figure and table extraction, source manifests and charts (#11)

## License

Apache-2.0. See [LICENSE](LICENSE).
