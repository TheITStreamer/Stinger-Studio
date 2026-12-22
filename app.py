#!/usr/bin/env python3
"""
app.py: the Stinger Studio desktop app.

Opens a native window wrapping the HTML UI. The UI calls into the `Api` class
below via pywebview's JS bridge. The bridge saves uploaded images to a temp
folder, runs the render engine, and returns the finished file's path.

Presets live outside the temp folder (%APPDATA%/StingerStudio on Windows) so
they survive restarts.

Run directly:  python app.py
Build to exe:  see build.bat
"""
import base64
import json
import multiprocessing
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import webbrowser

# CRITICAL on Windows / frozen exe: must run before anything spawns a process.
# Without this, each render worker re-launches the whole app window (fork bomb).
multiprocessing.freeze_support()

import webview

import engine

# Bump this when you cut a release. The app compares it against the newest tag
# on the Releases page and shows a banner when there is a newer one.
APP_VERSION = "1.2.0"

REPO = "TheITStreamer/Stinger-Studio"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_LIST = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
# open_url only ever opens links on this host, so a bad reply from the API
# can't be used to send someone somewhere else
ALLOWED_URL_PREFIX = f"https://github.com/{REPO}"


def parse_version(s):
    """'v1.2.3' -> (1, 2, 3). Stops at the first part that isn't a number, so
    tags like 1.2.0-beta compare as 1.2.0."""
    s = (s or "").strip().lstrip("vV")
    parts = []
    for chunk in re.split(r"[.\-+_]", s):
        if chunk.isdigit():
            parts.append(int(chunk))
        else:
            break
    return tuple(parts) or (0,)


def resource_path(rel):
    """Resolve a path that works both in dev and inside a PyInstaller bundle."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def locate_ffmpeg():
    """Prefer a bundled ffmpeg (next to the exe / in the bundle), else PATH."""
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    # bundled alongside the frozen exe
    candidates = [
        resource_path(os.path.join("bin", name)),
        resource_path(name),
    ]
    # also next to the actual executable when frozen
    if getattr(sys, "frozen", False):
        candidates.insert(0, os.path.join(os.path.dirname(sys.executable), "bin", name))
    for c in candidates:
        if os.path.isfile(c):
            return c
    return name  # fall back to PATH


def config_dir():
    """Per-user config folder, created on demand. Never the temp workdir."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    d = os.path.join(base, "StingerStudio")
    os.makedirs(d, exist_ok=True)
    return d


# Shipped presets. These always exist and can't be deleted.
BUILTIN_PRESETS = {
    "Fast punch": {
        "style": "burst", "duration": 2.5, "hold": 0.04, "density": 2.4,
        "emotePx": 150, "res": "1920x1080", "fps": 60, "quality": 26,
        "inFrac": 0.45, "easing": "overshoot", "direction": None,
        "outline": 0, "outlineColor": "#000000", "shadow": False, "fmt": "webm",
        "volume": 100, "fadeOut": False,
    },
    "Slow flood": {
        "style": "rain", "duration": 6.0, "hold": 0.16, "density": 2.6,
        "emotePx": 180, "res": "1920x1080", "fps": 30, "quality": 28,
        "inFrac": 0.55, "easing": "smooth", "direction": "down",
        "outline": 0, "outlineColor": "#000000", "shadow": True, "fmt": "webm",
        "volume": 100, "fadeOut": True,
    },
    "Curtain wipe": {
        "style": "wipe", "duration": 4.0, "hold": 0.1, "density": 2.2,
        "emotePx": 170, "res": "1920x1080", "fps": 60, "quality": 24,
        "inFrac": 0.5, "easing": "smooth", "direction": "right",
        "outline": 3, "outlineColor": "#ffffff", "shadow": False, "fmt": "webm",
        "volume": 100, "fadeOut": True,
    },
    "Chaos bounce": {
        "style": "swarm", "duration": 4.0, "hold": 0.06, "density": 3.0,
        "emotePx": 140, "res": "1920x1080", "fps": 60, "quality": 28,
        "inFrac": 0.4, "easing": "bounce", "direction": None,
        "outline": 2, "outlineColor": "#000000", "shadow": True, "fmt": "webm",
        "volume": 100, "fadeOut": False,
    },
    "Popcorn pop": {
        "style": "popcorn", "duration": 4.0, "hold": 0.08, "density": 2.6,
        "emotePx": 160, "res": "1920x1080", "fps": 60, "quality": 26,
        "inFrac": 0.5, "easing": "smooth", "direction": None,
        "outline": 0, "outlineColor": "#000000", "shadow": False, "fmt": "webm",
        "volume": 100, "fadeOut": True,
    },
    "Glass break": {
        "style": "shatter", "duration": 5.0, "hold": 0.1, "density": 2.4,
        "emotePx": 170, "res": "1920x1080", "fps": 60, "quality": 26,
        "inFrac": 0.45, "easing": "smooth", "direction": None,
        "outline": 0, "outlineColor": "#000000", "shadow": True, "fmt": "webm",
        "volume": 100, "fadeOut": False,
    },
}


TEMP_PREFIXES = ("stinger_app_", "stinger_bake_", "stinger_png_")


def sweep_old_temp(days=2):
    """Remove temp folders that earlier versions left behind. Only ours, and
    only old ones, so a second copy of the app that is open is left alone."""
    root = tempfile.gettempdir()
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        if name.startswith(TEMP_PREFIXES):
            p = os.path.join(root, name)
            try:
                if (os.path.isdir(p)
                        and time.time() - os.path.getmtime(p) > days * 86400):
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass


def plain_error(e):
    """Turn the common file errors into something a person can act on."""
    if isinstance(e, PermissionError):
        return ("That file is locked. If OBS is using it, save with a "
                "different name.")
    if isinstance(e, FileNotFoundError):
        return "That folder or file isn't there any more."
    if getattr(e, "errno", None) == 28:
        return "The drive is full."
    return str(e) or type(e).__name__


def write_json(path, data):
    """Save without ever leaving a half written file. The new file is written
    next to the old one and then swapped in, and a copy is kept as .bak."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    try:
        shutil.copyfile(path, path + ".bak")
    except OSError:
        pass


def read_json(path):
    """Read a dict. A damaged file falls back to the .bak copy, and is put
    aside so the next save can't replace the good backup with it."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        pass
    except OSError:
        return {}
    except ValueError:
        try:
            os.replace(path, path + ".damaged")
        except OSError:
            pass
    try:
        with open(path + ".bak", "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class Api:
    """Methods here are callable from JS as window.pywebview.api.<name>(...)."""

    def __init__(self):
        self.workdir = tempfile.mkdtemp(prefix="stinger_app_")
        self.presets_path = os.path.join(config_dir(), "presets.json")
        self.settings_path = os.path.join(config_dir(), "settings.json")
        self.batch_files = []
        self._last = None               # the finished render, ready to save
        self._run = 0
        self._stop = threading.Event()
        self._busy = threading.Lock()
        self._files_lock = threading.RLock()
        # content hash -> file on disk, so an image crosses the bridge once
        self.assets = {}
        self.assetdir = os.path.join(self.workdir, "emotes")
        os.makedirs(self.assetdir, exist_ok=True)
        engine.FFMPEG = locate_ffmpeg()

    # ---------------- version / updates ----------------
    def version(self):
        return {"version": APP_VERSION, "releases": RELEASES_PAGE}

    @staticmethod
    def _get_json(url):
        req = urllib.request.Request(url, headers={
            "User-Agent": f"StingerStudio/{APP_VERSION}",
            "Accept": "application/vnd.github+json",
        })
        with urllib.request.urlopen(req, timeout=6) as r:
            return json.load(r)

    def check_update(self):
        """Ask GitHub for the newest release and say whether it beats this one.

        Never raises and never blocks the UI for long. Anything that goes wrong
        comes back as {"ok": False} with a plain reason, so the banner stays
        hidden but the version chip can still tell you what happened."""
        data = None
        why = ""
        try:
            data = self._get_json(RELEASES_API)
        except Exception as e:
            why = str(e)

        # /releases/latest ignores pre-releases and drafts, so a test release
        # marked pre-release looks exactly like no release at all. Fall back to
        # the full list and take the highest version number in it.
        if not data:
            try:
                items = [i for i in (self._get_json(RELEASES_LIST) or [])
                         if not i.get("draft")]
                if items:
                    data = max(items, key=lambda i: parse_version(
                        i.get("tag_name") or ""))
                    why = ""
            except Exception as e:
                why = why or str(e)

        if not data:
            if "404" in why:
                why = ("No releases found. A private repo, or a release still "
                       "saved as a draft, both look like this.")
            return {"ok": False, "error": why or "No releases found."}

        tag = (data.get("tag_name") or "").strip()
        if not tag:
            return {"ok": False, "error": "That release has no tag."}
        url = data.get("html_url") or RELEASES_PAGE
        if not url.startswith(ALLOWED_URL_PREFIX):
            url = RELEASES_PAGE
        return {
            "ok": True,
            "update": parse_version(tag) > parse_version(APP_VERSION),
            "current": APP_VERSION,
            "latest": tag.lstrip("vV"),
            "tag": tag,
            "url": url,
            "prerelease": bool(data.get("prerelease")),
            "skipped": self._read_settings().get("skipUpdate") == tag,
        }

    def skip_update(self, tag):
        """Remember that this version was dismissed so it stops nagging."""
        try:
            self._set_setting("skipUpdate", tag)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_url(self, url):
        """Open a link in the real browser, not inside the app window."""
        try:
            if not str(url).startswith(ALLOWED_URL_PREFIX):
                return {"ok": False, "error": "That link is not allowed."}
            webbrowser.open(url)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---------------- capability probes ----------------
    def styles(self):
        return engine.ALL_STYLES

    def options(self):
        """Everything the UI needs to build its selects."""
        return {
            "styles": engine.STYLES,
            "effects": engine.EFFECTS,
            "directions": engine.DIRECTIONS,
            "directional": engine.DIRECTIONAL,
            "easings": engine.EASINGS,
            "formats": engine.FORMATS,
            "ext": engine.EXT,
        }

    def ffmpeg_ok(self):
        """Quick check the render backend is usable; surfaced in the UI."""
        try:
            subprocess.run([engine.FFMPEG, "-version"],
                           capture_output=True, check=True,
                           **engine.sp_kwargs())
            return {"ok": True, "path": engine.FFMPEG}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---------------- uploads ----------------
    # Files cross the bridge once and are then addressed by content hash.
    # Re-rendering with the same images sends no image data at all.
    def have_hashes(self, hashes):
        """Tell the UI which of these it still needs to upload."""
        return {"ok": True, "missing": self._missing(hashes or [])}

    def sync_assets(self, items):
        """items: [{hash, name, dataUrl}]. Only new hashes need a dataUrl."""
        try:
            for it in items or []:
                h = it.get("hash")
                if not h or not self._missing([h]):
                    continue
                data_url = it.get("dataUrl")
                if not data_url:
                    continue
                raw = base64.b64decode(data_url.split(",", 1)[1])
                ext = os.path.splitext(it.get("name", ""))[1] or ".bin"
                p = os.path.join(self.assetdir, h[:32] + ext)
                with open(p, "wb") as f:
                    f.write(raw)
                self.assets[h] = p
            return {"ok": True, "have": len(self.assets)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _missing(self, hashes):
        return [h for h in hashes
                if h and not os.path.isfile(self.assets.get(h, ""))]

    def _resolve(self, payload):
        """Turn the payload's hash lists into file paths.

        Returns (paths, audio_path, logo_path) or raises KeyError listing what
        the UI has to send again."""
        em_hashes = payload.get("emoteHashes") or []
        audio_h = payload.get("audioHash") or None
        logo_h = payload.get("logoHash") or None
        miss = self._missing(list(em_hashes) + [audio_h, logo_h])
        if miss:
            raise KeyError(miss)
        return ([self.assets[h] for h in em_hashes],
                self.assets.get(audio_h) if audio_h else None,
                self.assets.get(logo_h) if logo_h else None)

    # ---------------- rendering ----------------
    def _shapes(self, payload):
        """[(name ending, width, height)] for the shapes that were asked for."""
        w, h = (int(x) for x in payload.get("res", "1920x1080").split("x"))
        shape = payload.get("shape") or "h"
        out = []
        if shape != "v":
            out.append(("", w, h))
        if shape in ("v", "both"):
            out.append(("_vertical", h, w))
        return out

    def _build_args(self, payload, paths, audio_path, logo_path=None):
        seed = payload.get("seed")
        try:
            seed = int(seed) if seed not in (None, "") else None
        except (TypeError, ValueError):
            seed = None
        return dict(
            images=paths,
            fps=int(payload.get("fps", 30)),
            duration=float(payload.get("duration", 5.0)),
            hold=float(payload.get("hold", 0.08)),
            density=float(payload.get("density", 2.0)),
            emote_px=int(payload.get("emotePx", 160)),
            seed=seed,
            bg_test=False,
            in_frac=float(payload.get("inFrac", 0.5)),
            direction=payload.get("direction") or None,
            direction_out=payload.get("directionOut") or None,
            easing=payload.get("easing", "smooth"),
            quality=int(payload.get("quality", 28)),
            audio=audio_path,
            fmt=payload.get("fmt", "webm"),
            outline=int(payload.get("outline", 0) or 0),
            outline_color=payload.get("outlineColor", "#000000"),
            shadow=bool(payload.get("shadow", False)),
            logo=logo_path,
            logo_size=float(payload.get("logoSize", 22.0)),
            logo_anchor=payload.get("logoAnchor", "mc"),
            logo_dx=float(payload.get("logoDx", 0.0)),
            logo_dy=float(payload.get("logoDy", 0.0)),
            logo_in=payload.get("logoIn", "pop"),
            logo_out=payload.get("logoOut") or None,
            size_variety=float(payload.get("sizeVariety", 0) or 0) / 100.0,
            weights=payload.get("weights") or None,
            volume=float(payload.get("volume", 100) or 0) / 100.0,
            fade_out=bool(payload.get("fadeOut", False)),
            hue=float(payload.get("hue", 0) or 0),
            saturation=float(100 if payload.get("saturation") is None
                             else payload.get("saturation")) / 100.0,
            tint=payload.get("tint") or "#ffffff",
            colours=payload.get("colours") or None,
            gradient=bool(payload.get("gradient", True)),
            drops=int(payload.get("drops") or 12),
            fx_layer=payload.get("fxLayer") or None,
            fx_direction=payload.get("fxDirection") or None,
        )

    def _tell(self, js):
        """Run a line of script in the window. Never lets a render fail."""
        try:
            window.evaluate_js(js)
        except Exception:
            pass

    def _progress(self, call):
        """A progress callback that only speaks up when the number changes.
        Talking to the window once per frame slowed long renders down."""
        last = [None]

        def on_progress(stage, done, total):
            pct = int(done * 100 / total) if total else 0
            if (stage, pct) != last[0]:
                last[0] = (stage, pct)
                self._tell(call(stage, pct))
        return on_progress

    def cancel(self):
        """Stop the render that is running. Its call returns 'cancelled'."""
        self._stop.set()
        return {"ok": True}

    def generate(self, payload):
        """Render a stinger, or two when both shapes are wanted.

        Returns {ok, transition_ms, frames, count, seed, bytes, ...} or
        {ok: False, error}."""
        if not self._busy.acquire(blocking=False):
            return {"ok": False, "error": "Still working on the last one."}
        try:
            self._stop.clear()
            style = payload.get("style", "rain")
            if not payload.get("emoteHashes") and style not in engine.EFFECTS:
                return {"ok": False, "error": "Add at least one image first, "
                                              "or pick one of the effects."}
            try:
                paths, audio_path, logo_path = self._resolve(payload)
            except KeyError as miss:
                return {"ok": False, "missing": miss.args[0],
                        "error": "Image data went missing. Sending it again."}
            args = self._build_args(payload, paths, audio_path, logo_path)
            if args["seed"] is None:
                args["seed"] = random.randrange(2 ** 31)
            fmt = args["fmt"]
            if fmt == "png":
                args["audio"] = None
            ext = engine.EXT.get(fmt, ".webm")

            # a new name every time, so the last finished file is still there
            # to save if this one gets cancelled
            self._run += 1
            shapes = self._shapes(payload)
            files = []
            r = {}
            with engine.Session() as session:
                for i, (ending, w, h) in enumerate(shapes):
                    out = os.path.join(self.workdir,
                                       f"stinger_{self._run}{ending}{ext}")
                    r = engine.build(
                        out=out, style=style, width=w, height=h,
                        session=session, cancel=self._stop.is_set,
                        progress=self._progress(
                            lambda stage, pct, _i=i:
                            "window.__stingerProgress && window."
                            f"__stingerProgress('{stage}',{pct},{_i + 1},"
                            f"{len(shapes)})"),
                        **args)
                    files.append((out, ending))
            old = self._last
            self._last = {"files": files, "fmt": fmt, "style": style}
            for p, _ in (old or {}).get("files", []):
                try:
                    os.remove(p)
                except OSError:
                    pass
            r.pop("out", None)
            r.update(ok=True, files=len(files),
                     bytes=sum(os.path.getsize(p) for p, _ in files),
                     audio_dropped=bool(audio_path) and fmt == "png")
            return r
        except engine.Cancelled:
            return {"ok": False, "cancelled": True}
        except Exception as e:
            return {"ok": False, "error": plain_error(e),
                    "trace": traceback.format_exc()}
        finally:
            self._busy.release()

    def generate_all(self, payload):
        """Render the current settings once for each style in payload.styles.

        The images are prepared once and the same workers are kept for every
        file. A style that fails is reported at the end, and the ones that
        worked can still be saved."""
        if not self._busy.acquire(blocking=False):
            return {"ok": False, "error": "Still working on the last one."}
        try:
            self._stop.clear()
            try:
                paths, audio_path, logo_path = self._resolve(payload)
            except KeyError as miss:
                return {"ok": False, "missing": miss.args[0],
                        "error": "Image data went missing. Sending it again."}
            args = self._build_args(payload, paths, audio_path, logo_path)
            fmt = args["fmt"]
            if fmt == "png":
                args["audio"] = None
            ext = engine.EXT.get(fmt, ".webm")

            # pin the seed once: otherwise an unset seed would be rolled again
            # for every style and the files wouldn't share a layout
            if args["seed"] is None:
                args["seed"] = random.randrange(2 ** 31)

            wanted = payload.get("styles")
            styles = [st for st in engine.ALL_STYLES
                      if (wanted is None or st in wanted)
                      and (paths or st in engine.EFFECTS)]
            if not styles:
                return {"ok": False, "error": "Pick at least one style. The "
                                              "image styles need images."}
            shapes = self._shapes(payload)
            colours = payload.get("allColours") or {}
            total = len(styles) * len(shapes)

            self._run += 1
            outdir = os.path.join(self.workdir, f"batch_{self._run}")
            os.makedirs(outdir, exist_ok=True)
            results, made, failed = [], [], []
            cancelled = False
            n = 0
            with engine.Session() as session:
                for style in styles:
                    mine = dict(args)
                    # direction and colours belong to the style they were
                    # picked for. Everything else uses its own.
                    if style != payload.get("style"):
                        mine["direction"] = mine["direction_out"] = None
                    mine["colours"] = colours.get(style)
                    if style in engine.effects.DEFAULT_COLOURS:
                        mine["hue"], mine["saturation"] = 0.0, 1.0
                    for ending, w, h in shapes:
                        n += 1
                        out = os.path.join(outdir,
                                           f"stinger_{style}{ending}{ext}")
                        try:
                            r = engine.build(
                                out=out, style=style, width=w, height=h,
                                session=session, cancel=self._stop.is_set,
                                progress=self._progress(
                                    lambda stage, pct, _n=n, _s=style:
                                    "window.__stingerBatch && window."
                                    f"__stingerBatch({_n},{total},'{_s}',"
                                    f"'{stage}',{pct})"),
                                **mine)
                        except engine.Cancelled:
                            cancelled = True
                            break
                        except Exception as e:
                            failed.append({"style": style,
                                           "error": plain_error(e)})
                            continue
                        results.append({"name": os.path.basename(out),
                                        "transition_ms": r["transition_ms"]})
                        made.append(out)
                    if cancelled:
                        break

            if not made:
                shutil.rmtree(outdir, ignore_errors=True)
                if cancelled:
                    return {"ok": False, "cancelled": True}
                return {"ok": False, "error": failed[0]["error"]}
            if self.batch_files:
                shutil.rmtree(os.path.dirname(self.batch_files[0]),
                              ignore_errors=True)
            self.batch_files = made
            return {"ok": True, "files": results, "count": len(made),
                    "failed": failed, "stopped": cancelled,
                    "seed": args["seed"], "format": fmt,
                    "audio_dropped": bool(audio_path) and fmt == "png"}
        except Exception as e:
            return {"ok": False, "error": plain_error(e),
                    "trace": traceback.format_exc()}
        finally:
            self._busy.release()

    def _shutdown(self):
        """Stop any render and clear the temp folder. Runs as the app closes."""
        self._stop.set()
        if self._busy.acquire(timeout=15):
            self._busy.release()
        shutil.rmtree(self.workdir, ignore_errors=True)

    # ---------------- saving ----------------
    def _read_settings(self):
        with self._files_lock:
            return read_json(self.settings_path)

    def _set_setting(self, key, value):
        try:
            with self._files_lock:
                data = read_json(self.settings_path)
                data[key] = value
                write_json(self.settings_path, data)
        except OSError:
            pass

    def get_layout(self):
        """Which screen to show: 'new' or 'old'."""
        return "old" if self._read_settings().get("layout") == "old" else "new"

    def set_layout(self, name):
        self._set_setting("layout", "old" if name == "old" else "new")
        return {"ok": True}

    def _last_dir(self):
        d = self._read_settings().get("lastSaveDir")
        return d if d and os.path.isdir(d) else None

    def _remember_dir(self, path):
        d = path if os.path.isdir(path) else os.path.dirname(path)
        if d and os.path.isdir(d):
            self._set_setting("lastSaveDir", d)

    def open_folder(self, path):
        """Show a saved file's folder in the system file manager."""
        try:
            d = path if os.path.isdir(path) else os.path.dirname(path)
            if not d or not os.path.isdir(d):
                return {"ok": False, "error": "Folder not found."}
            if os.name == "nt":
                os.startfile(d)                             # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", d])
            else:
                subprocess.Popen(["xdg-open", d])
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _dialog(self, kind, **kw):
        """Open a native dialog and return the chosen path, or None."""
        last = self._last_dir()
        if last:
            kw["directory"] = last
        types = getattr(webview, "FileDialog", None)
        if types is not None:
            which = types.SAVE if kind == "save" else types.FOLDER
        else:                                   # pywebview before version 6
            which = (webview.SAVE_DIALOG if kind == "save"
                     else webview.FOLDER_DIALOG)
        picked = window.create_file_dialog(which, **kw)
        if not picked:
            return None
        return picked if isinstance(picked, str) else picked[0]

    def save_last(self):
        """Ask where to save the finished render and copy it there. With both
        shapes, the vertical file goes next to the first one."""
        last = self._last
        if not last:
            return {"ok": False, "error": "Nothing to save yet."}
        ext = engine.EXT.get(last["fmt"], ".webm")
        filters = {
            ".webm": ("WebM video (*.webm)",),
            ".mov": ("QuickTime video (*.mov)",),
            ".zip": ("Zip archive (*.zip)",),
        }[ext]
        files = last["files"]
        name = "stinger_" + last["style"]
        if last["fmt"] == "matte":
            name += "_matte"
        if len(files) == 1:
            name += files[0][1]
        try:
            dest = self._dialog("save", save_filename=name + ext,
                                file_types=filters)
            if not dest:
                return {"ok": False, "cancelled": True}
            if not dest.lower().endswith(ext):
                dest += ext
            stem = dest[:-len(ext)]
            saved = []
            for i, (src, ending) in enumerate(files):
                to = dest if i == 0 else stem + ending + ext
                shutil.copyfile(src, to)
                saved.append(to)
            self._remember_dir(dest)
            return {"ok": True, "saved": saved, "folder": os.path.dirname(dest)}
        except Exception as e:
            return {"ok": False, "error": plain_error(e)}

    def save_all(self):
        """Pick a folder and copy every file from the last batch into it."""
        try:
            if not self.batch_files:
                return {"ok": False, "error": "Nothing to save yet."}
            folder = self._dialog("folder")
            if not folder:
                return {"ok": False, "cancelled": True}
            self._remember_dir(folder)
            saved, locked = 0, []
            for src in self.batch_files:
                name = os.path.basename(src)
                try:
                    shutil.copyfile(src, os.path.join(folder, name))
                    saved += 1
                except OSError:
                    locked.append(name)
            if not saved:
                return {"ok": False, "error": "None of the files could be "
                                              "saved there. Try another folder."}
            return {"ok": True, "folder": folder, "saved": saved,
                    "locked": locked}
        except Exception as e:
            return {"ok": False, "error": plain_error(e)}

    # ---------------- favourite effects ----------------
    def get_favourites(self):
        favs = self._read_settings().get("favouriteEffects") or []
        return {"ok": True,
                "favourites": [e for e in favs if e in engine.EFFECTS]}

    def set_favourites(self, favs):
        clean = []
        for e in favs or []:
            if e in engine.EFFECTS and e not in clean:
                clean.append(e)
        self._set_setting("favouriteEffects", clean)
        return {"ok": True, "favourites": clean}

    # ---------------- presets ----------------
    def _read_presets(self):
        with self._files_lock:
            return read_json(self.presets_path)

    def _write_presets(self, data):
        with self._files_lock:
            write_json(self.presets_path, data)

    def list_presets(self):
        user = self._read_presets()
        merged = []
        for name, cfg in BUILTIN_PRESETS.items():
            merged.append({"name": name, "settings": cfg, "builtin": True})
        for name in sorted(user):
            merged.append({"name": name, "settings": user[name], "builtin": False})
        return {"ok": True, "presets": merged, "path": self.presets_path}

    def save_preset(self, name, settings):
        name = (name or "").strip()
        if not name:
            return {"ok": False, "error": "Give it a name first."}
        if name in BUILTIN_PRESETS:
            return {"ok": False, "error": "That name belongs to a built-in preset."}
        try:
            data = self._read_presets()
            data[name] = settings
            self._write_presets(data)
            return self.list_presets()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def delete_preset(self, name):
        if name in BUILTIN_PRESETS:
            return {"ok": False, "error": "Built-in presets can't be deleted."}
        try:
            data = self._read_presets()
            data.pop(name, None)
            self._write_presets(data)
            return self.list_presets()
        except Exception as e:
            return {"ok": False, "error": str(e)}


window = None


def main():
    global window
    sweep_old_temp()
    api = Api()
    window = webview.create_window(
        f"Stinger Studio {APP_VERSION}",
        url=resource_path("ui.html"),
        js_api=api,
        width=1180, height=820,
        min_size=(900, 680),
        background_color="#0d0f14",
    )
    # stop a running render as soon as the window is on its way out
    window.events.closing += api._stop.set
    try:
        webview.start()
    finally:
        api._shutdown()


if __name__ == "__main__":
    # Belt and suspenders: canonical placement, must be the first call.
    multiprocessing.freeze_support()
    main()
