#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to remove locks on all layers

# (c) Ofnuts 2024
#
#   History:
#
#   v0.0: 2024-01-26: Initial version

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


import sys, os
from gimpfu import *
  
debug='OFN_DEBUG' in os.environ
  
def trace(s):
    if debug:
        print s
        
def unlock(layers,layerOps,groupOps):
    for layer in layers:
        if isinstance(layer,gimp.GroupLayer):
            groupOps(layer)
            unlock(layer.layers,layerOps,groupOps)
        else:
            layerOps(layer)
        
def unlockLayers(image,_,pixels,alpha,position):
    image.undo_group_start()
    ops=[]
    
    def layerOps(layer):
        if pixels:
            pdb.gimp_item_set_lock_content(layer,False)
        if alpha:
            pdb.gimp_layer_set_lock_alpha(layer,False)
        if position:
            pdb.gimp_item_set_lock_position(layer,False)
            
    def groupOps(group): # No alpha/position lock on a group
        if pixels:
            pdb.gimp_item_set_lock_content(group,False)
        
    try:
        unlock(image.layers,layerOps,groupOps)
        
    except Exception as e:
        print e.args[0]
        pdb.gimp_message(e.args[0])
        
    image.undo_group_end()
    
### Registration
author='Ofnuts'
menu='<Layers>'
copyrightYear='2024'

desc='Unlock all layers'

register(
        'ofn-unlock-all',
        desc,desc,author,author,copyrightYear,desc,
        '*',
        [(PF_IMAGE,  'image',   'Input image', None),
         (PF_LAYER, 'ignored',  'Input Layer',   True),
         (PF_TOGGLE, 'pixels',  'Pixels',   True),
         (PF_TOGGLE, 'alpha',   'Alpha',    True),
         (PF_TOGGLE, 'position','Position', True),
         ]
        ,
        [],
        unlockLayers,menu=menu
)

main()
