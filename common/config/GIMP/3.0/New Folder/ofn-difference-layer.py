#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to create a layer with the difference of two layers
# 
# (c) Ofnuts 2021
#
#   History:
#
#   v0.0: 2021-07-14: First published version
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

import os,sys,traceback
from gimpfu import *
import gimpcolor

debug='OFN_DEBUG' in os.environ
  
def trace(format,*args):
    if debug:
        print format % args

def differenceLayer(image,layer,threshold):
    differenceLayer=None
    image.undo_group_start()
    try:
        top=layer
        
        if pdb.gimp_image_get_item_position(image, top) >= len(image.layers)-1:
            raise Exception("No layer below the active layer")

        bot=image.layers[1+pdb.gimp_image_get_item_position(image, top)]
        
        if top.mode!=LAYER_MODE_NORMAL or bot.mode!=LAYER_MODE_NORMAL:
            raise Exception('Both layers should be in "Normal" mode')
        layersVisibility=[l.visible for l in image.layers]  # Save layer states
        for l in image.layers:
            l.visible=False
        top.visible=True
        bot.visible=True
        top.mode=LAYER_MODE_DIFFERENCE
        BLACK=gimpcolor.RGB(0,0,0)
        pdb.gimp_by_color_select_full(top,BLACK, threshold,CHANNEL_OP_REPLACE,
                                      False,False,0.,0.,True, True, SELECT_CRITERION_COMPOSITE)
        top.mode=LAYER_MODE_NORMAL
        for i,l in enumerate(image.layers):
            l.visible=layersVisibility[i]
        diffLayer=top.copy(True)
        image.add_layer(diffLayer,pdb.gimp_image_get_item_position(image, layer))
        mask=diffLayer.create_mask(ADD_MASK_SELECTION)
        pdb.gimp_selection_none(image)
        diffLayer.add_mask(mask)
        pdb.gimp_drawable_invert(mask,True)
        diffLayer.name='Diff(%s,%s)' % (top.name,bot.name)
        top.visible=False
        bot.visible=False
        
    except Exception as e:
        trace(e.args[0])
        gimp.message(e.args[0])
        if debug:
            traceback.print_exc()
    image.undo_group_end()
    return differenceLayer

### Registrations
whoiam='\n'+os.path.abspath(sys.argv[0])
desc='Extract difference layer'    
author='Ofnuts'
 
register(
    "ofn-difference-layer",
    desc,desc,author,author,"2021",desc,
    "*",
    [
        (PF_IMAGE, "image", "Input image", None),
        (PF_DRAWABLE, "layer", "Input layer", None),
        (PF_SLIDER, "theshold", "Threshold", 0,(0,255,1)),
    ],
    [(PF_DRAWABLE, "layer", "Returned layer", None),],
    differenceLayer,
    menu=['<Image>/Layer','<Image>/Test'][debug]
)

main()
