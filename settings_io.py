# settings_io.py
import json

import bpy
from bpy.props import StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import keymap
from .preferences import get_user_kmi_from_addon_kmi

FILE_ID = "quick_sidebar_switcher"
FORMAT_VERSION = 1
# "settings_section" only records which preferences tab is shown
SKIP_PROPERTIES = {"rna_type", "bl_idname", "settings_section"}
# Unchecked filter/category tabs change nothing; "Fetch Current Tabs" lists them again
CHECKED_ONLY_ITEM_TYPES = {"SidebarTabFilterItem"}

# Order matters: "map_type" decides the valid "type" items, which decide the valid "value" items.
KEYMAP_ITEM_ATTRIBUTES = (
    "map_type", "type", "value", "direction", "shift", "ctrl", "alt", "oskey", "hyper",
    "key_modifier", "repeat", "active",
)

# ------------------------------------------------------------------------
# Preferences <-> Plain Data
# ------------------------------------------------------------------------
def group_to_data(group):
    """Convert every registered property of a group, including nested ones."""
    data = {}
    for prop in group.bl_rna.properties:
        if prop.identifier in SKIP_PROPERTIES:
            continue
        value = getattr(group, prop.identifier)
        if prop.type == 'COLLECTION':
            if prop.fixed_type.identifier in CHECKED_ONLY_ITEM_TYPES:
                value = [item for item in value if item.use]
            value = [group_to_data(item) for item in value]
        elif prop.type == 'POINTER':
            value = group_to_data(value)
        data[prop.identifier] = value
    return data


def group_from_data(group, data):
    """Apply data to a group. Unknown keys are ignored and missing keys keep their value."""
    if not isinstance(data, dict):
        raise TypeError("expected a group of settings")
    for prop in group.bl_rna.properties:
        if prop.identifier in SKIP_PROPERTIES or prop.identifier not in data:
            continue
        value = data[prop.identifier]
        if prop.type == 'COLLECTION':
            if not isinstance(value, list):
                raise TypeError(f"'{prop.identifier}' must be a list")
            collection = getattr(group, prop.identifier)
            collection.clear()
            for item_data in value:
                group_from_data(collection.add(), item_data)
        elif prop.type == 'POINTER':
            group_from_data(getattr(group, prop.identifier), value)
        else:
            setattr(group, prop.identifier, value)


# ------------------------------------------------------------------------
# Shortcuts <-> Plain Data
# ------------------------------------------------------------------------
def get_user_shortcuts(context):
    """Map each keymap name to the user's shortcut, skipping removed shortcuts."""
    shortcuts = {}
    for addon_km, addon_kmi in keymap.addon_keymaps:
        _, user_kmi = get_user_kmi_from_addon_kmi(
            addon_km, addon_kmi, context.window_manager.keyconfigs.user,
        )
        if user_kmi:
            shortcuts[addon_km.name] = user_kmi
    return shortcuts


def get_keymap_item_attributes(kmi):
    """Return the attributes this Blender version has, in order ("hyper" does not exist in 4.2)."""
    properties = kmi.bl_rna.properties
    return [attr for attr in KEYMAP_ITEM_ATTRIBUTES if attr in properties]


def shortcuts_to_data(context):
    return {
        name: {attr: getattr(kmi, attr) for attr in get_keymap_item_attributes(kmi)}
        for name, kmi in get_user_shortcuts(context).items()
    }


def shortcuts_from_data(context, data):
    """Apply shortcuts and return the names that no longer exist in the user keymap."""
    if not isinstance(data, dict):
        raise TypeError("expected a group of shortcuts")
    shortcuts = get_user_shortcuts(context)
    for name, kmi in shortcuts.items():
        kmi_data = data.get(name, {})
        if not isinstance(kmi_data, dict):
            raise TypeError(f"shortcut '{name}' is invalid")
        for attr in get_keymap_item_attributes(kmi):
            if attr in kmi_data:
                setattr(kmi, attr, kmi_data[attr])
    return [km.name for km, _ in keymap.addon_keymaps
            if km.name in data and km.name not in shortcuts]


# ------------------------------------------------------------------------
# Operators
# ------------------------------------------------------------------------
class PREFERENCES_OT_export_sidebar_switcher_settings(Operator, ExportHelper):
    """Save all Quick Sidebar Switcher settings to a file"""
    bl_idname = "preferences.export_sidebar_switcher_settings"
    bl_label = "Export Settings"

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = FILE_ID + self.filename_ext
        return super().invoke(context, event)

    def execute(self, context):
        prefs = context.preferences.addons[__package__].preferences
        data = {
            "addon": FILE_ID,
            "format": FORMAT_VERSION,
            "preferences": group_to_data(prefs),
            "shortcuts": shortcuts_to_data(context),
        }
        try:
            with open(self.filepath, "w", encoding="utf-8") as file:
                json.dump(data, file, ensure_ascii=False, indent=2)
        except OSError as ex:
            self.report({'ERROR'}, f"Could not export settings: {ex}")
            return {'CANCELLED'}

        self.report({'INFO'}, f"Settings exported to {self.filepath}")
        return {'FINISHED'}


class PREFERENCES_OT_import_sidebar_switcher_settings(Operator, ImportHelper):
    """Replace the current Quick Sidebar Switcher settings with those from a file"""
    bl_idname = "preferences.import_sidebar_switcher_settings"
    bl_label = "Import Settings"

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def execute(self, context):
        try:
            with open(self.filepath, encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, ValueError) as ex:
            self.report({'ERROR'}, f"Could not read settings: {ex}")
            return {'CANCELLED'}

        if not isinstance(data, dict) or data.get("addon") != FILE_ID:
            self.report({'ERROR'}, "Not a Quick Sidebar Switcher settings file")
            return {'CANCELLED'}
        if data.get("format") != FORMAT_VERSION:
            self.report({'ERROR'}, "Unsupported settings file version")
            return {'CANCELLED'}

        prefs = context.preferences.addons[__package__].preferences
        previous_prefs = group_to_data(prefs)
        previous_shortcuts = shortcuts_to_data(context)
        try:
            group_from_data(prefs, data.get("preferences", {}))
            missing = shortcuts_from_data(context, data.get("shortcuts", {}))
        except (TypeError, ValueError, OverflowError) as ex:
            # Never leave a partially applied file behind.
            group_from_data(prefs, previous_prefs)
            shortcuts_from_data(context, previous_shortcuts)
            self.report({'ERROR'}, f"Invalid settings file: {ex}")
            return {'CANCELLED'}

        context.preferences.is_dirty = True
        if missing:
            self.report({'WARNING'}, f"Settings imported. Shortcuts missing from the keymap: {', '.join(missing)}")
        else:
            self.report({'INFO'}, "Settings imported")
        return {'FINISHED'}


classes = (
    PREFERENCES_OT_export_sidebar_switcher_settings,
    PREFERENCES_OT_import_sidebar_switcher_settings,
)

def register():
    for cls in classes: bpy.utils.register_class(cls)

def unregister():
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
