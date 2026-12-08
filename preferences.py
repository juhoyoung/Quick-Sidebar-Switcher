# preferences.py
import bpy
from bpy.types import AddonPreferences, Operator, PropertyGroup, UIList
from bpy.props import StringProperty, BoolProperty, EnumProperty, IntProperty, CollectionProperty, PointerProperty
from bl_ui.generic_ui_list import draw_ui_list

from .common import RECENT_TABS_LIMIT, discover_sidebar_tabs, get_tabs_hidden_by_filter

# ------------------------------------------------------------------------
# UI Drawing Functions
# ------------------------------------------------------------------------
def get_user_kmi_from_addon_kmi(addon_km, addon_kmi, kc_user):
    if addon_km.name in kc_user.keymaps:
        user_km = kc_user.keymaps[addon_km.name]
        for user_kmi in user_km.keymap_items:
            if user_kmi.idname == addon_kmi.idname:
                return user_km, user_kmi
    return None, None

KEYMAP_DISPLAY_NAMES = {
    'VIEW_3D': "Open Sidebar Tabs (3D View)",
    'NODE_EDITOR': "Open Sidebar Tabs (Node Editor)",
    'DOPESHEET_EDITOR': "Open Sidebar Tabs (Dopesheet)",
    'GRAPH_EDITOR': "Open Sidebar Tabs (Graph Editor)",
    'IMAGE_EDITOR': "Open Sidebar Tabs (Image / UV Editor)",
}


def draw_kmi(kmi, layout, display_name=None):
    map_type = kmi.map_type
    col = layout.column()
    if kmi.show_expanded:
        col = col.column()
        box = col.box()
    else:
        box = col.column()
    box.use_property_split = False
    split = box.split(align=True)

    row = split.row(align=True)
    row.prop(kmi, "show_expanded", text="", emboss=False)
    row.prop(kmi, "active", text="", emboss=False)

    name = display_name or kmi.name or "Quick Sidebar Switcher"
    row.label(text=name)

    row = split.row()
    row.prop(kmi, "map_type", text="")
    if map_type == 'KEYBOARD':
        row.prop(kmi, "type", text="", full_event=True)
    elif map_type in {'MOUSE', 'NDOF'}:
        row.prop(kmi, "type", text="", full_event=True)
    elif map_type == 'TWEAK':
        subrow = row.row()
        subrow.prop(kmi, "type", text="")
        subrow.prop(kmi, "value", text="")
    elif map_type == 'TIMER':
        row.prop(kmi, "type", text="")
    else:
        row.label()

    if not kmi.is_user_defined and kmi.is_user_modified:
        row.operator("preferences.keyitem_restore", text="", icon='BACK').item_id = kmi.id

    if kmi.show_expanded:
        split = box.split(factor=0.5)
        split.prop(kmi, "idname", text="")

        if map_type not in {'TEXTINPUT', 'TIMER'}:
            sub = split.column()
            subrow = sub.row(align=True)

            if map_type == 'KEYBOARD':
                subrow.prop(kmi, "type", text="", event=True)
                subrow.prop(kmi, "value", text="")
                subrow_repeat = subrow.row(align=True)
                subrow_repeat.prop(kmi, "repeat", text="Repeat")
                subrow_repeat.active = kmi.value in {'ANY', 'PRESS'}
            elif map_type in {'MOUSE', 'NDOF'}:
                subrow.prop(kmi, "type", text="")
                subrow.prop(kmi, "value", text="")

            if map_type in {'KEYBOARD', 'MOUSE'} and kmi.value == 'CLICK_DRAG':
                subrow = sub.row()
                subrow.direction(kmi, "direction")

            subrow = sub.row()
            subrow.scale_x = 0.75
            subrow.prop(kmi, "any", toggle=True)
            subrow.prop(kmi, "shift_ui", toggle=True)
            subrow.prop(kmi, "ctrl_ui", toggle=True)
            subrow.prop(kmi, "alt_ui", toggle=True)
            subrow.prop(kmi, "oskey_ui", text="Cmd", toggle=True)
            subrow.prop(kmi, "key_modifier", text="", event=True)

        box.template_keymap_item_properties(kmi)

# ------------------------------------------------------------------------
# Structural Property Groups
# ------------------------------------------------------------------------
class SidebarTabFilterItem(PropertyGroup):
    name: StringProperty()
    use: BoolProperty(default=False)

DEFAULT_CATEGORY_NAME = "Category"

def ensure_category_name(self, context):
    # An empty name would draw a blank submenu in the popup
    if not self.name.strip():
        self.name = DEFAULT_CATEGORY_NAME

class SidebarCategory(PropertyGroup):
    name: StringProperty(name="Name", default=DEFAULT_CATEGORY_NAME, update=ensure_category_name)
    tabs: CollectionProperty(type=SidebarTabFilterItem)

class PREFERENCES_UL_sidebar_categories(UIList):
    # Blender 4.2's UI_UL_list draws a name that is still the property default as blank
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, "name", text="", emboss=False, translate=False)

def tag_preferences_dirty(self, context):
    # Blender's list operators do not mark the preferences as changed, but always set the active index.
    context.preferences.is_dirty = True

class EditorFilterSettings(PropertyGroup):
    filter_mode: EnumProperty(
        name="Tab Filter",
        items=[('NONE', "Show All", ""), ('WHITELIST', "Whitelist", ""), ('BLACKLIST', "Blacklist", "")],
        default='NONE',
    )
    show_expanded: BoolProperty(name="Show Filter Settings", default=False)
    whitelist_tabs: CollectionProperty(type=SidebarTabFilterItem)
    blacklist_tabs: CollectionProperty(type=SidebarTabFilterItem)

    show_categories_expanded: BoolProperty(name="Show Category Settings", default=False)
    categories: CollectionProperty(type=SidebarCategory)
    active_category_index: IntProperty(update=tag_preferences_dirty)

# Settings attribute, title and space type of each editor, in display order
EDITOR_SECTIONS = (
    ("view3d_settings", "3D View", 'VIEW_3D'),
    ("node_settings", "Node Editor", 'NODE_EDITOR'),
    ("image_settings", "Image / UV Editor", 'IMAGE_EDITOR'),
    ("dopesheet_settings", "Dopesheet", 'DOPESHEET_EDITOR'),
    ("graph_settings", "Graph Editor", 'GRAPH_EDITOR'),
)

def fetch_editor_tabs(context, editor_type):
    """Discover the sidebar tabs of an editor, polling panels in an open area of that editor."""
    # Find the correct area and UI region to create a context override
    target_window = None
    target_area = None
    target_region = None

    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == editor_type:
                target_window = window
                target_area = area
                for region in area.regions:
                    if region.type == 'UI':
                        target_region = region
                        break
                if target_area: break
        if target_area: break

    # Prepare kwargs for temp_override
    override_kwargs = {}
    if target_window and target_area:
        override_kwargs["window"] = target_window
        override_kwargs["area"] = target_area
        if target_region:
            override_kwargs["region"] = target_region

    tabs_set = set(discover_sidebar_tabs(
        context,
        editor_type,
        override_kwargs=override_kwargs,
        poll_current_context=False,
    ))

    # Inject default tabs for Graph Editor so they appear in the UI list
    if editor_type == 'GRAPH_EDITOR':
        tabs_set.update(["F-Curve", "Modifiers", "View"])

    return tabs_set

class PREFERENCES_OT_refresh_tab_filters(Operator):
    """Fetch currently available sidebar tabs for a specific editor"""
    bl_idname = "preferences.refresh_tab_filters"
    bl_label = "Fetch Current Tabs"
    editor_type: StringProperty()

    def execute(self, context):
        # Retrieve preferences and settings for the specific editor type
        prefs = context.preferences.addons[__package__].preferences
        settings = prefs.get_editor_settings(self.editor_type)
        if not settings: return {'CANCELLED'}

        tabs_set = fetch_editor_tabs(context, self.editor_type)

        # Store the current user-defined states
        wl_state = {item.name: item.use for item in settings.whitelist_tabs}
        bl_state = {item.name: item.use for item in settings.blacklist_tabs}

        # --- NEW: Preserve currently checked tabs regardless of poll() results ---
        # Add checked whitelist items to the set
        for name, use in wl_state.items():
            if use:
                tabs_set.add(name)

        # Add checked blacklist items to the set
        for name, use in bl_state.items():
            if use:
                tabs_set.add(name)
        # -----------------------------------------------------------------------

        settings.whitelist_tabs.clear()
        settings.blacklist_tabs.clear()

        # Rebuild the lists based on the aggregated tabs_set
        for tab in sorted(tabs_set, key=lambda x: x.lower()):
            wl_item = settings.whitelist_tabs.add()
            wl_item.name = tab
            wl_item.use = wl_state.get(tab, False)

            bl_item = settings.blacklist_tabs.add()
            bl_item.name = tab
            bl_item.use = bl_state.get(tab, False)

        context.preferences.is_dirty = True
        return {'FINISHED'}

class PREFERENCES_OT_clear_tab_filters(Operator):
    """Clear all items in the active filter list for a specific editor"""
    bl_idname = "preferences.clear_tab_filters"
    bl_label = "Clear List"
    editor_type: StringProperty()

    def execute(self, context):
        prefs = context.preferences.addons[__package__].preferences
        settings = prefs.get_editor_settings(self.editor_type)
        if not settings: return {'CANCELLED'}

        if settings.filter_mode == 'WHITELIST': settings.whitelist_tabs.clear()
        elif settings.filter_mode == 'BLACKLIST': settings.blacklist_tabs.clear()
        context.preferences.is_dirty = True
        return {'FINISHED'}

class PREFERENCES_OT_refresh_category_tabs(Operator):
    """Fetch currently available sidebar tabs of a specific editor for its categories"""
    bl_idname = "preferences.refresh_category_tabs"
    bl_label = "Fetch Current Tabs"
    editor_type: StringProperty()

    def execute(self, context):
        prefs = context.preferences.addons[__package__].preferences
        settings = prefs.get_editor_settings(self.editor_type)
        if not settings: return {'CANCELLED'}

        tabs_set = fetch_editor_tabs(context, self.editor_type)

        for category in settings.categories:
            # Keep checked tabs even when their add-on is currently disabled
            checked = {item.name for item in category.tabs if item.use}
            category.tabs.clear()
            for tab in sorted(tabs_set | checked, key=lambda x: x.lower()):
                item = category.tabs.add()
                item.name = tab
                item.use = tab in checked

        context.preferences.is_dirty = True
        return {'FINISHED'}

class QuickSidebarSwitcherPreferences(AddonPreferences):
    bl_idname = __package__

    tab_sort_order: EnumProperty(
        name="Tab Sort Order",
        items=[('ALPHABETICAL', "Alphabetical", ""), ('SIDEBAR', "Sidebar Order", "")],
        default='ALPHABETICAL',
    )
    popup_columns: IntProperty(name="Popup Columns", default=2, min=1, max=6)
    category_popup_columns: IntProperty(name="Category Popup Columns", default=1, min=1, max=6)
    use_categories: BoolProperty(
        name="Use Categories",
        description="Group tabs into categories in the popup. Turning this off keeps the categories",
        default=True,
    )
    show_recent_tabs: BoolProperty(
        name="Show Recent Tabs",
        description="List the most recently used tabs at the top of the popup",
        default=False,
    )
    recent_tabs_count: IntProperty(name="Recent Tabs", default=3, min=1, max=RECENT_TABS_LIMIT)

    settings_section: EnumProperty(
        name="Settings Section",
        items=[
            ('DISPLAY', "Display", ""),
            ('FILTER', "Filter", ""),
            ('CATEGORY', "Category", ""),
            ('KEYMAP', "Keymap", ""),
        ],
        default='DISPLAY',
    )

    # Isolated settings storage
    view3d_settings: PointerProperty(type=EditorFilterSettings)
    node_settings: PointerProperty(type=EditorFilterSettings)
    dopesheet_settings: PointerProperty(type=EditorFilterSettings)
    graph_settings: PointerProperty(type=EditorFilterSettings)
    image_settings: PointerProperty(type=EditorFilterSettings)

    def get_editor_settings(self, space_type):
        """Unified dynamic mapper to fetch specific settings without code redundancy."""
        if space_type == 'VIEW_3D': return self.view3d_settings
        if space_type == 'NODE_EDITOR': return self.node_settings
        if space_type == 'DOPESHEET_EDITOR': return self.dopesheet_settings
        if space_type == 'GRAPH_EDITOR': return self.graph_settings
        if space_type == 'IMAGE_EDITOR': return self.image_settings
        return None

    def draw(self, context):
        layout = self.layout

        # Show only the selected section, like the filter modes of each editor
        layout.row().prop(self, "settings_section", expand=True)

        if self.settings_section == 'DISPLAY': self.draw_display_ui(layout)
        elif self.settings_section == 'FILTER': self.draw_filter_ui(layout)
        elif self.settings_section == 'CATEGORY': self.draw_category_section_ui(layout, context)
        elif self.settings_section == 'KEYMAP': self.draw_keymap_ui(layout, context)

        layout.separator()

        # 5. Import / Export
        row = layout.row()
        row.operator("preferences.import_sidebar_switcher_settings", icon='IMPORT')
        row.operator("preferences.export_sidebar_switcher_settings", icon='EXPORT')

    def draw_keymap_ui(self, layout, context):
        # 1. Keymap Settings
        box = layout.box()
        box.label(text="Keymap Settings:", icon='KEYINGSET')
        from . import keymap
        wm = context.window_manager
        kc = wm.keyconfigs.user

        found_kmi = False
        for km_add, kmi_add in keymap.addon_keymaps:
            entry = box.column()
            is_popup_keymap = km_add.name == keymap.POPUP_KEYMAP_NAME
            user_km, user_kmi = get_user_kmi_from_addon_kmi(km_add, kmi_add, kc)
            if user_km and user_kmi:
                entry.context_pointer_set("keymap", user_km)
                display_name = KEYMAP_DISPLAY_NAMES.get(km_add.space_type)
                draw_kmi(user_kmi, entry, display_name)
                found_kmi = True
            else:
                display_name = kmi_add.name if is_popup_keymap else KEYMAP_DISPLAY_NAMES.get(km_add.space_type, km_add.name)
                entry.label(text=f"{display_name}: shortcut missing", icon='INFO')

        if not found_kmi:
            box.label(text="No shortcuts found in the user keymap.", icon='INFO')

    def draw_filter_ui(self, layout):
        # 2. Filter Settings
        box = layout.box()
        box.label(text="Filter Settings (Per Editor Type)", icon='FILTER')
        self.draw_editor_ui(box, self.view3d_settings, "3D View", 'VIEW_3D')
        self.draw_editor_ui(box, self.node_settings, "Node Editor", 'NODE_EDITOR')
        self.draw_editor_ui(box, self.image_settings, "Image / UV Editor", 'IMAGE_EDITOR')
        self.draw_editor_ui(box, self.dopesheet_settings, "Dopesheet", 'DOPESHEET_EDITOR')
        self.draw_editor_ui(box, self.graph_settings, "Graph Editor", 'GRAPH_EDITOR')

    def draw_display_ui(self, layout):
        # 3. Display Settings
        box = layout.box()
        box.label(text="Display Settings", icon='PRESET')
        row = box.row()
        row.label(text="Tab Sort Order:")
        row.prop(self, "tab_sort_order", text="")
        row = box.row()
        row.label(text="Popup Columns (Without Categories):")
        row.prop(self, "popup_columns", text="")
        row = box.row()
        row.prop(self, "use_categories")
        row = box.row()
        row.active = self.use_categories
        row.label(text="Popup Columns (With Categories):")
        row.prop(self, "category_popup_columns", text="")
        row = box.row()
        row.prop(self, "show_recent_tabs")
        sub = row.row()
        sub.active = self.show_recent_tabs
        sub.prop(self, "recent_tabs_count")

    def draw_category_section_ui(self, layout, context):
        # 4. Category Settings
        box = layout.box()
        box.label(text="Category Settings (Per Editor Type)", icon='OUTLINER_COLLECTION')
        if not self.use_categories:
            box.label(text="Categories are turned off in the Display settings.", icon='INFO')
        for settings_attr, title, editor_type in EDITOR_SECTIONS:
            self.draw_category_ui(box, context, settings_attr, title, editor_type)

    def draw_category_ui(self, layout, context, settings_attr, title, editor_type):
        settings = getattr(self, settings_attr)
        box = layout.box()
        row = box.row(align=True)
        icon = 'TRIA_DOWN' if settings.show_categories_expanded else 'TRIA_RIGHT'
        row.prop(settings, "show_categories_expanded", text="", icon=icon, emboss=False)
        row.label(text=f"{title} Categories")

        if not settings.show_categories_expanded:
            return

        settings_path = f'preferences.addons["{__package__}"].preferences.{settings_attr}'
        draw_ui_list(
            box,
            context,
            class_name="PREFERENCES_UL_sidebar_categories",
            unique_id=f"quick_sidebar_switcher_categories_{editor_type}",
            list_path=f"{settings_path}.categories",
            active_index_path=f"{settings_path}.active_category_index",
        )

        if not 0 <= settings.active_category_index < len(settings.categories):
            return

        category = settings.categories[settings.active_category_index]
        box.prop(category, "name")
        box.operator("preferences.refresh_category_tabs", icon='FILE_REFRESH').editor_type = editor_type
        if len(category.tabs) > 0:
            hidden = get_tabs_hidden_by_filter(settings, [item.name for item in category.tabs])
            tabs_box = box.box()
            if hidden:
                tabs_box.label(text="Dimmed tabs are hidden by this editor's filter and do not appear in the popup.", icon='INFO')
            flow = tabs_box.column_flow(columns=3)
            for item in category.tabs:
                # Still selectable, so the assignment applies once the filter changes
                row = flow.row()
                row.active = item.name not in hidden
                row.prop(item, "use", text=item.name, translate=False)
        else:
            box.label(text="Click 'Fetch Current Tabs' to load available tabs.", icon='INFO')

    def draw_editor_ui(self, layout, settings, title, editor_type):
        box = layout.box()
        row = box.row(align=True)
        icon = 'TRIA_DOWN' if settings.show_expanded else 'TRIA_RIGHT'
        row.prop(settings, "show_expanded", text="", icon=icon, emboss=False)
        row.label(text=f"{title} Filter Configuration")

        if settings.show_expanded:
            row_mode = box.row()
            row_mode.prop(settings, "filter_mode", expand=True)
            if settings.filter_mode != 'NONE':
                active_list = settings.whitelist_tabs if settings.filter_mode == 'WHITELIST' else settings.blacklist_tabs
                row_btn = box.row()
                op_refresh = row_btn.operator("preferences.refresh_tab_filters", text="Fetch Current Tabs", icon='FILE_REFRESH')
                op_refresh.editor_type = editor_type
                op_clear = row_btn.operator("preferences.clear_tab_filters", text="", icon='TRASH')
                op_clear.editor_type = editor_type

                if len(active_list) > 0:
                    filter_box = box.box()
                    flow = filter_box.column_flow(columns=3)
                    for item in active_list: flow.prop(item, "use", text=item.name)
                else:
                    box.label(text="Click 'Fetch Current Tabs' to load available tabs.", icon='INFO')

classes = (
    SidebarTabFilterItem,
    SidebarCategory,
    PREFERENCES_UL_sidebar_categories,
    EditorFilterSettings,
    PREFERENCES_OT_refresh_tab_filters,
    PREFERENCES_OT_clear_tab_filters,
    PREFERENCES_OT_refresh_category_tabs,
    QuickSidebarSwitcherPreferences,
)

def register():
    for cls in classes: bpy.utils.register_class(cls)

def unregister():
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
