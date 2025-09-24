#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to create images that are comninations of layers
# (c) Ofnuts 2022
#
#   History:
#
#   v0.0: 2021-12-xx: First published version
#   v0.1: 2022-03-01:   Use link selection
#                       Support direct toggle of layers
#                       Add name pattern for saved files
#                       Remove PNG hardcoding
#                       Get save parameters from dialog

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

import sys,os,time,traceback
from itertools import product

from gimpfu import *

debug='OFN_DEBUG' in os.environ
  
def trace(format,*args):
    if debug:
        print format % args

# Walks like a duck, quacks like a duck, must be a duck
# Dummy layer class to replace a toggled-off layer
# Avoid a lot of testing for actual layer
class MockLayer(object):
    def __init__(self,name):
        self.name='('+name+')'
        self.visible=True

def showLayers(layers,state):
    for l in layers:
        l.visible=state

def combinableLayersVisible(combinableLayers,state):
    for g in combinableLayers:
        showLayers(g,state)

def combinableLayersFor(child):
    if isinstance(child,gimp.GroupLayer):
        return [l for l in child.layers if l.visible]
    else:
        return [child,MockLayer(child.name)]

def exportLayersCombinations(image,directory,namePattern):

    try:
        if not image.filename:
            imageName='Combinations'
        else:
            imageName,_=os.path.splitext(os.path.basename(image.filename))
            
        # We combine the visible things in the visible first level groups
        # list (one per 1st level group) of lists of layers
        # Single toggable layers are implemented as a list [layer,None]
        combinableLayers=[combinableLayersFor(child) for child in image.layers if child.linked]

        # hide all these layers
        combinableLayersVisible(combinableLayers,False)
        
        # itertools product(lists...) will generate all combos of one item in each list
        formatValues={}
        formatValues['imageName']=imageName
        for i,layers in enumerate(product(*combinableLayers)):
            print layers
            showLayers(layers,True)
            layersAll="-".join([l.name for l in layers])
            layersShown="-".join([l.name for l in layers if isinstance(l,gimp.Layer)])
            formatValues['layersAll']=layersAll
            formatValues['layersShown']=layersShown
            formatValues['index0']=i
            formatValues['index1']=i+1
            try:
                filename=namePattern.format(**formatValues)
            except KeyError as e:
                raise Exception('No formatting variable called "%s"' % e.args[0])        
            
            outputName=filename=os.path.join(directory,filename)
            savedLayer=pdb.gimp_layer_new_from_visible(image,image,"###")
            trace("Saving %s", outputName)
            pdb.gimp_file_save(image,savedLayer,outputName,outputName,run_mode=[RUN_WITH_LAST_VALS,RUN_INTERACTIVE][i==0])
            gimp.delete(savedLayer)
            showLayers(layers,False)
    
        # restore all these layers
        combinableLayersVisible(combinableLayers,True)
            
    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()
    
### Registrations

# Some variables to avoid repeating myself
### Registrations
author='Ofnuts'
year='2021'
exportMenu='<Image>/File/Export/'
exportDesc='Export layer combinations'
whoiam='\n'+os.path.abspath(sys.argv[0])

register(
    'ofn-export-layers-combinations',
    exportDesc,exportDesc+whoiam,author,author,year,exportDesc+'...',
    '*',
    [
        (PF_IMAGE,      'image',        'Input image', None),
        (PF_DIRNAME,    'directory',    'Directory',   '.'),
        (PF_STRING,     'namePattern',  'Layer name',  '{imageName}-{layersAll}.png'),
    ],
    [],
    exportLayersCombinations,
    menu=exportMenu
)
    
main()
