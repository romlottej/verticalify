# Verticalify

Turns a wide video into an upright one (1080 x 1920). It finds the cuts, works out who or what each shot is about, and puts an upright window over it. You check the shots it was not sure of, and get a finished video plus a Premiere project with your wide original in it.

Everything runs on your own computer. Nothing is uploaded.

## How it decides

For every shot, in this order:

1. **Who is speaking.** It finds the faces and compares the lips with the sound.
2. **What is sharp, moves by itself or stands out by colour**, when there is no face. The movement of the camera is taken out first.
3. **The middle**, when nothing stands out. Such a shot is marked for you to check.

The window stands still unless the subject walks out of it. Then it follows calmly.

## Start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and [ffmpeg](https://ffmpeg.org/download.html).

- Windows: double-click `start.bat`
- Mac (macOS 15 or newer): double-click `start.command`. On Macs with an Intel processor the lip comparison is left out, so it takes the biggest face instead.
- Linux: run `./start.command`

The first start downloads the Python parts and takes longer. If there is no program window on your system, it opens in the browser.

## Use

1. Drop in a video or a folder. In a browser, paste the path instead.
2. Go through the list of shots to check. Drag the window, pick the other person, come closer, split the shot, or show the whole picture over a blurred copy of itself. One correction can go to all shots from the same angle.
3. Press **Make the upright video**.

The result is a new folder beside your original:

```
My talk vertical/
  My talk vertical.mp4     the finished video with the original sound
  My talk vertical.xml     project for Premiere: File, Import
  Footage/My talk.mp4      your original, for the project
```

In the project the wide original is cut into its shots, and every crop is an ordinary Scale and Position you can change. Shots nobody checked have a marker. On the same disk the original in the package is a second name for the same file, so it takes no extra space. Editing that file in place would change both.

## What it does not do well

- One person per shot. If the speaker changes inside a long wide shot, split it and pick the other person.
- People with their back to the camera are not seen as people.
- Slow fades are not found as cuts.
- A slowly moving camera can count as several angles, so "also for shots from the same angle" may miss some.

In a 100 minute interview with two people it framed the speaker in 48 of the 54 shots that showed both of them. That is one video, measured by comparing with the voices; yours can differ.

## Tests

```
uv sync --extra window --extra speaker
uv run playwright install chromium
uv run pytest -n auto
```

## Licence

MIT, see [LICENSE](LICENSE).

## Parts by others

See [THIRD_PARTY.md](THIRD_PARTY.md).
