#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to autocrop a layer/image and keep it centered
# (c) Ofnuts 2022
#
#   History:
#
#   v0.0: 2022-11-07: First published version

version='0.0'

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

def getColorAndOpacity(layer,x,y):
    color=pdb.gimp_image_pick_color(layer.image,layer, x, y,False, False,0)
    return None if color.alpha==0. else color
    
def coreCenteredAutoCrop(image,layer,square,fill):
        ox,oy=layer.offsets
        ow,oh=layer.width,layer.height
        cx,cy=ox+ow/2.,oy+oh/2.
        corners=[(0,0),(ow-1,0),(0,oh-1)]
        cornerColors=[getColorAndOpacity(layer,*corner) for corner in corners]
        trace("cornerColors: %r",cornerColors)
         
        pdb.plug_in_autocrop_layer(image,layer)
        nx,ny=layer.offsets
        nw,nh=layer.width,layer.height

        if (ox,oy) != (nx,ny):
            # Offset changed, so top left corner was cropped so crop color is top left color
            color=cornerColors[0]
        elif ow != nw:
            # Not same width, so top right corner cropped
            color=cornerColors[1]
        elif oh != nh:
            # Not same height, so bottom left corner cropped
            color=cornerColors[2]
        else:
            raise Exception('Nothing cropped')

        maxDistanceToCenterH=max(cx-nx,nx+nw-cx)
        maxDistanceToCenterV=max(cy-ny,ny+nh-cy)
        if (square):
            maxDistanceToCenterH=maxDistanceToCenterV=max(maxDistanceToCenterH,maxDistanceToCenterV)
        fx=int(cx-maxDistanceToCenterH)
        fy=int(cy-maxDistanceToCenterV)
        fw=int(2*maxDistanceToCenterH)
        fh=int(2*maxDistanceToCenterV)
        pdb.gimp_layer_resize(layer,fw,fh,nx-fx,ny-fy)
        
        if fill and color: # the cropped pixels were not transparent, so fill
            # Select new resized layer
            pdb.gimp_image_select_rectangle(image,CHANNEL_OP_REPLACE, fx, fy, fw, fh)
            # Subtract cropper layer
            pdb.gimp_image_select_rectangle(image,CHANNEL_OP_SUBTRACT, nx, ny, nw, nh)
            gimp.set_foreground(color)
            pdb.gimp_edit_bucket_fill(layer, BUCKET_FILL_FG, LAYER_MODE_NORMAL, color.alpha*100.,0., False, 0,0)
            pdb.gimp_selection_none(image)
    
def doLayer(image,layer,square):
    image.undo_group_start()
    gimp.context_push()
    try: 
        if not isinstance(layer,gimp.Layer):
            raise Exception('Input should be a layer')
        coreCenteredAutoCrop(image,layer,square,True)

    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()
    gimp.context_pop()
    image.undo_group_end()

def doLayerSquare(image,layer):
    doLayer(image,layer,True)

def doLayerRect(image,layer):
    doLayer(image,layer,False)


def doImage(image,square):
    image.undo_group_start()
    try: 
        layer=pdb.gimp_layer_new_from_visible(image,image,"#Autocropped#")
        image.add_layer(layer,0)
        coreCenteredAutoCrop(image,layer,square,False)
        fx,fy=layer.offsets
        fw,fh=layer.width,layer.height
        pdb.gimp_image_crop(image,fw,fh,fx,fy)
        image.remove_layer(layer)

    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()
    image.undo_group_end()

def doImageSquare(image):
    doImage(image,True)

def doImageRect(image):
    doImage(image,False)

desc='Crop the %s to its contents, keeping the same center'
author='Ofnuts'
copyright='2022'
asRect='To rectangle'
asSquare='To Square'
menuParent='Crop to content (centered)'

register(
    'ofn-centered-autocrop-layer-square',
    desc % 'layer',desc % 'layer',author,author,copyright,
    asSquare,
    '*',
    [
        (PF_IMAGE,'image','Input image',None),
        (PF_DRAWABLE,'layer','Input layer',None)
    ],
    [],
    doLayerSquare,
    menu="<Image>/Layer/Crop/"+menuParent
)
    
register(
    'ofn-centered-autocrop-layer-rect',
    desc % 'layer',desc % 'layer',author,author,copyright,
    asRect,
    '*',
    [
        (PF_IMAGE,'image','Input image',None),
        (PF_DRAWABLE,'layer','Input layer',None)
    ],
    [],
    doLayerRect,
    menu="<Image>/Layer/Crop/"+menuParent
)
    
register(
    'ofn-centered-autocrop-image-square',
    desc % 'image',desc % 'image',author,author,copyright,
    asSquare,
    '*',
    [
        (PF_IMAGE,'image','Input image',None),
    ],
    [],
    doImageSquare,
    menu="<Image>/Image/Crop/"+menuParent
)
    
register(
    'ofn-centered-autocrop-image-rect',
    desc % 'image',desc % 'image',author,author,copyright,
    asRect,
    '*',
    [
        (PF_IMAGE,'image','Input image',None),
    ],
    [],
    doImageRect,
    menu="<Image>/Image/Crop/"+menuParent
)
    
main()
