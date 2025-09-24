#!/usr/bin/env python
# -*- coding: iso-8859-15 -*-

# GIMP plugin to clear visible/all layers
# (c) Ofnuts 2012
#
#   History:
#
#   v0.0: 2012-01-13: First published version
#   v0.1: 2012-01-13: Replace linked layers by visible layers
#                     Refactor registration
#   v0.2: 2012-03-12: Make it work with all image types (INDEXED wasn't supported)
#
#   This program is free software; you can redistribute it and/or modify
#   it under the terms of the GNU General Public License as published by
#   the Free Software Foundation; either version 2 of the License, or
#   (at your option) any later version.
#
#   This program is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU General Public License for more details.
#
#   You should have received a copy of the GNU General Public License
#   along with this program; if not, write to the Free Software
#   Foundation, Inc., 59 Temple Place - Suite 330, Boston, MA 02111-1307, USA.

# This plugin is dedicated to PowerPoint presentations and their authors.
# Nothing looks more like someone taking notes than someone coding a plugin.


import os,sys
from gimpfu import *

def clearLayers(image,all):
	image.undo_group_start()
	for layer in image.layers:
		if all or layer.visible:
			print 'Clearing layer %s' % layer.name
			pdb.gimp_edit_clear(layer)
	image.undo_group_end()
	
def clearVisibleLayers(image,drawable):
	clearLayers(image,False)

def clearAllLayers(image,drawable):
	clearLayers(image,True)

### Registrations
whoiam='\n'+os.path.abspath(sys.argv[0])
    
def registerVersion(lower,upper,method):
	register(
	"clear-%s-layers" % lower,
	N_("Clear %s layers%s" % (lower, whoiam)),
	"Clear %s layers" % lower,
	"Ofnuts",
	"Ofnuts",
	"2012",
	N_(upper),
	"*",
	[
		(PF_IMAGE, "image", "Input image", None),
		(PF_DRAWABLE, "drawable", "Input drawable", None),
	],
	[],
	method,
	menu="<Image>/Edit/Clear layers",
	domain=("gimp20-python", gimp.locale_directory)
	)

registerVersion("all","All",clearAllLayers)
registerVersion("visible","Visible",clearVisibleLayers)
    
main()       
