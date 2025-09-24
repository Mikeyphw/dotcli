#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to add an outline to a text layer

# (c) Ofnuts 2019
#
#   History:
#
#   v0.0: 2019-10-18 First published version
#   v0.1: 2019-10-18 Remove need for text layer
#   v0.2: 2019-10-23 Add "Inside" position
#   v0.3: 2020-01-16 Fix to work on Grayscale and indexed images

#   This program is free software; you can redistribute it and/or modify
#   it under the terms of the GNU General Public License as published
#   by the Free Software Foundation; either version 3 of the License, or
#   (at your option) any later version.
#
#   This very file is the complete source code to the program.
#
#   If you make and redistribute changes to this code, please mark it
#   in reasonable ways as different from the original version. 
#   
#   This program is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU General Public License for more details.
#
#   The GPL v3 licence is available at: https://www.gnu.org/licenses/gpl-3.0.en.html

import sys,os,os.path,traceback,math,time
from collections import namedtuple

from gimpfu import *

debug='OFN_DEBUG' in os.environ
  
def trace(s):
    if debug:
        print s

def createOpts(name,pairs):
    optsclass=namedtuple(name+'Type',[symbol for symbol,label in pairs]+['labels','labelTuples'])
    opts=optsclass(*(
                    range(len(pairs))
                    +[[label for symbol,label in pairs]]
                    +[[(label,i) for i,(symbol,label) in enumerate(pairs)]]
                    ))
    return opts

JoinStyles=createOpts('JoinStyles',[('MITER','Miter'),('ROUND','Round'),('BEVEL','Bevel')])
PositionOpts=createOpts('PositionOpts',
                       [('OVER','Over the border'),('OUTSIDE','Outside the border'),('INSIDE','Inside the border')])


def addOutlineLayer(image,targetLayer,margin,under):
    outlineLayer=gimp.Layer(image,'Outline',
                            targetLayer.width+2*margin,targetLayer.height+2*margin,
                            1+2*image.base_type,100,LAYER_MODE_NORMAL)
    outlineLayer.fill(TRANSPARENT_FILL)
    x,y=targetLayer.offsets
    outlineLayer.set_offsets(x-margin,y-margin)
    parent=pdb.gimp_item_get_parent(targetLayer)
    position=pdb.gimp_image_get_item_position(image,targetLayer)
    if under:
        position+=1
    if parent is None:
        image.insert_layer(outlineLayer,position=position)
    else:
        image.insert_layer(outlineLayer,position=position,parent=parent)
    return outlineLayer

def setStrokingParms(lineWidth,joinStyle,miterLimit,antiAlias):
    pdb.gimp_context_set_foreground(pdb.gimp_context_get_background())
    pdb.gimp_context_set_stroke_method(STROKE_LINE)
    pdb.gimp_context_set_antialias(antiAlias)
    pdb.gimp_context_set_line_join_style(joinStyle)
    pdb.gimp_context_set_line_miter_limit(float(miterLimit))
    pdb.gimp_context_set_line_width(lineWidth)
    
def getOutlinePath(image,layer):
    if pdb.gimp_item_is_text_layer(layer):
        path=pdb.gimp_vectors_new_from_text_layer(image,layer) 
        pdb.gimp_image_insert_vectors(image,path,None,0)
        return path
    savedSelection=pdb.gimp_channel_copy(image.selection)
    image.insert_channel(savedSelection)
    pdb.gimp_image_select_item(image, CHANNEL_OP_REPLACE,layer)
    pdb.plug_in_sel2path(image,None)
    pdb.gimp_image_select_item(image, CHANNEL_OP_REPLACE,savedSelection)
    image.remove_channel(savedSelection)
    return image.vectors[0]
    
# Shave 1px along the contents edge otherwise the edge will be the composition
# of the edge pixels of the layer and the edge pixels of the outline.
# We draw a 1px strip along the path on a transparent backrground
# Then we get a selection from its alpha
# Then e delete the pixels on the text layer
def shave(image,targetLayer,path,savedSelection,savedSelectionEmpty):
    trace("Shaving")
    stripLayer=gimp.Layer(image,'Strip',image.width,image.height,
                            1+2*image.base_type,100,LAYER_MODE_NORMAL)
    stripLayer.fill(TRANSPARENT_FILL)
    image.insert_layer(stripLayer)
    pdb.gimp_image_select_item(image, CHANNEL_OP_REPLACE,path) # only inside the path

    if not savedSelectionEmpty:
        pdb.gimp_image_select_item(image, CHANNEL_OP_INTERSECT,savedSelection)
    setStrokingParms(2.0,JoinStyles.ROUND,0,True)
    pdb.gimp_drawable_edit_stroke_item(stripLayer,path)
    pdb.plug_in_threshold_alpha(image,stripLayer,1)
    pdb.gimp_image_select_item(image, CHANNEL_OP_REPLACE,stripLayer)
    pdb.gimp_drawable_edit_clear(targetLayer)
    image.remove_layer(stripLayer)
    
def getAntiAlias(layer):
    if pdb.gimp_item_is_text_layer(layer):
        return pdb.gimp_text_layer_get_antialias(layer)
    else:
        return pdb.gimp_context_get_antialias()

def outlineText(image,targetLayer,lineWidth,position,joinStyle,miterLimit):
    image.undo_group_start()
    gimp.context_push()

    path=None
    outlineLayer=None
    savedSelection=pdb.gimp_selection_save(image)
    savedSelectionEmpty=pdb.gimp_selection_is_empty(image)
    try:
        targetLayerName=targetLayer.name
        path=getOutlinePath(image,targetLayer)

        lineWidth=lineWidth if lineWidth>.1 else pdb.gimp_context_get_line_width()
        margin=[lineWidth/2,lineWidth,0][position]
        margin=int(math.ceil(margin)) # Round up to next pixel
        outlineLayer=addOutlineLayer(image,targetLayer,margin,position==PositionOpts.OUTSIDE)
        
        if position==PositionOpts.INSIDE:
            shave(image,targetLayer,path,savedSelection,savedSelectionEmpty)
            pdb.gimp_image_select_item(image, CHANNEL_OP_REPLACE,path) # only inside the path
            if not savedSelectionEmpty:
                pdb.gimp_image_select_item(image, CHANNEL_OP_INTERSECT,savedSelection)

        actualWidth=[lineWidth,lineWidth*2,lineWidth*2][position]
        setStrokingParms(actualWidth,joinStyle,miterLimit,getAntiAlias(targetLayer))            
        pdb.gimp_drawable_edit_stroke_item(outlineLayer,path)

        mergedLayer=[outlineLayer,targetLayer,outlineLayer][position]
        finalLayer=image.merge_down(mergedLayer,EXPAND_AS_NECESSARY)
        finalLayer.name='"%s" with outline' % targetLayerName
        outlineLayer=None

    except Exception as e:
        trace(e.args[0])
        gimp.message(e.args[0])
        if debug:
            traceback.print_exc()

    if path:
        pdb.gimp_image_remove_vectors(image,path)
    if outlineLayer:
        pdb.gimp_image_remove_layer(image,outlineLayer)
    pdb.gimp_image_select_item(image, CHANNEL_OP_REPLACE,savedSelection)
    image.remove_channel(savedSelection)
        
    gimp.context_pop()
    image.undo_group_end()
    
### Registrations
author='Ofnuts'
year='2019'
menu='<Image>/Layer'
desc='Outline layer contents'
whoiam='\n'+os.path.abspath(sys.argv[0])


print '---------------------------------------------------------'
register(
    'ofn-outline-text',
    desc,desc+whoiam,author,author,year,desc+'...',
    '*',
    [
        (PF_IMAGE, 'image', 'Input image', None),
        (PF_DRAWABLE, 'layer', 'Input layer', None),
        (PF_FLOAT, 'lineWidth','Line Width', 10.),
        (PF_OPTION, 'position', 'Position',PositionOpts.OVER,PositionOpts.labels),
        (PF_OPTION, 'joinStyle', 'Join style',JoinStyles.MITER,JoinStyles.labels),
        (PF_SLIDER, 'miterLimit','Miter limit',10,(0,100,1))
    ],
    [],
    outlineText,
    menu=[menu,'<Image>/Test'][debug]
)

main()
