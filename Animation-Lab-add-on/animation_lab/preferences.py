"""Add-on preferences (Edit > Preferences > Add-ons > Animation Lab)."""

import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import AddonPreferences

from . import library


def get(context):
    return context.preferences.addons[__package__].preferences


def _user_library_changed(self, _context):
    library.set_user_library_dir(self.user_library)


class ANIMLAB_AP_preferences(AddonPreferences):
    bl_idname = __package__

    thumbnail_scale: FloatProperty(
        name="Thumbnail Size",
        description="How large animation previews are drawn in the Animation Lab panel",
        default=4.5,
        min=2.0,
        max=12.0,
    )
    page_size: IntProperty(
        name="Animations per Page",
        description="How many animations the browser shows at once",
        default=12,
        min=4,
        max=48,
    )

    match_scene_fps: BoolProperty(
        name="Match Scene Frame Rate",
        description="Retime animations so they play at their real speed at the scene's frame rate. "
                    "Off: keep their own frames (24, 30 or 60 fps), so they play faster or slower in other scenes",
        default=True,
    )

    user_library: StringProperty(
        name="My Animations Folder",
        description="Folder with your own animations (made by tools/my_animations/add_bvh.py). "
                    "They appear in the browser next to the Mesh2Motion clips. Empty: the default folder",
        subtype="DIR_PATH",
        default="",
        update=_user_library_changed,
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "thumbnail_scale")
        layout.prop(self, "page_size")
        layout.prop(self, "match_scene_fps")

        box = layout.box()
        box.label(text="Library", icon="ASSET_MANAGER")
        error = library.load_error()
        if error:
            box.label(text=error, icon="ERROR")
        else:
            animations = len(library.animations())
            box.label(text=f"{animations} animations for {len(library.skeletons())} skeletons")
        box.label(text=library.LIBRARY_DIR, icon="FILE_FOLDER")

        box = layout.box()
        box.label(text="My Animations", icon="USER")
        box.prop(self, "user_library")
        box.label(text=library.USER_LIBRARY_DIR, icon="FILE_FOLDER")
        user_error = library.user_load_error()
        if user_error:
            box.label(text=user_error, icon="ERROR")
        else:
            box.label(text=f"{len(library.user_animations())} animations")
        box.operator("animation_lab.reload_library", icon="FILE_REFRESH")


def register():
    bpy.utils.register_class(ANIMLAB_AP_preferences)
    try:
        library.set_user_library_dir(get(bpy.context).user_library)
    except (AttributeError, KeyError):
        library.set_user_library_dir("")


def unregister():
    bpy.utils.unregister_class(ANIMLAB_AP_preferences)
