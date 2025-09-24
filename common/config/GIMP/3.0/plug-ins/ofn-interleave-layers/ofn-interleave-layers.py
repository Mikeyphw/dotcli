#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to interleave layers from two different images
# (c) Ofnuts 2019
#
#   History:
#
#   v0.0: 2012-01-30: First published version
#   v0.1: 2012-01-30: Fix image created grayscale
#                     Add Merge option
#   v0.2: 2012-01-30: Minor fixes (labels in dialog)
#   v0.3: 2012-02-07: Add single-layer mode
#   v0.4: 2012-07-09: Add 'sprite' single-layer mode
#   v0.5: 2014-05-30: Fix bug when adding invisible layer
#   v0.6: 2019-10-05: Repackage, add 2.10 layer modes, better control on layer names
#   v0.7: 2020-04-17: Fix bug when issuing error message.
#   v0.8: 2020-04-25: Make layer mode generation dynamic to support more Gimp releases.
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
from collections import namedtuple
from gimpfu import *
  
debug='OFN_DEBUG' in os.environ
  
def trace(s):
    if debug:
        print s

# Init with [(symbol,label,value,)...((symbol,label,value)]
def createValuedOpts(name,triplets):
    optsclass=namedtuple(name+'Type',[symbol for symbol,_,_ in triplets]+['labels','labelTuples','values'])
    opts=optsclass(*(
                    range(len(triplets))
                    +[[label for _,label,_ in triplets]]
                    +[[(label,i) for i,(_,label,_) in enumerate(triplets)]]
                    +[[value for _,_,value in triplets]]
                    ))
    return opts

# Small hurdle to overcome, layers mode are added between point releases (not speaking
# of 2.8 vs 2.10), so we have to be cautious about which modes we add to the list, so we build
# a list that contains only modes that are known to the release we run on.

# In 2.8, LAYER_MODE_NORMAL resolves to the 2.8 version (0), while it resolves to 28 in 2.10.

possibleModes=[
# Gimp 2.10 modes, some of these resolve to 2.8 names under 2.8
        ('SHOULD_NOT_SHOW_UP'   ,'Should not show up'     ),
        ('NORMAL'               ,'Normal'                 ),
        ('DISSOLVE'             ,'Dissolve'               ),
        ('BEHIND'               ,'Behind'                 ),
        ('MULTIPLY'             ,'Multiply'               ),
        ('SCREEN'               ,'Screen'                 ),
        ('OVERLAY'              ,'Overlay'                ),
        ('DIFFERENCE'           ,'Difference'             ),
        ('ADDITION'             ,'Addition'               ),
        ('SUBTRACT'             ,'Subtract'               ),
        ('DARKEN_ONLY'          ,'Darken Only'            ),
        ('LIGHTEN_ONLY'         ,'Lighten Only'           ),
        ('HSV_HUE'              ,'HSV Hue'                ),
        ('HSV_SATURATION'       ,'HSV Saturation'         ),
        ('HSL_COLOR'            ,'HSL Color'              ),
        ('HSV_VALUE'            ,'HSV Value'              ),
        ('LCH_HUE'              ,'LCH Hue'                ),
        ('LCH_CHROMA'           ,'LCH Chroma'             ),
        ('LCH_COLOR'            ,'LCH Color'              ),
        ('LCH_LIGHTNESS'        ,'LCH Lightness'          ),
        ('DIVIDE'               ,'Divide'                 ),
        ('DODGE'                ,'Dodge'                  ),
        ('BURN'                 ,'Burn'                   ),
        ('HARDLIGHT'            ,'Hard Light'             ),
        ('SOFTLIGHT'            ,'Soft Light'             ),
        ('GRAIN_EXTRACT'        ,'Grain Extract'          ),
        ('GRAIN_MERGE'          ,'Grain Merge'            ),
        ('VIVID_LIGHT'          ,'Vivid Light'            ),
        ('PIN_LIGHT'            ,'Pin Light'              ),
        ('LINEAR_LIGHT'         ,'Linear Light'           ),
        ('HARD_MIX'             ,'Hard Mix'               ),
        ('EXCLUSION'            ,'Exclusion'              ),
        ('LINEAR_BURN'          ,'Linear Burn'            ),
        ('LUMA_DARKEN_ONLY'     ,'Luma Darken Only'       ),
        ('LUMA_LIGHTEN_ONLY'    ,'Luma Lighten Only'      ),
        ('LUMINANCE'            ,'Luminance'              ),
        ('COLOR_ERASE'          ,'Color Erase'            ),
        ('ERASE'                ,'Erase'                  ),
        ('MERGE'                ,'Merge'                  ),
        ('SPLIT'                ,'Split'                  ),
        ('PASS_THROUGH'         ,'Pass-Through'           ),
        ('REPLACE'              ,'Replace'                ),
        ('ANTI-ERASE'           ,'Anti-erase',            ),
# Lecacy modes, only used in 2.10             
        ('NORMAL_LEGACY'        ,'Normal (Legacy)'        ),
        ('BEHIND_LEGACY'        ,'Behind (Legacy)'        ),
        ('MULTIPLY_LEGACY'      ,'Multiply (Legacy)'      ),
        ('SCREEN_LEGACY'        ,'Screen (Legacy)'        ),
        ('OVERLAY_LEGACY'       ,'Overlay (Legacy)'       ),
        ('DIFFERENCE_LEGACY'    ,'Difference (Legacy)'    ),
        ('ADDITION_LEGACY'      ,'Addition (Legacy)'      ),
        ('SUBTRACT_LEGACY'      ,'Subtract (Legacy)'      ),
        ('DARKEN_ONLY_LEGACY'   ,'Darken Only (Legacy)'   ),
        ('LIGHTEN_ONLY_LEGACY'  ,'Lighten Only (Legacy)'  ),
        ('HSV_HUE_LEGACY'       ,'HSV Hue (Legacy)'       ),
        ('HSV_SATURATION_LEGACY','HSV Saturation (Legacy)'),
        ('HSL_COLOR_LEGACY'     ,'HSL Color (Legacy)'     ),
        ('HSV_VALUE_LEGACY'     ,'HSV Value (Legacy)'     ),
        ('DIVIDE_LEGACY'        ,'Divide (Legacy)'        ),
        ('DODGE_LEGACY'         ,'Dodge (Legacy)'         ),
        ('BURN_LEGACY'          ,'Burn (Legacy)'          ),
        ('HARDLIGHT_LEGACY'     ,'Hard Light (Legacy)'    ),
        ('SOFTLIGHT_LEGACY'     ,'Soft Light (Legacy)'    ),
        ('GRAIN_EXTRACT_LEGACY' ,'Grain Extract (Legacy)' ),
        ('GRAIN_MERGE_LEGACY'   ,'Grain Merge (Legacy)'   ),
        ('COLOR_ERASE_LEGACY'   ,'Color Erase (Legacy)'   ),
    ]

availableModes=[(name,label,globals()['LAYER_MODE_'+name]) for name,label in possibleModes if 'LAYER_MODE_'+name in globals()]
Modes=createValuedOpts('Modes',availableModes)

SIZES_MISMATCH="Sizes of images don't match! %s: %dx%d, %s: %dx%d" 
LAYERS_MISMATCH="Numbers of visible layers in both images don't match! %s: %d, %s: %d" 

def copyLayers(target,imageLayers,mergeLayers,opacity,mode,applyMerge):
    target.disable_undo()
    for baseSource,overSource in reversed(zip(imageLayers,mergeLayers)):
        base= pdb.gimp_layer_new_from_drawable(baseSource,target)
        over= pdb.gimp_layer_new_from_drawable(overSource,target)
        target.add_layer(base,0)
        target.add_layer(over,0)
        over.mode=mode
        over.opacity=opacity
        base.visible=True
        over.visible=True        
        if applyMerge:
            base=pdb.gimp_image_merge_down(target,over,EXPAND_AS_NECESSARY)
            base.name=baseSource.name
    target.enable_undo()
    
def interleave_multiple(image,drawable,merge,opacity,mode,applyMerge):
    target=None
    try:
        if image.height!=merge.height or image.width!=merge.width:
            raise Exception(SIZES_MISMATCH % (image.name,image.width,image.height, merge.name,merge.width,merge.height))
        
        # Obtain list of layers
        imageLayers=[layer for layer in image.layers if layer.visible]
        mergeLayers=[layer for layer in merge.layers if layer.visible]
        
        imageLayersCount= len(imageLayers)
        mergeLayersCount= len(mergeLayers)
        #print imageLayersCount, mergeLayersCount
        if imageLayersCount != mergeLayersCount:
            raise Exception(LAYERS_MISMATCH % (image.name,imageLayersCount,merge.name,mergeLayersCount))
        target=pdb.gimp_image_new(image.width, image.height, RGB)
        copyLayers(target,imageLayers,mergeLayers,opacity*1.,Modes.values[mode],applyMerge)
        gimp.Display(target)
            
    except Exception as e:
        print e.args[0]
        pdb.gimp_message(e.args[0])
        if target:
            gimp.delete(target)
    
def copyLayerOver(target,imageLayers,mergeLayer,opacity,mode,applyMerge):
    target.disable_undo()
    for baseSource in reversed(imageLayers):
        base= pdb.gimp_layer_new_from_drawable(baseSource,target)
        over= pdb.gimp_layer_new_from_drawable(mergeLayer,target)
        target.add_layer(base,0)
        target.add_layer(over,0)
        over.mode=mode
        over.opacity=opacity
        base.visible=True
        over.visible=True        
        if applyMerge:
            base=pdb.gimp_image_merge_down(target,over,EXPAND_AS_NECESSARY)
            base.name=baseSource.name
    target.enable_undo()

def interleave_single_over(image,drawable,merge,opacity,mode,applyMerge):
    try:
        if image.height!=merge.height or image.width!=merge.width:
            raise Exception(SIZES_MISMATCH % (image.name,image.width,image.height, merge.name,merge.width,merge.height))
        
        # Obtain list of layers
        imageLayers=[layer for layer in image.layers if layer.visible]
        target=pdb.gimp_image_new(image.width, image.height, RGB)
        copyLayerOver(target,imageLayers,merge,opacity*1.,Modes.values[mode],applyMerge)
        gimp.Display(target)
            
    except Exception as e:
        print e.args[0]
        pdb.gimp_message(e.args[0])
        if target: 
            gimp.delete(target)
    
def copyLayerUnder(target,imageLayers,mergeLayer,opacity,mode,applyMerge):
    target.disable_undo()
    for overSource in reversed(imageLayers):
        base= pdb.gimp_layer_new_from_drawable(mergeLayer,target)
        over= pdb.gimp_layer_new_from_drawable(overSource,target)
        target.add_layer(base,0)
        target.add_layer(over,0)
        over.mode=mode
        over.opacity=opacity
        base.visible=True
        over.visible=True
        if applyMerge:
            base=pdb.gimp_image_merge_down(target,over,EXPAND_AS_NECESSARY)
            base.name=overSource.name
    target.enable_undo()

def interleave_single_under(image,drawable,merge,opacity,mode,applyMerge):
    target=None
    try:
        if image.height!=merge.height or image.width!=merge.width:
            raise Exception(SIZES_MISMATCH % (image.name,image.width,image.height, merge.name,merge.width,merge.height))
        
        # Obtain list of layers
        imageLayers=[layer for layer in image.layers if layer.visible]
        target=pdb.gimp_image_new(image.width, image.height, RGB)
        copyLayerUnder(target,imageLayers,merge,opacity*1.,Modes.values[mode],applyMerge)
        gimp.Display(target)
            
    except Exception as e:
        print e.args[0]
        pdb.gimp_message(e.args[0])
        if target:
            gimp.delete(target)
    
### Registrations
whoiam='\n'+os.path.abspath(sys.argv[0])

author='Ofnuts'
copyrightYear='2019'
imageType='RGB*'
menuLocation='<Image>/Image/Interleave layers'

parmImage=(PF_IMAGE, 'image', 'Input image', None)
parmDrawable=(PF_DRAWABLE, 'drawable', '***', None)
parmSourceImage=(PF_IMAGE, 'source', 'Layers source:', None)
parmSourceLayer=(PF_DRAWABLE, 'source', 'Layer:', None)
parmOpacity=(PF_SLIDER, 'opacity',  'Opacity:', 100, (0, 100, 1))
parmMode=(PF_OPTION, 'mode', 'Mode:', Modes.NORMAL, Modes.labels)
parmMerge=(PF_TOGGLE, 'applyMerge', 'Merge:', 1)
    
register(
    'ofn-interleave-multiple-layers',
    'Stack over stack'+whoiam,
    'Interleave a stack of layers over the current layers',
    author,author,copyrightYear,
    'Interleave a stack of layers over the current layers...',
    imageType,
    [parmImage,parmDrawable,parmSourceImage,parmOpacity,parmMode,parmMerge],[],
    interleave_multiple,
    menu=menuLocation,
)

register(
    'ofn-interleave-single-layer-over',
    'Single layer over stack (title)'+whoiam,
    'Interleave single layer over stack (title mode)',
    author,author,copyrightYear,
    'Interleave single layer over stack (title mode)...',
    imageType,
    [parmImage,parmDrawable,parmSourceLayer,parmOpacity,parmMode,parmMerge],[],
    interleave_single_over,
    menu=menuLocation,
)

register(
    'ofn-interleave-single-layer-under',
    'Single layer under stack (sprite)'+whoiam,
    'Interleave single layer under stack (sprite mode)',
    author,author,copyrightYear,
    'Interleave single layer under stack (sprite mode)',
    imageType,
    [parmImage,parmDrawable,parmSourceLayer,parmOpacity,parmMode,parmMerge],[],
    interleave_single_under,
    menu=menuLocation,
)
    
main()       
