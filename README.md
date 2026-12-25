# claude-ad-studio

A 10 s, 1080x1920 smartwatch ad that builds itself in GitHub Actions: one AI watch photo, two Kontext camera angles, three AI video shots, a studio music track, and a Remotion edit.

Latest video: https://github.com/Tester27-dev/claude-ad-studio/releases/download/latest-ad/ad-video-ios.mp4

1. Add a repository secret named `HF_TOKEN` (Settings → Secrets and variables → Actions). Use a fine-grained Hugging Face token with only "Make calls to Inference Providers": it is sent to the Spaces the scripts call.
2. Run **Actions → Render ad video** (it also runs on every push to `main`).

The release notes and run summary show which source made each photo, clip and the music. Free ZeroGPU quota (5 GPU-minutes a day) may not cover one run, so a run can fall back to still-image camera moves while still passing. Successful AI results are cached: run it again after the quota resets to fill in the rest.

Music is from [Mixkit](https://mixkit.co/free-stock-music/) under its Stock Music Free License (online ads allowed; not TV or radio). The last-resort backup is listed as CC0 in [Arnav12S/music-files](https://github.com/Arnav12S/music-files).

To use your own watch photo, force-add it: `git add -f assets/shot1.png`.

Local: `npm install`, then `npm run assets` and `npm run render`.
