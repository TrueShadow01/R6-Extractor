# Third-party software

R6 Forge Extractor uses third-party software for its desktop interface,
3D preview, texture processing, audio decoding and archive decompression.

Each component retains its respective copyright and license terms.
The project's GPLv3 license does not replace these terms.

The versions listed below correspond to the 1.3.0 Windows build environment.

## Python

The standalone application includes CPython 3.11.9.

- License: Python Software Foundation License and associated notices
- License file: `licenses/Python-LICENSE.txt`
- Website: https://www.python.org/

## Qt and Qt for Python

The desktop interface uses Qt 6.12.0, PySide6 6.12.0 and Shiboken6 6.12.0.

These components are distributed under their applicable open-source
licenses. Individual Qt modules and bundled third-party components
may have additional licensing requirements.

Qt WebEngine includes Chromium and other third-party software.
Qt Multimedia also includes multimedia decoding libraries.

Qt and PySide6 are dynamically loaded from `_internal`. Users may
modify or replace these libraries under their applicable licenses.
Replacement libraries must be binary-compatible with this build.

- [Qt 6.12.0 source](https://download.qt.io/archive/qt/6.12/6.12.0/)
- [PySide6 and Shiboken6 source](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/)
- [Qt licensing](https://doc.qt.io/qt-6/licensing.html)
- [Qt for Python notices](https://doc.qt.io/qtforpython-6/licenses.html)
- [Qt WebEngine licensing](https://doc.qt.io/qt-6/qtwebengine-licensing.html)

## Pillow

Pillow 13.0.0 is used for texture decoding, image processing
and texture conversion.

- License: MIT-CMU
- License file: `_internal/pillow-13.0.0.dist-info/licenses/LICENSE`
- Source: https://github.com/python-pillow/Pillow

## Three.js

The integrated 3D viewer uses Three.js r180, including GLTFLoader,
OrbitControls and BufferGeometryUtils.

- License: MIT
- Copyright: 2010–2025 Three.js Authors
- Repository license: `viewer/vendor/LICENSE`
- Standalone license: `_internal/viewer/vendor/LICENSE`
- Source: https://github.com/mrdoob/three.js/tree/r180

## vgmstream

Audio preview and WAV conversion use the vgmstream command-line
decoder, revision r2117.

The decoder runs as a separate executable and uses additional
audio decoding libraries.

- Repository license: `third_party/vgmstream-win64/COPYING`
- Standalone license: `_internal/third_party/vgmstream-win64/COPYING`
- Source: https://github.com/vgmstream/vgmstream
- Release: https://github.com/vgmstream/vgmstream/releases/tag/r2117

### Audio dependencies

| Component | License | License file |
| --- | --- | --- |
| LibAtrac9 | MIT | `LibAtrac9.LICENSE` |
| CELT 0.6.1 | BSD-style | `celt-0.6.1.COPYING` |
| CELT 0.11.0 | BSD-style | `celt-0.11.0.COPYING` |
| libogg | BSD-3-Clause | `libogg-1.3.5.COPYING` |
| libvorbis | BSD-3-Clause | `libvorbis-1.3.7.COPYING` |
| mpg123 | LGPL-2.1 | `mpg123-1.31.1.COPYING` |
| Opus | BSD-style | `opus-1.3.1.COPYING` |
| Speex | BSD-style | `speex-1.2.1.COPYING` |

The listed license files are located in `licenses/vgmstream/`.

The FFmpeg libraries are documented separately below.

### Custom Windows build

R6 Forge Extractor uses a custom 64-bit build of vgmstream r2117.

G.719 decoding is disabled at compile time. The corresponding
external decoder library is excluded from the distribution.

The following codecs remain enabled:

- MPEG audio
- Ogg Vorbis
- FFmpeg
- G.722.1
- ATRAC9
- CELT
- Speex

The decoder was compiled using CMake and Microsoft Visual Studio
with the following configuration:

- `BUILD_CLI=ON`
- `BUILD_FB2K=OFF`
- `BUILD_WINAMP=OFF`
- `BUILD_XMPLAY=OFF`
- `USE_G719=OFF`
- `USE_FFMPEG=ON`

The build uses the FFmpeg headers and import definitions supplied
with the upstream Windows source distribution.

- [Original source code](https://github.com/vgmstream/vgmstream/tree/71e2361042531fe767fb98300cf8c1ee95e539a0)
- [Build instructions](https://github.com/vgmstream/vgmstream/blob/r2117/doc/BUILD.md)

## FFmpeg

R6 Forge Extractor uses two separate FFmpeg distributions:

- FFmpeg 5.1.2 through vgmstream for audio decoding.
- FFmpeg 9.0.1 through Qt Multimedia for audio playback.

Both distributions use dynamically linked FFmpeg libraries licensed
under the GNU LGPL version 2.1 or later.

The vgmstream distribution also includes libopus 1.3.1.
The Qt Multimedia distribution includes additional third-party
components, including code from zlib, libjpeg and Boost.

Individual components retain their applicable licenses.

### License files

- `licenses/vgmstream/ffmpeg.COPYING.LGPLv2.1`
- `licenses/vgmstream/ffmpeg.COPYING.LGPLv3`
- `licenses/vgmstream/opus-1.3.1.COPYING`
- `licenses/qt-ffmpeg/`

### Upstream sources

- [FFmpeg 5.1.2](https://github.com/FFmpeg/FFmpeg/tree/n5.1.2)
- [FFmpeg 9.0.1](https://github.com/FFmpeg/FFmpeg/tree/n9.0.1)
- [vgmstream build instructions](https://github.com/vgmstream/vgmstream/blob/r2117/doc/BUILD-LIB.md)
- [Qt Multimedia attribution](https://github.com/qt/qtmultimedia/tree/v6.12.0/src/3rdparty/ffmpeg)
- [FFmpeg licensing](https://ffmpeg.org/legal.html)

## Oodle

R6 Forge Extractor uses the Oodle runtime (`oo2core_8_win64.dll`)
for Kraken-compressed game data.

Oodle is proprietary software developed by RAD Game Tools.
Its use and redistribution are governed by its own license terms.

The runtime is separate from the project's GPLv3 license.

- Website: https://www.radgametools.com/oodle.htm

## PyInstaller

The standalone Windows application is packaged using PyInstaller
6.22.3 and includes its bootloader.

PyInstaller is distributed under the GNU GPL with a special
exception covering applications packaged with its bootloader.

- Source: https://github.com/pyinstaller/pyinstaller
- Licensing: https://pyinstaller.org/en/stable/license.html

## License texts

The standalone distribution includes the following license files:

- `licenses/Python-LICENSE.txt`
- `licenses/GPL-3.0.txt`
- `licenses/LGPL-3.0.txt`

Additional component licenses and attribution files are included in:

- `licenses/vgmstream/`
- `licenses/qt-ffmpeg/`

Other dependency notices are retained alongside their respective
bundled libraries.

## Redistribution

Redistributors must preserve applicable copyright notices and
license texts and satisfy the corresponding source distribution
requirements of each component.

Matching application source code and build configuration should
be published alongside binary releases.

## External software and game assets

Rainbow Six Siege and its game assets are not distributed with
R6 Forge Extractor.

Blender is installed separately by the user. The included Blender
integration scripts allow the application to communicate with a
compatible Blender installation.

All trademarks and third-party assets remain the property of
their respective owners.