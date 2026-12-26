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

The bundled distribution includes additional audio decoding
libraries, including FFmpeg, LibAtrac9, CELT, G.719, mpg123,
Speex and Vorbis.

These libraries retain their individual licenses and copyrights.

- Repository license: `third_party/vgmstream-win64/COPYING`
- Standalone license: `_internal/third_party/vgmstream-win64/COPYING`
- Source: https://github.com/vgmstream/vgmstream
- Release: https://github.com/vgmstream/vgmstream/releases/tag/r2117

## FFmpeg

The vgmstream distribution includes FFmpeg 5.1.2.
The Qt Multimedia runtime uses a separate FFmpeg 9.0.1 build.

The inspected FFmpeg libraries identify their license as GNU LGPL
version 2.1 or later. Additional codec libraries retain their
respective license terms.

- Website: https://ffmpeg.org/
- Source: https://ffmpeg.org/download.html
- Licensing: https://ffmpeg.org/legal.html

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

Additional notices are retained alongside their respective
bundled dependencies.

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