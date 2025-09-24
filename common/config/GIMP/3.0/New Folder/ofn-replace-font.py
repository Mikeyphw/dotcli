#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to fill grids with random colors
# (c) Ofnuts 2022
#
#   History:
#
#   v0.0: 2022-11-09: First published version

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

class LayerConditions(object): 
    def __init__(self,isLinked=False,hasFontName=False,hasFontSize=False):
        self.ignoreLinked=not isLinked
        self.ignoreFontName=not hasFontName
        self.ignoreFontSize=not hasFontSize

class LayerMatcher(object):
    def __init__(self,conditions,fontName,fontSize):
        self.conditions=conditions
        self.fontName=fontName
        try:
            self.fontSize=int(fontSize)
        except:
            raise Exception('Bad specification for a font size: %s' % fontSize)
    
    def matches(self,layer):
        return pdb.gimp_item_is_text_layer(layer) \
            and (self.conditions.ignoreLinked or layer.linked) \
            and (self.conditions.ignoreFontName or pdb.gimp_text_layer_get_font(layer)==self.fontName) \
            and (self.conditions.ignoreFontSize or pdb.gimp_text_layer_get_font_size(layer)[0]==self.fontSize)
        
class LayerChanger(object):
    def __init__(self,layerMatcher,replaceOpt,newFontName,newFontSize):
        changeFont,changeSize=replaceOpt
        self.newFontName=self.newFontSize=self.newFontScale=None
        if changeFont:
            self.newFontName=newFontName
        if changeSize:
            try:
                if newFontSize[-1]=='%':
                    self.newFontScale=float(newFontSize[:-1])/100.
                else:
                    self.newFontSize=int(newFontSize)
            except:
                raise Exception('Bad specification for a font size: %s' % newFontSize)
        self.layerMatcher=layerMatcher
    
    def apply(self,layer):
        if self.layerMatcher.matches(layer):
            if self.newFontName:
                pdb.gimp_text_layer_set_font(layer,self.newFontName)
            if self.newFontSize:
                pdb.gimp_text_layer_set_font_size(layer,self.newFontSize,0)
            if self.newFontScale:
                newFontSize=int(pdb.gimp_text_layer_get_font_size(layer)[0]*self.newFontScale)
                pdb.gimp_text_layer_set_font_size(layer,newFontSize,0)
            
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

ReplaceOpts=createValuedOpts('ReplaceOpts',
        [
        ('FONTNAME',    'Font name',            (True,False)),
        ('FONTSIZE',    'Font size',            (False,True)),
        ('FONTNAMESIZE','Font name and size',   (True,True)), 
        ]
        )
                             
SelectOpts=createValuedOpts('SelectOpts',
        [
        ('ALL',         'All text layers',                  LayerConditions()),
        ('LINKED',      'Linked text layers',               LayerConditions(isLinked=True)),
        ('FONTNAME',    'Layers with font name',            LayerConditions(hasFontName=True)),
        ('FONTSIZE',    'Layers with font size',            LayerConditions(hasFontSize=True)),
        ('FONTNAMESIZE','Layers with font name and size',   LayerConditions(hasFontName=True,hasFontSize=True)),
        ]
        )
        
def walk(parent,layerChanger):
    for child in parent.layers:
        if isinstance(child,gimp.GroupLayer):
            walk(child,layerChanger)
        else:
            layerChanger.apply(child)
                           
def replaceFont(image,replaceOpt,newFontName,newFontSize,selectOpt,selectFontName,selectFontSize):
    image.undo_group_start()
    
    try:
        layerMatcher=LayerMatcher(SelectOpts.values[selectOpt],selectFontName,selectFontSize)
        layerChanger=LayerChanger(layerMatcher,ReplaceOpts.values[replaceOpt],newFontName,newFontSize)
        
        walk(image,layerChanger)
        
    except Exception as e:
        pdb.gimp_message('%s' % e)
        if debug:
            print traceback.format_exc()

    image.undo_group_end()



### Registrations
whoiam='\n'+os.path.abspath(sys.argv[0])

register(
    'ofn-replace-font',
    'Replace the font in selected text layers%s' % whoiam,
    'Replace the font in selected text layers',
    'Ofnuts','Ofnuts','2020',
    'Replace font in text layers...',
    '*',
    [
        (PF_IMAGE,  'image',            'Image', None),
        (PF_OPTION, 'replaceOpt',       'Replace', ReplaceOpts.FONTNAMESIZE,ReplaceOpts.labels),
        (PF_FONT,   'newFontName',      'New font name','Sans'),
        (PF_STRING, 'newFontSize',      'New font size','100%'),
        (PF_OPTION, 'selectOpt',        'Selection',SelectOpts.ALL,SelectOpts.labels), 
        (PF_FONT,   'selectFontName',   'Selection font name','Sans'),
        (PF_INT,    'selectFontSize',   'Selection font size',12)
    ],
    [],
    replaceFont,
    menu='<Image>/Image'
)

main()
