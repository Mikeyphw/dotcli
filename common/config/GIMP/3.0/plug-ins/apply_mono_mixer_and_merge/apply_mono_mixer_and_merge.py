#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#   GIMP - The GNU Image Manipulation Program
#   Copyright (C) 1995 Spencer Kimball and Peter Mattis
#
#   gimp-mono-mixer-plugin.py
#   A GIMP plugin to duplicate the active layer and apply mono mixer
#   Copyright (C) 2023 Your Name
#
#   This program is free software: you can redistribute it and/or modify
#   it under the terms of the GNU General Public License as published by
#   the Free Software Foundation; either version 3 of the License, or
#   (at your option) any later version.
#
#   This program is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU General Public License for more details.
#
#   You should have received a copy of the GNU General Public License
#   along with this program.  If not, see <https://www.gnu.org/licenses/>.

import sys
import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GimpUi, GLib

class MonoMixerPlugin(Gimp.PlugIn):
    def do_query_procedures(self):
        return ["jb-plug-in-mono-mixer"]

    def do_set_i18n(self, name):
        return False

    def do_create_procedure(self, name):
        procedure = Gimp.ImageProcedure.new(self, name,
                                             Gimp.PDBProcType.PLUGIN,
                                             self.run, None)

        procedure.set_image_types("*")
        procedure.set_menu_label("Mono Mixer Plugin")
        procedure.add_menu_path('<Image>/Filters/Custom/')

        procedure.set_documentation("Apply Mono Mixer to Active Layer",
                                    "This plugin duplicates the active layer, applies a mono mixer, and merges it back.",
                                    name)
        procedure.set_attribution("Your Name", "Your Name", "2023")

        return procedure

    def run(self, procedure, run_mode, image, drawables, config, run_data):
        Gimp.message("Starting Mono Mixer Plugin...")

        # Ensure we are working with a valid image and at least one drawable
        if not image or not drawables:
            Gimp.message("No valid image or drawable found.")
            return procedure.new_return_values(Gimp.PDBStatusType.FAILED, GLib.Error())

        # Get the active drawable (layer)
        active_layer = image.get_active_layer()
        if not active_layer:
            Gimp.message("No active layer found.")
            return procedure.new_return_values(Gimp.PDBStatusType.FAILED, GLib.Error())

        Gimp.message(f"Active layer: {active_layer.get_name()}")

        # Start an undo group
        Gimp.pdb.gimp_image_undo_group_start(image)

        # Duplicate the active layer
        duplicate = active_layer.copy()
        image.add_layer(duplicate, 0)
        Gimp.message(f"Duplicated layer: {duplicate.get_name()}")

        # Apply Mono Mixer
        Gimp.pdb.gimp_drawable_colorize(duplicate, 0, 0, 0)  # Apply mono mixer
        Gimp.message("Applied mono mixer to the duplicate layer.")

        # Set layer mode to HSL Color
        duplicate.set_mode(Gimp.LayerMode.HSL_COLOR)
        Gimp.message("Set layer mode to HSL Color.")

        # Merge down the duplicate with the original
        Gimp.pdb.gimp_image_merge_down(image, duplicate, Gimp.MergeMode.CLIP_TO_BOTTOM_LAYER)
        Gimp.message("Merged the duplicate layer down.")

        # End the undo group
        Gimp.pdb.gimp_image_undo_group_end(image)

        # Update the image display
        Gimp.pdb.gimp_displays_flush()

        Gimp.message("Mono Mixer Plugin completed successfully.")
        return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, GLib.Error())

Gimp.main(MonoMixerPlugin.__gtype__, sys.argv)
