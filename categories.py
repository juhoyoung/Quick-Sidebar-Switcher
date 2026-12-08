# categories.py
import bpy
from bpy.types import Menu

from .common import get_visible_tabs
from .operators import draw_recent_tabs

# ------------------------------------------------------------------------
# Category Menus (same structure as Blender's OBJECT_MT_modifier_add)
# ------------------------------------------------------------------------
OTHERS_INDEX = -1
SWITCH_OPERATOR_ID = "wm.quick_sidebar_switcher_switch"


def get_editor_categories(context):
    """Return the categories configured for the current editor."""
    prefs = context.preferences.addons[__package__].preferences
    settings = prefs.get_editor_settings(context.area.type)
    return settings.categories if settings else []


def get_category_tabs(context, category_index):
    """Return the visible tabs of a category, or the unassigned tabs for OTHERS_INDEX."""
    categories = get_editor_categories(context)
    if category_index >= len(categories):
        return []

    tabs = get_visible_tabs(context, context.area.type)
    if category_index == OTHERS_INDEX:
        assigned = {item.name for category in categories for item in category.tabs if item.use}
        return [tab for tab in tabs if tab not in assigned]

    assigned = {item.name for item in categories[category_index].tabs if item.use}
    return [tab for tab in tabs if tab in assigned]


class SidebarCategoryMenu:
    """Submenu listing the tabs of a single category."""
    bl_label = "Others"
    bl_options = {'SEARCH_ON_KEY_PRESS'}
    category_index = OTHERS_INDEX

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        columns = context.preferences.addons[__package__].preferences.category_popup_columns
        if columns > 1:
            layout = layout.column_flow(columns=columns)
        for tab in get_category_tabs(context, self.category_index):
            layout.operator(SWITCH_OPERATOR_ID, text=tab).tab_name = tab


class WM_MT_sidebar_category_others(SidebarCategoryMenu, Menu):
    bl_idname = "WM_MT_quick_sidebar_switcher_others"


class WM_MT_sidebar_categories(Menu):
    bl_idname = "WM_MT_quick_sidebar_switcher_categories"
    bl_label = "Sidebar Tabs"
    bl_options = {'SEARCH_ON_KEY_PRESS'}

    def draw(self, context):
        layout = self.layout

        # Same condition as OBJECT_MT_modifier_add: hidden while Blender collects search items.
        if layout.operator_context == 'EXEC_REGION_WIN':
            layout.operator("wm.open_sidebar_switcher_prefs", text="Open Settings", icon='PREFERENCES')
            layout.operator_context = 'INVOKE_REGION_WIN'
            layout.operator(
                "wm.search_single_menu", text="Search...", icon='VIEWZOOM',
            ).menu_idname = self.bl_idname
            layout.separator()
            # Also hidden from search, where the same tabs are found in their categories
            draw_recent_tabs(layout, context, context.area.type, SWITCH_OPERATOR_ID)

        layout.operator_context = 'INVOKE_REGION_WIN'

        if not get_visible_tabs(context, context.area.type):
            layout.label(text="No Sidebar Tabs Found")
            return

        categories = get_editor_categories(context)
        for menu_cls, category in zip(_category_menus, categories):
            if get_category_tabs(context, menu_cls.category_index):
                layout.menu(menu_cls.bl_idname, text=category.name, translate=False)

        if get_category_tabs(context, OTHERS_INDEX):
            layout.menu(WM_MT_sidebar_category_others.bl_idname)


# One menu type per category. Blender's menu search visits each menu type only once,
# so a single shared submenu type would hide every category after the first.
_category_menus = []


def ensure_category_menus(count):
    """Register the submenu types needed to display the given number of categories."""
    for index in range(len(_category_menus), count):
        idname = f"WM_MT_quick_sidebar_switcher_category_{index}"
        menu_cls = type(idname, (SidebarCategoryMenu, Menu), {
            "__module__": __name__,
            "bl_idname": idname,
            "bl_label": "Category",
            "category_index": index,
        })
        bpy.utils.register_class(menu_cls)
        _category_menus.append(menu_cls)


classes = (
    WM_MT_sidebar_category_others,
    WM_MT_sidebar_categories,
)

def register():
    for cls in classes: bpy.utils.register_class(cls)

def unregister():
    for cls in reversed(_category_menus): bpy.utils.unregister_class(cls)
    _category_menus.clear()
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
