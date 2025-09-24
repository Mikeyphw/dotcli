#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to autoscale a layer to fit the canvas
# (c) Ofnuts 2023
#
#   History:
#
#   v0.0: 2023-08-05: First published version

version='0.1'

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

import sys, os, traceback
from gimpfu import *

debug='OFN_DEBUG' in os.environ
  
def trace(format,*args):
    if debug:
        print format % args

def autoScale(image,layer):
    image.undo_group_start()
    try: 
        if not isinstance(layer,gimp.Layer):
            raise Exception('Input should be a layer')
        imageRatio=float(image.width)/float(image.height)
        layerRatio=float(layer.width)/float(layer.height)

        if layerRatio > imageRatio: #Layer "wider" than image
            targetWidth=image.width
            targetHeight=int(round(targetWidth/layerRatio))
        else:
            targetHeight=image.height
            targetWidth=int(round(targetHeight*layerRatio))
        
        trace('Scaling layer to %d * %d', targetWidth,targetHeight)
        pdb.gimp_layer_scale(layer, targetWidth,targetHeight,False)
        layer.set_offsets((image.width-layer.width)/2,(image.height-layer.height)/2)

    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()
    image.undo_group_end()

author='Ofnuts'
copyright='2023'

register(
    'ofn-autoscale-layer',
    'Scale the layer to fit the canvas',
    'Scale the layer to fit the canvas',
    'Ofnuts','Ofnuts','2023',
    'Scale to canvas',
    '*',
    [
        (PF_IMAGE,'image','Input image',None),
        (PF_DRAWABLE,'layer','Input layer',None)
    ],
    [],
    autoScale,
    menu="<Image>/Layer/Crop"
)
    
main()
