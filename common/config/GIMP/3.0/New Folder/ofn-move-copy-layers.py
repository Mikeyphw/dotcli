#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GIMP plugin to move/copy linked layers

# (c) Ofnuts 2024
#
#   History:
#
#   v0.0: 2023-06-30: Initial version (from ofn-reorder-copy-layers)
#   v0.1: 2024-04-15: Move menu to Layers list, and ancestry check, add copy/move to group functions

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
#
#   https://www.gnu.org/licenses/gpl-3.0.en.html#license-text


import sys, os, traceback
from gimpfu import *


debug='OFN_DEBUG' in os.environ

def trace(format,*args):
    if debug:
        print format % args

def collectLinkedLayersUnder(parent,skipGroup,cumulativeList):
    for l in parent.layers:
        if isinstance(l,gimp.GroupLayer) and not l.linked:
            collectLinkedLayersUnder(l,skipGroup,cumulativeList)
        else:
            if l.linked and (skipGroup is None or l.ID!=skipGroup.ID):
                cumulativeList.append(l)

def checkAncestors(child,ancestors):
    '''
    Child is typically the target group or the parent group of the target layer
    Checks that none of the groups in "ancestors" is "child" or a parent of "child" 
    Raises exception if so
    '''
    tested=child
    groupIDs=[g.ID for g in ancestors if isinstance(g,gimp.GroupLayer)]
    while tested is not None:
        if tested.ID in groupIDs:  
            badGroup=[g for g in ancestors if g.ID==tested.ID][0]
            raise Exception("Can't move/copy ancestor %s to %s" % (badGroup.name,child.name))
        tested=tested.parent

def collectLinkedLayersForTarget(image,target):
    cumulativeList=[]
    collectLinkedLayersUnder(image,target,cumulativeList)
    checkAncestors(target, cumulativeList)
    return cumulativeList

def insertPositionFor(moved,target):
    '''
    When reordering a layer above the target in the same parent,
    it appears that Gimp first removes it from the stack, then
    uses the given position on the new stack, so the position is
    off by one.
    '''
    targetPosition=pdb.gimp_image_get_item_position(target.image,target)
    movedPosition=pdb.gimp_image_get_item_position(moved.image,moved)
    # If above target in same parent, decrement target position by one
    if target.parent==moved.parent and movedPosition < targetPosition:
        return targetPosition-1
    else:
        return targetPosition
    
def moveLayers(image,target):
    parent=target.parent # None when in top level
    linkedLayers=collectLinkedLayersForTarget(image,parent)
    
    for moved in linkedLayers:
        insertPosition=insertPositionFor(moved,target)
        trace("Moving %s to position %d in %s",moved,insertPosition, parent if parent else "Image")
        pdb.gimp_image_reorder_item(image,moved,parent,insertPosition)

def copyLayers(image,target):
    parent=target.parent # None when in top level
    linkedLayers=collectLinkedLayersForTarget(image,parent)
    
    for copied in linkedLayers:
        insertPosition=pdb.gimp_image_get_item_position(image,target)
        trace("Copying %s to position %d in %s",copied,insertPosition, parent if parent else "Image")
        pdb.gimp_image_insert_layer(image,copied.copy(),parent,insertPosition)

def groupMoveLayers(image,parent):
    if not isinstance(parent,gimp.GroupLayer):
        raise Exception('Target should be a group')
    linkedLayers=collectLinkedLayersForTarget(image,parent)
    
    for moved in reversed(linkedLayers):
        insertPosition=0
        trace("Moving %s to position %d in %s",moved,0, parent)
        pdb.gimp_image_reorder_item(image,moved,parent,0)

def groupCopyLayers(image,parent):
    if not isinstance(parent,gimp.GroupLayer):
        raise Exception('Target should be a group')
    linkedLayers=collectLinkedLayersForTarget(image,parent)
    
    for copied in reversed(linkedLayers):
        insertPosition=0
        trace("Copying %s to position %d in %s",copied,0, parent)
        pdb.gimp_image_insert_layer(image,copied.copy(),parent,0)

### Registration
def reg(atom,desc,implementation):
    author='Ofnuts'
    menu='<Layers>/Move or copy linked layers'
    copyrightYear='2024'
    parms=[(PF_IMAGE, 'image', 'Input image', None),(PF_DRAWABLE,'target', 'Target layer', None)]


    def protected(implementation):
        '''Create protected version of function (general try/catch, and Gimp environment)'''
        def p(image,target):
            trace('Image is: %s, target is %s',image,target)
            trace('Image is: %s:%d, target is %s:%d',image.name,image.ID,target.name,target.ID)
            image.undo_group_start()
            try:
                implementation(image,target)
            except Exception as e:
                print e.args[0]
                traceback.print_exc()
                pdb.gimp_message(e.args[0])

            image.undo_group_end()
            pdb.gimp_displays_flush()
        return p

    register(atom,desc,desc,author,author,copyrightYear,desc,'*',parms,[],protected(implementation),menu=menu)

reg('ofn-move-linked-layers','Move above here',moveLayers)
reg('ofn-copy-linked-layers','Copy above here',copyLayers)
reg('ofn-group-move-linked-layers','Move to here',groupMoveLayers)
reg('ofn-group-copy-linked-layers','Copy to here',groupCopyLayers)

main()
