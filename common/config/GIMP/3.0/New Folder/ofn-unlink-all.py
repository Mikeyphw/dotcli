#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to remove chain links on all layers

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
        
def unlink(layers):
    for layer in layers:
        if isinstance(layer,gimp.GroupLayer):
            unlink(layer.layers)
        layer.linked=False
        
def unlockLayers(image,_):
    image.undo_group_start()
    try:
        unlink(image.layers)
        
    except Exception as e:
        print e.args[0]
        pdb.gimp_message(e.args[0])
        
    image.undo_group_end()
    
### Registration
author='Ofnuts'
menu='<Layers>'
copyrightYear='2024'

desc='Unlink all layers'

register(
        'ofn-unlink-all',
        desc,desc,author,author,copyrightYear,desc,
        '*',
        [(PF_IMAGE,  'image',   'Input image', None),
         (PF_LAYER, 'ignored',  'Input Layer',   True),
         ]
        ,
        [],
        unlockLayers,menu=menu
)

main()
