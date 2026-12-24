# claude-ad-studio

A 10 s, 1080x1920 smartwatch ad that builds itself in GitHub Actions. No photo upload needed.

1. Add a repository secret named `HF_TOKEN` (Settings → Secrets and variables → Actions). Use a fine-grained Hugging Face token with only "Make calls to Inference Providers": it is sent to the Spaces the script calls.
2. Run **Actions → Render ad video** (it also runs on every push to `main`).
3. Download the `ad-video-mp4` artifact from the run.

The run summary shows which photo and video source was used. Free ZeroGPU quota is limited, so a run can fall back to a drawn product render and an ffmpeg camera push-in while still passing.

To use your own photo, force-add it: `git add -f assets/product.png`.

Local: `npm install`, then `npm run assets` and `npm run render`.
