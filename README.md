# Rainbow Six Siege Forge Extractor

A Windows tool for exploring Rainbow Six Siege assets. Preview and export operators, Elite outfits, gadgets and environment models for Blender, inspect materials and textures or browse, listen to and export game audio.<br>
<sub>Your shareholders have no jurisdiction over our curiosity.</sub>
![R6 Forge Extractor desktop UI](docs/images/desktop-ui.png)

[![Latest Release](https://img.shields.io/github/v/release/TrueShadow01/R6-Extractor)](https://github.com/TrueShadow01/R6-Extractor/releases)
[![Downloads](https://img.shields.io/github/downloads/TrueShadow01/R6-Extractor/total)](https://github.com/TrueShadow01/R6-Extractor/releases)
[![License](https://img.shields.io/github/license/TrueShadow01/R6-Extractor)](LICENSE)

## Standalone setup

Requires 64-bit Windows, a local Rainbow Six Siege installation and a compatible Oodle runtime. Blender 4.5 LTS or Blender 5.x is required for the Blender import workflow. The standalone build runs without a separate Python installation.

1. Extract the entire release ZIP into a folder.
2. Keep `R6ForgeExtractor.exe`, `R6Worker.exe` and `_internal` together.
3. Launch **R6ForgeExtractor.exe**.
4. Open **Settings** (`Ctrl+,`) and select your Siege installation folder under **General**. The folder must contain `datapc64.forge`.
5. If you plan to use Blender, open **Settings → Blender** and select a detected installation or manually browse for `blender.exe`. The extractor prefers Blender 4.5 LTS when available, followed by the newest detected supported version.

Settings are saved automatically. Path indicators show whether the expected files were found.

## Oodle Installation

If the release includes `oo2core_8_win64.dll` beside
`R6ForgeExtractor.exe`, the application detects it automatically.
No `R6_OODLE_DLL` environment variable is needed.

If the DLL is missing, follow the manual setup below.

### Manual Oodle Setup

You can supply your own `oo2core_8_win64.dll`. Some games using Oodle include this DLL in their installation folders, you may already have a suitable copy in a game you own.

Place the DLL beside `R6ForgeExtractor.exe` or set `R6_OODLE_DLL` to its full path.

For example, launch from PowerShell:

```powershell
$env:R6_OODLE_DLL = "C:\Path\To\oo2core_8_win64.dll"
.\R6ForgeExtractor.exe
```

## Browse and export models

Open **Settings → General** and click **Build / Update Asset Index** before preparing your first model. Repeat this after game updates.

The asset database is stored in `output/r6-assets.sqlite` beside the executables.

### Operators, Elite outfits and gadgets

1. Open the **Operators** workspace and click **Load Operators**.
2. Search for an operator or filter by **Attackers** and **Defenders**.
3. Select an operator.
4. Use the dropdown below the viewport to choose the default outfit, an available Elite outfit or an operator gadget.
5. Click **Load Preview** to inspect the model.
6. Click **Export** and choose a destination.

### Environment models

Open the **Environment** workspace to browse supported assets across three categories:

- **Map props and equipment:** cameras, barricades, reinforcements, defusers and other props.
- **Attacker gadgets:** breach charges, claymores, grenades and other shared equipment.
- **Defender gadgets:** deployable shields, barbed wire, Nitro Cells, bulletproof cameras and other shared equipment.

Select an asset and use **Load Preview** or **Export**.

### Export structure

```text
<destination>/<asset-name>/
    body/<model-UID>/
    head/<model-UID>/
    gadget/<model-UID>/
    environment/<model-UID>/
```

Only folders relevant to the selected asset are created. Exports include glTF geometry, binary buffers and available textures.

### Open in Blender

1. Close Blender and open **Settings → Blender**.
2. Select a detected Blender installation or browse for `blender.exe`, then click **Install R6 Blender Add-On**. Install the add-on separately for each Blender version you use and repeat after importer updates.
3. Select a successfully exported asset.
4. Optionally configure **Blender Options** next to the **Open** button.
5. Click **Open**.

Available Blender options:

- **Create experimental IK controls:** adds optional posing controls to supported operator rigs.
- **Save as portable .blend:** packs textures into the Blender file and opens the Scripting workspace with an embedded R6 Export Report. Saved files can be reopened without the original export folder or the R6 Blender add-on.

Existing portable Blender files can be overwritten after confirmation.

Closing the extractor waits for active indexing, export or installation operations to finish.

## Find, preview and export audio

1. Open the **Audio** workspace. On first use, the extractor scans your Siege installation and saves the sound catalog for future sessions.
2. Search by subtitle, event name, stream key or archive. Try `shock wire` to find Bandit tutorial dialogue.
3. Filter the results using **All sounds**, **With labels** or **Unnamed**.
4. Double-click a sound or click **Play** to listen. Use **Pause**, **Stop** and the seek bar to control playback.
5. Select multiple sounds using Ctrl-click or Shift-click.
6. Choose an export format and click **Export selected**.

| Format | Description |
|---|---|
| WAV | Decoded audio suitable for playback and editing |
| WEM | Original Wwise audio stream |

Hover over a sound to view its full available label, archive, stream key and file size.

Sounds without readable labels remain searchable by stream key or archive. Exported files are grouped into subfolders by source archive.

Use **Extract from archive...** to extract sounds directly from an individual soundmedia or soundbank archive.

## Blender import

The add-on imports geometry and applies the existing materials. Ordinary glTF import does not apply the helper's shaders.

To import an existing export manually, use **File → Import → Rainbow Six Siege Operator** in Blender. Select the operator folder containing `body` and `head`.

**Supported Blender versions:** Blender 4.5 LTS and Blender 5.x.

Compatibility has been verified with Blender 4.5.5 and 5.1.1.

### FK posing

The default import workflow combines supported operator armatures into a single FK rig while preserving the original skin weights and joint transforms.

Bones are organized into three collections:

- **Body:** primary posing bones, including limbs, fingers and the head where available.
- **Face:** facial bones and applicable mechanical head controls.
- **Helpers:** additional deformation and supporting bones.

The importer adjusts bone display lengths and enables **In Front** for easier selection.

Enter Pose Mode and rotate the selected head bone with `R`. Depending on the operator, it may retain its imported name or be named `R6_Head`.

Operators without a unified head control may use separate facial or mechanical controls. Blender displays a warning when head setup is incomplete.

Switching between Rest Position and Pose Position preserves the imported model's alignment on supported rigs.

## Experimental IK Support

*IK support is experimental and optional.*

### Enabling Experimental IK Support

Open **Blender Options** next to the **Open** button and enable **Create experimental IK controls** before opening an exported operator. The option is disabled by default and unavailable for gadgets and environment models.

On supported rigs, use the controls in Blender's Object Mode:

- Move the `R6_Pelvis_…` circle with **G** to adjust body position or crouch
- Rotate the pelvis with **R** to adjust hip orientation
- Rotate the `R6_Torso_…` circle with **R** to lean or twist the upper body
- Reset pelvis and torso adjustments with **Alt + G** and **Alt + R**
- Hand and foot targets remain stationary during body movement. Keep poses within the limbs' reach
- Move hand and foot cubes with **G**
- Rotate hand and foot cubes with **R**
- Reset control positions with **Alt + G** and rotations with **Alt + R**
- Select all visible IK controls and use both shortcuts to restore the original pose
- Wrist rotation automatically distributes twist along supported forearm bones to reduce pinching around gloves and sleeves
- Knee poles automatically follow leg movement to reduce knee flipping
- Move knee spheres with **G** to adjust bending direction and reset their manual offset with **Alt + G**
- Move the `R6_ElbowPole_Left_…` and `R6_ElbowPole_Right_…` spheres with **G** to steer elbow bending while keeping the hands on their targets
- Move the `R6_Shoulder_Left_…` and `R6_Shoulder_Right_…` axis controls with **G** to adjust shoulder elevation and forward or backward movement
- Reset shoulder controls to their original position with **Alt + G**
- Move or rotate the larger `R6_HeadControl_…` sphere with **G** or **R**
- Supported neck bones automatically follow head movement and share rotational twisting
- Reset head position and rotation with **Alt + G** and **Alt + R**
- Use small head translations to avoid excessive stretching around collars and neck accessories

Supported head rigs also receive shorter bone displays. Head connection or control creation can fail independently of body IK. 

### Read any Blender warning before posing!

Save the scene as `.blend` to preserve controls and constraints. The manual **File → Import → Rainbow Six Siege Operator** add-on workflow imports models and materials but does **not** automatically create these controls.

## Known limitations

- Experimental IK support varies by operator. Some newer operators support body IK but cannot create head connections or controls.
- Shaders and preview lighting approximate the game appearance. Hair, visor effects and other material features may differ from the game. Operator-specific texture or material issues may remain.
- Invalid UV components are replaced with zero and reported in the log. Affected faces may have approximate texture placement.
- Model export uses LOD0 glTF geometry. Supported assets include default operator appearances, Elite outfits, operator gadgets and environment models.
- Elite outfit and gadget availability varies by operator. Some deployed gadget states and material effects are approximations.
- Animation extraction and GLB export are not supported.
- Audio names depend on available metadata and references. Some sounds remain unnamed.
- Game updates may change archive structures and asset references, requiring an extractor update.

## Running from source

64-bit Python 3.11 is recommended. Run the following commands from the project directory:

```powershell
py -3.11 -m pip install -r requirements-gui.txt
py -3.11 app.py
```

For source execution, place Oodle beside `main.py` or use `R6_OODLE_DLL`.

## Preview and material inspection

Select a model and click **Load Preview**. The first preview may take longer while geometry and textures are prepared. Subsequent previews use cached files when available.

### Viewport controls

| Control | Action |
|---|---|
| Left-click and drag | Orbit |
| Right-click and drag | Pan |
| Mouse wheel | Zoom |
| F or Fit | Reset camera |
| Shift-click | Inspect a material |

Use **View** to switch between camera presets, **Studio** to toggle studio lighting and contact shadows and **Reload** to reload the viewer while preserving the camera position.

### Material Inspector

Shift-click a surface to open the Inspector and capture the intersecting material layers.

- **Model** displays the selected asset's information and identifiers
- **Material** displays the shader UID, transparency mode and opacity factor
- **Textures** displays exported texture thumbnails, filenames and resolutions
- **Report** displays detailed shader properties, source uniforms and diagnostic information

Use **Copy report** to copy the material diagnostics when reporting an issue.

Material selection follows mesh geometry. Transparent overlays may also appear in the surface layer selector.

### Preview cache

Open **Settings → Storage** and click **Check unused previews** to review and remove unused cached previews. The currently displayed preview is protected.

## Command-line interface

The CLI also supports archive scanning, resumable raw extraction, catalogs and model discovery:

```powershell
py -3.11 main.py -h
py -3.11 -m unittest discover -s tests -v
```

The standalone CLI is available through:

```powershell
.\R6Worker.exe --worker cli -h
```

Tests use synthetic data and do not require game assets or Oodle.

## License and third-party assets

See [LICENSE](LICENSE) for the project license.

Rainbow Six Siege and its assets belong to Ubisoft. Game assets are
not distributed with this application. Bundled third-party components
retain their own licences. See [THIRD_PARTY.md](THIRD_PARTY.md).