#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to fill grids with random colors
# (c) Ofnuts 2022
#
#   History:
#
#   v0.0: 2022-09-05: First published version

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
import gimpcolor
from collections import namedtuple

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

def createValuedOpts(name,triplets):
    optsclass=namedtuple(name+'Type',[symbol for symbol,_,_ in triplets]+['labels','labelTuples','values'])
    opts=optsclass(*(
                    range(len(triplets))
                    +[[label for _,label,_ in triplets]]
                    +[[(label,i) for i,(_,label,_) in enumerate(triplets)]]
                    +[[value for _,_,value in triplets]]
                    ))
    return opts

def printrgba(r,g,b,a):
    print 'r=%s, g=%s, b=%s, a=%s' % (r,g,b,a)

YesNo=createValuedOpts('YesNo',[('YES','Yes',True),('NO','No',False)])

SelectOps=createValuedOpts('SelectOps',
                           [
                            ('REPLACE',     'Replace',  CHANNEL_OP_REPLACE),
                            ('ADD',         'Add',      CHANNEL_OP_ADD),
                            ('SUBTRACT',    'Subtract', CHANNEL_OP_SUBTRACT),
                            ('INTERsECT',   'Intersect',CHANNEL_OP_INTERSECT),
                            ]
                           )
                           
Criterions=createValuedOpts('Criterions',
                           [
                               ('X','Composite',SELECT_CRITERION_COMPOSITE),
                               ('R','Red',SELECT_CRITERION_R),
                               ('G','Green',SELECT_CRITERION_G),
                               ('B','Blue',SELECT_CRITERION_B),
                               ('H','HSV Hue',SELECT_CRITERION_H),
                               ('S','HSV Saturation',SELECT_CRITERION_S),
                               ('V','HSV Value',SELECT_CRITERION_V),
#                               ('A','Alpha',SELECT_CRITERION_A),
                               ('L','LCh Luminosity',SELECT_CRITERION_LCH_L),
                               ('C','LCh Chroma',SELECT_CRITERION_LCH_C),
                               ('h','LCh Hue',SELECT_CRITERION_LCH_H),
                           ]
                           )
                           
                           
def selectByColor(image,drawable,color,selectOp,threshold,merged,criterion,antialias):
    image.undo_group_start()
    gimp.context_push()
    
    try:
        pdb.gimp_context_set_sample_threshold(threshold/255.)
        pdb.gimp_context_set_antialias(YesNo.values[antialias])
        pdb.gimp_context_set_sample_merged(YesNo.values[merged])
        pdb.gimp_context_set_sample_criterion(Criterions.values[criterion])
        
        pdb.gimp_image_select_color(image, SelectOps.values[selectOp], drawable, color)
            
    except Exception as e:
        pdb.gimp_message('%s' % e)
        if debug:
            print traceback.format_exc()
        
    gimp.context_pop()
    image.undo_group_end()

"""
This procedure is affected by the following context setters: 
'gimp-context-set-antialias', 
'gimp-context-set-feather', 
'gimp-context-set-feather-radius', 
'gimp-context-set-sample-merged', 
'gimp-context-set-sample-criterion', 
'gimp-context-set-sample-threshold', 
'gimp-context-set-sample-transparent'
"""


### Registrations
whoiam='\n'+os.path.abspath(sys.argv[0])
defaultColor=gimpcolor.RGB(1.,1.,1.) # White

register(
    'ofn-color-select',
    'Select by specified color%s' % whoiam,
    'Select by specified color',
    'Ofnuts','Ofnuts','2020',
    'Select by specified color',
    '*',
    [
        (PF_IMAGE, 'image', 'Image', None),
        (PF_DRAWABLE, 'drawable', 'Layer, mask or channel', None),
        (PF_COLOR,   'color', "Color", defaultColor),
        (PF_OPTION,  'selectOp','Selection',SelectOps.REPLACE,SelectOps.labels), 
        (PF_SLIDER,  'threshold' ,'Threshold',0.,(0.,255.,.1)),
        (PF_OPTION,  'merged','Sample merged', YesNo.YES,YesNo.labels),
        (PF_OPTION,  'criterion', 'Criterion', Criterions.X,Criterions.labels),
        (PF_OPTION,  'antialias','Antialias', YesNo.YES,YesNo.labels),
    ],
    [],
    selectByColor,
    menu='<Image>/Select/'
)

main()
