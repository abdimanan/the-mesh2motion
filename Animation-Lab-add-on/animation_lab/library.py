"""The bundled animation library: catalog.json, the .blend files and the thumbnails.

Plain Python (no bpy), so it can be tested outside Blender. The catalog is read once and
cached; reload() drops the cache.
"""

import json
import math
import os

LIBRARY_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library")
CATALOG_FILE = "catalog.json"
SUPPORTED_FORMAT_VERSION = 1

# "My Animations": the user's own clips (e.g. motion capture), kept outside the add-on so
# reinstalling or updating it does not lose them. Same layout as the bundled library
# (catalog.json, <skeleton>.blend, thumbnails/); its entries are added to the bundled ones.
# Made by tools/my_animations/add_bvh.py. The folder is set in the add-on preferences; the
# default is the my-animations/ folder of a the-mesh2motion clone in ~/Documents/blender-addons,
# which the panel's Pull / Push buttons sync with git.
DEFAULT_USER_LIBRARY_DIR = os.path.join(os.path.expanduser("~"), "Documents", "blender-addons", "the-mesh2motion",
                                        "Animation-Lab-add-on", "my-animations")
USER_LIBRARY_DIR = DEFAULT_USER_LIBRARY_DIR

_catalog = None
_load_error = None
_user_load_error = None


def catalog_path():
    return os.path.join(LIBRARY_DIR, CATALOG_FILE)


def set_user_library_dir(path):
    global USER_LIBRARY_DIR
    USER_LIBRARY_DIR = os.path.abspath(os.path.expanduser(path)) if path else DEFAULT_USER_LIBRARY_DIR
    reload()


def user_load_error():
    catalog()
    return _user_load_error


def user_animations():
    return [entry for entry in animations() if entry.get("user")]


def _merge_user_library(data):
    """Adds the My Animations entries, with their files as absolute paths (os.path.join keeps
    an absolute second part, so file_path() works for both libraries)."""
    global _user_load_error
    path = os.path.join(USER_LIBRARY_DIR, CATALOG_FILE)
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8") as catalog_file:
            user = json.load(catalog_file)
        if user.get("format_version") != SUPPORTED_FORMAT_VERSION:
            raise ValueError(f"catalog format {user.get('format_version')} is not supported")
    except (OSError, ValueError) as error:
        _user_load_error = f"My Animations could not be read: {error}"
        return
    known = {entry["key"]: entry for entry in data["skeletons"]}
    ids = {entry["id"] for entry in data["animations"]}
    for entry in user.get("animations", []):
        if entry.get("skeleton") not in known or entry.get("id") in ids:
            continue
        entry = dict(entry, user=True)
        for key in ("blend_file", "thumbnail"):
            if entry.get(key):
                entry[key] = os.path.join(USER_LIBRARY_DIR, entry[key])
        data["animations"].append(entry)
        known[entry["skeleton"]]["animations"] = known[entry["skeleton"]].get("animations", 0) + 1
        ids.add(entry["id"])


def reload():
    global _catalog, _load_error, _user_load_error
    _catalog = None
    _load_error = None
    _user_load_error = None


def catalog():
    """The parsed catalog, or None when the library is missing or unreadable (see load_error())."""
    global _catalog, _load_error
    if _catalog is not None or _load_error is not None:
        return _catalog

    try:
        with open(catalog_path(), encoding="utf-8") as catalog_file:
            data = json.load(catalog_file)
        if data.get("format_version") != SUPPORTED_FORMAT_VERSION:
            raise ValueError(f"catalog format {data.get('format_version')} is not supported")
        _merge_user_library(data)
        _catalog = data
    except FileNotFoundError:
        _load_error = "The animation library is not built. Run tools/build_library/build.sh."
    except (OSError, ValueError) as error:
        _load_error = f"The animation library could not be read: {error}"
    return _catalog


def load_error():
    catalog()
    return _load_error


def is_available():
    return catalog() is not None


def skeletons():
    data = catalog()
    return data["skeletons"] if data else []


def skeleton(key):
    return next((entry for entry in skeletons() if entry["key"] == key), None)


def animations(skeleton_key=None, category=None):
    data = catalog()
    if not data:
        return []
    return [
        entry for entry in data["animations"]
        if (skeleton_key is None or entry["skeleton"] == skeleton_key)
        and (category is None or entry["category"] == category)
    ]


def categories(skeleton_key):
    """(category, number of animations) for a skeleton, most animations first."""
    counts = {}
    for entry in animations(skeleton_key):
        counts[entry["category"]] = counts.get(entry["category"], 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def file_path(relative_path):
    """Absolute path of a file inside the library (a .blend or a thumbnail)."""
    return os.path.join(LIBRARY_DIR, relative_path) if relative_path else None


def animation(animation_id):
    """The catalog entry with this id, or None."""
    return next((entry for entry in animations() if entry["id"] == animation_id), None)


def search(skeleton_key, category=None, text=""):
    """Animations of a skeleton (and category) matching every word of the search text.

    A word matches when it appears in the animation's name, category or tags, so "sword
    attack" finds Sword_Attack and "mocap" finds the motion capture pack.
    """
    words = text.lower().split()
    results = []
    for entry in animations(skeleton_key, category):
        searchable = " ".join([
            entry["name"].lower().replace("_", " "),
            entry["category"].lower(),
            " ".join(entry["tags"]),
        ])
        if all(word in searchable for word in words):
            results.append(entry)
    return results


def page_count(item_count, page_size):
    return max(1, math.ceil(item_count / page_size))


def page_of(items, page, page_size):
    """The items on a page (0 based). Pages past the end show the last page."""
    page = min(max(page, 0), page_count(len(items), page_size) - 1)
    return items[page * page_size:(page + 1) * page_size]

