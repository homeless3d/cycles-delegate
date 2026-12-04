# Run by Houdini when its UI is ready (scripts/python/uiready.py), the entry point of the viewport test (tests/run_viewport_test.sh).
# It hands control to the driver (tests/viewport/drive.py) from an event-loop callback, because the GUI must keep pumping events.
import os
import runpy
import traceback

import hou

DRIVER = os.environ.get("HOU_CYCLES_VIEWPORT_DRIVER")

if DRIVER and hou.isUIAvailable():
    state = {"gen": None}

    def pump():
        try:
            if state["gen"] is None:
                state["gen"] = runpy.run_path(DRIVER)["steps"]()
            next(state["gen"])
        except StopIteration:
            hou.ui.removeEventLoopCallback(pump)
        except Exception:
            traceback.print_exc()
            hou.ui.removeEventLoopCallback(pump)
            with open(os.environ.get("HOU_CYCLES_VIEWPORT_LOG", "/dev/stderr"), "a") as f:
                f.write("DRIVER CRASH\n" + traceback.format_exc())

    hou.ui.addEventLoopCallback(pump)
