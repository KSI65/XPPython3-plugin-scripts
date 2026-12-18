import os
import random
from collections import deque

import xp
import imgui
from XPPython3 import xp_imgui

# ---------------------------------------------------------------- settings
FONT_FILE = "Roboto-Regular.ttf"   # change to a file listed in the log if needed
FONT_SIZE = 18
HISTORY_SIZE = 10

RESERVED = {"0000", "1200", "2000", "7000", "7500", "7600", "7700"}

RANGES = {
    "IFR": (0o2100, 0o6777),
    "VFR": (0o0100, 0o1777),
}

TRANSPONDER_DREF = "sim/cockpit/radios/transponder_code"


def generate_squawk(flight_type, avoid=()):
    """Return a valid 4-digit octal squawk, avoiding reserved and recent codes."""
    lo, hi = RANGES[flight_type]
    while True:
        code = f"{random.randint(lo, hi):04o}"
        if code in RESERVED or code in avoid or code.endswith("00"):
            continue
        return code


class PythonInterface:
    def XPluginStart(self):
        self.Name = "Squawk Code Generator"
        self.Sig = "xppython3.squawk_code_generator"
        self.Desc = "ImGui rendered Squawk Code Generator for IFR and VFR"
        self.window = None
        self.menu_id = None
        self.parent_item = None
        self.dref = None
        self.font = None
        self.flight_type = "IFR"
        self.squawk = None
        self.auto_set = False
        self.status = ""
        self.history = deque(maxlen=HISTORY_SIZE)   # entries: (flight_type, code)
        return self.Name, self.Sig, self.Desc

    def XPluginEnable(self):
        self.dref = xp.findDataRef(TRANSPONDER_DREF)

        self.window = xp_imgui.Window(
            left=100, top=500, right=450, bottom=100,
            visible=0, draw=self.draw_window,
        )
        self.window.setTitle("Squawk Generator")
        self.load_font()      # needs the window's own imgui context, so after creation

        plugins_menu = xp.findPluginsMenu()
        self.parent_item = xp.appendMenuItem(plugins_menu, "Squawk Generator", 0)
        self.menu_id = xp.createMenu("Squawk Generator", plugins_menu, self.parent_item,
                                     self.menu_handler, None)
        xp.appendMenuItem(self.menu_id, "Show window", 1)
        return 1

    def XPluginDisable(self):
        try:
            if self.window is not None:
                self.window.delete()
        except Exception as e:
            print("Squawk: window delete failed:", e)
        self.window = None
        self.font = None

    def XPluginStop(self):
        pass

    def XPluginReceiveMessage(self, inFromWho, inMessage, inParam):
        pass

    def menu_handler(self, menuRef, itemRef):
        if self.window is not None:
            xp.setWindowIsVisible(self.window.windowID, 1)

    # ------------------------------------------------------------------ font
    def load_font(self):
        fonts_dir = os.path.join(xp.getSystemPath(), "Resources", "fonts")
        try:
            print("Squawk: fonts folder contains:", os.listdir(fonts_dir))
        except OSError:
            print("Squawk: fonts folder not found:", fonts_dir)
            return

        path = os.path.join(fonts_dir, FONT_FILE)
        if not os.path.exists(path):
            print(f"Squawk: {FONT_FILE} not found, using default font")
            return

        try:
            print("Squawk: window attributes:", dir(self.window))
            imgui.set_current_context(self.window.imgui_context)
            io = self.window.io
            self.font = io.fonts.add_font_from_file_ttf(path, FONT_SIZE)
            self.refresh_font_texture()
            print(f"Squawk: loaded {FONT_FILE} at {FONT_SIZE}px")
        except Exception as e:
            self.font = None
            print("Squawk: could not load font:", e)

    def refresh_font_texture(self):
        """Ask the window's renderer to re-upload the font atlas, if it exposes one."""
        for name in ("renderer", "impl", "xprenderer"):
            obj = getattr(self.window, name, None)
            if obj is not None and hasattr(obj, "refresh_font_texture"):
                obj.refresh_font_texture()
                print(f"Squawk: refreshed font texture via window.{name}")
                return
        print("Squawk: no renderer with refresh_font_texture found on window")

    # --------------------------------------------------------------- actions
    def generate(self):
        recent = {code for _, code in self.history}
        self.squawk = generate_squawk(self.flight_type, avoid=recent)
        self.history.appendleft((self.flight_type, self.squawk))
        self.status = ""
        if self.auto_set:
            self.set_transponder(self.squawk)

    def copy_code(self, code):
        imgui.set_clipboard_text(code)
        self.status = f"Copied {code} to clipboard"

    def set_transponder(self, code):
        if self.dref is None:
            self.status = "Transponder dataref not found"
            return
        xp.setDatai(self.dref, int(code))
        self.status = f"Transponder set to {code}"

    # --------------------------------------------------------------- drawing
    def draw_window(self, windowID, refcon):
        if self.font is not None:
            imgui.push_font(self.font)
            try:
                self.draw_contents()
            finally:
                imgui.pop_font()      # always runs, keeps the font stack balanced
        else:
            self.draw_contents()

    def draw_contents(self):
        imgui.text("Flight rules:")
        if imgui.radio_button("IFR", self.flight_type == "IFR"):
            self.flight_type = "IFR"
        imgui.same_line()
        if imgui.radio_button("VFR", self.flight_type == "VFR"):
            self.flight_type = "VFR"

        imgui.spacing()
        _, self.auto_set = imgui.checkbox("Set transponder automatically", self.auto_set)
        imgui.spacing()

        if imgui.button("Generate"):
            self.generate()

        if self.squawk:
            imgui.separator()
            imgui.text(f"{self.flight_type} squawk code:")
            imgui.text(self.squawk)
            if imgui.button("Copy"):
                self.copy_code(self.squawk)
            imgui.same_line()
            if imgui.button("Set on transponder"):
                self.set_transponder(self.squawk)

        if self.status:
            imgui.spacing()
            imgui.text(self.status)

        self.draw_history()

    def draw_history(self):
        imgui.separator()
        imgui.text(f"History (last {HISTORY_SIZE}):")
        imgui.same_line()
        if imgui.small_button("Clear"):
            self.history.clear()
            self.squawk = None

        if not self.history:
            imgui.text("  (empty)")
            return

        for i, (ftype, code) in enumerate(self.history):
            imgui.push_id(str(i))                 # unique IDs so row buttons don't clash
            imgui.text(f"{ftype}  {code}")
            imgui.same_line(150)
            if imgui.small_button("Copy"):
                self.copy_code(code)
            imgui.same_line()
            if imgui.small_button("Set"):
                self.set_transponder(code)
            imgui.pop_id()
