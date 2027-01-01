# Releasing and packaging

How the Python package and the standalone Linux binaries are built and
published. Build commands are also listed in [`AGENTS.md`](../AGENTS.md#commands).

## Version

Single source of truth: `__version__` in `f2pe/__init__.py` (currently
`0.1.0`). `pyproject.toml` reads it dynamically; the standalone build and the
AUR scripts parse it with `sed`. Bump it there and nowhere else.

## Python package (wheel + sdist)

```sh
python3 -m pip install build
python3 -m build --outdir dist-python
```

`MANIFEST.in` ships `README.md`, `AGENTS.md`, `docs/*.md`, `docs/screenshots`,
`languagepack.xml`, `udev/99-f2pe.rules` and the `f2pe` package in the sdist.
The vendor binary, firmware container, raw captures and `work/` are excluded.

## Standalone binaries (PyInstaller)

```sh
./packaging/build_in_docker.sh --all        # reproducible glibc 2.35 build (what CI uses)
./packaging/build_standalone.sh --all       # direct build on the host (Python ≥ 3.10, pip)
```

Flags: `--appimage`, `--deb`, `--all` (AppImage + deb; the tarball is always
built). Outputs land in `dist-standalone/`:

| output | content |
|---|---|
| `f2pe-options-<ver>-linux-x86_64.tar.gz` | portable prefix `bin/f2pe`, `lib/f2pe-gui` (+ `bin/f2pe-gui` symlink), `share/udev`, `share/applications`, `share/icons`, `README.md` |
| `f2pe-options-<ver>-x86_64.AppImage` | the same stage wrapped by `appimagetool` (downloaded on demand into `build-standalone/tools/`) |
| `f2pe-options_<ver>_amd64.deb` | the same stage installed under `/usr`, with a `postinst` that reloads udev |

How it works:

1. `build_standalone.sh` creates a build venv in `build-standalone/venv` and
   installs `pyinstaller` and `PySide6>=6.4`.
2. `packaging/f2pe-cli.spec` builds a onefile CLI from `packaging/entry_cli.py`.
3. `packaging/f2pe-gui.spec` builds a onedir GUI from `packaging/entry_gui.py`,
   excluding every PySide6 module except QtCore/QtGui/QtWidgets, and
   **filtering out `libexpat.so.1`** so the system libfontconfig loads on newer
   distros (Arch) without an ABI mismatch.
4. The stage directory is assembled, tarred, then optionally turned into an
   AppImage (`build_appimage.sh`) and a `.deb` (`build_deb.sh`, needs
   `dpkg-deb`).
5. `build_in_docker.sh` builds the image `f2pe-builder:ubuntu22.04` from
   `packaging/Dockerfile.ubuntu22.04` (override with `BUILD_IMAGE`) and runs
   step 1–4 inside it with the checkout mounted at `/src`.

Environment overrides: `OUT` (output dir, default `dist-standalone`),
`WORK` (scratch dir, default `build-standalone`), `PYTHON`, `BUILD_VENV`,
`APPIMAGE_TOOL_CACHE`.

## GitHub Actions

`.github/workflows/release.yml` runs on `workflow_dispatch` and on `v*` tags
(runner: `ubuntu-22.04`, Python 3.10):

1. `./packaging/build_in_docker.sh --all`
2. `python -m build --outdir dist-python`
3. uploads the tarball, AppImage, `.deb`, wheel and sdist as a workflow artifact
4. on a tag: creates a GitHub Release with those files attached
5. on a tag, if the `AUR_SSH_PRIVATE_KEY` secret is set: renders the AUR
   files and pushes them to `f2pe-options-bin`

To cut a release:

```sh
# bump f2pe/__init__.py __version__, commit, then:
git tag v0.1.0
git push origin v0.1.0
```

## AUR

Template: `packaging/aur/PKGBUILD.in` + `.SRCINFO.in`; rendered files are
committed in `packaging/aur/f2pe-options-bin/`.

```sh
./packaging/aur/update-aur.sh <owner/repo> [version] [tarball-or-sha256]
```

`version` defaults to `f2pe.__version__`; the third argument is the release
tarball (its sha256 is embedded) or a literal sha256. Re-run it after any
manual PKGBUILD edit so `.SRCINFO` matches `makepkg --printsrcinfo`.

Manual first publish (the workflow does the same when the secret is set):

```sh
git clone ssh://aur@aur.archlinux.org/f2pe-options-bin.git /tmp/f2pe-options-bin \
  || { mkdir /tmp/f2pe-options-bin && cd /tmp/f2pe-options-bin && git init -b master \
       && git remote add origin ssh://aur@aur.archlinux.org/f2pe-options-bin.git && cd -; }
cp packaging/aur/f2pe-options-bin/PKGBUILD packaging/aur/f2pe-options-bin/.SRCINFO \
   /tmp/f2pe-options-bin/
git -C /tmp/f2pe-options-bin add PKGBUILD .SRCINFO
git -C /tmp/f2pe-options-bin commit -m "Initial import: <version>"
git -C /tmp/f2pe-options-bin push origin master
```

The AUR package declares `license=('custom')` because the repository has no
`LICENSE` file yet — add one and update the template before wider distribution.
