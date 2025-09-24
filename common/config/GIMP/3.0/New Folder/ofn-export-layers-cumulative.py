#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to create images that are comninations of layers
# (c) Ofnuts 2022
#
#   History:
#
#   v0.0: 2022-05-12: First published version
#   v0.1: 2024-06-18: Fix problem with all-transparent first image
#                     Add "layersCombined" name namePattern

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

def showLayers(layers,state):
    for l in layers:
        l.visible=state

def exportLayersCumulative(image,directory,namePattern):
    trace('-----------------------------------------------')
    cumulableLayers=[]
    try:
        if not image.filename:
            imageName='Accumulations'
        else:
            imageName,_=os.path.splitext(os.path.basename(image.filename))
            
        cumulableLayers=[l for l in image.layers if l.linked and l.visible]
        cumulableLayers.reverse()
        trace("Accumulating %d layers: %s",len(cumulableLayers),cumulableLayers)

        # hide all these layers
        showLayers(cumulableLayers,False)
        
        formatValues={}
        formatValues['imageName']=imageName
        formatValues['layersAll']="-".join([l.name for l in cumulableLayers])
        for i in range(0,1+len(cumulableLayers)):
            layers=cumulableLayers[:i]
            trace("Exporting accumulation of: %s", layers)
            showLayers(layers,True)
            layersAll="-".join([l.name for l in layers])
            formatValues['topLayer']=layers[-1].name if layers else '[none]'
            formatValues['index0']=i
            formatValues['index1']=i+1
            formatValues['layersCombined']="-".join([l.name for l in layers])
            try:
                filename=namePattern.format(**formatValues)
            except KeyError as e:
                raise Exception('No formatting variable called "%s"' % e.args[0])        
            
            outputName=filename=os.path.join(directory,filename)
            savedLayer=pdb.gimp_layer_new_from_visible(image,image,"###")
            image.add_layer(savedLayer,0)
            trace("Saving %s (%dx%d) as %s", savedLayer.name,savedLayer.width, savedLayer.height, outputName)
            #raw_input("waiting...")
            pdb.gimp_file_save(image,savedLayer,outputName,outputName,run_mode=[RUN_WITH_LAST_VALS,RUN_INTERACTIVE][i==0])
            image.remove_layer(savedLayer)
            #gimp.delete(savedLayer)
            showLayers(layers,False)
    
        # restore all these layers
        showLayers(cumulableLayers,True)
        trace("Done exporting layers")
            
    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()

    # restore all these layers
    if cumulableLayers:
        showLayers(cumulableLayers,True)
    
### Registrations

# Some variables to avoid repeating myself
### Registrations
author='Ofnuts'
year='2024'
exportMenu='<Image>/File/Export/'
exportDesc='Export layer accumulations'

register(
    'ofn-export-layers-cumulative',
    exportDesc,exportDesc,author,author,year,exportDesc+'...',
    '*',
    [
        (PF_IMAGE,      'image',        'Input image', None),
        (PF_DIRNAME,    'directory',    'Directory',   '.'),
        (PF_STRING,     'namePattern',  'File name',  '{imageName}-{index0}.png'),
    ],
    [],
    exportLayersCumulative,
    menu=exportMenu
)
    
main()
