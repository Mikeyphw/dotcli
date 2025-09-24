
bl_info = {
    "name": "Import WSO Object (.wso)",
    "author": "Mikael Sundberg (Pommes)",
    "version": (1, 0, 1),
    "blender": (2, 81, 0),
    "location": "File > Import > Workshop Object to Scene(.wso)",
    "description": "Imports a Workshop Mesh",
    "wiki_url": "http://wiki.blender.org/index.php/Extensions:2.6/Py/"
                "Scripts/Import-Export/WSOMeshToScene",
    "category": "Import-Export",
}

"""
This script imports WSO Mesh into 3D Scenes (.wso)
"""

import pprint
import numpy as np
import bpy
import bmesh
from bpy.props import (
	StringProperty,
	CollectionProperty
	)
        
from bpy_extras.io_utils import (
	ImportHelper,
	)

class WSOToScene(bpy.types.Operator, ImportHelper):
	""""""
	bl_idname = "import.wso_mesh_to_scene"
	bl_label = "WSO Mesh to Scene"
	bl_description = "Imports WSO Mesh files into 3D Scenes"
	bl_options = {'REGISTER', 'UNDO'}

	filepath = bpy.props.StringProperty(subtype="FILE_PATH")
	directory: StringProperty()

	filename_ext = ".wso"
	filter_glob: StringProperty(default="*.wso", options={'HIDDEN'})

	files: CollectionProperty(
		name="File Path",
		type=bpy.types.OperatorFileListElement,
		)

	def execute(self, context):   

		filepath = self.filepath
		
		wso = open(filepath, "rb");
		fileVersion = np.fromfile(wso, dtype=np.uint32, count=1)[0]
		
		if(fileVersion >= 5):
			strlen = np.fromfile(wso, dtype=np.uint32, count=1)[0]
			pluginName = np.fromfile(wso, dtype=np.uint8, count=strlen)
			pluginNumber = np.fromfile(wso, dtype=np.uint32, count=1)[0]
		
		numMeshes = np.fromfile(wso, dtype=np.uint32, count=1)[0]

		meshes = []
		meshObjects = []
		vertex_bones = []
		vertex_weights = []
		vertex_groups = []
		groupNum = 0

		amt = bpy.data.armatures.new("Rig")			
		armature_rig = bpy.data.objects.new("Armature", amt)

		while(numMeshes > 0):

			mesh_uvs = []
			vertex_bones.append([])
			vertex_weights.append([])
			vertex_groups.append([])
			
			# create mesh
			mesh = bpy.data.meshes.new("group_" + str(groupNum))
			bm = bmesh.new()
			bm.from_mesh(mesh)
																
			# vertices
			numVertices = np.fromfile(wso, dtype=np.uint32, count=1)[0]
			vertex_colors = []
			vertexCount = numVertices
			while(numVertices > 0):
				pos = np.fromfile(wso, dtype=np.float32, count=3)
				vertexId = np.fromfile(wso, dtype=np.uint32, count=1)[0]
				if(fileVersion >= 6):
					vertexColor = np.fromfile(wso, dtype=np.float32, count=4)
					vertex_colors.append(vertexColor)
				else:
					vertexColor_bytes = np.fromfile(wso, dtype=np.uint8, count=4)
					vertexColor = [vertexColor_bytes[0] * 1.0, vertexColor_bytes[1] * 1.0, vertexColor_bytes[2] * 1.0, vertexColor_bytes[3] * 1.0]
					vertex_colors.append(vertexColor)
				bones = np.fromfile(wso, dtype=np.uint32, count=4)
				weights = np.fromfile(wso, dtype=np.float32, count=4)
				bm.verts.new([pos[0], -pos[2], pos[1]])
				vertex_bones[len(meshes)].append(bones)
				vertex_weights[len(meshes)].append(weights)
				numVertices = numVertices - 1
				
			if hasattr(bm.verts, "ensure_lookup_table"):
				bm.verts.ensure_lookup_table()
																
			#faces
			numFaces = np.fromfile(wso, dtype=np.uint32, count=1)[0]
			faceCount = numFaces
			faceUV = []
			faceNormal = []
			facePoints = []
			
			# uv layer 1
			faceUV.append([])
			
			while(numFaces > 0):					
				fc = 0
				face = []					
				while(fc < 3):
					faceIndex = int(np.fromfile(wso, dtype=np.uint16, count=1)[0])
					normal = np.fromfile(wso, dtype=np.float32, count=3)
					uv = np.fromfile(wso, dtype=np.float32, count=2)
					# extra uv?
					if(fileVersion >= 6):
						numExtraUVx = np.fromfile(wso, dtype=np.uint32, count=1)[0]
						uvX = np.fromfile(wso, dtype=np.float32, count=numExtraUVx)
						numExtraUVy = np.fromfile(wso, dtype=np.uint32, count=1)[0]
						uvY = np.fromfile(wso, dtype=np.float32, count=numExtraUVy)
						for uv_layer_index, x in enumerate(uvX):
							if((uv_layer_index + 1) >= len(faceUV)):
								faceUV.append([])
							faceUV[uv_layer_index + 1].append([uvX[uv_layer_index], uvY[uv_layer_index]])
						
					bm.verts[faceIndex].normal = (normal[0], -normal[2], normal[1]);
						
					# add to list
					face.append(faceIndex)
					faceUV[0].append(uv)
					
					for uv_layer_index, uvs in enumerate(faceUV):
						if len(uvs) < len(faceUV[0]):
							uvs.append([0.0, 0.0])
							
					faceNormal.append(normal)
					facePoints.append(faceIndex)
					fc = fc + 1
									
				bm.faces.new([bm.verts[face_point] for face_point in face])
				numFaces = numFaces - 1				
			
			bm.to_mesh(mesh)
				
			mesh.vertex_colors.new()
				
			for loop in mesh.loops:
				vc = vertex_colors[loop.vertex_index]
				mesh.vertex_colors[0].data[loop.index].color = [vc[0], vc[1], vc[2], vc[3]]
			#for i in range(0, vertexCount):
			#	vc = vertex_colors[i]
			#	mesh.vertex_colors[0].data[i].color = [vc[0], vc[1], vc[2], vc[3]]
				
			# first uv layer
			for uv_layer_index, uvs in enumerate(faceUV):
				mesh_uvs.append(mesh.uv_layers.new(name='uv_%i' % uv_layer_index))
				i = 0
				while(i < (faceCount * 3)):
					uv = faceUV[uv_layer_index][i]
					mesh.uv_layers[uv_layer_index].data[i].uv = (uv[0], 1 - uv[1])
					i = i + 1
			
			#geostates
			if(fileVersion >= 3):
				numGeoStates = np.fromfile(wso, dtype=np.uint32, count=1)[0]
			
			#groupname
			groupName = "Group_" + str(groupNum)
			if(fileVersion >= 4):
				if fileVersion >= 6:
					strlen = np.fromfile(wso, dtype=np.uint32, count=1)[0]
				else:
					strlen = np.fromfile(wso, dtype=np.uint8, count=1)[0]
				groupName = wso.read(strlen).decode("utf-8")

			ob = bpy.data.objects.new(groupName, mesh)

			if(fileVersion >= 6):
				numMeshBones = np.fromfile(wso, dtype=np.uint32, count=1)[0]
				print(f"nummeshbones: {numMeshBones}")
				for bi in range(numMeshBones):
					strlen = np.fromfile(wso, dtype=np.uint32, count=1)[0]
					boneName = wso.read(strlen).decode("utf-8")
					vertex_groups[len(meshes)].append(ob.vertex_groups.new(name=boneName))

			scn = bpy.context.view_layer
			scn.active_layer_collection.collection.objects.link(ob)
			scn.objects.active = ob
			ob.select_set(True)
			
			mesh_skin = ob.modifiers.new(type='ARMATURE', name="%s_skin" % str(groupNum))
			mesh_skin.use_bone_envelopes = False			
			mesh_skin.object = armature_rig
			
			meshes.append(mesh)
			meshObjects.append(ob)
			
			groupNum = groupNum + 1
			
			numMeshes = numMeshes - 1
		
		scn = bpy.context.view_layer
		scn.active_layer_collection.collection.objects.link(armature_rig)
		scn.objects.active = armature_rig
		armature_rig.select_set(True)

		bpy.ops.object.mode_set(mode='EDIT')

		parent_bone_names = []		
		boneNames = []
		numBones = np.fromfile(wso, dtype=np.uint32, count=1)[0]			

		for bi in range(numBones):
			if fileVersion >= 6:
				strlen = np.fromfile(wso, dtype=np.uint32, count=1)[0]
			else:
				strlen = np.fromfile(wso, dtype=np.uint8, count=1)[0]
			boneName = wso.read(strlen).decode("utf-8")
			boneMatrix = np.fromfile(wso, dtype=np.float32, count=6)
			if(fileVersion >= 6):
				strlen = np.fromfile(wso, dtype=np.int32, count=1)[0]
				parentBoneName = wso.read(strlen).decode("utf-8")
			else:
				parentBoneName = ""
			if "_slot" in boneName:
				continue;
			if "ExportPole_" in boneName:
				continue;
			if "Prop_" in boneName:
				continue;
			parent_bone_names.append(parentBoneName)
			bone = amt.edit_bones.new(str(boneName))
			bone.head = (float(boneMatrix[0]), -float(boneMatrix[2]), float(boneMatrix[1]))
			bone.tail = (float(boneMatrix[3]), -float(boneMatrix[5]), float(boneMatrix[4]))
			boneNames.append(boneName)
			
#		if(fileVersion <= 6):
#			for mi, m in enumerate(meshes):	
#				for vertex_index in range(len(m.vertices)):
#					bones = vertex_bones[mi][vertex_index]
#					for blend_index, blend_bone_index in enumerate(bones):
#						if(blend_bone_index < 255 and (blend_bone_index + 1) > len(vertex_groups[mi])):
#							print("adding bone")
#							print(boneNames[blend_bone_index])
#							vertex_groups[mi].append(ob.vertex_groups.new(name=boneNames[blend_bone_index]))

		for bone_index, bone in enumerate(amt.edit_bones):
			parentBoneName = parent_bone_names[bone_index]
			for pBone in amt.edit_bones:
				if pBone.name == parentBoneName:
					bone.parent = pBone
					bone.use_connect = True

		bpy.ops.object.mode_set(mode='OBJECT')
				
		for mi, m in enumerate(meshes):
			for vertex_index in range(len(m.vertices)):
				bones = vertex_bones[mi][vertex_index]
				weights = vertex_weights[mi][vertex_index]
				for blend_index, blend_bone_index in enumerate(bones):
					if blend_bone_index < len(vertex_groups[mi]):
						blend_vertex_group = vertex_groups[mi][blend_bone_index]
						weight = weights[blend_index]
						if weight > 0.000:
							blend_vertex_group.add((vertex_index,), weight, 'REPLACE')
#					if(blend_bone_index < len(boneNames)):
#						boneName = boneNames[blend_bone_index]
#						print(f"Mesh {mi} blend_bone_index ({vertex_index}): {boneName}")
#						for vgi, vg in enumerate(vertex_groups[mi]):
#							if vg.name == boneName:
#								blend_vertex_group = vg
#								print(f"adding vertex {vertex_index} to vertex group with name {vg.name}")
#								#vertex_groups[mi][blend_bone_index]
#								weight = weights[blend_index]
#								if weight > 0.000:
#									blend_vertex_group.add((vertex_index,), weight, 'REPLACE')
		
		return {'FINISHED'}

# Registering / Unregister
def menu_func(self, context):
    self.layout.operator(WSOToScene.bl_idname, text="WSO Mesh to Scene (.wso)", icon='PLUGIN')

def register():
    bpy.utils.register_class(WSOToScene)
    bpy.types.TOPBAR_MT_file_import.append(menu_func)

def unregister():
    bpy.utils.unregister_class(WSOToScene)
    bpy.types.TOPBAR_MT_file_import.remove(menu_func)

if __name__ == "__main__":
    register()
