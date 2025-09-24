#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to split a layer to tiles or to position/join tiles into a layer

# (c) Ofnuts 2019
#
#   History:
#
#   v0.0: 2019-01-13 First published version
#   v0.1: 2019-01-13 Fix when layer size <> iamge size (thanks Blighty)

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

import sys,os,os.path,re,glob,traceback
from collections import namedtuple
from gimpfu import *

debug=False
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

JoinDefs=createOpts('JoinDefs',[('ROWS_GIVEN','Rows given, compute columns'),('COLUMNS_GIVEN','Columns given, compute rows'),('GUESS','Parse tile names')])
JoinStackOrder=createOpts('JoinStackOrder',[('FROM_TOP','From top'),('FROM_BOTTOM','From bottom')])
JoinFlatten=createOpts('JoinFlatten',[('NO','Keep as distinct layers'),('YES','Flatten to single layer')])

RCOrder=createOpts('RCOrder',[('ROWS_FIRST','Rows first'),('COLUMNS_FIRST','Columns first')])
Resize=createOpts('Resize',[('NO','No change'),('YES','Fit to result')])

SplitInPlace=createOpts('SplitInPlace',[('IN_PLACE','Keep in place'),('SUPERIMPOSE','Superimpose')])

def tilesDataRC(layer,rows,columns):
    if layer.width%columns:
        raise Exception('Layer width (%d) not a multiple of the number of columns (%d)' % (layer.width,columns))        
    if layer.height%rows:
        raise Exception('Layer height (%d) not a multiple of the number of rows (%d)' % (layer.height,rows))
    
    width=layer.width/columns
    height=layer.height/rows
    trace("Layer W*H=%d*%d, Tiles: W: %d, H:%d, Rows: %d, Cols: %d" % (layer.width,layer.height,width,height,rows,columns))
    return width,height,rows,columns

def tilesDataWH(layer,width,height):
    if layer.width%width:
        raise Exception('Layer width (%d) not a multiple of the tile width (%d)' % (layer.width,width))        
    if layer.height%height:
        raise Exception('Layer height (%d) not a multiple of the tile height (%d)' % (layer.height,height))
    
    columns=layer.width/width
    rows=layer.height/height
    return width,height,rows,columns

def iterateTiles(rows,columns,rowsFirst):
    if rowsFirst:
        for row in range(rows):
            for column in range(columns):
                yield column*rows+row,row*columns+column,row,column
    else:
        for column in range(columns):
            for row in range(rows):
                yield column*rows+row,row*columns+column,row,column
            
def setValues(layerName,rows,columns,width,height,row,column,tileCR,tileRC):
    formatValues={}
    formatValues['layerName']=layerName
    formatValues['rows']=rows
    formatValues['columns']=columns
    formatValues['width']=width
    formatValues['height']=height
    formatValues['count']=rows*columns
    formatValues['row0']=row
    formatValues['row1']=row+1
    formatValues['column0']=column
    formatValues['column1']=column+1
    formatValues['tileCR0']=tileCR
    formatValues['tileCR1']=tileCR+1
    formatValues['tileRC0']=tileRC
    formatValues['tileRC1']=tileRC+1
    return formatValues
        
def layerToTiles(image,layer,namePattern,tileData,inPlace,resize,rcOrder):
    image.undo_group_start()
    
    try:
        if type(layer) is not gimp.Layer:
            raise Exception('Source element must be a plain layer')
        width,height,rows,columns=tileData
        for tileCR,tileRC,row,column in iterateTiles(rows,columns,rcOrder==RCOrder.ROWS_FIRST):
            formatValues=setValues(layer.name,rows,columns,width,height,row,column,tileCR,tileRC)
            try:
                tileName=namePattern.format(**formatValues)
            except KeyError as e:
                raise Exception('No formatting variable called "%s"' % e.args[0])        
            tile=layer.copy()
            image.add_layer(tile,0)
            tile.resize(width,height,-column*width,-row*height)
            tile.name=tileName
            if inPlace==SplitInPlace.SUPERIMPOSE:
                tile.set_offsets(0,0)
            trace('Tile W*H: %d*%d' % (tile.width,tile.height))
        image.remove_layer(layer)
        if inPlace==SplitInPlace.SUPERIMPOSE and resize==Resize.YES:
            image.resize(width,height)

            

    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()
    
    image.undo_group_end()
    
def layerToTilesRC(image,layer,rows,columns,namePattern,rcOrder,inPlace,resize):
    layerToTiles(image,layer,namePattern,tilesDataRC(layer,int(rows),int(columns)),inPlace,resize,rcOrder)

def layerToTilesWH(image,layer,width,height,namePattern,rcOrder,inPlace,resize):
    layerToTiles(image,layer,namePattern,tilesDataWH(layer,int(width),int(height)),inPlace,resize,rcOrder)

def tilesGuessedFromNames(layers,rcOrder):
    pattern=re.compile(r'(^(.*\D)?)(\d+)(\D+)(\d+)(\D*)$')
    commonSeps=None
    tilesCoords=[]
    for layer in layers:
        match=pattern.match(layer.name)
        if not match:
            raise Exception('Cannot figure out row or columns in layer "%s"' % layer.name)
        s1,_,n1,s2,n2,s3=match.groups()
        if not commonSeps: # first image
            commonSeps=(s1,s2,s3)
        else:
            if commonSeps!=(s1,s2,s3):
                raise Exception('Layer "%s" doesn\'t match %s**%s**%s' % ((layer.name,)+commonSeps))
            
        # tuple with x,y,layer, 
        # if ROWS_FIRST, then in *-AA-BB, AA is the row number so the Y coordinate 
        if rcOrder==RCOrder.ROWS_FIRST:
            tc=(int(n2),int(n1),layer)
        else:
            tc=(int(n1),int(n2),layer)
        tilesCoords.append(tc)

    minCol=min([x for x,y,l in tilesCoords])
    maxCol=max([x for x,y,l in tilesCoords])
    minRow=min([y for x,y,l in tilesCoords])
    maxRow=max([y for x,y,l in tilesCoords])
 
    rows=1+maxRow-minRow
    cols=1+maxCol-minCol
    count=rows*cols

    trace('Guessed: %d rows and %d columns' % (rows,cols))
    if count!=len(tilesCoords):
        raise Exception('Number of layers (%d) does not match the number of expected tiles (%d*%d=%d)' % (len(layers),rows,cols,count))
    tiles=[[None for _ in range(rows)] for _ in range(cols)]
    for x,y,l in tilesCoords:
        tiles[x-minCol][y-minRow]=l
    return tiles,rows,cols

def tilesFromGivenRC(layers,defs,geometry,rcOrder):
    if defs== JoinDefs.ROWS_GIVEN:
        rows,cols=geometry,len(layers)/geometry
    else:
        rows,cols=len(layers)/geometry,geometry
        
    if len(layers)!=rows*cols:
        raise Exception('Number of layers (%d) does not match the number of expected tiles (%d*%d=%d)' % (len(layers),rows,cols,rows*cols))
    
    # Assuming layers are 0 1 2 3 4 5
    # Rows first: 
    # 0 1 2  
    # 3 4 5
    # So [[0, 3], [1, 4], [2, 5]]
    #    
    # Cols first: 
    # 0 2 4  
    # 1 3 5  
    # So [[0, 1], [2, 3], [4, 5]]
    if rcOrder==RCOrder.ROWS_FIRST:
        tiles=[layers[x::cols] for x in range(cols)]
    else:
        tiles=[layers[x:x+rows] for x in range(0,len(layers),rows)]
        
    return tiles,rows,cols

def dumpTiles(tiles):
    if not debug:
        return
    trace(tiles)
    for y in range(len(tiles[0])): 
        print ' '.join([l.name.strip() for l in [tiles[x][y] for x in range(len(tiles))]])

def tilesToLayer(image,defs,geometry,rcOrder,stackOrder,flatten,resize):
    image.undo_group_start()
    try:
        layers=[l for l in image.layers if type(l) is gimp.Layer and l.visible]
        if stackOrder==JoinStackOrder.FROM_BOTTOM:
            layers.reverse()
        if defs==JoinDefs.GUESS:
            tiles,rows,columns=tilesGuessedFromNames(layers,rcOrder)
        else:
            tiles,rows,columns=tilesFromGivenRC(layers,defs,int(geometry),rcOrder)
        
        dumpTiles(tiles)

        tileW,tileH=tiles[0][0].width,tiles[0][0].height
        for y in range(rows):
            for x in range(columns):
                tile=tiles[x][y]
                if (tileW,tileH)!=(tile.width,tile.height):
                        raise Exception('Tile "%s" is not the same size as the previous ones' % tile.name)
                tile.set_offsets(x*tileW,y*tileH)
            
        if resize==Resize.YES:
            image.resize(columns*tileW,rows*tileH)
        if flatten==JoinFlatten.YES: 
            tilesLayer=image.merge_visible_layers(EXPAND_AS_NECESSARY)
            tilesLayer.name='Tiles'
        
    except Exception as e:
        pdb.gimp_message(e.args[0])
        print traceback.format_exc()
    image.undo_group_end()

### Registrations
author='Ofnuts'
year='2019'
menu='<Image>/Layer/Tiles'
splitDescWH='Split tiles (by width and height)'
splitDescRC='Split tiles (by rows and columns)'
defaultPattern='{layerName}-{column1:02d}-{row1:02d}'
whoiam='\n'+os.path.abspath(sys.argv[0])

register(
    'ofn-layer-to-tiles-rc',
    splitDescRC,splitDescRC+whoiam,author,author,year,splitDescRC+'...',
    '*',
    [
        (PF_IMAGE,      'image',        'Input image',  None),
        (PF_DRAWABLE,   'layer',        'Layer',        None),
        (PF_SPINNER,    'rows',         'Rows',         10, (1,1000,1)),
        (PF_SPINNER,    'columns',      'Columns',      10, (1,1000,1)),
        (PF_STRING,     'namePattern',  'Name',         defaultPattern),
        (PF_OPTION,     'rcOrder',      'Rows/Columns order',   RCOrder.ROWS_FIRST,RCOrder.labels),
        (PF_OPTION,     'inPlace',      'Position',     SplitInPlace.IN_PLACE,SplitInPlace.labels),
        (PF_OPTION,     'resize',       'Resize image', Resize.YES,Resize.labels),
    ],
    [],
    layerToTilesRC,
    menu=menu
)

register(
    'ofn-layer-to-tiles-wh',
    splitDescWH,splitDescWH+whoiam,author,author,year,splitDescWH+'...',
    '*',
    [
        (PF_IMAGE,      'image',        'Input image',  None),
        (PF_DRAWABLE,   'layer',        'Layer',        None),
        (PF_SPINNER,    'width',        'Width',        10, (1,1000,1)),
        (PF_SPINNER,    'height',       'Height',       10, (1,1000,1)),
        (PF_STRING,     'namePattern',  'Name',         defaultPattern),
        (PF_OPTION,     'rcOrder',      'Rows/Columns order',   RCOrder.ROWS_FIRST,RCOrder.labels),
        (PF_OPTION,     'inPlace',      'Position',     SplitInPlace.IN_PLACE,SplitInPlace.labels),
        (PF_OPTION,     'resize',       'Resize image', Resize.YES,Resize.labels),
    ],
    [],
    layerToTilesWH,
    menu=menu
)
    

# 9 cases:

# 1) count of rows/cols
#    User gives rows, columns are computed
#    User gives columns, rows are computed
# 2) Tiles are top/down or bottom/up
# 3) Tiles are row-first or column-first

# Auto, rows and columns are extracted from the layer names
    
joinDesc='Join tiles'
register(
    'ofn-tiles-to-layer',
    joinDesc+whoiam,joinDesc,author,author,year,joinDesc+'...',
    '',
    [
        (PF_IMAGE,      'image',        'Input image',          None),        
        (PF_OPTION,     'specs',        'Row/Columns',          JoinDefs.GUESS, JoinDefs.labels),
        (PF_SPINNER,    'geometry',     'Rows or columns',      1, (1,1000,1)),
        (PF_OPTION,     'rcOrder',      'Rows/Columns order',   RCOrder.ROWS_FIRST,RCOrder.labels),
        (PF_OPTION,     'stackOrder',   'Stack order',          JoinStackOrder.FROM_BOTTOM,JoinStackOrder.labels),
        (PF_OPTION,     'flatten',      'Final image',          JoinFlatten.NO,JoinFlatten.labels),
        (PF_OPTION,     'resize',       'Resize image',         Resize.YES,Resize.labels)
    ],
    [],
    tilesToLayer,
    menu=menu
)

main()
