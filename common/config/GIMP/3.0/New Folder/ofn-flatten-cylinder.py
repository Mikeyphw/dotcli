#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to flatten a cylinder surface
# (c) Ofnuts 2023
#
#   History:
#
#   v0.0: 2023-03-24: First published version
#   v0.1: 2023-03-26: Better gradient cleanup (thx Pixlab)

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
  
displaceName="#flatten-cylinder-map#"
flattenedName="Flattened"
gradientName='#flatten-cylinder-map#'
  
def trace(format,*args):
    if debug:
        print format % args
        
'''
To flatten: 

    - Assuming radius R and angle from center α
    - point at projected x from center corresponds to angle α=arcsin(x/R)
    - if flattened its actual "flat" distance from center would be R*α
    - for instance x=R (border) is one quarter of circle unrolled so π/2=1.57..
    - Correction is therefore α-sin(α) 
    - Or since x=sin(α): arcsin(x)-x with x in [-1,+1]
    - So at the ends the correction is ±(π/2-1)=±0.57..

Flattening is done by applying a displace map generated with a gradient

Gradient stops at regularly spaced angles.

Displacement max is π/2-1=0.5708=maxDisp

At step i of [0..N]:

    * angle is: π*(i/N)-0.5) 
    * Point at  "sin(angle)" is flattened to "angle"
    * So origin of "angle" os point at "sin(angle)", so raw shift is "sin(angle)-angle" (in [-maxDisp,+maxDisp])
    * tp map to [0.0 .. 1.0] for map levels [-maxDisp .. +maxDisp] is scaled to [-0.5 .. +0.5] and 0.5 is added
    * color is .5+(rawShift)*.5/maxDisp) or (1+(rawShift))/maxDisp)/2.
    * stop position is i/N
'''

# Cleanup all past and present gradient that we generated
# with try/except to avoid problems
def cleanupGradients():
    count,gradients=pdb.gimp_gradients_get_list('^'+gradientName)
    for g in gradients:
        try:
            trace("Deleting gradient %s",g)
            pdb.gimp_gradient_delete(g)
        except:
            pass

# generator for stop values
def generateStops(intervals):
    maxDisp=math.pi/2-1
    stopCount=intervals+1
    for i in range(stopCount+1):
        stop=float(i)/stopCount
        angle=math.pi*((float(i)/stopCount)-0.5)
        rawShift=math.sin(angle)-angle
        scaledShift=(1+rawShift/maxDisp)/2
        color=gimpcolor.RGB(scaledShift,scaledShift,scaledShift)
        #trace("%03s, %6.4f, %6.4f, %r, %r" ,i,stop,scaledShift,i==0,i==stopCount)
        yield i,stop,color,i==0,i==stopCount
    
def makeGradient(gradient,intervals):
    '''
    Stops are position/color pairs
    First and last are assumed to be exactly at 0 and 1.
    '''
    name=pdb.gimp_gradient_new(gradient) # Created gradient is Black to white (not FG to BG)

    # Index i: also index of interval after stop, also 1+index of last interval in gradient
    for i, stop,color,first,last in generateStops(intervals):
        #trace("Doing stop #%d", i)
        if first:
            pdb.gimp_gradient_segment_set_left_color(name,i,color,100.)
        elif last:
            pdb.gimp_gradient_segment_set_right_color(name,i-1,color,100.)
        else:
            pdb.gimp_gradient_segment_set_middle_pos(name,i-1,stop) # middle point where we cut
            pdb.gimp_gradient_segment_range_split_midpoint(name, i-1,-1)
            pdb.gimp_gradient_segment_set_right_color(name, i-1, color,100.)
            pdb.gimp_gradient_segment_set_left_color(name, i, color,100.)
    return name

def insertInSameParent(copy,layer):
    if layer.parent:
        layer.image.insert_layer(copy,layer.parent,-1) # Above active layer
    else:
        layer.image.add_layer(copy,-1) # Above active layer

def createCopy(layer,name):
    copy=layer.copy()
    copy.name=name
    insertInSameParent(copy,layer)
    return copy

def createEmptyCopy(layer,name):
    copy=gimp.Layer(layer.image,name,layer.width,layer.height,layer.type,100.,layer.mode)
    copy.set_offsets(*layer.offsets)
    insertInSameParent(copy,layer)
    return copy

def resizeToTarget(layer):
    '''
    Make the new layer fit the expected result. 
    The selection width is a diameter, the result will be diam*pi/2
    '''
    _,x1,y1,x2,y2=pdb.gimp_selection_bounds(layer.image)
    radius=(x2-x1)/2.
    middle=(x1+x2)/2.
    halfWidth=radius*math.pi/2.
    left=int(math.floor(middle-halfWidth))
    right=int(math.ceil(middle+halfWidth))
    top=y1
    height=y2-y1
    offsetX,offsetY=layer.offsets
    layer.resize(right-left,height,offsetX-left,offsetY-top)
    layer.add_alpha()
    pdb.gimp_selection_invert(layer.image)
    if pdb.gimp_selection_is_empty(layer.image): # Had Select > All
        trace("Running with full selection: no erasure")
    else:
        pdb.gimp_drawable_edit_clear(layer)
    return ((right-left)-(x2-x1))/2.
    
def fillDisplaceMap(displaceMap,intervals):
    cleanupGradients()
    gradient=makeGradient(gradientName,intervals)
    pdb.gimp_context_set_gradient(gradient)
    pdb.gimp_drawable_fill(displaceMap,FILL_BACKGROUND) # Set alpha channel to non-transparent
    # Using dithering is not an option since it adds some randomess to the displace offset
    # and the output looks as if spread noise had been applied.
    pdb.gimp_drawable_edit_gradient_fill(displaceMap, GRADIENT_LINEAR,0.,False,0,0.,False,0,0,displaceMap.width,0)

def flattenCylinder(image,layer):
    image.undo_group_start()
    gimp.context_push()
    flattenedLayer=None
    
    try: 

        #trace("Image: %r, Layer: %r , dummyInt: %r", image, layer, dummyInt) 
        if layer.name == displaceName or layer.name[:len(flattenedName)]==flattenedName:
            raise Exception("Not running on source layer!")
        if isinstance(layer,gimp.Channel) or isinstance(layer,gimp.GroupLayer):
            raise Exception("Procedure only works on layers")
        if  pdb.gimp_selection_is_empty(image):
            raise Exception("Procedure requires an existing selection")
        if  pdb.gimp_image_get_precision(image) in [PRECISION_U8_LINEAR, PRECISION_U8_GAMMA]:
            pdb.gimp_message("Procedure works better in high precision images!")

        trace("Layer: %r", layer) 

        if debug:
            existingMap=pdb.gimp_image_get_layer_by_name(image,displaceName)
            if existingMap:
                image.remove_layer(existingMap)
        savedSelection=pdb.gimp_selection_save(image)
        flattenedLayer=createCopy(layer,"%s <%s>" % (flattenedName,layer.name))        
        extendBy=resizeToTarget(flattenedLayer)
        #raise Exception("Done")
        pdb.gimp_selection_none(image)
        displaceMap=createEmptyCopy(flattenedLayer,displaceName)
        fillDisplaceMap(displaceMap,180)
        displaceMap.visible=False
        pdb.plug_in_displace(image,flattenedLayer,extendBy,0,True,False,displaceMap,displaceMap,2)
        if not debug:
            image.remove_layer(displaceMap)
            cleanupGradients()
        pdb.gimp_image_select_item(image,CHANNEL_OP_REPLACE,savedSelection)
        image.remove_channel(savedSelection)
        pdb.gimp_image_set_active_layer(image,flattenedLayer)
        
    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()
    #gimp.context_pop()
    image.undo_group_end()
    return flattenedLayer
    
desc='Flatten cylinder'
author='Ofnuts'
copyright='2023'

register(
    'ofn-flatten-cylinder',
    desc,desc,author,author,copyright,desc+'...',
    '*',
    [
        (PF_IMAGE,'image','Input image',None),
        (PF_DRAWABLE,'layer','Input layer',None),
    ],
    [
        (PF_DRAWABLE,'layer','output layer',None),

    ],
    flattenCylinder,
    menu="<Image>/Test" if debug else "<Image>/Filters/Map/"
)
    
main()
