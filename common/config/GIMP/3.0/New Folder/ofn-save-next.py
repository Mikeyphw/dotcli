#!/usr/bin/env python
# -*- coding: iso-8859-15 -*-

# GIMP plugin to save images in succession
# (c) Ofnuts 2020
#
#   History:
#
#   v0.0: 2020-06-19: First published version
#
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

import os,sys,re,glob,traceback
from gimpfu import *

def trace(s):
    if 'OFN_DEBUG' in os.environ:
        print s

def nextName(path):
    # regexp in slow-mo:
    # - anything (digits and non-digits) up to last non-digit (can be empty)
    # - digits up to last dot
    # - last dot and anything that follows (extension)
    numericalPattern='(.*?)(\d+)(\.[^.]+)$'

    dir=os.path.dirname(path)
    name=os.path.basename(path)
    match=re.match(numericalPattern,name)
    if not match:
        raise Exception('Not a numerical name: %s' % path)
    rootName,number,ext=match.groups()
    width=len(number)
    nextOne=int(number)+1
    name='{r}{n:0{w}d}{e}'.format(r=rootName,n=nextOne,w=width,e=ext)
    return os.path.join(dir,name)

def saveNext(image):
    try:
        currentName=image.filename
        if not currentName:
            raise Exception('No known source file for current image')
        currentName=currentName.replace('\\','/')
        name=nextName(currentName)
        trace('Saving %s' % name)
        if len(image.layers)==1:
            pdb.gimp_file_save(image, image.active_layer,name,name)
        else:
            saveLayer = pdb.gimp_layer_new_from_visible(image,image,'#temp#')
            image.add_layer(saveLayer,0)
            pdb.gimp_file_save(image, image.active_layer,name,name)
            image.remove_layer(saveLayer)
        image.filename=name


    except Exception as e:
        gimp.message(str(e))

whoiam='\n'+os.path.abspath(sys.argv[0])
desc='Saves the current image with a sequence number'
menuItem='Save next'

register(
        'ofn-save-next',
        desc+whoiam,desc,'Ofnuts','Ofnuts','2020',menuItem,'*',
        [(PF_IMAGE, "image", "Input image", None)],[],
        saveNext,
        menu='<Image>/File/Save/')

main()

