#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to crop out a grid from a layer
# (c) Ofnuts 2023
#
#   History:
#
#   v0.0: 2023-05-04: First published version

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

import sys,os,time,random,traceback

from gimpfu import *

debug='OFN_DEBUG' in os.environ

def trace(format,*args):
    if debug:
        print format % args

def round2int(*values):
    return map(lambda x:int(round(x)),values)
               
def remainingSize(span,tile,grid,offset):
    period=tile+grid
    whole,rest=divmod(span-offset,period)
    left=max(0,offset-grid)
    right=min(tile,span-offset-whole*period)
    return (whole*tile)+left+right,whole+(left!=0)+(right!=0)

def tileData(span,tile,grid,offset):
    period=tile+grid
    start=offset-(period) if offset > grid else offset
    copyPos=0
    for p in range(start,span,period):
        copyBegin=max(p,0)
        copyEnd=min(span,p+tile)
        copySize=copyEnd-copyBegin
        yield copyBegin,copySize,copyPos
        copyPos+=copySize

class GridCropper(object):
    def __init__(self,image,layer,tileH,tileV,gridH,gridV,offsetX,offsetY):
        trace("Cropper(image,layer,%d,%d,%d,%d,%d,%d)",tileH,tileV,gridH,gridV,offsetX,offsetY)
        self.image=image
        self.layer=layer
        self.tileH=tileH
        self.tileV=tileV
        self.gridH=gridH # actually width of vertical lines, 
        self.gridV=gridV # actually width of horizontal lines, 
        _,self.offsetX=divmod(offsetX,tileH+gridH)
        _,self.offsetY=divmod(offsetY,tileV+gridV)
        
    def move(self,fromH,fromY,width,height,toH,toV):
        pass;
    
    def crop(self):
        pdb.gimp_context_set_feather(False)
        
        outH,countH=remainingSize(self.layer.width,self.tileH,self.gridH,self.offsetX)
        outV,countV=remainingSize(self.layer.height,self.tileV,self.gridV,self.offsetY)
        outImage=gimp.Image(outH,outV,RGB)
        outLayer=gimp.Layer(outImage,"%s (cropped)" % self.layer.name,outH,outV,RGBA_IMAGE,100,NORMAL_MODE)
        outImage.add_layer(outLayer,0)
        trace("outImage ID: %d, outLayer ID: %d", outImage.ID, outLayer.ID)
        pdb.gimp_image_undo_disable(outImage)

        done=0
        gimp.progress_init("Cropping...")
        for fromH,sizeH,toH in tileData(self.layer.width,self.tileH,self.gridH,self.offsetX):
            for fromY,sizeV,toV in tileData(self.layer.height,self.tileV,self.gridV,self.offsetY):
                 pdb.gimp_image_select_rectangle(self.image,CHANNEL_OP_REPLACE,fromH,fromY,sizeH,sizeV)
                 pdb.gimp_edit_copy(self.layer)
                 pasted=pdb.gimp_edit_paste(outLayer,False)
                 pasted.set_offsets(toH,toV)
                 pdb.gimp_floating_sel_anchor(pasted)
                 done+=1
                 gimp.progress_update(1.*done/(countH*countV))
                 
        pdb.gimp_image_undo_enable(outImage)
        outImage.clean_all()  # No need to save
        gimp.Display(outImage)

def rectangleCrop(image,layer,tileH,tileV,gridH,gridV,offsetX,offsetY):
    GridCropper(image,layer,*round2int(tileH,tileV,gridH,gridV,offsetX,offsetY)).crop()

def squareCrop(image,layer,tile,grid,offsetX,offsetY):
    GridCropper(image,layer,*round2int(tile,tile,grid,grid,offsetX,offsetY)).crop()

def badSelection():
    raise Exception("A selection with two rectangles is needed")

def bounds(stroke):
    points,_=stroke.points
    if len(points)!=24:
        badSelection()
    allX=round2int(*points[2::6])
    allY=round2int(*points[3::6])
    minX=min(allX)
    maxX=max(allX)
    minY=min(allY)
    maxY=max(allY)
    badX=[x for x in allX if x != minX and x != maxX]
    badY=[y for y in allY if y != minY and y != maxY]
    if badX or badY:
        badSelection()
    return minX,minY,maxX,maxY

def selectionCrop(image,layer):
    if pdb.gimp_selection_is_empty(image):
        badSelection()
    pdb.plug_in_sel2path(image,None)
    path=image.active_vectors
    if len(path.strokes)!=2:
        badSelection()
    minX1,minY1,maxX1,maxY1=bounds(path.strokes[0])
    minX2,minY2,maxX2,maxY2=bounds(path.strokes[1])
    
    offsetX=min(minX1,minX2)
    offsetY=min(minY1,minY2)
    tileH=max(maxX1-minX1,maxX2-minX2)
    tileV=max(maxY1-minY1,maxY2-minY2)
    gridH=max(minX2-maxX1,minX1-maxX2) # only one of these is positive
    gridV=max(minY2-maxY1,minY1-maxY2) # only one of these is positive
    
    GridCropper(image,layer,tileH,tileV,gridH,gridV,offsetX,offsetY).crop()


### Registrations

def protected(function):
    '''Create protected version of function (general try/catch, and Gimp environment)'''
    def p(*parms):
        gimp.context_push()
        image=parms[0]
        image.undo_group_start()
        savedSelection=pdb.gimp_selection_save(image)
        try:
            function(*parms)
        except Exception as e:
            print e.args[0]
            traceback.print_exc()
            pdb.gimp_message(e.args[0])

        pdb.gimp_image_select_item(image, CHANNEL_OP_REPLACE,savedSelection)
        image.remove_channel(savedSelection)

        image.undo_group_end()
        gimp.context_pop()
        pdb.gimp_displays_flush()
    return p

# Some variables to avoid repeating myself
desc='Crop out a grid from a layer'
menu='<Image>/Test' if debug else '<Image>/Layer/Crop grid'
whoiam='\n%s' % (os.path.abspath(sys.argv[0]),)
author='Ofnuts'
year='2023'

maxTile=1000
maxGrid=200
maxOffset=maxTile+maxGrid
defaultTile=32
defaultGrid=4
defaultOffset=0

register('ofn-crop-grid-rectangle',
         desc+whoiam,desc,
         author,author,year,
         'Crop rectangle grid...',
         '*',
         [
             (PF_IMAGE,'image','Input image',None),
             (PF_DRAWABLE,'drawable','Input layer',None),
             (PF_SLIDER,'tileH','Tile width',defaultTile,(1,maxTile,1)),
             (PF_SLIDER,'tileV','Tile height',defaultTile,(1,maxTile,1)),
             (PF_SLIDER,'gridH','Vertical grid thickness',defaultGrid,(1,maxGrid,1)),
             (PF_SLIDER,'gridV','Horizontal grid thickness',defaultGrid,(1,maxGrid,1)),
             (PF_SLIDER,'offsetX','Horizontal grid offset',defaultOffset,(0,maxOffset,1)),
             (PF_SLIDER,'offsetY','Vertical grid offset',defaultOffset,(0,maxOffset,1)),
        ],         
         [],
         protected(rectangleCrop),
         menu=menu
         )
         
register('ofn-crop-grid-square',
         desc+whoiam,desc,
         author,author,year,
         'Crop square grid...',
         '*',
         [
             (PF_IMAGE,'image','Input image',None),
             (PF_DRAWABLE,'drawable','Input layer',None),
             (PF_SLIDER,'tile','Tile size',defaultTile,(1,maxTile,1)),
             (PF_SLIDER,'grid','Grid thickness',defaultGrid,(1,maxGrid,1)),
             (PF_SLIDER,'offsetX','Horizontal grid offset',defaultOffset,(0,maxOffset,1)),
             (PF_SLIDER,'offsetY','Vertical grid offset',defaultOffset,(0,maxOffset,1)),
        ],         
         [],
         protected(squareCrop),
         menu=menu
         )

register('ofn-crop-grid-selection',
         desc+whoiam,desc,
         author,author,year,
         'Crop grid from selection',
         '*',
         [
             (PF_IMAGE,'image','Input image',None),
             (PF_DRAWABLE,'drawable','Input layer',None),
        ],         
         [],
         protected(selectionCrop),
         menu=menu
         )

main()
