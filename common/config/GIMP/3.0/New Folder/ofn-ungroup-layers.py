#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to move/copy linked layers

# (c) Ofnuts 2017
#
#   History:
#
#   v0.0: 2019-05-02: Initial version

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

def ungroupLayers(image,source,target):
    image.undo_group_start()
    try:
        if not isinstance(source,gimp.GroupLayer):
            raise Exception("Source should be a group")
        parent=pdb.gimp_item_get_parent(target)
        position=pdb.gimp_image_get_item_position(image, target)

        for item in source.layers[::-1]:
            trace('Moving %s' % item.name)
            pdb.gimp_image_reorder_item(image, item, parent, position)

    except Exception as e:
        print e.args[0]
        pdb.gimp_message(e.args[0])
        if target:
            gimp.delete(target)

    image.undo_group_end()

### Registration
whoiam='\n'+os.path.abspath(sys.argv[0])
author='Ofnuts'
menu='<Layers>/'
copyrightYear='2020'

desc='Ungroup layers'
parms=[(PF_IMAGE, 'image', 'Input image', None),(PF_LAYER,'source','Source',None),(PF_LAYER,'target','Target',None)]

register(
        'ofn-ungroup-layers',
        desc+whoiam,desc,author,author,copyrightYear,desc,
        '*',parms,[],ungroupLayers,menu=menu
)

main()
