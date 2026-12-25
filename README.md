# claude-ad-studio

A 10 s, 1080x1920 smartwatch ad that builds itself in GitHub Actions: three AI product shots, a music track, and a Remotion edit.

Latest video: https://github.com/Tester27-dev/claude-ad-studio/releases/download/latest-ad/ad-video-ios.mp4

1. Add a repository secret named `HF_TOKEN` (Settings → Secrets and variables → Actions). Use a fine-grained Hugging Face token with only "Make calls to Inference Providers": it is sent to the Spaces the scripts call.
2. Run **Actions → Render ad video** (it also runs on every push to `main`).

The run summary shows which source made each photo, clip and the music. Free ZeroGPU quota is limited, so a run can fall back to still-image camera moves and a stock track while still passing.

Fallback music is listed as CC0 in [Arnav12S/music-files](https://github.com/Arnav12S/music-files).

To use your own photos, force-add them: `git add -f assets/shot1.png`.

Local: `npm install`, then `npm run assets` and `npm run render`.
