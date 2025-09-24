#!/usr/bin/env python
# -*- coding: iso-8859-15 -*-

# GIMP plugin to edit images in succession
# (c) Ofnuts 2018
#
#   History:
#
#   v0.0: 2015-09-13: First published version
#   v0.1: 2015-12-30: Rename, remove feral print instruction
#   v0.2: 2018-09-02: Allow gaps in the numbering
#   v0.3: 2020-05-03: Replace computed sequence by ordering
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

import os,sys,re,glob,ConfigParser,traceback
from gimpfu import *

def trace(s):
    if 'OFN_DEBUG' in os.environ:
        print s

def nextLexical(path):
    dir=os.path.dirname(path)
    candidates=list(sorted(glob.glob(os.path.join(dir,'*')),key=lambda x:x.upper()))
    pos=candidates.index(path)
    return None if pos<0 or pos==len(candidates)-1 else candidates[pos+1]

def numberKey(pattern):
    def numberKeyTemplate(name):
        match=re.match(pattern,name)
        return int(match.group(1))
    return numberKeyTemplate

def nextNumerical(path):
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
    rootPath=os.path.join(dir,match.group(1))
    rootPattern=rootPath+'(\d+)\.[^.]+$'
    candidates=[x for x in glob.glob(rootPath+'*') if re.match(rootPattern,x)]
    candidates.sort(key=numberKey(rootPattern))
    pos=candidates.index(path)
    return None if pos<0 or pos==len(candidates)-1 else candidates[pos+1]

        
def nextImage(image,next):
    try:
        currentName=image.filename
        if not currentName:
            raise Exception('No known source file for current image')
        pdb.gimp_file_save(image, image.active_layer, image.filename, image.filename)
        currentName=currentName.replace('\\','/')

        # find next image
        nextName=next(currentName)
        if not nextName:
            raise Exception('No successor found for %s' % image.filename)

        # delete image display and image
        for displayID in range(1,image.ID+50):
            display=gimp._id2display(displayID)
            if isinstance(display,gimp.Display):
                #print 'Image: %d; display %d' % (image.ID,displayID)
                break
        if not display:
            raise Exception('Display not found')            
        gimp.delete(display)

        newImage=pdb.gimp_file_load(nextName,nextName)
        newDisplay=gimp.Display(newImage)

    except Exception as e:
        gimp.message(str(e))

def nextImageNumerical(image):
    nextImage(image,nextNumerical)

def nextImageLexical(image):
    nextImage(image,nextLexical)

### Registrations
def reg(sequenceType,function):
    whoiam='\n'+os.path.abspath(sys.argv[0])
    menu='<Image>/File/Open/Open next image'
    desc='Saves the current image and loads the next image in %s order' % sequenceType
    menuItem='In %s order' % sequenceType
    
    register(
            'ofn-file-next-%s' % sequenceType,
            desc+whoiam,desc,'Ofnuts','Ofnuts','2020',menuItem,'*',
            [(PF_IMAGE, "image", "Input image", None)],
            [(PF_IMAGE, "image", "New image", None)],
            function,
            menu=menu)

reg('lexical',nextImageLexical)
reg('numerical',nextImageNumerical)

main()

