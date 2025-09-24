#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to flatten a cylinder surface
# (c) Ofnuts 2023
#
#   History:
#
#   v0.0: 2024-07-20: First published version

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

import sys, os, math, traceback
from gimpfu import *

debug='OFN_DEBUG' in os.environ
    
def trace(format,*args):
    if debug:
        print format % args

def hexColorName(color):
    return "#%02x%02x%02x" % tuple([int(round(x*255)) for x in (color.red,color.green,color.blue)])

def copyPath(image,path):
    scaledPath= pdb.gimp_vectors_new(image, path.name)
    for stroke in path.strokes:
        points,closed=stroke.points
        scaledPoints=[round(p/4) for p in points]
        pdb.gimp_vectors_stroke_new_from_points(scaledPath,0, len(scaledPoints),scaledPoints,closed)
    pdb.gimp_image_insert_vectors(image,scaledPath,None,0)

def createPath(image,scaledImage,color):
    pdb.gimp_by_color_select(scaledImage.active_layer, color,0, CHANNEL_OP_REPLACE, False,False,0,False)
    pdb.plug_in_sel2path(scaledImage, scaledImage.active_layer)
    colorPath=scaledImage.vectors[0] # Always added at top
    colorPath.name=hexColorName(color)
    copyPath(image,colorPath)

def blockyPath(image):
    gimp.context_push()
    image.undo_group_start()
    scaledImage=None
    try:
        scaledImage=image.duplicate()
        pdb.gimp_context_set_interpolation(INTERPOLATION_NONE)
        pdb.gimp_image_scale(scaledImage,scaledImage.width*4,scaledImage.height*4);
        colorCount,colorChannels=pdb.gimp_image_get_colormap(image)
        colors=[gimpcolor.RGB(*colorChannels[i:i+3]) for i in range(0,colorCount,3)]
        for color in colors:
            createPath(image,scaledImage,color)
    
    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()

    if scaledImage:
        gimp.delete(scaledImage)
    image.undo_group_end()
    gimp.context_pop()

desc='Blocky paths'
author='Ofnuts'
copyright='2024'

register(
    'ofn-blocky-path',
    desc,desc,author,author,copyright,desc+'...',
    'INDEXED*',
    [
        (PF_IMAGE,'image','Input image',None),
    ],
    [
    ],
    blockyPath,
    menu="<Image>/Test" if debug else "<Image>/Colors/"
)
    
main()
