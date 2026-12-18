"""Desktop entry point with subprocess worker dispatch"""

import sys
import traceback

from src import game_paths

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        if len(sys.argv) < 3:
            raise ValueError("Missing worker name")

        worker = sys.argv[2]
        arguments = sys.argv[3:]

        for stream in (sys.stdout, sys.stderr):
            if stream is not None and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace", write_through=True)

        if worker == "audio-library":
            from src.audio_library import worker as audio_worker
            return audio_worker(arguments)

        if worker == "cli":
            from src.cli import main as cli_main

            sys.argv = ["main.py", *arguments]
            return cli_main()

        if worker == "install":
            from blender.install_addon import install

            if len(arguments) != 1:
                raise ValueError("The install worker requires a Blender path")
            install(arguments[0])
            return 0

        if worker == "environment-preview":
            from app_runtime import application_directory
            from desktop.preview_cache import prepare_preview
            from src.environment import ENVIRONMENT_ASSETS

            if len(arguments) != 2:
                raise ValueError("Environment preview requires a game folder and model UID")

            game, uid = arguments
            asset = ENVIRONMENT_ASSETS.get(int(uid, 16))
            if asset is None:
                raise ValueError(f"Unknown environment model {uid}")

            asset.source(game, application_directory() / game_paths.ASSET_DATABASE)
            prepare_preview(game, asset.uid, operator=asset)
            return 0

        if worker == "elite-preview":
            from desktop.preview_cache import prepare_preview
            from src.elite_skins import read_elite_outfits

            if len(arguments) != 2:
                raise ValueError("Elite preview requires a game folder and outfit UID")

            game, raw_uid = arguments
            uid = int(raw_uid, 16)
            matches = [outfit for outfit in read_elite_outfits(game) if outfit.uid == uid]
            if len(matches) != 1:
                raise ValueError(f"Unknown or ambiguous Elite outfit {uid:016X}")

            prepare_preview(game, uid, operator=matches[0])
            return 0

        if worker == "gadget-preview":
            from src.gadgets import get_gadget, validate_gadget
            from desktop.preview_cache import prepare_preview

            if len(arguments) != 2:
                raise ValueError("Gadget preview requires a game folder and model UID")

            gadget = get_gadget(int(arguments[1], 16))
            validate_gadget(arguments[0], gadget)
            prepare_preview(arguments[0], gadget.uid, operator=gadget)
            return 0

        if worker == "preview":
            from desktop.preview_cache import prepare_preview

            if len(arguments) != 2:
                raise ValueError("Preview worker requires a game folder and operator UID")
            prepare_preview(arguments[0], int(arguments[1], 16))
            return 0

        if worker == "audit":
            from devtools.audit.runner import main as audit_main

            return audit_main(arguments)

        if worker == "audit-gallery":
            from devtools.audit.gallery import main as gallery_main

            return gallery_main(arguments)

        raise ValueError(f"Unknown worker: {worker}")

    from desktop.gui import main as gui_main

    return gui_main()

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)