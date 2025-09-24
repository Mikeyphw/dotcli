#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to save all layers in an image as separate files.

# (c) Ofnuts 2023
#
#   History:
#
#   v0.0: 2017-12-12 First published version
#   v0.1: 2018-02-22 Change/add name/rawName formatting values
#   v0.2: 2023-01-08 Add support for group structure
#                    Use standard export dialog on first layer, reuse same settings on others
#   v0.3: 2023-07-14 Handle copied layers with autogerated names ('image.ext  copy', 'image.ext copy#1'..)
#   v0.4: 2023-10-18 Fix default directory name
#   v0.5: 2023-10-24 Add offsetX/offsetY values in format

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

import sys,os,os.path,re,traceback
from gimpfu import *

debug='OFN_DEBUG' in os.environ
  
def trace(format,*args):
    if debug:
        print format % args

def countLayersUnder(parent):
    count=0
    for l in parent.layers:
        if isinstance(l,gimp.GroupLayer):
            count+=countLayersUnder(l)
        else:
            count+=1
    return count

def countLayersIn(parent):
    count=0
    for l in parent.layers:
        if not isinstance(l,gimp.GroupLayer):
            count+=1
    return count

def simpleLayerName(fullName):
    '''
    Tries to nicely handle auto-numbered layers: 'Layer.jpg copy #1'
    '''
    copyNumber=''
    name,ext=os.path.splitext(fullName)
    if ext:
        numberedCopy=re.match(r'.*( copy( \#\d+)?)$',ext)
        if numberedCopy:
            name+=numberedCopy.group(1)
    return name

class LayerExporter(object):
    def __init__(self,image,rootDir,namePattern,hierarchySep,hierarchySave):
        trace('Image: %s, rootDir: %s, namePattern: "%s", hierarchySep: "%s", hierarchySave: %r',image,rootDir,namePattern,hierarchySep,hierarchySave)
        self.image=image
        self.rootDir=rootDir
        self.namePattern=namePattern
        self.hierarchySep=hierarchySep[:2] if hierarchySep else '-' 
        self.hierarchySave=hierarchySave
        
        self.layerImageIndex=0   # Global layer index
        self.layersImageCount=0
        self.imageValues={}

    
    def exportLayer(self,layer,hierarchy,groupValues,layerGroupIndex,layersGroupCount):
        layerValues={}
        layerValues['numDown0']=self.layerImageIndex
        layerValues['numDown1']=self.layerImageIndex+1
        layerValues['numUp0']=self.layersImageCount-(self.layerImageIndex+1)
        layerValues['numUp1']=self.layersImageCount-self.layerImageIndex
        layerValues['imageNumDown0']=self.layerImageIndex
        layerValues['imageNumDown1']=self.layerImageIndex+1
        layerValues['imageNumUp0']=self.layersImageCount-(self.layerImageIndex+1)
        layerValues['imageNumUp1']=self.layersImageCount-self.layerImageIndex
        layerValues['groupNumDown0']=layerGroupIndex
        layerValues['groupNumDown1']=layerGroupIndex+1
        layerValues['groupNumUp0']=layersGroupCount-(layerGroupIndex+1)
        layerValues['groupNumUp1']=layersGroupCount-layerGroupIndex
        layerValues['rawName']=layer.name
        layerValues['name']=simpleLayerName(layer.name)
        layerValues['width']=layer.width
        layerValues['height']=layer.height
        layerValues['offsetX']=layer.offsets[0]
        layerValues['offsetY']=layer.offsets[1]

        trace("groupValues: %r, layerValues: %r", groupValues, layerValues)
        try:
            fileName=self.namePattern.format(**dict(groupValues,**layerValues))
        except KeyError as e:
            raise Exception('No formatting variable called "%s"' % e.args[0])        

        directory=os.path.join(self.rootDir,*hierarchy) if self.hierarchySave else self.rootDir
        if not os.path.isdir(directory):
            os.makedirs(directory)
        filePath=os.path.join(directory,fileName)
        # Depending on RUN_INTERACTIVE/RUN_WITH_LAST_VALS Gimp will export a layer or a whole
        # image, so we play it safe by isolating the layer in its own image 
        exportImage=gimp.Image(layer.width,layer.height,self.image.base_type)
        exportLayer=pdb.gimp_layer_new_from_drawable(layer, exportImage)
        exportLayer.set_offsets(0,0)
        exportImage.add_layer(exportLayer,0)
        pdb.gimp_file_save(exportImage,exportLayer,filePath,filePath,run_mode=RUN_INTERACTIVE if self.layerImageIndex==0 else RUN_WITH_LAST_VALS)
        gimp.delete(exportImage)
        self.layerImageIndex+=1

    def exportLevel(self,parent,hierarchy): 
        trace("Parent: %s, hierarchy: %r", parent,hierarchy)
        groupValues=dict(self.imageValues)
        layersGroupCount=countLayersIn(parent)
        groupValues['groupCount']=layersGroupCount
        groupValues['parent']=hierarchy[-1] if hierarchy else '' 
        groupValues['hierarchy']=self.hierarchySep[0].join(hierarchy)+self.hierarchySep[-1] if hierarchy else ''
        trace("groupValues['hierarchy']=%s",groupValues['hierarchy'])
        
        layerGroupIndex=0
        for layer in parent.layers:
            if isinstance(layer,gimp.GroupLayer):
                self.exportLevel(layer,hierarchy+[layer.name])
            else:
                self.exportLayer(layer,hierarchy,groupValues,layerGroupIndex,layersGroupCount)
                layerGroupIndex+=1
            
    def export(self):
        if not self.image.filename:
            imageName='Untitled'
        else:
            imageName,_=os.path.splitext(os.path.basename(self.image.filename))
        self.imageValues['imageName']=imageName
        hierarchy=[]
        self.layersImageCount=countLayersUnder(self.image)
        self.imageValues['count']=self.layersImageCount
        self.imageValues['imageCount']=self.layersImageCount
        self.exportLevel(self.image,hierarchy)

def exportLayers(image,rootDir,namePattern,hierarchySep,hierarchySave):

    try:
        LayerExporter(image,rootDir,namePattern,hierarchySep,hierarchySave).export()
            
    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()
    
### Registrations
author='Ofnuts'
year='2022'
exportMenu='<Image>/File/Export/'
exportDesc='Export all layers'
whoiam='\n'+os.path.abspath(sys.argv[0])

register(
    'ofn-export-layers',
    exportDesc,exportDesc+whoiam,author,author,year,exportDesc+'...',
    '*',
    [
        (PF_IMAGE,      'image',        'Input image', None),
        (PF_DIRNAME,    'directory',    'Directory',   '.'),
        (PF_STRING,     'namePattern',  'Layer name',   '{imageName}@{hierarchy}{name}.png'),
        (PF_STRING,     'hierarchySep', 'Hierarchy separator', '-'),
        (PF_TOGGLE,     'hierarchySave','Groups to directories', False),
    ],
    [],
    exportLayers,
    menu=exportMenu
)
    
main()
