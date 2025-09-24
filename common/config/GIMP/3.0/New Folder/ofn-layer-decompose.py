#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to decompose a layer into layers for each channel

# (c) Ofnuts 2024
#
#   History:
#
#   v0.0: 2022-04-17 First published version
#   v0.1: 2022-04-17 DRY
#   v0.2: 2024-01-18 Add Composite mode and Group Flattening options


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

import sys,os,os.path,traceback
from collections import namedtuple


from gimpfu import *
import gimpcolor

debug='OFN_DEBUG' in os.environ
  
def trace(format,*args):
    if debug:
        print format % args

def createOpts(name,pairs):
    optsclass=namedtuple(name+'Type',[symbol for symbol,label in pairs]+['labels','labelTuples'])
    opts=optsclass(*(
                    range(len(pairs))
                    +[[label for symbol,label in pairs]]
                    +[[(label,i) for i,(symbol,label) in enumerate(pairs)]]
                    ))
    return opts

def createValuedOpts(name,triplets):
    optsclass=namedtuple(name+'Type',[symbol for symbol,_,_ in triplets]+['labels','labelTuples','values'])
    opts=optsclass(*(
                    range(len(triplets))
                    +[[label for _,label,_ in triplets]]
                    +[[(label,i) for i,(_,label,_) in enumerate(triplets)]]
                    +[[value for _,_,value in triplets]]
                    ))
    return opts

FlattenGroup=createOpts('FlattenGroup',[('NO','No'),('YES','Yes')])

CompositeMode=createValuedOpts('CompositeMode',[
                        ('AUTO'             ,"Auto"             ,LAYER_COMPOSITE_AUTO),
                        ('UNION'            ,"Union"            ,LAYER_COMPOSITE_UNION),
                        ('INTERSECTION'     ,"Intersection"     ,LAYER_COMPOSITE_INTERSECTION),
                        ('CLIP_TO_LAYER'    ,"Clip to layer"    ,LAYER_COMPOSITE_CLIP_TO_LAYER),
                        ('CLIP_TO_BACKDROP' ,"Clip to backdrop" ,LAYER_COMPOSITE_CLIP_TO_BACKDROP),
                        ])

def createGroup(image,layer,topGroup,channelColor,channelName,compositeMode,flattenGroup):

    # Create enclosing group
    channelGroup=gimp.GroupLayer(image,channelName+" component")
    image.insert_layer(channelGroup,topGroup,0)
    pdb.gimp_layer_set_mode(channelGroup,LAYER_MODE_ADDITION)
    pdb.gimp_layer_set_composite_mode(channelGroup,compositeMode)

    # Create copy of original layer
    # Original layer characteristics are supported by surrogate group
    # so these are reset in the copy
    layerCopy=layer.copy()
    pdb.gimp_layer_set_opacity(layerCopy,100.)
    pdb.gimp_layer_set_mode(layerCopy,LAYER_MODE_NORMAL)
    pdb.gimp_layer_set_composite_mode(layerCopy,LAYER_COMPOSITE_AUTO)
    layerCopy.name=layer.name+" - "+channelName
    image.insert_layer(layerCopy,channelGroup,0)

    # Create the color channel mask
    channelMask=gimp.Layer(image,channelName+" mask",image.width,image.height,RGBA_IMAGE,100,LAYER_MODE_MULTIPLY)
    image.insert_layer(channelMask,channelGroup,0)
    pdb.gimp_context_set_foreground(channelColor)
    channelMask.fill(FILL_FOREGROUND)

    if flattenGroup:
        pdb.gimp_image_merge_layer_group(image,channelGroup)

def layerDecompose(image,layer,compositeMode,flattenGroup):

    gimp.context_push()
    image.undo_group_start()
    
    try:
        layerParent=layer.parent
        layerPosition=pdb.gimp_image_get_item_position(image,layer)
        surrogateGroup=gimp.GroupLayer(image,layer.name+"- components")
        surrogateGroup.mode=layer.mode
        surrogateGroup.opacity=layer.opacity
        pdb.gimp_image_insert_layer(image,surrogateGroup,layerParent,layerPosition)
        for mask,name in [((1.0,0.0,0.0),"Red"),((0.0,1.0,0.0),"Green"),((0.0,0.0,1.0),"Blue")]:
            createGroup(image,layer,surrogateGroup,gimpcolor.RGB(*mask),name,compositeMode,flattenGroup)
        image.remove_layer(layer)
            
    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()

    image.undo_group_end()
    gimp.context_pop()
    
### Registrations
author='Ofnuts'
year='2024'
menu='<Image>/Layer/'
desc='Decompose to color channels'
whoiam='\n'+os.path.abspath(sys.argv[0])

register(
    'ofn-layer-decompose',
    desc,desc+whoiam,author,author,year,desc+'...',
    'RGB*',
    [
        (PF_IMAGE,    'image', 'Input image', None),
        (PF_DRAWABLE, 'layer', 'Input layer', None),
        (PF_OPTION,   'compositeMode', 'Composite mode', CompositeMode.AUTO, CompositeMode.labels), 
        (PF_OPTION,   'flattenGroups', 'Flatten groups', FlattenGroup.NO, FlattenGroup.labels), 
    ],
    [],
    layerDecompose,
    menu=menu
)
    
main()
