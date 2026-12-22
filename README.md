# Stinger Studio

Make OBS stinger transitions out of your own images. Drop in emotes, logos, stickers
or anything else, pick a style, hit Generate. Out comes a transparent WebM that goes
straight into OBS. Works for normal and vertical streams. Everything runs locally on
your PC.
<img width="1166" height="813" alt="image" src="https://github.com/user-attachments/assets/ad5a0a80-f1a5-4da9-8a15-ad074a2ca875" />
<img width="1166" height="813" alt="image" src="https://github.com/user-attachments/assets/245fad5b-8d2f-4876-8b69-c2668cb32f5f" />

## A.I Disclaimer

I do not claim to be a programmer or having made this. Yes, I prompted Claude and
reviewed, tested, self QA'd and tweaked. I knew what the outcomes should be and
understand the issues enough to be able to redirect Claude to be able to fix as I do
have an IT background. I completely understand if you do not trust this project but I
wanted to make it clear that I originally made this for just myself and decided to share
incase someone else was interested. I do not claim to be the creator, I just gave
prompts and if it was good, I went with it.

## What it does

- **Any images** - drop in PNGs, GIFs or animated WebP. Transparent backgrounds look
  best. Animated ones keep playing while they fly across the screen.

- **New layout, old layout** - the new screen puts everything in one tidy list with
  plain names. If you liked the old one, click **Old layout** at the top. Your settings
  stay as they are and the app remembers which one you picked.

- **Vertical streams** - under Video pick Horizontal, Vertical or Both. Both makes one
  file of each, ready for a horizontal and a vertical scene.

- **Fifteen styles** - rain, burst, swipe, spiral, swarm, rows, columns, downpour,
  zoom, wipe, shockwave, vortex, popcorn, wave and shatter. Rain, swipe, wipe, wave
  and downpour can be aimed left, right, up or down. The first four also take a
  separate direction out, so they can come in from the left and leave downward.

- **44 effects, no images needed** - pick one from the Effects list and hit
  Generate. They are grouped in the list:
  - Natural: smoke, water, ink drop, lightning, clouds, rain on glass, snow, bubbles,
    sand, aurora
  - Digital: static, glitch, pixelate, matrix code, hologram, signal loss, datamosh
  - Retro: VHS tracking, CRT turn off, film burn, film grain, channel flip, 8 bit wipe
  - Shapes: circle wipe, iris close, diamond wipe, blinds, tiles flip, radial sweep,
    page turn, curtain, glass shatter, portal swirl, zoom blur
  - Colour: paint splatter, liquid paint, colour bars, blob morph
  - Gamer: warp speed, speed lines, energy burst, loading bar, health bar, lag spike

  Most effects have hue and saturation sliders to match your channel colours. The
  flat colour ones (circle, iris, diamond, blinds, tiles, radial, page, curtain,
  loading bar, health bar) get a colour picker for each colour instead, and blinds
  can be one solid colour or a gradient. Static, smoke and snow also get a tint.
  Water, smoke, clouds, blinds, diamond, VHS, hologram, matrix, page, liquid,
  loading bar and health bar can be aimed in a direction. Ink and paint splatter let
  you pick how many drops, down to one big one. Random colours picks new colours,
  and the dice shuffles the layout.

- **Effect behind images**: pick any effect to play behind your images. Smoke behind
  falling emotes, ink behind a burst, and so on. It runs on the same timing, so both
  cover the screen at the same moment. The effect gets its own direction and colours.

- **Favourite effects**: hit the star next to an effect and it goes into a Favourites
  group at the top of both effect lists. Favourites are kept between restarts.

- **Undo and shortcuts**: Ctrl+Z and Ctrl+Y undo and redo any change, images too. Space
  plays or pauses, the arrow keys step one frame, Ctrl+Enter generates and Ctrl+S
  saves.

- **Live preview** - runs the same maths as the real render, so what you see is what
  you get. Scrub through it or let it loop.

- **Size and amount** - sliders for how big the images are, how many of them, how long
  the clip runs (1 to 10 seconds), and how random the sizes should be.

- **Logo** - drop a logo that lands on top at the moment the screen is covered, then
  leaves with everything else. Ten entry animations and a nine point placement grid.

- **Sound** - add an mp3 or wav with volume and fade out. It plays along with the
  preview so you can line it up before you render.

- **Weighting** - click an image thumbnail to make it show up two or three times as
  often as the others.

- **Presets** - save every setting under a name. Six come built in.

- **Update check** - the app looks at the Releases page when it starts and puts a
  banner across the top when there is a newer version. Hit Not now and it stops asking
  about that one.

- **Generate every style** - tick the styles you want and it makes one file for each, so
  you can try them all. Then it saves them to a folder. You can stop part way and keep
  the ones that are done.

The app tells you the transition point in milliseconds, which is the one number OBS
needs. There is a Copy button next to it.

## Install

1. Download **StingerStudio.exe** from [Releases](https://github.com/TheITStreamer/Stinger-Studio/releases/latest).
2. Run it. Windows may warn about an unknown publisher, this is normal for a small
   unsigned app.
3. The app checks for new versions on startup and shows a banner when one is out.

### Building it yourself

You only need this if you would rather build from source. Install Python 3 from
python.org, tick **Add python.exe to PATH** on the first installer screen, then double
click **build.bat**. It installs what it needs, downloads ffmpeg and builds the app.
You end up with `dist\StingerStudio.exe`, which is the whole app with ffmpeg inside it.

The exe icon comes from `S.png`. Swap that file for your own and build again, or run
`python make_icon.py` to rebuild `icon.ico` on its own.

## Use it

1. Double click **StingerStudio.exe**. Nothing to install, it just opens.
2. Drag your images into the box.
3. Pick a style and set the sliders. Watch the preview.
4. Click **Generate transition**, then **Save file**.
5. In OBS: **Scene Transitions > + > Stinger**, pick the file, and paste in the
   transition point the app showed you.

## Good to know

- Output is a VP9 WebM with alpha, which is what OBS stingers want. MOV (ProRes 4444)
  and a zipped PNG sequence are also there if you are taking it into an editor.
- **WebM with track matte** puts the stinger on the left and a black and white matte on
  the right. In OBS tick **Use a Track Matte** and pick the side by side layout. The
  new scene then shows up behind the images as they pass, rather than all at once,
  and there is no transition point to set.
- For a vertical file in OBS you need the Aitum Vertical plugin. Add the file in its
  Vertical Scene Transitions dock.
- Resolutions go up to 4K, frame rates up to 120.
- The seed number decides the layout. Same seed and same settings gives you the exact
  same file every time. Hit the dice to roll a new one.
- Your presets live at `%APPDATA%\StingerStudio\presets.json` and survive restarts. A
  copy is kept next to it as `presets.json.bak`.
- Favourite effects are kept in `%APPDATA%\StingerStudio\settings.json`.
- The last folder you saved to is remembered at `%APPDATA%\StingerStudio\settings.json`.
- A PNG sequence has no audio track, so a sound gets skipped for that format. The app
  tells you when that happens.
- If the ffmpeg download during the build fails, grab
  `ffmpeg-master-latest-win64-gpl.zip` from the BtbN FFmpeg-Builds releases page and
  copy `bin\ffmpeg.exe` into a folder called `bin` next to build.bat, then run
  build.bat again.
- Windows only. The same code can target Mac but a Mac app has to be built on a Mac.

## Running from source

```
pip install -r requirements.txt
python app.py
```

**NOTE:** Needs ffmpeg on your PATH, or an `ffmpeg.exe` in a `bin` folder next to
`app.py`.

The render engine also runs on its own without the window:

```
python engine.py --images a.png b.png --style wave --out stinger.webm \
    --direction right --direction-out down
```

Put an effect behind the images, or make a track matte file:

```
python engine.py --images a.png b.png --style rain --fx-layer smoke --out stinger.webm
python engine.py --images a.png b.png --style burst --format matte --out matte.webm
```

Effects need no images:

```
python engine.py --style smoke --out smoke.webm --hue 40 --saturation 120
```

`python engine.py --help` lists every option.

To check nothing broke after a change, run `python tests/check.py`. It makes sure every
style covers the whole screen when the scenes switch and leaves it empty at the start and
end, for horizontal and vertical.
