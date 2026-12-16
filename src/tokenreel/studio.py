"""Local-only minimal storyboard preview and rendering studio."""
from pathlib import Path
from tempfile import mkdtemp

from .segment import needs_files, plan


def launch():
    import json

    import gradio as gr

    def preview(script):
        return json.dumps([s.__dict__ for s in plan(script)], indent=2)

    def render_video(script, narrate, captions):
        from .render import render
        if not script.strip() or len(script) > 20000:
            raise ValueError("enter 1-20000 characters")
        scenes = plan(script)
        if len(scenes) > 40 or any(needs_files(s) for s in scenes):
            raise ValueError("use at most 40 text/code/math/flow scenes")
        root = Path(mkdtemp(prefix="tokenreel-studio-"))
        video, _ = render(scenes, root, audio=narrate, burn=captions)
        return str(video)

    with gr.Blocks(title="TokenReel Studio") as app:
        script = gr.Textbox(label="Editable script", lines=10)
        narrate = gr.Checkbox(label="Narration (offline Kokoro unless TOKENREEL_TTS picks a cloud voice)")
        captions = gr.Checkbox(label="Burn captions", value=True)
        scene_json = gr.Code(label="Storyboard preview", language="json")
        video = gr.Video(label="Rendered video")
        gr.Button("Preview scenes").click(preview, script, scene_json)
        gr.Button("Render").click(render_video, [script, narrate, captions], video)
    app.launch(server_name="127.0.0.1", share=False)
