# __init__.py
bl_info = {
    "name": "Quick Sidebar Switcher",
    "author": "hyeffect55",
    "version": (1, 5, 1),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Ctrl+Shift+A",
    "description": "Quickly switch between Side Panel tabs with a popup menu",
    "warning": "",
    "doc_url": "",
    "category": "User Interface",
}

import bpy
from . import common
from . import operators
from . import editors
from . import categories
from . import preferences
from . import keymap
from . import settings_io

def register():
    common.CACHED_TABS.clear()

    operators.register()
    editors.register()
    categories.register()
    preferences.register()
    keymap.register()
    settings_io.register()

def unregister():
    settings_io.unregister()
    keymap.unregister()
    preferences.unregister()
    categories.unregister()
    editors.unregister()
    operators.unregister()

if __name__ == "__main__":
    register()
